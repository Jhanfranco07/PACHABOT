"""One bounded private rewrite; literal sources and legal guards stay authoritative."""

import json
from types import SimpleNamespace

import pytest

from app.rag_v2.orchestration.contracts import GraphLimits
from app.rag_v2.orchestration.generator import GenerationValidationError
from app.rag_v2.private_api import FreeQuestionGraph
from app.rag_v2.private_citizen_generation import CitizenDraft, PrivateCitizenGenerator


SOURCE = "El tramite para obtener autorizacion municipal consiste en presentar la solicitud dirigida al Alcalde."
CONTEXT = json.dumps([{"source_id": "S1", "content": SOURCE}], ensure_ascii=False)
GOOD = {"statement": "Presenta la solicitud dirigida al Alcalde para obtener autorizacion municipal.",
        "source_id": "S1", "quote": SOURCE}
BAD_MODAL = {**GOOD, "statement": "Debes presentar la solicitud dirigida al Alcalde para obtener autorizacion municipal."}


def graph_with_draft(first, repaired=None, *, context=CONTEXT, question="¿Cómo tramitar autorizacion municipal?"):
    graph = object.__new__(FreeQuestionGraph)
    graph.limits = GraphLimits(max_output_tokens=600)
    calls = {"generate": 0, "repair": 0}
    class Generator:
        def generate(self, *args, **kwargs):
            calls["generate"] += 1
            if isinstance(first, Exception):
                raise first
            return first
        def repair(self, *args, **kwargs):
            calls["repair"] += 1
            return CitizenDraft.model_validate(repaired) if repaired is not None else None
    graph.generator = SimpleNamespace(generate=Generator().generate,
                                      inner=SimpleNamespace(repair=Generator().repair))
    state = graph._validate({"question": question})
    state.update(context=context, references=[{"source_id": "S1", "title": "Documento sintético"}],
                 retrieval_status="ok")
    return graph, state, calls


def draft(*claims):
    return CitizenDraft.model_validate({"sufficient_evidence": True, "claims": list(claims)})


def test_valid_initial_claim_does_not_repair():
    graph, state, calls = graph_with_draft(draft(GOOD))
    result = graph._generate(state)
    assert result["status"] == "answered" and result["calls"]["llm"] == 1
    assert calls == {"generate": 1, "repair": 0}


def test_one_rewrite_must_keep_same_source_and_quote_and_revalidate():
    graph, state, calls = graph_with_draft(draft(BAD_MODAL), draft(GOOD))
    result = graph._generate(state)
    assert result["status"] == "answered" and result["calls"]["llm"] == 2
    assert result["citations"] == [{"source_id": "S1", "quote": SOURCE}]
    assert graph.generator.repair_result == "accepted"
    assert graph.generator.rejected_claim_indices == [0]
    assert graph.generator.rejection_details == ["modality"]
    assert calls == {"generate": 1, "repair": 1}


@pytest.mark.parametrize("replacement", [
    draft(BAD_MODAL),
    draft({**GOOD, "quote": "Otro texto inventado que no pertenece a la fuente."}),
    CitizenDraft.model_validate({"sufficient_evidence": False, "claims": []}),
])
def test_invalid_repair_remains_rejected(replacement):
    graph, state, calls = graph_with_draft(draft(BAD_MODAL), replacement)
    result = graph._generate(state)
    assert "answer" not in result and result["errors"]
    assert calls["repair"] == 1 and result["calls"]["llm"] == 2


@pytest.mark.parametrize("claim", [
    {**GOOD, "statement": "Presenta la solicitud en 15 dias para obtener autorizacion municipal."},
    {**GOOD, "statement": "No debes presentar solicitud para obtener autorizacion municipal."},
    {**GOOD, "source_id": "S2"},
    {**GOOD, "quote": "Una cita falsa de una fuente distinta y no verificada."},
])
def test_numbers_negation_unknown_reference_and_quote_never_repair(claim):
    graph, state, calls = graph_with_draft(draft(claim), draft(GOOD))
    result = graph._generate(state)
    assert "answer" not in result and result["errors"]
    assert calls["repair"] == 0 and result["calls"]["llm"] == 1


def test_budget_precheck_skips_repair_without_http_call():
    resource = SimpleNamespace(budget=SimpleNamespace(can_reserve=lambda *args: False),
                               create=lambda **kwargs: pytest.fail("No paid repair allowed"))
    generator = PrivateCitizenGenerator(SimpleNamespace(chat=SimpleNamespace(completions=resource)), "mock")
    assert generator.repair("pregunta", CONTEXT, draft(BAD_MODAL),
                            [{"index": 0, "detail": "modality"}], max_output_tokens=600) is None
    graph, state, calls = graph_with_draft(draft(BAD_MODAL), None)
    result = graph._generate(state)
    assert "answer" not in result and graph.generator.repair_result == "budget_unavailable"
    assert calls["repair"] == 1 and result["calls"]["llm"] == 1


