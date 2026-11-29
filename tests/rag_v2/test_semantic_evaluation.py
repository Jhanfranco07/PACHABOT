import math
import os
from unittest.mock import MagicMock

import pytest

from app.config import Settings
from app.rag_v2.evaluation import semantic
from app.rag_v2.evaluation.postgres import VirtualVectorStore, audit_smoke
from app.rag_v2.repositories.vector_search import result_from_row
from scripts import evaluate_rag_v2_semantics as cli


class DeterministicEmbeddings:
    def __init__(self):
        self.calls = 0

    def embed_documents(self, texts):
        self.calls += 1
        assert len(texts) == 9
        vectors = []
        for index in [0, 1, 2, 3, 0, 1, 2, 3, 4]:
            vector = [0.0] * 1536
            vector[index] = 1.0
            vectors.append(vector)
        return vectors


class SimulatedStore:
    """Pure deterministic ranking double, not a PostgreSQL integration."""
    def __init__(self, documents, chunks):
        self.documents, self.chunks = documents, chunks

    def search_vector(self, vector, options):
        import json
        hits = []
        for d, c in zip(self.documents, self.chunks):
            v = json.loads(c["embedding"])
            score = sum(a * b for a, b in zip(vector, v)) / (
                math.sqrt(sum(a*a for a in vector)) * math.sqrt(sum(b*b for b in v)))
            if score >= options.min_similarity:
                hits.append(result_from_row((c["id"], c["document_id"], c["source_chunk_id"],
                    d["source_key"], d["title"], d["document_type"], d["document_number"],
                    d["source_url"], c["content"], c["article_label"], c["section_title"],
                    c["content_type"], c["knowledge_layer"], c["modified_by"],
                    c["metadata"], d["metadata"], 1-score)))
        return sorted(hits, key=lambda r: (-r.similarity, r.source_chunk_id))[:options.top_k]


def test_fixed_budget_counts_documents_as_well_as_questions():
    texts, budget = semantic.plan()
    assert len(texts) == 9 <= semantic.MAX_INPUTS
    assert budget["questions"] == 5 and budget["corpus_chunks"] == 4
    assert budget["token_upper_bound"] <= 6000


def test_oversized_plan_never_calls_paid_provider(monkeypatch):
    monkeypatch.setattr(semantic, "QUESTIONS", semantic.QUESTIONS * 2)
    provider, audit = MagicMock(), MagicMock()
    with pytest.raises(ValueError):
        semantic.evaluate(provider, MagicMock(), MagicMock(), audit)
    provider.embed_documents.assert_not_called()
    audit.assert_not_called()


def test_complete_simulated_evaluation_one_batch():
    provider, ordinary = DeterministicEmbeddings(), MagicMock()
    ordinary.search_vector.return_value = []
    result = semantic.evaluate(provider, SimulatedStore, ordinary, lambda: {"ordinary_eligible": 0})
    assert provider.calls == 1
    assert result["technical_pass"] and result["semantic_pass"]
    assert len(result["queries"]) == 5
    assert result["queries"][-1]["threshold_hits"] == []
    assert ordinary.search_vector.call_count == 5


def test_semantic_failure_is_distinct_from_technical_failure():
    class WrongSemantics(DeterministicEmbeddings):
        def embed_documents(self, texts):
            vectors = super().embed_documents(texts)
            vectors[4], vectors[5] = vectors[5], vectors[4]
            return vectors
    ordinary = MagicMock()
    ordinary.search_vector.return_value = []
    result = semantic.evaluate(WrongSemantics(), SimulatedStore, ordinary, lambda: {})
    assert result["technical_pass"] and not result["semantic_pass"]


def test_quarantine_audit_failure_prevents_paid_call():
    provider = MagicMock()
    audit = MagicMock(side_effect=ValueError("quarantine changed"))
    with pytest.raises(ValueError):
        semantic.evaluate(provider, MagicMock(), MagicMock(), audit)
    provider.embed_documents.assert_not_called()


def test_bad_vectors_prevent_virtual_search():
    provider, factory = MagicMock(), MagicMock()
    provider.embed_documents.return_value = [[1.0]] * 9
    with pytest.raises(ValueError):
        semantic.evaluate(provider, factory, MagicMock(), lambda: {})
    factory.assert_not_called()


def test_virtual_reference_and_isolation_checks():
    ordinary = MagicMock()
    docs, chunks = semantic.virtual_corpus(DeterministicEmbeddings().embed_documents([""]*9)[:4])
    ordinary.search_vector.return_value = SimulatedStore(docs, chunks).search_vector(
        [1.0]+[0.0]*1535, semantic.SearchOptions())
    with pytest.raises(ValueError, match="Isolation"):
        semantic.evaluate(DeterministicEmbeddings(), SimulatedStore, ordinary, lambda: {})


@pytest.mark.parametrize("counts", [(3, 3, 3, 0), (3, 2, 3, 0), (3, 3, 3, 1), (0, 0, 0, 0)])
def test_smoke_audit_is_fail_closed(counts):
    connection = MagicMock()
    cur = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchone.side_effect = [counts[:3], (counts[3],)]
    if counts == (3, 3, 3, 0):
        assert audit_smoke(lambda: connection)["ordinary_eligible"] == 0
    else:
        with pytest.raises(ValueError):
            audit_smoke(lambda: connection)
    assert cur.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)


@pytest.mark.parametrize("args", [[], ["--dry-run"]])
def test_cli_preview_never_connects_or_embeds(monkeypatch, capsys, args):
    monkeypatch.setattr(cli, "get_settings", lambda: Settings(rag_engine="legacy"))
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected external I/O")
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create", forbidden)
    cli.main(args)
    assert "DRY-RUN" in capsys.readouterr().out


def test_virtual_store_parameterized_and_readonly():
    connection = MagicMock()
    cursor = connection.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = []
    store = VirtualVectorStore([], [], lambda: connection)
    assert store.search_vector([1.0]+[0.0]*1535, semantic.SearchOptions()) == []
    assert cursor.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)
    sql, parameters = cursor.execute.call_args.args
    assert "jsonb_to_recordset(%s::jsonb)" in sql and parameters[0:2] == ("[]", "[]")


def test_historical_paid_evaluation_cannot_execute(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("Retired benchmark attempted external I/O")
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create", forbidden)
    with pytest.raises(SystemExit) as error:
        cli.main(["--execute"])
    assert error.value.code == 1
    assert "historica retirada" in capsys.readouterr().out


@pytest.mark.skipif(os.getenv("RAG_V2_TEST_READONLY_DB") != "1", reason="Real read-only PostgreSQL opt-in")
def test_real_postgres_evaluation_with_free_deterministic_vectors():
    from app.rag_v2.repositories.vector_search import PostgresVectorStore
    report = semantic.evaluate(DeterministicEmbeddings(), VirtualVectorStore,
                               PostgresVectorStore(), audit_smoke)
    assert report["technical_pass"] and report["semantic_pass"]
    # Semantic pass here is expected for artificial orthogonal vectors; it does
    # not establish semantic quality of OpenAI embeddings or actual regulations.
