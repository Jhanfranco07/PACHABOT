"""A bounded, acyclic LangGraph. All services are injected; no import-time I/O."""
from dataclasses import asdict
import json
import math

from langgraph.graph import StateGraph, START, END
from langsmith import tracing_context

from app.rag_v2.embeddings.openai import validate_vectors
from app.rag_v2.orchestration.contracts import AnswerDraft, GraphLimits, RAGState

ABSTENTION = ("No dispongo de evidencia documental habilitada y suficiente para responder "
              "esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.")


def _allowed(hit, threshold):
    """Defense at the injected-service boundary; SQL remains authoritative.

    Columns validity_status/excluded are enforced by PostgresVectorStore, not
    returned by RetrievalResult. Custom retrievers must honor that same contract.
    """
    if (not hit.content.strip() or not math.isfinite(hit.similarity) or hit.similarity < threshold
            or hit.similarity > 1 or hit.source_key.startswith(("rag-v2-smoke:", "virtual:"))
            or hit.source_chunk_id.startswith("rag-v2-smoke:")):
        return False
    for meta in [hit.metadata, hit.document_metadata]:
        if meta.get("legal_review_status") != "approved":
            return False
        for key in ["excluded", "exclude_from_retrieval", "requires_review", "integration_probe",
                    "synthetic_evaluation_only", "superseded_by_ingestion"]:
            if key in meta and meta[key] is not False:
                return False
    return True


