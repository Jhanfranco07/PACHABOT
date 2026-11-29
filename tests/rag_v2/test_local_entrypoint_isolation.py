"""Citizen entry points stay on the legacy service in local tests."""

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app, container
from app.models.domain import QueryIntent
from scripts.run_rag_v2_local_suites import HISTORICAL, PORTABLE, HISTORICAL_NODES, suite_args


def test_public_routes_do_not_expose_experimental_documents(monkeypatch):
    assert container.settings.rag_engine == "legacy"
    paths = {route.path for route in app.routes}
    assert not any("rag_v2" in path or "experimental" in path for path in paths)
    observed = []

    def legacy_answer(message):
        observed.append((message.channel, message.text))
        return SimpleNamespace(answer="Respuesta legacy de prueba", sources=[], intent=QueryIntent.GENERAL,
                               in_domain=True, confidence=1.0, used_llm=False, response_origin="rule",
                               evidence=[], evidence_warning="", confidence_level="high")

    monkeypatch.setattr(container.assistant_service, "answer_chat_message", legacy_answer)
    client = TestClient(app)
    assert client.get("/health").status_code == 200
    assert client.get("/simulator").status_code == 200
    answer = client.post("/chat", json={"channel": "api", "text": "Hola"})
    assert answer.status_code == 200
    assert answer.json()["answer"] == "Respuesta legacy de prueba"
    assert observed == [("api", "Hola")]


def test_suite_inventory_is_explicit_and_disjoint():
    assert not set(PORTABLE) & set(HISTORICAL)
    portable = suite_args("portable")
    historical = suite_args("historical")
    assert all(f"--deselect={node}" in portable and node in historical for node in HISTORICAL_NODES)
