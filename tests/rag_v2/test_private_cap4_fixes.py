"""Defects found by the paid chapter-4 evaluation (docs/rag_v2/RESULTADOS_EVALUACION_CAP4_CHAT.md).

Each case reproduces a real trace with the real corpus wording, and each fix
keeps the guard that motivated the original rule.
"""

from decimal import Decimal
import json
import re
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import app.rag_v2.private_hybrid as hybrid
from app.rag_v2.persistent_budget import PersistentRunBudget
from app.rag_v2.private_answer import citizen_abstention, outside_coverage
from app.rag_v2.private_citizen_generation import (CitizenDraft, PrivateValidationError, assess_claims,
                                                    citation_relevant)
from app.rag_v2.private_hybrid import HybridConversation
from tests.rag_v2.test_private_repair import graph_with_draft


def terms(text):
    return text.lower().split()


VIGENCIA = ("Artículo 5. - “El plazo de vigencia de la Autorización Municipal es de un (01) año, la misma que "
            "vencerá indefectiblemente el mismo día y mes de la emisión del año siguiente")
HORARIO = ("Artículo 11°.- El horario que establece la Municipalidad para el ejercicio del uso de la vía "
           "pública es de 06:00 Hrs. hasta las 23.00 Hrs.")
OBLIGACIONES = ("Artículo 57. Obligaciones y Prohibiciones del comerciante ambulante autorizado y feriantes "
                "autorizados. 10. Asistir a los cursos de capacitación y/o apersonamientos que la autoridad disponga.")
CAPACITACION = "10. Asistir a los cursos de capacitación y/o apersonamientos que la autoridad disponga."
MEGAFONO = ("Artículo 20°.- Queda terminantemente prohibido la utilización de megáfonos, equipos de música, "
            "amplificadores de sonidos u otros medios que generen ruidos molestos o nocivos")
REQUISITOS = ("Artículo 30° “Para obtener la Autorización Municipal regulada en la presente norma o para su "
              "renovación, el solicitante deberá presentar la siguiente documentación: Adjuntar dos (02) "
              "fotografías tamaño carné.")
SISA = ("Artículo 36° “El Comerciante Informal autorizado se encuentra obligado al pago por concepto de SISA "
        "(tributo) de forma adelantada anual o fraccionada por mes al valor de un (01) nuevo sol (S/1.00) diario")


# D1: the relevance guard rejected correct quotes because of domain framing words.

def test_duration_question_with_framing_words_accepts_the_vigencia_quote():
    question = "¿Cuánto tiempo dura la autorización municipal para vender en la vía pública?"
    assert citation_relevant(question, VIGENCIA, terms)


def test_closing_time_question_accepts_the_schedule_quote_by_word_stem():
    assert citation_relevant("¿A qué hora tengo que cerrar mi puesto de comida en Pachacámac?", HORARIO, terms)


def test_megaphone_permission_question_accepts_the_prohibition_quote():
    assert citation_relevant("¿Puedo usar un megáfono o parlante para vender mis productos?", MEGAFONO, terms)


def test_numbered_obligation_is_judged_with_its_article_and_its_own_words():
    question = "¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado en Pachacámac?"
    context = json.dumps([{"source_id": "S1", "content": OBLIGACIONES}], ensure_ascii=False)
    claim = {"statement": "El comerciante asiste a los cursos de capacitación y/o apersonamientos que "
                          "la autoridad disponga.", "source_id": "S1", "quote": CAPACITACION}
    graph, state, _ = graph_with_draft(CitizenDraft.model_validate(
        {"sufficient_evidence": True, "claims": [claim]}), context=context, question=question)
    result = graph._generate(state)
    assert result["status"] == "answered" and result["citations"][0]["quote"] == CAPACITACION


def test_framing_words_alone_never_make_an_unrelated_quote_relevant():
    # Shares "vender" and "vía pública" with the question, but not what was asked.
    assert not citation_relevant("¿A qué distancia deben estar los módulos al vender en la vía pública?",
                                 HORARIO, terms)
    assert not citation_relevant("¿Cuánto cuesta vender en la vía pública?", HORARIO, terms)
    assert not citation_relevant("¿Qué documentos piden para renovar?", SISA, terms)


