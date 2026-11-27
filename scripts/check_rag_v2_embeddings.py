"""Controlled integration probe; default is an offline preview, never execution."""
import argparse
from math import ceil
import os

from app.config import get_settings
from app.rag_v2.ingestion.adapter import prepare_sources
from app.rag_v2.ingestion.smoke import (
    environment_status, sample_sources, validate_plan, run_probe,
)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true",
                      help="Autoriza una llamada pagada de embeddings y dos upserts de prueba")
    parser.add_argument("--max-chunks", type=int, choices=(1, 2, 3), default=3)
    args = parser.parse_args(argv)
    try:
        settings = get_settings()
        sources = sample_sources(prepare_sources(settings), args.max_chunks)
        chunks, bound = validate_plan(sources)
        status = environment_status(settings, os.getenv("RAG_V2_DATABASE_URL", ""))
        for name, valid in status.items():
            print(f"{name}: {'OK (local)' if valid else 'PENDIENTE'}")
        chars = sum(len(c.page_content) for c in chunks)
        print(f"Muestra aislada: {len(sources)} documentos, {len(chunks)} chunks (maximo 3).")
        print(f"Tokens estimados: ~{ceil(chars / 3)}; cota conservadora: {bound} (limite 3000).")
        print("Modelo text-embedding-3-small; 1536 dimensiones; revision pendiente y excluded=true.")
        if not args.execute:
            print("DRY-RUN: sin conexiones, llamadas OpenAI ni escrituras.")
            return
        if not all(status.values()):
            raise ValueError("Incomplete or unsafe environment")
        print("EXECUTE: API pagada, sin reintentos automaticos; dos upserts aislados.", flush=True)
        import psycopg
        from psycopg.conninfo import conninfo_to_dict
        from app.rag_v2.db import get_database_url
        from app.rag_v2.embeddings.openai import create_embeddings
        from app.rag_v2.repositories.postgres import PostgresRepository
        sslmode = conninfo_to_dict(get_database_url()).get("sslmode", "require")
        # Enforce TLS if unspecified, preserving stricter configured modes.
        connect = lambda: psycopg.connect(get_database_url(), connect_timeout=10,
                                         sslmode=sslmode,
                                         options="-c statement_timeout=15000 -c lock_timeout=5000")
        # Read-only preflight BEFORE paying, using the same secured connection.
        with connect() as conn:
            with conn.cursor() as cur:
                cur.execute("SET TRANSACTION READ ONLY")
                cur.execute("SELECT 1 FROM rag_v2.documents LIMIT 0")
                cur.execute("SELECT embedding::vector(1536) FROM rag_v2.chunks LIMIT 0")
        embeddings = create_embeddings(settings.openai_api_key, max_retries=0,
                                       check_embedding_ctx_length=False)
        count = run_probe(sources, embeddings, PostgresRepository(connect), connect)
        print(f"OK: {count} vectores escritos y leidos; dimensiones, relaciones e idempotencia verificadas.")
    except Exception as error:
        print(f"Prueba interrumpida ({type(error).__name__}); detalles omitidos para proteger datos.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
