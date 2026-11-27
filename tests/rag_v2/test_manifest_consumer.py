from copy import deepcopy
from dataclasses import FrozenInstanceError
import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from app.config import BASE_DIR
from app.rag_v2.ingestion import review_manifest as review
from app.rag_v2.ingestion.manifest_consumer import (
    DEFAULT_BUNDLE, TECH_VALID, SelectionError, Operations, inspect_plan,
    prepare_batch, ingest_manifest_batch, pending_templates, read_json,
)
from app.rag_v2.repositories.postgres import PostgresRepository
from scripts import plan_rag_v2_ingestion as cli

BUNDLE=BASE_DIR/DEFAULT_BUNDLE


@pytest.fixture(scope="module")
def manifest():
    return review.verify_bundle(BASE_DIR,BUNDLE)[0]


def inputs(tmp_path,manifest,*,count=2,status=TECH_VALID,chosen=None):
    """Explicit fake human decisions in pytest temp only. Never export approvals."""
    entries=chosen or [e for e in manifest["entries"] if e["technical_status"]==status][:count]
    records=[]
    for e in entries:
        records.append({"manifest_id":manifest["manifest_id"],"chunk_id":e["chunk_id"],
            "document_id":e["document_id"],"content_sha256":e["content_sha256"],"decision":"approved",
            "reviewer":"FAKE reviewer for isolated unit tests only","reviewed_at":"2026-11-02T10:00:00-05:00",
            "rationale":"Simulation, not a real legal approval","evidence":["test-only simulated reference"]})
    reviews=tmp_path/"test_only_reviews.jsonl"
    reviews.write_text("".join(review.canonical(r)+"\n" for r in records),encoding="utf-8",newline="\n")
    authorization=pending_templates(manifest,review.file_hash(reviews))
    authorization.update(authorization_id="UNIT-TEST-ONLY",decision="authorized",
        authorized_by="FAKE authorizer for unit tests only",authorized_at="2026-11-02T11:00:00-05:00",
        rationale="Simulation, no real external execution",selected=[{k:e[k] for k in
          ["document_id","chunk_id","content_sha256"]} for e in entries])
    authorization["operations"].update(generate_embeddings=True,store_postgres=True)
    path=tmp_path/"test_only_authorization.json"
    path.write_text(review.canonical(authorization),encoding="utf-8",newline="\n")
    return reviews,path,authorization,records


def save_auth(path,auth):
    path.write_text(review.canonical(auth),encoding="utf-8",newline="\n")


def test_current_real_bundle_has_no_approved_selection():
    report=inspect_plan(BASE_DIR,BUNDLE,BUNDLE/"review_template.jsonl")
    assert report["human_decisions"]=={"pending":175}
    assert report["selected"]==[] and report["input_tokens"]==0
    assert report["planned_embedding_requests"]==0
    assert all(v==0 for v in report["planned_postgres_operations"].values())
    assert not report["ordinary_retrieval_enabled"]


def test_explicit_authorized_selection_and_immutable_snapshot(tmp_path,manifest):
    rp,ap,auth,_=inputs(tmp_path,manifest)
    plan=prepare_batch(BASE_DIR,BUNDLE,rp,ap)
    report=plan.report()
    assert report["selected_chunks"]==2
    assert {r["chunk_id"] for r in report["selected"]}=={e["chunk_id"] for e in auth["selected"]}
    assert report["input_tokens"]>0 and report["input_tokens"]<=1536
    assert report["actual_remote_operations"]==0 and not report["ordinary_retrieval_enabled"]
    assert report["planned_postgres_operations"]["update_unselected_chunks"]==0
    sources=plan.as_sources()
    for source in sources:
        assert source.key.startswith("rag-v2-manifest72:")
        for c in source.chunks:
            assert c.metadata["human_legal_review"]["decision"]=="approved"
            assert c.metadata["validity_status"]=="pending_review"
            assert c.metadata["excluded"] and c.metadata["requires_review"]
            assert c.metadata["exclude_from_retrieval"] and not c.metadata["ready_for_embedding"]
    sources[0].chunks[0].metadata["excluded"]=False
    assert plan.as_sources()[0].chunks[0].metadata["excluded"] is True
    with pytest.raises(FrozenInstanceError): plan.input_tokens=0
    assert prepare_batch(BASE_DIR,BUNDLE,rp,ap)==plan


