"""F3: guided answers, safe partial answers, validated examples and abstentions with a cause.

Offline: real published corpus, local hash embeddings and a scripted LLM.
"""

from decimal import Decimal
import json
from types import SimpleNamespace

import pytest

import app.rag_v2.private_api as api
from app.config import BASE_DIR
from app.rag_v2.evaluation.real_corpus import Catalog, ExperimentalGraph, LocalHashEmbeddings, MemoryVectorStore
from app.rag_v2.orchestration.contracts import GraphLimits
from app.rag_v2.private_answer import EXAMPLE_LABEL, citizen_abstention
from app.rag_v2.private_api import FreeQuestionGraph, PrivateProcedureRetriever
from app.rag_v2.private_chat_runtime import CHAT_LIMITS, load_chat_corpus
from app.rag_v2.private_citizen_generation import CitizenDraft


@pytest.fixture(scope="module")
def corpus():
    return load_chat_corpus(BASE_DIR, BASE_DIR / api.BUNDLE)


STEP_STATEMENTS = {
    "31.1": "Primero presentas la solicitud dirigida al Alcalde adjuntando los requisitos del artículo anterior.",
    "31.2": "Luego la Sub Gerencia de Desarrollo y Promoción Empresarial revisa y verifica tus documentos y determina la zona de ubicación.",
    "31.3": "Después haces el pago de derechos en Tesorería.",
    "31.4": "Finalmente se emite la Autorización y la Credencial mediante Resolución Gerencial de la Gerencia de Turismo y Desarrollo Económico.",
}


class ProcedureLLM:
    """Scripted model: one claim per numbered step of the literal article in context."""

    def __init__(self, *, drop=(), break_step=None, example=None):
        self.drop, self.break_step, self.example = set(drop), break_step, example
        self.seen_context = None

    def generate(self, question, context, *, max_output_tokens):
        self.seen_context = context
        claims = []
        for item in json.loads(context):
            for line in item["content"].splitlines():
                key = line.split(" ", 1)[0]
                if key in STEP_STATEMENTS and key not in self.drop:
                    statement = STEP_STATEMENTS[key]
                    if key == self.break_step:
                        statement = "Después haces el pago de 50 soles de derechos en Tesorería."
                    claims.append({"statement": statement, "source_id": item["source_id"], "quote": line.strip()})
        return CitizenDraft.model_validate({"sufficient_evidence": bool(claims), "answer_type": "procedure",
                                            "claims": claims, "example": self.example})


def corpus_graph(corpus, llm):
    pool = corpus["pool"]
    catalog = Catalog(pool, corpus["manifest_id"])
    provider = LocalHashEmbeddings([doc["page_content"] for doc in pool])
    store = MemoryVectorStore(catalog, provider.embed_documents([doc["page_content"] for doc in pool]))
    return FreeQuestionGraph(provider, PrivateProcedureRetriever(store, catalog), llm, catalog, [], CHAT_LIMITS)


QUESTION = "¿Cuál es el trámite para obtener la autorización municipal de comercio ambulatorio?"


def test_real_article_procedure_is_a_validated_numbered_list_and_survives_langgraph(corpus):
    state = corpus_graph(corpus, ProcedureLLM()).invoke(QUESTION)
    assert state["status"] == "answered", state.get("errors")
    assert state["answer_type"] == "procedure" and len(state["steps"]) == 4
    assert state["answer"].startswith("📝 Según los documentos, el trámite tiene estos pasos:\n1. Primero")
    assert "\n4. Finalmente" in state["answer"] and state["unconfirmed"] == []
    # These keys used to be dropped silently by LangGraph's RAGState schema.
    assert len(state["citations"]) == 4 and all(c["quote"].startswith("31.") for c in state["citations"])
    assert state["validated_context"] == state["context"]


def test_unverifiable_step_is_dropped_and_the_list_is_marked_incomplete(corpus):
    state = corpus_graph(corpus, ProcedureLLM(break_step="31.3")).invoke(QUESTION)
    assert state["status"] == "answered" and len(state["steps"]) == 3
    assert "50 soles" not in state["answer"]
    assert "No pude confirmar todos los pasos; la lista puede estar incompleta." in state["unconfirmed"]
    assert "Lo que no pude confirmar en los documentos:" in state["answer"]


