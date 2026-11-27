"""Stage 7.2: local-only ingestion planning. There is deliberately no --execute."""
import argparse
import json
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.rag_v2.ingestion.manifest_consumer import (
    DEFAULT_BUNDLE, SelectionError, inspect_plan, load_verified, pending_templates,
)
from app.rag_v2.ingestion.review_manifest import canonical, digest


def write_templates(root, bundle_dir):
    manifest,_,_,records,ledger_hash=load_verified(root,bundle_dir,Path(bundle_dir)/"review_template.jsonl")
    reviews="".join(canonical(r)+"\n" for r in records)
    # Bind to the bytes actually exported, independent of future formatting edits.
    authorization=pending_templates(manifest,digest(reviews))
    destination=Path(root)/"data/rag_v2_candidates/etapa7_2"
    if destination.resolve()!=Path(root).resolve()/"data/rag_v2_candidates/etapa7_2":
        raise SelectionError("unsafe_template_destination")
    files={"reviews.pending.jsonl":reviews,
           "authorization.pending.json":json.dumps(authorization,ensure_ascii=False,indent=2)+"\n"}
    for name,text in files.items():
        target=destination/name
        if target.is_symlink() or (target.exists() and target.read_text(encoding="utf-8")!=text):
            raise SelectionError("preserve_existing_review_or_authorization_file")
    destination.mkdir(parents=True,exist_ok=True)
    for name,text in files.items():
        target=destination/name
        if not target.exists():
            with target.open("x",encoding="utf-8",newline="\n") as handle: handle.write(text)
    return destination


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run",action="store_true")
    mode.add_argument("--write-templates",action="store_true",help="Solo plantillas pendientes; no aprueba ni selecciona chunks")
    parser.add_argument("--bundle",default=DEFAULT_BUNDLE)
    parser.add_argument("--reviews",help="Ledger humano JSONL; default: plantilla pendiente del manifiesto")
    parser.add_argument("--authorization",help="Autorizacion separada para IDs y hashes exactos")
    args=parser.parse_args(argv)
    try:
        if get_settings().rag_engine!="legacy":
            raise SelectionError("RAG_ENGINE_must_remain_legacy")
        bundle=Path(args.bundle)
        if not bundle.is_absolute(): bundle=BASE_DIR/bundle
        if args.write_templates:
            if args.reviews or args.authorization:
                raise SelectionError("templates_must_not_modify_human_decisions")
            destination=write_templates(BASE_DIR,bundle)
            print(json.dumps({"pending_templates":str(destination.relative_to(BASE_DIR)),
                              "selected_chunks":0,"automatic_approvals":0,"remote_operations":0}))
            return
        reviews=Path(args.reviews) if args.reviews else bundle/"review_template.jsonl"
        report=inspect_plan(BASE_DIR,bundle,reviews,args.authorization)
        print(json.dumps(report,ensure_ascii=True,indent=2))
        if report.get("blockers"):
            raise SystemExit(2)  # Expected pending authorization; zero operations.
    except SelectionError as error:
        print(json.dumps({"status":"rejected","code":str(error),"remote_operations":0}))
        raise SystemExit(1) from None
    except Exception:
        print(json.dumps({"status":"rejected","code":"invalid_input_or_integrity","remote_operations":0}))
        raise SystemExit(1) from None


if __name__=="__main__": main()
