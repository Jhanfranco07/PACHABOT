from dataclasses import dataclass
from typing import Any, Literal, Protocol, TypedDict

from pydantic import BaseModel, ConfigDict, Field

from app.rag_v2.retrieval.contracts import RetrievalResult, SearchOptions


class EvidenceQuote(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    source_id: str = Field(min_length=1, max_length=16)
    quote: str = Field(min_length=20, max_length=2000)


class AnswerDraft(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    sufficient_evidence: bool
    excerpts: list[EvidenceQuote] = Field(max_length=3)


class AnswerGenerator(Protocol):
    def generate(self, question: str, context: str, *, max_output_tokens: int) -> AnswerDraft: ...


class Retriever(Protocol):
    def retrieve(self, vector, *, top_k: int, min_similarity: float) -> list[RetrievalResult]: ...


@dataclass(frozen=True)
class GraphLimits:
    top_k: int = 4
    min_similarity: float = 0.35
    max_question_bytes: int = 2048
    max_context_bytes: int = 8000
    max_output_tokens: int = 600
    embedding_calls: int = 1
    retrieval_calls: int = 1
    llm_calls: int = 1

    def __post_init__(self):
        SearchOptions(self.top_k, self.min_similarity)
        for name, ceiling in [("max_question_bytes", 2048), ("max_context_bytes", 8000),
                              ("max_output_tokens", 600)]:
            value = getattr(self, name)
            if type(value) is not int or not 1 <= value <= ceiling:
                raise ValueError(f"Invalid {name}")
        for name in ["embedding_calls", "retrieval_calls", "llm_calls"]:
            if type(getattr(self, name)) is not int or getattr(self, name) not in {0, 1}:
                raise ValueError(f"Invalid {name}")


class Reference(TypedDict):
    source_id: str
    chunk_id: str
    document_id: str
    source_chunk_id: str
    source_key: str
    title: str
    article_label: str | None
    section_title: str | None
    document_number: str | None
    source_url: str | None
    modified_by: str | None
    metadata: dict[str, Any]
    document_metadata: dict[str, Any]


class RAGState(TypedDict, total=False):
    original_question: str
    question: str
    query_embedding: list[float]
    retrieved_chunks: list[RetrievalResult]
    evidence: list[RetrievalResult]
    references: list[Reference]
    context: str
    retrieval_status: Literal["not_started", "ok", "empty", "error", "rejected"]
    status: Literal["processing", "answered", "abstained"]
    answer: str
    errors: list[str]
    trace: list[str]
    calls: dict[str, int]
