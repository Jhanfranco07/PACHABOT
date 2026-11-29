"""Original web view and free-text private adapter stay separate from citizen chat."""

from fastapi.testclient import TestClient

from app.main import app as citizen_app
from app.rag_v2.private_demo import app as demo_app
from scripts.serve_rag_v2_private_chat import app as real_app
from app.rag_v2.private_api import FreeQuestionGraph, create_private_app
from app.rag_v2.orchestration.contracts import GraphLimits


TOKEN = "local-original-test-token-with-at-least-32-characters"


def test_original_simulator_private_free_text_and_history_contract(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_DEMO_MODE", "1")
    monkeypatch.delenv("RAG_V2_PRIVATE_API_TOKEN", raising=False)
    client = TestClient(demo_app)
    page = client.get("/experimental/original")
    assert page.status_code == 200
    assert '<meta name="pachabot-private" content="1">' in page.text
    assert '<meta name="pachabot-demo" content="1">' in page.text
    for feature in ("messages", "message-input", "chat-form", "suggestions", "config-status", "reset"):
        assert feature in page.text
    assert '"/experimental/free-chat"' in page.text
    assert 'id="legal-notice" hidden' in page.text
    assert '[data.answer, data.notice' not in page.text
    assert client.get("/experimental/private-config").json()["mode"] == "synthetic_demo"
    for question in ("¿Qué documento necesito?", "Tengo otra pregunta libre"):
        result = client.post("/experimental/free-chat", json={"text": question})
        assert result.status_code == 200 and result.json()["simulated"]
        assert result.json()["references"] and result.json()["cost_usd"] == "0"
    abstention = client.post("/experimental/free-chat",
                             json={"text": "No hay evidencia suficiente"}).json()
    assert abstention["status"] == "abstained" and abstention["references"] == []
    assert client.post("/experimental/free-chat",
                       json={"text": "x", "model": "override"}).status_code == 422
    assert client.post("/experimental/free-chat", json={"text": "x", "mode": "real"}).status_code == 422
    assert TestClient(citizen_app).get("/simulator").text.count('<meta name="pachabot-private" content="0">') == 1
    assert TestClient(citizen_app).get("/experimental/free-chat").status_code == 404


def test_real_private_chat_closed_by_default(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_TOKEN", TOKEN)
    monkeypatch.delenv("RAG_V2_REAL_CHAT_ENABLED", raising=False)
    client = TestClient(real_app)
    auth = {"Authorization": f"Bearer {TOKEN}"}
    assert client.get("/experimental/original").status_code == 404
    assert client.post("/experimental/free-chat", headers=auth, json={"text": "Pregunta"}).status_code == 404
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    assert client.get("/experimental/private-config").status_code == 401
    assert client.get("/experimental/original").status_code == 200
    assert client.get("/experimental/private-config").json()["mode"] == "private_real"
    assert client.post("/experimental/free-chat", json={"text": "Pregunta"}).status_code == 403


def test_demo_never_calls_paid_services_and_rejects_remote_client(monkeypatch):
    _demo_env = {"APP_ENV": "development", "RAG_ENGINE": "legacy",
                 "RAG_V2_PRIVATE_API_ENABLED": "1", "RAG_V2_DEMO_MODE": "1"}
    for key, value in _demo_env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.delenv("RAG_V2_PRIVATE_API_TOKEN", raising=False)
    import app.rag_v2.private_api as api_module
    def forbidden(*args, **kwargs):
        raise AssertionError("Paid or database service constructed")
    monkeypatch.setattr(api_module, "create_embeddings", forbidden)
    monkeypatch.setattr(api_module, "create_answer_generator", forbidden)
    monkeypatch.setattr(api_module, "free_preflight", forbidden)
    client = TestClient(demo_app)
    for question in ("Consulta libre", "sin evidencia", "CA04"):
        response = client.post("/experimental/free-chat", json={"text": question})
        assert response.status_code == 200 and response.json()["simulated"]
        assert response.json()["cost_usd"] == "0"
    remote = TestClient(demo_app, client=("203.0.113.10", 12345))
    assert remote.get("/experimental/original").status_code == 404
    assert remote.post("/experimental/free-chat", json={"text": "hola"}).status_code == 404


def test_real_browser_session_activation_and_deactivation_with_mock(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    class Budget:
        def report(self):
            return {"halted": False, "limit_usd": "0.10", "reserved_upper_bound_usd": "0.01",
                    "reported_usage_cost_usd": "0.001"}
    class Chat:
        budget = Budget()
        question_count = 0
        max_questions = 8
        def answer(self, text, *, previous_document_question=None, previous_evidence=None):
            self.question_count += 1
            return {"status": "answered", "answer": "Respuesta mock", "references": [{"title": "Fuente mock"}],
                    "simulated": False, "documentary": True, "context_applied": False, "cost_usd": "0.001"}
    client = TestClient(create_private_app(chat_factory=Chat, real_chat=True))
    assert client.post("/experimental/real/activate", json={"confirm_cost": True}).status_code == 401
    page = client.get("/experimental/original")
    assert page.status_code == 200 and "httponly" in page.headers["set-cookie"].lower()
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    assert client.post("/experimental/real/activate", json={"confirm_cost": True}).status_code == 403
    assert client.post("/experimental/real/activate", headers=headers,
                       json={"confirm_cost": False}).status_code == 422
    assert client.post("/experimental/free-chat", headers=headers, json={"text": "Pregunta libre"}).status_code == 409
    assert client.post("/experimental/real/activate", headers=headers,
                       json={"confirm_cost": True}).status_code == 200
    result = client.post("/experimental/free-chat", headers=headers, json={"text": "Pregunta libre"})
    assert result.status_code == 200 and result.json()["references"]
    assert client.get("/experimental/real/status").json()["questions_used"] == 1
    assert client.post("/experimental/real/deactivate", headers=headers).status_code == 200
    assert client.post("/experimental/free-chat", headers=headers, json={"text": "Otra"}).status_code == 409
    graph = object.__new__(FreeQuestionGraph)
    graph.limits = GraphLimits()
    assert graph._validate({"question": "Pregunta libre"})["errors"] == []


def test_private_browser_accepts_ten_documentary_turns_without_eight_question_gate(monkeypatch):
    for key, value in {"APP_ENV": "development", "RAG_ENGINE": "legacy",
                       "RAG_V2_PRIVATE_API_ENABLED": "1", "RAG_V2_REAL_CHAT_ENABLED": "1"}.items():
        monkeypatch.setenv(key, value)
    class Budget:
        actual = 0
        def report(self):
            return {"halted": False, "limit_usd": "0.10", "reserved_upper_bound_usd": "0.01",
                    "reported_usage_cost_usd": "0"}
    class Chat:
        def __init__(self):
            self.budget = Budget()
            self.question_count = 0
        def answer(self, text, *, previous_document_question=None, previous_evidence=None):
            self.question_count += 1
            return {"status": "answered", "answer": "Respuesta mock", "references": [],
                    "documentary": True, "context_applied": False, "cost_usd": "0"}
    client = TestClient(create_private_app(chat_factory=Chat, real_chat=True))
    client.get("/experimental/original")
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    assert client.post("/experimental/real/activate", headers=headers, json={"confirm_cost": True}).status_code == 200
    for number in range(12):
        assert client.post("/experimental/free-chat", headers=headers,
                           json={"text": f"Consulta documental {number}"}).status_code == 200
    status = client.get("/experimental/real/status").json()
    assert status["questions_used"] == 12 and "question_limit" not in status
    assert client.post("/experimental/real/deactivate", headers=headers).status_code == 200
    assert client.post("/experimental/free-chat", headers=headers,
                       json={"text": "Consulta adicional"}).status_code == 409


def test_real_private_activation_rejects_exhausted_budget_and_production(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    class Exhausted:
        question_count = 0
        max_questions = 8
        budget = type("Budget", (), {"report": lambda self: {
            "halted": True, "limit_usd": "0.10", "reserved_upper_bound_usd": "0.10"}})()
    client = TestClient(create_private_app(chat_factory=Exhausted, real_chat=True))
    assert client.get("/experimental/original").status_code == 200
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    assert client.post("/experimental/real/activate", headers=headers,
                       json={"confirm_cost": True}).status_code == 503
    monkeypatch.setenv("APP_ENV", "production")
    assert client.get("/experimental/original").status_code == 404


def test_real_private_backend_sanitizes_provider_and_database_failures(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    for failure in ("provider secret in exception", "database secret in exception"):
        class Chat:
            question_count = 0
            max_questions = 8
            budget = type("Budget", (), {"report": lambda self: {
                "halted": False, "limit_usd": "0.10", "reserved_upper_bound_usd": "0"}})()
            def answer(self, text, *, previous_document_question=None, previous_evidence=None):
                raise RuntimeError(failure)
        client = TestClient(create_private_app(chat_factory=Chat, real_chat=True))
        assert client.get("/experimental/original").status_code == 200
        headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
        assert client.post("/experimental/real/activate", headers=headers,
                           json={"confirm_cost": True}).status_code == 200
        response = client.post("/experimental/free-chat", headers=headers, json={"text": "Pregunta"})
        assert response.status_code == 503 and failure not in response.text


def test_private_session_carries_document_question_without_injecting_answer(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    seen = []
    class Chat:
        question_count = 0
        max_questions = 8
        budget = type("Budget", (), {"report": lambda self: {
            "halted": False, "limit_usd": "0.10", "reserved_upper_bound_usd": "0"}})()
        def answer(self, text, *, previous_document_question=None, previous_evidence=None):
            seen.append((text, previous_document_question))
            is_local = text == "hola"
            return {"status": "answered", "answer": "Respuesta mock", "references": [],
                    "documentary": not is_local, "context_applied": text.startswith("¿Y"),
                    "_validated_context": None if is_local else '[{"source_id":"S1","content":"mock"}]',
                    "_validated_references": []}
    client = TestClient(create_private_app(chat_factory=Chat, real_chat=True))
    client.get("/experimental/original")
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    assert client.post("/experimental/real/activate", headers=headers,
                       json={"confirm_cost": True}).status_code == 200
    for question in ("¿Cómo renuevo mi autorización?", "hola", "¿Y cuánto cuesta?"):
        assert client.post("/experimental/free-chat", headers=headers,
                           json={"text": question}).status_code == 200
    assert seen == [("¿Cómo renuevo mi autorización?", None),
                    ("hola", "¿Cómo renuevo mi autorización?"),
                    ("¿Y cuánto cuesta?", "¿Cómo renuevo mi autorización?")]
    assert client.post("/experimental/real/reset", headers=headers).json()["context_reset"]
    assert client.post("/experimental/free-chat", headers=headers,
                       json={"text": "¿Otra consulta?"}).status_code == 200
    assert seen[-1] == ("¿Otra consulta?", None)


def test_session_keeps_only_validated_evidence_for_explanation_and_reset(monkeypatch):
    for key, value in {"APP_ENV": "development", "RAG_ENGINE": "legacy",
                       "RAG_V2_PRIVATE_API_ENABLED": "1", "RAG_V2_REAL_CHAT_ENABLED": "1"}.items():
        monkeypatch.setenv(key, value)
    seen = []
    class Chat:
        question_count = 0
        budget = type("Budget", (), {"report": lambda self: {
            "halted": False, "limit_usd": "0.10", "reserved_upper_bound_usd": "0"}})()
        def answer(self, text, *, previous_document_question=None, previous_evidence=None):
            seen.append((text, previous_document_question, previous_evidence))
            self.question_count += 1
            return {"status": "answered", "answer": "Explicación mock", "documentary": True,
                    "context_applied": previous_evidence is not None,
                    "references": [{"source_id": "S1", "title": "Documento mock"}],
                    "citations": [{"source_id": "S1", "quote": "Pasaje literal de prueba suficientemente largo."}],
                    "_validated_context": '[{"source_id":"S1","content":"Pasaje literal de prueba suficientemente largo."}]',
                    "_validated_references": [{"source_id": "S1", "title": "Documento mock"}]}
    client = TestClient(create_private_app(chat_factory=Chat, real_chat=True))
    client.get("/experimental/original")
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    client.post("/experimental/real/activate", headers=headers, json={"confirm_cost": True})
    first = client.post("/experimental/free-chat", headers=headers, json={"text": "¿Qué es comercio ambulatorio?"})
    assert first.status_code == 200 and "_validated_context" not in first.json()
    second = client.post("/experimental/free-chat", headers=headers, json={"text": "Explícame con tus palabras"})
    assert second.status_code == 200
    assert seen[1][1] == "¿Qué es comercio ambulatorio?" and seen[1][2]["references"][0]["source_id"] == "S1"
    assert client.post("/experimental/real/reset", headers=headers).status_code == 200
    client.post("/experimental/free-chat", headers=headers, json={"text": "Otra pregunta"})
    assert seen[2][1] is None and seen[2][2] is None


def test_inactive_real_mode_allows_only_local_greeting_without_constructing_provider(monkeypatch):
    monkeypatch.setenv("APP_ENV", "development")
    monkeypatch.setenv("RAG_ENGINE", "legacy")
    monkeypatch.setenv("RAG_V2_PRIVATE_API_ENABLED", "1")
    monkeypatch.setenv("RAG_V2_REAL_CHAT_ENABLED", "1")
    def forbidden():
        raise AssertionError("Provider or preflight must not be constructed")
    client = TestClient(create_private_app(chat_factory=forbidden, real_chat=True))
    assert client.get("/experimental/original").status_code == 200
    headers = {"Origin": "http://testserver", "X-Pachabot-Private": "1"}
    hello = client.post("/experimental/free-chat", headers=headers, json={"text": "hola"})
    assert hello.status_code == 200 and hello.json()["reason"] == "local_conversation"
    assert hello.json()["question_cost_usd"] == "0" and hello.json()["references"] == []
    assert client.post("/experimental/free-chat", headers=headers,
                       json={"text": "hola, ¿cómo renuevo mi autorización?"}).status_code == 409
    assert client.post("/experimental/free-chat", headers=headers,
                       json={"text": "¿Cuánto cuesta?", "mode": "demo"}).status_code == 422
