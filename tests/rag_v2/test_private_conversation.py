"""Free social turns and bounded follow-ups cannot fabricate legal evidence."""

from decimal import Decimal
import json

import pytest

from app.config import BASE_DIR
from app.rag_v2.private_api import PLAN_FILE, PrivateFreeChat
from app.rag_v2.private_conversation import is_simplification_request, local_reply, resolve_followup


@pytest.fixture
def chat(tmp_path, monkeypatch):
    import app.rag_v2.private_api as api
    monkeypatch.setattr(api, "BASE_DIR", tmp_path)
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    (tmp_path / ".venv").mkdir()
    service = object.__new__(PrivateFreeChat)
    service.plan = json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))
    service.question_count = 0
    service.max_questions = 8
    service.budget = type("Budget", (), {"actual": Decimal("0"), "reserved": Decimal("0"),
                                          "halted": False})()
    questions = []
    class Graph:
        def invoke(self, question):
            questions.append(question)
            return {"status": "answered", "answer": "La autorización tiene condiciones municipales.",
                    "errors": [], "trace": ["validate", "retrieve", "evaluate", "generate"],
                    "citations": [{"source_id": "S1", "quote": "cita literal verificable de prueba"}],
                    "validated_context": '[{"source_id":"S1","content":"cita literal verificable de prueba"}]',
                    "references": [{"source_id": "S1", "title": "Ordenanza mock",
                                    "article_label": "21", "section_title": "Autorización"}]}
    service._graph = lambda: Graph()
    return service, questions


@pytest.mark.parametrize("text", ["hola", "¿qué tal?", "buenos días", "gracias", "adiós", "¿qué puedes hacer?", "tengo otra consulta"])
def test_social_messages_are_local_free_and_source_free(chat, text):
    service, questions = chat
    result = service.answer(text)
    assert result["reason"] == "local_conversation" and result["references"] == []
    assert result["question_cost_usd"] == "0" and result["documentary"] is False
    assert questions == [] and service.question_count == 0


@pytest.mark.parametrize("text", ["hola, ¿cómo renuevo mi autorización?",
                                     "gracias, ¿cuánto cuesta la renovación?",
                                     "¿Qué requisitos necesito?", "¿Hay sanciones?"])
def test_combined_and_documentary_questions_still_use_graph(chat, text):
    service, questions = chat
    result = service.answer(text)
    assert result["documentary"] is True and result["references"][0]["article_label"] == "21"
    assert result["answer"].startswith("La autorización")
    assert "[S1]" not in result["answer"] and result["notice"]
    assert result["citations"][0]["quote"] == "cita literal verificable de prueba"
    assert questions == [text] and service.question_count == 1


def test_followup_uses_previous_user_question_only_and_missing_context_clarifies(chat):
    service, questions = chat
    missing = service.answer("¿Y cuánto cuesta?")
    assert missing["status"] == "clarification" and missing["references"] == []
    assert not questions
    followup = service.answer("¿Y cuánto cuesta?", previous_document_question="¿Cómo renuevo mi autorización?")
    assert followup["documentary"] and followup["context_applied"]
    assert "¿Cómo renuevo mi autorización?" in questions[0]
    assert "Pregunta actual para responder" in questions[0]
    assert "cita literal" in followup["citations"][0]["quote"]
    assert service.question_count == 1


def test_ambiguous_followup_does_not_truncate_previous_question_or_invent_rule():
    resolved, applied = resolve_followup("¿Y el plazo?", "x" * 500, 512)
    assert resolved is None and applied
    assert local_reply("gracias, ¿cuánto cuesta la renovación?") is None
    assert not is_simplification_request("No entendí, ¿cuánto cuesta la renovación?")
    for short in ("¿Cuánto cuesta?", "¿Cómo se solicita?", "¿Dónde puedo tramitarlo?"):
        assert resolve_followup(short, None, 2048)[0] is None
        assert "¿Qué es comercio ambulatorio?" in resolve_followup(short, "¿Qué es comercio ambulatorio?", 2048)[0]


@pytest.mark.parametrize("question", ["Explícame con tus palabras qué es comercio ambulatorio",
                                      "Explícame qué significa comercio ambulatorio"])
def test_explicit_new_definition_request_uses_document_graph(chat, question):
    service, questions = chat
    result = service.answer(question)
    assert result["documentary"] and questions == [question]


def test_documentary_insufficient_evidence_preserves_abstention(chat):
    service, _ = chat
    class NoEvidenceGraph:
        def invoke(self, question):
            return {"status": "abstained", "answer": "No dispongo de evidencia documental suficiente.",
                    "errors": ["insufficient_evidence"], "trace": ["validate", "abstain"],
                    "references": []}
    service._graph = lambda: NoEvidenceGraph()
    result = service.answer("¿Cuál es la sanción aplicable?")
    assert result["status"] == "abstained" and result["references"] == []
    assert result["reason"] == "insufficient_evidence" and result["documentary"]


