"""Stage 7 local audit. No paid mode, database connection or vectorization."""
import argparse
import json

from app.config import get_settings, BASE_DIR
from app.rag_v2.ingestion.document_audit import audit, export_candidates


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    modes=parser.add_mutually_exclusive_group()
    modes.add_argument("--dry-run",action="store_true",help="Compute audit without writing any output")
    modes.add_argument("--export-candidates",action="store_true",help="Write only data/rag_v2_candidates/etapa7")
    parser.add_argument("--max-tokens",type=int,default=512)
    parser.add_argument("--overlap-tokens",type=int,default=32)
    args=parser.parse_args(argv)
    try:
        settings=get_settings()
        if settings.rag_engine!="legacy": raise ValueError("RAG_ENGINE must remain legacy")
        from scripts.import_docx_documents import DEFAULT_MAPPINGS
        originals={path.stem:original for path,original in DEFAULT_MAPPINGS.items()}
        report,documents,units=audit(settings,originals=originals,max_tokens=args.max_tokens,overlap_tokens=args.overlap_tokens)
        if args.export_candidates:
            export_candidates(BASE_DIR,report,documents,units)
        summary={"sources":report["sources"],"selected_max_tokens":report['selected_max_tokens'],
                 "selected_overlap_tokens":report['selected_overlap_tokens'],"legacy_statistics":report["legacy"]["statistics"],
                 "legacy_reusable_for_review":report["legacy"]["technical_reuse_candidates"],
                 "legacy_rejected_for_direct_reuse":report["legacy"]["rejected_for_direct_reuse"],
                 "candidate_statistics":report["candidates"]["statistics"],
                 "candidate_decisions":report["candidates"]["decisions"],"blockers":report["blockers"],
                 "sizing_comparison":report["sizing_comparison"],"cost":report["cost"],
                 "ready_for_embedding":0,"exported":args.export_candidates,
                 "remote_calls":0,"source_writes":0}
        print(json.dumps(summary,ensure_ascii=True,indent=2))
    except Exception as error:
        print(f"Auditoria interrumpida ({type(error).__name__}). No se generan embeddings.")
        raise SystemExit(1) from None


if __name__=="__main__": main()
