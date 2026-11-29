"""Explicit local test suites. No provider calls or corpus generation."""

import argparse
from pathlib import Path
import subprocess
import sys

from app.config import BASE_DIR


PORTABLE = (
    "test_connection_diagnostics.py", "test_document_audit.py", "test_embedding_probe.py",
    "test_evaluation_budget.py", "test_evaluation_results.py", "test_experimental_context_plan.py",
    "test_experimental_selection_local.py", "test_graph.py", "test_ingestion.py",
    "test_legacy_reconstruction_local.py", "test_post_real03_generation.py", "test_private_api.py",
    "test_private_simulator.py", "test_private_demo.py", "test_original_simulator_private.py",
    "test_persistent_private_budget.py",
    "test_private_conversation.py", "test_private_citizen_generation.py", "test_private_hybrid.py",
    "test_private_procedure_retrieval.py",
    "test_semantic_robustness.py",
    "test_private_repair.py", "test_private_claim_golden.py", "test_private_multiturn.py",
    "test_private_chat_runtime.py", "test_private_answers.py", "test_private_citizen_page.py",
    "test_private_cap4_fixes.py",
    "test_published_snapshot.py", "test_semantic_evaluation.py", "test_tls_strict_probe.py",
    "test_vector_retrieval.py", "test_vector_retrieval_postgres_readonly.py",
)
HISTORICAL = (
    "test_coverage_review.py", "test_manifest_consumer.py", "test_pdf_review.py",
    "test_real_corpus_evaluation.py", "test_review_manifest.py",
)
HISTORICAL_NODES = (
    "tests/rag_v2/test_evaluation_budget.py::test_real_entry_wires_resource_guards_without_any_live_transport",
    "tests/rag_v2/test_evaluation_results.py::test_real_offline_export_preserves_original_approval_results",
)
INTEGRATION = (
    "tests/test_retrieval.py", "tests/test_document_service.py", "tests/test_web_simulator.py",
    "tests/test_assistant_conversation.py", "tests/rag_v2/test_local_entrypoint_isolation.py",
    "tests/rag_v2/test_private_api.py", "tests/rag_v2/test_private_simulator.py",
)


def suite_args(suite):
    if suite == "portable":
        return ([f"tests/rag_v2/{name}" for name in PORTABLE]
                + ["tests/test_retrieval.py", "tests/test_document_service.py"]
                + [f"--deselect={node}" for node in HISTORICAL_NODES])
    if suite == "integration":
        return list(INTEGRATION)
    if suite == "historical":
        return ([f"tests/rag_v2/{name}" for name in HISTORICAL] + list(HISTORICAL_NODES))
    raise ValueError("Unknown suite")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("portable", "integration", "historical"))
    args = parser.parse_args(argv)
    if args.suite == "historical" and not (BASE_DIR / ".venv/stage7_protected_hashes.json").is_file():
        print("BLOQUEADA: falta la línea base histórica original de 45 archivos.", file=sys.stderr)
        return 2
    return subprocess.call([sys.executable, "-m", "pytest", "-q", *suite_args(args.suite)], cwd=BASE_DIR)


if __name__ == "__main__":
    raise SystemExit(main())
