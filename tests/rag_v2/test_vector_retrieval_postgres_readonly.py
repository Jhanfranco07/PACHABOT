"""Opt-in REAL PostgreSQL tests. Every fixture is a CTE, never persisted.

RAG_V2_TEST_READONLY_DB=1 enables these tests. No OpenAI and no DDL/DML.
The production SQL is reused, replacing ONLY FROM's tables with virtual fixtures.
"""
from copy import deepcopy
import json
import os
from uuid import UUID

import pytest

from app.rag_v2.repositories.vector_search import (
    _connect, PostgresVectorStore, SEARCH_SQL, search_parameters, result_from_row,
)
from app.rag_v2.retrieval.contracts import SearchOptions

pytestmark = pytest.mark.skipif(os.getenv("RAG_V2_TEST_READONLY_DB") != "1",
                                reason="Real read-only PostgreSQL tests require explicit opt-in")


def v(x=1, y=0):
    return [x, y] + [0.0] * 1534


from app.rag_v2.evaluation.postgres import VIRTUAL_SEARCH_SQL as FIXTURE_SQL


def fixtures():
    document = dict(id=str(UUID(int=1)), source_key="licencias", title="Licencias municipales",
                    document_type="TUPA", document_number="123", source_url=None,
                    status="active", metadata={"legal_review_status": "approved"})
    chunks = []
    for index, embedding in enumerate([v(), v(0.8, 0.6), v(0, 1), v(-1, 0)]):
        chunks.append(dict(id=str(UUID(int=index + 10)), document_id=document["id"],
            source_chunk_id=f"chunk-{index}", content=f"Texto normativo {index}",
            article_label=str(index + 1), section_title="Licencias",
            embedding=json.dumps(embedding), embedding_model="text-embedding-3-small",
            content_type="requisito", knowledge_layer="normativa", validity_status="active",
            requires_review=False, excluded=False, modified_by="Ordenanza 123",
            metadata={"legal_review_status": "approved", "source_trace": ["Ordenanza 123"]}))
    return [document], chunks


def search(cur, documents, chunks, top_k=4, threshold=-1):
    cur.execute(FIXTURE_SQL, (json.dumps(documents), json.dumps(chunks),
                             *search_parameters(v(), SearchOptions(top_k, threshold))))
    return [result_from_row(r) for r in cur.fetchall()]


def test_real_sql_ranking_threshold_top_k_and_metadata():
    documents, chunks = fixtures()
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SHOW transaction_read_only")
            assert cur.fetchone()[0] == "on"
            results = search(cur, documents, chunks)
            assert [r.source_chunk_id for r in results] == [f"chunk-{i}" for i in range(4)]
            assert [r.similarity for r in results] == pytest.approx([1, 0.8, 0, -1], abs=1e-6)
            assert len(search(cur, documents, chunks, top_k=2)) == 2
            assert len(search(cur, documents, chunks, threshold=0.9)) == 1
            assert len(search(cur, documents, chunks, threshold=0.5)) == 2
            assert len(search(cur, documents, chunks, threshold=1)) == 1
            assert search(cur, documents, [], threshold=0.5) == []
            assert search(cur, documents, chunks[2:], threshold=0.9) == []
            assert results[0].content == "Texto normativo 0"
            assert results[0].document_type == "TUPA"
            assert results[0].metadata["source_trace"] == ["Ordenanza 123"]


def test_real_sql_document_safety_filters():
    cases = [
        ("d", "status", "pending_review"), ("d", "status", "historical"),
        ("d", "status", "repealed"), ("d", "metadata", {"vigencia": "vigente"}),
        ("d", "source_key", "rag-v2-smoke:v1:source"),
        ("c", "validity_status", "pending_review"), ("c", "validity_status", "historical"),
        ("c", "validity_status", "modified"), ("c", "validity_status", "repealed"),
        ("c", "excluded", True), ("c", "requires_review", True),
        ("c", "metadata", {"vigencia": "vigente"}),
        ("c", "source_chunk_id", "rag-v2-smoke:v1:chunk"),
        ("c", "embedding", None), ("c", "embedding_model", "another-model"),
    ]
    for target in ["c", "d"]:
        for flag in ["exclude_from_retrieval", "requires_review", "excluded", "integration_probe"]:
            for value in [True, "false", None]:
                cases.append((target, "metadata", {"legal_review_status": "approved", flag: value}))
    cases.append(("c", "metadata", {"legal_review_status": "approved", "superseded_by_ingestion": True}))
    with _connect() as conn:
        with conn.cursor() as cur:
            for target, field, value in cases:
                documents, chunks = fixtures()
                chunks = chunks[:1]
                record = documents[0] if target == "d" else chunks[0]
                record[field] = deepcopy(value)
                assert search(cur, documents, chunks) == [], (target, field)


def test_real_existing_schema_and_production_query():
    with _connect() as conn:
        with conn.cursor() as cur:
            cur.execute("""SELECT format_type(a.atttypid,a.atttypmod)
                FROM pg_attribute a WHERE a.attrelid='rag_v2.chunks'::regclass AND a.attname='embedding'""")
            assert cur.fetchone()[0] in {"vector(1536)", "extensions.vector(1536)"}
            cur.execute("""SELECT indexdef FROM pg_indexes WHERE schemaname='rag_v2'
                AND tablename='chunks' AND indexname='rag_v2_chunks_embedding_hnsw_idx'""")
            definition = cur.fetchone()[0]
            assert "hnsw" in definition and "vector_cosine_ops" in definition
            cur.execute("EXPLAIN (FORMAT JSON) " + SEARCH_SQL, search_parameters(v(), SearchOptions(1)))
            assert cur.fetchone()[0][0]["Plan"]
    # Actual application adapter against existing tables, never a synthetic insert.
    results = PostgresVectorStore().search_vector(v(), SearchOptions(1))
    assert len(results) <= 1
    # Empty tables legitimately return []; do not infer positive recall from that.
