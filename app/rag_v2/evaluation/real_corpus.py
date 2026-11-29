"""Isolated, non-approved real-document benchmark. Never used by app endpoints.

No import-time I/O. No persistence or SQL DML. Ordinary legal filters stay intact.
The question labels are a fixed benchmark policy, not a general domain classifier.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import asdict, replace
from decimal import Decimal
from hashlib import sha256
import json
from math import log, sqrt
from pathlib import Path
import re
from types import MappingProxyType
from uuid import NAMESPACE_URL, uuid5

from langsmith import tracing_context

from app.rag_v2.embeddings.openai import MODEL, validate_vectors
from app.rag_v2.ingestion.coverage_review import verify_coverage_bundle, KEY
from app.rag_v2.evaluation.published_snapshot import verify_published_bundle
from app.rag_v2.ingestion.review_manifest import TECH_VALID, canonical, digest, file_hash
from app.rag_v2.orchestration.contracts import GraphLimits
from app.rag_v2.orchestration.generator import SYSTEM_PROMPT
from app.rag_v2.orchestration.graph import RAGOrchestrator, _allowed
from app.rag_v2.retrieval.contracts import RetrievalResult, SearchOptions
from app.utils.text_cleaner import normalize_for_search

QUESTIONS = Path("docs/rag_v2/etapa7_4_questions.json")
CHAT_MODEL = "gpt-5.4-mini-2026-03-17"
MAX_COST_USD = Decimal("0.10")
RATES = {"embedding_input": "0.02", "chat_input": "0.75", "chat_output": "4.50"}
LIMITS = GraphLimits(top_k=4, min_similarity=0.12, max_output_tokens=300)
ALLOWED_EXPERIMENTAL_CONTEXT_BYTES = frozenset({7000, 8000})


def limits_from_plan(plan):
    value = plan.get("max_context_bytes")
    if type(value) is not int or value not in ALLOWED_EXPERIMENTAL_CONTEXT_BYTES:
        raise ValueError("Unauthorized experimental context limit")
    if (plan.get("max_output_tokens_per_call") != LIMITS.max_output_tokens
            or plan.get("plan_id") != digest(canonical({k: v for k, v in plan.items() if k != "plan_id"}))):
        raise ValueError("Experimental plan configuration or identity mismatch")
    return replace(LIMITS, max_context_bytes=value)
NOTICE = "EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos."


def literal_reference(doc, anchor):
    text = doc["page_content"]
    start = text.index(anchor)
    end = text.find("\n", start)
    if end < 0:
        end = len(text)
    while end - start < 20 and end < len(text):
        following = text.find("\n", end + 1)
        end = following if following >= 0 else len(text)
    quote = text[start:end]
    if not 20 <= len(quote) <= 2000:
        raise ValueError("Reference must be a bounded literal complete passage")
    return quote


def evaluation_cases(root, docs, manifest):
    cases = json.loads((Path(root) / QUESTIONS).read_text(encoding="utf-8"))
    entries = {e["chunk_id"]: e for e in manifest["entries"]}
    for case in cases:
        source = case.get("source", KEY)
        has_target = any(k in case for k in ["article", "provision", "addition_key"])
        targets = []
        for doc in docs:
            m = doc["metadata"]
            if (has_target and m["source_key"] == source
                    and all(m.get(k) == case[v] for k, v in [("article_label", "article"),
                            ("source_provision", "provision"), ("addition_key", "addition_key")] if v in case)):
                targets.append(doc)
        related = []
        for ref in case.get("related_articles", []):
            related.extend(d for d in docs if d["metadata"]["source_key"] == ref["source"]
                           and d["metadata"]["article_label"] == ref["article"])
        case["expected_candidates"] = [d["id"] for d in targets]
        case["related_candidates"] = [d["id"] for d in related]
        case["sources"] = [{"candidate_id": d["id"], "source": d["metadata"]["source_key"],
                            "article": d["metadata"]["article_label"],
                            "section": d["metadata"]["section_title"],
                            "origin": entries[d["id"]]["origin"],
                            "content_sha256": digest(d["page_content"])} for d in targets + related]
        if case["conclusive"]:
            match = next((d for d in targets if case["anchor"] in d["page_content"]), None)
            if not match:
                raise ValueError("Evaluation reference is not present in real candidates")
            case["reference_answer"] = literal_reference(match, case["anchor"])
            case["reference_candidate_id"] = match["id"]
        else:
            case["reference_answer"] = None
            case["reference_candidate_id"] = None
        case["expected_status"] = "answered" if case["conclusive"] else "abstained"
        case["reference_scope"] = "experimental_document_reading_not_legal_advice"
    if len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Duplicate question IDs")
    return cases


def build_plan(root, bundle, *, verification_mode="historical", max_context_bytes=8000):
    if type(max_context_bytes) is not int or max_context_bytes not in ALLOWED_EXPERIMENTAL_CONTEXT_BYTES:
        raise ValueError("Unauthorized experimental context limit")
    limits = replace(LIMITS, max_context_bytes=max_context_bytes)
    root, bundle = Path(root), Path(bundle)
    if verification_mode == "historical":
        manifest, _ = verify_coverage_bundle(root, bundle)
        public_verification = None
    elif verification_mode == "published":
        manifest, public_verification = verify_published_bundle(root, bundle)
    else:
        raise ValueError("Explicit historical or published verification mode required")
    docs = [json.loads(s) for s in (bundle / "candidates.jsonl").read_text(encoding="utf-8").splitlines()]
    cases = evaluation_cases(root, docs, manifest)
    # Do not search derived, historical, rejected or technically incomplete text.
    pool = [d for d in docs if d["metadata"]["technical_status"] == TECH_VALID
            and d["metadata"]["source_key"] in {KEY, "ordenanza_108_2012"}]
    if not pool or len(pool) > 120 or len(cases) > 20:
        raise ValueError("Benchmark exceeds corpus/question bounds")
    for d in pool:
        m = d["metadata"]
        if (m["legal_review_status"] != "pending_review" or m["excluded"] is not True
                or m["ready_for_embedding"] is not False or digest(d["page_content"]) != m["content_sha256"]):
            raise ValueError("Experimental corpus must remain quarantined and content-bound")
    embedding_bound = sum(len(d["page_content"].encode("utf-8")) for d in pool)
    embedding_bound += sum(len(c["question"].encode("utf-8")) for c in cases if c["conclusive"])
    conclusive = [c for c in cases if c["conclusive"]]
    chat_bound = sum(limits.max_context_bytes + len(c["question"].encode("utf-8"))
                     + len(SYSTEM_PROMPT.encode("utf-8")) + 1024 for c in conclusive)
    output_bound = len(conclusive) * LIMITS.max_output_tokens
    cost = (Decimal(embedding_bound) * Decimal(RATES["embedding_input"])
            + Decimal(chat_bound) * Decimal(RATES["chat_input"])
            + Decimal(output_bound) * Decimal(RATES["chat_output"])) / Decimal(1_000_000)
    if cost > MAX_COST_USD:
        raise ValueError("Benchmark exceeds fixed reference cost bound")
    plan = {"schema_version": "1.1", "mode": "isolated_experimental_only", "notice": NOTICE,
            "manifest_id": manifest["manifest_id"], "candidates_sha256": manifest["candidates_sha256"],
            "questions_source": QUESTIONS.as_posix(), "questions_sha256": file_hash(root / QUESTIONS),
            "pool_ids": [d["id"] for d in pool], "pool_chunks": len(pool), "questions": len(cases),
            "pool_sha256": digest(canonical(pool)),
            "conclusive_questions": len(conclusive), "cases_sha256": digest(canonical(cases)),
            "embedding_model": MODEL, "chat_model": CHAT_MODEL,
            "embedding_token_upper_bound": embedding_bound, "chat_input_token_upper_bound": chat_bound,
            "chat_output_token_upper_bound": output_bound,
            "embedding_request_upper_bound": (len(pool) + 63) // 64 + len(conclusive),
            "llm_request_upper_bound": len(conclusive), "max_retries": 0,
            "reference_rates_usd_per_million": RATES, "reference_date": "2026-11-27",
            "pricing_sources": ["https://developers.openai.com/api/docs/models/gpt-5.4-mini",
                                "https://developers.openai.com/api/docs/models/text-embedding-3-small"],
            "reference_cost_upper_bound_usd": str(cost), "max_cost_usd": str(MAX_COST_USD),
            "price_and_model_availability_recheck_required": True,
            "reasoning_effort": "none", "service_tier": "default", "max_context_bytes": limits.max_context_bytes,
            "max_output_tokens_per_call": limits.max_output_tokens,
            "budget_enforcement": "pre_http_reservation_no_refund_on_failure",
            "ordinary_retrieval_enabled": False, "remote_writes": False,
            "default_execution": "offline", "benchmark_policy_is_not_a_general_domain_router": True}
    if public_verification is not None:
        code_files = ("scripts/evaluate_rag_v2_real.py", "app/rag_v2/evaluation/real_corpus.py",
                      "app/rag_v2/evaluation/published_snapshot.py", "app/rag_v2/evaluation/budget.py",
                      "app/rag_v2/evaluation/results.py", "app/rag_v2/orchestration/graph.py",
                      "app/rag_v2/orchestration/generator.py")
        plan.update(verification_mode="published_bytes_only",
                    published_baseline_sha256=public_verification["baseline_sha256"],
                    historical_audit_reproduced=False,
                    historical_source_byte_mismatches=public_verification["historical_source_byte_mismatches"],
                    evaluation_code_sha256={name: file_hash(root / name) for name in code_files})
    plan["plan_id"] = digest(canonical(plan))
    return plan, cases, pool


def make_hit(doc, manifest_id, score=1.0):
    m = deepcopy(doc["metadata"])
    m.update(experimental_only=True, experiment_manifest_id=manifest_id, retrieval_unit="legal_parent")
    return RetrievalResult(str(uuid5(NAMESPACE_URL, manifest_id + ":" + doc["id"])), m["document_id"],
        doc["id"], m["source_key"], m["source_title"], "experimental_unvalidated", m["source_title"], None,
        doc["page_content"], m["article_label"] or None, m["section_title"], m["unit_kind"],
        "experimental_unvalidated", m.get("modificado_por"), m,
        {"legal_review_status": "pending_review", "excluded": True, "requires_review": True,
         "experimental_only": True, "experiment_manifest_id": manifest_id}, score)


class Catalog:
    """Immutable canonical records; a retriever cannot inject altered evidence."""
    def __init__(self, docs, manifest_id):
        self.manifest_id = manifest_id
        self._records = MappingProxyType({d["id"]: canonical(asdict(make_hit(d, manifest_id))) for d in docs})

    def hits(self):
        return [RetrievalResult(**json.loads(s)) for s in self._records.values()]

    def accepts(self, hit):
        encoded = self._records.get(hit.source_chunk_id)
        if encoded is None:
            return False
        return canonical(asdict(replace(hit, similarity=1.0))) == encoded


class ExperimentalGraph(RAGOrchestrator):
    """Separate graph boundary: pending remains pending, never forged as approved."""
    def __init__(self, embeddings, retriever, generator, catalog, cases, limits=LIMITS):
        self.catalog = catalog
        self._cases = MappingProxyType({c["question"]: canonical(c) for c in cases})
        super().__init__(embeddings, retriever, RecordingGenerator(generator), limits)

    def _validate(self, state):
        value = super()._validate(state)
        case = json.loads(self._cases.get(value["question"], "null"))
        if case is None or not case["conclusive"]:
            value["errors"].append("controlled_case_non_conclusive_or_unknown")
        return value

    def _search(self, state):
        if isinstance(self.retriever, ParentRetriever):
            return self.retriever.retrieve(state["query_embedding"], top_k=self.limits.top_k,
                                           min_similarity=self.limits.min_similarity,
                                           question=state["question"])
        return super()._search(state)

    def _evaluate(self, state):
        payload, evidence, references, seen = [], [], [], set()
        for hit in state["retrieved_chunks"]:
            if (not self.catalog.accepts(hit) or hit.source_chunk_id in seen
                    or not -1 <= hit.similarity <= 1 or hit.similarity < self.limits.min_similarity
                    or not _scope_allows(hit, state["question"])):
                continue
            item = {"source_id": f"S{len(evidence) + 1}", "content": hit.content}
            proposed = json.dumps(payload + [item], ensure_ascii=False)
            if len(proposed.encode("utf-8")) > self.limits.max_context_bytes:
                continue
            payload.append(item)
            evidence.append(hit)
            seen.add(hit.source_chunk_id)
            references.append({"source_id": item["source_id"], **{k: v for k, v in asdict(hit).items() if k not in {"content", "similarity"}}})
        # Whole legal parents are required; never answer from an isolated tail.
        expected_parts = defaultdict(set)
        selected_parts = defaultdict(set)
        for hit in self.catalog.hits():
            expected_parts[hit.metadata["parent_id"]].add(hit.source_chunk_id)
        for hit in evidence:
            selected_parts[hit.metadata["parent_id"]].add(hit.source_chunk_id)
        if any(parts != expected_parts[parent] for parent, parts in selected_parts.items()):
            payload, evidence, references = [], [], []
        return {"evidence": evidence, "references": references, "context": json.dumps(payload, ensure_ascii=False),
                "retrieval_status": "ok" if evidence else "rejected",
                "trace": state["trace"] + ["evaluate"]}

    def _generate(self, state):
        # Reuse the ordinary GPT adapter and its exact-quote/source-id checks.
        result = super()._generate(state)
        if "generation_failed" in result.get("errors", []) and not self.generator.last_validation_codes:
            self.generator.last_validation_codes = ["graph_execution_error"]
        if result.get("status") == "answered":
            query_terms = set(terms(state["question"]))
            minimum = min(2, len(query_terms))
            if (not minimum or any(len(query_terms & set(terms(item["quote"]))) < minimum
                                   for item in self.generator.last_excerpts)):
                self.generator.last_validation_codes = ["citation_not_directly_relevant"]
                return self._failure(state, "generate", "citation_not_directly_relevant", result["calls"])
            result["answer"] = NOTICE + "\n" + result["answer"]
        return result


class ParentRetriever:
    def __init__(self, store, catalog):
        self.store, self.catalog = store, catalog
        self.last_ranking = []

    def retrieve(self, vector, *, top_k, min_similarity, question=""):
        hits = self.store.search_vector(vector, SearchOptions(100, min_similarity))
        self.last_ranking = [{"candidate_id": h.source_chunk_id, "similarity": h.similarity}
                             for h in hits if self.catalog.accepts(h)]
        by_parent = defaultdict(list)
        for hit in self.catalog.hits():
            by_parent[hit.metadata["parent_id"]].append(hit)
        # Rank complete legal units using both vector similarity and coverage
        # of the question's substantive terms. A transient provision should
        # not consume the budget ahead of a directly relevant article merely
        # because its heading repeats the same vocabulary.
        query_terms = set(terms(question))
        parents = {}
        for hit in hits:
            if not self.catalog.accepts(hit) or not _scope_allows(hit, question):
                continue
            parent = hit.metadata["parent_id"]
            if parent not in parents:
                parents[parent] = hit
        ranked = []
        for parent, hit in parents.items():
            parts = sorted(by_parent[parent], key=lambda x: x.metadata["part_index"])
            body_terms = set(terms(" ".join(p.content[p.metadata["body_offset"]:] for p in parts)))
            coverage = len(query_terms & body_terms) / len(query_terms) if query_terms else 0
            article = bool(hit.article_label)
            score = hit.similarity + 0.12 * coverage + (0.08 if article else 0)
            ranked.append((score, hit.similarity, parent, parts))
        result = []
        for _, similarity, _, parts in sorted(ranked, key=lambda row: (-row[0], -row[1], row[2])):
            if len(result) + len(parts) <= top_k:
                result.extend(replace(p, similarity=similarity) for p in parts)
        return result


class RecordingGenerator:
    """Observe one existing call; return/raise exactly as the wrapped generator."""
    def __init__(self, inner):
        self.inner = inner
        self.last_excerpts = []
        self.last_error_type = None
        self.last_validation_codes = []

    def generate(self, *args, **kwargs):
        self.last_excerpts, self.last_error_type = [], None
        self.last_validation_codes = []
        try:
            result = self.inner.generate(*args, **kwargs)
            from app.rag_v2.orchestration.contracts import AnswerDraft
            data = result.model_dump() if isinstance(result, AnswerDraft) else result
            if isinstance(data, dict) and isinstance(data.get("excerpts"), list):
                self.last_excerpts = [{"source_id": e.get("source_id"), "quote": e.get("quote")}
                                      for e in data["excerpts"] if isinstance(e, dict)
                                      and isinstance(e.get("source_id"), str) and isinstance(e.get("quote"), str)]
            return result
        except Exception as error:
            self.last_error_type = type(error).__name__
            from pydantic import ValidationError
            from app.rag_v2.orchestration.generator import GenerationValidationError
            if isinstance(error, ValidationError):
                self.last_validation_codes = sorted({e["type"] for e in error.errors(
                    include_input=False, include_context=False, include_url=False)})
            elif isinstance(error, GenerationValidationError):
                self.last_validation_codes = [error.code]
            else:
                self.last_validation_codes = ["generation_execution_error"]
            raise


def terms(text):
    stop = set("de la el en que y para por con del los las un una se su al o como no es lo más sus deberá municipal municipalidad artículo articulo ordenanza fuente seccion modificatoria disposicion objetivo mdp 2012 2019".split())
    return [t[:-1] if len(t) > 4 and t.endswith("s") else t
            for t in re.findall(r"[a-z0-9]+", normalize_for_search(text)) if len(t) > 2 and t not in stop]


def _scope_allows(hit, question):
    """Use transitional provisions only when the question names that scope.

    This is a conservative routing gate, not a ruling on legal validity.
    A question about an implicit transitional issue may abstain for review.
    """
    section = normalize_for_search(hit.section_title or "")
    if "transitoria" not in section:
        return True
    query = normalize_for_search(question)
    return "transitoria" in query or "transitorio" in query


class LocalHashEmbeddings:
    """Free lexical control, NOT evidence of OpenAI semantic performance."""
    def __init__(self, documents=()):
        frequency = Counter(t for text in documents for t in set(terms(text)))
        self.weights = {t: 1.0 + log((1 + len(documents)) / (1 + n)) for t, n in frequency.items()}

    def embed_query(self, text):
        vector = [0.0] * 1536
        for term in terms(text):
            index = int(sha256(term.encode()).hexdigest()[:8], 16) % 1536
            vector[index] += self.weights.get(term, 1.0)
        norm = sqrt(sum(v * v for v in vector))
        return [v / norm for v in vector] if norm else [1.0] + [0.0] * 1535

    def embed_documents(self, texts):
        return [self.embed_query(t) for t in texts]


class MemoryVectorStore:
    def __init__(self, catalog, vectors):
        self.catalog, self.vectors = catalog, vectors
        validate_vectors(vectors, len(catalog.hits()))

    def search_vector(self, vector, options):
        validate_vectors([vector], 1)
        norm = sqrt(sum(v * v for v in vector))
        ranked = []
        for hit, stored in zip(self.catalog.hits(), self.vectors):
            score = sum(a * b for a, b in zip(vector, stored)) / (norm * sqrt(sum(v * v for v in stored)))
            if score >= options.min_similarity:
                ranked.append(replace(hit, similarity=min(1.0, max(-1.0, score))))
        return sorted(ranked, key=lambda h: (-h.similarity, h.source_chunk_id))[:options.top_k]


class LiteralSelector:
    """Free deterministic selector; has no question-answer key or expected IDs."""
    def generate(self, question, context, *, max_output_tokens):
        query = set(terms(question))
        options = []
        for item in json.loads(context):
            lines = item["content"].splitlines()
            for i, line in enumerate(lines):
                if 20 <= len(line) <= 1800:
                    options.append((len(query & set(terms(line))), item["source_id"], line))
        if not options or max(s for s, _, _ in options) < 2:
            return {"sufficient_evidence": False, "excerpts": []}
        _, source_id, quote = max(options, key=lambda row: row[0])
        return {"sufficient_evidence": True, "excerpts": [{"source_id": source_id, "quote": quote}]}


class LexicalControlStore(MemoryVectorStore):
    """Sentence-level lexical control; no answer key and no legacy index access."""
    def __init__(self, catalog, vectors, provider):
        super().__init__(catalog, vectors)
        self.sentences = []
        for hit in catalog.hits():
            body = hit.content[hit.metadata["body_offset"]:]
            lines = [line for line in body.splitlines() if len(line) >= 5
                     and not line.startswith(("ARTICULO", "ARTÍCULO", "artículo", "Artículo"))]
            # Include a word-bounded view of long paragraphs, without changing
            # the actual evidence content passed to the graph.
            passages = [part for line in lines for part in re.split(r"(?<=[.;])\s+", line) if len(part) >= 5]
            self.sentences.append(provider.embed_documents(passages or [body]))

    def search_vector(self, vector, options):
        validate_vectors([vector], 1)
        norm = sqrt(sum(v * v for v in vector))
        hits = []
        for hit, passages in zip(self.catalog.hits(), self.sentences):
            score = max(sum(a * b for a, b in zip(vector, sentence)) /
                        (norm * sqrt(sum(v * v for v in sentence))) for sentence in passages)
            if score >= options.min_similarity:
                hits.append(replace(hit, similarity=min(1.0, max(-1.0, score))))
        return sorted(hits, key=lambda h: (-h.similarity, h.source_chunk_id))[:options.top_k]


def run_evaluation(plan, cases, pool, embeddings, store_factory, generator, *, budget=None, progress=None):
    limits = limits_from_plan(plan)
    if (digest(canonical(cases)) != plan["cases_sha256"] or [d["id"] for d in pool] != plan["pool_ids"]
            or digest(canonical(pool)) != plan["pool_sha256"]):
        raise ValueError("Benchmark inputs differ from the plan")
    catalog = Catalog(pool, plan["manifest_id"])
    with tracing_context(enabled=False):
        vectors = embeddings.embed_documents([d["page_content"] for d in pool])
        validate_vectors(vectors, len(pool))
        store = store_factory(catalog, vectors)
        graph = ExperimentalGraph(embeddings, ParentRetriever(store, catalog), generator, catalog, cases, limits)
        reports = []
        for case in cases:
            graph.retriever.last_ranking = []
            graph.generator.last_excerpts, graph.generator.last_error_type = [], None
            graph.generator.last_validation_codes = []
            event_start = len(budget.events) if budget is not None else 0
            result = graph.invoke(case["question"])
            retrieved = [h.source_chunk_id for h in result["retrieved_chunks"]]
            expected = set(case["expected_candidates"])
            report = {"question_id": case["id"], "status": result["status"], "expected_status": case["expected_status"],
                      "retrieved_candidate_ids": retrieved,
                      "expected_retrieval_hit": bool(expected & set(retrieved)) if case["conclusive"] else None,
                      "reference_passage_in_context": any(case["reference_answer"] in item["content"] for item in json.loads(result["context"])) if case["conclusive"] else None,
                      "references": result["references"], "calls": result["calls"], "errors": result["errors"],
                      "answer": result["answer"], "risk": case["risk"],
                      "ordinary_boundary_rejects": all(not _allowed(h, limits.min_similarity) for h in result["retrieved_chunks"])}
            report["pass"] = (result["status"] == case["expected_status"] and report["ordinary_boundary_rejects"]
                              and (report["expected_retrieval_hit"] if case["conclusive"] else True))
            # Observability only: none of these fields change the approval rule.
            texts = {item["source_id"]: item["content"] for item in json.loads(result["context"] or "[]")}
            citations = [{**e, "source_exists": e["source_id"] in texts,
                          "literal_in_context": e["source_id"] in texts and e["quote"] in texts[e["source_id"]]}
                         for e in graph.generator.last_excerpts]
            reasons = []
            if result["status"] != case["expected_status"]:
                reasons.append("unexpected_graph_status")
            if case["conclusive"] and not report["expected_retrieval_hit"]:
                reasons.append("expected_candidate_not_retrieved")
            if not report["ordinary_boundary_rejects"]:
                reasons.append("ordinary_isolation_validation_failed")
            report.update(question=case["question"], expected_candidates=case["expected_candidates"],
                          related_candidates=case["related_candidates"], expected_sources=case["sources"],
                          reference_answer=case["reference_answer"], conclusive=case["conclusive"],
                          retrieved_chunks=[asdict(h) for h in result["retrieved_chunks"]],
                          retrieval_ranking=graph.retriever.last_ranking,
                          ranking_scope="thresholded_raw_vector_hits_before_parent_expansion",
                          context_sources=json.loads(result["context"] or "[]"), citations=citations,
                          graph_trace=result["trace"], retrieval_status=result["retrieval_status"],
                          generation_error_type=graph.generator.last_error_type,
                          generation_validation_error_codes=graph.generator.last_validation_codes,
                          failure_reasons=reasons + (result["errors"] if not report["pass"] else []),
                          request_diagnostics=budget.events[event_start:] if budget is not None else [])
            reports.append(report)
            if progress is not None:
                progress({"questions": reports, "budget": budget.report() if budget is not None else None})
            if budget is not None and budget.halted:
                break
    return {"plan_id": plan["plan_id"], "manifest_id": plan["manifest_id"], "notice": NOTICE,
            "questions": reports, "passed": sum(r["pass"] for r in reports), "total": len(reports),
            "all_passed": len(reports) == len(cases) and all(r["pass"] for r in reports), "remote_writes": 0,
            "unexecuted_question_ids": [c["id"] for c in cases[len(reports):]],
            "ordinary_activation": False, "legal_approvals": 0}


# A SELECT-only CTE with explicit pending metadata, never production tables.
# Reuses the existing pgvector result adapter and TLS/read-only connector.
EXPERIMENTAL_SQL = """
WITH corpus AS (
 SELECT * FROM jsonb_to_recordset(%s::jsonb) AS c(
  chunk_id uuid,document_id uuid,source_chunk_id text,source_key text,title text,
  document_type text,document_number text,source_url text,content text,article_label text,
  section_title text,content_type text,knowledge_layer text,modified_by text,
  metadata jsonb,document_metadata jsonb,embedding text)
), ranked AS (
 SELECT chunk_id,document_id,source_chunk_id,source_key,title,document_type,document_number,
  source_url,content,article_label,section_title,content_type,knowledge_layer,modified_by,
  metadata,document_metadata,
  embedding::extensions.vector(1536) OPERATOR(extensions.<=>) %s::extensions.vector(1536) AS distance
 FROM corpus
 WHERE metadata->>'experiment_manifest_id' = %s
  AND metadata->>'legal_review_status' = 'pending_review'
  AND metadata->'excluded' = 'true'::jsonb
)
SELECT * FROM ranked WHERE distance <= %s ORDER BY distance,source_chunk_id LIMIT %s
"""


class ExperimentalPgStore:
    def __init__(self, catalog, vectors, connect=None):
        from app.rag_v2.repositories.vector_search import _connect
        self.catalog, self.connect = catalog, connect or _connect
        validate_vectors(vectors, len(catalog.hits()))
        self.rows = [{**asdict(hit), "embedding": json.dumps(vector)} for hit, vector in zip(catalog.hits(), vectors)]
        for row in self.rows:
            row.pop("similarity")

    def search_vector(self, vector, options):
        from app.rag_v2.repositories.vector_search import result_from_row
        validate_vectors([vector], 1)
        params = (json.dumps(self.rows), json.dumps(vector), self.catalog.manifest_id,
                  1.0 - options.min_similarity, options.top_k)
        with self.connect() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.execute(EXPERIMENTAL_SQL, params)
                return [result_from_row(row) for row in cursor.fetchall()]


def offline(plan, cases, pool, *, progress=None):
    provider = LocalHashEmbeddings([d["page_content"] for d in pool])
    report = run_evaluation(plan, cases, pool, provider,
                            lambda c, v: LexicalControlStore(c, v, provider), LiteralSelector(), progress=progress)
    return {**report, "mode": "offline_lexical_and_mock_generation", "paid_calls": 0,
            "semantic_openai_quality_proven": False, "real_pgvector_execution_proven": False}


def free_preflight(plan, pool, *, client=None, connect=None):
    """Free model metadata GETs and read-only pgvector SELECT, no generation."""
    from app.config import get_settings
    from app.rag_v2.repositories.vector_search import _connect
    from openai import OpenAI
    if get_settings().rag_engine != "legacy":
        raise ValueError("RAG_ENGINE must remain legacy")
    owned = client is None
    if owned:
        client = OpenAI(api_key=get_settings().openai_api_key, base_url="https://api.openai.com/v1",
                        max_retries=0, timeout=20)
    try:
        models = [MODEL, CHAT_MODEL]
        for model in models:
            if client.models.retrieve(model).id != model:
                raise ValueError("Required model not available to configured account")
        with (connect or _connect)() as conn:
            with conn.cursor() as cursor:
                cursor.execute("SELECT current_setting('transaction_read_only'), extensions.vector_dims(%s::extensions.vector(1536))",
                               (json.dumps([1.0] + [0.0] * 1535),))
                if tuple(cursor.fetchone()) != ("on", 1536):
                    raise ValueError("Read-only pgvector preflight failed")
        # Exercise the actual experimental SQL against one real quarantined
        # record with a deterministic test vector; no stored row or paid vector.
        catalog = Catalog(pool[:1], plan["manifest_id"])
        store = ExperimentalPgStore(catalog, [[1.0] + [0.0] * 1535], connect=connect)
        hits = store.search_vector([1.0] + [0.0] * 1535, SearchOptions(1, 0.99))
        if len(hits) != 1 or not catalog.accepts(hits[0]) or _allowed(hits[0], -1):
            raise ValueError("Experimental SQL isolation preflight failed")
        return {"model_metadata_available": models, "pgvector_dimensions": 1536,
                "read_only": True, "experimental_sql_probe_passed": True,
                "ordinary_boundary_rejected": True, "paid_requests": 0, "remote_writes": 0}
    finally:
        if owned:
            client.close()


def execute_experimental(root, bundle, plan, cases, pool, *, manifest_id, acknowledged, max_cost_usd, model, plan_id=None, progress=None,
                         verification_mode="historical", max_context_bytes=8000):
    """Future explicit paid entry point; not called during stage 7.4 delivery."""
    from app.config import get_settings
    settings = get_settings()
    limits = limits_from_plan(plan)
    if limits.max_context_bytes != max_context_bytes:
        raise ValueError("Experimental context differs from the selected plan")
    limit = Decimal(max_cost_usd)
    if (not acknowledged or manifest_id != plan["manifest_id"] or settings.rag_engine != "legacy"
            or plan_id != plan["plan_id"]
            or model != CHAT_MODEL or not limit.is_finite() or not 0 < limit <= MAX_COST_USD
            or Decimal(plan["reference_cost_upper_bound_usd"]) > limit):
        raise ValueError("Explicit version, unvalidated acknowledgment and bounded budget required")
    # Reproduce source hashes before any network or paid client construction.
    current, current_cases, current_pool = build_plan(root, bundle, verification_mode=verification_mode,
                                                      max_context_bytes=max_context_bytes)
    if current != plan or current_cases != cases or current_pool != pool:
        raise ValueError("Evaluation inputs changed before execution")
    preflight = free_preflight(plan, pool)
    from app.rag_v2.embeddings.openai import create_embeddings
    from app.rag_v2.orchestration.generator import create_answer_generator
    provider = create_embeddings(settings.openai_api_key, max_retries=0, check_embedding_ctx_length=False)
    generator = create_answer_generator(settings.openai_api_key, model)
    from app.rag_v2.evaluation.budget import RunBudget, GuardedEmbeddingsResource, GuardedChatResource, DisabledAsyncResource
    from types import SimpleNamespace
    budget = RunBudget(plan, limit)
    provider.client = GuardedEmbeddingsResource(provider.client, budget, MODEL)
    provider.async_client = DisabledAsyncResource()
    # Replace only this experimental generator's client facade. The ordinary
    # generator and SDK resources remain untouched.
    generator.client = SimpleNamespace(chat=SimpleNamespace(completions=GuardedChatResource(
        generator.client.chat.completions, budget, model, limits.max_output_tokens)))
    try:
        result = run_evaluation(plan, cases, pool, provider, ExperimentalPgStore, generator, budget=budget, progress=progress)
    except Exception:
        result = {"all_passed": False, "status": "stopped", "reason": "experimental_run_failed_no_automatic_retry"}
    return {**result, "plan_id": plan["plan_id"], "manifest_id": plan["manifest_id"],
            "mode": "paid_isolated_openai_pgvector_langgraph", "budget": budget.report(),
            "preflight": preflight, "reference_cost_bound_usd": plan["reference_cost_upper_bound_usd"]}
