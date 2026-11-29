"""Stage 7.4 real-document evaluation: offline by default, no ingestion mode."""
import argparse
import json
from pathlib import Path

from app.config import BASE_DIR, get_settings
from app.rag_v2.evaluation.real_corpus import build_plan, offline, execute_experimental, free_preflight, CHAT_MODEL
from app.rag_v2.ingestion.review_manifest import canonical, digest


def export_plan(root, plan, cases, report):
    # Keep the immutable plan's original offline schema. Rich diagnostics belong
    # to unique run exports, never to an existing versioned plan artifact.
    original_fields = ("question_id", "status", "expected_status", "retrieved_candidate_ids",
                       "expected_retrieval_hit", "reference_passage_in_context", "references",
                       "calls", "errors", "answer", "risk", "ordinary_boundary_rejects", "pass")
    report = {**report, "questions": [{key: row[key] for key in original_fields if key in row}
                                      for row in report.get("questions", [])]}
    root = Path(root).resolve()
    target = root / "data/rag_v2_candidates/etapa7_4/evaluation" / ("v1-" + plan["plan_id"][:16])
    if target.resolve() != target:
        raise ValueError("Unsafe evaluation destination")
    files = {"evaluation_plan.json": canonical(plan) + "\n",
             "evaluation_cases.jsonl": "".join(canonical(c) + "\n" for c in cases),
             "offline_report.json": canonical(report) + "\n"}
    files["checksums.json"] = canonical({n: digest(t) for n, t in files.items()}) + "\n"
    for name, text in files.items():
        p = target / name
        if p.is_symlink() or (p.exists() and p.read_bytes() != text.encode("utf-8")):
            raise ValueError("Never overwrite existing experimental evidence")
    target.mkdir(parents=True, exist_ok=True)
    for name, text in files.items():
        p = target / name
        if not p.exists():
            with p.open("xb") as handle:
                handle.write(text.encode("utf-8"))
    return target


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", required=True)
    parser.add_argument("--verification-mode", choices=("historical", "published"), default="historical",
                        help="Historical rebuild or the explicitly separate published-byte snapshot")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--export-plan", action="store_true")
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--preflight-only", action="store_true", help="Free model metadata GETs and read-only SQL; no generation")
    mode.add_argument("--execute-experimental", action="store_true")
    parser.add_argument("--acknowledge-unvalidated", action="store_true")
    parser.add_argument("--manifest-id")
    parser.add_argument("--plan-id")
    parser.add_argument("--max-cost-usd", default="0.10")
    parser.add_argument("--max-context-bytes", type=int, choices=(7000, 8000), default=8000,
                        help="Explicit experimental context limit; must match the selected plan")
    parser.add_argument("--chat-model", default=CHAT_MODEL)
    args = parser.parse_args(argv)
    if get_settings().rag_engine != "legacy":
        parser.error("RAG_ENGINE must remain legacy")
    if args.execute_experimental and (not args.acknowledge_unvalidated or not args.manifest_id or not args.plan_id):
        parser.error("Explicit unvalidated-corpus acknowledgment, manifest ID and plan ID required")
    path = Path(args.bundle)
    if not path.is_absolute():
        path = BASE_DIR / path
    writer = None
    try:
        mode_kwargs = {"verification_mode": "published"} if args.verification_mode == "published" else {}
        if args.max_context_bytes != 8000:
            mode_kwargs["max_context_bytes"] = args.max_context_bytes
        plan, cases, pool = build_plan(BASE_DIR, path, **mode_kwargs)
        if args.dry_run:
            report = plan
        elif args.preflight_only:
            report = free_preflight(plan, pool)
        elif args.execute_experimental:
            from app.rag_v2.evaluation.results import ResultsWriter
            writer = ResultsWriter(BASE_DIR, plan, cases, "paid_experimental")
            report = execute_experimental(BASE_DIR, path, plan, cases, pool,
                manifest_id=args.manifest_id, acknowledged=args.acknowledge_unvalidated,
                max_cost_usd=args.max_cost_usd, model=args.chat_model, plan_id=args.plan_id, progress=writer.checkpoint,
                **mode_kwargs)
        else:
            if args.export_plan:
                report = offline(plan, cases, pool)
            else:
                from app.rag_v2.evaluation.results import ResultsWriter
                writer = ResultsWriter(BASE_DIR, plan, cases, "offline_simulated")
                report = offline(plan, cases, pool, progress=writer.checkpoint)
            if args.export_plan:
                report = {**report, "artifact_path": export_plan(BASE_DIR, plan, cases, report).relative_to(BASE_DIR).as_posix()}
        if writer is not None:
            writer.finalize(report)
            report = {**report, "results_path": writer.path.relative_to(BASE_DIR).as_posix()}
        # Fixed public fields only; no provider errors, connection strings or secrets.
        print(json.dumps({k: v for k, v in report.items() if k != "questions"}, ensure_ascii=True, indent=2))
        if "all_passed" in report and not report["all_passed"]:
            raise SystemExit(2)
    except (Exception, KeyboardInterrupt) as error:
        interrupted = isinstance(error, KeyboardInterrupt)
        if writer is not None:
            try:
                writer.finalize({"all_passed": False, "reason": "controlled_interrupt" if interrupted else "run_failed; raw_exception_omitted"})
            except Exception:
                pass  # Prior checkpoint remains; never repeat paid calls to repair a file.
        print(json.dumps({"status": "rejected", "reason": "evaluation_or_preflight_unavailable", "error_type": type(error).__name__,
                          "results_path": writer.path.relative_to(BASE_DIR).as_posix() if writer is not None else None}))
        raise SystemExit(130 if interrupted else 1) from None


if __name__ == "__main__":
    main()
