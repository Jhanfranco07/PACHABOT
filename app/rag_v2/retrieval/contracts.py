"""Small typed boundaries for future graph nodes and embedding providers."""
from dataclasses import dataclass
import math
from numbers import Real
from typing import Any, Protocol, Sequence


@dataclass(frozen=True)
class SearchOptions:
    top_k: int = 4
    min_similarity: float = 0.35

    def __post_init__(self):
        if type(self.top_k) is not int or not 1 <= self.top_k <= 100:
            raise ValueError("top_k must be an integer between 1 and 100")
        score = self.min_similarity
        if (isinstance(score, bool) or not isinstance(score, Real)
                or not math.isfinite(score) or not -1 <= score <= 1):
            raise ValueError("min_similarity must be finite and between -1 and 1")


@dataclass(frozen=True)
class RetrievalResult:
    chunk_id: str
    document_id: str
    source_chunk_id: str
    source_key: str
    title: str
    document_type: str
    document_number: str | None
    source_url: str | None
    content: str
    article_label: str | None
    section_title: str | None
    content_type: str | None
    knowledge_layer: str | None
    modified_by: str | None
    metadata: dict[str, Any]
    document_metadata: dict[str, Any]
    similarity: float


class QueryEmbeddingProvider(Protocol):
    """OpenAIEmbeddings already conforms; provider must use the indexed model.

    This stage never invokes this interface. The caller supplies an embedding.
    """
    def embed_query(self, text: str) -> list[float]: ...


class VectorDocumentStore(Protocol):
    def search_vector(self, vector: Sequence[float], options: SearchOptions) -> list[RetrievalResult]: ...
