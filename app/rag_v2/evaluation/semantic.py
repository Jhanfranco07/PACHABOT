"""Small fixed benchmark. Synthetic content is NOT municipal legal guidance."""
from dataclasses import dataclass
import json
from math import ceil, isfinite
from uuid import UUID

from langsmith import tracing_context

from app.rag_v2.embeddings.openai import MODEL, validate_vectors
from app.rag_v2.retrieval.contracts import SearchOptions


@dataclass(frozen=True)
class Fixture:
    key: str
    title: str
    text: str


@dataclass(frozen=True)
class Question:
    key: str
    text: str
    expected: str | None


FIXTURES = (
    Fixture("licencia", "FICHA-EVAL-01: apertura de negocio",
            "Ficha ficticia de evaluacion: la apertura de una bodega en un local requiere "
            "consultar el procedimiento de licencia de funcionamiento. La ficha orienta "
            "sobre la solicitud y documentos de identificacion del titular del negocio."),
    Fixture("renovacion", "FICHA-EVAL-02: renovacion de autorizacion",
            "Ficha ficticia de evaluacion: para continuar vendiendo en la via publica "
            "cuando vence el permiso, se consulta la renovacion de la autorizacion de "
            "comercio ambulatorio. Se identifica el permiso anterior y su vencimiento."),
    Fixture("tupa", "FICHA-EVAL-03: consulta de tasas",
            "Ficha ficticia de evaluacion: el TUPA contiene los procedimientos municipales "
            "y sus derechos de tramitacion. Para conocer cuanto cuesta un tramite se "
            "consulta su tasa y la forma de pago; esta ficha no fija importes."),
    Fixture("zonificacion", "FICHA-EVAL-04: compatibilidad de uso",
            "Ficha ficticia de evaluacion: antes de elegir un local para un restaurante "
            "se consulta la zonificacion y compatibilidad de uso. Se verifica si la "
            "actividad economica puede desarrollarse en la direccion del inmueble."),
)

QUESTIONS = (
    Question("Q1", "Quiero abrir una bodega en un local. Que tramite de funcionamiento consulto?", "licencia"),
    Question("Q2", "Mi permiso para vender en la via publica esta por vencer. Como continuo autorizado?", "renovacion"),
    Question("Q3", "Donde consulto cuanto cuesta un tramite municipal y como pagarlo?", "tupa"),
    Question("Q4", "Como verifico si puedo instalar un restaurante en la direccion de un local?", "zonificacion"),
    Question("Q5", "Como reemplazo la memoria RAM de mi computadora?", None),
)
MAX_INPUTS = 10
MAX_TOKEN_BOUND = 6000


def plan():
    texts = [f.text for f in FIXTURES] + [q.text for q in QUESTIONS]
    bound = sum(len(t.encode("utf-8")) for t in texts)
    if not 1 <= len(texts) <= MAX_INPUTS or bound > MAX_TOKEN_BOUND:
        raise ValueError("Evaluation exceeds the fixed embedding budget")
    return texts, {"corpus_chunks": len(FIXTURES), "questions": len(QUESTIONS),
                   "embedding_inputs": len(texts), "http_requests": 1,
                   "estimated_tokens": ceil(sum(len(t) for t in texts) / 3),
                   "token_upper_bound": bound}


def virtual_corpus(vectors):
    validate_vectors(vectors, len(FIXTURES))
    documents, chunks = [], []
    for index, (fixture, vector) in enumerate(zip(FIXTURES, vectors)):
        document_id = str(UUID(int=index + 1))
        metadata = {"legal_review_status": "approved", "synthetic_evaluation_only": True,
                    "source_trace": [fixture.title]}
        # These approval states exist ONLY in virtual SELECT inputs. They never
        # approve stored documents, and refer to technical fixtures, not real law.
        documents.append(dict(id=document_id, source_key=f"virtual:{fixture.key}",
            title=fixture.title, document_type="synthetic_evaluation", document_number=fixture.title,
            source_url=None, status="active", metadata=metadata))
        chunks.append(dict(id=str(UUID(int=index + 100)), document_id=document_id,
            source_chunk_id=fixture.key, section_title="Ficha ficticia", article_label=f"EVAL-{index + 1}",
            content=fixture.text, embedding=json.dumps(vector), embedding_model=MODEL,
            content_type="evaluation", knowledge_layer="synthetic", validity_status="active",
            requires_review=False, excluded=False, modified_by=None, metadata=metadata.copy()))
    return documents, chunks


