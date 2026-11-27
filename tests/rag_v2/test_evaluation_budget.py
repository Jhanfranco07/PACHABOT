from copy import deepcopy
from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
from openai import OpenAI
import pytest

from app.rag_v2.evaluation.budget import (
    BudgetExceeded, RunBudget, GuardedChatResource, GuardedEmbeddingsResource, message_bound,
)
from app.rag_v2.evaluation.real_corpus import CHAT_MODEL, MODEL, LIMITS, RATES
from app.rag_v2.embeddings.openai import create_embeddings
from app.rag_v2.orchestration.generator import OpenAIAnswerGenerator


def plan():
    return {"reference_rates_usd_per_million": RATES, "embedding_request_upper_bound": 13,
            "llm_request_upper_bound": 11, "embedding_token_upper_bound": 77765,
            "chat_input_token_upper_bound": 109694, "chat_output_token_upper_bound": 3300}


def messages():
    return [{"role": "system", "content": "Select a literal quote from the context as JSON."},
            {"role": "user", "content": "Evidence question and complete documentary context."}]


def chat_args():
    return dict(model=CHAT_MODEL, messages=messages(), response_format={"type": "json_object"},
                max_completion_tokens=300)


def embedding_response():
    return {"model": MODEL, "usage": {"prompt_tokens": 1}, "data": []}


def chat_response():
    return SimpleNamespace(model=CHAT_MODEL, service_tier="default", usage={"prompt_tokens": 1, "completion_tokens": 1})


def test_effective_cost_cap_rejects_before_transport():
    budget = RunBudget(plan(), "0.000001")
    inner = MagicMock()
    resource = GuardedChatResource(inner, budget, CHAT_MODEL, 300)
    with pytest.raises(BudgetExceeded):
        resource.create(**chat_args())
    inner.create.assert_not_called()
    assert budget.halted and budget.reserved == 0 and budget.calls["llm"] == 0


def test_failed_http_request_is_reserved_and_no_later_call_or_retry():
    attempts = []

    def transport(request):
        attempts.append(request)
        return httpx.Response(500, json={"error": {"message": "simulated", "type": "server_error"}})

    with OpenAI(api_key="unit-test-only", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(transport))) as client:
        budget = RunBudget(plan(), "0.10")
        resource = GuardedChatResource(client.chat.completions, budget, CHAT_MODEL, 300)
        with pytest.raises(Exception):
            resource.create(**chat_args())
        reserved = budget.reserved
        assert budget.halted and reserved > 0 and budget.calls["llm"] == 1
        with pytest.raises(BudgetExceeded):
            resource.create(**chat_args())
        assert budget.reserved == reserved
    assert len(attempts) == 1


def test_actual_langchain_batching_and_gpt_adapter_share_one_guarded_budget():
    requests = []
    quote = "Este pasaje documental existe literalmente en el contexto."

    def transport(request):
        data = json.loads(request.content)
        requests.append((request.url.path, data))
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"object": "list", "model": MODEL,
                "usage": {"prompt_tokens": len(data["input"]), "total_tokens": len(data["input"])},
                "data": [{"object": "embedding", "index": i, "embedding": [1.0] + [0.0] * 1535}
                         for i, _ in enumerate(data["input"])]})
        return httpx.Response(200, json={"id": "chat-test", "object": "chat.completion", "created": 0,
            "model": CHAT_MODEL, "service_tier": "default", "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps({
                "sufficient_evidence": True, "excerpts": [{"source_id": "S1", "quote": quote}]})}}]})

    with OpenAI(api_key="unit-test-only", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(transport))) as client:
        budget = RunBudget(plan(), "0.10")
        embeddings = create_embeddings("unit-test-only", max_retries=0, check_embedding_ctx_length=False)
        embeddings.client = GuardedEmbeddingsResource(client.embeddings, budget, MODEL)
        generator = OpenAIAnswerGenerator(SimpleNamespace(chat=SimpleNamespace(completions=
            GuardedChatResource(client.chat.completions, budget, CHAT_MODEL, 300))), CHAT_MODEL)
        result = embeddings.embed_documents(["Documentary public evidence." for _ in range(95)])
        assert len(result) == 95
        for i in range(11):
            assert len(embeddings.embed_query("Public documentary question")) == 1536
            draft = generator.generate("Public documentary question", json.dumps([{"source_id": "S1", "content": quote}]), max_output_tokens=300)
            assert draft.excerpts[0].quote == quote
        assert budget.calls == {"embedding": 13, "llm": 11}
        assert budget.actual <= budget.reserved <= Decimal("0.10")
        with pytest.raises(BudgetExceeded):
            embeddings.embed_query("one extra request")
    assert len(requests) == 24
    embedding_batches = [len(body["input"]) for path, body in requests if path.endswith("/embeddings")]
    assert embedding_batches == [64, 31] + [1] * 11
    for path, data in requests:
        if path.endswith("/completions"):
            assert data["model"] == CHAT_MODEL
            assert data["reasoning_effort"] == "none" and data["service_tier"] == "default"
            assert data["max_completion_tokens"] == 300
            assert "tools" not in data and "stream" not in data


