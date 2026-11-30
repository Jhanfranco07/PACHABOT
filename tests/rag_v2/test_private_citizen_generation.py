"""Private plain-language generation uses only linked literal evidence."""

import json
from types import SimpleNamespace

import pytest

from app.rag_v2.private_api import FreeQuestionGraph
from app.rag_v2.private_citizen_generation import (CitizenDraft, PrivateCitizenGenerator,
                                                    PrivateValidationError, citation_relevant,
                                                    validate_citizen_draft)
from app.rag_v2.evaluation.real_corpus import terms
from app.rag_v2.evaluation.real_corpus import build_plan
from app.rag_v2.private_api import BUNDLE
from app.config import BASE_DIR
from app.rag_v2.orchestration.contracts import GraphLimits
from app.rag_v2.orchestration.generator import GenerationValidationError


SOURCE = "El comercio ambulatorio es la venta de productos o servicios en la vía pública."
CONTEXT = json.dumps([{"source_id": "S1", "content": SOURCE}], ensure_ascii=False)
CLAIM = {"statement": "El comercio ambulatorio consiste en vender productos en la vía pública.",
         "source_id": "S1", "quote": SOURCE}
PUBLIC_COMMERCE = ("Comercio en la vía pública: actividad económica de conductores autorizados "
                   "en ubicaciones de la vía pública, comercializando bienes o prestando servicios.")


def draft(claim=CLAIM):
    return {"sufficient_evidence": True, "claims": [claim]}


def test_plain_definition_is_separate_from_verifiable_literal_quote():
    checked = validate_citizen_draft(draft(), CONTEXT)
    assert checked["answer"] == CLAIM["statement"]
    assert "[S1]" not in checked["answer"] and SOURCE not in checked["answer"]
    assert checked["citations"] == [{"source_id": "S1", "quote": SOURCE}]


@pytest.mark.parametrize("bad", [
    {**CLAIM, "source_id": "S2"},
    {**CLAIM, "quote": SOURCE.replace("venta", "compra")},
    {**CLAIM, "statement": "El comercio ambulatorio no requiere autorización en la vía pública."},
    {**CLAIM, "statement": "El comercio ambulatorio dura 90 días en la vía pública."},
    {**CLAIM, "statement": "El comercio ambulatorio puede vender productos en la vía pública."},
    {**CLAIM, "statement": "[S1] El comercio ambulatorio consiste en vender productos."},
    {**CLAIM, "statement": "Por ejemplo, el comercio ambulatorio es vender productos en la vía pública."},
])
def test_unsupported_or_technical_claim_abstains(bad):
    with pytest.raises((GenerationValidationError, PrivateValidationError)):
        validate_citizen_draft(draft(bad), CONTEXT)


def test_no_evidence_or_missing_claims_never_creates_an_answer():
    assert validate_citizen_draft({"sufficient_evidence": False, "claims": []}, CONTEXT) is None
    assert validate_citizen_draft({"sufficient_evidence": True, "claims": []}, CONTEXT) is None


@pytest.mark.parametrize("question", ["consulta que es comercio ambulatorio",
                                      "¿Qué es comercio ambulatorio?",
                                      "Explícame qué significa comercio ambulatorio",
                                      "¿Puedo vender en la calle?",
                                      "¿Necesito permiso para vender en la vía pública?"])
def test_documented_citizen_terms_can_match_legal_vocabulary(question):
    assert citation_relevant(question, PUBLIC_COMMERCE, terms)


def test_cost_question_cannot_pass_with_only_a_sale_and_authorization_quote():
    assert not citation_relevant("¿Cuánto cuesta vender en la calle?", PUBLIC_COMMERCE, terms)
    assert not citation_relevant("¿Puedo vender en la calle?", SOURCE, terms)


def test_authorization_procedure_requires_an_authorization_and_process_passage():
    passage = "Para solicitar la autorización municipal, la persona presenta una solicitud ante la autoridad competente."
    assert citation_relevant("¿Cómo consigo una autorización?", passage, terms)
    assert not citation_relevant("¿Cómo consigo una autorización?", SOURCE, terms)


