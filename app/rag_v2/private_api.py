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
from dataclasses import asdict, replace
from pathlib import Path
from threading import Lock
from types import SimpleNamespace

import certifi
from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import FileResponse, HTMLResponse
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.config import BASE_DIR, get_settings
from app.rag_v2.evaluation.budget import (BudgetExceeded, DisabledAsyncResource, GuardedChatResource,
                                          GuardedEmbeddingsResource, RunBudget)
from app.rag_v2.evaluation.real_corpus import (CHAT_MODEL, MODEL, Catalog, ExperimentalGraph,
                                               ExperimentalPgStore, MemoryVectorStore, ParentRetriever,
                                               build_plan, free_preflight, limits_from_plan, terms)
from app.rag_v2.evaluation.real_corpus import _scope_allows
from app.rag_v2.evaluation.real_corpus import NOTICE as GRAPH_NOTICE
from app.rag_v2.embeddings.openai import create_embeddings, validate_vectors
from app.rag_v2.orchestration.generator import create_answer_generator
from app.rag_v2.orchestration.graph import ABSTENTION
from app.rag_v2.orchestration.contracts import RAGState
from app.rag_v2.orchestration.graph import RAGOrchestrator
from app.rag_v2.persistent_budget import PersistentRunBudget, ProviderCooldown
from app.rag_v2.private_chat_runtime import (CHAT_LIMITS, EmbeddingCache, budget_plan, load_chat_corpus,
                                             migrate_runtime_files, runtime_dir)
from app.rag_v2.private_answer import (LIST_TYPES, citizen_abstention, compose, drop_misplaced_yes,
                                       outside_coverage, unconfirmed_topics, validate_example)
from app.rag_v2.private_citizen_generation import (POLICY_VERSION, REPAIRABLE_DETAILS, CitizenDraft,
                                                    PrivateValidationError, assess_claims, citation_relevant,
                                                    create_private_citizen_generator, draft_sources,
                                                    lexical_link)
from app.rag_v2.private_conversation import (CLARIFICATION, is_simplification_request,
                                             local_reply, normalize, resolve_followup)


PLAN_ID = "98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f"
BUNDLE = Path("data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4")
PLAN_FILE = Path("data/rag_v2_candidates/etapa7_4/evaluation/v1-98bb0f74ef81aadc/evaluation_plan.json")
NOTICE = "EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE"
WEB_INDEX = BASE_DIR / "app/web/index.html"
# Private copy of the citizen simulator; the legacy /simulator page is never edited for RAG v2.
PRIVATE_WEB = Path(__file__).with_name("private_citizen.html")
RUNTIME_ROOT = BASE_DIR  # Runtime files live under RUNTIME_ROOT/data/runtime/rag_v2.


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


class PrivateRAGState(RAGState, total=False):
    """Chat-only keys. LangGraph silently drops keys missing from the schema, so
    citations and the validated context must be declared to survive invoke()."""
    citations: list[dict]
    validated_context: str
    relevance_question: str
    answer_type: str
    steps: list[str]
    unconfirmed: list[str]
    example: str


