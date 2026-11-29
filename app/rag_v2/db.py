"""Conexión de solo lectura para verificar PostgreSQL de PachaBot RAG v2."""
from __future__ import annotations

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / ".env")


def get_database_url() -> str:
    url = os.getenv("RAG_V2_DATABASE_URL", "").strip()
    if not url:
        raise RuntimeError(
            "Falta RAG_V2_DATABASE_URL en el archivo .env. "
            "Copia la URI de Supabase > Connect > Session pooler."
        )
    return url


def check_connection() -> dict:
    """Comprueba conexión, pgvector y tablas sin escribir datos."""
    with psycopg.connect(get_database_url(), connect_timeout=10, options="-c default_transaction_read_only=on") as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database(), current_user, version()")
            database, user, postgres_version = cur.fetchone()
            cur.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
            version_row = cur.fetchone()
            cur.execute("""
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'rag_v2'
                ORDER BY table_name
            """)
            tables = [r[0] for r in cur.fetchall()]
    expected = {"documents", "chunks", "query_logs", "evaluations"}
    missing = sorted(expected - set(tables))
    if not version_row or missing:
        raise RuntimeError(
            f"Esquema no preparado. pgvector={bool(version_row)}; tablas faltantes={missing}"
        )
    return {
        "database": database,
        "role": user,
        "pgvector_version": version_row[0],
        "tables": tables,
        "postgres_version": postgres_version.split(',')[0],
    }
