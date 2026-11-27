"""Local stage 7.3 PDF cotejo. No execution, embeddings, approvals or DB access."""
import argparse
import json
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.rag_v2.ingestion.pdf_review import build_pdf_bundle, export_pdf_bundle, verify_pdf_bundle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--export-review", action="store_true")
    mode.add_argument("--verify", metavar="BUNDLE_PATH")
    args = parser.parse_args(argv)
    if get_settings().rag_engine != "legacy":
        parser.error("RAG_ENGINE must remain legacy")
    if args.verify:
        path = Path(args.verify)
        if not path.is_absolute():
            path = BASE_DIR / path
        _, summary = verify_pdf_bundle(BASE_DIR, path)
    else:
        manifest, summary, files = build_pdf_bundle(BASE_DIR)
        if args.export_review:
            summary = {**summary, "bundle_path": str(export_pdf_bundle(BASE_DIR, manifest, files).relative_to(BASE_DIR))}
    print(json.dumps(summary, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
