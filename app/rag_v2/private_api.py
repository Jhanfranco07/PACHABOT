"""Separate localhost-only experimental ASGI app; never mounted on citizen routes."""

import json
import base64
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
import os
import secrets
import re
import ssl
import socket
from dataclasses import replace
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import certifi
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import BASE_DIR, get_settings
from app.rag_v2.evaluation.budget import (BudgetExceeded, DisabledAsyncResource, GuardedChatResource,
                                          GuardedEmbeddingsResource, RunBudget)
from app.rag_v2.evaluation.real_corpus import (CHAT_MODEL, MODEL, Catalog, ExperimentalGraph,
                                               ExperimentalPgStore, ParentRetriever, build_plan,
                                               free_preflight, limits_from_plan, terms)
from app.rag_v2.evaluation.real_corpus import _scope_allows
from app.rag_v2.evaluation.real_corpus import NOTICE as GRAPH_NOTICE
from app.rag_v2.embeddings.openai import create_embeddings, validate_vectors
from app.rag_v2.orchestration.generator import create_answer_generator
from app.rag_v2.orchestration.graph import ABSTENTION
from app.rag_v2.orchestration.graph import RAGOrchestrator
from app.rag_v2.persistent_budget import PersistentRunBudget
from app.rag_v2.private_citizen_generation import (POLICY_VERSION, CitizenDraft, PrivateValidationError,
                                                    citation_relevant, create_private_citizen_generator,
                                                    validate_citizen_draft)
from app.rag_v2.private_conversation import (CLARIFICATION, is_simplification_request,
                                             local_reply, normalize, resolve_followup)


PLAN_ID = "98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f"
BUNDLE = Path("data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4")
PLAN_FILE = Path("data/rag_v2_candidates/etapa7_4/evaluation/v1-98bb0f74ef81aadc/evaluation_plan.json")
NOTICE = "EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE"
WEB_INDEX = BASE_DIR / "app/web/index.html"


class PrivateQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(pattern=r"^CA(0[1-9]|1[0-8])$")
    acknowledge_cost: bool = False


class FreeChatQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    text: str = Field(min_length=1, max_length=2000)


