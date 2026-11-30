"""Offline multi-turn scripts: real routing, real session memory, scripted model and graph.

No provider call: the interpreter model is patched, the documentary graph is a
recording fake. These scripts pin conversational behavior, not answer quality.
"""

from decimal import Decimal
import json
from types import SimpleNamespace
from unittest.mock import patch

import pytest

import app.rag_v2.private_api as api
import app.rag_v2.private_hybrid as hybrid
from app.config import BASE_DIR
from app.rag_v2.evaluation.budget import BudgetExceeded
from app.rag_v2.private_api import PLAN_FILE, PrivateFreeChat
from app.rag_v2.private_hybrid import apply_turn


class ScriptedGraph:
    """Answers or abstains per call; records the exact retrieval questions."""

    def __init__(self, outcomes):
        self.outcomes = list(outcomes)
        self.questions, self.reused = [], []

    def invoke(self, question):
        self.questions.append(question)
        status = self.outcomes.pop(0) if self.outcomes else "answered"
        if status == "abstained":
            return {"status": "abstained", "answer": "No dispongo de evidencia documental suficiente.",
                    "errors": ["insufficient_evidence"], "trace": ["validate", "abstain"], "references": []}
        content = json.dumps([{"source_id": "S1", "content": f"Evidencia literal para: {question}"}],
                             ensure_ascii=False)
        return {"status": "answered", "answer": "Respuesta documental validada.", "errors": [],
                "trace": ["validate", "embed", "retrieve", "evaluate", "generate"],
                "citations": [{"source_id": "S1", "quote": f"Evidencia literal para: {question}"}],
                "validated_context": content,
                "references": [{"source_id": "S1", "title": "Ordenanza mock", "article_label": "1",
                                "section_title": "Mock"}]}

    def generate_from_context(self, instruction, topic, context, references):
        self.reused.append((instruction, topic))
        return {"status": "answered", "answer": "Explicación sencilla validada.", "errors": [],
                "citations": [], "validated_context": context, "references": references,
                "trace": ["validate", "reuse_validated_evidence", "generate"]}


@pytest.fixture
def conversation(tmp_path, monkeypatch):
    monkeypatch.setattr(api, "BASE_DIR", tmp_path)
    monkeypatch.setattr(hybrid, "BASE_DIR", tmp_path)
    monkeypatch.setattr(api, "RUNTIME_ROOT", tmp_path)
    (tmp_path / ".venv").mkdir()

    def build(model_outputs, graph_outcomes=()):
        chat = object.__new__(PrivateFreeChat)
        chat.plan = json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))
        chat.question_count = 0
        chat.budget = SimpleNamespace(actual=Decimal("0"), reserved=Decimal("0"), halted=False)
        graph = ScriptedGraph(graph_outcomes)
        chat._graph = lambda: graph
        outputs = iter(model_outputs)

        def model(**_kwargs):
            value = next(outputs)
            if isinstance(value, Exception):
                raise value
            return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(
                content=value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)))])

        session = {}

        def turn(text):
            result = chat.respond(text, session)
            apply_turn(session, text, result)
            return result
        return chat, graph, session, turn, model
    return build


def run(build, model_outputs, texts, graph_outcomes=()):
    chat, graph, session, turn, model = build(model_outputs, graph_outcomes)
    with patch("app.rag_v2.private_hybrid.OpenAI"), patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.side_effect = model
        results = [turn(text) for text in texts]
    return results, graph, session


def documentary(query=""):
    return {"route": "municipal_documentary", "answer": "", "retrieval_query": query}


def test_cost_followup_is_a_cost_question_not_a_simplification(conversation):
    results, graph, _ = run(conversation, [
        documentary("¿Cuáles son los requisitos para vender en la vía pública?"),
        {"route": "follow_up", "answer": ""}],
        ["¿Cuáles son los requisitos para vender en la vía pública?", "¿Y cuánto cuesta?"])
    assert graph.reused == []
    assert len(graph.questions) == 2
    assert "cuánto cuesta" in graph.questions[1].lower()
    assert "requisitos para vender" in graph.questions[1]
    assert results[1]["documentary"] is True


def test_three_topic_chain_resolves_against_the_latest_topic(conversation):
    results, graph, session = run(conversation, [
        documentary("¿Necesito permiso para vender en la calle?"),
        documentary("¿Cómo renuevo el permiso para vender en la calle?"),
        documentary("")],  # Worst case: the model gives no standalone query.
        ["¿Necesito permiso para vender en la calle?", "¿Y para renovarlo?", "¿Cuánto demora eso?"])
    assert graph.questions[1] == "¿Cómo renuevo el permiso para vender en la calle?"
    assert "renuevo" in graph.questions[2] and "Cuánto demora" in graph.questions[2]
    assert session["last_document_question"] == "¿Cómo renuevo el permiso para vender en la calle?"


def test_standalone_query_from_model_is_not_reinterpreted(conversation):
    query = "¿Qué hago con eso de la autorización para vender en la vía pública?"
    results, graph, _ = run(conversation, [documentary("¿Qué es comercio ambulatorio?"), documentary(query)],
                            ["¿Qué es comercio ambulatorio?", "¿Y qué hago con eso?"])
    assert graph.questions[1] == query  # No second anaphora wrapper around the model query.
    assert "Pregunta actual para responder" not in graph.questions[1]


def test_municipal_question_without_legal_keywords_goes_to_documents(conversation):
    general = {"route": "general_knowledge",
               "answer": "Para vender en una feria debes cumplir requisitos de la municipalidad."}
    results, graph, _ = run(conversation, [general], ["Quiero vender postres en una feria del distrito"])
    assert results[0]["status"] != "clarification"
    assert graph.questions == ["Quiero vender postres en una feria del distrito"]


