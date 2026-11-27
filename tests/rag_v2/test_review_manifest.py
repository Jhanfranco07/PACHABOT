from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import MagicMock
from uuid import UUID

import pytest

from app.config import BASE_DIR
from app.rag_v2.ingestion.review_manifest import (
    BLOCKED, DERIVED, HISTORICAL, REJECTED, TECH_VALID,
    build_bundle, canonical, digest, export_bundle, protected_audit, verify_bundle, verify_ledger,
)
from scripts import prepare_rag_v2_review as cli


@pytest.fixture(scope="module")
def bundle():
    return build_bundle(BASE_DIR)


def test_counts_and_unconditional_legal_quarantine(bundle):
    manifest,summary,files=bundle
    assert summary["candidates"]==175 and summary["previous_candidates"]==167
    assert summary["technical_statuses"]=={TECH_VALID:70,BLOCKED:10,HISTORICAL:21,DERIVED:49,REJECTED:25}
    assert summary["ready_for_embedding"]==0 and summary["exact_duplicate_content_excess"]==0
    assert all(e["legal_status"]=="pending_review" and e["excluded"] and not e["ready_for_embedding"] for e in manifest["entries"])
    assert all(UUID(d["document_id"]).version==5 for d in manifest["documents"])


def test_source_alignment_coverage_and_originals_unchanged(bundle):
    manifest,_,files=bundle
    docs=[json.loads(line) for line in files["candidates.jsonl"].splitlines()]
    texts={d["source_key"]:(BASE_DIR/f"data/cleaned/{d['source_key']}.cleaned.txt").read_text(encoding="utf-8")
           for d in manifest["documents"]}
    masks={k:bytearray(len(v)) for k,v in texts.items()}
    for doc in docs:
        m=doc["metadata"]
        start,end=m["source_start"],m["source_end"]
        assert doc["page_content"][m["body_offset"]:]==texts[m["source_key"]][start:end]
        assert m["content_sha256"]==digest(doc["page_content"])
        assert m["excluded"] and m["requires_review"] and not m["ready_for_embedding"]
        assert m["token_count"]<=512
        masks[m["source_key"]][start:end]=b"\x01"*(end-start)
    for key,text in texts.items():
        assert all(masks[key][i] for i,c in enumerate(text) if not c.isspace())
    assert protected_audit(BASE_DIR)["verified_files"]==45


def test_final_dispositions_recovered_without_creating_legal_text(bundle):
    manifest,summary,_=bundle
    final=[e for e in manifest["entries"] if e["origin"]["section"]=="TITULO X | DISPOSICIONES FINALES"
           and e["origin"]["provision"]]
    assert len(final)==8
    assert all(e["origin"]["article"] is None for e in final)
    assert sum(e["technical_status"]==TECH_VALID for e in final)==7
    assert next(e for e in final if e["origin"]["provision"]=="Octava")["technical_status"]==BLOCKED
    assert summary["technical_changes"]["final_provision_separated_from_section_context"]==8


def test_literal_heading_corrections_have_exact_source_evidence(bundle):
    manifest,_,_=bundle
    changed=[e for e in manifest["entries"] if "literal_section_heading_restored" in e["technical_changes"]]
    assert len(changed)==81
    for entry in changed:
        evidence=[e for e in entry["technical_review_evidence"] if e["kind"]=="literal_source_heading"]
        assert evidence
        for e in evidence:
            text=(BASE_DIR/e["path"]).read_text(encoding="utf-8")
            assert text[e["start"]:e["end"]]==e["excerpt"]
            assert digest(e["excerpt"])==e["excerpt_sha256"]


def test_normative_blockers_are_not_silently_resolved(bundle):
    manifest,summary,_=bundle
    assert summary["unresolved_findings"]==12
    assert summary["resolved_technical_findings"]==2
    for kind in ["truncation","missing_numeral_23_5","renewal_conflict","ellipsis","unavailable_cross_referenced_annex"]:
        found=[f for f in manifest["findings"] if f["kind"]==kind]
        assert found and all(f["status"].startswith("unresolved") for f in found)
        assert all(not f["technical_text_reconstruction_performed"] and f["evidence"] for f in found)
    assert len([f for f in manifest["findings"] if f["kind"]=="ellipsis"])==8


def test_renewal_conflict_is_legal_hold_even_with_valid_text(bundle):
    manifest,_,_=bundle
    e=next(e for e in manifest["entries"] if e["origin"]["source_key"]=="ordenanza_108_2012" and e["origin"]["article"]=="39")
    assert e["technical_status"]==TECH_VALID and e["legal_status"]=="pending_review"
    assert "renewal_conflict_requires_legal_review" in e["exclusion_reasons"]
    assert any(r["kind"]=="potential_renewal_conflict" and r["legal_resolution"] is None for r in e["modification_relations"])


