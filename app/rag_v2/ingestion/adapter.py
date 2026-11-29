"""Reuse legal processing without writing any legacy artifacts."""
from dataclasses import asdict, dataclass
from hashlib import sha256

from langchain_core.documents import Document

from app.config import Settings
from app.documents.cleaner import clean_legal_document
from app.documents.consolidator import MODIFICATION_RULES, article_status_map
from app.services.document_service import DOCUMENT_TITLES
from app.utils.chunking import split_text_into_chunks


@dataclass
class Source:
    key: str
    title: str
    file_sha256: str
    chunks: list[Document]


def prepare_sources(settings: Settings) -> list[Source]:
    """Pure filesystem reads: no DB, API calls or legacy output files.

    Legacy 'vigente' defaults are NOT evidence of verified current validity.
    Stage 4 intentionally quarantines the corpus until legal review is recorded.
    """
    if settings.chunk_size <= 0 or not 0 <= settings.chunk_overlap < settings.chunk_size:
        raise ValueError("Invalid chunk size/overlap")
    sources = []
    for path in sorted(settings.raw_data_dir.glob("*.txt")):
        raw = path.read_bytes()
        key = path.stem
        title = DOCUMENT_TITLES.get(key, key.replace("_", " ").title())
        chunks = split_text_into_chunks(
            clean_legal_document(raw.decode("utf-8")), document_id=key,
            source_title=title, chunk_size=settings.chunk_size,
            overlap=settings.chunk_overlap, article_status=article_status_map(key),
        )
        documents = []
        for chunk in chunks:
            metadata = asdict(chunk)
            metadata.pop("text")
            legacy_validity = chunk.vigencia
            status = {"historico": "historical", "derogado": "repealed",
                      "modificado": "modified"}.get(legacy_validity, "pending_review")
            metadata.update(
                source_key=key, source_chunk_id=f"rag-v2:{key}:{chunk.chunk_id}",
                content_sha256=sha256(chunk.text.encode("utf-8")).hexdigest(),
                validity_status=status, requires_review=True, excluded=True,
                legal_review_status="pending_review",
                validity_basis="legacy_status_not_independent_legal_verification",
                source_trace=[title],
                modification_rules=[asdict(rule) for rule in MODIFICATION_RULES
                                    if key in {"ordenanza_108_2012", "ordenanza_227_2019"}
                                    and (rule.target_article == chunk.article_label
                                    or (rule.target_article == "17.4" and chunk.article_label == "17")
                                    or rule.target_article == "TITULO I")],
                adapter_version=1,
            )
            documents.append(Document(id=metadata["source_chunk_id"],
                                      page_content=chunk.text, metadata=metadata))
        sources.append(Source(key, title, sha256(raw).hexdigest(), documents))
    return sources
