"""Automatic local evidence export; never serialize clients, config or exceptions."""
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
from pathlib import Path
import re
import time
from uuid import uuid4

OUTPUT = Path("data/rag_v2_candidates/etapa7_4/evaluation/results")
SOURCE_FILES = ("scripts/evaluate_rag_v2_real.py", "app/rag_v2/evaluation/real_corpus.py",
                "app/rag_v2/evaluation/published_snapshot.py",
                "app/rag_v2/evaluation/budget.py", "app/rag_v2/evaluation/results.py",
                "app/rag_v2/orchestration/generator.py", "app/rag_v2/orchestration/graph.py")


def redact(value):
    """Defense beyond field whitelists; never echo a URI or common key syntax."""
    if isinstance(value, str):
        value = re.sub(r"(?i)\b(?:postgres(?:ql)?|https?)://[^\s\"<>]+", "[REDACTED_URI]", value)
        value = re.sub(r"\bsk-[A-Za-z0-9_-]{12,}", "[REDACTED_API_KEY]", value)
        value = re.sub(r"(?i)\bBearer\s+[A-Za-z0-9_.\-]+", "Bearer [REDACTED]", value)
        return re.sub(r"(?i)\b(?:[a-z0-9]+_)*(password|api[_-]?key|access[_-]?token|token|secret)\s*[=:]\s*[^\s,;]+", r"\1=[REDACTED]", value)
    if isinstance(value, list):
        return [redact(v) for v in value]
    if isinstance(value, dict):
        return {k: redact(v) for k, v in value.items()}
    return value


def select(value, keys):
    return {k: value[k] for k in keys if k in value}


def source_record(value):
    output = select(value, ("source_id", "chunk_id", "document_id", "source_chunk_id", "source_key",
                            "title", "article_label", "section_title", "content", "similarity"))
    metadata = value.get("metadata", {})
    output["provenance"] = select(metadata, ("parent_id", "part_index", "part_count", "content_sha256",
        "source_file_sha256", "source_path", "source_json_pointer", "pdf_source_path", "pdf_sha256", "pdf_pages",
        "legal_review_status", "excluded", "requires_review", "experimental_only", "experiment_manifest_id", "retrieval_unit"))
    return output


def request_record(value):
    output = select(value, ("kind", "finish_reason", "refused", "failure"))
    output["usage"] = select(value.get("usage") or {}, ("prompt_tokens", "completion_tokens", "reported_cost_usd"))
    return output


def case_record(case, result=None):
    result = result or {}
    output = select(case, ("id", "question", "conclusive", "expected_status", "expected_candidates",
                          "related_candidates", "reference_answer", "risk"))
    output.update(executed=bool(result), status=result.get("status"), answer=result.get("answer"),
                  passed=result.get("pass"), failure_reasons=result.get("failure_reasons", []),
                  graph_errors=result.get("errors", []), graph_trace=result.get("graph_trace", []),
                  calls=select(result["calls"], ("embedding", "retrieval", "llm")) if result.get("calls") is not None else None,
                  retrieval_status=result.get("retrieval_status"),
                  generation_error_type=result.get("generation_error_type"),
                  generation_validation_error_codes=result.get("generation_validation_error_codes", []),
                  citations=[select(c, ("source_id", "quote", "source_exists", "literal_in_context"))
                             for c in result.get("citations", [])],
                  retrieved_chunks=[source_record(c) for c in result.get("retrieved_chunks", [])],
                  references=[source_record(r) for r in result.get("references", [])],
                  context_sources=[select(c, ("source_id", "content")) for c in result.get("context_sources", [])],
                  retrieval_ranking=[select(h, ("candidate_id", "similarity")) for h in result.get("retrieval_ranking", [])],
                  ranking_scope=result.get("ranking_scope"),
                  request_diagnostics=[request_record(e) for e in result.get("request_diagnostics", [])],
                  validations=select(result, ("expected_retrieval_hit", "reference_passage_in_context", "ordinary_boundary_rejects")))
    # Source evidence is resolved from the versioned manifest by candidate ID;
    # arbitrary source URLs and provider metadata are deliberately not copied.
    output["expected_sources"] = [select(s, ("candidate_id", "source", "article", "section", "content_sha256"))
                                  for s in case.get("sources", [])]
    return output