class FreeQuestionGraph(ExperimentalGraph):
    """Reuse experimental retrieval and selection with private citizen wording."""

    def __init__(self, embeddings, retriever, generator, catalog, cases, limits=CHAT_LIMITS):
        super().__init__(embeddings, retriever, generator, catalog, cases, limits)
        # Same acyclic topology as RAGOrchestrator, compiled on the chat schema.
        graph = StateGraph(PrivateRAGState)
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
        self._graph = graph.compile()

    def _validate(self, state):
        return RAGOrchestrator._validate(self, state)

    def _evaluate(self, state):
        """Keep every complete legal parent; drop only parents missing a part."""
        accepted, seen, payload = [], set(), []
        for hit in state["retrieved_chunks"]:
            if (not self.catalog.accepts(hit) or hit.source_chunk_id in seen
                    or not -1 <= hit.similarity <= 1 or hit.similarity < self.limits.min_similarity
                    or not _scope_allows(hit, state["question"])):
                continue
            item = {"source_id": f"S{len(accepted) + 1}", "content": hit.content}
            if len(json.dumps(payload + [item], ensure_ascii=False).encode("utf-8")) > self.limits.max_context_bytes:
                continue
            payload.append(item)
            accepted.append(hit)
            seen.add(hit.source_chunk_id)
        expected, selected = defaultdict(set), defaultdict(set)
        for hit in self.catalog.hits():
            expected[hit.metadata["parent_id"]].add(hit.source_chunk_id)
        for hit in accepted:
            selected[hit.metadata["parent_id"]].add(hit.source_chunk_id)
        # A glossary entry ("j) Zonas rigidas. - ...") is a self-contained definition:
        # the part that defines the asked term may stand without its sibling parts.
        evidence = [hit for hit in accepted if selected[hit.metadata["parent_id"]] == expected[hit.metadata["parent_id"]]
                    or defines_asked_term(hit.content, state["question"])]
        payload, references = [], []
        for hit in evidence:  # Renumber so source ids stay contiguous after a drop.
            item = {"source_id": f"S{len(payload) + 1}", "content": hit.content}
            payload.append(item)
            references.append({"source_id": item["source_id"],
                               **{k: v for k, v in asdict(hit).items() if k not in {"content", "similarity"}}})
        return {"evidence": evidence, "references": references,
                "context": json.dumps(payload, ensure_ascii=False),
                "retrieval_status": "ok" if evidence else "rejected", "trace": state["trace"] + ["evaluate"]}

    def _claim_relevant(self, question, claim, sources, answer_type):
        if citation_relevant(question, claim.quote, terms):
            return True
        # A single step, requirement or numbered obligation rarely repeats the
        # topic words: its whole literal article must be on topic and, outside
        # lists, the quote itself must share a substantive word with the question.
        if not citation_relevant(question, sources.get(claim.source_id, ""), terms):
            return False
        return answer_type in LIST_TYPES or lexical_link(question, claim.quote)

    def _verdicts(self, draft, state):
        relevance_question = state.get("relevance_question") or state["question"]
        sources = draft_sources(state["context"])
        verdicts = []
        for index, claim, error in assess_claims(draft, state["context"]):
            if error is None or error.code == "paraphrase_unsupported":
                if claim.source_id in sources and not self._claim_relevant(
                        relevance_question, claim, sources, draft.answer_type):
                    # A wording repair cannot make an off-topic quote relevant.
                    error = PrivateValidationError("citation_not_directly_relevant", claim_index=index)
            verdicts.append((index, claim, error))
        return verdicts

    def _generate(self, state):
        calls = {**state["calls"], "llm": 1}
        generator = self.generator
        generator.repair_attempted = False
        generator.repair_result = "not_needed"
        generator.rejected_claim_indices = []
        generator.rejection_details = []
        generator.initial_claim_count = None
        generator.repair_claim_count = None
        generator.dropped_claim_indices = []
        generator.example_result = None
        try:
            draft = generator.generate(state["question"], state["context"],
                                       max_output_tokens=self.limits.max_output_tokens)
            generator.initial_claim_count = len(draft.claims) if isinstance(draft, CitizenDraft) else (
                len(draft["claims"]) if isinstance(draft, dict) and isinstance(draft.get("claims"), list) else None)
            original = CitizenDraft.model_validate(draft)
            if not original.sufficient_evidence or not original.claims:
                return self._failure(state, "generate", "insufficient_evidence", calls)
            verdicts = self._verdicts(original, state)
            final = original
            repairable = [(index, error) for index, _, error in verdicts
                          if error is not None and error.detail in REPAIRABLE_DETAILS]
            generator.rejected_claim_indices = [index for index, _ in repairable]
            generator.rejection_details = [error.detail for _, error in repairable]
            repair = getattr(getattr(generator, "inner", generator), "repair", None)
            if repairable and not callable(repair):
                generator.repair_result = "unavailable"
            elif repairable:
                generator.repair_attempted = True
                calls["llm"] = 2
                repaired = repair(state["question"], state["context"], original,
                                  [{"index": index, "detail": error.detail} for index, error in repairable],
                                  max_output_tokens=self.limits.max_output_tokens)
                if repaired is None:
                    generator.repair_attempted = False
                    calls["llm"] = 1
                    generator.repair_result = "budget_unavailable"
                else:
                    generator.repair_claim_count = len(repaired.claims)
                    if (not repaired.sufficient_evidence or len(repaired.claims) != len(original.claims)
                            or any((old.source_id, old.quote) != (new.source_id, new.quote)
                                   for old, new in zip(original.claims, repaired.claims))):
                        generator.repair_result = "source_or_claim_changed"
                        verdicts = [(index, claim, error if error is None or error.detail not in REPAIRABLE_DETAILS
                                     else PrivateValidationError("paraphrase_unsupported", "repair_changed_source",
                                                                 index))
                                    for index, claim, error in verdicts]
                    else:
                        # The repaired draft passes the same bidirectional rules as a first draft.
                        repaired = repaired.model_copy(update={"answer_type": original.answer_type,
                                                               "example": original.example})
                        verdicts = self._verdicts(repaired, state)
                        final = repaired
                        failed = [error for _, _, error in verdicts if error is not None]
                        generator.repair_result = ("accepted" if not failed else
                                                   "partial" if len(failed) < len(verdicts) else
                                                   "condition_omitted" if failed[0].detail in {"polarity", "condition_omitted"}
                                                   else "revalidation_rejected")
            kept = [(index, claim) for index, claim, error in verdicts if error is None]
            errors = [error for _, _, error in verdicts if error is not None]
            if not kept:
                raise errors[0]
            dropped_by_validation = [error.claim_index for error in errors
                                     if error.code != "citation_not_directly_relevant"]
            generator.dropped_claim_indices = [error.claim_index for error in errors]
            if errors:
                generator.last_validation_codes = sorted({error.detail or error.code for error in errors})
            used = {claim.source_id for _, claim in kept}
            refs = [ref for ref in state["references"] if ref["source_id"] in used]
            if len(refs) != len(used):
                if generator.repair_attempted:
                    generator.repair_result = "reference_rejected"
                return self._failure(state, "generate", "reference_unknown", calls)
            claims = drop_misplaced_yes(state["question"], [claim for _, claim in kept])
            example, generator.example_result = validate_example(final.example, dict(kept))
            if final.example is not None and example is not None:
                generator.example_result = "shown"
            unconfirmed = unconfirmed_topics(state.get("relevance_question") or state["question"],
                                             final.answer_type, claims, dropped_by_validation)
            answer, steps = compose(final.answer_type, claims, unconfirmed, example)
            return {"answer": answer, "citations": [{"source_id": c.source_id, "quote": c.quote} for c in claims],
                    "validated_context": state["context"], "references": refs,
                    "answer_type": final.answer_type, "steps": steps, "unconfirmed": unconfirmed,
                    "example": example or "",
                    "status": "answered", "calls": calls, "trace": state["trace"] + ["generate"]}
        except Exception as error:
            from app.rag_v2.orchestration.generator import GenerationValidationError
            if generator.repair_attempted and generator.repair_result == "not_needed":
                generator.repair_result = "execution_error"
            code = (error.code if isinstance(error, (GenerationValidationError, PrivateValidationError))
                    else "format_invalid" if isinstance(error, ValidationError) else "generation_failed")
            generator.last_validation_codes = [code]
            if isinstance(error, PrivateValidationError) and error.detail:
                generator.last_validation_codes.append(error.detail)
            if isinstance(error, PrivateValidationError) and error.claim_index is not None:
                generator.last_validation_codes.append(f"claim_index:{error.claim_index}")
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


