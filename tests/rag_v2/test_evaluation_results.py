from copy import deepcopy
import csv
import hashlib
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from app.rag_v2.evaluation.results import ResultsWriter


@pytest.fixture
def sample():
    plan = {"manifest_id": "a" * 64, "plan_id": "b" * 64}
    cases = [{"id": "CA01", "question": '¿Qué dice "la norma"?\nSegunda línea.', "conclusive": True,
              "expected_status": "answered", "expected_candidates": ["chunk-1"], "reference_answer": "Literal documentary passage.",
              "related_candidates": [], "risk": "experimental", "sources": []},
             {"id": "CA02", "question": "Pregunta sin respaldo", "conclusive": False,
              "expected_status": "abstained", "expected_candidates": [], "reference_answer": None, "risk": "incomplete"}]
    row = {"question_id": "CA01", "status": "answered", "answer": "Literal documentary passage.", "pass": True,
           "citations": [{"source_id": "S1", "quote": "Literal documentary passage.", "literal_in_context": True, "source_exists": True}],
           "retrieved_chunks": [{"source_chunk_id": "chunk-1", "content": "Literal documentary passage.",
                                 "metadata": {"legal_review_status": "pending_review", "excluded": True}}],
           "references": [], "context_sources": [{"source_id": "S1", "content": "Literal documentary passage."}],
           "expected_retrieval_hit": True, "reference_passage_in_context": True, "ordinary_boundary_rejects": True,
           "failure_reasons": [], "errors": [], "graph_trace": ["validate", "generate"],
           "calls": {"embedding": 1, "retrieval": 1, "llm": 1}}
    return plan, cases, row


def test_checkpoint_survives_and_unexecuted_cases_are_not_fabricated(tmp_path, sample):
    plan, cases, row = sample
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    before = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    assert before["unexecuted_case_ids"] == ["CA01", "CA02"]
    writer.checkpoint({"questions": [row]})
    data = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    assert data["summary"]["status"] == "running"
    assert data["cases"][0]["executed"] and data["cases"][0]["passed"]
    assert data["cases"][1]["executed"] is False and data["cases"][1]["passed"] is None
    assert data["unexecuted_case_ids"] == ["CA02"]


def test_json_csv_fields_quotes_unicode_and_checksums_roundtrip(tmp_path, sample):
    plan, cases, row = sample
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    second = {"question_id": "CA02", "status": "abstained", "answer": "No evidence", "pass": True,
              "errors": ["controlled_case_non_conclusive_or_unknown"], "failure_reasons": []}
    writer.finalize({"questions": [row, second], "passed": 2, "total": 2, "all_passed": True})
    data = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    with (writer.path / "evaluation_results.csv").open(encoding="utf-8-sig", newline="") as handle:
        csvrows = list(csv.DictReader(handle))
    assert len(csvrows) == 2
    assert csvrows[0]["question"] == cases[0]["question"]
    assert json.loads(csvrows[0]["retrieved_chunks"]) == data["cases"][0]["retrieved_chunks"]
    assert json.loads(csvrows[0]["citations"])[0]["quote"] == row["citations"][0]["quote"]
    assert data["summary"]["status"] == "completed" and data["mode"] == "offline_simulated"
    checksums = json.loads((writer.path / "checksums.json").read_text())
    assert set(checksums) == {"evaluation_results.json", "evaluation_results.csv", "execution_summary.json"}
    assert all(hashlib.sha256((writer.path / n).read_bytes()).hexdigest() == h for n, h in checksums.items())
    summary = json.loads((writer.path / "execution_summary.json").read_text(encoding="utf-8"))
    assert summary["completed_cases"] == 2 and summary["passed_cases"] == 2


def test_failure_reasons_and_completion_failure_are_saved_without_regrading(tmp_path, sample):
    plan, cases, row = sample
    row.update(status="abstained", answer="No evidence", **{"pass": False},
               failure_reasons=["unexpected_graph_status", "generation_failed"], errors=["generation_failed"],
               request_diagnostics=[{"kind": "llm", "finish_reason": "length", "usage": {"prompt_tokens": 40, "completion_tokens": 300}}])
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    writer.checkpoint({"questions": [row]})
    writer.finalize({"all_passed": False, "reason": "stopped"})
    data = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    assert data["cases"][0]["passed"] is False
    assert data["cases"][0]["failure_reasons"] == row["failure_reasons"]
    assert data["cases"][0]["request_diagnostics"][0]["finish_reason"] == "length"
    assert data["summary"]["status"] == "interrupted_or_failed"


