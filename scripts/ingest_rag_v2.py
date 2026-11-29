"""Preview by default; --execute authorizes paid embeddings and database writes."""
import argparse

from app.config import get_settings
from app.rag_v2.ingestion.adapter import prepare_sources
from app.services.document_service import DOCUMENT_TITLES


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--execute", action="store_true",
                      help="Autoriza llamadas pagadas a OpenAI y escritura en rag_v2")
    args = parser.parse_args(argv)
    try:
        if args.execute:
            print("Ingesta pagada suspendida por la auditoria de etapa 7. "
                  "Revisar candidatos, trazabilidad y aprobaciones antes de conectar la nueva fragmentacion.")
            raise SystemExit(1)
        settings = get_settings()
        sources = prepare_sources(settings)
        total = sum(len(source.chunks) for source in sources)
        print(f"Documentos: {len(sources)}; chunks: {total}")
        for source in sources:
            # Only known public ordinance titles; never arbitrary filenames/text.
            label = DOCUMENT_TITLES.get(source.key, "Documento")
            print(f"  {label} [{source.file_sha256[:12]}]: {len(source.chunks)} chunks")
        print(f"Revision juridica pendiente; excluidos de recuperacion ordinaria: {total}")
        if not args.execute:
            print("DRY-RUN: sin OpenAI, sin conexion ni escritura en Supabase.", flush=True)
            return
        print("EXECUTE: se usara la API pagada de OpenAI: text-embedding-3-small (1536).",
              flush=True)
        from app.rag_v2.db import get_database_url
        from app.rag_v2.embeddings.openai import create_embeddings
        from app.rag_v2.ingestion.pipeline import ingest
        from app.rag_v2.repositories.postgres import PostgresRepository
        get_database_url()  # Fail before incurring embedding costs if not configured.
        count = ingest(sources, create_embeddings(settings.openai_api_key), PostgresRepository())
        print(f"Ingesta completada: {count} chunks.")
    except Exception as error:
        # Neither document contents nor external exception details belong in logs.
        print(f"Ingesta interrumpida ({type(error).__name__}). Revisa configuracion y permisos.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