GLOSSARY_ENTRY = re.compile(r"^\s*[a-z]\)\s*([^.\n]{3,60}?)\s*\.\s*-", re.MULTILINE)
# Defined terms too general to signal a definitional need in most questions.
GENERAL_TERMS = frozenset({"autorizacion municipal", "comercio en la via publica", "via publica",
                           "espacio publico"})


def _stem_words(text):
    return [word[:-1] if len(word) > 3 and word.endswith("s") else word for word in normalize(text).split()]


def defines_asked_term(content, question):
    """True when `content` holds a glossary entry for a specific multi-word term the question names."""
    asked = set(_stem_words(question))
    for term in GLOSSARY_ENTRY.findall(content):
        words = _stem_words(term)
        if len(words) >= 2 and normalize(term) not in GENERAL_TERMS and set(words) <= asked:
            return True
    return False


class PrivateProcedureRetriever(ParentRetriever):
    """Prefer complete operative procedure parents for explicit process questions."""

    def retrieve(self, vector, *, top_k, min_similarity, question=""):
        selected = self._select(vector, top_k=top_k, min_similarity=min_similarity, question=question)
        return self._with_definition(selected, top_k, min_similarity, question)

    def _with_definition(self, selected, top_k, min_similarity, question):
        """Add the ordinance's own definition when the question names a defined term.

        "¿Puedo vender en una zona rígida?" is answered by the definition ("no se
        autoriza el ejercicio del comercio"), which vector search ranked 12th. Only
        multi-word, specific terms count, and the chunk must still pass the similarity floor.
        """
        scores = {item["candidate_id"]: item["similarity"] for item in self.last_ranking}
        for hit in self.catalog.hits():
            if (not defines_asked_term(hit.content, question)
                    or scores.get(hit.source_chunk_id, 0) < min_similarity):
                continue
            if any(item.chunk_id == hit.chunk_id for item in selected):
                return selected
            rest = [item for item in selected if item.chunk_id != hit.chunk_id][:max(top_k - 1, 0)]
            return [replace(hit, similarity=scores[hit.source_chunk_id])] + rest
        return selected

    def _select(self, vector, *, top_k, min_similarity, question=""):
        ordinary = super().retrieve(vector, top_k=top_k, min_similarity=min_similarity, question=question)
        value = normalize(question)
        procedural = re.search(r"\b(tramit\w*|solicit\w*|obten\w*)\b", value)
        # "¿Qué requisitos necesito para vender?" names the requirements article only by
        # topic; vector search alone ranked it outside the top four. Ferias have their own rules.
        requirements = (re.search(r"\b(requisit\w*|documentos?|papeles)\b|necesito para|se necesita", value)
                        and not re.search(r"\b(ferias?|eventos?)\b", value))
        if (not (procedural or requirements)
                or re.search(r"\b(cuesta|cost\w*|tasas?|sancion\w*|multas?|infraccion\w*)\b", value)
                or (re.search(r"\brenov\w*", value) and not requirements)):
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
                if requirements and not procedural:
                    priority = 3 if "para obtener la autorizacion" in body else 2 if "el tramite para" in body else 1
                else:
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