def test_private_metadata_and_secret_patterns_never_enter_reports(tmp_path, sample):
    plan, cases, row = sample
    row["retrieved_chunks"][0]["source_url"] = "postgresql://user:CANARY_PASSWORD@private.invalid/db"
    row["retrieved_chunks"][0]["metadata"]["api_key"] = "CANARY_PRIVATE_METADATA"
    row["calls"]["password"] = "CANARY_PRIVATE_CALLS"
    row["answer"] = "postgresql://user:CANARY_URI@private.invalid/db OPENAI_API_KEY=CANARY_API Bearer CANARY_BEARER sk-proj-CANARY_LONG_SECRET_VALUE"
    row["request_diagnostics"] = [{"kind": "llm", "usage": {"prompt_tokens": 4, "api_key": "CANARY_PRIVATE_USAGE"}, "headers": "CANARY_HEADERS"}]
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    writer.finalize({"questions": [row], "all_passed": False, "connection_string": "CANARY_CONFIG"})
    for name in ["evaluation_results.json", "evaluation_results.csv", "execution_summary.json"]:
        text = (writer.path / name).read_text(encoding="utf-8-sig")
        assert "CANARY" not in text
        if name != "execution_summary.json":
            assert "[REDACTED" in text


def test_unique_runs_and_finalized_files_are_preserved(tmp_path, sample):
    plan, cases, row = sample
    first = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    first.finalize({"questions": [row], "all_passed": False})
    original = (first.path / "evaluation_results.json").read_bytes()
    second = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    assert second.path != first.path
    first.finalize({"all_passed": True})
    assert (first.path / "evaluation_results.json").read_bytes() == original
    with pytest.raises(ValueError, match="immutable"):
        first.checkpoint({"questions": []})


def test_csv_formula_prefix_is_escaped_without_changing_json_question(tmp_path, sample):
    plan, cases, row = sample
    cases[0]["question"] = "=1+1"
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    writer.finalize({"questions": [row], "all_passed": False})
    with (writer.path / "evaluation_results.csv").open(encoding="utf-8-sig", newline="") as handle:
        item = next(csv.DictReader(handle))
    assert item["question"] == "'=1+1"
    assert json.loads((writer.path / "evaluation_results.json").read_text())["cases"][0]["question"] == "=1+1"


def test_cli_auto_exports_failed_evaluation_before_nonzero_exit(tmp_path, sample, monkeypatch, capsys):
    from scripts import evaluate_rag_v2_real as cli
    plan, cases, row = sample
    monkeypatch.setattr(cli, "BASE_DIR", tmp_path)
    monkeypatch.setattr(cli, "build_plan", lambda *args: (plan, cases, []))

    def fake_execution(*args, **kwargs):
        failed = {**row, "pass": False, "failure_reasons": ["expected_candidate_not_retrieved"]}
        kwargs["progress"]({"questions": [failed]})
        return {"questions": [failed], "passed": 0, "total": 1, "all_passed": False}

    monkeypatch.setattr(cli, "execute_experimental", fake_execution)
    with pytest.raises(SystemExit) as error:
        cli.main(["--bundle", "fixture", "--execute-experimental", "--acknowledge-unvalidated", "--manifest-id", plan["manifest_id"], "--plan-id", plan["plan_id"]])
    assert error.value.code == 2
    output = json.loads(capsys.readouterr().out)
    data = json.loads((tmp_path / output["results_path"] / "evaluation_results.json").read_text(encoding="utf-8"))
    assert data["mode"] == "paid_experimental"  # Stubbed execution; no real transport.
    assert data["cases"][0]["passed"] is False and data["cases"][1]["executed"] is False


def test_output_destination_failure_prevents_paid_entry(tmp_path, sample, monkeypatch, capsys):
    from scripts import evaluate_rag_v2_real as cli
    from app.rag_v2.evaluation import results
    plan, cases, _ = sample
    monkeypatch.setattr(cli, "BASE_DIR", tmp_path)
    monkeypatch.setattr(cli, "build_plan", lambda *args: (plan, cases, []))
    def fail(*args, **kwargs):
        raise OSError("sensitive driver message must not be printed")
    monkeypatch.setattr(results, "ResultsWriter", fail)
    paid = MagicMock()
    monkeypatch.setattr(cli, "execute_experimental", paid)
    with pytest.raises(SystemExit) as error:
        cli.main(["--bundle", "fixture", "--execute-experimental", "--acknowledge-unvalidated", "--manifest-id", plan["manifest_id"], "--plan-id", plan["plan_id"]])
    assert error.value.code == 1 and "sensitive" not in capsys.readouterr().out
    paid.assert_not_called()