@pytest.mark.parametrize("mutation",["hash","document","id","duplicate"])
def test_selected_id_hash_document_and_duplicates_are_checked(tmp_path,manifest,mutation):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    if mutation=="hash": auth["selected"][0]["content_sha256"]="0"*64
    elif mutation=="document": auth["selected"][0]["document_id"]="wrong-document"
    elif mutation=="id": auth["selected"][0]["chunk_id"]="unknown"
    else: auth["selected"].append(deepcopy(auth["selected"][0]))
    save_auth(ap,auth)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


@pytest.mark.parametrize("decision",["pending","rejected"])
def test_absent_legal_approval_is_not_replaced_by_ingestion_permission(tmp_path,manifest,decision):
    rp,ap,auth,records=inputs(tmp_path,manifest,count=1)
    records[0]["decision"]=decision
    rp.write_text(review.canonical(records[0])+"\n",encoding="utf-8",newline="\n")
    auth["review_ledger_sha256"]=review.file_hash(rp)
    save_auth(ap,auth)
    with pytest.raises(SelectionError,match="explicit_human_legal_approval_required"):
        prepare_batch(BASE_DIR,BUNDLE,rp,ap)


@pytest.mark.parametrize("status",[review.BLOCKED,review.HISTORICAL,review.DERIVED,review.REJECTED])
def test_technical_exclusions_cannot_be_overridden(tmp_path,manifest,status):
    rp,ap,_,_=inputs(tmp_path,manifest,count=1,status=status)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


@pytest.mark.parametrize("field,value",[("manifest_id","new-version"),("review_ledger_sha256","0"*64),
    ("authorized_by",None),("authorized_at","2026-11-02T09:00:00-05:00"),
    ("embedding_model","another-model"),("dimensions",128),("max_input_tokens",1),
    ("max_cost_usd","0"),("max_chunks",4),("selected",[])])
def test_stale_missing_or_over_budget_authorizations_fail(tmp_path,manifest,field,value):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    auth[field]=value
    save_auth(ap,auth)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


@pytest.mark.parametrize("field,value",[("enable_ordinary_retrieval",True),("preserve_quarantine",False),
    ("generate_embeddings",False),("store_postgres",False),("enable_ordinary_retrieval",0)])
def test_no_automatic_activation_or_implicit_operation_permission(tmp_path,manifest,field,value):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    auth["operations"][field]=value
    save_auth(ap,auth)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


def test_review_approval_alone_does_not_authorize_ingestion(tmp_path,manifest):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    report=inspect_plan(BASE_DIR,BUNDLE,rp)
    assert report["selected_chunks"]==0 and report["human_decisions"]["approved"]==1
    auth["decision"]="pending"
    save_auth(ap,auth)
    assert inspect_plan(BASE_DIR,BUNDLE,rp,ap)["selected_chunks"]==0


def test_missing_review_record_fails_even_when_authorization_lists_the_id(tmp_path,manifest):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    rp.write_text("",encoding="utf-8")
    auth["review_ledger_sha256"]=review.file_hash(rp)
    save_auth(ap,auth)
    with pytest.raises(SelectionError,match="explicit_human_legal_approval_required"):
        prepare_batch(BASE_DIR,BUNDLE,rp,ap)


def test_unknown_fields_duplicate_json_keys_and_non_finite_values_fail(tmp_path,manifest):
    for text in ['{"id":1,"id":2}','{"cost":NaN}','{"cost":Infinity}']:
        with pytest.raises(SelectionError): read_json(text)
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    auth["selected"][0]["excluded"]=False
    save_auth(ap,auth)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


def test_tampered_candidate_bundle_is_rejected(tmp_path,manifest):
    _,_,files=review.build_bundle(BASE_DIR)
    dest=review.export_bundle(tmp_path,manifest,files)
    rp,ap,_,_=inputs(tmp_path,manifest,count=1)
    (dest/"candidates.jsonl").write_text("tampered",encoding="utf-8")
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,dest,rp,ap)


def test_modified_document_is_detected_without_editing_originals(tmp_path,manifest,monkeypatch):
    rp,ap,_,_=inputs(tmp_path,manifest,count=1)
    real_hash=review.file_hash
    target=(BASE_DIR/"data/raw/ordenanza_108_2012.txt").resolve()
    monkeypatch.setattr(review,"file_hash",lambda p:"0"*64 if Path(p).resolve()==target else real_hash(p))
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)


