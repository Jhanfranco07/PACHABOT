"""Local reconstructed legacy chunks; separate from Stage 7 protected audit."""

from dataclasses import asdict
from hashlib import sha256
import json

from app.config import BASE_DIR
from app.config import get_settings
from app.documents.cleaner import clean_legal_document
from app.documents.consolidator import article_status_map
from app.services.document_service import DOCUMENT_TITLES
from app.utils.chunking import split_text_into_chunks
from app.models.schemas import DocumentChunk
from app.services.retrieval_service import RetrievalService
import logging


def test_local_reconstruction_hashes_and_structure():
    baseline = json.loads((BASE_DIR / "data/processed/legacy_reconstruction_baseline_v1.json").read_text(encoding="utf-8"))
    assert baseline["kind"] == "new_local_reconstruction_not_historical_stage7"
    assert len(baseline["sha256"]) == 4
    for name, expected in baseline["sha256"].items():
        assert sha256((BASE_DIR / name).read_bytes()).hexdigest() == expected
    chunks = json.loads((BASE_DIR / "data/processed/chunks.json").read_text(encoding="utf-8"))
    assert len(chunks) == baseline["chunks"] == 263
    assert all(row["chunk_id"] and row["document_id"] and row["text"] for row in chunks)


def test_local_reconstruction_replays_exact_chunks_without_writes():
    baseline = json.loads((BASE_DIR / "data/processed/legacy_reconstruction_baseline_v1.json").read_text(encoding="utf-8"))
    settings = baseline["provenance"]
    result = []
    for name in settings["source_paths"]:
        path = BASE_DIR / name
        key = path.stem
        result.extend(asdict(chunk) for chunk in split_text_into_chunks(
            clean_legal_document(path.read_text(encoding="utf-8")),
            document_id=key,
            source_title=DOCUMENT_TITLES.get(key, key.replace("_", " ").title()),
            chunk_size=settings["chunk_size"],
            overlap=settings["chunk_overlap"],
            article_status=article_status_map(key),
        ))
    stored = json.loads((BASE_DIR / "data/processed/chunks.json").read_text(encoding="utf-8"))
    assert result == stored


def test_reconstructed_chunks_support_isolated_legacy_retrieval(tmp_path):
    settings = get_settings()
    settings.vectorstore_dir = tmp_path / "vectorstore"
    settings.vectorizer_file = settings.vectorstore_dir / "tfidf_vectorizer.joblib"
    settings.matrix_file = settings.vectorstore_dir / "tfidf_matrix.joblib"
    rows = json.loads((BASE_DIR / "data/processed/chunks.json").read_text(encoding="utf-8"))
    service = RetrievalService(settings, logging.getLogger("legacy_rebuild_test"))
    service.build_index([DocumentChunk(**row) for row in rows])
    assert len(service.chunks) == 263
    hits = service.search("artículo 21 golosinas registro sanitario", top_k=4)
    assert hits and all(hit.document_id for hit in hits)
