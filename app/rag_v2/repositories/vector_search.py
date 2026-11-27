"""Read-only cosine search against the inspected Supabase schema.

    The extension lives in `extensions`, not `rag_v2`. Qualified types/operators
    avoid depending on the connection's search_path. No schema or data writes.
"""
import json
from typing import Sequence

import psycopg
from psycopg.conninfo import conninfo_to_dict

from app.rag_v2.db import get_database_url
from app.rag_v2.embeddings.openai import MODEL, validate_vectors
from app.rag_v2.retrieval.contracts import RetrievalResult, SearchOptions

# These fixed predicates also run against virtual fixtures in read-only SQL tests.
# Malformed optional JSON flags fail closed: only JSON false (or missing) passes.
ELIGIBILITY_SQL = """
    d.status = 'active'
    AND c.validity_status = 'active'
    AND c.excluded = false AND c.requires_review = false
    AND d.metadata->>'legal_review_status' = 'approved'
    AND c.metadata->>'legal_review_status' = 'approved'
    AND d.source_key NOT LIKE 'rag-v2-smoke:%%'
    AND c.source_chunk_id NOT LIKE 'rag-v2-smoke:%%'
    AND COALESCE(d.metadata->'integration_probe', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(c.metadata->'integration_probe', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(d.metadata->'exclude_from_retrieval', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(c.metadata->'exclude_from_retrieval', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(d.metadata->'requires_review', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(c.metadata->'requires_review', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(d.metadata->'excluded', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(c.metadata->'excluded', 'false'::jsonb) = 'false'::jsonb
    AND COALESCE(c.metadata->'superseded_by_ingestion', 'false'::jsonb) = 'false'::jsonb
    AND c.embedding IS NOT NULL
    AND c.embedding_model = %s
"""

SEARCH_SQL = """
    WITH nearest AS MATERIALIZED (
        SELECT c.id AS chunk_id,c.document_id,c.source_chunk_id,d.source_key,
               d.title,d.document_type,d.document_number,d.source_url,c.content,
               c.article_label,c.section_title,c.content_type,c.knowledge_layer,
               c.modified_by,c.metadata,d.metadata AS document_metadata,
               c.embedding OPERATOR(extensions.<=>) %s::extensions.vector(1536) AS distance
        FROM rag_v2.chunks c JOIN rag_v2.documents d ON d.id=c.document_id
        WHERE """ + ELIGIBILITY_SQL + """
        ORDER BY c.embedding OPERATOR(extensions.<=>) %s::extensions.vector(1536)
        LIMIT %s
    )
    SELECT * FROM nearest WHERE distance <= %s
    ORDER BY distance ASC, source_chunk_id ASC
"""


class RetrievalUnavailable(RuntimeError):
    """Sanitized boundary error; no DB exception contents or credentials."""


def search_parameters(vector: Sequence[float], options: SearchOptions):
    validate_vectors([vector], 1)
    encoded = json.dumps([float(v) for v in vector], allow_nan=False)
    return (encoded, MODEL, encoded, options.top_k, 1.0 - options.min_similarity)


def _connect():
    url = get_database_url()
    sslmode = conninfo_to_dict(url).get("sslmode", "require")
    if sslmode not in {"require", "verify-ca", "verify-full"}:
        raise ValueError("TLS is required")
    conn = psycopg.connect(url, connect_timeout=10, sslmode=sslmode,
                           options="-c default_transaction_read_only=on -c statement_timeout=15000")
    try:
        # Poolers may not propagate startup options. Enforce per transaction too.
        conn.execute("SET TRANSACTION READ ONLY")
        conn.execute("SET LOCAL statement_timeout = '15s'")
    except Exception:
        conn.close()
        raise
    return conn


def result_from_row(row) -> RetrievalResult:
    values = list(row)
    values[0], values[1] = str(values[0]), str(values[1])
    # Distance can differ minutely from [0, 2] due to float4 roundoff.
    values[-1] = max(-1.0, min(1.0, 1.0 - float(values[-1])))
    return RetrievalResult(*values)


class PostgresVectorStore:
    def __init__(self, connect=None):
        self.connect = connect or _connect

    def search_vector(self, vector: Sequence[float], options: SearchOptions) -> list[RetrievalResult]:
        params = search_parameters(vector, options)  # Invalid inputs never connect.
        try:
            with self.connect() as conn:
                with conn.cursor() as cur:
                    cur.execute("SET TRANSACTION READ ONLY")
                    cur.execute("SET LOCAL statement_timeout = '15s'")
                    # pgvector >=0.8: continue ANN scanning when legal filters reject rows.
                    cur.execute("SET LOCAL hnsw.iterative_scan = 'strict_order'")
                    cur.execute(SEARCH_SQL, params)
                    return [result_from_row(row) for row in cur.fetchall()]
        except Exception:
            raise RetrievalUnavailable("Vector retrieval unavailable; check database configuration and permissions") from None
