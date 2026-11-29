"""Portable published-byte verification; never stands in for the 45-file audit."""
from pathlib import Path
import shutil

import pytest

from app.config import BASE_DIR
from app.rag_v2.evaluation.published_snapshot import BASELINE, BUNDLE, verify_published_bundle
from app.rag_v2.evaluation.real_corpus import build_plan


def test_published_plan_is_distinct_and_has_unchanged_benchmark():
    manifest, status = verify_published_bundle(BASE_DIR, BASE_DIR / BUNDLE)
    plan, cases, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE, verification_mode="published",
                                   max_context_bytes=7000)
    assert status["files_verified"] == 33 and status["historical_audit_reproduced"] is False
    assert status["historical_source_byte_mismatches"] == [
        "data/raw/base_conocimiento_comercio_ambulatorio_pachacamac.txt"]
    assert plan["manifest_id"] == manifest["manifest_id"]
    assert plan["verification_mode"] == "published_bytes_only"
    assert plan["plan_id"] != "9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844"
    assert len(cases) == 18 and len(pool) == 95
    assert sum(case["conclusive"] for case in cases) == 11
    assert plan["ordinary_retrieval_enabled"] is False and plan["remote_writes"] is False


def test_published_baseline_detects_altered_candidate_and_source(tmp_path):
    import json
    snapshot = json.loads((BASE_DIR / BASELINE).read_text(encoding="utf-8"))
    for name in snapshot["files"]:
        target = tmp_path / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(BASE_DIR / name, target)
    baseline = tmp_path / BASELINE
    baseline.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(BASE_DIR / BASELINE, baseline)
    verify_published_bundle(tmp_path, tmp_path / BUNDLE)
    for name in (BUNDLE / "candidates.jsonl", Path("data/raw/ordenanza_227_2019.txt")):
        target = tmp_path / name
        original = target.read_bytes()
        target.write_bytes(original + b"tampered")
        with pytest.raises(ValueError, match="checksum mismatch"):
            verify_published_bundle(tmp_path, tmp_path / BUNDLE)
        target.write_bytes(original)
