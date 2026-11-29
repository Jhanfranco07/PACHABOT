"""Transactional upserts against the inspected stage 3 schema."""
import json

import psycopg
from psycopg.types.json import Jsonb

from app.rag_v2.db import get_database_url
from app.rag_v2.embeddings.openai import MODEL, validate_vectors


class PostgresRepository:
    def __init__(self, connect=None):
        self.connect = connect or (
            lambda: psycopg.connect(get_database_url(), connect_timeout=10)
        )

    def save(self, sources, vectors):
        return self._save(sources, vectors, supersede_missing=True)

    def save_selected(self, sources, vectors):
        """Partial manifest batch: never update chunks absent from the selection."""
        return self._save(sources, vectors, supersede_missing=False)

    def _save(self, sources, vectors, *, supersede_missing):
        chunks = [chunk for source in sources for chunk in source.chunks]
        validate_vectors(vectors, len(chunks))
        count = 0
        # One transaction for the complete corpus; rollback on any error.
        with self.connect() as conn:
            with conn.cursor() as cur:
                # Serialize ingestion runs, including runs with changed sources.
                cur.execute("SELECT pg_advisory_xact_lock(724093201)")
                for source in sources:
                    cur.execute("""
                        INSERT INTO rag_v2.documents
                            (source_key,title,document_type,status,file_sha256,metadata)
                        VALUES (%s,%s,%s,'pending_review',%s,%s)
                        ON CONFLICT (source_key) DO UPDATE SET
                            title=EXCLUDED.title, status=EXCLUDED.status,
                            file_sha256=EXCLUDED.file_sha256, metadata=EXCLUDED.metadata,
                            updated_at=now()
                        RETURNING id
                    """, (source.key, source.title, "legal_source", source.file_sha256,
                          Jsonb({"adapter_version": 1, "legal_review_status": "pending_review"})))
                    document_id = cur.fetchone()[0]
                    # Preserve obsolete chunks for audit, but quarantine them.
                    if supersede_missing:
                        cur.execute("""
                            UPDATE rag_v2.chunks SET excluded=true, requires_review=true,
                                validity_status='pending_review', updated_at=now(),
                                metadata=metadata || '{"superseded_by_ingestion":true}'::jsonb
                            WHERE document_id=%s AND NOT (source_chunk_id=ANY(%s::text[]))
                        """, (document_id, [c.metadata["source_chunk_id"] for c in source.chunks]))
                    for chunk in source.chunks:
                        m = chunk.metadata
                        cur.execute("""
                            INSERT INTO rag_v2.chunks
                              (document_id,source_chunk_id,section_title,article_label,content,
                               embedding,embedding_model,content_sha256,content_type,knowledge_layer,
                               validity_status,requires_review,excluded,retrieval_priority,modified_by,metadata)
                            VALUES (%s,%s,%s,%s,%s,%s::vector,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                            ON CONFLICT (source_chunk_id) DO UPDATE SET
                              document_id=EXCLUDED.document_id,section_title=EXCLUDED.section_title,
                              article_label=EXCLUDED.article_label,content=EXCLUDED.content,
                              embedding=EXCLUDED.embedding,embedding_model=EXCLUDED.embedding_model,
                              content_sha256=EXCLUDED.content_sha256,content_type=EXCLUDED.content_type,
                              knowledge_layer=EXCLUDED.knowledge_layer,validity_status=EXCLUDED.validity_status,
                              requires_review=EXCLUDED.requires_review,excluded=EXCLUDED.excluded,
                              retrieval_priority=EXCLUDED.retrieval_priority,modified_by=EXCLUDED.modified_by,
                              metadata=EXCLUDED.metadata,updated_at=now()
                        """, (document_id, m["source_chunk_id"], m["section_title"], m["article_label"],
                              chunk.page_content, json.dumps([float(v) for v in vectors[count]]), MODEL,
                              m["content_sha256"], m["tipo_contenido"], m["knowledge_layer"],
                              m["validity_status"], m["requires_review"], m["excluded"],
                              m["prioridad_retrieval"], m["modificado_por"], Jsonb(m)))
                        count += 1
        return count