def test_unrelated_quote_from_the_same_article_is_still_rejected_outside_lists():
    question = "¿Qué obligación de capacitación tiene el comerciante autorizado?"
    other = "9. Acatar las disposiciones de la Autoridad Municipal, así como dar facilidades para las inspecciones."
    article = OBLIGACIONES + " " + other
    context = json.dumps([{"source_id": "S1", "content": article}], ensure_ascii=False)
    claim = {"statement": "El comerciante acata las disposiciones de la Autoridad Municipal y da facilidades "
                          "para las inspecciones.", "source_id": "S1", "quote": other}
    graph, state, _ = graph_with_draft(CitizenDraft.model_validate(
        {"sufficient_evidence": True, "claims": [claim]}), context=context, question=question)
    result = graph._generate(state)
    assert "answer" not in result and result["errors"][-1] == "citation_not_directly_relevant"


# D2: one non-literal quote made the whole answer a "technical problem".

def test_one_non_literal_quote_is_a_per_claim_verdict_and_the_valid_claim_survives():
    context = json.dumps([{"source_id": "S1", "content": REQUISITOS}], ensure_ascii=False)
    good = {"statement": "Adjunta dos (02) fotografías tamaño carné para obtener la autorización municipal.",
            "source_id": "S1", "quote": "Adjuntar dos (02) fotografías tamaño carné."}
    invented = {**good, "statement": "Presenta copia de tu documento nacional de identidad vigente.",
                "quote": "Presentar copia del documento nacional de identidad vigente."}
    draft = CitizenDraft.model_validate({"sufficient_evidence": True, "answer_type": "requirements",
                                         "claims": [good, invented]})
    verdicts = assess_claims(draft, context)
    assert verdicts[0][2] is None
    assert isinstance(verdicts[1][2], PrivateValidationError) and verdicts[1][2].code == "quote_not_literal"
    graph, state, _ = graph_with_draft(draft, context=context,
                                       question="¿Qué requisitos piden para obtener la autorización municipal?")
    result = graph._generate(state)
    assert result["status"] == "answered"
    assert [c["quote"] for c in result["citations"]] == [good["quote"]]
    assert result["unconfirmed"]  # The omission is announced, never silent.


def test_all_quotes_non_literal_is_an_unverified_abstention_not_a_technical_error():
    cause, message = citizen_abstention("quote_not_literal", "¿Qué requisitos piden?", "ok")
    assert cause == "unverified" and "problema técnico" not in message


# D3: licencia de funcionamiento was answered with comercio ambulatorio rules.

@pytest.mark.parametrize("question", [
    "¿Qué requisitos necesito para la licencia de funcionamiento de un restaurante?",
    "¿Qué requisitos tiene una licencia de funcionamiento para una bodega?",
    "¿Cuánto cuesta el permiso para poner un letrero en mi tienda?",
    "¿Qué requisitos hay para instalar un anuncio publicitario luminoso?",
    "¿Cómo pago mi impuesto predial en Pachacámac?",
])
def test_areas_without_corpus_are_outside_coverage(question):
    assert outside_coverage(question)


@pytest.mark.parametrize("question", [
    "¿Necesito licencia de funcionamiento para vender en la calle?",
    "¿Qué documentos necesito para sacar la autorización para vender en la calle?",
    "¿Puedo poner un letrero en mi puesto de la feria?",
])
def test_ambulatory_questions_stay_in_coverage(question):
    assert not outside_coverage(question)


def test_outside_coverage_abstains_without_any_paid_call(tmp_path, monkeypatch):
    import app.rag_v2.private_api as api
    chat = object.__new__(api.PrivateFreeChat)
    chat.budget = SimpleNamespace(actual=Decimal("0"), reserved=Decimal("0"), halted=False)
    chat.corpus = {"status": "pending_legal_review"}
    chat.question_count = 0
    chat._graph = lambda: pytest.fail("No retrieval or generation for an area without corpus")
    result = chat.answer("¿Qué requisitos necesito para la licencia de funcionamiento de un restaurante?",
                         standalone=True)
    assert result["status"] == "abstained" and result["abstention_cause"] == "no_documents"
    assert result["references"] == [] and result["question_cost_usd"] == "0"
    assert chat.question_count == 0


# D4: the interpreter asked for clarification on a complete question.

