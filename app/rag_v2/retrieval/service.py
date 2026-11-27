"""A graph-ready use case accepting vectors, without producing embeddings."""
from typing import Sequence

from app.rag_v2.embeddings.openai import validate_vectors
from app.rag_v2.retrieval.contracts import SearchOptions, RetrievalResult, VectorDocumentStore


class VectorRetriever:
    def __init__(self, store: VectorDocumentStore):
        self.store = store

    def retrieve(self, vector: Sequence[float], *, top_k: int = 4,
                 min_similarity: float = 0.35) -> list[RetrievalResult]:
        options = SearchOptions(top_k, min_similarity)
        validate_vectors([vector], 1)
        return self.store.search_vector(vector, options)