def test_validated_example_is_labelled_and_an_unsafe_one_is_omitted_without_abstaining(corpus):
    safe = {"statement": "Por ejemplo, quien quiere vender jugos primero presenta la solicitud dirigida al Alcalde "
                         "con sus requisitos.", "based_on": [0]}
    llm = ProcedureLLM(example=safe)
    graph = corpus_graph(corpus, llm)
    state = graph.invoke(QUESTION)
    assert state["status"] == "answered" and f"{EXAMPLE_LABEL} Por ejemplo" in state["answer"]
    assert graph.generator.example_result == "shown"
    for unsafe, reason in [
        ({**safe, "statement": "Por ejemplo, quien vende jugos debe pagar 20 soles al presentar la solicitud al Alcalde."},
         "example_new_normative_signal"),
        ({**safe, "statement": "Por ejemplo, quien vende jugos presenta la solicitud al Alcalde en 3 días."},
         "example_new_number"),
        ({**safe, "statement": "Por ejemplo, quien vende jugos en el Parque Kennedy presenta la solicitud al Alcalde."},
         "example_new_name"),
        ({**safe, "based_on": [7]}, "example_base_not_validated"),
    ]:
        graph = corpus_graph(corpus, ProcedureLLM(example=unsafe))
        state = graph.invoke(QUESTION)
        assert state["status"] == "answered" and EXAMPLE_LABEL not in state["answer"]
        assert graph.generator.example_result == reason


def test_only_the_incomplete_parent_is_dropped(corpus):
    catalog = Catalog(corpus["pool"], corpus["manifest_id"])
    parents = {}
    for hit in catalog.hits():
        parents.setdefault(hit.metadata["parent_id"], []).append(hit)
    single = next(parts for parts in parents.values() if len(parts) == 1)
    multi = next(parts for parts in parents.values() if len(parts) > 1)
    retrieved = single + multi[:1]
    state = {"question": "comercio ambulatorio", "retrieved_chunks": retrieved, "trace": []}
    old = object.__new__(ExperimentalGraph)
    old.catalog, old.limits = catalog, CHAT_LIMITS
    assert ExperimentalGraph._evaluate(old, state)["evidence"] == []  # Previous behaviour: everything lost.
    graph = object.__new__(FreeQuestionGraph)
    graph.catalog, graph.limits = catalog, CHAT_LIMITS
    result = graph._evaluate(state)
    assert [hit.source_chunk_id for hit in result["evidence"]] == [single[0].source_chunk_id]
    assert [item["source_id"] for item in json.loads(result["context"])] == ["S1"]
    assert result["retrieval_status"] == "ok" and result["references"][0]["source_id"] == "S1"


SOURCE = ("Para obtener la autorizacion municipal se debe presentar la solicitud y el pago de la tasa "
          "establecida en el TUPA vigente.")
CONTEXT = json.dumps([{"source_id": "S1", "content": SOURCE}], ensure_ascii=False)


def scripted_graph(draft, question):
    graph = object.__new__(FreeQuestionGraph)
    graph.limits = GraphLimits(max_output_tokens=600)
    graph.generator = SimpleNamespace(generate=lambda *a, **k: CitizenDraft.model_validate(draft))
    state = graph._validate({"question": question})
    state.update(context=CONTEXT, references=[{"source_id": "S1", "title": "Documento sintético"}],
                 retrieval_status="ok")
    return graph, state


def test_partial_answer_names_the_critical_topic_it_could_not_confirm():
    good = {"statement": "Para obtener la autorizacion municipal debes presentar la solicitud.",
            "source_id": "S1", "quote": SOURCE}
    bad_cost = {"statement": "La tasa para la autorizacion municipal cuesta 30 soles.", "source_id": "S1", "quote": SOURCE}
    graph, state = scripted_graph({"sufficient_evidence": True, "answer_type": "requirements",
                                   "claims": [good, bad_cost]},
                                  "¿Qué requisitos y cuánto cuesta la autorizacion municipal?")
    result = graph._generate(state)
    assert result["status"] == "answered" and "30 soles" not in result["answer"]
    assert result["steps"] == []  # A single kept claim is not shown as a list.
    assert graph.generator.dropped_claim_indices == [1]
    assert graph.generator.last_validation_codes == ["number_not_quoted"]
    assert result["unconfirmed"], result["answer"]
    assert "Lo que no pude confirmar en los documentos:" in result["answer"]