def evaluate(embeddings, store_factory, ordinary_store, audit, *, threshold=0.35):
    SearchOptions(2, threshold)
    texts, budget = plan()
    audit_result = audit()  # Fail closed BEFORE spending if stored quarantine changed.
    with tracing_context(enabled=False):
        vectors = embeddings.embed_documents(texts)  # One batch; all 9 inputs count.
    validate_vectors(vectors, len(texts))
    documents, chunks = virtual_corpus(vectors[:len(FIXTURES)])
    store = store_factory(documents, chunks)
    empty = store_factory([], [])
    references = {f.key: f for f in FIXTURES}
    reports = []
    for question, query in zip(QUESTIONS, vectors[len(FIXTURES):]):
        ranked = store.search_vector(query, SearchOptions(len(FIXTURES), -1))
        top1 = store.search_vector(query, SearchOptions(1, -1))
        filtered = store.search_vector(query, SearchOptions(2, threshold))
        if (len({r.source_chunk_id for r in ranked}) != len(FIXTURES)
                or any(not isfinite(r.similarity) or not -1 <= r.similarity <= 1 for r in ranked)
                or any(ranked[i].similarity < ranked[i + 1].similarity
                                              for i in range(len(ranked) - 1))):
            raise ValueError("Invalid ranking")
        if [r.source_chunk_id for r in top1] != [ranked[0].source_chunk_id]:
            raise ValueError("top_k mismatch")
        expected_filtered = [r.source_chunk_id for r in ranked if r.similarity >= threshold][:2]
        if [r.source_chunk_id for r in filtered] != expected_filtered:
            raise ValueError("Threshold mismatch")
        for result in ranked:
            fixture = references[result.source_chunk_id]
            if (result.title != fixture.title or result.content != fixture.text
                    or result.metadata.get("source_trace") != [fixture.title]
                    or result.source_key != f"virtual:{fixture.key}"
                    or not result.article_label.startswith("EVAL-")
                    or result.document_metadata.get("synthetic_evaluation_only") is not True):
                raise ValueError("Reference mismatch")
        if empty.search_vector(query, SearchOptions()):
            raise ValueError("Empty corpus returned results")
        ordinary = ordinary_store.search_vector(query, SearchOptions(2, threshold))
        if any(r.source_key.startswith(("virtual:", "rag-v2-smoke:"))
               or r.source_chunk_id in references
               or r.metadata.get("synthetic_evaluation_only") for r in ordinary):
            raise ValueError("Isolation failed")
        semantic_pass = (not filtered if question.expected is None else
                         bool(filtered) and filtered[0].source_chunk_id == question.expected)
        expected_rank = next((i + 1 for i, hit in enumerate(ranked)
                              if hit.source_chunk_id == question.expected), None)
        reports.append({"query_id": question.key, "expected": question.expected,
                        "expected_rank": expected_rank,
                        "ranking": [{"fixture": r.source_chunk_id, "similarity": round(r.similarity, 6),
                                     "reference": r.title} for r in ranked],
                        "threshold_hits": [r.source_chunk_id for r in filtered],
                        "semantic_pass": bool(semantic_pass), "ordinary_result_count": len(ordinary)})
    positives = [r for r in reports if r["expected"] is not None]
    return {"model": MODEL, "budget": budget, "audit": audit_result, "threshold": threshold,
            "metrics": {"positive_hit_at_1": sum(r["expected_rank"] == 1 for r in positives) / len(positives),
                        "positive_mrr": sum(1 / r["expected_rank"] if r["expected_rank"] else 0
                                            for r in positives) / len(positives),
                        "negative_abstention": all(r["semantic_pass"] for r in reports if r["expected"] is None)},
            "technical_pass": True, "semantic_pass": all(r["semantic_pass"] for r in reports),
            "queries": reports}
