from copy import deepcopy
from dataclasses import asdict, replace
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytest.importorskip("pymupdf", reason="Optional local PDF review")

from app.config import BASE_DIR
from app.rag_v2.evaluation import real_corpus as experiment
from app.rag_v2.ingestion.coverage_review import build_coverage_bundle, export_coverage_bundle
from app.rag_v2.orchestration.graph import RAGOrchestrator, _allowed


def forbidden(*args, **kwargs):
    raise AssertionError("No paid clients, DB or network in free tests")


@pytest.fixture(scope="module")
def benchmark(tmp_path_factory):
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("openai.OpenAI", forbidden)
        patch.setattr("psycopg.connect", forbidden)
        patch.setattr("socket.create_connection", forbidden)
        m, _, files = build_coverage_bundle(BASE_DIR)
        path = export_coverage_bundle(tmp_path_factory.mktemp("coverage"), m, files)
        plan, cases, pool = experiment.build_plan(BASE_DIR, path)
        report = experiment.offline(plan, cases, pool)
    return path, plan, cases, pool, report


def test_real_document_cases_pool_and_budget_are_bound(benchmark):
    _, plan, cases, pool, report = benchmark
    assert plan["pool_chunks"] == 95 and len(cases) == 18
    assert sum(c["conclusive"] for c in cases) == 11
    assert plan["embedding_request_upper_bound"] == 13 and plan["llm_request_upper_bound"] == 11
    assert 0 < float(plan["reference_cost_upper_bound_usd"]) < 0.10
    assert all(d["metadata"]["excluded"] and d["metadata"]["legal_review_status"] == "pending_review" for d in pool)
    assert all(c["reference_answer"] is None for c in cases if not c["conclusive"])
    assert all(c["sources"] and c["expected_candidates"] and c["risk"] for c in cases if c["conclusive"])
    assert report["mode"] == "offline_lexical_and_mock_generation"
    assert report["semantic_openai_quality_proven"] is False and report["real_pgvector_execution_proven"] is False


@pytest.mark.parametrize("qid", [f"CA{i:02}" for i in range(1, 19)])
def test_each_controlled_question_retrieves_expected_or_abstains(benchmark, qid):
    _, _, cases, _, report = benchmark
    case = next(c for c in cases if c["id"] == qid)
    result = next(r for r in report["questions"] if r["question_id"] == qid)
    assert result["pass"]
    if case["conclusive"]:
        assert result["expected_retrieval_hit"] and result["reference_passage_in_context"]
        assert result["references"] and result["answer"].startswith(experiment.NOTICE)
        assert all(r["metadata"]["excluded"] and r["metadata"]["experiment_manifest_id"] == report["manifest_id"] for r in result["references"])
    else:
        assert result["status"] == "abstained" and result["references"] == []
        assert result["calls"] == {"embedding": 0, "retrieval": 0, "llm": 0}


def test_ordinary_graph_rejects_same_real_experimental_evidence(benchmark):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    hits = catalog.hits()[:4]
    assert all(not _allowed(h, -1) for h in hits)
    provider = experiment.LocalHashEmbeddings()
    retriever = MagicMock()
    retriever.retrieve.return_value = hits
    generator = MagicMock(side_effect=AssertionError("Must not generate"))
    result = RAGOrchestrator(provider, retriever, generator).invoke(cases[0]["question"])
    assert result["status"] == "abstained" and result["calls"]["llm"] == 0
    assert not generator.generate.called


def test_missing_evidence_abstains_without_generation(benchmark):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    retriever, generator = MagicMock(), MagicMock()
    retriever.retrieve.return_value = []
    result = experiment.ExperimentalGraph(experiment.LocalHashEmbeddings(), retriever, generator, catalog, cases).invoke(cases[0]["question"])
    assert result["status"] == "abstained" and result["calls"]["llm"] == 0
    generator.generate.assert_not_called()


@pytest.mark.parametrize("alteration", ["content", "source_chunk_id", "metadata", "document_metadata"])
def test_retriever_cannot_inject_or_approve_different_evidence(benchmark, alteration):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    hit = catalog.hits()[0]
    change = {"content": hit.content + " forged", "source_chunk_id": "unknown",
              "metadata": {**hit.metadata, "legal_review_status": "approved"},
              "document_metadata": {**hit.document_metadata, "excluded": False}}[alteration]
    hit = replace(hit, **{alteration: change})
    assert not catalog.accepts(hit)
    retriever, generator = MagicMock(), MagicMock()
    retriever.retrieve.return_value = [hit]
    result = experiment.ExperimentalGraph(experiment.LocalHashEmbeddings(), retriever, generator, catalog, cases).invoke(cases[0]["question"])
    assert result["status"] == "abstained"
    generator.generate.assert_not_called()


def test_literal_quote_validator_is_reused_and_rejects_fabrication(benchmark):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    good_case = next(c for c in cases if c["id"] == "CA01")
    hit = next(h for h in catalog.hits() if h.source_chunk_id == good_case["reference_candidate_id"])
    retriever, generator = MagicMock(), MagicMock()
    retriever.retrieve.return_value = [hit]
    generator.generate.return_value = {"sufficient_evidence": True, "excerpts": [{"source_id": "S1", "quote": "Este texto inventado no existe en la ordenanza."}]}
    result = experiment.ExperimentalGraph(experiment.LocalHashEmbeddings(), retriever, generator, catalog, cases).invoke(good_case["question"])
    assert result["status"] == "abstained" and "generation_failed" in result["errors"]


