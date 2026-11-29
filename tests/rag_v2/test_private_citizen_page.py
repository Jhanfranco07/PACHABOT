"""F6: private citizen page structure. The legacy /simulator page stays byte-for-byte as it was."""

import re

from fastapi.testclient import TestClient

from app.config import BASE_DIR
from app.main import app as citizen_app
from app.rag_v2.private_demo import app as demo_app

PRIVATE_PAGE = BASE_DIR / "app/rag_v2/private_citizen.html"
LEGACY_PAGE = BASE_DIR / "app/web/index.html"


def served(monkeypatch):
    for key, value in {"APP_ENV": "development", "RAG_ENGINE": "legacy",
                       "RAG_V2_PRIVATE_API_ENABLED": "1", "RAG_V2_DEMO_MODE": "1"}.items():
        monkeypatch.setenv(key, value)
    page = TestClient(demo_app).get("/experimental/original")
    assert page.status_code == 200
    return page


def script(text):
    return re.findall(r"<script>(.*?)</script>", text, re.DOTALL)[0]


def function_body(source, name):
    start = source.index(f"function {name}(")
    following = re.search(r"\n    (?:async )?function \w+\(|\n    document\.querySelectorAll|\n    byId\(", source[start + 10:])
    return source[start:start + 10 + following.start()] if following else source[start:]


def test_private_route_serves_the_private_page_and_legacy_keeps_its_own(monkeypatch):
    page = served(monkeypatch)
    assert 'id="operator-panel"' in page.text
    legacy = TestClient(citizen_app).get("/simulator")
    assert 'id="operator-panel"' not in legacy.text and 'role="log"' not in legacy.text
    assert legacy.content == LEGACY_PAGE.read_bytes()


def test_answers_are_announced_and_waiting_stages_use_a_status_region(monkeypatch):
    text = served(monkeypatch).text
    assert re.search(r'<section id="messages" role="log" aria-live="polite" aria-relevant="additions"', text)
    assert 'id="chat-feedback" role="status" aria-live="polite"' in text
    body = function_body(script(text), "sendMessage")
    for stage in ("Revisando tu pregunta", "Buscando en las ordenanzas", "Verificando las citas"):
        assert stage in script(text)
    assert "AbortController" in body


def test_citizen_message_appears_before_the_request_and_can_be_retried(monkeypatch):
    body = function_body(script(served(monkeypatch).text), "sendMessage")
    assert body.index('appendMessage(text, "user"') < body.index("fetch(")
    assert "Reintentar" in script(served(monkeypatch).text)
    assert "markUnsent" in body


def test_status_is_checked_before_parsing_json(monkeypatch):
    body = function_body(script(served(monkeypatch).text), "sendMessage")
    assert body.index("response.ok") < body.index("response.json()")


def test_suggestions_match_documented_coverage(monkeypatch):
    text = served(monkeypatch).text
    chips = re.findall(r'<button class="chip" type="button">(.*?)</button>', text)
    assert len(chips) == 4 and "¿Cuánto cuesta este trámite?" not in chips
    assert "¿Cuál es el trámite para obtener la autorización municipal?" in chips


def test_numbered_and_bulleted_lines_render_as_real_lists(monkeypatch):
    source = script(served(monkeypatch).text)
    body = function_body(source, "appendFormattedText")
    assert 'createElement("ol")' in body and 'createElement("ul")' in body


def test_readable_type_and_touch_targets_for_older_citizens(monkeypatch):
    style = re.findall(r"<style>(.*?)</style>", served(monkeypatch).text, re.DOTALL)[0]
    readability = style[style.index("/* F6: lectura"):]
    assert re.search(r"\.message \{[^}]*font-size: 17px", readability)
    assert re.search(r"\.meta \{[^}]*font-size: 14px", readability)
    assert re.search(r"\.source-list \{[^}]*font-size: 15px", readability)
    assert re.search(r"min-height: 44px", readability)


def test_cost_controls_live_in_a_collapsed_operator_panel(monkeypatch):
    text = served(monkeypatch).text
    panel = text[text.index('<details class="operator-panel" id="operator-panel">'):text.index("</details>\n        <button id=\"reset\"")]
    assert 'id="real-controls"' in panel and 'id="tech-panel"' in panel
    assert "Panel del operador" in panel


def test_single_inline_script_and_style_keep_the_hash_csp(monkeypatch):
    page = served(monkeypatch)
    assert len(re.findall(r"<script>", page.text)) == 1 and len(re.findall(r"<style>", page.text)) == 1
    assert "script-src 'sha256-" in page.headers["content-security-policy"]
    assert not re.search(r'innerHTML\s*=(?!\s*""\s*;)', script(page.text))  # Text only; no HTML injection.


def test_client_waits_longer_than_the_worst_server_path(monkeypatch):
    # Interpreter + query embedding + generation + one repair, each with its own timeout.
    from app.rag_v2.private_hybrid import INTERPRETER_TIMEOUT_SECONDS
    worst_server_seconds = INTERPRETER_TIMEOUT_SECONDS + 60 + 45 + 45
    client_ms = int(re.search(r"const CLIENT_TIMEOUT_MS = (\d+);", script(served(monkeypatch).text)).group(1))
    assert client_ms >= (worst_server_seconds + 15) * 1000


def test_a_timeout_never_offers_a_one_click_paid_retry(monkeypatch):
    source = script(served(monkeypatch).text)
    unsent = function_body(source, "markUnsent")
    assert "uncertain" in unsent and "Confirmar reintento" in unsent and "otro cobro" in unsent


def test_rejected_text_returns_to_the_input_and_futile_retries_are_not_offered(monkeypatch):
    source = script(served(monkeypatch).text)
    body = function_body(source, "sendMessage")
    catch = body[body.index("} catch (error) {"):]
    assert 'byId("message-input").value = text' in catch
    statuses = function_body(source, "errorForStatus")
    for status in ("402", "422", "401"):
        line = next(row for row in statuses.splitlines() if f"status === {status}" in row)
        assert "retry: false" in line


def test_network_failures_are_explained_in_spanish(monkeypatch):
    body = function_body(script(served(monkeypatch).text), "sendMessage")
    assert "instanceof TypeError" in body and "No hay conexión con el servidor" in body


def test_ordered_lists_keep_their_first_number(monkeypatch):
    body = function_body(script(served(monkeypatch).text), "appendFormattedText")
    assert "list.start" in body


def test_page_level_scroll_only_in_short_viewport_mode(monkeypatch):
    body = function_body(script(served(monkeypatch).text), "appendMessage")
    assert 'matchMedia("(max-height: 560px)")' in body
