"""Runtime pieces of the private chat, independent from the published benchmark plan.

The benchmark (PrivateExperiment, PLAN_ID, 13/11 request caps) stays untouched.
The chat keeps its own technical limits, its own ledger identity, a local
embedding cache and runtime files outside the virtual environment.
"""

from datetime import datetime, timezone
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

from app.rag_v2.embeddings.openai import MODEL, validate_vectors
from app.rag_v2.evaluation.published_snapshot import verify_published_bundle
from app.rag_v2.evaluation.real_corpus import RATES
from app.rag_v2.ingestion.coverage_review import KEY
from app.rag_v2.ingestion.review_manifest import TECH_VALID, digest
from app.rag_v2.orchestration.contracts import GraphLimits


RUNTIME_SUBDIR = Path("data/runtime/rag_v2")
CHAT_BUDGET_ID = "pachabot-private-chat-budget-v1"
SOURCES = frozenset({KEY, "ordenanza_108_2012"})
# One generation call per graph run; the optional repair is budget-checked separately.
CHAT_LIMITS = GraphLimits(top_k=4, min_similarity=0.12, max_context_bytes=7000,
                          max_output_tokens=600, llm_calls=1)
SERVABLE_STATUS = {"pending_review", "approved"}
RUNTIME_FILES = ("rag_v2_real_budget.json", "rag_v2_real_queries.jsonl", "rag_v2_hybrid_queries.jsonl",
                 "rag_v2_real_budget_recoveries.jsonl", "rag_v2_real_budget_before_chat_cap_recovery.json")


def runtime_dir(root):
    return Path(root) / RUNTIME_SUBDIR


def budget_plan():
    """Finite technical ceilings for the persistent chat ledger; money is the binding cap."""
    return {"plan_id": CHAT_BUDGET_ID, "reference_rates_usd_per_million": dict(RATES),
            "embedding_request_upper_bound": 20_000, "llm_request_upper_bound": 20_000,
            "embedding_token_upper_bound": 100_000_000, "chat_input_token_upper_bound": 100_000_000,
            "chat_output_token_upper_bound": 20_000 * CHAT_LIMITS.max_output_tokens}


def select_pool(docs):
    """Servable, content-bound chunks and an honest corpus status label.

    Approved chunks are served as approved; pending chunks stay labelled as
    pending legal review. Rejected or technically invalid text is never served.
    """
    candidates = [doc for doc in docs if doc["metadata"].get("technical_status") == TECH_VALID
                  and doc["metadata"].get("source_key") in SOURCES]
    for doc in candidates:
        if digest(doc["page_content"]) != doc["metadata"].get("content_sha256"):
            raise ValueError("Chat corpus content hash mismatch")
    pool = [doc for doc in candidates if doc["metadata"].get("legal_review_status") in SERVABLE_STATUS]
    if not pool or len(pool) > 500:
        raise ValueError("Chat corpus empty or out of bounds")
    status = ("approved" if all(doc["metadata"]["legal_review_status"] == "approved" for doc in pool)
              else "pending_legal_review")
    return pool, status


def load_chat_corpus(root, bundle):
    manifest, _ = verify_published_bundle(root, bundle)
    docs = [json.loads(line) for line in (Path(bundle) / "candidates.jsonl")
            .read_text(encoding="utf-8").splitlines()]
    pool, status = select_pool(docs)
    return {"pool": pool, "status": status, "manifest_id": manifest["manifest_id"]}


def _atomic_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix="." + path.stem + "_", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            json.dump(data, stream, sort_keys=True)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


class EmbeddingCache:
    """Corpus vectors keyed by content hash; only new or changed chunks are paid for."""

    def __init__(self, path, *, model=MODEL, dimensions=1536):
        self.path, self.model, self.dimensions = Path(path), model, dimensions

    def _load(self):
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if (not isinstance(data, dict) or data.get("model") != self.model
                    or data.get("dimensions") != self.dimensions or not isinstance(data.get("vectors"), dict)):
                return {}
            vectors = data["vectors"]
            if vectors:
                validate_vectors(list(vectors.values()), len(vectors))
                if any(not all(math.isfinite(v) for v in vector) for vector in vectors.values()):
                    return {}
            return vectors
        except (OSError, ValueError, TypeError):
            return {}  # A corrupt or foreign cache is rebuilt, never trusted.

    def vectors_for(self, provider, pool):
        cached = self._load()
        missing, seen = [], set()
        for doc in pool:
            key = doc["metadata"]["content_sha256"]
            if key not in cached and key not in seen:
                missing.append(doc)
                seen.add(key)
        if missing:
            vectors = provider.embed_documents([doc["page_content"] for doc in missing])
            validate_vectors(vectors, len(missing))
            cached.update({doc["metadata"]["content_sha256"]: list(vector)
                           for doc, vector in zip(missing, vectors)})
            _atomic_json(self.path, {"model": self.model, "dimensions": self.dimensions, "vectors": cached})
        return [cached[doc["metadata"]["content_sha256"]] for doc in pool]


def migrate_runtime_files(root):
    """Copy (never move) runtime files from .venv to data/runtime/rag_v2, with an audit line."""
    old, new = Path(root) / ".venv", runtime_dir(root)
    for name in RUNTIME_FILES:
        source, target = old / name, new / name
        if not source.is_file() or target.exists():
            continue
        new.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        original = source.read_bytes()
        if sha256(target.read_bytes()).digest() != sha256(original).digest():
            target.unlink()
            raise ValueError("Runtime file migration verification failed")
        event = {"file": name, "from": f".venv/{name}", "to": (RUNTIME_SUBDIR / name).as_posix(),
                 "sha256": sha256(original).hexdigest(), "bytes": len(original),
                 "migrated_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with (new / "runtime_migrations.jsonl").open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(event, sort_keys=True) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