class ResultsWriter:
    """A unique run directory, initial snapshot, per-case checkpoints and final export."""
    def __init__(self, root, plan, cases, mode):
        self.root = Path(root).resolve()
        base = self.root / OUTPUT
        if base.resolve() != base:
            raise ValueError("Unsafe results destination")
        self.started_at = datetime.now(timezone.utc).isoformat()
        self.run_id = mode + "-" + datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid4().hex[:12]
        self.path = base / self.run_id
        self.path.mkdir(parents=True, exist_ok=False)
        self.cases, self.plan, self.mode = cases, plan, mode
        self._rows, self._budget = {}, None
        self._finished = False
        self.code_hashes = {name: hashlib.sha256((self.root / name).read_bytes()).hexdigest()
                            for name in SOURCE_FILES if (self.root / name).is_file()}
        # This must succeed before clients capable of paid requests are invoked.
        self._write({"status": "running"})

    def checkpoint(self, report):
        if self._finished:
            raise ValueError("Completed results are immutable")
        for row in report.get("questions", []):
            self._rows[row["question_id"]] = row
        if report.get("budget") is not None:
            self._budget = report["budget"]
        self._write({"status": "running"})

    def finalize(self, report):
        if self._finished:
            return self.path
        for row in report.get("questions", []):
            self._rows[row["question_id"]] = row
        if report.get("budget") is not None:
            self._budget = report["budget"]
        status = "completed" if report.get("all_passed") else (
            "completed_with_failures" if len(self._rows) == len(self.cases) else "interrupted_or_failed")
        self._write({**select(report, ("passed", "total", "all_passed", "remote_writes", "ordinary_activation", "legal_approvals", "reason")),
                     "status": status})
        self._finished = True
        return self.path

    def _replace(self, name, data):
        target = self.path / name
        if target.is_symlink():
            raise ValueError("Unsafe results file")
        temporary = self.path / (name + ".tmp")
        with temporary.open("xb") as handle:
            handle.write(data)
        # Windows scanners/readers may briefly lock a previous snapshot. Retry
        # only this local rename, never the evaluation or a provider request.
        for attempt in range(4):
            try:
                temporary.replace(target)
                break
            except PermissionError:
                if attempt == 3:
                    raise
                time.sleep(0.05 * (attempt + 1))

    def _write(self, summary):
        rows = [case_record(case, self._rows.get(case["id"])) for case in self.cases]
        budget = select(self._budget or {}, ("limit_usd", "reserved_upper_bound_usd", "reported_usage_cost_usd",
                    "http_requests", "reserved_tokens", "reported_tokens", "requests", "halted", "failure"))
        if "requests" in budget:
            budget["requests"] = [request_record(e) for e in budget["requests"]]
        for name, keys in (("http_requests", ("embedding", "llm")),
                           ("reserved_tokens", ("embedding", "chat_input", "chat_output")),
                           ("reported_tokens", ("embedding_input", "chat_input", "chat_output"))):
            if name in budget:
                budget[name] = select(budget[name], keys)
        payload = redact({"schema_version": "1.1", "run_id": self.run_id, "mode": self.mode,
            "started_at": self.started_at, "updated_at": datetime.now(timezone.utc).isoformat(),
            "manifest_id": self.plan["manifest_id"], "plan_id": self.plan["plan_id"],
            "code_sha256": self.code_hashes,
            "policy": "same_original_approval_rule; no_legal_approvals; credentials_and_provider_config_excluded",
            "summary": summary, "budget": budget, "cases": rows,
            "unexecuted_case_ids": [case["id"] for case in rows if not case["executed"]]})
        data = (json.dumps(payload, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        stream = io.StringIO(newline="")
        columns = ("id", "question", "expected_status", "expected_candidates", "reference_answer", "executed", "status",
                   "answer", "citations", "retrieved_chunks", "references", "validations", "passed", "failure_reasons",
                   "graph_errors", "graph_trace", "retrieval_ranking", "request_diagnostics", "generation_validation_error_codes")
        writer = csv.DictWriter(stream, fieldnames=columns, lineterminator="\n")
        writer.writeheader()
        for row in payload["cases"]:
            csvrow = {}
            for key in columns:
                value = row.get(key)
                if isinstance(value, (list, dict)):
                    value = json.dumps(value, ensure_ascii=False, allow_nan=False)
                elif value is None:
                    value = ""
                if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                    value = "'" + value
                csvrow[key] = value
            writer.writerow(csvrow)
        csvdata = stream.getvalue().encode("utf-8-sig")
        execution = {key: payload[key] for key in ("schema_version", "run_id", "mode", "started_at", "updated_at",
                     "manifest_id", "plan_id", "code_sha256", "summary", "budget", "unexecuted_case_ids")}
        execution.update(planned_cases=len(rows), completed_cases=sum(r["executed"] for r in rows),
                         passed_cases=sum(r["passed"] is True for r in rows),
                         failed_cases=[r["id"] for r in rows if r["passed"] is False],
                         interruption_note="Incomplete cases have no persisted final result; in-flight requests may have occurred.")
        summarydata = (json.dumps(execution, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
        files = {"evaluation_results.json": data, "evaluation_results.csv": csvdata, "execution_summary.json": summarydata}
        checksums = {name: hashlib.sha256(value).hexdigest() for name, value in files.items()}
        for name, value in files.items():
            self._replace(name, value)
        self._replace("checksums.json", (json.dumps(checksums, indent=2) + "\n").encode("utf-8"))