class RealActivation(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    confirm_cost: bool


class PrivateInputError(ValueError):
    """User input rejected before any paid call."""


def _public_openai_tls():
    context = ssl.create_default_context(cafile=certifi.where())
    with socket.create_connection(("api.openai.com", 443), timeout=10) as plain:
        with context.wrap_socket(plain, server_hostname="api.openai.com") as secure:
            issuer = " ".join(value for part in secure.getpeercert()["issuer"] for _, value in part)
            if "norton" in issuer.lower():
                raise ValueError("Intercepted TLS is not authorized")


class PrivateExperiment:
    """One bounded process session, fixed benchmark questions and no retries."""

    def __init__(self):
        plan_dir = (BASE_DIR / PLAN_FILE).parent
        saved = None
        if plan_dir.exists():
            checksums = json.loads((plan_dir / "checksums.json").read_text(encoding="utf-8"))
            if set(checksums) != {"evaluation_cases.jsonl", "evaluation_plan.json", "offline_report.json"}:
                raise ValueError("Experimental plan export inventory mismatch")
            if not all(sha256((plan_dir / name).read_bytes()).hexdigest() == expected
                       for name, expected in checksums.items()):
                raise ValueError("Experimental plan export checksum mismatch")
            saved = json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))
        plan, cases, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE,
                                       verification_mode="published", max_context_bytes=7000)
        if ((saved is not None and plan != saved) or plan["plan_id"] != PLAN_ID
                or get_settings().rag_engine != "legacy"):
            raise ValueError("Experimental plan or legacy boundary changed")
        if plan["max_retries"] != 0 or plan["embedding_request_upper_bound"] != 13 or plan["llm_request_upper_bound"] != 11:
            raise ValueError("Experimental request caps changed")
        _public_openai_tls()
        free_preflight(plan, pool)
        self.plan, self.cases, self.pool = plan, {case["id"]: case for case in cases}, pool
        self.budget = RunBudget(plan, "0.10")
        self.seen = set()
        self.graph = None

    def _graph(self):
        if self.graph is None:
            settings = get_settings()
            provider = create_embeddings(settings.openai_api_key, max_retries=0,
                                         check_embedding_ctx_length=False)
            provider.client = GuardedEmbeddingsResource(provider.client, self.budget, MODEL)
            provider.async_client = DisabledAsyncResource()
            generator = self._make_generator(settings.openai_api_key)
            limits = self._limits()
            generator.client = SimpleNamespace(chat=SimpleNamespace(completions=GuardedChatResource(
                generator.client.chat.completions, self.budget, CHAT_MODEL, limits.max_output_tokens)))
            vectors = provider.embed_documents([item["page_content"] for item in self.pool])
            validate_vectors(vectors, len(self.pool))
            catalog = Catalog(self.pool, self.plan["manifest_id"])
            store = ExperimentalPgStore(catalog, vectors)
            self.graph = self.graph_class(provider, ParentRetriever(store, catalog), generator,
                                           catalog, list(self.cases.values()), limits)
        return self.graph

    def _make_generator(self, api_key):
        return create_answer_generator(api_key, CHAT_MODEL)

    def _limits(self):
        return limits_from_plan(self.plan)

    graph_class = ExperimentalGraph

    def list_cases(self):
        return [{"case_id": case_id, "question": case["question"], "may_incur_cost": case["conclusive"]}
                for case_id, case in self.cases.items()]

    def answer(self, case_id, *, acknowledge_cost=False):
        if case_id not in self.cases or case_id in self.seen:
            raise ValueError("Unknown or already attempted experimental case")
        if self.cases[case_id]["conclusive"] and acknowledge_cost is not True:
            raise ValueError("Explicit cost acknowledgment required")
        self.seen.add(case_id)  # No repeat even after an uncertain provider failure.
        case = self.cases[case_id]
        if not case["conclusive"]:
            return {"case_id": case_id, "status": "abstained", "answer": ABSTENTION,
                    "reason": "controlled_case_non_conclusive", "trace": ["validate", "abstain"],
                    "references": [], "notice": NOTICE, "cost_usd": str(self.budget.actual)}
        if self.budget.halted:
            raise ValueError("Experimental budget halted")
        state = self._graph().invoke(case["question"])
        refs = [{key: ref.get(key) for key in ("source_id", "title", "article_label", "section_title")}
                for ref in state["references"]]
        return {"case_id": case_id, "status": state["status"], "answer": state["answer"],
                "reason": state["errors"][-1] if state["errors"] else None,
                "trace": state["trace"], "references": refs,
                "notice": NOTICE, "cost_usd": str(self.budget.actual)}


