"""Stage 7.1 local review bundle. No ingestion, embeddings or remote operations."""
import argparse
import json

from app.config import BASE_DIR,get_settings
from app.rag_v2.ingestion.review_manifest import build_bundle,export_bundle,verify_bundle,verify_ledger


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true")
    modes.add_argument("--export-review",action="store_true")
    modes.add_argument("--verify",metavar="BUNDLE_PATH")
    parser.add_argument("--review-ledger",metavar="JSONL_PATH")
    args=parser.parse_args(argv)
    try:
        if get_settings().rag_engine!="legacy":
            raise ValueError("RAG_ENGINE must remain legacy")
        if args.review_ledger and not args.verify:
            raise ValueError("Verify a review bundle before inspecting human decisions")
        if args.verify:
            manifest,summary=verify_bundle(BASE_DIR,args.verify)
        else:
            manifest,summary,files=build_bundle(BASE_DIR)
            if args.export_review:
                summary={**summary,"bundle_path":str(export_bundle(BASE_DIR,manifest,files).relative_to(BASE_DIR))}
        if args.review_ledger:
            from pathlib import Path
            records=[json.loads(line) for line in Path(args.review_ledger).read_text(encoding="utf-8").splitlines() if line.strip()]
            summary={**summary,"human_ledger":verify_ledger(manifest,records)}
        print(json.dumps(summary,ensure_ascii=True,indent=2))
    except Exception as error:
        print(f"Revision interrumpida ({type(error).__name__}); no se modifica ni habilita el corpus.")
        raise SystemExit(1) from None


if __name__=="__main__": main()