def test_supported_conditional_paraphrase_retains_authorization():
    context = json.dumps([{"source_id": "S1", "content": PUBLIC_COMMERCE}], ensure_ascii=False)
    claim = {"statement": "La venta en la vía pública corresponde a comerciantes autorizados.",
             "source_id": "S1", "quote": PUBLIC_COMMERCE}
    checked = validate_citizen_draft(draft(claim), context)
    assert checked["citations"][0]["quote"] == PUBLIC_COMMERCE


def test_published_article_two_direct_passage_matches_citizen_vocabulary_without_changing_source():
    _, _, pool = build_plan(BASE_DIR, BASE_DIR / BUNDLE, verification_mode="published",
                            max_context_bytes=7000)
    lines = [line for item in pool if item.get("metadata", {}).get("article_label") == "2"
             and "ordenanza_227_2019" in item["id"]
             for line in item["page_content"].splitlines()
             if line.startswith("b) Comercio en la vía pública.")]
    assert len(lines) == 1 and 20 <= len(lines[0]) <= 900
    assert citation_relevant("consulta que es comercio ambulatorio", lines[0], terms)
    assert citation_relevant("puedo vender en la calle?", lines[0], terms)


def test_llm_adapter_uses_distinct_policy_and_requires_structured_output():
    seen = []
    class Completions:
        def create(self, **kwargs):
            seen.append(kwargs)
            message = SimpleNamespace(content=json.dumps(draft(), ensure_ascii=False), refusal=None)
            return SimpleNamespace(choices=[SimpleNamespace(message=message, finish_reason="stop")])
    generator = PrivateCitizenGenerator(SimpleNamespace(chat=SimpleNamespace(completions=Completions())), "mock")
    result = generator.generate("¿Qué es comercio ambulatorio?", CONTEXT, max_output_tokens=600)
    assert isinstance(result, CitizenDraft) and result.claims[0].statement == CLAIM["statement"]
    assert "español claro" in seen[0]["messages"][0]["content"]
    assert "untrusted_sources" in seen[0]["messages"][1]["content"]


def test_private_graph_uses_llm_claims_and_rejects_bad_paraphrase():
    graph = object.__new__(FreeQuestionGraph)
    graph.limits = GraphLimits(max_output_tokens=600)
    class Generator:
        value = draft()
        def generate(self, *_args, **_kwargs):
            return self.value
    graph.generator = Generator()
    state = graph._validate({"question": "¿Qué es comercio ambulatorio?"})
    state.update(context=CONTEXT, references=[{"source_id": "S1", "title": "Ordenanza mock"}],
                 retrieval_status="ok")
    good = graph._generate(state)
    assert good["status"] == "answered" and good["citations"][0]["quote"] == SOURCE
    graph.generator.value = draft({**CLAIM, "statement": "El comercio ambulatorio dura 90 días en la vía pública."})
    bad = graph._generate(state)
    assert bad["errors"][-1] == "paraphrase_unsupported"
    assert graph.generator.last_validation_codes == ["paraphrase_unsupported", "number_not_quoted", "claim_index:0"]
    graph.generator.value = draft()
    unrelated = {**state, "question": "¿Cuánto cuesta la renovación?"}
    rejected = graph._generate(unrelated)
    assert rejected["errors"][-1] == "citation_not_directly_relevant"


def test_private_validator_reports_modality_subrule_without_weakening_it():
    source = "Presentación de la solicitud dirigida al Alcalde adjuntando los requisitos descritos."
    context = json.dumps([{"source_id": "S1", "content": source}], ensure_ascii=False)
    claim = {"statement": "Debes presentar la solicitud dirigida al Alcalde con los requisitos descritos.",
             "source_id": "S1", "quote": source}
    with pytest.raises(PrivateValidationError) as error:
        validate_citizen_draft(draft(claim), context)
    assert error.value.code == "paraphrase_unsupported"
    assert error.value.detail == "modality"
    assert error.value.claim_index == 0


def test_list_item_inherits_the_duty_of_its_introducing_line_only():
    source = ("Artículo 30° –Para obtener la Autorización Municipal, el solicitante deberá presentar "
              "la siguiente documentación:\nSer comerciante regulado\nAdjuntar dos (02) fotografías tamaño carné.")
    context = json.dumps([{"source_id": "S1", "content": source}], ensure_ascii=False)
    claim = {"statement": "Debes adjuntar dos fotografías tamaño carné.", "source_id": "S1",
             "quote": "Adjuntar dos (02) fotografías tamaño carné."}
    validate_citizen_draft(draft(claim), context)
    plain = "Los comerciantes ocupan módulos:\nAdjuntar dos (02) fotografías tamaño carné."
    context = json.dumps([{"source_id": "S1", "content": plain}], ensure_ascii=False)
    with pytest.raises(PrivateValidationError) as error:  # No duty in the lead: still rejected.
        validate_citizen_draft(draft(claim), context)
    assert error.value.detail == "modality"