def test_model_clarification_for_complete_municipal_question_is_overridden(conversation):
    results, graph, _ = run(conversation, [{"route": "clarification", "answer": ""}],
                            ["Quiero poner un puesto de jugos en el mercado del distrito"])
    assert results[0]["status"] != "clarification" and len(graph.questions) == 1


def test_invalid_route_enum_falls_back_safely(conversation):
    invalid = {"route": "documentos", "answer": ""}
    results, graph, _ = run(conversation, [invalid, invalid],
                            ["Quiero poner un puesto de jugos en el mercado de Pachacámac",
                             "Cuéntame algo interesante sobre historia universal"])
    assert results[0]["documentary"] is True and len(graph.questions) == 1
    assert results[1]["status"] == "error" and results[1]["reason"] == "general_format_invalid"


def test_extra_keys_from_model_do_not_break_the_turn(conversation):
    output = {"route": "general_knowledge", "answer": "Un emprendimiento es una actividad económica propia.",
              "retrieval_query": "", "confidence": "alta"}
    results, graph, _ = run(conversation, [output], ["¿Qué es un emprendimiento?"])
    assert results[0]["status"] == "answered" and results[0]["intent"] == "general_knowledge"
    assert graph.questions == []


def test_interpreter_timeout_returns_a_technical_message_without_retrieval(conversation):
    results, graph, _ = run(conversation, [TimeoutError("provider timeout")],
                            ["¿Cuáles son los requisitos para vender en la vía pública?"])
    assert results[0]["status"] == "error" and results[0]["reason"] == "interpreter_unavailable"
    assert "intenta de nuevo" in results[0]["answer"].lower()
    assert graph.questions == []


def test_interpreter_failure_logs_error_type_without_message(conversation, tmp_path):
    run(conversation, [TimeoutError("secret prompt text")], ["¿Cuáles son los requisitos para vender en la vía pública?"])
    rows = [json.loads(line) for line in
            (tmp_path / "data/runtime/rag_v2/rag_v2_hybrid_queries.jsonl").read_text(encoding="utf-8").splitlines()]
    assert rows[-1]["interpreter_error"] == {"type": "TimeoutError", "status_code": None, "code": None}
    assert "secret prompt text" not in json.dumps(rows)


def test_budget_exhaustion_still_propagates(conversation):
    with pytest.raises(BudgetExceeded):
        run(conversation, [BudgetExceeded("cap")], ["¿Cuáles son los requisitos para vender?"])


def test_interpreter_client_has_timeout_and_is_reused(conversation):
    chat, graph, session, turn, model = conversation([
        {"route": "general_knowledge", "answer": "Es una actividad económica."},
        {"route": "general_knowledge", "answer": "Es un plan de trabajo."}])
    with patch("app.rag_v2.private_hybrid.OpenAI") as client, patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.side_effect = model
        turn("¿Qué es un emprendimiento?")
        turn("¿Qué es un proyecto?")
    client.assert_called_once()
    assert 0 < client.call_args.kwargs["timeout"] <= 30
    assert client.call_args.kwargs["max_retries"] == 0


def test_abstained_new_topic_drops_stale_evidence(conversation):
    results, graph, session = run(conversation, [
        documentary("¿Qué es comercio ambulatorio?"),
        documentary("¿Qué sanción hay por vender sin autorización?"),
        {"route": "follow_up", "answer": ""}],
        ["¿Qué es comercio ambulatorio?", "¿Qué sanción hay por vender sin autorización?",
         "Explícamelo más fácil"], graph_outcomes=["answered", "abstained"])
    assert graph.reused == []  # Never simplify the older, unrelated answer.
    assert results[2]["status"] == "clarification"
    assert session["last_document_question"] == "¿Qué sanción hay por vender sin autorización?"


def test_simplification_reuses_evidence_of_its_own_question(conversation):
    results, graph, session = run(conversation, [
        documentary("¿Qué es comercio ambulatorio?"), {"route": "follow_up", "answer": ""}],
        ["¿Qué es comercio ambulatorio?", "Explícamelo más fácil"])
    assert graph.reused == [("Explícamelo más fácil", "¿Qué es comercio ambulatorio?")]
    assert len(graph.questions) == 1
    assert session["last_document_evidence"]["question"] == "¿Qué es comercio ambulatorio?"


def test_active_topic_is_the_documentary_topic_not_the_intent(conversation):
    results, graph, session = run(conversation, [
        documentary("¿Cómo renuevo mi autorización de comercio ambulatorio?"),
        {"route": "general_knowledge", "answer": "Un emprendimiento es una actividad económica propia."}],
        ["¿Cómo renuevo mi autorización?", "¿Qué es un emprendimiento?"])
    assert session["active_topic"] == "¿Cómo renuevo mi autorización de comercio ambulatorio?"


def test_interpreter_prompt_carries_the_previous_documentary_topic(conversation):
    chat, graph, session, turn, model = conversation([
        documentary("¿Cómo renuevo mi autorización de comercio ambulatorio?"),
        documentary("¿Cuánto demora la renovación de la autorización de comercio ambulatorio?")])
    seen = []
    def recording(**kwargs):
        seen.append(kwargs["messages"][1]["content"])
        return model(**kwargs)
    with patch("app.rag_v2.private_hybrid.OpenAI"), patch(
            "app.rag_v2.private_hybrid.GuardedChatResource") as guard:
        guard.return_value.create.side_effect = recording
        turn("¿Cómo renuevo mi autorización?")
        turn("¿Y cuánto demora?")
    assert "¿Cómo renuevo mi autorización de comercio ambulatorio?" in seen[1]
    assert "municipal_documentary" not in seen[1].split("Historial")[0]