def test_pipeline_integration_uses_only_selected_upserts_with_simulated_embeddings(tmp_path,manifest):
    rp,ap,_,_=inputs(tmp_path,manifest,count=2)
    embeddings,repository=MagicMock(),MagicMock()
    embeddings.embed_documents.return_value=[[1.0]+[0.0]*1535 for _ in range(2)]
    repository.save_selected.return_value=2
    assert ingest_manifest_batch(BASE_DIR,BUNDLE,rp,ap,embeddings,repository)==2
    embeddings.embed_documents.assert_called_once()
    repository.save_selected.assert_called_once()
    repository.save.assert_not_called()


def test_unauthorized_pipeline_stops_before_any_provider(tmp_path,manifest):
    rp,ap,auth,_=inputs(tmp_path,manifest,count=1)
    auth["selected"][0]["content_sha256"]="bad"
    save_auth(ap,auth)
    embeddings,repository=MagicMock(),MagicMock()
    with pytest.raises(ValueError):
        ingest_manifest_batch(BASE_DIR,BUNDLE,rp,ap,embeddings,repository)
    assert not embeddings.mock_calls and not repository.mock_calls


def test_selection_only_repository_never_supersedes_missing_chunks(tmp_path,manifest):
    rp,ap,_,_=inputs(tmp_path,manifest,count=2)
    plan=prepare_batch(BASE_DIR,BUNDLE,rp,ap)
    conn=MagicMock()
    cur=conn.__enter__.return_value.cursor.return_value.__enter__.return_value
    cur.fetchone.return_value=("postgres-document-id",)
    repo=PostgresRepository(lambda:conn)
    assert repo.save_selected(plan.as_sources(),[[1.0]+[0.0]*1535 for _ in range(2)])==2
    queries=[call.args[0] for call in cur.execute.call_args_list]
    assert not any("superseded_by_ingestion" in q for q in queries)
    assert sum("INSERT INTO rag_v2.chunks" in q for q in queries)==2


def test_neighbor_chunks_are_never_selected_implicitly(tmp_path,manifest):
    entry=next(e for e in manifest["entries"] if e["technical_status"]==TECH_VALID and e["parent_required_for_legal_answer"])
    rp,ap,_,_=inputs(tmp_path,manifest,chosen=[entry])
    plan=prepare_batch(BASE_DIR,BUNDLE,rp,ap)
    assert len(plan.selected_json)==1
    m=plan.as_sources()[0].chunks[0].metadata
    assert m["context_neighbors_not_in_batch"]
    assert m["previous_chunk_id"] is None and m["next_chunk_id"] is None
    assert not plan.report()["ordinary_retrieval_enabled"]


def test_cli_current_dry_run_has_zero_external_operations(monkeypatch,capsys):
    def forbidden(*args,**kwargs):
        pytest.fail("Planning attempted network access")
    monkeypatch.setattr("psycopg.connect",forbidden)
    monkeypatch.setattr("openai.resources.embeddings.Embeddings.create",forbidden)
    with pytest.raises(SystemExit) as error: cli.main(["--dry-run"])
    assert error.value.code==2
    report=json.loads(capsys.readouterr().out)
    assert report["selected_chunks"]==0 and report["actual_remote_operations"]==0


def test_cli_has_no_remote_execution_mode():
    with pytest.raises(SystemExit) as error: cli.main(["--execute"])
    assert error.value.code==2


def test_pending_templates_cannot_approve_or_overwrite_reviews(tmp_path,monkeypatch):
    from app.rag_v2.ingestion.manifest_consumer import load_verified
    snapshot=load_verified(BASE_DIR,BUNDLE,BUNDLE/"review_template.jsonl")
    monkeypatch.setattr(cli,"load_verified",lambda *args:snapshot)
    target=cli.write_templates(tmp_path,BUNDLE)
    auth=json.loads((target/"authorization.pending.json").read_text())
    assert auth["decision"]=="pending" and auth["selected"]==[]
    assert not auth["operations"]["generate_embeddings"]
    (target/"reviews.pending.jsonl").write_text("human local modification",encoding="utf-8")
    with pytest.raises(SelectionError): cli.write_templates(tmp_path,BUNDLE)
    assert (target/"reviews.pending.jsonl").read_text()=="human local modification"


def test_incomplete_review_record_is_rejected(tmp_path,manifest):
    rp,ap,auth,records=inputs(tmp_path,manifest,count=1)
    del records[0]["evidence"]
    rp.write_text(review.canonical(records[0])+"\n",encoding="utf-8",newline="\n")
    auth["review_ledger_sha256"]=review.file_hash(rp)
    save_auth(ap,auth)
    with pytest.raises(ValueError): prepare_batch(BASE_DIR,BUNDLE,rp,ap)
