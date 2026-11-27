"""Bounded integration probe. No I/O occurs on import or plan construction."""
from copy import deepcopy
import json
import math

from langsmith import tracing_context
from psycopg.conninfo import conninfo_to_dict

from app.rag_v2.embeddings.openai import MODEL, DIMENSIONS, validate_vectors
from app.rag_v2.ingestion.adapter import Source

PREFIX = "rag-v2-smoke:v1:"
MAX_CHUNKS = 3
MAX_TOKEN_BOUND = 3000


def sample_sources(sources, limit=MAX_CHUNKS):
    """One chunk per source first, then round-robin; never mutate the corpus."""
    if type(limit) is not int or not 1 <= limit <= MAX_CHUNKS:
        raise ValueError("Chunk limit must be between 1 and 3")
    selected = {}
    count = 0
    for index in range(max((len(s.chunks) for s in sources), default=0)):
        for source in sources:
            if index >= len(source.chunks):
                continue
            key = PREFIX + source.key
            target = selected.setdefault(key, Source(key, source.title, source.file_sha256, []))
            chunk = deepcopy(source.chunks[index])
            original_id = chunk.metadata["source_chunk_id"]
            chunk.id = PREFIX + original_id
            chunk.metadata.update(
                source_key=key, source_chunk_id=chunk.id,
                original_source_key=source.key, original_source_chunk_id=original_id,
                integration_probe=True, validity_status="pending_review",
                legal_review_status="pending_review", excluded=True, requires_review=True,
            )
            target.chunks.append(chunk)
            count += 1
            if count == limit:
                return list(selected.values())
    return list(selected.values())


def validate_plan(sources):
    chunks = [c for s in sources for c in s.chunks]
    if not 1 <= len(chunks) <= MAX_CHUNKS:
        raise ValueError("Probe requires 1 to 3 chunks")
    ids = [c.metadata["source_chunk_id"] for c in chunks]
    if len(set(ids)) != len(ids) or len({s.key for s in sources}) != len(sources):
        raise ValueError("Duplicate probe keys")
    for source in sources:
        if not source.key.startswith(PREFIX) or not source.chunks:
            raise ValueError("Probe namespace required")
        for chunk in source.chunks:
            m = chunk.metadata
            if (not m["source_chunk_id"].startswith(PREFIX) or m["source_key"] != source.key
                    or not m.get("integration_probe") or not m.get("excluded")
                    or not m.get("requires_review") or m["validity_status"] != "pending_review"):
                raise ValueError("Unsafe probe metadata")
    # BPE tokens cannot exceed UTF-8 bytes for these non-empty string inputs.
    # This avoids downloading tokenizer data during a supposedly offline preview.
    token_bound = sum(len(c.page_content.encode("utf-8")) for c in chunks)
    if token_bound > MAX_TOKEN_BOUND or any(not c.page_content.strip() for c in chunks):
        raise ValueError("Probe exceeds token budget or contains empty text")
    return chunks, token_bound


def environment_status(settings, database_url):
    """Syntax/presence checks only. Return booleans, never credentials."""
    try:
        parsed = conninfo_to_dict(database_url) if database_url.strip() else {}
    except Exception:
        parsed = {}
    return {
        "OPENAI_API_KEY": bool(settings.openai_api_key.strip()),
        "RAG_V2_DATABASE_URL": bool(parsed.get("host") and parsed.get("dbname")
                                    and parsed.get("user") and parsed.get("password")),
        "PostgreSQL_SSL": parsed.get("sslmode", "require") in {"require", "verify-ca", "verify-full"},
        "RAG_ENGINE_legacy": settings.rag_engine == "legacy",
    }


def read_and_verify(sources, vectors, connect):
    """Separate connection verifies committed rows, FKs and float4 round-trip."""
    chunks, _ = validate_plan(sources)
    validate_vectors(vectors, len(chunks))
    expected = {c.metadata["source_chunk_id"]: (c, v) for c, v in zip(chunks, vectors)}
    with connect() as conn:
        with conn.cursor() as cur:
            cur.execute("SET TRANSACTION READ ONLY")
            cur.execute("""
                SELECT c.source_chunk_id,c.id,c.document_id,d.id,d.source_key,
                       c.embedding::text,vector_dims(c.embedding),c.embedding_model,
                       c.content,c.content_sha256,c.validity_status,c.excluded,
                       c.requires_review,d.status,c.metadata
                FROM rag_v2.chunks c
                JOIN rag_v2.documents d ON d.id=c.document_id
                WHERE d.source_key=ANY(%s::text[])
            """, ([s.key for s in sources],))
            rows = cur.fetchall()
    if len(rows) != len(expected) or {r[0] for r in rows} != set(expected):
        raise ValueError("Stored probe row count or relationship mismatch")
    snapshot = {}
    for row in rows:
        key, chunk_id, fk, document_id, source_key, vector, dims, model, text, digest, status, excluded, review, doc_status, metadata = row
        chunk, original_vector = expected[key]
        recovered = json.loads(vector)
        validate_vectors([recovered], 1)
        if (fk != document_id or source_key != chunk.metadata["source_key"]
                or dims != DIMENSIONS or model != MODEL or text != chunk.page_content
                or digest != chunk.metadata["content_sha256"] or status != "pending_review"
                or not excluded or not review or doc_status != "pending_review"
                or metadata != chunk.metadata):
            raise ValueError("Stored probe integrity mismatch")
        if not all(math.isclose(a, b, rel_tol=1e-5, abs_tol=1e-7)
                   for a, b in zip(recovered, original_vector)):
            raise ValueError("Vector round-trip mismatch")
        snapshot[key] = (str(chunk_id), str(document_id))
    return snapshot


def run_probe(sources, embeddings, repository, connect):
    """Caller must authorize first. Exactly one embedding batch; two DB upserts."""
    chunks, _ = validate_plan(sources)
    with tracing_context(enabled=False):
        vectors = embeddings.embed_documents([c.page_content for c in chunks])
    validate_vectors(vectors, len(chunks))
    if repository.save(sources, vectors) != len(chunks):
        raise ValueError("Write count mismatch")
    first = read_and_verify(sources, vectors, connect)
    if repository.save(sources, vectors) != len(chunks):
        raise ValueError("Repeat write count mismatch")
    second = read_and_verify(sources, vectors, connect)
    if first != second:
        raise ValueError("Upsert changed existing row identifiers")
    return len(chunks)