class FreeQuestionGraph(ExperimentalGraph):
    """Reuse experimental retrieval and selection with private citizen wording."""

    def _validate(self, state):
        return RAGOrchestrator._validate(self, state)

    def _generate(self, state):
        calls = {**state["calls"], "llm": 1}
        self.generator.repair_attempted = False
        self.generator.repair_result = "not_needed"
        self.generator.rejected_claim_indices = []
        self.generator.rejection_details = []
        self.generator.initial_claim_count = None
        self.generator.repair_claim_count = None
        try:
            draft = self.generator.generate(state["question"], state["context"],
                                            max_output_tokens=self.limits.max_output_tokens)
            self.generator.initial_claim_count = len(draft.claims) if isinstance(draft, CitizenDraft) else (
                len(draft["claims"]) if isinstance(draft, dict) and isinstance(draft.get("claims"), list) else None)
            try:
                checked = validate_citizen_draft(draft, state["context"])
            except PrivateValidationError as first_error:
                if first_error.detail not in {"term_overlap", "modality"}:
                    raise
                original = CitizenDraft.model_validate(draft)
                rejected = []
                for index, claim in enumerate(original.claims):
                    try:
                        validate_citizen_draft({"sufficient_evidence": True,
                                                "claims": [claim.model_dump()]}, state["context"])
                    except PrivateValidationError as claim_error:
                        if claim_error.detail not in {"term_overlap", "modality"}:
                            raise
                        rejected.append({"index": index, "detail": claim_error.detail})
                    if not citation_relevant(state.get("relevance_question") or state["question"],
                                             claim.quote, terms):
                        raise PrivateValidationError("paraphrase_unsupported", "permission_scope", index)
                self.generator.rejected_claim_indices = [item["index"] for item in rejected]
                self.generator.rejection_details = [item["detail"] for item in rejected]
                repair = getattr(getattr(self.generator, "inner", self.generator), "repair", None)
                if not callable(repair):
                    self.generator.repair_result = "unavailable"
                    raise first_error
                self.generator.repair_attempted = True
                calls["llm"] = 2
                repaired = repair(state["question"], state["context"], original, rejected,
                                  max_output_tokens=self.limits.max_output_tokens)
                if repaired is None:
                    self.generator.repair_attempted = False
                    calls["llm"] = 1
                    self.generator.repair_result = "budget_unavailable"
                    raise first_error
                self.generator.repair_claim_count = len(repaired.claims)
                if (not repaired.sufficient_evidence or len(repaired.claims) != len(original.claims)
                        or any((old.source_id, old.quote) != (new.source_id, new.quote)
                               for old, new in zip(original.claims, repaired.claims))):
                    self.generator.repair_result = "source_or_claim_changed"
                    raise PrivateValidationError("paraphrase_unsupported", "permission_scope")
                for index, claim in enumerate(repaired.claims):
                    source_words = set(normalize(claim.quote).split())
                    answer_words = set(normalize(claim.statement).split())
                    for condition in ({"no", "nunca", "sin"}, {"salvo", "excepto", "excepcion"},
                                      {"si", "cuando"}, {"solo", "unicamente"}):
                        if source_words & condition and not answer_words & condition:
                            self.generator.repair_result = "condition_omitted"
                            raise PrivateValidationError("paraphrase_unsupported", "permission_scope", index)
                try:
                    checked = validate_citizen_draft(repaired, state["context"])
                except PrivateValidationError:
                    self.generator.repair_result = "revalidation_rejected"
                    raise
                self.generator.repair_result = "revalidated"
            if checked is None:
                return self._failure(state, "generate", "insufficient_evidence", calls)
            relevance_question = state.get("relevance_question") or state["question"]
            if any(not citation_relevant(relevance_question, item["quote"], terms)
                   for item in checked["citations"]):
                self.generator.last_validation_codes = ["citation_not_directly_relevant"]
                if self.generator.repair_attempted:
                    self.generator.repair_result = "relevance_rejected"
                return self._failure(state, "generate", "citation_not_directly_relevant", calls)
            refs = [ref for ref in state["references"] if ref["source_id"] in checked["used_sources"]]
            if len(refs) != len(checked["used_sources"]):
                if self.generator.repair_attempted:
                    self.generator.repair_result = "reference_rejected"
                return self._failure(state, "generate", "reference_unknown", calls)
            if self.generator.repair_attempted:
                self.generator.repair_result = "accepted"
            return {"answer": checked["answer"], "citations": checked["citations"],
                    "validated_context": state["context"], "references": refs,
                    "status": "answered", "calls": calls, "trace": state["trace"] + ["generate"]}
        except Exception as error:
            from app.rag_v2.orchestration.generator import GenerationValidationError
            if self.generator.repair_attempted and self.generator.repair_result == "not_needed":
                self.generator.repair_result = "execution_error"
            code = (error.code if isinstance(error, (GenerationValidationError, PrivateValidationError))
                    else "format_invalid" if isinstance(error, ValidationError) else "generation_failed")
            self.generator.last_validation_codes = [code]
            if isinstance(error, PrivateValidationError) and error.detail:
                self.generator.last_validation_codes.append(error.detail)
            if isinstance(error, PrivateValidationError) and error.claim_index is not None:
                self.generator.last_validation_codes.append(f"claim_index:{error.claim_index}")
            return self._failure(state, "generate", code, calls)

    def generate_from_context(self, instruction, topic_question, context, references):
        """One guarded LLM call on previously validated evidence; no retrieval."""
        prompt = f"Pregunta documentada anterior: {topic_question}\nSolicitud actual: {instruction}"
        state = self._validate({"question": prompt})
        if state["errors"]:
            return {**state, **self._abstain(state)}
        state.update(context=context, references=references, retrieval_status="ok",
                     relevance_question=topic_question,
                     trace=state["trace"] + ["reuse_validated_evidence"])
        generated = self._generate(state)
        state.update(generated)
        if state["status"] != "answered":
            state.update(self._abstain(state))
        return state