def test_real_offline_export_preserves_original_approval_results(tmp_path, monkeypatch):
    pytest.importorskip("pymupdf")
    from app.config import BASE_DIR
    from app.rag_v2.evaluation import real_corpus as experiment
    def forbidden(*args, **kwargs):
        raise AssertionError("No network or paid calls")
    monkeypatch.setattr("openai.OpenAI", forbidden)
    monkeypatch.setattr("psycopg.connect", forbidden)
    monkeypatch.setattr("socket.create_connection", forbidden)
    bundle = BASE_DIR / "data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4"
    plan, cases, pool = experiment.build_plan(BASE_DIR, bundle)
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    report = experiment.offline(plan, cases, pool, progress=writer.checkpoint)
    writer.finalize(report)
    previous = json.loads((BASE_DIR / "data/rag_v2_candidates/etapa7_4/evaluation/v1-9f6dd712cd415162/offline_report.json").read_text(encoding="utf-8"))
    # Every original result field is identical; diagnostics never replace grades.
    for old, new in zip(previous["questions"], report["questions"]):
        assert all(new[key] == value for key, value in old.items())
    assert report["passed"] == previous["passed"] == 18
    data = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    assert len(data["cases"]) == 18 and all(r["executed"] for r in data["cases"])
    assert all(r["retrieved_chunks"] and r["citations"] for r in data["cases"] if r["conclusive"])
    assert all(r["passed"] for r in data["cases"])
    from scripts.evaluate_rag_v2_real import export_plan
    exported = export_plan(tmp_path, plan, cases, report)
    assert json.loads((exported / "offline_report.json").read_text(encoding="utf-8")) == previous


def test_generation_validation_codes_do_not_echo_rejected_payload():
    from app.rag_v2.evaluation.real_corpus import RecordingGenerator
    from app.rag_v2.orchestration.contracts import AnswerDraft
    class Invalid:
        def generate(self, *args, **kwargs):
            return AnswerDraft.model_validate_json("private invalid JSON not to be persisted")
    recorder = RecordingGenerator(Invalid())
    with pytest.raises(ValueError):
        recorder.generate("question", "context")
    assert recorder.last_error_type == "ValidationError"
    assert recorder.last_validation_codes == ["json_invalid"]
    assert not recorder.last_excerpts


def test_transient_windows_lock_retries_only_local_file(tmp_path, sample, monkeypatch):
    plan, cases, row = sample
    writer = ResultsWriter(tmp_path, plan, cases, "offline_simulated")
    original = Path.replace
    attempts = []
    def locked_once(path, target):
        attempts.append(path.name)
        if len(attempts) == 1:
            raise PermissionError("temporary local lock")
        return original(path, target)
    monkeypatch.setattr(Path, "replace", locked_once)
    writer.checkpoint({"questions": [row]})
    assert attempts.count("evaluation_results.json.tmp") == 2
    data = json.loads((writer.path / "evaluation_results.json").read_text(encoding="utf-8"))
    assert data["cases"][0]["executed"] is True


@pytest.mark.parametrize("failure,exit_code", [(TimeoutError, 1), (KeyboardInterrupt, 130)])
def test_paid_cli_stub_preserves_partial_results_on_timeout_or_interrupt(tmp_path, sample, monkeypatch, capsys, failure, exit_code):
    from scripts import evaluate_rag_v2_real as cli
    plan, cases, row = sample
    monkeypatch.setattr(cli, "BASE_DIR", tmp_path)
    monkeypatch.setattr(cli, "build_plan", lambda *args: (plan, cases, []))
    def interrupted(*args, **kwargs):
        kwargs["progress"]({"questions": [row]})
        raise failure()
    monkeypatch.setattr(cli, "execute_experimental", interrupted)
    with pytest.raises(SystemExit) as error:
        cli.main(["--bundle", "fixture", "--execute-experimental", "--acknowledge-unvalidated",
                  "--manifest-id", plan["manifest_id"], "--plan-id", plan["plan_id"]])
    assert error.value.code == exit_code
    output = json.loads(capsys.readouterr().out)
    path = tmp_path / output["results_path"]
    summary = json.loads((path / "execution_summary.json").read_text(encoding="utf-8"))
    assert summary["completed_cases"] == 1
    assert summary["unexecuted_case_ids"] == ["CA02"]
    assert summary["summary"]["status"] == "interrupted_or_failed"
    assert len(list(path.glob("*.json"))) == 3
