from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytest.importorskip("pymupdf", reason="Optional local PDF review")

from app.config import BASE_DIR, get_settings
from app.rag_v2.ingestion import coverage_review as coverage
from app.rag_v2.ingestion.review_manifest import canonical, digest, file_hash, protected_audit


def forbidden(*args, **kwargs):
    raise AssertionError("No remote providers or legacy segmentation allowed")


@pytest.fixture(scope="module")
def corpus():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("openai.OpenAI", forbidden)
        patch.setattr("psycopg.connect", forbidden)
        patch.setattr("socket.create_connection", forbidden)
        patch.setattr("app.rag_v2.ingestion.adapter.split_text_into_chunks", forbidden)
        real = coverage.prepare_candidates
        calls = []

        def selective(sources, **kwargs):
            assert list(sources) == [coverage.KEY]
            unit = kwargs["unit_builder"](coverage.KEY, sources[coverage.KEY])[0]
            calls.append((unit.article, unit.provision))
            return real(sources, **kwargs)

        patch.setattr(coverage, "prepare_candidates", selective)
        result = coverage.build_coverage_bundle(BASE_DIR)
    return (*result, calls)


def docs(files):
    return [json.loads(s) for s in files["candidates.jsonl"].splitlines()]


def test_selective_addition_only_no_previous_regeneration(corpus):
    manifest, summary, files, calls = corpus
    assert len(calls) == 14 and len(docs(files)) == 192
    assert summary["preserved_candidates"] == 177 and summary["modified_candidates"] == 0
    assert summary["added_candidates"] == 15 and summary["added_legal_units"] == 14
    old, prior = coverage.load_baseline(BASE_DIR)
    assert docs(files)[:177] == prior
    assert manifest["entries"][:177] == old["entries"]
    assert {a for a, _ in calls if a} == {str(i) for i in range(58, 65)}


def test_all_new_spans_hashes_pages_tokens_and_coverage(corpus):
    manifest, _, files, _ = corpus
    units = json.loads(files["source_units.json"])
    masks = {k: bytearray(len(u["text"])) for k, u in units.items()}
    for d in docs(files)[177:]:
        m = d["metadata"]
        unit = units[m["addition_key"]]
        start, end = m["source_start"], m["source_end"]
        assert d["page_content"][m["body_offset"]:] == unit["text"][start:end]
        assert m["content_sha256"] == digest(d["page_content"])
        assert m["source_file_sha256"] == digest(files["source_units.json"])
        assert m["pdf_pages"] == [s["page"] for s in unit["page_spans"] if start < s["end"] and end > s["start"]]
        assert m["token_count"] <= 512 and m["overlap_tokens"] == 32
        assert m["splitter"] == "LangChain RecursiveCharacterTextSplitter"
        assert not m["previous_candidate_ids"]
        masks[m["addition_key"]][start:end] = b"\x01" * (end - start)
    assert all(all(masks[k][i] for i, c in enumerate(u["text"]) if not c.isspace()) for k, u in units.items())
    inherited = manifest["inherited_artifacts"]["corrected_units.json"]
    assert file_hash(BASE_DIR / inherited["bundle_path"] / "corrected_units.json") == inherited["sha256"]


@pytest.mark.parametrize("article,count,pages", [("58",0,[15]), ("59",4,[15]), ("60",5,[16]), ("61",0,[16]),
                                                   ("62",13,[16,17]), ("63",2,[17]), ("64",0,[17,18])])
def test_tail_articles_complete_with_cross_page_continuity(corpus, article, count, pages):
    import re
    record = json.loads(corpus[2]["source_units.json"])[article]
    assert [s["page"] for s in record["page_spans"]] == pages
    assert re.findall(r"(?m)^(\d+)\. ", record["text"]) == [str(i) for i in range(1, count + 1)]
    if article == "64":
        assert "La Municipalidad trasladará, por cuenta, costo y riesgo" in record["text"]