class PrivateProcedureRetriever(ParentRetriever):
    """Prefer complete operative procedure parents for explicit process questions."""

    def retrieve(self, vector, *, top_k, min_similarity, question=""):
        ordinary = super().retrieve(vector, top_k=top_k, min_similarity=min_similarity, question=question)
        value = normalize(question)
        if (not re.search(r"\b(tramit\w*|solicit\w*|obten\w*)\b", value)
                or re.search(r"\b(renov\w*|cuesta|cost\w*|tasas?|sancion\w*|multas?|infraccion\w*)\b", value)):
            return ordinary
        scores = {item["candidate_id"]: item["similarity"] for item in self.last_ranking}
        parents = defaultdict(list)
        for hit in self.catalog.hits():
            parents[hit.metadata["parent_id"]].append(hit)
        direct = []
        for parent, parts in parents.items():
            parts.sort(key=lambda hit: hit.metadata["part_index"])
            if (not all(part.source_chunk_id in scores and scores[part.source_chunk_id] >= min_similarity
                        and _scope_allows(part, question) for part in parts)
                    or not parts[0].article_label):
                continue
            body = normalize(" ".join(part.content[part.metadata["body_offset"]:] for part in parts))
            if ("el tramite para" in body or "para obtener la autorizacion" in body
                    or ("solicitud" in body and "no otorga derecho" in body)):
                priority = (3 if "el tramite para" in body else
                            2 if "para obtener la autorizacion" in body else 1)
                direct.append((priority, max(scores[part.source_chunk_id] for part in parts), parent, parts))
        selected, seen = [], set()
        for _, score, parent, parts in sorted(direct, key=lambda row: (-row[0], -row[1], row[2])):
            if len(selected) + len(parts) > top_k or len(seen) >= 3:
                continue
            selected.extend(replace(part, similarity=score) for part in parts)
            seen.add(parent)
        if selected:
            return selected
        for hit in ordinary:
            parent = hit.metadata["parent_id"]
            if parent in seen:
                continue
            group = [part for part in ordinary if part.metadata["parent_id"] == parent]
            if len(selected) + len(group) <= top_k:
                selected.extend(group)
                seen.add(parent)
        return selected