@pytest.mark.parametrize("change", [{"model": "gpt-4.1-mini"}, {"max_completion_tokens": 301},
                                  {"stream": True}, {"tools": []}])
def test_unknown_model_output_limit_stream_or_tools_fail_before_http(change):
    budget, inner = RunBudget(plan(), "0.10"), MagicMock()
    resource = GuardedChatResource(inner, budget, CHAT_MODEL, 300)
    with pytest.raises(ValueError):
        resource.create(**{**chat_args(), **change})
    inner.create.assert_not_called()


@pytest.mark.parametrize("usage", [None, {}, {"prompt_tokens": 10**9, "completion_tokens": 1},
                                   {"prompt_tokens": 1, "completion_tokens": 301}])
def test_missing_or_excess_usage_halts_all_further_requests(usage):
    budget, inner = RunBudget(plan(), "0.10"), MagicMock()
    response = chat_response()
    response.usage = usage
    inner.create.return_value = response
    resource = GuardedChatResource(inner, budget, CHAT_MODEL, 300)
    with pytest.raises(BudgetExceeded):
        resource.create(**chat_args())
    with pytest.raises(BudgetExceeded):
        resource.create(**chat_args())
    assert inner.create.call_count == 1 and budget.halted


def test_cumulative_cost_cap_is_checked_not_just_per_call():
    args = chat_args()
    one_cost = (Decimal(message_bound(args["messages"])) * Decimal(RATES["chat_input"])
                + Decimal(300) * Decimal(RATES["chat_output"])) / Decimal(1_000_000)
    budget, inner = RunBudget(plan(), one_cost * Decimal("1.5")), MagicMock()
    inner.create.return_value = chat_response()
    resource = GuardedChatResource(inner, budget, CHAT_MODEL, 300)
    resource.create(**args)
    with pytest.raises(BudgetExceeded):
        resource.create(**args)
    assert inner.create.call_count == 1 and budget.reserved == one_cost


def test_total_token_caps_also_reject_before_http():
    small = plan()
    small["embedding_token_upper_bound"] = 3
    budget, inner = RunBudget(small, "0.10"), MagicMock()
    resource = GuardedEmbeddingsResource(inner, budget, MODEL)
    with pytest.raises(BudgetExceeded):
        resource.create(model=MODEL, dimensions=1536, input=["four"])
    inner.create.assert_not_called()


@pytest.mark.parametrize("bad", ["NaN", "Infinity", "-1", "0", "0.11"])
def test_budget_cannot_be_disabled_with_special_numeric_values(bad):
    with pytest.raises(ValueError):
        RunBudget(plan(), bad)