class RAGOrchestrator:
    def __init__(self, embeddings, retriever, generator, limits=None):
        self.embeddings, self.retriever, self.generator = embeddings, retriever, generator
        self.limits = limits or GraphLimits()
        graph = StateGraph(RAGState)
        for name, node in [("validate", self._validate), ("embed", self._embed),
                           ("retrieve", self._retrieve), ("evaluate", self._evaluate),
                           ("generate", self._generate), ("abstain", self._abstain)]:
            graph.add_node(name, node)
        graph.add_edge(START, "validate")
        graph.add_conditional_edges("validate", lambda s: "abstain" if s["errors"] else "embed",
                                    {"abstain": "abstain", "embed": "embed"})
        graph.add_conditional_edges("embed", lambda s: "abstain" if s["errors"] else "retrieve",
                                    {"abstain": "abstain", "retrieve": "retrieve"})
        graph.add_conditional_edges("retrieve", lambda s: "abstain" if s["errors"] else "evaluate",
                                    {"abstain": "abstain", "evaluate": "evaluate"})
        graph.add_conditional_edges("evaluate", lambda s: "generate" if s["evidence"] else "abstain",
                                    {"generate": "generate", "abstain": "abstain"})
        graph.add_conditional_edges("generate", lambda s: "abstain" if s["status"] != "answered" else "end",
                                    {"abstain": "abstain", "end": END})
        graph.add_edge("abstain", END)
        self._graph = graph.compile()  # No checkpoint, cache, remote store or tools.

    def invoke(self, question) -> RAGState:
        # A fresh state and disabled tracing prevent untrusted caller state from
        # injecting evidence, counters or answers, and prevent external trace exports.
        with tracing_context(enabled=False):
            return self._graph.invoke({"question": question}, config={"callbacks": [], "recursion_limit": 10})

    def _validate(self, state):
        raw = state.get("question")
        try:
            valid = isinstance(raw, str) and bool(raw.strip()) and len(raw.encode("utf-8")) <= self.limits.max_question_bytes
        except UnicodeError:
            valid = False
        return dict(original_question=raw if isinstance(raw, str) else "", question=raw.strip() if valid else "",
                    query_embedding=[], retrieved_chunks=[], evidence=[], references=[], context="",
                    retrieval_status="not_started", status="processing", answer="",
                    errors=[] if valid else ["invalid_query"], trace=["validate"],
                    calls={"embedding": 0, "retrieval": 0, "llm": 0})

    def _failure(self, state, node, code, calls=None):
        return {"errors": state["errors"] + [code], "trace": state["trace"] + [node],
                "calls": calls or state["calls"],
                "retrieval_status": "error" if node in {"retrieve", "evaluate"} else state["retrieval_status"]}

    def _embed(self, state):
        if not self.limits.embedding_calls:
            return self._failure(state, "embed", "embedding_budget")
        calls = {**state["calls"], "embedding": 1}
        try:
            vector = self.embeddings.embed_query(state["question"])
            validate_vectors([vector], 1)
            return {"query_embedding": list(vector), "calls": calls, "trace": state["trace"] + ["embed"]}
        except Exception:
            return self._failure(state, "embed", "embedding_failed", calls)

    def _retrieve(self, state):
        if not self.limits.retrieval_calls:
            return self._failure(state, "retrieve", "retrieval_budget")
        calls = {**state["calls"], "retrieval": 1}
        try:
            hits = self._search(state)
            if not isinstance(hits, list) or len(hits) > self.limits.top_k:
                raise ValueError("Retriever violated result bound")
            return {"retrieved_chunks": hits, "calls": calls,
                    "retrieval_status": "ok" if hits else "empty", "trace": state["trace"] + ["retrieve"]}
        except Exception:
            return self._failure(state, "retrieve", "retrieval_failed", calls)

    def _search(self, state):
        return self.retriever.retrieve(state["query_embedding"], top_k=self.limits.top_k,
                                       min_similarity=self.limits.min_similarity)

    def _evaluate(self, state):
        evidence, references, payload, seen = [], [], [], set()
        try:
            for hit in state["retrieved_chunks"]:
                if not _allowed(hit, self.limits.min_similarity) or hit.chunk_id in seen:
                    continue
                sid = f"S{len(evidence) + 1}"
                item = {"source_id": sid, "content": hit.content}
                proposed = json.dumps(payload + [item], ensure_ascii=False)
                if len(proposed.encode("utf-8")) > self.limits.max_context_bytes or len(hit.content) < 20:
                    continue  # Whole chunks only; do not cut legal conditions/exceptions.
                evidence.append(hit)
                seen.add(hit.chunk_id)
                payload.append(item)
                data = asdict(hit)
                references.append({"source_id": sid, **{k: data[k] for k in [
                    "chunk_id", "document_id", "source_chunk_id", "source_key", "title", "article_label",
                    "section_title", "document_number", "source_url", "modified_by", "metadata", "document_metadata"]}})
            return {"evidence": evidence, "references": references,
                    "context": json.dumps(payload, ensure_ascii=False),
                    "retrieval_status": state["retrieval_status"] if evidence else "rejected" if state["retrieved_chunks"] else "empty",
                    "trace": state["trace"] + ["evaluate"]}
        except Exception:
            return {**self._failure(state, "evaluate", "invalid_evidence"), "evidence": [], "references": []}

    def _generate(self, state):
        if not self.limits.llm_calls:
            return self._failure(state, "generate", "llm_budget")
        calls = {**state["calls"], "llm": 1}
        try:
            draft = self.generator.generate(state["question"], state["context"],
                                             max_output_tokens=self.limits.max_output_tokens)
            draft = AnswerDraft.model_validate(draft.model_dump() if isinstance(draft, AnswerDraft) else draft)
            if not draft.sufficient_evidence or not draft.excerpts:
                return self._failure(state, "generate", "insufficient_evidence", calls)
            texts = {item["source_id"]: item["content"] for item in json.loads(state["context"])}
            for excerpt in draft.excerpts:
                if excerpt.source_id not in texts or excerpt.quote not in texts[excerpt.source_id]:
                    raise ValueError("Unsupported quote or reference")
            used = {excerpt.source_id for excerpt in draft.excerpts}
            answer = "Segun las fuentes documentales recuperadas:\n" + "\n".join(
                f'[{e.source_id}] "{e.quote}"' for e in draft.excerpts)
            return {"answer": answer, "references": [r for r in state["references"] if r["source_id"] in used],
                    "status": "answered", "calls": calls, "trace": state["trace"] + ["generate"]}
        except Exception:
            return self._failure(state, "generate", "generation_failed", calls)

    def _abstain(self, state):
        return {"status": "abstained", "answer": ABSTENTION, "references": [],
                "trace": state["trace"] + ["abstain"]}