def test_complete_question_routed_to_clarification_is_looked_up(tmp_path, monkeypatch):
    import app.rag_v2.private_api as api
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    calls = []
    def documentary(question, **kwargs):
        calls.append(question)
        return {"status": "answered", "answer": "Dos fotografías.", "documentary": True}
    chat = SimpleNamespace(budget=SimpleNamespace(actual=Decimal("0"), halted=False), answer=documentary)
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content='{"route":"clarification","answer":"","retrieval_query":""}'))])
    with patch("app.rag_v2.private_hybrid.OpenAI"), patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.return_value = response
        text = "¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30?"
        result = HybridConversation(chat).respond(text, {})
    assert result["documentary"] is True and calls == [text]


def test_short_or_anaphoric_clarification_still_asks(tmp_path, monkeypatch):
    import app.rag_v2.private_api as api
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    chat = SimpleNamespace(budget=SimpleNamespace(actual=Decimal("0"), halted=False),
                           answer=lambda *a, **k: pytest.fail("No retrieval without a referent"))
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content='{"route":"clarification","answer":"","retrieval_query":""}'))])
    with patch("app.rag_v2.private_hybrid.OpenAI"), patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.return_value = response
        result = HybridConversation(chat).respond("¿y eso cuánto cuesta al final?", {})
    assert result["status"] == "clarification"


# D6: a momentary Windows lock on the ledger interrupted a turn.

def test_ledger_write_retries_a_transient_windows_lock(tmp_path, monkeypatch):
    import app.rag_v2.persistent_budget as module
    from app.rag_v2.private_chat_runtime import budget_plan
    budget = PersistentRunBudget(budget_plan(), "0.05", tmp_path / "ledger.json")
    real_replace, failures = module.os.replace, []
    def flaky(source, target):
        if len(failures) < 2:
            failures.append(target)
            raise PermissionError("locked")
        return real_replace(source, target)
    monkeypatch.setattr(module.os, "replace", flaky)
    monkeypatch.setattr(module.time, "sleep", lambda _seconds: None)
    budget._write()
    assert len(failures) == 2 and json.loads((tmp_path / "ledger.json").read_text())["limit_usd"] == "0.05"


# Second pass, from the post-correction run.

FERIAS = ("Exceptúense de presentar los requisitos establecidos en los numerales 54.4 al 54.12 a las ferias "
          "referidas en el numeral 53.2 del\nartículo 53° de la presente Ordenanza.")
ART61 = ("El Horario de funcionamiento de la feria será de lunes a jueves de 9:00 a 21:00 horas y los días viernes "
         "a domingo de 09:00 a 23:00 horas. La música, indistintamente del origen o medio, no deberá exceder de "
         "las 21:00 horas.")


def test_pdf_line_break_inside_a_quote_resolves_to_the_source_bytes():
    from app.rag_v2.private_citizen_generation import resolve_quote
    copied = FERIAS.replace("\n", " ")
    assert resolve_quote(copied, FERIAS) == FERIAS
    context = json.dumps([{"source_id": "S1", "content": FERIAS}], ensure_ascii=False)
    claim = {"statement": "Las ferias referidas en el numeral 53.2 del artículo 53° quedan exceptuadas de "
                          "presentar los requisitos de los numerales 54.4 al 54.12.",
             "source_id": "S1", "quote": copied}
    verdicts = assess_claims(CitizenDraft.model_validate({"sufficient_evidence": True, "claims": [claim]}), context)
    assert verdicts[0][2] is None and verdicts[0][1].quote == FERIAS


def test_whitespace_tolerance_never_accepts_changed_words_or_an_ambiguous_match():
    from app.rag_v2.private_citizen_generation import resolve_quote
    assert resolve_quote(FERIAS.replace("\n", " ").replace("53.2", "53.3"), FERIAS) is None
    repeated = "Plan de Seguridad del recinto.\nPlan de Seguridad del recinto."
    assert resolve_quote("Plan de  Seguridad del recinto.", repeated) is None


def test_permission_question_accepts_a_restriction_without_the_word_permission():
    question = "¿Qué horario tiene la feria de viernes a domingo y hasta qué hora se permite la música?"
    assert citation_relevant(question, ART61, terms)


def test_one_incidental_shared_word_cannot_carry_an_unrelated_passage():
    question = "¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108?"
    bins = "Contar con tachos ecológicos de colores para la segregación de residuos sólidos."
    assert not citation_relevant(question, bins, terms)


