"""The private web simulator uses the same authorized backend, never citizen routes."""

from fastapi.testclient import TestClient

from app.main import app as citizen_app
from app.rag_v2.private_api import create_private_app


TOKEN = "local-private-test-token-with-at-least-32-bytes"


class MockExperiment:
    def list_cases(self):
        return [{"case_id": "CA02", "question": "Pregunta sintética sin evidencia",
                 "may_incur_cost": False}]

    def answer(self, case_id, *, acknowledge_cost=False):
        assert case_id == "CA02" and not acknowledge_cost
        return {"case_id": case_id, "status": "abstained", "reason": "controlled_case_non_conclusive",
                "trace": ["validate", "abstain"], "answer": "Sin evidencia suficiente",
                "references": [], "cost_usd": "0", "notice": "EXPERIMENTO"}


def test_simulator_to_private_backend_with_mock_and_no_citizen_route(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    client = TestClient(create_private_app(lambda: MockExperiment()))
    page = client.get("/experimental/simulator")
    assert page.status_code == 200
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "Simulador privado RAG v2" in page.text
    assert 'id="access-form" action="/experimental/cases" method="post"' in page.text
    assert 'id="token" type="password"' in page.text
    script = client.get("/experimental/assets/private_simulator.js")
    assert script.status_code == 200
    assert 'api("/experimental/query"' in script.text
    assert 'byId("answer").textContent' in script.text
    assert client.get("/experimental/cases").status_code == 401
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/experimental/cases", headers=auth).json()[0]["case_id"] == "CA02"
    result = client.post("/experimental/query", json={"case_id": "CA02"}, headers=auth)
    assert result.status_code == 200
    assert result.json()["status"] == "abstained" and result.json()["cost_usd"] == "0"
    assert TestClient(citizen_app).get("/experimental/simulator").status_code == 404


def test_simulator_shell_is_closed_when_private_api_disabled(monkeypatch):
    monkeypatch.delenv("RAG_V2_PRIVATE_API_ENABLED", raising=False)
    client = TestClient(create_private_app(lambda: MockExperiment()))
    assert client.get("/experimental/simulator").status_code == 404
    assert client.get("/experimental/assets/private_simulator.js").status_code == 404


def test_simulator_shell_is_closed_outside_development(monkeypatch):
    monkeypatch.setenv("APP_ENV", "production")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    client = TestClient(create_private_app(lambda: MockExperiment()))
    assert client.get("/experimental/simulator").status_code == 404
    assert client.get("/experimental/cases", headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404