def test_format_failure_does_not_repair():
    graph, state, calls = graph_with_draft(GenerationValidationError("format_invalid"), draft(GOOD))
    result = graph._generate(state)
    assert result["errors"][-1] == "format_invalid"
    assert calls == {"generate": 1, "repair": 0}


def test_repair_transport_failure_is_not_retried_or_accepted():
    graph, state, calls = graph_with_draft(draft(BAD_MODAL), draft(GOOD))
    def fail_once(*args, **kwargs):
        calls["repair"] += 1
        raise RuntimeError("transport failed")
    graph.generator.inner.repair = fail_once
    result = graph._generate(state)
    assert result["errors"][-1] == "generation_failed"
    assert result["calls"]["llm"] == 2
    assert graph.generator.repair_attempted is True
    assert graph.generator.repair_result == "execution_error"
    assert calls == {"generate": 1, "repair": 1}


def test_repair_that_changes_claim_count_keeps_only_the_validated_claim_and_says_so():
    # Policy v3: a partial answer shows only validated claims and states the omission.
    graph, state, calls = graph_with_draft(draft(GOOD, BAD_MODAL), draft(GOOD))
    result = graph._generate(state)
    assert result["status"] == "answered" and result["citations"] == [{"source_id": "S1", "quote": SOURCE}]
    assert BAD_MODAL["statement"] not in result["answer"]
    assert "Lo que no pude confirmar" in result["answer"] and result["unconfirmed"]
    assert graph.generator.repair_result == "source_or_claim_changed"
    assert graph.generator.dropped_claim_indices == [1]
    assert calls["repair"] == 1


def test_valid_plus_invalid_can_only_answer_after_both_are_revalidated():
    graph, state, calls = graph_with_draft(draft(GOOD, BAD_MODAL), draft(GOOD, GOOD))
    result = graph._generate(state)
    assert result["status"] == "answered"
    assert result["calls"]["llm"] == 2
    assert len(result["citations"]) == 2
    assert graph.generator.rejected_claim_indices == [1]
    assert calls["repair"] == 1


def test_repair_cannot_drop_a_quoted_negative_condition():
    source = "La presentacion de la solicitud no otorga derecho a vender en la via publica."
    context = json.dumps([{"source_id": "S1", "content": source}])
    original = {"statement": "Debes presentar la solicitud para vender en la via publica.",
                "source_id": "S1", "quote": source}
    unsafe = {**original, "statement": "Presenta la solicitud para vender en la via publica."}
    graph, state, calls = graph_with_draft(draft(original), draft(unsafe), context=context,
                                          question="¿La solicitud permite vender en la via publica?")
    result = graph._generate(state)
    assert "answer" not in result and result["errors"][-1] == "paraphrase_unsupported"
    assert graph.generator.repair_result == "condition_omitted"
    assert calls["repair"] == 1


RENEWAL = "La autorizacion tendra una vigencia de un (01) año, renovable a solicitud del interesado."
RENEWAL_CONTEXT = json.dumps([{"source_id": "S1", "content": RENEWAL}], ensure_ascii=False)


def test_omitted_condition_is_repaired_once_and_must_restore_the_condition():
    dropped = {"statement": "La autorizacion tiene una vigencia de un año y se renueva para el interesado.",
               "source_id": "S1", "quote": RENEWAL}
    restored = {**dropped, "statement": "La autorizacion dura un año y se renueva si el interesado lo solicita."}
    graph, state, calls = graph_with_draft(draft(dropped), draft(restored), context=RENEWAL_CONTEXT,
                                          question="¿Cuanto dura la autorizacion y como se renueva?")
    result = graph._generate(state)
    assert result["status"] == "answered" and result["calls"]["llm"] == 2
    assert graph.generator.rejection_details == ["condition_omitted"]
    assert graph.generator.repair_result == "accepted"
    graph, state, calls = graph_with_draft(draft(dropped), draft(dropped), context=RENEWAL_CONTEXT,
                                          question="¿Cuanto dura la autorizacion y como se renueva?")
    result = graph._generate(state)
    assert "answer" not in result and graph.generator.repair_result == "condition_omitted"
    assert calls["repair"] == 1


def test_off_topic_quote_reports_relevance_not_permission_scope():
    graph, state, calls = graph_with_draft(draft(BAD_MODAL), draft(GOOD),
                                          question="¿Cuanto cuesta la renovacion?")
    result = graph._generate(state)
    assert result["errors"][-1] == "citation_not_directly_relevant"
    assert graph.generator.last_validation_codes == ["citation_not_directly_relevant", "claim_index:0"]
    assert calls["repair"] == 0
