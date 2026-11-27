import json
from unittest.mock import MagicMock

import pytest

from app.rag_v2.repositories.vector_search import (
    PostgresVectorStore, RetrievalUnavailable, SEARCH_SQL, search_parameters, result_from_row,
)
from app.rag_v2.retrieval.contracts import SearchOptions
from app.rag_v2.retrieval.service import VectorRetriever


def vector():
    return [1.0] + [0.0] * 1535


def row(distance=0.1):
    return ("chunk-id", "document-id", "norma-001", "licencias", "Norma municipal",
            "TUPA", "123", None, "Texto original", "6", "Licencias", "requisito",
            "normativa", "Ordenanza 123", {"source_trace": ["Ordenanza 123"]},
            {"legal_review_status": "approved"}, distance)


@pytest.mark.parametrize("top_k", [0, -1, 101, 1.5, True, "3"])
def test_invalid_top_k(top_k):
    store = MagicMock()
    with pytest.raises(ValueError):
        VectorRetriever(store).retrieve(vector(), top_k=top_k)
    store.search_vector.assert_not_called()


@pytest.mark.parametrize("threshold", [-1.1, 1.1, float("nan"), float("inf"), True, "0.5"])
def test_invalid_threshold(threshold):
    with pytest.raises(ValueError):
        SearchOptions(min_similarity=threshold)


@pytest.mark.parametrize("query", [[1.0], [0.0] * 1536, [float("nan")] * 1536])
def test_invalid_vectors_do_not_connect(query):
    connect = MagicMock()
    with pytest.raises(ValueError):
        PostgresVectorStore(connect).search_vector(query, SearchOptions())
    connect.assert_not_called()


def test_retriever_delegates_without_embedding_or_global_state():
    store = MagicMock()
    store.search_vector.return_value = [result_from_row(row())]
    result = VectorRetriever(store).retrieve(vector(), top_k=2, min_similarity=0.8)
    store.search_vector.assert_called_once_with(vector(), SearchOptions(2, 0.8))
    assert result[0].similarity == pytest.approx(0.9)


def test_parameterization_and_index_operator_shape():
    params = search_parameters(vector(), SearchOptions(3, 0.75))
    assert len(json.loads(params[0])) == 1536
    assert params[0] == params[2]
    assert params[1] == "text-embedding-3-small"
    assert params[3:] == (3, 0.25)
    assert "OPERATOR(extensions.<=>)" in SEARCH_SQL
    assert "ORDER BY c.embedding OPERATOR" in SEARCH_SQL
    assert "LIMIT %s" in SEARCH_SQL
    assert "SET" not in SEARCH_SQL


@pytest.mark.parametrize("rows", [[], [row()]])
def test_postgres_adapter_read_only_and_metadata(rows):
    conn = MagicMock()
    cursor = conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    cursor.fetchall.return_value = rows
    store = PostgresVectorStore(lambda: conn)
    results = store.search_vector(vector(), SearchOptions())
    calls = cursor.execute.call_args_list
    assert calls[0].args == ("SET TRANSACTION READ ONLY",)
    assert calls[-1].args[0] == SEARCH_SQL
    assert len(results) == len(rows)
    if results:
        hit = results[0]
        assert hit.content == "Texto original"
        assert hit.document_type == "TUPA"
        assert hit.article_label == "6"
        assert hit.modified_by == "Ordenanza 123"
        assert hit.metadata["source_trace"] == ["Ordenanza 123"]
        assert hit.document_metadata["legal_review_status"] == "approved"


def test_database_error_sanitized_and_not_silently_empty():
    connect = MagicMock(side_effect=RuntimeError("SECRET_CONNECTION_AND_QUERY"))
    with pytest.raises(RetrievalUnavailable) as error:
        PostgresVectorStore(connect).search_vector(vector(), SearchOptions())
    assert "SECRET_CONNECTION_AND_QUERY" not in str(error.value)
    assert error.value.__suppress_context__


def test_roundoff_score_clamped():
    assert result_from_row(row(-1e-9)).similarity == 1.0


def test_cosine_threshold_boundaries():
    assert search_parameters(vector(), SearchOptions(1, 1))[-1] == 0
    assert search_parameters(vector(), SearchOptions(1, -1))[-1] == 2


def test_connection_enforces_read_only_even_when_pooler_ignores_startup_options(monkeypatch):
    from app.rag_v2.repositories import vector_search
    conn = MagicMock()
    connect = MagicMock(return_value=conn)
    monkeypatch.setattr(vector_search, "get_database_url", lambda: "postgresql://test:test@localhost/test")
    monkeypatch.setattr(vector_search.psycopg, "connect", connect)
    assert vector_search._connect() is conn
    assert conn.execute.call_args_list[0].args == ("SET TRANSACTION READ ONLY",)
    assert connect.call_args.kwargs["sslmode"] == "require"