class PrivateFreeChat(PrivateExperiment):
    graph_class = FreeQuestionGraph

    def _make_generator(self, api_key):
        return create_private_citizen_generator(api_key, CHAT_MODEL)

    def _graph(self):
        graph = super()._graph()
        if not isinstance(graph.retriever, PrivateProcedureRetriever):
            graph.retriever = PrivateProcedureRetriever(graph.retriever.store, graph.retriever.catalog)
        return graph

    def _limits(self):
        return replace(limits_from_plan(self.plan), max_output_tokens=600, llm_calls=2)

    def __init__(self):
        super().__init__()
        limit = os.getenv("RAG_V2_REAL_BUDGET_USD", "")
        if not limit:
            raise ValueError("Private budget not configured")
        max_limit = Decimal("25") if os.getenv("RAG_V2_ALLOW_HIGHER_BUDGET") == "1" else Decimal("0.10")
        # The published evaluation plan and its 13/11 request caps stay intact.
        # A private chat has its own finite technical caps and persistent money cap.
        chat_plan = dict(self.plan)
        chat_plan.update(embedding_request_upper_bound=256, llm_request_upper_bound=128,
                         embedding_token_upper_bound=2_000_000,
                         chat_input_token_upper_bound=3_000_000,
                         chat_output_token_upper_bound=128 * self._limits().max_output_tokens)
        self.budget = PersistentRunBudget(chat_plan, limit, BASE_DIR / ".venv/rag_v2_real_budget.json",
                                          max_limit=max_limit)
        self.budget.recover_legacy_chat_cap(self.plan)
        self.question_count = 0

    def respond(self, text, session):
        if (not isinstance(text, str) or not text.strip()
                or len(text.strip().encode("utf-8")) > limits_from_plan(self.plan).max_question_bytes):
            raise PrivateInputError("Private question length invalid")
        from app.rag_v2.private_hybrid import HybridConversation
        return HybridConversation(self).respond(text, session)

    def answer(self, text, *, previous_document_question=None, previous_evidence=None):
        if (not isinstance(text, str) or not text.strip()
                or len(text.strip().encode("utf-8")) > limits_from_plan(self.plan).max_question_bytes):
            raise PrivateInputError("Private question length invalid")
        reply = local_reply(text)
        if reply is not None:
            return {"status": "answered", "answer": reply, "reason": "local_conversation",
                    "trace": ["classify", "local_response"], "references": [], "simulated": False,
                    "documentary": False, "context_applied": False, "notice": NOTICE,
                    "cost_usd": str(self.budget.actual), "question_cost_usd": "0"}
        simplify = is_simplification_request(text)
        if (simplify and not (previous_document_question and previous_evidence)
                and not re.search(r"\bque (?:es|significa) \w{5,}\b|\bde (?:un |una |el |la )?\w{5,}\b",
                                  normalize(text))):
            question, context_applied = None, True
        elif simplify:
            question, context_applied = text.strip(), bool(previous_document_question and previous_evidence)
        else:
            question, context_applied = resolve_followup(
                text, previous_document_question, limits_from_plan(self.plan).max_question_bytes)
        if question is None:
            return {"status": "clarification", "answer": CLARIFICATION,
                    "reason": "document_context_required", "trace": ["classify", "clarify"],
                    "references": [], "simulated": False, "documentary": False,
                    "context_applied": context_applied, "notice": NOTICE,
                    "cost_usd": str(self.budget.actual), "question_cost_usd": "0"}
        if self.budget.halted:
            raise BudgetExceeded("Private budget halted")
        self.question_count += 1
        before = self.budget.actual
        before_reserved = self.budget.reserved
        status = "execution_error"
        state = None
        request_id = secrets.token_hex(8)
        try:
            if simplify and previous_document_question and previous_evidence:
                state = self._graph().generate_from_context(
                    question, previous_document_question,
                    previous_evidence["context"], previous_evidence["references"])
            else:
                state = self._graph().invoke(question)
            reason = state["errors"][-1] if state["errors"] else None
            technical = {"embedding_failed", "retrieval_failed", "invalid_evidence", "generation_failed",
                         "generation_incomplete", "format_invalid", "quote_not_literal", "reference_unknown",
                         "graph_execution_error"}
            status = "error" if reason in technical else state["status"]
            if self.budget.halted and getattr(self.budget, "failure", None) == "budget_or_request_limit":
                status, reason = "error", "budget_exhausted"
            refs = [{key: ref.get(key) for key in ("source_id", "title", "article_label", "section_title")}
                    for ref in state["references"]]
            answer = ("Se alcanzó el presupuesto privado o un límite técnico de solicitudes."
                      if reason == "budget_exhausted" else
                      "No pude completar la consulta por un problema técnico. Intenta de nuevo más tarde."
                      if status == "error" else state["answer"])
            return {"status": status, "answer": answer, "request_id": request_id,
                    "reason": reason,
                    "trace": state["trace"], "references": refs,
                    "citations": state.get("citations", []), "policy_version": POLICY_VERSION,
                    "_validated_context": state.get("validated_context"),
                    "_validated_references": state.get("references", []), "simulated": False,
                    "notice": NOTICE, "documentary": True, "context_applied": context_applied,
                    "cost_usd": str(self.budget.actual),
                    "question_cost_usd": str(self.budget.actual - before),
                    "question_reserved_usd": str(self.budget.reserved - before_reserved)}
        finally:
            graph = getattr(self, "graph", None)
            ranking = getattr(getattr(graph, "retriever", None), "last_ranking", []) if graph else []
            generator = getattr(graph, "generator", None) if graph else None
            record = {"request_id": request_id,
                      "question_sha256": sha256(text.strip().encode("utf-8")).hexdigest(),
                      "retrieval_query_sha256": sha256(question.encode("utf-8")).hexdigest(),
                      "status": status, "cost_usd": str(self.budget.actual - before),
                      "reserved_usd": str(self.budget.reserved - before_reserved),
                      "cumulative_cost_usd": str(self.budget.actual)}
            if state is not None:
                record["diagnostic"] = {
                    "policy_version": POLICY_VERSION, "context_reused": bool(simplify and previous_evidence),
                    "trace": state.get("trace", []), "errors": state.get("errors", []),
                    "retrieval_status": state.get("retrieval_status"), "calls": state.get("calls", {}),
                    "embedding_available": bool(state.get("query_embedding")),
                    "ranking": ranking[:100],
                    "retrieved": [{"candidate_id": hit.source_chunk_id, "similarity": round(hit.similarity, 6)}
                                  for hit in state.get("retrieved_chunks", [])],
                    "selected": [{"source_id": ref.get("source_id"),
                                  "candidate_id": ref.get("source_chunk_id"),
                                  "article": ref.get("article_label")}
                                 for ref in state.get("references", [])],
                    "selected_evidence_ids": [hit.source_chunk_id for hit in state.get("evidence", [])],
                    "selected_evidence": [{"candidate_id": hit.source_chunk_id,
                                           "document": hit.document_number,
                                           "article": hit.article_label,
                                           "section": hit.section_title,
                                           "similarity": round(hit.similarity, 6)}
                                          for hit in state.get("evidence", [])],
                    "context_sha256": sha256(state.get("context", "").encode("utf-8")).hexdigest(),
                    "context_bytes": len(state.get("context", "").encode("utf-8")),
                    "citation_count": len(state.get("citations", [])),
                    "generator_error_type": getattr(generator, "last_error_type", None),
                    "validation_codes": getattr(generator, "last_validation_codes", []),
                    "model_finish_reason": getattr(getattr(generator, "inner", None), "last_finish_reason", None),
                    "model_draft_shape": getattr(getattr(generator, "inner", None), "last_draft_shape", None),
                    "initial_claim_count": getattr(generator, "initial_claim_count", None),
                    "repair_claim_count": getattr(generator, "repair_claim_count", None),
                    "repair_attempted": bool(getattr(generator, "repair_attempted", False)),
                    "repair_result": getattr(generator, "repair_result", None),
                    "rejected_claim_indices": getattr(generator, "rejected_claim_indices", []),
                    "rejection_details": getattr(generator, "rejection_details", []),
                    "budget_failure": getattr(self.budget, "failure", None)}
            path = BASE_DIR / ".venv/rag_v2_real_queries.jsonl"
            with path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())