class PrivateFreeChat:
    """Private paid chat with its own limits and ledger; independent from PLAN_ID.

    The published benchmark (PrivateExperiment) keeps its plan and request caps.
    A changed benchmark plan or evaluation code therefore cannot stop the chat.
    """

    graph_class = FreeQuestionGraph

    def __init__(self):
        if get_settings().rag_engine != "legacy":
            raise ValueError("Legacy boundary changed")
        limit = os.getenv("RAG_V2_REAL_BUDGET_USD", "")
        if not limit:
            raise ValueError("Private budget not configured")
        max_limit = Decimal("25") if os.getenv("RAG_V2_ALLOW_HIGHER_BUDGET") == "1" else Decimal("0.10")
        self.corpus = load_chat_corpus(BASE_DIR, BASE_DIR / BUNDLE)
        self.pool = self.corpus["pool"]
        _public_openai_tls()
        migrate_runtime_files(RUNTIME_ROOT)
        self.runtime = runtime_dir(RUNTIME_ROOT)
        # Ledgers written by older versions carry the benchmark PLAN_ID; their
        # spend and reservations are kept under the chat's own identity.
        self.budget = PersistentRunBudget(budget_plan(), limit, self.runtime / "rag_v2_real_budget.json",
                                          max_limit=max_limit, legacy_plan_ids={PLAN_ID})
        self.budget.recover_transient_halt()
        self.question_count = 0
        self.graph = None

    def _make_generator(self, api_key):
        return create_private_citizen_generator(api_key, CHAT_MODEL)

    def _limits(self):
        return CHAT_LIMITS

    def _graph(self):
        if self.graph is None:
            settings = get_settings()
            provider = create_embeddings(settings.openai_api_key, max_retries=0,
                                         check_embedding_ctx_length=False)
            provider.client = GuardedEmbeddingsResource(provider.client, self.budget, MODEL)
            provider.async_client = DisabledAsyncResource()
            generator = self._make_generator(settings.openai_api_key)
            generator.client = SimpleNamespace(chat=SimpleNamespace(completions=GuardedChatResource(
                generator.client.chat.completions, self.budget, CHAT_MODEL, CHAT_LIMITS.max_output_tokens)))
            # Paid once per corpus content; restarts reuse the local cache.
            vectors = EmbeddingCache(self.runtime / "chat_corpus_embeddings.json").vectors_for(provider, self.pool)
            catalog = Catalog(self.pool, self.corpus["manifest_id"])
            # In-process cosine search: no corpus shipped to Postgres per query.
            store = MemoryVectorStore(catalog, vectors)
            self.graph = self.graph_class(provider, PrivateProcedureRetriever(store, catalog), generator,
                                          catalog, [], CHAT_LIMITS)
        return self.graph

    def respond(self, text, session):
        if (not isinstance(text, str) or not text.strip()
                or len(text.strip().encode("utf-8")) > CHAT_LIMITS.max_question_bytes):
            raise PrivateInputError("Private question length invalid")
        from app.rag_v2.private_hybrid import HybridConversation
        return HybridConversation(self).respond(text, session)

    def answer(self, text, *, previous_document_question=None, previous_evidence=None, standalone=False):
        """Documentary answer. standalone=True: the interpreter already resolved the
        question, so no regex follow-up rewrite or simplification detection runs again."""
        if (not isinstance(text, str) or not text.strip()
                or len(text.strip().encode("utf-8")) > CHAT_LIMITS.max_question_bytes):
            raise PrivateInputError("Private question length invalid")
        reply = local_reply(text)
        if reply is not None:
            return {"status": "answered", "answer": reply, "reason": "local_conversation",
                    "trace": ["classify", "local_response"], "references": [], "simulated": False,
                    "documentary": False, "context_applied": False, "notice": NOTICE,
                    "cost_usd": str(self.budget.actual), "question_cost_usd": "0"}
        corpus_status = getattr(self, "corpus", {}).get("status")
        simplify = not standalone and is_simplification_request(text)
        if standalone:
            question, context_applied = text.strip(), False
        elif (simplify and not (previous_document_question and previous_evidence)
                and not re.search(r"\bque (?:es|significa) \w{5,}\b|\bde (?:un |una |el |la )?\w{5,}\b",
                                  normalize(text))):
            question, context_applied = None, True
        elif simplify:
            question, context_applied = text.strip(), bool(previous_document_question and previous_evidence)
        else:
            question, context_applied = resolve_followup(
                text, previous_document_question, CHAT_LIMITS.max_question_bytes)
        if question is None:
            return {"status": "clarification", "answer": CLARIFICATION,
                    "reason": "document_context_required", "trace": ["classify", "clarify"],
                    "references": [], "simulated": False, "documentary": False,
                    "context_applied": context_applied, "notice": NOTICE,
                    "cost_usd": str(self.budget.actual), "question_cost_usd": "0"}
        if outside_coverage(question):
            # No corpus for this area: abstain without a paid call instead of
            # answering with comercio ambulatorio rules that merely look similar.
            cause, answer = citizen_abstention("out_of_coverage", question)
            return {"status": "abstained", "answer": answer, "request_id": secrets.token_hex(8),
                    "reason": "out_of_coverage", "abstention_cause": cause, "answer_type": None,
                    "steps": [], "unconfirmed": [], "trace": ["classify", "out_of_coverage"],
                    "references": [], "citations": [], "policy_version": POLICY_VERSION,
                    "_validated_context": None, "_retrieval_question": question,
                    "_validated_references": [], "simulated": False, "notice": NOTICE,
                    "documentary": True, "context_applied": context_applied,
                    "corpus_status": corpus_status, "cost_usd": str(self.budget.actual),
                    "question_cost_usd": "0", "question_reserved_usd": "0"}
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
                # Explain the evidence against the question it actually answered.
                state = self._graph().generate_from_context(
                    question, previous_evidence.get("question") or previous_document_question,
                    previous_evidence["context"], previous_evidence["references"])
            else:
                state = self._graph().invoke(question)
            reason = state["errors"][-1] if state["errors"] else None
            technical = {"embedding_failed", "retrieval_failed", "invalid_evidence", "generation_failed",
                         "generation_incomplete", "format_invalid", "reference_unknown",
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
            abstention_cause = None
            if status == "abstained":
                abstention_cause, answer = citizen_abstention(
                    reason, state.get("relevance_question") or question, state.get("retrieval_status"))
            return {"status": status, "answer": answer, "request_id": request_id,
                    "reason": reason, "abstention_cause": abstention_cause,
                    "answer_type": state.get("answer_type") if status == "answered" else None,
                    "steps": state.get("steps", []) if status == "answered" else [],
                    "unconfirmed": state.get("unconfirmed", []) if status == "answered" else [],
                    "trace": state["trace"], "references": refs,
                    "citations": state.get("citations", []), "policy_version": POLICY_VERSION,
                    "_validated_context": state.get("validated_context"),
                    "_retrieval_question": question,
                    "_validated_references": state.get("references", []), "simulated": False,
                    "notice": NOTICE, "documentary": True, "context_applied": context_applied,
                    "corpus_status": corpus_status, "cost_usd": str(self.budget.actual),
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
                    "dropped_claim_indices": getattr(generator, "dropped_claim_indices", []),
                    "example_result": getattr(generator, "example_result", None),
                    "answer_type": state.get("answer_type"),
                    "unconfirmed_count": len(state.get("unconfirmed", [])),
                    "budget_failure": getattr(self.budget, "failure", None)}
            path = runtime_dir(RUNTIME_ROOT) / "rag_v2_real_queries.jsonl"
            path.parent.mkdir(parents=True, exist_ok=True)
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
        html = PRIVATE_WEB.read_text(encoding="utf-8")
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
                    from app.rag_v2.private_hybrid import apply_turn
                    return apply_turn(session, payload.text, result)
                return current_chat().answer(payload.text)
        try:
            return await run_in_threadpool(execute)
        except BudgetExceeded:
            raise HTTPException(status_code=402, detail="Private budget or request cap reached") from None
        except ProviderCooldown:
            raise HTTPException(status_code=503, detail="Proveedor no disponible temporalmente; intenta en un minuto") from None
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
