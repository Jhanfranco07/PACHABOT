"""Free regression checks for the real 03 citation and diagnosis failures."""
import json
from unittest.mock import MagicMock

import pytest

from app.rag_v2.evaluation.real_corpus import Catalog, ExperimentalGraph, RecordingGenerator
from app.rag_v2.orchestration.generator import OpenAIAnswerGenerator, SYSTEM_PROMPT


def _doc(name, text):
    return {"id": name, "page_content": text, "metadata": {
        "document_id": "synthetic-document", "source_key": "synthetic_ordinance",
        "source_title": "Synthetic ordinance", "article_label": "21",
        "section_title": "MODIFICATORIA", "unit_kind": "amending_provision",
        "modificado_por": "", "parent_id": name, "part_index": 1,
        "part_count": 1, "body_offset": 0,
        "legal_review_status": "pending_review", "excluded": True,
    }}


def _graph(question, quotes, *, conclusive=True):
    catalog = Catalog([_doc(name, content) for name, content in quotes], "synthetic")
    embeddings, retriever, generator = MagicMock(), MagicMock(), MagicMock()
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    retriever.retrieve.return_value = catalog.hits()
    generator.generate.return_value = {"sufficient_evidence": True, "excerpts": [
        {"source_id": f"S{i}", "quote": content} for i, (_, content) in enumerate(quotes, 1)]}
    graph = ExperimentalGraph(embeddings, retriever, generator, catalog,
                              [{"question": question, "conclusive": conclusive}])
    return graph.invoke(question), generator


def test_extra_literal_but_irrelevant_quote_still_abstains():
    question = "¿Las golosinas exigen registro sanitario y vencimiento vigente?"
    direct = "Golosinas envasadas con registro sanitario y vencimiento vigente."
    extra = "Productos agrícolas con carné de sanidad y lista de precios."
    result, generator = _graph(question, [("direct", direct), ("extra", extra)])
    assert result["status"] == "abstained" and not result["references"]
    assert "citation_not_directly_relevant" in result["errors"]
    assert generator.generate.call_count == 1


def test_single_direct_quote_keeps_correct_reference_and_no_extra_claim():
    question = "¿Las golosinas exigen registro sanitario y vencimiento vigente?"
    direct = "Golosinas envasadas con registro sanitario y vencimiento vigente."
    result, _ = _graph(question, [("direct", direct)])
    assert result["status"] == "answered"
    assert [r["source_chunk_id"] for r in result["references"]] == ["direct"]
    assert direct in result["answer"] and "productos agrícolas" not in result["answer"]


def test_nonconclusive_case_abstains_before_model():
    result, generator = _graph("Consulta sin evidencia suficiente", [("direct", "Texto documental de prueba suficiente.")],
                               conclusive=False)
    assert result["status"] == "abstained" and not result["references"]
    generator.generate.assert_not_called()


@pytest.mark.parametrize("content,code", [
    ("private malformed JSON token", "format_invalid"),
    (json.dumps({"sufficient_evidence": True, "excerpts": [], "answer": "Afirmación no respaldada"}), "format_invalid"),
    (json.dumps({"sufficient_evidence": True, "excerpts": [{"source_id": "S9", "quote": "Texto literal de prueba con longitud suficiente."}]}), "reference_unknown"),
    (json.dumps({"sufficient_evidence": True, "excerpts": [{"source_id": "S1", "quote": "Cita inventada que no aparece en la fuente."}]}), "quote_not_literal"),
])
def test_safe_generator_diagnostics_do_not_store_provider_text(content, code):
    client = MagicMock()
    choice = client.chat.completions.create.return_value.choices[0]
    choice.finish_reason, choice.message.refusal, choice.message.content = "stop", None, content
    recorder = RecordingGenerator(OpenAIAnswerGenerator(client, "mock-model"))
    with pytest.raises(ValueError):
        recorder.generate("Consulta", json.dumps([{"source_id": "S1", "content": "Fuente documental literal válida."}]),
                          max_output_tokens=300)
    assert recorder.last_validation_codes == [code]
    assert content not in repr(recorder.last_validation_codes)


def test_transport_and_incomplete_generation_have_distinct_safe_codes():
    client = MagicMock()
    recorder = RecordingGenerator(OpenAIAnswerGenerator(client, "mock-model"))
    client.chat.completions.create.side_effect = RuntimeError("secret provider payload")
    with pytest.raises(RuntimeError):
        recorder.generate("Consulta", "[]", max_output_tokens=300)
    assert recorder.last_validation_codes == ["generation_execution_error"]
    assert "secret" not in repr(recorder.last_validation_codes)
    client.chat.completions.create.side_effect = None
    choice = client.chat.completions.create.return_value.choices[0]
    choice.finish_reason, choice.message.refusal, choice.message.content = "length", None, "{}"
    with pytest.raises(ValueError):
        recorder.generate("Consulta", "[]", max_output_tokens=300)
    assert recorder.last_validation_codes == ["generation_incomplete"]


def test_graph_execution_failure_is_distinguished_from_adapter_failure():
    question = "¿Qué registro sanitario exigen las golosinas?"
    text = "Golosinas envasadas con registro sanitario y vencimiento vigente."
    catalog = Catalog([_doc("direct", text)], "synthetic")
    embeddings, retriever, generator = MagicMock(), MagicMock(), MagicMock()
    embeddings.embed_query.return_value = [1.0] + [0.0] * 1535
    retriever.retrieve.return_value = catalog.hits()
    generator.generate.return_value = {"answer": "Afirmación no respaldada"}
    graph = ExperimentalGraph(embeddings, retriever, generator, catalog,
                              [{"question": question, "conclusive": True}])
    state = graph.invoke(question)
    assert state["status"] == "abstained" and "generation_failed" in state["errors"]
    assert graph.generator.last_validation_codes == ["graph_execution_error"]


def test_prompt_prefers_minimum_direct_citations_and_preserves_exceptions():
    assert "Prefiere una sola cita" in SYSTEM_PROMPT
    assert "Cada cita adicional debe respaldar directamente" in SYSTEM_PROMPT
    assert "conservar una condicion o excepcion" in SYSTEM_PROMPT


@pytest.mark.parametrize("question,passage", [
    ("¿Qué obligación de capacitación y apersonamiento tiene el comerciante?",
     "El comerciante debe asistir a cursos de capacitación y apersonamientos que disponga la autoridad."),
    ("¿Se exige Plan de Seguridad para una feria?",
     "Para la feria se exige presentar el Plan de Seguridad."),
    ("¿Qué órgano municipal recibe el trámite según la disposición transitoria?",
     "La disposición transitoria remite a la Gerencia de Turismo o al órgano municipal que ejerza sus funciones."),
])
def test_direct_evidence_for_distinct_legal_questions_stays_usable(question, passage):
    state, generator = _graph(question, [("direct", passage)])
    assert state["status"] == "answered"
    assert [ref["source_chunk_id"] for ref in state["references"]] == ["direct"]
    assert passage in state["answer"]
    assert generator.generate.call_count == 1


def test_second_quote_without_question_terms_is_rejected_even_from_same_article():
    question = "¿Qué sanciones de multa, cierre o clausura aplican al stand de feria?"
    sanction = "Las sanciones administrativas comprenden multa, cierre o clausura del stand de feria."
    other = "Se formulará denuncia penal por mercadería adulterada ante la autoridad competente."
    state, _ = _graph(question, [("same-article-part-a", sanction), ("same-article-part-b", other)])
    assert state["status"] == "abstained"
    assert state["references"] == []
    assert "citation_not_directly_relevant" in state["errors"]