def create_private_app(service_factory=PrivateExperiment, *, query_model=PrivateQuery, demo=False,
                       chat_factory=None, real_chat=False):
    app = FastAPI(title="PachaBot RAG v2 private local experiment", docs_url=None,
                  redoc_url=None, openapi_url=None)
    lock = Lock()
    holder = {"service": None, "chat": None, "disabled": False, "sessions": {}}

    def require_local_enabled(request):
        settings = get_settings()
        enabled = os.getenv("RAG_V2_PRIVATE_API_ENABLED") == "1"
        local = request.client and request.client.host in {"127.0.0.1", "::1", "testclient"}
        if (holder["disabled"] or not enabled or settings.app_env != "development"
                or os.getenv("APP_ENV", settings.app_env) != "development"
                or settings.rag_engine != "legacy"
                or os.getenv("RAG_ENGINE", settings.rag_engine) != "legacy" or not local
                or (demo and os.getenv("RAG_V2_DEMO_MODE") != "1")
                or (real_chat and (os.getenv("RAG_V2_REAL_CHAT_ENABLED") != "1"
                                   or request.headers.get("host") not in {"127.0.0.1:8769", "testserver"}))):
            raise HTTPException(status_code=404, detail="Unavailable")

    def browser_session(request, *, write=False):
        require_local_enabled(request)
        session_id = request.cookies.get("pachabot_rag_v2_local")
        if not session_id or session_id not in holder["sessions"]:
            raise HTTPException(status_code=401, detail="Private browser session required")
        if write and (request.headers.get("origin") != "http://127.0.0.1:8769"
                      and request.headers.get("origin") != "http://testserver"):
            raise HTTPException(status_code=403, detail="Invalid origin")
        if write and request.headers.get("x-pachabot-private") != "1":
            raise HTTPException(status_code=403, detail="Private browser header required")
        return holder["sessions"][session_id]

    def authorize(request, authorization):
        require_local_enabled(request)
        token = os.getenv("RAG_V2_PRIVATE_API_TOKEN", "")
        if len(token) < 32 or not authorization or not secrets.compare_digest(authorization, f"Bearer {token}"):
            raise HTTPException(status_code=401, detail="Unauthorized")

    def current_service():
        if holder["service"] is None:
            holder["service"] = service_factory()
        return holder["service"]

    def current_chat():
        if holder["chat"] is None:
            if chat_factory is None:
                raise ValueError("Free chat disabled")
            holder["chat"] = chat_factory()
        return holder["chat"]

    @app.get("/experimental/original")
    def original_simulator(request: Request):
        require_local_enabled(request)
        if chat_factory is None:
            raise HTTPException(status_code=404, detail="Unavailable")
        html = WEB_INDEX.read_text(encoding="utf-8")
        marker = '<meta name="pachabot-private" content="0">'
        if html.count(marker) != 1:
            raise HTTPException(status_code=503, detail="Original simulator marker unavailable")
        html = html.replace(marker, '<meta name="pachabot-private" content="1">')
        if demo:
            demo_marker = '<meta name="pachabot-demo" content="0">'
            if html.count(demo_marker) != 1:
                raise HTTPException(status_code=503, detail="Demo marker unavailable")
            html = html.replace(demo_marker, '<meta name="pachabot-demo" content="1">')
        scripts = re.findall(r"<script>(.*?)</script>", html, re.DOTALL)
        styles = re.findall(r"<style>(.*?)</style>", html, re.DOTALL)
        if len(scripts) != 1 or len(styles) != 1:
            raise HTTPException(status_code=503, detail="Original simulator asset inventory changed")
        digest = lambda value: base64.b64encode(sha256(value.encode("utf-8")).digest()).decode("ascii")
        csp = ("default-src 'none'; script-src 'sha256-" + digest(scripts[0]) + "'; style-src 'sha256-"
               + digest(styles[0]) + "'; connect-src 'self'; img-src 'self' data:; "
               "form-action 'none'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'")
        response = HTMLResponse(html, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
                                              "Referrer-Policy": "no-referrer", "Content-Security-Policy": csp})
        if real_chat:
            session_id = request.cookies.get("pachabot_rag_v2_local")
            if session_id not in holder["sessions"]:
                session_id = secrets.token_urlsafe(32)
                if len(holder["sessions"]) >= 32:
                    holder["sessions"].clear()
                holder["sessions"][session_id] = {"active": False}
            response.set_cookie("pachabot_rag_v2_local", session_id, httponly=True, samesite="strict",
                                secure=False, path="/experimental", max_age=3600)
        return response

    @app.post("/experimental/free-chat")
    async def free_chat(request: Request, authorization: str | None = Header(default=None)):
        if demo:
            require_local_enabled(request)
        elif real_chat:
            session = browser_session(request, write=True)
        else:
            authorize(request, authorization)
        if chat_factory is None:
            raise HTTPException(status_code=404, detail="Unavailable")
        body = await request.body()
        if len(body) > 4096:
            raise HTTPException(status_code=413, detail="Request too large")
        try:
            payload = FreeChatQuery.model_validate_json(body)
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid private chat input") from None
        if real_chat and not session["active"]:
            reply = local_reply(payload.text)
            if reply is not None:
                chat = holder["chat"]
                return {"status": "answered", "answer": reply, "reason": "local_conversation",
                        "trace": ["classify", "local_response"], "references": [], "simulated": False,
                        "documentary": False, "context_applied": False, "notice": NOTICE,
                        "cost_usd": str(chat.budget.actual) if chat is not None else "0",
                        "question_cost_usd": "0"}
            raise HTTPException(status_code=409, detail="Activa RAG v2 real para consultar documentos; tu pregunta no se envió")
        def execute():
            with lock:
                if real_chat and not session["active"]:
                    raise ValueError("Real mode deactivated")
                if real_chat:
                    chat = current_chat()
                    if hasattr(chat, "respond"):
                        result = chat.respond(payload.text, session)
                    else:
                        result = chat.answer(
                            payload.text, previous_document_question=session.get("last_document_question"),
                            previous_evidence=session.get("last_document_evidence"))
                    context = result.pop("_validated_context", None)
                    refs = result.pop("_validated_references", [])
                    resolved_question = result.pop("_resolved_document_question", payload.text.strip())
                    if result.get("status") == "answered" and result.get("documentary") and context:
                        session["last_document_evidence"] = {"context": context, "references": refs}
                        if not result.get("context_applied"):
                            session["last_document_question"] = resolved_question
                    from app.rag_v2.private_hybrid import remember
                    remember(session, payload.text, result)
                    return result
                return current_chat().answer(payload.text)
        try:
            return await run_in_threadpool(execute)
        except BudgetExceeded:
            raise HTTPException(status_code=402, detail="Private budget or request cap reached") from None
        except PrivateInputError:
            raise HTTPException(status_code=422, detail="Private chat rejected") from None
        except ValueError:
            raise HTTPException(status_code=503, detail="Private chat unavailable") from None
        except Exception:
            raise HTTPException(status_code=503, detail="Private chat unavailable") from None

    @app.get("/experimental/private-config")
    def private_config(request: Request, authorization: str | None = Header(default=None)):
        if demo:
            require_local_enabled(request)
        elif real_chat:
            browser_session(request)
        else:
            authorize(request, authorization)
        if chat_factory is None:
            raise HTTPException(status_code=404, detail="Unavailable")
        return {"mode": "synthetic_demo" if demo else "private_real",
                "model": "sin proveedor" if demo else CHAT_MODEL,
                "generation_controls_locked": True}

    @app.get("/experimental/real/status")
    def real_status(request: Request):
        if not real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        session = browser_session(request)
        with lock:
            try:
                chat = current_chat()
                return {"active": session["active"], "budget": chat.budget.report(),
                        "questions_used": chat.question_count}
            except Exception:
                raise HTTPException(status_code=503, detail="Private preflight unavailable") from None

    @app.post("/experimental/real/activate")
    def real_activate(request: Request, payload: RealActivation):
        if not real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        session = browser_session(request, write=True)
        if not payload.confirm_cost:
            raise HTTPException(status_code=422, detail="Cost confirmation required")
        with lock:
            try:
                chat = current_chat()
                budget = chat.budget.report()
                if (budget["halted"] or Decimal(budget["reserved_upper_bound_usd"]) >= Decimal(budget["limit_usd"])):
                    raise ValueError("Budget or session limit exhausted")
                session["active"] = True
                return {"active": True, "budget": budget}
            except Exception:
                raise HTTPException(status_code=503, detail="Private activation unavailable") from None

    @app.post("/experimental/real/deactivate")
    def real_deactivate(request: Request):
        if not real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        session = browser_session(request, write=True)
        with lock:
            session["active"] = False
        return {"active": False}

    @app.post("/experimental/real/reset")
    def real_reset(request: Request):
        if not real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        session = browser_session(request, write=True)
        with lock:
            session.pop("last_document_question", None)
            session.pop("last_document_evidence", None)
            session.pop("history", None)
            session.pop("active_topic", None)
        return {"context_reset": True}

    @app.get("/experimental/simulator")
    def simulator(request: Request):
        require_local_enabled(request)
        return FileResponse(Path(__file__).with_name("private_simulator.html"),
                            headers={"Cache-Control": "no-store",
                                     "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self'; form-action 'none'; frame-ancestors 'none'; base-uri 'none'",
                                     "X-Content-Type-Options": "nosniff"})

    @app.get("/experimental/assets/{name}")
    def simulator_asset(name: str, request: Request):
        require_local_enabled(request)
        if name not in {"private_simulator.css", "private_simulator.js"}:
            raise HTTPException(status_code=404, detail="Unavailable")
        return FileResponse(Path(__file__).with_name(name), headers={"Cache-Control": "no-store",
                                                                "X-Content-Type-Options": "nosniff"})

    @app.get("/experimental/cases")
    async def cases(request: Request, authorization: str | None = Header(default=None)):
        authorize(request, authorization)
        if real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        def execute():
            with lock:
                return current_service().list_cases()
        try:
            return await run_in_threadpool(execute)
        except Exception:
            raise HTTPException(status_code=503, detail="Experimental service unavailable") from None

    @app.post("/experimental/query")
    async def query(request: Request, authorization: str | None = Header(default=None)):
        authorize(request, authorization)
        if real_chat:
            raise HTTPException(status_code=404, detail="Unavailable")
        body = bytearray()
        async for chunk in request.stream():
            body.extend(chunk)
            if len(body) > 4096:
                raise HTTPException(status_code=413, detail="Request too large")
        try:
            payload = query_model.model_validate_json(bytes(body))
        except ValidationError:
            raise HTTPException(status_code=422, detail="Invalid experimental input") from None

        def execute():
            with lock:
                return current_service().answer(payload.case_id,
                                                acknowledge_cost=payload.acknowledge_cost)

        try:
            return await run_in_threadpool(execute)
        except ValueError:
            raise HTTPException(status_code=422, detail="Case rejected or preflight unavailable") from None
        except Exception:
            raise HTTPException(status_code=503, detail="Experimental service unavailable") from None

    @app.post("/experimental/disable")
    def disable(request: Request, authorization: str | None = Header(default=None)):
        authorize(request, authorization)
        with lock:
            holder["disabled"] = True
        return {"status": "disabled"}

    return app


app = create_private_app()
