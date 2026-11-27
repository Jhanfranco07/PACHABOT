"""Real local PDF revisions, with remote providers blocked."""
from copy import deepcopy
import json
from pathlib import Path
import socket

import pytest

pytest.importorskip("pymupdf", reason="Optional stage 7.3 PDF dependency")

from app.config import BASE_DIR
from app.rag_v2.ingestion import pdf_review as review
from app.rag_v2.ingestion.candidates import token_count
from app.rag_v2.ingestion.review_manifest import canonical, digest, file_hash, protected_audit


def forbidden(*args, **kwargs):
    raise AssertionError("Remote operations and legacy segmentation are forbidden")


@pytest.fixture(scope="module")
def revision():
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(socket, "create_connection", forbidden)
        patch.setattr("openai.OpenAI", forbidden)
        patch.setattr("psycopg.connect", forbidden)
        patch.setattr("app.rag_v2.ingestion.adapter.split_text_into_chunks", forbidden)
        calls = []
        real = review.prepare_candidates

        def selective(sources, **kwargs):
            assert list(sources) == [review.KEY]
            assert kwargs["policy"] == review.POLICY
            units = kwargs["unit_builder"](review.KEY, sources[review.KEY])
            assert len(units) == 1
            calls.append(units[0].article)
            return real(sources, **kwargs)

        patch.setattr(review, "prepare_candidates", selective)
        manifest, summary, files = review.build_pdf_bundle(BASE_DIR)
        return manifest, summary, files, calls


def candidates(files):
    return [json.loads(s) for s in files["candidates.jsonl"].splitlines()]


