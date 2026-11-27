"""Fail-closed stage 7.2 consumer. Importing/planning never calls remote services."""
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
import json
from pathlib import Path
from typing import Literal

from langchain_core.documents import Document
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.rag_v2.embeddings.openai import MODEL, DIMENSIONS
from app.rag_v2.ingestion.adapter import Source
from app.rag_v2.ingestion.candidates import token_count
from app.rag_v2.ingestion.review_manifest import (
    TECH_VALID, canonical, digest, file_hash, verify_bundle, verify_ledger,
)

MAX_CHUNKS = 3
MAX_TOKENS = 1536
REFERENCE_USD_PER_MILLION = Decimal("0.02")
DEFAULT_BUNDLE = "data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d"
EXPECTED_MANIFEST = "8b3c5c746c0add0d2782b6bdb0d98e4c0bc39c4f6ad5a74c7ce842b33e4c7b73"


class SelectionError(ValueError):
    """Public fixed error codes, never the content of external input or credentials."""


class StrictRecord(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class ReviewRecord(StrictRecord):
    manifest_id: str
    chunk_id: str
    document_id: str
    content_sha256: str
    decision: Literal["pending", "approved", "rejected"]
    reviewer: str | None
    reviewed_at: str | None
    rationale: str | None
    evidence: list[str]


class SelectedID(StrictRecord):
    document_id: str
    chunk_id: str
    content_sha256: str


class Operations(StrictRecord):
    generate_embeddings: bool
    store_postgres: bool
    enable_ordinary_retrieval: bool
    preserve_quarantine: bool

    @model_validator(mode="after")
    def quarantine_only(self):
        if self.enable_ordinary_retrieval is not False or self.preserve_quarantine is not True:
            raise ValueError("Ordinary retrieval activation is outside this authorization")
        return self


class IngestionAuthorization(StrictRecord):
    schema_version: Literal["1.0"]
    manifest_id: str
    review_ledger_sha256: str
    authorization_id: str | None
    decision: Literal["pending", "authorized"]
    authorized_by: str | None
    authorized_at: str | None
    rationale: str | None
    operations: Operations
    embedding_model: str
    dimensions: int
    max_chunks: int = Field(ge=1, le=MAX_CHUNKS)
    max_input_tokens: int = Field(ge=1, le=MAX_TOKENS)
    max_cost_usd: str = Field(pattern=r"^(?:0|[1-9][0-9]*)(?:\.[0-9]{1,8})?$")
    selected: list[SelectedID] = Field(max_length=MAX_CHUNKS)


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise SelectionError("duplicate_json_field")
        result[key] = value
    return result


def _invalid_constant(value):
    raise SelectionError("non_finite_json_value")


def read_json(text):
    return json.loads(text, object_pairs_hook=_object, parse_constant=_invalid_constant)


def _stamp(value):
    stamp = datetime.fromisoformat(value)
    if stamp.tzinfo is None:
        raise SelectionError("timezone_required")
    return stamp


def load_verified(root, bundle_dir, reviews_path):
    """Existing verifier checks source hashes, offsets, references and version.

    Snapshot hashes before/after prevent reading a mixed bundle or review file.
    Supported manifest is pinned explicitly; a new version needs deliberate support.
    """
    bundle_dir, reviews_path = Path(bundle_dir), Path(reviews_path)
    paths = [bundle_dir/n for n in ["review_manifest.json", "candidates.jsonl", "checksums.json",
                                    "review_template.jsonl", "summary.json"]] + [reviews_path]
    before = {str(p): file_hash(p) for p in paths}
    manifest, summary = verify_bundle(root, bundle_dir)
    if manifest["manifest_id"] != EXPECTED_MANIFEST:
        raise SelectionError("unsupported_manifest_version")
    candidates = [read_json(line) for line in (bundle_dir/"candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    records = [ReviewRecord.model_validate(read_json(line)).model_dump()
               for line in reviews_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    verify_ledger(manifest, records)
    if before != {str(p): file_hash(p) for p in paths}:
        raise SelectionError("inputs_changed_during_validation")
    # Do not accept implicit dict overwrite of duplicate IDs, even for verified inputs.
    if len({c["id"] for c in candidates}) != len(candidates):
        raise SelectionError("duplicate_candidate_id")
    return manifest, summary, candidates, records, before[str(reviews_path)]


@dataclass(frozen=True)
class PreparedBatch:
    """Immutable authorized snapshot; original manifest states stay unchanged."""
    manifest_id: str
    batch_id: str
    authorization_sha256: str
    review_ledger_sha256: str
    selected_json: tuple[str, ...]
    sources_json: tuple[str, ...]
    input_tokens: int
    screening_json: str

    def as_sources(self):
        # Fresh mutable SDK objects on every call; callers cannot mutate this plan.
        sources = []
        for encoded in self.sources_json:
            s = read_json(encoded)
            sources.append(Source(s["key"], s["title"], s["file_sha256"],
                                  [Document(**d) for d in s["chunks"]]))
        return sources

    def report(self):
        selected = [read_json(s) for s in self.selected_json]
        return {"manifest_id": self.manifest_id, "batch_id": self.batch_id,
                "authorization_sha256": self.authorization_sha256,
                "review_ledger_sha256": self.review_ledger_sha256,
                "selected": selected, "selected_documents": len(self.sources_json),
                "selected_chunks": len(selected), "input_tokens": self.input_tokens,
                "screening": read_json(self.screening_json),
                "estimated_cost_usd": str(Decimal(self.input_tokens)*REFERENCE_USD_PER_MILLION/Decimal(1_000_000)),
                "price_reference_usd_per_million": str(REFERENCE_USD_PER_MILLION),
                "price_reference_date": "2026-11-02", "planned_embedding_requests": 1,
                "planned_postgres_operations": {"upsert_documents": len(self.sources_json),
                    "upsert_selected_chunks": len(selected), "update_unselected_chunks": 0,
                    "delete_rows": 0, "schema_changes": 0},
                "ordinary_retrieval_enabled": False, "stored_requires_review": True,
                "stored_validity_status": "pending_review", "actual_remote_operations": 0,
                "execution_authorized_by_this_command": False}


def prepare_batch(root, bundle_dir, reviews_path, authorization_path):
    manifest, _, candidates, records, ledger_hash = load_verified(root, bundle_dir, reviews_path)
    authorization_path = Path(authorization_path)
    authorization_hash = file_hash(authorization_path)
    auth = IngestionAuthorization.model_validate(read_json(authorization_path.read_text(encoding="utf-8")))
    if authorization_hash != file_hash(authorization_path):
        raise SelectionError("authorization_changed_during_validation")
    if auth.manifest_id != manifest["manifest_id"] or auth.review_ledger_sha256 != ledger_hash:
        raise SelectionError("stale_authorization_binding")
    if auth.embedding_model != MODEL or auth.dimensions != DIMENSIONS:
        raise SelectionError("embedding_contract_mismatch")
    if auth.decision != "authorized":
        raise SelectionError("ingestion_authorization_pending")
    if not all(isinstance(v, str) and v.strip() for v in [auth.authorization_id, auth.authorized_by, auth.authorized_at, auth.rationale]):
        raise SelectionError("incomplete_human_authorization")
    authorized_at = _stamp(auth.authorized_at)
    if not auth.operations.generate_embeddings or not auth.operations.store_postgres:
        raise SelectionError("operation_permission_missing")
    if not auth.selected or len(auth.selected) > auth.max_chunks:
        raise SelectionError("empty_or_oversized_selection")
    ids = [s.chunk_id for s in auth.selected]
    if len(set(ids)) != len(ids):
        raise SelectionError("duplicate_selected_id")
    entries = {e["chunk_id"]: e for e in manifest["entries"]}
    documents = {d["document_id"]: d for d in manifest["documents"]}
    content = {c["id"]: c for c in candidates}
    reviews = {r["chunk_id"]: r for r in records}
    selected, sources, tokens = [], {}, 0
    for selection in sorted(auth.selected, key=lambda s:s.chunk_id):
        cid = selection.chunk_id
        if cid not in entries:
            raise SelectionError("unknown_selected_id")
        entry = entries[cid]
        if entry["technical_status"] != TECH_VALID:
            raise SelectionError("selected_fragment_not_technically_valid")
        if selection.document_id != entry["document_id"] or selection.content_sha256 != entry["content_sha256"]:
            raise SelectionError("selected_content_or_document_mismatch")
        review = reviews.get(cid)
        if not review or review["decision"] != "approved":
            raise SelectionError("explicit_human_legal_approval_required")
        if _stamp(review["reviewed_at"]) > authorized_at:
            raise SelectionError("authorization_precedes_review")
        c = content[cid]
        if digest(c["page_content"]) != selection.content_sha256:
            raise SelectionError("candidate_content_hash_mismatch")
        document = documents[entry["document_id"]]
        # Manifest namespace separates this version from legacy, smoke and earlier data.
        storage_key = f"rag-v2-manifest72:{manifest['manifest_id']}:{document['source_key']}"
        metadata = read_json(canonical(c["metadata"]))
        storage_cid = f"rag-v2-manifest72:{manifest['manifest_id']}:{cid}"
        neighbor_ids = {name:metadata.get(name) for name in ["previous_chunk_id","next_chunk_id"]}
        metadata.update(source_key=storage_key, source_chunk_id=storage_cid,
            original_manifest_chunk_id=cid, original_source_key=document["source_key"],
            manifest_document_id=entry["document_id"],
            manifest_id=manifest["manifest_id"], review_ledger_sha256=ledger_hash,
            ingestion_authorization_sha256=authorization_hash,
            human_legal_review=review, legal_review_status="approved",  # recorded HUMAN decision only
            validity_status="pending_review", requires_review=True, excluded=True,
            exclude_from_retrieval=True, ready_for_embedding=False, prioridad_retrieval=0)
        metadata["context_neighbors_not_in_batch"]=[n for n in neighbor_ids.values() if n and n not in ids]
        for name, neighbor in neighbor_ids.items():
            metadata["manifest_"+name]=neighbor
            metadata[name]=f"rag-v2-manifest72:{manifest['manifest_id']}:{neighbor}" if neighbor in ids else None
        source = sources.setdefault(storage_key, {"key":storage_key,"title":metadata["source_title"],
                    "file_sha256":document["file_sha256"],"chunks":[]})
        source["chunks"].append({"id":storage_cid,"page_content":c["page_content"],"metadata":metadata})
        n = token_count(c["page_content"])
        if n != metadata["token_count"]:
            raise SelectionError("candidate_token_count_mismatch")
        tokens += n
        selected.append({"chunk_id":cid,"document_id":entry["document_id"],
            "content_sha256":selection.content_sha256,"source_key":document["source_key"],
            "origin":entry["origin"],"storage_source_key":storage_key,"storage_chunk_id":storage_cid,
            "technical_status":TECH_VALID,"legal_status":"approved",
            "ingestion_authorized":True,"ordinary_retrieval_enabled":False,
            "unselected_context_neighbors":metadata["context_neighbors_not_in_batch"],
            "tokens":n,"parent_required_for_legal_answer":entry["parent_required_for_legal_answer"]})
    cost = Decimal(tokens)*REFERENCE_USD_PER_MILLION/Decimal(1_000_000)
    if tokens > auth.max_input_tokens or cost > Decimal(auth.max_cost_usd):
        raise SelectionError("authorized_budget_exceeded")
    batch_id = digest(canonical({"authorization":auth.model_dump(),"selected":selected}))
    screening={"candidate_chunks":len(entries),"technical_statuses":dict(Counter(e['technical_status'] for e in entries.values())),
               "human_decisions":dict(Counter(r['decision'] for r in records)),
               "unselected_candidates":len(entries)-len(selected)}
    return PreparedBatch(manifest["manifest_id"],batch_id,authorization_hash,ledger_hash,
                         tuple(canonical(s) for s in selected),
                         tuple(canonical(sources[k]) for k in sorted(sources)),tokens,canonical(screening))


def inspect_plan(root, bundle_dir, reviews_path, authorization_path=None):
    """A valid pending ledger is a blocked dry-run, never an implicit empty grant."""
    manifest, summary, _, records, ledger_hash = load_verified(root,bundle_dir,reviews_path)
    counts = Counter(r["decision"] for r in records)
    pending_authorization=False
    if authorization_path is not None:
        try:
            return prepare_batch(root,bundle_dir,reviews_path,authorization_path).report()
        except SelectionError as error:
            if str(error)!="ingestion_authorization_pending": raise
            pending_authorization=True
    return {"manifest_id":manifest["manifest_id"],"review_ledger_sha256":ledger_hash,
            "candidate_documents":len(manifest["documents"]),"candidate_chunks":len(manifest["entries"]),
            "technical_statuses":summary["technical_statuses"],"human_decisions":dict(counts),
            "selected":[],"selected_chunks":0,"input_tokens":0,"estimated_cost_usd":"0",
            "planned_embedding_requests":0,"planned_postgres_operations":{"upsert_documents":0,
                "upsert_selected_chunks":0,"update_unselected_chunks":0,"delete_rows":0,"schema_changes":0},
            "blockers":["ingestion_authorization_pending" if pending_authorization else "explicit_ingestion_authorization_required"] +
                       ([] if counts["approved"] else ["no_approved_human_reviews"]),
            "ordinary_retrieval_enabled":False,"actual_remote_operations":0,
            "execution_authorized_by_this_command":False}


def pending_templates(manifest, ledger_hash):
    """Only pending, empty templates. This never chooses or approves a fragment."""
    return {"schema_version":"1.0","manifest_id":manifest["manifest_id"],"review_ledger_sha256":ledger_hash,
            "authorization_id":None,"decision":"pending","authorized_by":None,"authorized_at":None,
            "rationale":None,"operations":{"generate_embeddings":False,"store_postgres":False,
                    "enable_ordinary_retrieval":False,"preserve_quarantine":True},
            "embedding_model":MODEL,"dimensions":DIMENSIONS,"max_chunks":3,
            "max_input_tokens":1536,"max_cost_usd":"0.0001","selected":[]}


def ingest_manifest_batch(root,bundle_dir,reviews_path,authorization_path,embeddings,repository):
    """Prepared integration boundary; only invoked with simulated providers in this stage.

    The CLI exposes no execution mode. Remote use requires a later authorized
    execution entry point, current price checks, and provider retries disabled.
    """
    plan = prepare_batch(root,bundle_dir,reviews_path,authorization_path)
    from app.rag_v2.ingestion.pipeline import ingest
    class SelectionOnlyRepository:
        def save(self,sources,vectors):
            return repository.save_selected(sources,vectors)
    return ingest(plan.as_sources(),embeddings,SelectionOnlyRepository())
