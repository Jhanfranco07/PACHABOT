"""Historical synthetic benchmark. Paid execution retired; current corpus is comercio ambulatorio."""
import argparse
import json

from app.config import get_settings
from app.rag_v2.evaluation.semantic import plan, QUESTIONS, evaluate
from app.rag_v2.retrieval.contracts import SearchOptions


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run", action="store_true")
    modes.add_argument("--audit-only", action="store_true", help="Solo lectura remota, sin OpenAI")
    modes.add_argument("--execute", action="store_true", help="Retirado: no ejecuta llamadas pagadas con fixtures historicos")
    parser.add_argument("--min-similarity", type=float, default=0.35)
    args = parser.parse_args(argv)
    try:
        if args.execute:
            print("Evaluacion sintetica historica retirada de ejecucion pagada. "
                  "Las proximas evaluaciones deben usar el corpus existente de comercio ambulatorio.")
            raise SystemExit(1)
        SearchOptions(2, args.min_similarity)
        print("PLAN HISTORICO de fixtures sinteticos; no representa el corpus municipal incorporado.")
        settings = get_settings()
        if settings.rag_engine != "legacy":
            raise ValueError("RAG_ENGINE must remain legacy")
        _, budget = plan()
        print(json.dumps({"mode": "execute" if args.execute else "audit" if args.audit_only else "dry-run",
                          "budget": budget, "queries": [{"id": q.key, "text": q.text,
                          "expected": q.expected} for q in QUESTIONS]}, ensure_ascii=True))
        if not args.execute and not args.audit_only:
            print("DRY-RUN: sin OpenAI, conexiones o escrituras remotas.")
            return
        from app.rag_v2.evaluation.postgres import VirtualVectorStore, audit_smoke
        if args.audit_only:
            print(json.dumps(audit_smoke()))
            return
        if not settings.openai_api_key.strip():
            raise ValueError("OPENAI_API_KEY required")
        # Read-only preflight before constructing the paid provider.
        audit_result = audit_smoke()
        from app.rag_v2.embeddings.openai import create_embeddings
        from app.rag_v2.repositories.vector_search import PostgresVectorStore
        print("EXECUTE: 9 textos, una tanda OpenAI sin reintentos; PostgreSQL solo lectura.", flush=True)
        provider = create_embeddings(settings.openai_api_key, max_retries=0, check_embedding_ctx_length=False)
        report = evaluate(provider, VirtualVectorStore, PostgresVectorStore(), lambda: audit_result,
                          threshold=args.min_similarity)
        print(json.dumps(report, ensure_ascii=True))
        if not report["semantic_pass"]:
            raise SystemExit(2)  # Technical success is NOT semantic quality success.
    except Exception as error:
        print(f"Evaluacion interrumpida ({type(error).__name__}); detalles sensibles omitidos.")
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
