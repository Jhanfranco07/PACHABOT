"""Private chat runtime: startup without the benchmark plan, cached vectors, resilient budget.

No provider call and no database: embeddings and chat clients are fakes.
"""

from decimal import Decimal
import json
from types import SimpleNamespace

import pytest

import app.rag_v2.private_api as api
from app.config import BASE_DIR
from app.rag_v2.evaluation.budget import BudgetExceeded, GuardedChatResource
from app.rag_v2.evaluation.real_corpus import MemoryVectorStore
from app.rag_v2.persistent_budget import PersistentRunBudget, ProviderCooldown
from app.rag_v2.private_chat_runtime import (CHAT_BUDGET_ID, CHAT_LIMITS, EmbeddingCache, budget_plan,
                                             load_chat_corpus, runtime_dir, select_pool)


@pytest.fixture
def private_env(tmp_path, monkeypatch):
    monkeypatch.setenv("RAG_V2_REAL_BUDGET_USD", "0.10")
    monkeypatch.setattr(api, "_public_openai_tls", lambda: None)
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    return tmp_path


class FakeEmbeddings:
    def __init__(self):
        self.batches = []

    def embed_documents(self, texts):
        self.batches.append(len(texts))
        return [[1.0 + (sum(map(ord, text)) % 97) / 100] + [0.001] * 1535 for text in texts]


def test_chat_starts_without_benchmark_plan_and_with_valid_limits(private_env, monkeypatch):
    monkeypatch.setattr(api, "PLAN_FILE", api.PLAN_FILE.with_name("missing-plan-dir") / "evaluation_plan.json")
    monkeypatch.setattr(api, "PLAN_ID", "0" * 64)  # A changed benchmark plan must not matter.
    chat = api.PrivateFreeChat()
    assert chat._limits() == CHAT_LIMITS and CHAT_LIMITS.llm_calls == 1
    assert chat.budget.plan_id == CHAT_BUDGET_ID
    assert chat.corpus["status"] == "pending_legal_review" and len(chat.pool) == 95
    assert chat.budget.path == runtime_dir(private_env) / "rag_v2_real_budget.json"


def test_approved_corpus_is_served_and_labelled_instead_of_blocking():
    docs = [json.loads(line) for line in (BASE_DIR / api.BUNDLE / "candidates.jsonl")
            .read_text(encoding="utf-8").splitlines()]
    pool, status = select_pool(docs)
    assert status == "pending_legal_review" and len(pool) == 95
    approved = [dict(doc, metadata={**doc["metadata"], "legal_review_status": "approved"}) for doc in pool]
    assert select_pool(approved) == (approved, "approved")
    rejected = [dict(doc, metadata={**doc["metadata"], "legal_review_status": "rejected"}) for doc in pool]
    with pytest.raises(ValueError, match="empty"):
        select_pool(rejected)
    tampered = [dict(pool[0], page_content=pool[0]["page_content"] + " alterado")]
    with pytest.raises(ValueError, match="hash"):
        select_pool(tampered)


def test_embedding_cache_pays_once_and_only_for_new_content(tmp_path):
    corpus = load_chat_corpus(BASE_DIR, BASE_DIR / api.BUNDLE)
    path = tmp_path / "vectors.json"
    first = FakeEmbeddings()
    vectors = EmbeddingCache(path).vectors_for(first, corpus["pool"])
    assert len(vectors) == 95 and sum(first.batches) == 95
    again = FakeEmbeddings()
    assert EmbeddingCache(path).vectors_for(again, corpus["pool"]) == vectors
    assert again.batches == []  # A restart does not pay for corpus embeddings.
    changed = [dict(corpus["pool"][0], metadata={**corpus["pool"][0]["metadata"], "content_sha256": "new"})]
    third = FakeEmbeddings()
    EmbeddingCache(path).vectors_for(third, corpus["pool"] + changed)
    assert third.batches == [1]


def test_corrupt_or_foreign_cache_is_rebuilt_not_trusted(tmp_path):
    corpus = load_chat_corpus(BASE_DIR, BASE_DIR / api.BUNDLE)
    path = tmp_path / "vectors.json"
    path.write_text('{"model":"other-model","dimensions":1536,"vectors":{}}', encoding="utf-8")
    provider = FakeEmbeddings()
    EmbeddingCache(path).vectors_for(provider, corpus["pool"][:3])
    assert sum(provider.batches) == 3
    path.write_text("not json", encoding="utf-8")
    provider = FakeEmbeddings()
    EmbeddingCache(path).vectors_for(provider, corpus["pool"][:3])
    assert sum(provider.batches) == 3


def test_graph_uses_cached_vectors_in_memory_and_never_postgres(private_env, monkeypatch):
    import app.rag_v2.repositories.vector_search as vector_search
    monkeypatch.setattr(vector_search, "_connect", lambda *a, **k: pytest.fail("No database per query"))
    fake = FakeEmbeddings()
    fake.client, fake.async_client = SimpleNamespace(), None
    monkeypatch.setattr(api, "create_embeddings", lambda *a, **k: fake)
    monkeypatch.setattr(api, "create_private_citizen_generator", lambda *a, **k: SimpleNamespace(
        client=SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace()))))
    chat = api.PrivateFreeChat()
    graph = chat._graph()
    assert isinstance(graph.retriever.store, MemoryVectorStore)
    assert isinstance(graph.retriever, api.PrivateProcedureRetriever)
    assert graph.limits == CHAT_LIMITS
    restarted = api.PrivateFreeChat()
    second = FakeEmbeddings()
    second.client, second.async_client = SimpleNamespace(), None
    monkeypatch.setattr(api, "create_embeddings", lambda *a, **k: second)
    restarted._graph()
    assert second.batches == []