def test_abstains_only_when_no_claim_survives():
    bad = {"statement": "La tasa para la autorizacion municipal cuesta 30 soles.", "source_id": "S1", "quote": SOURCE}
    graph, state = scripted_graph({"sufficient_evidence": True, "claims": [bad]}, "¿Cuánto cuesta la autorizacion?")
    result = graph._generate(state)
    assert "answer" not in result and result["errors"][-1] == "paraphrase_unsupported"


def test_up_to_eight_claims_are_accepted_and_nine_are_rejected():
    claim = {"statement": "Para obtener la autorizacion municipal debes presentar la solicitud.",
             "source_id": "S1", "quote": SOURCE}
    assert len(CitizenDraft.model_validate({"sufficient_evidence": True, "claims": [claim] * 8}).claims) == 8
    with pytest.raises(ValueError):
        CitizenDraft.model_validate({"sufficient_evidence": True, "claims": [claim] * 9})
    with pytest.raises(ValueError):
        CitizenDraft.model_validate({"sufficient_evidence": True, "answer_type": "opinion", "claims": [claim]})


@pytest.mark.parametrize("reason, retrieval, question, cause, fragment", [
    ("insufficient_evidence", "rejected", "¿Puedo vender en la playa?", "no_documents", "No encontré"),
    ("insufficient_evidence", "ok", "¿Puedo vender en la playa?", "not_direct", "no responden directamente"),
    ("paraphrase_unsupported", "ok", "¿Puedo vender en la playa?", "unverified", "no pude confirmar"),
    ("citation_not_directly_relevant", "ok", "¿Puedo vender en la playa?", "unverified", "no pude confirmar"),
])
def test_abstention_states_its_cause(reason, retrieval, question, cause, fragment):
    found, message = citizen_abstention(reason, question, retrieval)
    assert found == cause and fragment in message and "Municipalidad de Pachacámac" in message
    assert "TUPA" not in message


def test_cost_abstention_explains_that_the_tupa_is_not_available():
    _, message = citizen_abstention("insufficient_evidence", "¿Cuánto cuesta la autorización?", "ok")
    assert "TUPA" in message and "no puedo indicar tasas" in message


def test_chat_answer_exposes_type_steps_and_abstention_cause(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    chat = object.__new__(api.PrivateFreeChat)
    chat.corpus = {"status": "pending_legal_review"}
    chat.budget = SimpleNamespace(actual=Decimal("0"), reserved=Decimal("0"), halted=False)
    chat.question_count = 0
    outcome = {"status": "answered", "answer": "Pasos", "errors": [], "trace": ["generate"], "references": [],
               "answer_type": "procedure", "steps": ["a", "b"], "unconfirmed": ["x"], "citations": []}
    chat._graph = lambda: SimpleNamespace(invoke=lambda q: outcome)
    result = chat.answer("¿Cuál es el trámite para obtener la autorización?")
    assert (result["answer_type"], result["steps"], result["unconfirmed"]) == ("procedure", ["a", "b"], ["x"])
    assert result["abstention_cause"] is None
    outcome = {"status": "abstained", "answer": "genérica", "errors": ["insufficient_evidence"],
               "trace": ["evaluate", "abstain"], "references": [], "retrieval_status": "rejected"}
    result = chat.answer("¿Cuánto cuesta vender en la playa?")
    assert result["abstention_cause"] == "no_documents" and "TUPA" in result["answer"]
    assert result["steps"] == [] and result["answer_type"] is None


def test_leading_yes_is_removed_only_from_open_questions():
    from app.rag_v2.private_answer import drop_misplaced_yes
    from app.rag_v2.private_citizen_generation import CitizenClaim
    claim = CitizenClaim(statement="Sí, una zona rígida es un área donde no se autoriza vender.",
                         source_id="S1", quote="j) Zonas rígidas. - Áreas de la vía pública del distrito.")
    fixed = drop_misplaced_yes("¿Qué es una zona rígida?", [claim])
    assert fixed[0].statement == "Una zona rígida es un área donde no se autoriza vender." and fixed[0].quote == claim.quote
    assert drop_misplaced_yes("¿Puedo vender en una zona rígida?", [claim]) == [claim]