def test_incomplete_legal_parent_is_not_used(benchmark):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    case = next(c for c in cases if c["id"] == "CA05")
    hit = next(h for h in catalog.hits() if h.metadata["article_label"] == "57")
    assert hit.metadata["part_count"] == 3
    retriever, generator = MagicMock(), MagicMock()
    retriever.retrieve.return_value = [hit]
    result = experiment.ExperimentalGraph(experiment.LocalHashEmbeddings(), retriever, generator, catalog, cases).invoke(case["question"])
    assert result["status"] == "abstained" and result["calls"]["llm"] == 0


def test_unknown_question_is_not_an_implicit_new_paid_benchmark(benchmark):
    _, plan, cases, pool, _ = benchmark
    catalog = experiment.Catalog(pool, plan["manifest_id"])
    embeddings, retriever, generator = MagicMock(), MagicMock(), MagicMock()
    result = experiment.ExperimentalGraph(embeddings, retriever, generator, catalog, cases).invoke("una pregunta no registrada")
    assert result["status"] == "abstained"
    embeddings.embed_query.assert_not_called()


def test_changed_pool_or_cases_fail_before_embeddings(benchmark):
    _, plan, cases, pool, _ = benchmark
    provider = MagicMock(side_effect=AssertionError("Must not call"))
    altered = deepcopy(pool)
    altered[0]["page_content"] += " changed"
    with pytest.raises(ValueError, match="differ from the plan"):
        experiment.run_evaluation(plan, cases, altered, provider, experiment.MemoryVectorStore, experiment.LiteralSelector())
    changed = deepcopy(cases)
    changed[0]["conclusive"] = False
    with pytest.raises(ValueError, match="differ from the plan"):
        experiment.run_evaluation(plan, changed, pool, provider, experiment.MemoryVectorStore, experiment.LiteralSelector())
    provider.embed_documents.assert_not_called()


def test_pgvector_adapter_is_read_only_and_keeps_pending_metadata(benchmark):
    _, plan, _, pool, _ = benchmark
    catalog = experiment.Catalog(pool[:1], plan["manifest_id"])
    connect = MagicMock()
    cursor = connect.return_value.__enter__.return_value.cursor.return_value.__enter__.return_value
    hit = catalog.hits()[0]
    row = list(asdict(hit).values())
    row[-1] = 0.1  # pgvector distance, not similarity
    cursor.fetchall.return_value = [row]
    store = experiment.ExperimentalPgStore(catalog, [[1.0] + [0.0] * 1535], connect=connect)
    result = store.search_vector([1.0] + [0.0] * 1535, experiment.SearchOptions())
    calls = cursor.execute.call_args_list
    assert calls[0].args == ("SET TRANSACTION READ ONLY",)
    sql, params = calls[1].args
    assert sql == experiment.EXPERIMENTAL_SQL and "rag_v2.chunks" not in sql and "rag_v2.documents" not in sql
    assert not any(word in sql.upper().split() for word in ["INSERT", "UPDATE", "DELETE", "CREATE", "ALTER", "DROP"])
    assert json.loads(params[0])[0]["metadata"]["excluded"] is True
    assert json.loads(params[0])[0]["metadata"]["legal_review_status"] == "pending_review"
    assert abs(result[0].similarity - 0.9) < 1e-6
    assert catalog.accepts(result[0])


@pytest.mark.parametrize("ack,identity,budget,model", [(False,"same","0.10",experiment.CHAT_MODEL),
    (True,"wrong","0.10",experiment.CHAT_MODEL), (True,"same","1.0",experiment.CHAT_MODEL),
    (True,"same","0.001",experiment.CHAT_MODEL), (True,"same","0.10","other-model")])
def test_paid_entry_rejects_missing_consent_version_or_budget_before_network(benchmark, monkeypatch, ack, identity, budget, model):
    path, plan, cases, pool, _ = benchmark
    monkeypatch.setattr("app.rag_v2.repositories.vector_search._connect", forbidden)
    monkeypatch.setattr("app.rag_v2.embeddings.openai.create_embeddings", forbidden)
    with pytest.raises(ValueError, match="Explicit version"):
        experiment.execute_experimental(BASE_DIR, path, plan, cases, pool,
            manifest_id=plan["manifest_id"] if identity == "same" else identity,
            acknowledged=ack, max_cost_usd=budget, model=model)


def test_evaluation_cli_requires_explicit_ack_before_any_work(monkeypatch):
    from scripts import evaluate_rag_v2_real as cli
    monkeypatch.setattr(cli, "build_plan", forbidden)
    with pytest.raises(SystemExit) as e:
        cli.main(["--bundle", "irrelevant", "--execute-experimental"])
    assert e.value.code == 2


def test_plan_export_is_idempotent_and_preserves_existing_evidence(benchmark, tmp_path):
    from scripts.evaluate_rag_v2_real import export_plan
    _, plan, cases, _, report = benchmark
    path = export_plan(tmp_path, plan, cases, report)
    assert export_plan(tmp_path, plan, cases, report) == path
    (path / "evaluation_plan.json").write_bytes(b"existing evidence")
    with pytest.raises(ValueError, match="Never overwrite"):
        export_plan(tmp_path, plan, cases, report)