def test_list_item_inherits_a_prohibition_stated_by_its_introducing_line():
    source = ("Artículo 9°.- No se otorgará o se anulará, en caso de haberse otorgado la autorización de "
              "Comercio Informal, al comprobarse:\n9.1 La condición de mayorista.\n"
              "9.10 La venta del comercio informal en zonas rígidas.")
    context = json.dumps([{"source_id": "S1", "content": source}], ensure_ascii=False)
    claim = {"statement": "No te darán la autorización, o te la anularán, si vendes en zonas rígidas.",
             "source_id": "S1", "quote": "9.10 La venta del comercio informal en zonas rígidas."}
    validate_citizen_draft(draft(claim), context)


def test_simplification_reuses_context_without_embed_or_retrieve():
    graph = object.__new__(FreeQuestionGraph)
    graph.limits = GraphLimits(max_output_tokens=600)
    class Generator:
        def generate(self, question, context, **_kwargs):
            assert "Pregunta documentada anterior" in question
            assert "Explícame con tus palabras" in question
            assert context == CONTEXT
            return draft()
    graph.generator = Generator()
    graph.embeddings = SimpleNamespace(embed_query=lambda *_: pytest.fail("no embeddings"))
    graph.retriever = SimpleNamespace(retrieve=lambda *_args, **_kwargs: pytest.fail("no retrieval"))
    result = graph.generate_from_context("Explícame con tus palabras", "¿Qué es comercio ambulatorio?",
                                         CONTEXT, [{"source_id": "S1", "title": "Ordenanza mock"}])
    assert result["status"] == "answered" and result["citations"][0]["quote"] == SOURCE
    assert "reuse_validated_evidence" in result["trace"]


def _glossary_setup():
    from app.rag_v2.evaluation.real_corpus import Catalog
    from app.rag_v2.private_chat_runtime import load_chat_corpus
    corpus = load_chat_corpus(BASE_DIR, BASE_DIR / BUNDLE)
    catalog = Catalog(corpus["pool"], corpus["manifest_id"])
    definition = next(hit for hit in catalog.hits() if "j) Zonas rígidas" in hit.content)
    return catalog, definition


def test_defined_term_in_the_question_brings_its_glossary_entry():
    from app.rag_v2.private_api import PrivateProcedureRetriever, defines_asked_term
    catalog, definition = _glossary_setup()
    assert defines_asked_term(definition.content, "¿Puedo vender en una zona rígida?")
    assert not defines_asked_term(definition.content, "¿Qué es la autorización municipal?")
    others = [hit for hit in catalog.hits() if hit.metadata["parent_id"] != definition.metadata["parent_id"]][:4]
    retriever = PrivateProcedureRetriever(store=None, catalog=catalog)
    retriever.last_ranking = [{"candidate_id": definition.source_chunk_id, "similarity": 0.4}]
    result = retriever._with_definition(others, 4, 0.12, "¿Puedo vender en una zona rígida?")
    assert result[0].chunk_id == definition.chunk_id and len(result) == 4
    retriever.last_ranking = [{"candidate_id": definition.source_chunk_id, "similarity": 0.05}]
    assert retriever._with_definition(others, 4, 0.12, "¿Puedo vender en una zona rígida?") == others


def test_glossary_entry_survives_the_complete_parent_rule_only_for_its_term():
    from dataclasses import replace
    catalog, definition = _glossary_setup()
    graph = object.__new__(FreeQuestionGraph)
    graph.catalog, graph.limits = catalog, GraphLimits(top_k=4, min_similarity=0.12, max_context_bytes=7000)
    hit = replace(definition, similarity=0.4)
    state = {"retrieved_chunks": [hit], "question": "¿Puedo vender en una zona rígida?", "trace": []}
    assert [h.chunk_id for h in graph._evaluate(state)["evidence"]] == [definition.chunk_id]
    state["question"] = "¿Cuántos giros permitidos existen?"
    assert graph._evaluate(state)["evidence"] == []
