"""Virtual fixtures reuse production search SQL without persisting any rows."""
import json

from app.rag_v2.repositories.vector_search import (
    SEARCH_SQL, ELIGIBILITY_SQL, _connect, search_parameters, result_from_row,
)
from app.rag_v2.embeddings.openai import MODEL

VIRTUAL_SEARCH_SQL = """
WITH fixture_documents AS (
  SELECT * FROM jsonb_to_recordset(%s::jsonb) AS d(
    id uuid,source_key text,title text,document_type text,document_number text,
    source_url text,status text,metadata jsonb)
), fixture_chunks AS (
  SELECT id,document_id,source_chunk_id,section_title,article_label,content,
    embedding::extensions.vector(1536) AS embedding,embedding_model,content_type,
    knowledge_layer,validity_status,requires_review,excluded,modified_by,metadata
  FROM jsonb_to_recordset(%s::jsonb) AS c(
    id uuid,document_id uuid,source_chunk_id text,section_title text,article_label text,
    content text,embedding text,embedding_model text,content_type text,knowledge_layer text,
    validity_status text,requires_review boolean,excluded boolean,modified_by text,metadata jsonb)
),
""" + SEARCH_SQL.replace("WITH nearest", "nearest", 1).replace(
    "FROM rag_v2.chunks c JOIN rag_v2.documents d", "FROM fixture_chunks c JOIN fixture_documents d")


class VirtualVectorStore:
    """Explicit fixture-only store; no option to weaken the ordinary store."""
    def __init__(self, documents, chunks, connect=None):
        self.documents = documents
        self.chunks = chunks
        self.connect = connect or _connect

    def search_vector(self, vector, options):
        parameters = (json.dumps(self.documents), json.dumps(self.chunks),
                      *search_parameters(vector, options))
        with self.connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute(VIRTUAL_SEARCH_SQL, parameters)
                return [result_from_row(row) for row in cur.fetchall()]


def audit_smoke(connect=None):
    """Only aggregate checks, no remote changes, identifiers or texts in output."""
    with (connect or _connect)() as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("""
                SELECT count(*),count(*) FILTER (WHERE c.excluded AND c.requires_review
                    AND c.validity_status='pending_review' AND d.status='pending_review'),
                    count(*) FILTER (WHERE extensions.vector_dims(c.embedding)=1536
                                     AND c.embedding_model=%s)
                FROM rag_v2.chunks c JOIN rag_v2.documents d ON d.id=c.document_id
                WHERE d.source_key LIKE 'rag-v2-smoke:%%' OR c.source_chunk_id LIKE 'rag-v2-smoke:%%'
            """, (MODEL,))
            total, excluded, dimensions = cur.fetchone()
            cur.execute("""SELECT count(*) FROM rag_v2.chunks c
                JOIN rag_v2.documents d ON d.id=c.document_id
                WHERE (d.source_key LIKE 'rag-v2-smoke:%%' OR c.source_chunk_id LIKE 'rag-v2-smoke:%%')
                AND """ + ELIGIBILITY_SQL, (MODEL,))
            eligible = cur.fetchone()[0]
    if (total, excluded, dimensions, eligible) != (3, 3, 3, 0):
        raise ValueError("Smoke audit did not match the expected quarantined sample")
    return {"smoke_rows": total, "quarantined": excluded,
            "valid_vectors": dimensions, "ordinary_eligible": eligible}
