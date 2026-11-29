"""Stage 7.4 coverage review, local only. No ingestion or remote execution."""
import argparse
import json
from pathlib import Path
from app.config import BASE_DIR
from app.rag_v2.ingestion.coverage_review import build_coverage_bundle, export_coverage_bundle, verify_coverage_bundle


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--export-review", action="store_true")
    mode.add_argument("--verify")
    args = parser.parse_args(argv)
    if args.verify:
        _, report = verify_coverage_bundle(BASE_DIR, BASE_DIR / args.verify)
    else:
        manifest, report, files = build_coverage_bundle(BASE_DIR)
        if args.export_review:
            report = {**report, "bundle_path": export_coverage_bundle(BASE_DIR, manifest, files).relative_to(BASE_DIR).as_posix()}
    print(json.dumps(report, ensure_ascii=True, indent=2))


if __name__ == "__main__":
    main()
