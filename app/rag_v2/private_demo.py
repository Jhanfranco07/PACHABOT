"""Synthetic, provider-free local demo; no real corpus or legal conclusions."""

from pydantic import BaseModel, ConfigDict, Field

from app.rag_v2.private_api import create_private_app


class DemoQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    case_id: str = Field(pattern=r"^DEMO0[1-3]$")
    acknowledge_cost: bool = False


CASES = (
    {"case_id": "DEMO01", "question": "[SIMULACIÓN] ¿Qué información debo revisar antes de solicitar un permiso?",
     "may_incur_cost": False, "simulated": True},
    {"case_id": "DEMO02", "question": "[SIMULACIÓN] ¿Qué documento respalda una condición de ejemplo?",
     "may_incur_cost": False, "simulated": True},
    {"case_id": "DEMO03", "question": "[SIMULACIÓN] ¿Puede afirmarse una regla sin evidencia suficiente?",
     "may_incur_cost": False, "simulated": True},
)


class DemoExperiment:
    """Deterministic answers without imports or clients for paid services."""

    def list_cases(self):
        return list(CASES)

    def answer(self, case_id, *, acknowledge_cost=False):
        if case_id not in {case["case_id"] for case in CASES} or acknowledge_cost:
            raise ValueError("Invalid demo input")
        base = {"case_id": case_id, "notice": "SIMULACIÓN LOCAL: SIN DOCUMENTOS JURÍDICOS REALES",
                "simulated": True, "cost_usd": "0", "trace": ["demo_input", "demo_response"]}
        if case_id == "DEMO03":
            return {**base, "status": "abstained", "reason": "demo_insufficient_evidence",
                    "answer": "[SIMULACIÓN] Me abstengo: el material de demostración no aporta evidencia suficiente.",
                    "references": []}
        refs = [{"source_id": "DEMO-SYNTHETIC-001", "title": "DOCUMENTO SINTÉTICO DE PRUEBA — NO ES ORDENANZA",
                 "article_label": "EJEMPLO-1", "section_title": "Sección ficticia de demostración"}]
        answer = ("[SIMULACIÓN] Para esta demostración, revisa la información del documento sintético. "
                  "Esta respuesta no expresa un requisito municipal real." if case_id == "DEMO01" else
                  "[SIMULACIÓN] La condición de ejemplo se asocia exclusivamente al documento sintético. "
                  "No constituye fundamento jurídico real.")
        return {**base, "status": "answered", "reason": "demo_synthetic_evidence",
                "answer": answer, "references": refs}


class DemoChat:
    """Accept arbitrary user text while making no provider or database calls."""

    def answer(self, text):
        if not text.strip():
            raise ValueError("Empty question")
        base = {"simulated": True, "notice": "SIMULACIÓN LOCAL: SIN DOCUMENTOS MUNICIPALES REALES",
                "cost_usd": "0", "trace": ["demo_input", "demo_response"]}
        if any(word in text.casefold() for word in ("sin evidencia", "no hay evidencia", "desconocid", "abst")):
            return {**base, "status": "abstained", "reason": "demo_insufficient_evidence",
                    "answer": "[SIMULACIÓN] Me abstengo porque no hay evidencia documental suficiente en esta demostración.",
                    "references": []}
        if "pasos" in text.casefold():
            # Shows how a validated procedure is presented; the steps are fictitious.
            steps = ["Paso ficticio de demostración: presentar un formulario sintético.",
                     "Paso ficticio de demostración: revisar el formulario sintético.",
                     "Paso ficticio de demostración: recibir una respuesta sintética."]
            return {**base, "status": "answered", "reason": "demo_synthetic_evidence", "answer_type": "procedure",
                    "steps": steps, "unconfirmed": ["No pude confirmar el costo (dato de demostración)."],
                    "answer": ("[SIMULACIÓN] Así se muestra un trámite por pasos:\n"
                               + "\n".join(f"{n}. {step}" for n, step in enumerate(steps, 1))
                               + "\n\nLo que no pude confirmar en los documentos:\n"
                               "- No pude confirmar el costo (dato de demostración)."),
                    "references": [{"source_id": "DEMO-SYNTHETIC-001",
                                    "title": "DOCUMENTO SINTÉTICO DE PRUEBA — NO ES ORDENANZA",
                                    "article_label": "EJEMPLO-1", "section_title": "Sección ficticia de demostración"}]}
        return {**base, "status": "answered", "reason": "demo_synthetic_evidence",
                "answer": "[SIMULACIÓN] Recibí tu pregunta libre. Esta respuesta demuestra el recorrido del chat; "
                          "no describe un trámite ni una norma municipal real.",
                "references": [{"source_id": "DEMO-SYNTHETIC-001",
                                "title": "DOCUMENTO SINTÉTICO DE PRUEBA — NO ES ORDENANZA",
                                "article_label": "EJEMPLO-1", "section_title": "Sección ficticia de demostración"}]}


app = create_private_app(DemoExperiment, query_model=DemoQuery, demo=True, chat_factory=DemoChat)
