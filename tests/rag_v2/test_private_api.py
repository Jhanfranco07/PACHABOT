"""Private API isolation tests; no provider construction or network calls."""

from fastapi.testclient import TestClient

from app.rag_v2.private_api import PrivateExperiment, create_private_app


TOKEN = "local-private-test-token-with-at-least-32-bytes"


class StubExperiment:
    def __init__(self):
        self.calls = []

    def list_cases(self):
        return [{"case_id": "CA02", "question": "Consulta sintética", "may_incur_cost": False}]

    def answer(self, case_id, *, acknowledge_cost=False):
        self.calls.append(case_id)
        return {"status": "abstained", "answer": "Sin evidencia suficiente", "references": [],
                "notice": "EXPERIMENTO", "cost_usd": "0"}


def test_private_api_disabled_and_unauthorized_never_constructs_service(monkeypatch):
    constructed = []
    app = create_private_app(lambda: constructed.append(StubExperiment()) or constructed[-1])
    client = TestClient(app)
    monkeypatch.delenv("RAG_V2_PRIVATE_API_ENABLED", raising=False)
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    assert client.post("/experimental/query", json={"case_id": "CA01"},
                       headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    assert client.post("/experimental/query", json={"case_id": "CA01"}).status_code == 401
    assert client.post("/experimental/query", json={"case_id": "CA99"}).status_code == 401
    assert client.post("/experimental/query", content=b"invalid-json").status_code == 401
    assert client.post("/experimental/query", json={"case_id": "CA01"},
                       headers={"Authorization": "Bearer wrong"}).status_code == 401
    assert constructed == []


def test_private_api_explicit_enablement_validation_and_kill_switch(monkeypatch):
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    service = StubExperiment()
    client = TestClient(create_private_app(lambda: service))
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/experimental/simulator").status_code == 200
    assert client.get("/experimental/cases").status_code == 401
    assert client.get("/experimental/cases", headers=auth).json()[0]["case_id"] == "CA02"
    assert client.post("/experimental/query", json={"case_id": "CA99"}, headers=auth).status_code == 422
    assert client.post("/experimental/query", json={"case_id": "CA01", "question": "inject"},
                       headers=auth).status_code == 422
    reply = client.post("/experimental/query", json={"case_id": "CA02"}, headers=auth)
    assert reply.status_code == 200 and reply.json()["status"] == "abstained"
    assert service.calls == ["CA02"]
    assert client.post("/experimental/disable", headers=auth).status_code == 200
    assert client.post("/experimental/query", json={"case_id": "CA01"}, headers=auth).status_code == 404
    assert service.calls == ["CA02"]


def test_private_api_rejects_nonlocal_client_and_production(monkeypatch):
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    app = create_private_app(lambda: StubExperiment())
    with TestClient(app, client=("203.0.113.9", 5511)) as remote:
        assert remote.post("/experimental/query", json={"case_id": "CA01"},
                           headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404
    monkeypatch.setenv("APP_ENV", "production")
    with TestClient(app) as local:
        assert local.post("/experimental/query", json={"case_id": "CA01"},
                          headers={"Authorization": f"Bearer {TOKEN}"}).status_code == 404


def test_fixed_nonconclusive_case_abstains_without_provider_and_cannot_repeat():
    service = object.__new__(PrivateExperiment)
    service.cases = {"CA02": {"conclusive": False}}
    service.seen = set()
    service.budget = type("BudgetStub", (), {"actual": 0, "halted": False})()
    service.graph = None
    answer = service.answer("CA02")
    assert answer["case_id"] == "CA02" and answer["status"] == "abstained"
    assert answer["reason"] == "controlled_case_non_conclusive"
    assert answer["trace"] == ["validate", "abstain"] and answer["references"] == []
    assert service.graph is None and service.seen == {"CA02"}
    import pytest
    with pytest.raises(ValueError):
        service.answer("CA02")


def test_conclusive_case_requires_explicit_cost_acknowledgment():
    service = object.__new__(PrivateExperiment)
    service.cases = {"CA04": {"conclusive": True}}
    service.seen = set()
    import pytest
    with pytest.raises(ValueError, match="cost acknowledgment"):
        service.answer("CA04")
    assert service.seen == set()


def test_halted_budget_rejects_conclusive_case_before_provider():
    service = object.__new__(PrivateExperiment)
    service.cases = {"CA04": {"conclusive": True}}
    service.seen = set()
    service.budget = type("BudgetStub", (), {"actual": 0, "halted": True})()
    service.graph = None
    import pytest
    with pytest.raises(ValueError, match="budget halted"):
        service.answer("CA04", acknowledge_cost=True)
    assert service.graph is None and service.seen == {"CA04"}


def test_tampered_plan_export_rejected_before_provider(tmp_path, monkeypatch):
    import shutil
    from app.config import BASE_DIR
    from app.rag_v2 import private_api
    source = BASE_DIR / private_api.PLAN_FILE.parent
    target = tmp_path / private_api.PLAN_FILE.parent
    target.parent.mkdir(parents=True)
    shutil.copytree(source, target)
    plan = target / "evaluation_plan.json"
    plan.write_bytes(plan.read_bytes() + b"tampered")
    monkeypatch.setattr(private_api, "BASE_DIR", tmp_path)
    import pytest
    with pytest.raises(ValueError, match="checksum mismatch"):
        PrivateExperiment()


def test_new_process_would_start_a_new_budget_without_provider_calls():
    import json
    from app.config import BASE_DIR
    from app.rag_v2.evaluation.budget import RunBudget
    from app.rag_v2.private_api import PLAN_FILE
    plan = json.loads((BASE_DIR / PLAN_FILE).read_text(encoding="utf-8"))
    first = RunBudget(plan, "0.10")
    first.reserve("embedding", 100)
    restarted = RunBudget(plan, "0.10")
    assert first.calls["embedding"] == 1
    assert restarted.calls == {"embedding": 0, "llm": 0}
    assert str(restarted.reserved) == "0"