def test_without_documentary_information_the_citizen_is_referred_to_the_licencias_office():
    for reason, status in (("out_of_coverage", None), ("insufficient_evidence", "ok"),
                           ("citation_not_directly_relevant", "ok"), ("quote_not_literal", "ok")):
        _, message = citizen_abstention(reason, "¿Qué requisitos pide Defensa Civil para mi bodega?", status)
        assert "Gerencia de Licencias y Desarrollo Económico" in message
        assert "de lunes a viernes, de 8:00 a. m. a 1:00 p. m. y de 2:00 p. m. a 5:00 p. m." in message
        assert not re.search(r"\b(av\.|avenida|jr\.|teléfono|celular)", message, re.IGNORECASE)


# Third pass: tangential answers found by reading the final-run transcripts.

ART21 = ("Artículo 21° “Las actividades permitidas para el comercio en la vía pública en las zonas autorizadas "
         "por la Municipalidad de la Pachacámac son: Rubro 1.- Venta de productos de origen Industrial")
ART3 = ("Artículo 3°.- La Municipalidad Distrital de Pachacámac es el único ente competente para otorgar "
        "autorizaciones para el desarrollo de actividades comerciales en la Vía Pública.")
CUARTA = ("Cuarta.- La Municipalidad de Pachacámac, se reserva el derecho de suspender temporalmente las "
          "autorizaciones otorgadas, por razones de desarrollo urbano, salubridad, seguridad ciudadana, "
          "catástrofes naturales, estados de excepción e insurgencia, que generen estados de emergencia")
ART30 = ("Para obtener la Autorización Municipal regulada en la presente norma o para su renovación, el "
         "solicitante deberá presentar la siguiente documentación: Ser comerciante regulado.")
ART54 = "Artículo 54° Requisitos. Presentar Solicitud. Plano de Ubicación y distribución de la Feria. Plan de Seguridad."


@pytest.mark.parametrize("question,tangential,direct", [
    ("¿Puedo usar un megáfono o parlante para vender mis productos?", ART21, MEGAFONO),
    ("¿La municipalidad puede suspender las autorizaciones por una emergencia?", ART3, CUARTA),
    ("¿Se pide un Plan de Seguridad para solicitar autorización de una feria?", ART30, ART54),
])
def test_a_generic_authorization_passage_cannot_answer_a_specific_subject(question, tangential, direct):
    assert not citation_relevant(question, tangential, terms)
    assert citation_relevant(question, direct, terms)


def test_park_question_is_not_answered_with_the_list_of_permitted_activities():
    assert not citation_relevant("¿Se puede vender en el parque en Pachacámac?", ART21, terms)


def test_municipal_subject_never_gets_an_unsourced_general_answer(tmp_path, monkeypatch):
    import app.rag_v2.private_api as api
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    calls = []
    def documentary(question, **kwargs):
        calls.append(question)
        return {"status": "abstained", "answer": "Sin evidencia", "documentary": True}
    chat = SimpleNamespace(budget=SimpleNamespace(actual=Decimal("0"), halted=False), answer=documentary)
    response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
        content='{"route":"general_knowledge","answer":"En general debe tener rampas y pasillos amplios."}'))])
    with patch("app.rag_v2.private_hybrid.OpenAI"), patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.return_value = response
        result = HybridConversation(chat).respond(
            "¿Qué condiciones debe tener un recinto ferial para personas con discapacidad?", {})
    assert result["documentary"] is True and len(calls) == 1


# Fourth pass: the subject check applies only to weak concepts.

ART26 = "Artículo 26°.- El uso de motores o elementos de energía deberán ser previamente autorizados por la autoridad Municipal."
ART33 = ("Artículo 33°.- La autorización Municipal así como la credencial, son los únicos documentos oficiales que "
         "extenderá la Municipalidad a favor del comerciante informal, por lo que éste deberá exhibirlos en todo momento.")
RENOVACION = ("Bajo ningún supuesto procederá la solicitud de renovación de la autorización municipal cuando ésta se "
              "presente después del vencimiento de la autorización")


@pytest.mark.parametrize("question,quote", [
    ("¿Puedo usar un motor o generador eléctrico en mi puesto?", ART26),
    ("¿Qué documentos debo mostrar mientras estoy vendiendo?", ART33),  # mostrar / exhibirlos
    ("¿Debo renovar mi autorización con 15 o con 30 días de anticipación?", RENOVACION),
])
def test_specific_concepts_or_one_shared_subject_word_keep_correct_answers(question, quote):
    assert citation_relevant(question, quote, terms)