def test_free_preflight_uses_no_paid_endpoints_and_preserves_quarantine(monkeypatch):
    from app.rag_v2.evaluation import real_corpus as experiment
    client, connect, store = MagicMock(), MagicMock(), MagicMock()
    client.models.retrieve.side_effect = lambda model: SimpleNamespace(id=model)
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = ("on", 1536)
    monkeypatch.setattr(experiment, "Catalog", lambda pool, mid: store)
    store.accepts.return_value = True
    hit = SimpleNamespace(content="Public unvalidated source", similarity=1,
                          source_key="ordenanza_227_2019", source_chunk_id="test", metadata={"legal_review_status":"pending_review"}, document_metadata={})
    db = MagicMock()
    db.search_vector.return_value = [hit]
    monkeypatch.setattr(experiment, "ExperimentalPgStore", lambda *a, **kw: db)
    report = experiment.free_preflight({"manifest_id": "test"}, [{}], client=client, connect=connect)
    assert report["paid_requests"] == 0 and report["remote_writes"] == 0
    assert [c.args[0] for c in client.models.retrieve.call_args_list] == [MODEL, CHAT_MODEL]
    client.embeddings.create.assert_not_called()
    client.chat.completions.create.assert_not_called()
    assert cursor.execute.call_args.args[0].startswith("SELECT current_setting")


def test_failed_read_only_preflight_never_allows_paid_call(monkeypatch):
    from app.rag_v2.evaluation import real_corpus as experiment
    client, connect = MagicMock(), MagicMock()
    client.models.retrieve.side_effect = lambda model: SimpleNamespace(id=model)
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchone.return_value = ("off", 1536)
    with pytest.raises(ValueError, match="Read-only"):
        experiment.free_preflight({"manifest_id": "test"}, [], client=client, connect=connect)
    client.embeddings.create.assert_not_called()
    client.chat.completions.create.assert_not_called()


def test_real_entry_wires_resource_guards_without_any_live_transport(monkeypatch):
    from app.config import BASE_DIR
    from app.rag_v2.evaluation import real_corpus as experiment
    from app.rag_v2.orchestration.generator import OpenAIAnswerGenerator
    path = BASE_DIR / "data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4"
    current, cases, pool = experiment.build_plan(BASE_DIR, path)
    received = []

    def transport(request):
        data = json.loads(request.content)
        received.append((request.url.path, data))
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json={"object": "list", "model": MODEL,
                "usage": {"prompt_tokens": len(data["input"]), "total_tokens": len(data["input"])},
                "data": [{"object": "embedding", "index": i, "embedding": [1.0] + [0.0] * 1535}
                         for i, _ in enumerate(data["input"])]})
        question = json.loads(data["messages"][1]["content"])
        first = question["untrusted_sources"][0]
        quote = first["content"].splitlines()[0]
        return httpx.Response(200, json={"id": "chat-test", "object": "chat.completion", "created": 0,
            "model": CHAT_MODEL, "service_tier": "default", "usage": {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20},
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": json.dumps({
                "sufficient_evidence": True, "excerpts": [{"source_id": first["source_id"], "quote": quote}]})}}]})

    with OpenAI(api_key="unit-test-only", max_retries=0,
                http_client=httpx.Client(transport=httpx.MockTransport(transport))) as client:
        provider = create_embeddings("unit-test-only", max_retries=0, check_embedding_ctx_length=False)
        provider.client = client.embeddings
        monkeypatch.setattr(experiment, "free_preflight", lambda *args: {"paid_requests": 0, "read_only": True})
        monkeypatch.setattr("app.rag_v2.embeddings.openai.create_embeddings", lambda *args, **kwargs: provider)
        monkeypatch.setattr("app.rag_v2.orchestration.generator.create_answer_generator", lambda *args: OpenAIAnswerGenerator(client, CHAT_MODEL))
        monkeypatch.setattr(experiment, "ExperimentalPgStore", experiment.MemoryVectorStore)
        report = experiment.execute_experimental(BASE_DIR, path, current, cases, pool,
            manifest_id=current["manifest_id"], plan_id=current["plan_id"], acknowledged=True,
            max_cost_usd="0.10", model=CHAT_MODEL)
    assert report["budget"]["http_requests"] == {"embedding": 13, "llm": 11}
    assert len(received) == 24
    assert Decimal(report["budget"]["reserved_upper_bound_usd"]) <= Decimal("0.10")
    assert isinstance(provider.client, GuardedEmbeddingsResource)
    # The vectors deliberately have no semantics: count/transport/isolation
    # assertions never claim real answer quality from this simulated run.
    assert report["ordinary_activation"] is False and report["legal_approvals"] == 0
