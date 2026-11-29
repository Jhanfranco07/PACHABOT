"""Synthetic demo cannot construct the paid experiment or accept real case IDs."""

from fastapi.testclient import TestClient

from app.rag_v2.private_demo import app


TOKEN = "local-demo-test-token-with-more-than-32-characters"


def _enabled(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_DEMO_MODE", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)


def test_demo_requires_explicit_switch_and_token(monkeypatch):
    _enabled(monkeypatch)
    client = TestClient(app)
    monkeypatch.delenv("RAG_V2_DEMO_MODE")
    assert client.get("/experimental/simulator").status_code == 404
    monkeypatch.setenv("RAG_V2_DEMO_MODE", "1")
    assert client.get("/experimental/cases").status_code == 401
    assert client.get("/experimental/cases", headers={"Authorization": "Bearer bad"}).status_code == 401
    assert client.get("/experimental/simulator").status_code == 200


def test_demo_answers_references_abstention_and_rejects_real_case(monkeypatch):
    _enabled(monkeypatch)
    client = TestClient(app)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    cases = client.get("/experimental/cases", headers=auth).json()
    assert len(cases) == 3 and all(case["simulated"] and not case["may_incur_cost"] for case in cases)
    for case_id in ("DEMO01", "DEMO02"):
        result = client.post("/experimental/query", headers=auth, json={"case_id": case_id}).json()
        assert result["simulated"] and result["cost_usd"] == "0"
        assert result["status"] == "answered" and result["references"]
        assert "SINTÉTICO" in result["references"][0]["title"]
    abstention = client.post("/experimental/query", headers=auth, json={"case_id": "DEMO03"}).json()
    assert abstention["status"] == "abstained" and abstention["references"] == []
    assert client.post("/experimental/query", headers=auth, json={"case_id": "CA04"}).status_code == 422
    assert client.post("/experimental/query", headers=auth,
                       json={"case_id": "DEMO01", "acknowledge_cost": True}).status_code == 422
