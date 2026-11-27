"""Explicit OpenAI embeddings configuration and vector validation."""
import math
from numbers import Real

MODEL = "text-embedding-3-small"
DIMENSIONS = 1536


def validate_vectors(vectors, expected_count: int) -> None:
    if len(vectors) != expected_count:
        raise ValueError("Embedding count mismatch")
    for vector in vectors:
        if len(vector) != DIMENSIONS:
            raise ValueError("Embedding must have 1536 dimensions")
        if any(isinstance(v, bool) or not isinstance(v, Real) or not math.isfinite(v)
               for v in vector):
            raise ValueError("Embedding contains non-finite or non-numeric values")
        if not any(vector):
            raise ValueError("Zero vector is not valid for cosine retrieval")


def create_embeddings(api_key: str, *, max_retries: int = 2,
                      check_embedding_ctx_length: bool = True):
    if not api_key.strip():
        raise ValueError("Falta OPENAI_API_KEY")
    from langchain_openai import OpenAIEmbeddings
    # Use the official endpoint regardless of the legacy chat provider/base URL.
    return OpenAIEmbeddings(
        api_key=api_key, model=MODEL, dimensions=DIMENSIONS,
        base_url="https://api.openai.com/v1", chunk_size=64,
        max_retries=max_retries, request_timeout=60,
        check_embedding_ctx_length=check_embedding_ctx_length,
    )