def test_ids_hashes_and_predecessor_links_are_consistent(bundle):
    manifest,_,files=bundle
    docs={d["id"]:d for d in map(json.loads,files["candidates.jsonl"].splitlines())}
    old={d["id"] for d in map(json.loads,(BASE_DIR/"data/rag_v2_candidates/etapa7/candidates.jsonl").read_text(encoding="utf-8").splitlines())}
    for e in manifest["entries"]:
        assert e["chunk_id"] in docs and e["content_sha256"]==digest(docs[e["chunk_id"]]["page_content"])
        assert e["previous_candidate_ids"] and set(e["previous_candidate_ids"])<=old
        assert e["document_id"]==docs[e["chunk_id"]]["metadata"]["document_id"]


def test_bundle_is_deterministic_and_preserves_stage7(bundle):
    manifest,summary,files=bundle
    before={name:sha256((BASE_DIR/"data/rag_v2_candidates/etapa7"/name).read_bytes()).hexdigest()
            for name in manifest["stage7_input_hashes"]}
    again=build_bundle(BASE_DIR)
    assert again==bundle
    assert before==manifest["stage7_input_hashes"]
    assert protected_audit(BASE_DIR)["verified_files"]==45


def test_export_and_verification_are_repeatable_and_do_not_overwrite(tmp_path,bundle):
    manifest,_,files=bundle
    dest=export_bundle(tmp_path,manifest,files)
    assert export_bundle(tmp_path,manifest,files)==dest
    verified,_=verify_bundle(BASE_DIR,dest)
    assert verified==manifest
    (dest/"summary.json").write_text("local change",encoding="utf-8")
    with pytest.raises(ValueError): export_bundle(tmp_path,manifest,files)
    with pytest.raises(ValueError): verify_bundle(BASE_DIR,dest)
    assert (dest/"summary.json").read_text()=="local change"


def test_recomputed_checksums_cannot_approve_manifest_in_place(tmp_path,bundle):
    manifest,_,files=bundle
    dest=export_bundle(tmp_path,manifest,files)
    tampered=deepcopy(manifest)
    tampered["entries"][0]["legal_status"]="approved"
    tampered["manifest_id"]=digest(canonical({k:v for k,v in tampered.items() if k!="manifest_id"}))
    (dest/"review_manifest.json").write_text(canonical(tampered)+"\n",encoding="utf-8",newline="\n")
    checks=json.loads((dest/"checksums.json").read_text())
    checks["review_manifest.json"]=sha256((dest/"review_manifest.json").read_bytes()).hexdigest()
    (dest/"checksums.json").write_text(canonical(checks)+"\n",encoding="utf-8",newline="\n")
    with pytest.raises(ValueError): verify_bundle(BASE_DIR,dest)


def record_for(manifest,technical_status=TECH_VALID):
    entry=next(e for e in manifest["entries"] if e["technical_status"]==technical_status)
    return {"manifest_id":manifest["manifest_id"],"chunk_id":entry["chunk_id"],"document_id":entry["document_id"],
            "content_sha256":entry["content_sha256"],"decision":"approved",
            "reviewer":"FAKE reviewer only for a unit test","reviewed_at":"2026-11-02T10:00:00-05:00",
            "rationale":"Simulated human decision; never applied to the corpus",
            "evidence":["unit-test-only simulated evidence"]}


def test_individual_human_record_is_validated_but_never_activated(bundle):
    manifest,_,_=bundle
    before=canonical(manifest)
    result=verify_ledger(manifest,[record_for(manifest)])
    assert result["decisions"]=={"approved":1}
    assert result["ready_for_embedding"]==0 and not result["automatic_activation"]
    assert canonical(manifest)==before


@pytest.mark.parametrize("status",[BLOCKED,HISTORICAL,DERIVED,REJECTED])
def test_blocked_categories_cannot_be_approved_in_this_version(bundle,status):
    with pytest.raises(ValueError): verify_ledger(bundle[0],[record_for(bundle[0],status)])


@pytest.mark.parametrize("field,value",[("manifest_id","stale"),("content_sha256","changed"),
    ("document_id","wrong-document"),("reviewer",None),("reviewed_at","2026-11-02T10:00:00"),
    ("evidence",[]),("rationale",""),("decision","automatic")])
def test_incomplete_or_stale_review_records_rejected(bundle,field,value):
    record=record_for(bundle[0])
    record[field]=value
    with pytest.raises(ValueError): verify_ledger(bundle[0],[record])


def test_no_duplicate_review_records(bundle):
    record=record_for(bundle[0])
    with pytest.raises(ValueError): verify_ledger(bundle[0],[record,record])


def test_export_rejects_unknown_filenames(tmp_path,bundle):
    with pytest.raises(ValueError): export_bundle(tmp_path,bundle[0],{"../../raw.txt":"bad"})


def test_cli_dry_run_has_no_export_or_network(monkeypatch,capsys):
    def forbidden(*args,**kwargs):
        pytest.fail("Local manifest preparation attempted external I/O")
    monkeypatch.setattr("psycopg.connect",forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create",forbidden)
    exporter=MagicMock()
    monkeypatch.setattr(cli,"export_bundle",exporter)
    cli.main(["--dry-run"])
    exporter.assert_not_called()
    assert '"ready_for_embedding": 0' in capsys.readouterr().out