def test_literal_source_anomalies_and_form_are_not_silently_repaired(corpus):
    manifest, _, files, _ = corpus
    units = json.loads(files["source_units.json"])
    assert "con registro 10" in units["transitoria-segunda"]["text"]
    assert units["final-segunda-anexos"]["provision"] == units["final-segunda-difusion"]["provision"] == "SEGUNDA"
    assert [s["page"] for s in units["final-segunda-anexos"]["segments"]] == [18]
    assert [s["page"] for s in units["final-segunda-difusion"]["segments"]] == [19]
    assert all(20 not in d["metadata"].get("pdf_pages", []) for d in docs(files)[177:])
    f = {f["finding_id"]: f for f in manifest["findings"]}
    assert f["F-additional-pdf-material"]["status"] == "technically_resolved_pdf_coverage"
    for fid in ["F-annex-1", "F-missing_numeral_23_5", "F-renewal_conflict", "F-literal-registro-10", "F-duplicate-final-segunda"]:
        assert f[fid]["status"].startswith("unresolved")
    assert manifest["corpus_complete"] is False


def test_coverage_matrix_maps_every_candidate_once_and_preserves_before_after(corpus):
    manifest, summary, files, _ = corpus
    rows = json.loads(files["coverage_matrix.json"])
    ids = [cid for row in rows if row.get("coverage_role") != "subdisposition_reference" for cid in row["candidate_ids"]]
    assert len(ids) == len(set(ids)) == 192
    assert len(rows) == summary["coverage_rows"] == 168
    assert sum(r.get("coverage_role") == "subdisposition_reference" for r in rows) == 5
    assert set(ids) == {d["id"] for d in docs(files)}
    for row in rows:
        assert row["extraction_status"] and row["fragmentation_status"] and row["evidence"]
        if row["candidate_ids"] and not row["source_key"].startswith("base_"):
            assert row["pdf_pages"] and row["evidence"]["pdf_sha256"]
    assert sum(r["fragmentation_status"] == "langchain_added" for r in rows) == 14


def test_manifest_quarantine_identity_and_legacy_protection(corpus):
    manifest, _, files, _ = corpus
    assert digest(canonical({k: v for k, v in manifest.items() if k != "manifest_id"})) == manifest["manifest_id"]
    assert manifest["candidates_sha256"] == digest(files["candidates.jsonl"])
    assert manifest["coverage_sha256"] == digest(files["coverage_matrix.json"])
    for e in manifest["entries"]:
        assert e["legal_status"] == "pending_review" and e["excluded"] and not e["ready_for_embedding"]
    assert all(r["decision"] == "pending" for r in map(json.loads, files["review_template.jsonl"].splitlines()))
    assert protected_audit(BASE_DIR)["verified_files"] == 45
    assert get_settings().rag_engine == "legacy"


def test_idempotent_export_reproduction_and_no_overwrite(tmp_path, corpus, monkeypatch):
    m, s, f, _ = corpus
    target = coverage.export_coverage_bundle(tmp_path, m, f)
    assert target == coverage.export_coverage_bundle(tmp_path, m, f)
    monkeypatch.setattr(coverage, "build_coverage_bundle", lambda root: (m, s, f))
    assert coverage.verify_coverage_bundle(tmp_path, target) == (m, s)
    (target / "coverage_matrix.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Never overwrite"):
        coverage.export_coverage_bundle(tmp_path, m, f)
    with pytest.raises(ValueError, match="reproducible"):
        coverage.verify_coverage_bundle(tmp_path, target)


def test_old_consumer_remains_closed_to_new_schema(corpus, tmp_path):
    from app.rag_v2.ingestion.manifest_consumer import load_verified
    m, _, files, _ = corpus
    target = coverage.export_coverage_bundle(tmp_path, m, files)
    with pytest.raises(ValueError):
        load_verified(BASE_DIR, target, target / "review_template.jsonl")


def test_changed_or_missing_baseline_is_rejected(tmp_path):
    with pytest.raises(FileNotFoundError):
        coverage.load_baseline(tmp_path)


def test_coverage_cli_has_no_execution_mode():
    from scripts.prepare_rag_v2_coverage import main
    with pytest.raises(SystemExit) as error:
        main(["--execute"])
    assert error.value.code == 2
