"""Run from the repository root: python -m scripts.check_rag_v2_db."""
import argparse
import json
from app.rag_v2.db import check_connection


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--diagnose", action="store_true", help="Sanitized DNS/TCP/TLS and read-only evaluation connector diagnostics")
    args = parser.parse_args(argv)
    if args.diagnose:
        from app.config import BASE_DIR
        from app.rag_v2.connection_diagnostics import diagnose
        try:
            report = diagnose(BASE_DIR)
        except Exception as error:
            from app.rag_v2.connection_diagnostics import error_summary
            report = {"postgres_preflight_ok": False, "error": error_summary(error), "paid_requests": 0, "remote_writes": 0}
        print(json.dumps(report, ensure_ascii=True, indent=2))
        if not report["postgres_preflight_ok"]:
            raise SystemExit(1)
        return
    try:
        info = check_connection()
    except Exception as error:
        # Driver messages can contain connection details. Never print them.
        if type(error) is RuntimeError:
            print(f"Conexion RAG v2 fallida: {error}")
        else:
            print(
                f"Conexion RAG v2 fallida ({type(error).__name__}). "
                "Revisa la URI, credenciales, SSL, permisos y conectividad. "
                "Los detalles se omiten para proteger secretos."
            )
        raise SystemExit(1) from None
    print("PachaBot RAG v2: conexion OK")
    print("Base:", info["database"])
    print("Usuario:", info["role"])
    print("PostgreSQL:", info["postgres_version"])
    print("pgvector:", info["pgvector_version"])
    print("Tablas:", ", ".join(info["tables"]))


if __name__ == "__main__":
    main()