def baseline():
    return [json.loads(s) for s in (BASE_DIR / review.BASELINE / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]


def test_only_four_affected_parents_use_langchain(revision):
    manifest, summary, files, calls = revision
    assert calls == ["2", "5", "43", "57"]
    assert summary["previous_candidates"] == 175
    assert summary["replaced_previous_candidates"] == 8
    assert summary["regenerated_candidates"] == 10
    assert summary["unchanged_candidates"] == 167
    assert len(manifest["entries"]) == len(candidates(files)) == summary["candidates"] == 177


def test_167_candidates_and_entries_are_preserved_exactly(revision):
    manifest, _, files, _ = revision
    original = {d["id"]: d for d in baseline()}
    old_manifest = json.loads((BASE_DIR / review.BASELINE / "review_manifest.json").read_text(encoding="utf-8"))
    old_entries = {e["chunk_id"]: e for e in old_manifest["entries"]}
    entries = {e["chunk_id"]: e for e in manifest["entries"]}
    unchanged = [d for d in candidates(files) if d["id"] in original]
    assert len(unchanged) == 167
    for doc in unchanged:
        assert doc == original[doc["id"]]
        assert entries[doc["id"]] == old_entries[doc["id"]]
    assert set(original) - {d["id"] for d in unchanged} == set(manifest["replacements"])


def test_exact_minimal_patches_for_three_page_joins(revision):
    _, _, files, _ = revision
    corrected = json.loads(files["corrected_units.json"])
    recipe = json.loads((BASE_DIR / review.RECIPE).read_text(encoding="utf-8"))
    cleaned = (BASE_DIR / f"data/cleaned/{review.KEY}.cleaned.txt").read_text(encoding="utf-8")
    from app.documents.cleaner import clean_legal_document
    for patch in recipe["patches"]:
        r = corrected[patch["article"]]
        original = cleaned[r["original_start"]:r["original_end"]]
        assert r["text"] == clean_legal_document(original.replace(patch["before"], patch["after"]))
        assert digest(original) == r["original_excerpt_sha256"]


def test_article57_recovers_numbering_and_continuation_without_article58(revision):
    _, _, files, _ = revision
    record = json.loads(files["corrected_units.json"])["57"]
    text = record["text"]
    import re
    assert re.findall(r"(?m)^(\d+)\. ", text) == [str(i) for i in range(1, 13)]
    assert "1. Obtener la autorización municipal temporal" in text
    assert "2. Conducir, personalmente el módulo" in text
    assert "por el plazo máximo según lo establecido en la presente norma." in text
    assert "9. Acatar las disposiciones" in text
    assert "12. El comerciante que realice" in text
    assert "Artículo 58" not in text and "VIGÉSIMO SEGUNDO" not in text and "..." not in text
    assert text[record["page_spans"][1]["start"]:].startswith("7. Garantizar")
    assert record["page_spans"][0]["end"] == record["page_spans"][1]["start"]


def test_corrected_content_has_exact_spans_hashes_pages_and_token_coverage(revision):
    manifest, _, files, _ = revision
    corrected = json.loads(files["corrected_units.json"])
    old_ids = {d["id"] for d in baseline()}
    masks = {a: bytearray(len(r["text"])) for a, r in corrected.items()}
    for doc in candidates(files):
        m = doc["metadata"]
        assert digest(doc["page_content"]) == m["content_sha256"]
        assert token_count(doc["page_content"]) <= 512
        if doc["id"] in old_ids:
            continue
        article = m["article_label"]
        r = corrected[article]
        start, end = m["source_start"], m["source_end"]
        assert doc["page_content"][m["body_offset"]:] == r["text"][start:end]
        assert m["source_file_sha256"] == digest(files["corrected_units.json"])
        assert m["splitter"] == "LangChain RecursiveCharacterTextSplitter"
        assert m["policy"] == review.POLICY and m["overlap_tokens"] == 32
        assert m["source_path"] == "artifact:corrected_units.json"
        assert m["source_json_pointer"] == f"/{article}/text"
        assert m["pdf_sha256"] == manifest["pdf_sources"][review.KEY]["sha256"]
        assert m["pdf_pages"]
        if article == "57":
            assert m["pdf_pages"] == [s["page"] for s in r["page_spans"] if start < s["end"] and end > s["start"]]
            assert "truncated_article_57" not in m["issues"]
        masks[article][start:end] = b"\x01" * (end - start)
    for a, r in corrected.items():
        assert all(masks[a][i] for i, c in enumerate(r["text"]) if not c.isspace())


def test_replacements_keep_document_identity_parent_neighbors_and_predecessors(revision):
    manifest, _, files, _ = revision
    docs = {d["id"]: d for d in candidates(files)}
    original = {d["id"]: d for d in baseline()}
    for old_id, replacements in manifest["replacements"].items():
        assert old_id not in docs
        for cid in replacements:
            m = docs[cid]["metadata"]
            assert old_id in m["previous_candidate_ids"]
            assert m["document_id"] == original[old_id]["metadata"]["document_id"]
            for neighbor in [m["previous_chunk_id"], m["next_chunk_id"]]:
                if neighbor:
                    assert docs[neighbor]["metadata"]["parent_id"] == m["parent_id"]


def test_all_eight_ellipsis_occurrences_accounted_for(revision):
    manifest, summary, files, _ = revision
    ellipses = [f for f in manifest["findings"] if f["kind"] == "ellipsis"]
    assert len(ellipses) == 8
    assert sum(f["status"] == "technically_resolved_pdf_extraction" for f in ellipses) == 7
    literal = next(f for f in ellipses if f["finding_id"] == "F-ellipsis-2557")
    assert literal["status"] == "technically_resolved_literal_pdf_ellipsis_preserved"
    assert not literal["technical_text_reconstruction_performed"]
    assert all(f["pdf_evidence"] for f in ellipses)
    assert any("(...)" in d["page_content"] for d in candidates(files) if d["id"] in literal["chunk_ids"])


def test_pdf_defects_annex_distinction_and_legal_conflict_remain_pending(revision):
    manifest, summary, files, _ = revision
    findings = {f["finding_id"]: f for f in manifest["findings"]}
    assert findings["F-missing_numeral_23_5"]["status"].startswith("unresolved")
    assert findings["F-annex-1"]["status"].startswith("unresolved")
    assert findings["F-annex-1"]["pdf_evidence_ids"] == ["annex_108", "annex_227"]
    assert findings["F-renewal_conflict"]["legal_resolution"] is None
    assert summary["prior_findings_still_pending"] == 3
    assert manifest["corpus_complete"] is False
    assert findings["F-additional-pdf-material"]["status"].startswith("unresolved")
    assert "23" not in json.loads(files["corrected_units.json"])
    article23 = next(d for d in candidates(files) if d["metadata"]["source_key"] == review.KEY
                     and d["metadata"]["article_label"] == "23")
    import re
    assert "incorporar el numeral 23.5" in article23["page_content"]
    assert not re.search(r"(?m)^23\.5[. ]", article23["page_content"])
    assert all(d["metadata"]["article_label"] not in {"58", "59", "60", "61", "62", "63", "64"}
               for d in candidates(files))


def test_pdf_inventory_records_both_page_counts_and_scanned_108(revision):
    manifest, _, files, _ = revision
    pdfs = json.loads(files["pdf_inventory.json"])
    assert {k: p["pages"] for k, p in pdfs.items()} == {"ordenanza_108_2012": 15, review.KEY: 20}
    assert all(p["embedded_text_characters"] == 0 for p in pdfs["ordenanza_108_2012"]["page_inventory"])
    for pdf in pdfs.values():
        assert file_hash(BASE_DIR / pdf["path"]) == pdf["sha256"]
        assert len(pdf["page_inventory"]) == pdf["pages"]
        assert pdf["page_number_basis"] == "physical_1_based"
        assert pdf["official_authenticity_verified"] is False


def test_no_approvals_or_remote_side_effects_and_manifest_is_bound(revision):
    manifest, summary, files, _ = revision
    assert manifest["automatic_legal_approvals"] == manifest["ready_for_embedding"] == summary["remote_calls"] == 0
    assert manifest["ingestion_enabled"] is False
    assert digest(canonical({k: v for k, v in manifest.items() if k != "manifest_id"})) == manifest["manifest_id"]
    assert manifest["candidates_sha256"] == digest(files["candidates.jsonl"])
    assert manifest["correction_recipe"]["sha256"] == file_hash(BASE_DIR / review.RECIPE)
    for e in manifest["entries"]:
        assert e["excluded"] and not e["ready_for_embedding"] and e["legal_status"] == "pending_review"
    for d in candidates(files):
        assert d["metadata"]["excluded"] and not d["metadata"]["ready_for_embedding"]
    for r in map(json.loads, files["review_template.jsonl"].splitlines()):
        assert r["decision"] == "pending" and r["reviewer"] is None and not r["evidence"]
    assert protected_audit(BASE_DIR)["verified_files"] == 45


def test_export_is_idempotent_and_never_overwrites(tmp_path, revision):
    manifest, _, files, _ = revision
    path = review.export_pdf_bundle(tmp_path, manifest, files)
    assert review.export_pdf_bundle(tmp_path, manifest, files) == path
    original = (path / "summary.json").read_bytes()
    (path / "summary.json").write_bytes(b"existing human data")
    with pytest.raises(ValueError, match="never overwrite"):
        review.export_pdf_bundle(tmp_path, manifest, files)
    assert (path / "summary.json").read_bytes() == b"existing human data"
    assert original == files["summary.json"].encode("utf-8")


def test_export_rejects_invalid_identity_before_creating_files(tmp_path, revision):
    manifest, _, files, _ = revision
    changed = deepcopy(manifest)
    changed["ready_for_embedding"] = 1
    with pytest.raises(ValueError, match="identity disagree"):
        review.export_pdf_bundle(tmp_path, changed, files)
    assert not (tmp_path / review.OUTPUT).exists()


def test_verifier_reproduces_and_rejects_tampering(tmp_path, revision, monkeypatch):
    manifest, summary, files, _ = revision
    path = review.export_pdf_bundle(tmp_path, manifest, files)
    monkeypatch.setattr(review, "build_pdf_bundle", lambda root: (manifest, summary, files))
    assert review.verify_pdf_bundle(tmp_path, path) == (manifest, summary)
    target = path / "corrected_units.json"
    target.write_text(target.read_text(encoding="utf-8") + " ", encoding="utf-8")
    with pytest.raises(ValueError, match="reproducible"):
        review.verify_pdf_bundle(tmp_path, path)


def test_missing_or_changed_pdf_fails_closed(tmp_path, revision):
    recipe = json.loads((BASE_DIR / review.RECIPE).read_text(encoding="utf-8"))
    with pytest.raises(FileNotFoundError):
        review.pdf_inventory(tmp_path, recipe)
    target = tmp_path / recipe["pdfs"]["ordenanza_108_2012"]["path"]
    target.parent.mkdir(parents=True)
    target.write_bytes(b"a different pdf")
    with pytest.raises(ValueError, match="visually reviewed"):
        review.pdf_inventory(tmp_path, recipe)


def test_invalid_pdf_page_reference_fails(revision):
    manifest, _, _, _ = revision
    recipe = json.loads((BASE_DIR / review.RECIPE).read_text(encoding="utf-8"))
    recipe["evidence"]["annex_108"]["pages"] = [16]
    with pytest.raises(ValueError, match="physical PDF page"):
        review.evidence_records(recipe, manifest["pdf_sources"])


def test_patch_cannot_silently_apply_to_different_source():
    from app.rag_v2.ingestion.candidates import LegalUnit
    recipe = json.loads((BASE_DIR / review.RECIPE).read_text(encoding="utf-8"))
    unit = LegalUnit(review.KEY, 0, 17, "unrelated content", "amending_provision", "2", "MODIFICATORIA")
    with pytest.raises(ValueError, match="exact prior source"):
        review.corrected_text(unit, recipe)


def test_cli_rejects_execute_and_wrong_engine(monkeypatch):
    from scripts import prepare_rag_v2_pdf_review as cli
    with pytest.raises(SystemExit) as error:
        cli.main(["--execute"])
    assert error.value.code == 2
    from types import SimpleNamespace
    monkeypatch.setattr(cli, "get_settings", lambda: SimpleNamespace(rag_engine="v2"))
    with pytest.raises(SystemExit) as error:
        cli.main(["--dry-run"])
    assert error.value.code == 2


def test_previous_consumer_does_not_implicitly_accept_new_version(tmp_path, revision):
    # Ingestion compatibility requires a future deliberate change; no auto-promotion.
    from app.rag_v2.ingestion import manifest_consumer
    manifest, _, files, _ = revision
    path = review.export_pdf_bundle(tmp_path, manifest, files)
    with pytest.raises(ValueError):
        manifest_consumer.load_verified(BASE_DIR, path, path / "review_template.jsonl")
