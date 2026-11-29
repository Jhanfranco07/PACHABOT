from dataclasses import replace
from hashlib import sha256
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.config import get_settings
from app.rag_v2.ingestion.candidates import (
    COMMERCE_KEYS, legal_units, prepare_candidates, token_count,
)
from app.rag_v2.ingestion.document_audit import audit, export_candidates
from scripts import audit_rag_v2_documents as cli
from scripts import ingest_rag_v2 as ingestion_cli


@pytest.fixture(scope="module")
def corpus():
    settings=get_settings()
    return {key:(settings.raw_data_dir/f"{key}.txt").read_text(encoding="utf-8") for key in COMMERCE_KEYS}


@pytest.fixture(scope="module")
def candidates(corpus):
    return prepare_candidates(corpus)


def test_candidate_alignment_and_complete_local_character_coverage(candidates):
    docs,units,cleaned=candidates
    masks={key:bytearray(len(text)) for key,text in cleaned.items()}
    for d in docs:
        m=d.metadata
        body=d.page_content[m["body_offset"]:]
        assert body==cleaned[m["source_key"]][m["source_start"]:m["source_end"]]
        assert m["unit_start"]<=m["source_start"]<m["source_end"]<=m["unit_end"]
        mask=masks[m["source_key"]]
        mask[m["source_start"]:m["source_end"]]=b"\x01"*(m["source_end"]-m["source_start"])
    for key,text in cleaned.items():
        assert all(masks[key][i] for i,c in enumerate(text) if not c.isspace())


def test_token_bounds_and_quarantine_are_unconditional(candidates):
    docs,_,_=candidates
    assert docs
    for d in docs:
        m=d.metadata
        assert token_count(d.page_content)==m["token_count"]<=512
        assert m["excluded"] and m["requires_review"] and m["exclude_from_retrieval"]
        assert m["legal_review_status"]==m["validity_status"]=="pending_review"
        assert m["ready_for_embedding"] is False
        assert m["source_trace"] and m["content_sha256"]


def test_stable_ids_and_separation_from_stage4(corpus,candidates):
    again,_,_=prepare_candidates(dict(reversed(list(corpus.items()))))
    docs,_,_=candidates
    assert [d.id for d in docs]==[d.id for d in again]
    assert len({d.id for d in docs})==len(docs)
    assert all(d.id.startswith("rag-v2-audit7:") for d in docs)


def test_candidates_do_not_call_the_legacy_chunker(corpus,monkeypatch):
    def forbidden(*args,**kwargs):
        pytest.fail("Candidate preparation reused the legacy chunker")
    monkeypatch.setattr("app.utils.chunking.split_text_into_chunks",forbidden)
    monkeypatch.setattr("app.rag_v2.ingestion.adapter.split_text_into_chunks",forbidden)
    assert prepare_candidates(corpus)[0]


def test_article_16_stays_together_and_amendment_provenance_survives(candidates):
    docs,_,_=candidates
    original=[d for d in docs if d.metadata["source_key"]=="ordenanza_108_2012" and d.metadata["article_label"]=="16"]
    assert len(original)==1
    amendment=[d for d in docs if d.metadata["source_key"]=="ordenanza_227_2019" and d.metadata["article_label"]=="16"]
    assert amendment
    assert all(d.metadata["source_provision"]=="Articulo Octavo" for d in amendment)
    assert all(any(r["target_article"]=="16" for r in d.metadata["modification_rules"]) for d in amendment)


def test_incomplete_and_derived_texts_never_marked_ready(candidates):
    docs,_,_=candidates
    truncated=[d for d in docs if "truncated_article_57" in d.metadata["issues"]]
    assert truncated and all(d.metadata["technical_decision"]=="reject_for_initial_embedding" for d in truncated)
    missing=[d for d in docs if "declared_23_5_not_present_as_numbered_text" in d.metadata["issues"]]
    assert missing and all(not d.metadata["ready_for_embedding"] for d in missing)
    derived=[d for d in docs if d.metadata["knowledge_layer"]=="derived_explanation"]
    assert derived and all(d.metadata["article_label"]=="" for d in derived)


def test_sibling_links_do_not_cross_parent_articles(candidates):
    docs,_,_=candidates
    by_id={d.id:d for d in docs}
    for d in docs:
        for key in ["previous_chunk_id","next_chunk_id"]:
            sibling=d.metadata[key]
            if sibling:
                assert by_id[sibling].metadata["parent_id"]==d.metadata["parent_id"]
                assert d.metadata["parent_required_for_legal_answer"]


@pytest.mark.parametrize("tokens,overlap",[(0,32),(127,32),(1025,32),(512,-1),(128,32),(512,128)])
def test_invalid_limits(tokens,overlap,corpus):
    with pytest.raises(ValueError):
        prepare_candidates(corpus,max_tokens=tokens,overlap_tokens=overlap)


def test_unknown_source_not_silently_accepted():
    with pytest.raises(ValueError):
        prepare_candidates({"new_unverified_area":"Unverified text"})


def test_export_is_separate_idempotent_and_preserves_different_output(tmp_path,candidates):
    docs,units,_=candidates
    report={"policy":"test"}
    dest=export_candidates(tmp_path,report,docs,units)
    assert dest==tmp_path/"data/rag_v2_candidates/etapa7"
    assert not (tmp_path/"data/processed").exists()
    assert export_candidates(tmp_path,report,docs,units)==dest
    (dest/"audit_report.json").write_text('{"local_change":true}',encoding="utf-8")
    with pytest.raises(ValueError): export_candidates(tmp_path,report,docs,units)
    assert json.loads((dest/"audit_report.json").read_text())["local_change"]


def test_audit_does_not_modify_sources_or_connect_external_services(monkeypatch):
    settings=get_settings()
    paths=[p for folder in [settings.raw_data_dir,settings.cleaned_data_dir,settings.consolidated_data_dir,
                           settings.processed_data_dir,settings.vectorstore_dir] for p in folder.rglob('*') if p.is_file()]
    before={p:sha256(p.read_bytes()).hexdigest() for p in paths}
    def forbidden(*args,**kwargs):
        pytest.fail("Audit attempted external I/O")
    monkeypatch.setattr("psycopg.connect",forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create",forbidden)
    report,docs,_=audit(settings)
    assert report["current_v2_replays_same_legacy_texts_and_ids"]
    assert report["consolidated"]["matches_current_consolidator"]
    assert report["cost"]["actual_cost_usd"]==0
    assert report["candidates"]["ready_for_embedding"]==0
    assert all(s["missing_nonwhitespace_characters"]==0 for s in report["sources"])
    assert before=={p:sha256(p.read_bytes()).hexdigest() for p in paths}


def test_paid_ingestion_is_suspended_during_stage7(monkeypatch,capsys):
    def forbidden(*args,**kwargs):
        pytest.fail("Suspended ingestion attempted network")
    monkeypatch.setattr("psycopg.connect",forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create",forbidden)
    with pytest.raises(SystemExit) as error: ingestion_cli.main(["--execute"])
    assert error.value.code==1
    assert "suspendida" in capsys.readouterr().out


def test_dry_run_does_not_export(monkeypatch,capsys):
    export=MagicMock()
    monkeypatch.setattr(cli,"export_candidates",export)
    cli.main(["--dry-run"])
    export.assert_not_called()
    assert '"remote_calls": 0' in capsys.readouterr().out
