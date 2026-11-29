"""Execution requires explicit caller opt-in; dependencies are injectable."""
from app.rag_v2.embeddings.openai import validate_vectors
from langsmith import tracing_context


def ingest(sources, embeddings, repository):
    texts = [chunk.page_content for source in sources for chunk in source.chunks]
    if not texts:
        return 0
    vectors = []
    for offset in range(0, len(texts), 64):
        batch = texts[offset:offset + 64]
        with tracing_context(enabled=False):
            result = embeddings.embed_documents(batch)
        validate_vectors(result, len(batch))
        vectors.extend(result)
    return repository.save(sources, vectors)