def test_abstention_log_keeps_selected_article_metadata_without_source_text(chat, tmp_path):
    service, _ = chat
    from types import SimpleNamespace
    hit = SimpleNamespace(source_chunk_id="candidate-31", document_number="Ordenanza de prueba",
                          article_label="31", section_title="Trámites", similarity=0.49)
    class NoEvidenceGraph:
        def invoke(self, question):
            return {"status": "abstained", "answer": "No dispongo de evidencia documental suficiente.",
                    "errors": ["insufficient_evidence"], "trace": ["retrieve", "evaluate", "generate", "abstain"],
                    "references": [], "evidence": [hit], "context": "[]"}
    service._graph = lambda: NoEvidenceGraph()
    service.answer("¿Cómo tramitar la autorización?")
    record = json.loads((tmp_path / "data/runtime/rag_v2/rag_v2_real_queries.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["diagnostic"]["selected_evidence"] == [{"candidate_id": "candidate-31",
        "document": "Ordenanza de prueba", "article": "31", "section": "Trámites", "similarity": 0.49}]
    assert "No dispongo" not in json.dumps(record, ensure_ascii=False)


def test_generation_failure_is_a_technical_error_with_sanitized_local_trace(chat, tmp_path):
    service, _ = chat
    class FailedGraph:
        def invoke(self, question):
            return {"status": "abstained", "answer": "No dispongo de evidencia documental suficiente.",
                    "errors": ["generation_failed"], "trace": ["validate", "embed", "retrieve", "evaluate", "generate", "abstain"],
                    "retrieval_status": "ok", "references": [], "retrieved_chunks": [], "evidence": [],
                    "calls": {"embedding": 1, "retrieval": 1, "llm": 1}, "context": "[]"}
    service._graph = lambda: FailedGraph()
    question = "¿Qué es comercio ambulatorio?"
    result = service.answer(question)
    assert result["status"] == "error" and "problema técnico" in result["answer"]
    record = json.loads((tmp_path / "data/runtime/rag_v2/rag_v2_real_queries.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert record["request_id"] == result["request_id"]
    assert record["diagnostic"]["errors"] == ["generation_failed"]
    assert record["diagnostic"]["retrieval_status"] == "ok"
    assert question not in json.dumps(record, ensure_ascii=False)


def test_twelve_consecutive_turns_keep_context_and_do_not_use_eight_question_limit(chat):
    service, questions = chat
    first = "¿Cuáles son los requisitos para vender en la vía pública?"
    followup = "¿Y cómo renuevo esa autorización?"
    turns = ["Hola", "¿Qué tal?", "¿Qué puedes hacer?", "Gracias", first, followup,
             "Muchas gracias", "Tengo otra consulta", "¿Qué zonas están permitidas?",
             "¿Qué requisitos existen?", "¿Hay costos?", "Adiós"]
    previous = None
    for turn in turns:
        result = service.answer(turn, previous_document_question=previous)
        if result["documentary"] and not result["context_applied"]:
            previous = turn
    assert len(questions) == 5
    assert first in questions[1]
    assert service.question_count == 5


@pytest.mark.parametrize("message", ["Pero explícame con tus palabras qué es", "No entendí, explícalo más fácil", "Dame un ejemplo", "Explícamelo más fácil"])
def test_explanation_followup_reuses_validated_evidence_without_retrieval(chat, message):
    service, questions = chat
    missing = service.answer(message)
    assert missing["status"] == "clarification" and questions == []
    class ReuseGraph:
        def invoke(self, *_args):
            pytest.fail("A simplification must not retrieve again")
        def generate_from_context(self, instruction, topic, context, references):
            assert instruction == message and topic == "¿Qué es comercio ambulatorio?"
            assert "venta de productos" in context and references[0]["source_id"] == "S1"
            return {"status": "answered", "answer": "Es vender productos en la vía pública.",
                    "citations": [{"source_id": "S1", "quote": "El comercio ambulatorio es la venta de productos en la vía pública."}],
                    "validated_context": context, "references": references, "errors": [],
                    "trace": ["validate", "reuse_validated_evidence", "generate"]}
    service._graph = lambda: ReuseGraph()
    evidence = {"context": '[{"source_id":"S1","content":"El comercio ambulatorio es la venta de productos en la vía pública."}]',
                "references": [{"source_id": "S1", "title": "Ordenanza mock", "article_label": "1", "section_title": "Definiciones"}]}
    result = service.answer(message, previous_document_question="¿Qué es comercio ambulatorio?",
                            previous_evidence=evidence)
    assert result["answer"] == "Es vender productos en la vía pública."
    assert result["context_applied"] and result["citations"] and service.question_count == 1