def _budget(path, **kwargs):
    return PersistentRunBudget(budget_plan(), "0.10", path, **kwargs)


class FailingCompletions:
    def __init__(self, error):
        self.error = error

    def create(self, **_kwargs):
        raise self.error


def _call(budget, completions):
    guard = GuardedChatResource(completions, budget, "gpt-5.4-mini-2026-03-17", 600)
    return guard.create(model="gpt-5.4-mini-2026-03-17", max_completion_tokens=100,
                        response_format={"type": "json_object"},
                        messages=[{"role": "system", "content": "s"}, {"role": "user", "content": "u"}])


def test_transient_provider_failure_keeps_reservation_but_does_not_halt(tmp_path):
    path = tmp_path / "budget.json"
    budget = _budget(path)
    with pytest.raises(TimeoutError):
        _call(budget, FailingCompletions(TimeoutError("timeout")))
    assert budget.halted is False and budget.reserved > 0 and budget.actual == 0
    restarted = _budget(path)
    assert restarted.report()["halted"] is False and restarted.reserved == budget.reserved


def test_repeated_failures_open_a_cooldown_then_recover(tmp_path):
    now = [1000.0]
    budget = _budget(tmp_path / "budget.json", clock=lambda: now[0])
    for _ in range(3):
        with pytest.raises(ConnectionError):
            _call(budget, FailingCompletions(ConnectionError("down")))
    with pytest.raises(ProviderCooldown):
        budget.reserve("llm", 10, 10)
    assert not isinstance(ProviderCooldown("x"), BudgetExceeded)  # 503, not "budget reached".
    now[0] += 61
    ticket = budget.reserve("llm", 10, 10)
    budget.settle(ticket, {"prompt_tokens": 5, "completion_tokens": 5})
    assert budget.transient_failures == 0 and budget.halted is False


def test_real_budget_faults_still_halt(tmp_path):
    budget = _budget(tmp_path / "budget.json")
    ticket = budget.reserve("llm", 10, 10)
    with pytest.raises(BudgetExceeded):
        budget.settle(ticket, {"prompt_tokens": 999, "completion_tokens": 5})
    assert budget.halted is True and budget.failure == "provider_usage_outside_reserved_bound"


def test_halt_left_by_old_transient_failure_is_recovered_with_audit(tmp_path):
    path = tmp_path / "budget.json"
    budget = _budget(path)
    budget.reserve("llm", 10, 10)
    data = json.loads(path.read_text(encoding="utf-8"))
    data.update(halted=True, failure="chat_request_failed_or_uncertain")
    path.write_text(json.dumps(data), encoding="utf-8")
    resumed = _budget(path)
    assert resumed.halted is True
    assert resumed.recover_transient_halt() is True
    assert resumed.report()["halted"] is False and resumed.reserved == budget.reserved
    audit = (tmp_path / "rag_v2_real_budget_recoveries.jsonl").read_text(encoding="utf-8")
    assert "chat_request_failed_or_uncertain" in audit
    assert resumed.recover_transient_halt() is False


def test_legacy_ledger_identity_is_migrated_without_losing_spend(tmp_path):
    legacy = dict(budget_plan(), plan_id="legacy-plan")
    path = tmp_path / "budget.json"
    old = PersistentRunBudget(legacy, "0.10", path)
    ticket = old.reserve("llm", 100, 10)
    old.settle(ticket, {"prompt_tokens": 50, "completion_tokens": 5})
    with pytest.raises(ValueError, match="ledger"):
        _budget(path)
    migrated = _budget(path, legacy_plan_ids={"legacy-plan"})
    assert migrated.actual == old.actual and migrated.reserved == old.reserved
    assert json.loads(path.read_text(encoding="utf-8"))["plan_id"] == CHAT_BUDGET_ID
    assert _budget(path).actual == old.actual


def test_budget_events_are_bounded(tmp_path):
    budget = _budget(tmp_path / "budget.json")
    for _ in range(250):
        budget.record_event("llm", usage={"prompt_tokens": 1, "completion_tokens": 1})
    assert len(budget.events) <= 100


def test_runtime_files_move_out_of_venv_preserving_history(private_env):
    old = private_env / ".venv"
    old.mkdir()
    budget = _budget(old / "rag_v2_real_budget.json", legacy_plan_ids=set())
    ticket = budget.reserve("llm", 100, 10)
    budget.settle(ticket, {"prompt_tokens": 50, "completion_tokens": 5})
    (old / "rag_v2_real_queries.jsonl").write_text('{"request_id":"old"}\n', encoding="utf-8")
    chat = api.PrivateFreeChat()
    assert chat.budget.actual == budget.actual
    target = runtime_dir(private_env)
    assert (target / "rag_v2_real_queries.jsonl").read_text(encoding="utf-8").startswith('{"request_id":"old"}')
    assert (old / "rag_v2_real_budget.json").exists()  # The original stays as a backup.
    assert "rag_v2_real_budget.json" in (target / "runtime_migrations.jsonl").read_text(encoding="utf-8")


def test_answer_reports_corpus_status(private_env):
    chat = object.__new__(api.PrivateFreeChat)
    chat.corpus = {"status": "pending_legal_review"}
    chat.budget = SimpleNamespace(actual=Decimal("0"), reserved=Decimal("0"), halted=False)
    chat.question_count = 0
    chat._graph = lambda: SimpleNamespace(invoke=lambda q: {
        "status": "abstained", "answer": "Sin evidencia.", "errors": ["insufficient_evidence"],
        "trace": ["validate", "abstain"], "references": []})
    result = chat.answer("¿Qué requisitos necesito para vender en la vía pública?")
    assert result["corpus_status"] == "pending_legal_review"
    assert (runtime_dir(private_env) / "rag_v2_real_queries.jsonl").exists()
