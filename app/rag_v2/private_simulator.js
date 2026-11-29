(() => {
  "use strict";
  const byId = (id) => document.getElementById(id);
  const accessForm = byId("access-form");
  const trialForm = byId("trial-form");
  const trialPanel = byId("trial-panel");
  const casesSelect = byId("case-id");
  const costAck = byId("cost-ack");
  const status = byId("status");
  const details = byId("details");
  const refs = byId("references");
  let token = "";
  let cases = [];

  async function api(path, options = {}) {
    const response = await fetch(path, {
      ...options,
      headers: { "Authorization": `Bearer ${token}`, "Content-Type": "application/json" },
      cache: "no-store",
      credentials: "omit",
      referrerPolicy: "no-referrer"
    });
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    return response.json();
  }

  function updateQuestion() {
    const selected = cases.find((item) => item.case_id === casesSelect.value);
    byId("question").textContent = selected?.question ?? "";
    costAck.checked = false;
    costAck.parentElement.hidden = !selected?.may_incur_cost;
  }

  accessForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    token = byId("token").value;
    byId("token").value = "";
    status.textContent = "Validando acceso local…";
    try {
      cases = await api("/experimental/cases");
      byId("demo-banner").hidden = !cases.some((item) => item.simulated);
      casesSelect.replaceChildren();
      for (const item of cases) {
        const option = document.createElement("option");
        option.value = item.case_id;
        option.textContent = `${item.case_id} · ${item.may_incur_cost ? "documental; puede generar costo" : "abstención gratuita"}`;
        casesSelect.append(option);
      }
      trialPanel.hidden = false;
      updateQuestion();
      status.textContent = "Acceso validado. Selecciona un caso del plan.";
    } catch {
      token = "";
      trialPanel.hidden = true;
      status.textContent = "No se pudo validar el acceso. Revisa el token o el preflight.";
      byId("token").focus();
    }
  });

  casesSelect.addEventListener("change", updateQuestion);

  trialForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const selected = cases.find((item) => item.case_id === casesSelect.value);
    if (!selected) return;
    if (selected.may_incur_cost && !costAck.checked) {
      status.textContent = "Este caso requiere autorización expresa de costo antes de enviarse.";
      costAck.focus();
      return;
    }
    const send = byId("send");
    send.disabled = true;
    status.textContent = "Consulta en curso. No repitas el caso si falla la conexión.";
    try {
      const result = await api("/experimental/query", {
        method: "POST",
        body: JSON.stringify({ case_id: selected.case_id, acknowledge_cost: selected.may_incur_cost && costAck.checked })
      });
      byId("result-case").textContent = result.case_id ?? "";
      byId("notice").textContent = result.notice ?? "";
      byId("result-state").textContent = result.status ?? "";
      byId("result-reason").textContent = result.reason ?? "Sin error registrado";
      byId("result-cost").textContent = `USD ${result.cost_usd ?? "desconocido"}`;
      byId("answer").textContent = result.answer ?? "";
      byId("trace").textContent = (result.trace ?? []).join(" → ");
      refs.replaceChildren();
      for (const ref of result.references ?? []) {
        const item = document.createElement("li");
        item.textContent = [ref.title, ref.article_label && `art. ${ref.article_label}`, ref.section_title]
          .filter(Boolean).join(" · ");
        refs.append(item);
      }
      details.hidden = false;
      status.textContent = "Respuesta experimental recibida. Revisa evidencia y pertinencia antes de usarla.";
    } catch {
      status.textContent = "La consulta no terminó de forma verificable. No reintentes este caso sin revisar el estado del servidor.";
    } finally {
      send.disabled = false;
    }
  });

  byId("disable").addEventListener("click", async () => {
    try { await api("/experimental/disable", { method: "POST", body: "{}" }); }
    catch { /* Stopping the local process remains the fallback. */ }
    token = "";
    trialPanel.hidden = true;
    status.textContent = "API privada desactivada. El simulador ciudadano continúa en legacy.";
  });
})();
