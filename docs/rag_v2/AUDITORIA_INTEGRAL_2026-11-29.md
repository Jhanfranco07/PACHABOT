# PachaBot — Auditoría integral y plan de mejora

- **Commit auditado:** `043b60b26e3ab144815e09021913962dfb3d1da4` (rama `review/rag-v2-claude-audit`). Verificado en local y contra `origin`: coinciden. Árbol de trabajo limpio salvo `.playwright-cli/` (sin seguimiento). No hay cambios posteriores al commit.
- **Fecha:** 29-11-2026.
- **Alcance:** todo el repositorio. El foco está en RAG v2 (chat privado), con una revisión de seguridad del legacy limitada a lo que afecta el despliegue.
- **Restricciones respetadas:** no modifiqué código, no hice llamadas pagadas, ni commit, ni push. Este archivo es el único añadido y está sin seguimiento.
- **Qué ejecuté (todo gratis y local):** suites de pruebas; análisis del corpus `candidates.jsonl`; agregados de los registros locales `.venv/rag_v2_*.jsonl`, que contienen solo hashes y códigos, nunca texto; y 9 pruebas deterministas del validador con casos sintéticos (sección 3.E).
- **Qué no ejecuté:** el chat real (requiere OpenAI pagado) y una inspección visual del simulador. Los hallazgos de UX vienen del código. Los que necesitan verificación visual están marcados con 👁.

Leyenda de tipos: **DC** = defecto comprobado · **RD** = riesgo de diseño · **LF** = limitación funcional · **MR** = mejora recomendada · **NI** = no implementado.

---

## 1. Diagnóstico ejecutivo

**Qué funciona bien**

- Hay una base de **seguridad documental** seria:
  - Las citas se cotejan de forma literal contra el texto del documento (`_document_quote`, `validate_citizen_draft`).
  - Un catálogo inmutable impide alterar la evidencia (`Catalog.accepts`).
  - Solo se usan artículos completos (`ParentRetriever` y `_evaluate`).
  - Se excluyen los artículos de la Ordenanza 108 sustituidos por la 227: 21 fragmentos `historical_or_superseded` y ningún solapamiento con las modificaciones de la 227.
  - El grafo documental es acíclico, con límite de recursión y sin herramientas.
- **Control de costos con reserva previa** a cada llamada HTTP, libro de presupuesto persistente y registros de diagnóstico sin texto del ciudadano.
- **Endurecimiento del simulador privado:** CSP con hash, cookie `HttpOnly`/`SameSite=Strict`, verificación de `Origin` y de una cabecera propia, acceso solo desde localhost y API sin documentación OpenAPI.
- Pruebas: suite *portable* **382 aprobadas / 4 omitidas** e *integración* **89 aprobadas**. Las del legacy (`tests/test_*.py`) dan **153 aprobadas**.

**Qué falla**

1. **El validador `paraphrase_unsupported` falla en las dos direcciones.** Lo comprobé ejecutándolo:
   - **Acepta** una respuesta que invierte el sentido porque omite el "no".
   - **Acepta** una obligación inventada ("tienes que…").
   - **Acepta** una respuesta que omite una condición.
   - **Rechaza** paráfrasis fieles: "no pueden" frente a "no podrán", "debes" frente a "presentará", "1 año" frente a "un (01) año", y cualquier ejemplo.

   O sea, no protege contra el error jurídico más grave y a la vez provoca abstenciones innecesarias.
2. **El chat ciudadano es, en la práctica, código de *benchmark*.** Vive en `app/rag_v2/evaluation/real_corpus.py`, cuyo encabezado dice *"Never used by app endpoints"*. Arranca solo si el `PLAN_ID` (hash del plan de evaluación, que incluye el hash del código de `graph.py`, `generator.py` y `real_corpus.py`) no cambia. Además, **se niega a arrancar si el corpus llega a estar aprobado jurídicamente** (`real_corpus.py:125`). Así no puede evolucionar ni pasar a piloto.
3. **La "búsqueda pgvector" no usa una tabla.** En cada consulta se envía a Supabase todo el corpus con sus 95 vectores de 1536 dimensiones serializados en JSON (unos 3 MB estimados), y la distancia se calcula en una CTE sin índice. Además, todo el corpus se vuelve a embeber (pagado) cada vez que arranca el proceso.
4. **Errores de conversación en el código:**
   - "¿cuánto cuesta?" puede convertirse en "explícame más fácil".
   - `active_topic` guarda el nombre de la intención, no el tema.
   - El tema de las preguntas de seguimiento queda fijado en la primera pregunta.
   - El intérprete LLM no tiene *timeout* (el SDK usa 600 s por defecto) y corre con el candado global tomado.
   - La pregunta se interpreta dos veces: primero el LLM y luego las regex de `answer()`.
5. **Disponibilidad:** cualquier error transitorio de OpenAI **detiene el presupuesto de forma permanente y lo guarda en disco**. Además, el libro de presupuesto y los registros viven dentro de `.venv/`. Datos reales: hay **USD 0.0825 reservados frente a USD 0.0228 consumidos**, con un tope de USD 0.10, así que quedan alrededor de 1 o 2 consultas antes del bloqueo.
6. **Resultados reales (registros locales):** de 10 consultas documentales, **1 respondida y 8 abstenciones** (3 por `paraphrase_unsupported`). La muestra es pequeña, pero coincide con el diagnóstico.

**Riesgos principales**

- Información jurídica incorrecta aceptada por el validador (falsos aceptados).
- Todo el corpus está en `pending_review`: no hay base jurídica aprobada.
- Si el despliegue legacy en Render sigue activo, el endpoint `POST /ollama/config` **no tiene autenticación**: cualquiera puede cambiar el modelo y los tokens del proceso. Es un vector de abuso de costos.
- Reproducibilidad: `pytest` a secas **no pasa** (127 errores y 6 fallos), porque depende de archivos locales sin seguimiento dentro de `.venv/`.

---

## 2. Mapa de la arquitectura actual (tal como se ejecuta)

```
Navegador (app/web/index.html, modo privado por <meta>)
   │  cookie pachabot_rag_v2_local + Origin + X-Pachabot-Private
   ▼
scripts/serve_rag_v2_private_chat.py  (uvicorn 127.0.0.1:8769)
   ▼
private_api.create_private_app(real_chat=True)
   ├─ /experimental/original     → sirve index.html con CSP con hash y crea la sesión en memoria
   ├─ /experimental/real/*       → activar / desactivar / estado / reinicio (presupuesto)
   └─ /experimental/free-chat    → Lock global → PrivateFreeChat.respond()
          ▼
   private_hybrid.HybridConversation (StateGraph de 1 salto)
     route(): saludo exacto → respuesta local | ambiguo sin historial → aclaración | resto → interpret
     _interpret(): 1 llamada GPT (JSON: route/answer/retrieval_query)  ← OpenAI() sin timeout
         + heurísticas regex LEGAL / SPECIFIC_REQUEST / GENERAL_RESTRICTED
         ├─ general_knowledge → respuesta del LLM (si no menciona "requisitos", "Pachacámac"…)
         ├─ follow_up → chat.answer(texto | "Explícame la respuesta anterior más fácil")
         └─ municipal_documentary → chat.answer(retrieval_query | texto)
                 ▼
   PrivateFreeChat.answer()   ← vuelve a aplicar local_reply / is_simplification / resolve_followup (regex)
     ├─ simplificación con evidencia previa → FreeQuestionGraph.generate_from_context (sin recuperar)
     └─ FreeQuestionGraph.invoke(pregunta)  (RAGOrchestrator heredado de ExperimentalGraph)
          validate → embed (OpenAI) → retrieve → evaluate → generate → [abstain]
                         │              │           │          └─ PrivateCitizenGenerator (GPT, claims+quote)
                         │              │           │             + validate_citizen_draft (regex)
                         │              │           │             + repair opcional (2.ª llamada GPT)
                         │              │           │             + citation_relevant (conceptos regex)
                         │              │           └─ catálogo inmutable, artículo completo, ≤7000 bytes
                         │              └─ PrivateProcedureRetriever / ParentRetriever
                         │                  └─ ExperimentalPgStore: CTE jsonb_to_recordset con
                         │                     TODO el corpus + vectores en cada consulta (Supabase)
                         └─ al arrancar: embed_documents(95 fragmentos) → vectores en memoria
   Presupuesto: PersistentRunBudget (.venv/rag_v2_real_budget.json), Guarded*Resource
   Registros: .venv/rag_v2_real_queries.jsonl, .venv/rag_v2_hybrid_queries.jsonl (hashes)
```

**Corpus real del chat** (`etapa7_4/v1-e85b8874a0d4ccb4/candidates.jsonl`):

- 95 fragmentos `technically_valid_pending_legal`: 47 de la Ordenanza 108-2012 y 48 de la 227-2019.
- 80 unidades padre: 72 con una sola parte y la mayor de 5379 bytes.
- 76.7 KB en total.
- Todos con `validity_status=pending_review` y `modificado_por=""`.
- La base de conocimiento derivada (49 fragmentos) queda excluida.
- **No hay TUPA** (los montos se remiten a él), **ni licencias de funcionamiento, ni anuncios publicitarios.**

**Legacy** (`app/main.py`, `app/services/*`): app FastAPI aparte, con `/chat`, `/ollama/config` y `/chat/reset`. Está desplegada o era desplegable en Render (`.env.render.example`). RAG v2 está correctamente aislado de ella: `RAG_ENGINE=legacy` es obligatorio y hay pruebas de aislamiento.

---

## 3. Auditoría por módulos

### A. Arquitectura general

| # | Archivo / función | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|---|
| A1 | `private_api.py:27-31`, `real_corpus.py:1` | El chat ciudadano importa su motor desde `evaluation/real_corpus.py` ("Never used by app endpoints"). | Imports de `ExperimentalGraph`, `ParentRetriever`, `ExperimentalPgStore`, `terms`, `_scope_allows`. | RD | Alta | Crear `app/rag_v2/chat/` con su propio motor. `evaluation/` solo debería consumirlo, no al revés. |
| A2 | `private_api.py:94-100`, `real_corpus.py:160-170` | El chat arranca solo si `plan_id == PLAN_ID`. El plan publicado incluye `evaluation_code_sha256` de `graph.py`, `generator.py` y `real_corpus.py`. **Cualquier mejora en esos archivos rompe el arranque del chat.** | `PrivateExperiment.__init__` lanza "Experimental plan or legacy boundary changed". | DC (acoplamiento) | Alta | Separar la identidad del *benchmark* de la configuración del chat. El chat debe validar el hash del **corpus**, no el del código de evaluación. |
| A3 | `real_corpus.py:119-127` | El pool exige `legal_review_status == "pending_review"` y `excluded is True`. **Si un abogado aprueba el corpus, el chat deja de arrancar.** | `raise ValueError("Experimental corpus must remain quarantined…")`. | RD (callejón sin salida) | Alta | Introducir un estado de corpus explícito (`experimental` / `approved`) que vaya en la respuesta y en la interfaz, en lugar de bloquear. |
| A4 | `real_corpus.py:501-540`, `private_api.py:119` | El almacén vectorial no persiste nada: se embebe el corpus al arrancar y se envía entero a Postgres en cada consulta. | CTE `jsonb_to_recordset(%s)` con `json.dumps(self.rows)`, que incluye 95×1536 floats. | RD | Media-alta | Ver la decisión 5.1. |
| A5 | `vector_search.py:18-53` | Existe una ruta de producción correcta (`rag_v2.chunks` con `ELIGIBILITY_SQL`), pero está vacía porque no hay nada aprobado. Conviven dos rutas de recuperación. | — | RD | Media | Unificarlas en una sola ruta con filtro por estado de corpus. |
| A6 | `private_api.py:161-279` | `FreeQuestionGraph` hereda de `ExperimentalGraph` y reescribe `_validate` y `_generate` (unas 100 líneas con *flags* mutables en `self.generator.*`). | `repair_attempted`, `repair_result`… se reinician a mano en cada llamada. | RD (mantenibilidad) | Media | Guardar los resultados de validación y reparación en el **estado** de LangGraph, no en atributos del generador. |
| A7 | Raíz del repo | Hay archivos de trabajo en git: `todo_el_codigo.txt` (146 KB, volcado del código), `tmp_llm_service_test.py`, `tmp_ollama_test.py`. Además, 34 documentos narrativos de etapas. | `git ls-files`. | MR | Baja | Retirarlos o archivarlos y añadir un `docs/rag_v2/INDEX.md` con el estado vigente. |
| A8 | `.venv/` como almacén | El libro de presupuesto, los registros y la línea base de pruebas (`stage7_protected_hashes.json`) viven en `.venv/`. Si se recrea el entorno virtual, **el presupuesto se reinicia** y se pierde la trazabilidad. | `private_api.py:354,474`; `private_hybrid.py:237`; `review_manifest.py:37`. | DC (operativo) | Media | Mover todo a `data/runtime/rag_v2/` (ya está en `.gitignore`). |

### B. Comprensión conversacional

| # | Archivo / función | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|---|
| B1 | `private_hybrid.py:22-23,103-110` | `"cuanto cuesta"` está en `AMBIGUOUS`. Si el LLM elige `follow_up`, `_followup` **reemplaza la pregunta por "Explícame la respuesta anterior más fácil"**. Una pregunta de costo se responde como una simplificación. | Línea 105. | DC | Alta | Eliminar la sustitución de texto. Una pregunta de seguimiento debe conservar la intención original. |
| B2 | `private_hybrid.py:251` | `remember()` guarda `active_topic = result["intent"]` (por ejemplo `"municipal_documentary"`) y eso se envía al LLM como "Tema activo". No aporta información y puede confundir. | Línea 251 y línea 133. | DC | Media | Guardar el tema real (la consulta independiente resuelta y los artículos usados). |
| B3 | `private_api.py:609-612` | Si `context_applied` es verdadero, **`last_document_question` no se actualiza**. Ejemplo: "permiso para vender" → "¿y para renovarlo?" → "¿cuánto demora eso?". La tercera pregunta se resuelve contra la primera, no contra la renovación. | Líneas 611-612. | DC | Media | Guardar siempre la última consulta independiente que se resolvió. |
| B4 | `private_hybrid.py:96`, `private_api.py:376-385` | Doble interpretación. El `retrieval_query` del LLM pasa otra vez por `is_simplification_request` y `resolve_followup` (regex). Si contiene "eso" o "tramitarlo", se vuelve a envolver con la pregunta anterior, que puede ser de otro tema. | `_documentary` → `chat.answer(text, previous_document_question=…)`. | DC | Media | Una sola decisión de interpretación. Si el LLM ya dio una consulta independiente, el motor documental no debe reinterpretarla. |
| B5 | `private_hybrid.py:193-209` | Aclaraciones innecesarias: si el LLM responde `general_knowledge` y su respuesta menciona "requisitos", "Pachacámac", "obligatorio"… (`GENERAL_RESTRICTED`) y la pregunta no cumple `LEGAL ∧ SPECIFIC_REQUEST`, el ciudadano recibe **"¿Puedes precisar tu consulta?"**. Ejemplo: "quiero vender postres en una feria" no contiene ningún término de `LEGAL`. | Líneas 193-209. | DC | Alta | Si la respuesta general toca temas municipales, **pasar a la ruta documental** en lugar de pedir aclaración. |
| B6 | `private_hybrid.py:136` | `OpenAI(api_key=…, max_retries=0)` **sin timeout** (el SDK usa 600 s por defecto), dentro del `Lock` global (`private_api.py:595`). Una llamada colgada bloquea a todos los usuarios hasta 10 minutos. | El generador sí usa `timeout=45`. | DC | Alta | Usar `timeout` de 20 a 30 s y reutilizar un solo cliente. |
| B7 | `private_hybrid.py:147-151` | Validación frágil de la salida del LLM: exige el conjunto exacto de claves (cualquier clave extra produce un error técnico) y **no valida que `route` pertenezca al enum**. Un valor inesperado cae en la rama de aclaración. | — | DC | Media | Validar con un modelo Pydantic con `Literal[...]` y usar `response_format` con `json_schema` estricto. |
| B8 | `private_conversation.py:7-40` | Los saludos solo coinciden si el texto es exacto: "hola buen día", "holaa" o "gracias pachabot" pasan al LLM y cuestan dinero. | `LOCAL_REPLIES.get(normalize(text))`. | LF | Baja | Normalización tolerante o dejar que el intérprete las clasifique; el costo es bajo. |
| B9 | `private_conversation.py:64-66` | La consulta envuelta ("Pregunta actual para responder: …Contexto anafórico…") **se embebe tal cual**, y el texto fijo diluye la similitud. | — | MR | Baja | Embeber solo la consulta independiente reescrita. |
| B10 | `private_conversation.py:51-56` | "Explícame los requisitos" no se trata como simplificación (contiene "requisitos") ni como seguimiento. Se busca sin contexto. | Regex de exclusión. | LF | Baja | Lo resuelve el intérprete único (B4). |
| B11 | Errores ortográficos | `CONCEPT_PATTERNS` (`autoriz\w*`, `renov\w*`) no reconoce "autoriacion", "renuebo" ni "permizo". La relevancia depende de que el LLM corrija el texto en `retrieval_query`. | `private_citizen_generation.py:18-28`. | RD | Media | Medirlo con las 32 formulaciones (variante *typo*). Si falla, normalizar la consulta en el intérprete. No añadir tolerancia difusa en regex sin datos. |

### C. Recuperación RAG

| # | Archivo / función | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|---|
| C1 | `real_corpus.py:237-245` | Si **un** padre queda incompleto (por ejemplo, una parte no cabe en los 7000 bytes, `continue` en la línea 231), **se descarta toda la evidencia**, incluidos los padres completos. Resultado: abstención. | `payload, evidence, references = [], [], []`. | DC | Media | Descartar solo el padre incompleto. |
| C2 | `real_corpus.py:34,296` | `min_similarity=0.12` (muy bajo) y una puntuación ad hoc `sim + 0.12·cobertura + 0.08·artículo` sin calibrar. | — | RD | Media | Calibrar con recall@4 sobre las 32 formulaciones antes de tocar los coeficientes. |
| C3 | `private_api.py:287-306` | `PrivateProcedureRetriever` decide con frases fijas del corpus (`"el tramite para"`, `"para obtener la autorizacion"`) y regex de verbos. No se extiende a licencias ni anuncios. | — | RD | Media | Pasar a metadatos de ingesta: `unit_role=procedure`. |
| C4 | Corpus | Vigencia normativa resuelta **solo de forma estática en la ingesta**: se excluyen los artículos sustituidos de la 108. En tiempo de ejecución no hay `vigente_desde`, `modificado_por` (vacío) ni relación con la norma modificatoria. | `modificado_por=""` en los 95 fragmentos. | NI | Media | Añadir metadatos de vigencia y mostrar "texto modificado por Ord. 227-2019, art. X". |
| C5 | Corpus | El art. 17 de la 108 está excluido entero, pero la 227 solo modifica el 17.4 (según "Articulo objetivo: 17.4"). **Puede faltar cobertura del 17.1 al 17.3.** | Análisis de `candidates.jsonl`. | Por verificar | Media | Revisión jurídica del art. 17. |
| C6 | Corpus | Sin TUPA no se pueden responder costos y no hay corpus de licencias ni anuncios. Abstenerse ahí es lo correcto, pero el ciudadano no recibe un camino alternativo. | `ALCANCE_Y_CORPUS.md`. | LF | Alta (producto) | Mensajes de abstención por tipo de pregunta (ver E y H). |
| C7 | Recuperación híbrida / *reranking* | **No hay evidencia de que hagan falta.** El ranking ya combina un término léxico (cobertura). Con 95 fragmentos, primero hay que medir. La excepción probable son las preguntas por número de artículo ("¿qué exige el artículo 21?"), que se resuelven mejor con una búsqueda determinista por `article_label`. | — | MR (condicionada) | — | Medir antes de añadir BM25 o un *reranker*. |
| C8 | `real_corpus.py:339-342` | `terms()` incluye "no" entre las palabras vacías. Es inocuo para el ranking, pero impide usar esa función para comprobar polaridad. | — | Nota | Baja | — |

### D. Generación de respuestas

| # | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|
| D1 | Máximo **3 afirmaciones de 320 caracteres**: un procedimiento de más de 3 pasos no cabe. | `CitizenDraft.claims max_length=3`, `CitizenClaim.statement max_length=320` (`private_citizen_generation.py:51-61`). | LF | Alta | Usar tipos de respuesta (5.3) con hasta 6–8 pasos validados uno a uno. |
| D2 | La respuesta es solo la concatenación de las afirmaciones (`"\n\n".join`). No hay respuesta directa, pasos numerados, aclaración de términos ni "qué no pude confirmar". | Línea 155. | LF | Media | Usar una plantilla de respuesta según el tipo de pregunta. |
| D3 | Los **ejemplos son imposibles**: el validador rechaza "ejemplo"/"imagina" si la cita no contiene "ejemplo", aunque la política y el intérprete los promueven ("Incluye ejemplos si se piden", "dame un ejemplo"). | Líneas 138-139. Prueba 8 en la sección E. | DC (contradicción) | Media | Afirmación de tipo `illustrative_example` (ver E). |
| D4 | La incertidumbre no se comunica: todo es binario (respuesta completa o abstención). | `validate_citizen_draft` lanza la excepción en la primera afirmación que falla. | LF | Alta | Respuestas parciales seguras (E). |
| D5 | Citas: se muestran título · artículo · sección y la cita literal dentro de un `<details>`. Falta número de norma visible, vigencia y enlace al documento. | `index.html` `appendReferences`. | MR | Baja | — |

### E. Validación documental y seguridad jurídica (profundización de `paraphrase_unsupported`)

**Prueba determinista** (`validate_citizen_draft`, una afirmación, cita literal presente en el contexto):

| # | Cita (fuente) | Afirmación del modelo | Resultado | Correcto |
|---|---|---|---|---|
| 1 | "…**no** podrán ejercer el comercio ambulatorio en los parques…" | "Los comerciantes ejercen el comercio ambulatorio en parques…" | **ACEPTADA** | ❌ falso aceptado: **sentido invertido** |
| 2 | (misma) | "Los comerciantes **no pueden** vender… en parques ni plazas" | RECHAZADA `permission_scope` | ❌ falso rechazo |
| 3 | "…autorizados **podrán** ejercer…" | "…autorizados **pueden** ejercer…" | ACEPTADA | ✓ pero **por casualidad**: coincide `autoriz\w*` de "autorizados" |
| 4 | "El comerciante **presentará** la solicitud…" | "**Tienes que** presentar la solicitud…" | **ACEPTADA** | ❌ obligación no verificada ("tienes que" no figura en la lista de modalidad) |
| 5 | (misma) | "**Debes** presentar la solicitud…" | RECHAZADA `modality` | ❌ falso rechazo |
| 6 | "…vigencia de **un (01)** año, renovable **a solicitud del interesado**" | "La autorización dura **1** año y se puede renovar si el interesado lo solicita" | RECHAZADA `number_not_quoted` | ❌ falso rechazo |
| 7 | (misma) | "…tiene una vigencia de un año y **se renueva automáticamente**" | **ACEPTADA** | ❌ falso aceptado: **condición omitida y derecho inventado** |
| 8 | (misma) | "**Por ejemplo**, si tu autorización empieza en enero…" | RECHAZADA `example_not_quoted` | ❌ ejemplo seguro imposible |

**Causas en el código** (`private_citizen_generation.py:130-152`, `private_api.py:183-231`):

1. **Las señales se comprueban en una sola dirección.** Solo se rechaza si la *afirmación* tiene una señal que la *cita* no tiene. Una negación, una excepción o una condición de la cita que **desaparece** en la afirmación **no se detecta**. La comprobación inversa existe solo para la *reparación* (`private_api.py:219-226`, `condition_omitted`), así que un borrador inicial malo pasa y uno reparado bueno se rechaza.
2. **Léxico en lugar de semántica:**
   - `pued\w*` no reconoce "podrá/podrán".
   - `deb\w*` no reconoce "presentará" (futuro deóntico, muy habitual en las ordenanzas).
   - "tienes que", "hay que" y "es necesario" no están en la lista.
   - `obligator\w*` no reconoce "obligación".
3. **Los números no se normalizan:** "1" frente a "01", "uno" frente a "1", "S/ 50.00" frente a "50".
4. **El ámbito no se tiene en cuenta:** un "no" en cualquier lugar de la cita valida cualquier "no" de la afirmación.
5. **Códigos mal etiquetados:** si una cita no es relevante, se informa `paraphrase_unsupported/permission_scope` (`private_api.py:195-197`). La observabilidad engaña.
6. **Todo o nada:** una sola afirmación inválida invalida toda la respuesta. La reparación solo cubre `term_overlap` y `modality`.

**Alternativas comparadas**

| Opción | Detecta inversión | Reduce falsos rechazos | Costo / latencia | Riesgo | Veredicto |
|---|---|---|---|---|---|
| a) Ajustar las regex actuales | Parcial | Parcial | 0 | Juego del gato y el ratón | Insuficiente por sí sola |
| b) **Afirmaciones estructuradas + reglas deterministas bidireccionales** | **Sí** (polaridad, modalidad, condición, número, en ambas direcciones) | **Sí** (tabla de modalidad, normalización de números) | 0 (el mismo LLM devuelve los campos) | Bajo, auditable y fácil de probar | **Recomendada como base** |
| c) Verificación semántica con LLM juez | Alta en general | Alta | +1 llamada por afirmación dudosa (~+30–60 % de costo) | Un LLM validando a otro LLM; difícil de probar | Solo como segunda capa, **si las métricas de (b) lo justifican** |
| d) Modelo NLI local | Media en español jurídico | Media | CPU local y dependencia nueva | Calidad incierta en español jurídico | No por ahora |
| e) Reparación dirigida | — | Sí | +1 llamada | Ya existe | Mantener, pero alimentada con códigos precisos de (b) |
| f) Respuesta parcial segura | — | Sí, en la experiencia | 0 | Debe declarar lo que omite | **Recomendada** |

**Diseño propuesto (b + e + f):**

- El LLM devuelve, para cada afirmación: `{type, statement, source_id, quote, polarity: affirm|deny, modality: permitted|required|prohibited|informative, conditions: [texto literal de la cita], numbers: [...]}`.
- El validador **recalcula** polaridad, modalidad, condiciones y números **desde la cita** con reglas propias:
  - Tabla de verbos: podrá/podrán/puede/se permite → *permitted*; deberá/presentará/debe/tienes que/es obligatorio → *required*; no podrá/prohibido/está prohibido → *prohibited*.
  - Normalización de números: `un (01)` → 1, palabras numéricas → dígitos, montos.
- Se exige coincidencia en **ambas direcciones**: lo que declara el modelo, lo que dice la cita y lo que dice la afirmación. Las condiciones literales de la cita ("a solicitud del interesado", "salvo…", "siempre que…") deben aparecer en la afirmación o en una afirmación del mismo bloque.
- Los tipos `amount`, `deadline` y `sanction` tienen reglas más estrictas (número y unidad idénticos, sin paráfrasis libre del monto).
- Tipo `illustrative_example`: se genera **a partir de afirmaciones ya validadas**, sin señales normativas nuevas, con verbos y números tomados de esas afirmaciones, y se muestra rotulado como "Ejemplo ilustrativo". Si falla, se omite sin abstenerse.
- **Respuesta parcial:** las afirmaciones válidas se muestran. Si una afirmación crítica para la pregunta falla (por ejemplo la del monto o la del requisito pedido), se dice expresamente "No pude confirmar en los documentos …". Se abstiene solo si no queda ninguna afirmación que responda la pregunta.
- Lo que **no** resuelve: los conflictos normativos (como la renovación, ya marcada *legal hold*) y la vigencia. Eso sigue siendo revisión humana. No se inventan validaciones jurídicas.

### F. LangGraph y orquestación

| # | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|
| F1 | El grafo documental es acíclico, con `recursion_limit=10` y sin bucles. **Correcto.** | `graph.py:40-57`. | OK | — | Conservar. |
| F2 | `HybridConversation` es un `StateGraph` de un solo salto; casi toda la lógica está en `_interpret` (unas 100 líneas de `if`). LangGraph aporta poco ahí. | `private_hybrid.py:56-214`. | RD | Media | Dos opciones: (i) nodos reales `interpret → {general, documentary, followup, clarify}` con condiciones declarativas, o (ii) una función simple. Recomiendo (i), porque deja la traza en el estado. |
| F3 | El grafo se reconstruye en cada mensaje (`HybridConversation(self)` en cada `respond`). | `private_api.py:363-364`. | MR | Baja | Compilarlo una vez. |
| F4 | Decisiones duplicadas: `local_reply` en tres lugares (`free_chat`, `route`, `answer`), además de la doble interpretación (B4). | — | RD | Media | Una sola decisión. |
| F5 | El estado del resultado vive en atributos mutables del generador (`self.generator.repair_*`, `last_validation_codes`), protegido solo por el `Lock` global. | `private_api.py:168-263`. | RD | Media | Moverlo a `RAGState`. |
| F6 | Una sola razón de abstención para el ciudadano (`ABSTENTION`), sin importar si faltó evidencia, falló la validación, la pregunta está fuera de cobertura o no hay TUPA. | `graph.py:12-13,157-159`. | LF | Alta | Abstenciones con causa (H3). |
| F7 | `except Exception` amplio en `_generate`: cualquier error se convierte en un código. Es correcto para no filtrar datos, pero oculta errores de programación. | `private_api.py:252-263`. | MR | Baja | Registrar `error_type` (ya existe en parte) y separar los errores de programación en las pruebas. |
| F8 | Reintentos: `max_retries=0` en todas partes y una sola reparación. No hay bucles ni reintentos ocultos. **Correcto.** | — | OK | — | — |

### G. Backend, seguridad y presupuesto

| # | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|
| G1 | **Legacy:** `POST /ollama/config` sin autenticación permite cambiar `openai_model`, `temperature` y `max_tokens` del proceso. Si el despliegue en Render está activo, cualquiera puede subir el costo por mensaje y no hay límite de solicitudes en `/chat`. | `app/main.py:202-210,229`. `.env.render.example`. | DC (seguridad) | **Crítica si está desplegado** | Sin tocar el legacy: confirmar si Render está activo y, si lo está, suspenderlo o protegerlo en la plataforma. Corregir el código requiere tu autorización expresa. |
| G2 | Cualquier excepción del proveedor (timeout, 5xx, red) ejecuta `budget.halt(...)`, que se **guarda en disco**. El chat queda bloqueado hasta editar el libro a mano. Ya existe una "recuperación" ad hoc (`recover_legacy_chat_cap`) para un caso parecido. | `budget.py:125-128,152-155`; `persistent_budget.py:127-130,137-167`. | DC (disponibilidad) | Alta | Separar dos casos: si la llamada es incierta, conservar la reserva (correcto) **sin** bloquear; usar un *circuit breaker* con enfriamiento y bloquear solo cuando se agote el presupuesto o haya uso fuera de lo reservado. |
| G3 | La reserva es unas 3.6 veces el consumo real (USD 0.0825 frente a 0.0228). Con el tope de USD 0.10, la activación se bloquea pronto (`reserved >= limit`). | `.venv/rag_v2_real_budget.json`; `private_api.py:666`. | LF | Media | Ajustar la cota de entrada (bytes → tokens con `tiktoken`, que ya es dependencia) y liberar lo no usado (ya ocurre en `settle`). Revisar por qué hay reservas sin liquidar (fallos inciertos). |
| G4 | `RunBudget.events` crece sin límite y `report()` lo devuelve entero en `/experimental/real/status`. | `budget.py:91-102`. | DC (menor) | Baja | Ventana acotada. |
| G5 | Cuando hay 32 sesiones se hace `holder["sessions"].clear()` y **se expulsa a todos**. Las sesiones viven en memoria y se pierden al reiniciar. | `private_api.py:560-561`. | RD | Baja (hoy) / Alta (piloto) | Usar LRU con expiración y almacenamiento persistente para el piloto. |
| G6 | Hay un `Lock` global: todas las solicitudes se procesan de una en una. Combinado con B6, una llamada lenta bloquea a todos. | `private_api.py:485,595`. | RD | Media (piloto) | Bloquear por sesión y que el presupuesto tenga su propio candado (ya lo tiene). |
| G7 | `free_chat` lee el cuerpo completo (`await request.body()`) **antes** de comprobar el tamaño. `/query` sí lo lee en *stream*. | `private_api.py:577-579`. | DC (menor) | Baja | Leerlo en *stream* como `/query`. |
| G8 | El acceso exige `Host == 127.0.0.1:8769` y cliente local. **Correcto para un experimento, pero el sistema no se puede desplegar tal cual.** | `private_api.py:491-498`. | LF | — | El piloto necesita autenticación real, TLS, CORS explícito y límite de solicitudes por IP o sesión. |
| G9 | `_public_openai_tls` rechaza la conexión si el emisor del certificado contiene "norton" (un antivirus concreto, codificado a mano). TLS hacia Postgres sigue con `require`, sin `verify-full` (documentado como pendiente). | `private_api.py:71-77`; `PENDIENTE_TLS_ESTRICTO.md`. | RD | Media | Fijar la CA de Supabase y usar `verify-full`. Eliminar la lista negra por nombre de proveedor. |
| G10 | *Prompt injection* documental: las fuentes se marcan como no confiables en el prompt, las citas son literales y verificadas, y el intérprete no tiene herramientas. **El riesgo es bajo.** Lo pendiente: el historial (que incluye respuestas del LLM general) entra en el prompt del intérprete, y `answer` de la ruta general se muestra sin validar contra fuentes (solo se filtran palabras municipales). | `private_hybrid.py:117-135,193-196`. | RD | Media | Marcar las respuestas generales en la interfaz como "información general, no normativa". No pasar respuestas generales previas como historial con autoridad. |
| G11 | Secretos: no se encontraron credenciales en archivos versionados. Los ejemplos usan marcadores. Los registros no guardan texto. **Correcto.** | `git grep` de patrones. | OK | — | — |

### H. Frontend y experiencia de usuario (`app/web/index.html`, modo privado)

| # | Hallazgo | Evidencia | Tipo | Sev. | Recomendación |
|---|---|---|---|---|---|
| H1 | El mensaje del ciudadano **aparece solo cuando llega la respuesta**. Mientras espera ve "PachaBot está escribiendo" sin su pregunta, y si hay error su mensaje nunca aparece. | `sendMessage`: `appendMessage(text,"user")` va después de `response.json()`. | DC (UX) | Alta | Mostrar el mensaje de inmediato, con estado "enviando" y "reintentar". |
| H2 | `#messages` no tiene `role="log"` ni `aria-live`: los lectores de pantalla no anuncian las respuestas. | `index.html:620`. | DC (a11y) | Media | `role="log" aria-live="polite"`. |
| H3 | Abstención genérica ("No dispongo de evidencia documental habilitada…"), sin decir por qué ni qué hacer. | `graph.py:12`. | LF | Alta | Mensajes según la causa: fuera de cobertura, monto en TUPA, no confirmado, error técnico. Los datos de contacto de la oficina debe darlos la municipalidad; no se deben inventar. |
| H4 | 👁 Tipografía pequeña: metadatos 11 px, referencias 12 px y mensajes 14.5 px, poco para personas mayores. | Líneas 283, 296, 450, 466. | RD | Media | Base de 16–18 px, contraste AA y botones de al menos 44 px (ya en móvil). |
| H5 | No hay *timeout* ni `AbortController`. Con hasta 3 llamadas GPT (45 s cada una, más la del intérprete sin límite), la espera puede pasar de 2 minutos sin información. | `sendMessage`. | DC (UX) | Media | Mensajes de espera por etapas ("Buscando en las ordenanzas…"), un *timeout* de cliente y "reintentar". |
| H6 | Botones de ejemplo: "¿Cuánto cuesta este trámite?" lleva casi seguro a una abstención (sin TUPA y sin referente), una mala primera impresión. | `index.html:633-636`. | LF | Media | Botones que coincidan con la cobertura real (las 8 intenciones). |
| H7 | Los controles de costo (activar, presupuesto en USD, casilla de facturación) están en la misma interfaz que el ciudadano. Es aceptable en un simulador privado, pero no en un piloto. | `#real-controls`. | RD | Media (piloto) | Separar una vista de operador y una vista ciudadana. |
| H8 | `response.json()` se llama antes de comprobar `response.ok`. Una página de error en HTML lanza una excepción y se muestra el mensaje genérico. | `sendMessage`. | DC (menor) | Baja | — |
| H9 | Las respuestas por pasos no se presentan como lista (ver D2). | — | LF | Media | Mostrar `steps[]` como `<ol>`. |
| H10 | 👁 Responsive: hay *media queries* a 860 y 800 px. Hace falta verificarlo visualmente en 360 px y con zoom al 200 %. | — | Por verificar | — | — |

### I. Pruebas y calidad

| # | Hallazgo | Evidencia | Tipo | Sev. |
|---|---|---|---|---|
| I1 | `pytest` a secas (con `pytest.ini`, `testpaths=tests`) da **527 aprobadas, 6 fallidas y 127 errores**. 131 de esos errores son `FileNotFoundError: .venv/stage7_protected_hashes.json`. El runner `scripts/run_rag_v2_local_suites.py` los separa en "historical", pero un clon limpio o una CI no lo sabe. | Ejecución local. | DC (reproducibilidad) |
| I2 | `test_private_api` copia `etapa7_4/evaluation/v1-98bb0f74ef81aadc/`, que está **ignorado por git** (`.gitignore:48`). En un clon limpio falla. Además `PLAN_FILE` apunta a ese directorio sin seguimiento. | `git check-ignore`. | DC |
| I3 | **Las 32 formulaciones** (`fixtures/semantic_paraphrases.json`) solo se comprueban como inventario (que haya 8×4 y que las anclas existan). **Nunca pasan por el enrutamiento, la recuperación ni la validación**, ni siquiera sin conexión. | `test_semantic_robustness.py`. | NI |
| I4 | No hay pruebas de falsos aceptados del validador: no hay casos de inversión de negación, obligación inventada ni condición omitida en el borrador inicial (`test_private_repair.py:139` lo cubre solo para la reparación). | Sección 3.E. | NI |
| I5 | Las pruebas del intérprete simulan el LLM con respuestas ideales. Faltan casos de enum inválido, claves extra, *timeout* y el caso "cuánto cuesta" como seguimiento. | `test_private_hybrid.py`. | NI |
| I6 | No hay pruebas de conversaciones de varios turnos con cambio de tema (B3), ni de presupuesto bloqueado por un error transitorio (G2), ni de UX (mensaje inmediato, `aria-live`). | — | NI |
| I7 | La evaluación real 04 (18/18) usaba otro generador (selector de citas sin paráfrasis): **no mide el chat ciudadano**, como reconoce el propio proyecto. | `RESULTADOS_EVALUACION_REAL_04.md`. | Nota |

---

## 4. Mejoras priorizadas

Escala: Impacto ciudadano (IC) y Riesgo de información incorrecta (RI) en A/M/B; Esfuerzo (E) en S ≤ 1 día, M 2–4 días, L ≥ 1 semana.

### P0 — Críticas

| ID | Mejora | Hallazgos | IC | RI | E | Depende de | ¿Prueba real? |
|---|---|---|---|---|---|---|---|
| P0-1 | Confirmar el estado del despliegue legacy en Render. Si está activo, suspenderlo o protegerlo en la plataforma. El cambio de código requiere autorización. | G1 | A | B | S | — | No |
| P0-2 | Validador bidireccional: polaridad, modalidad (tabla de verbos), condiciones, números normalizados y códigos correctos. | E (1-5), I4 | A | **A** | M | P0-3 | No (sin conexión) |
| P0-3 | Batería *golden* del validador sin conexión: al menos 60 pares fiel/infiel por tipo (inversión, obligación inventada, condición omitida, número, monto, ejemplo). | I4 | — | A | S-M | — | No |
| P0-4 | Presupuesto: no bloquear de forma permanente por un fallo transitorio, *circuit breaker* y libro fuera de `.venv/`. | G2, A8 | A | B | S | — | No |
| P0-5 | *Timeout* en el intérprete y un solo cliente OpenAI. | B6 | A | B | S | — | No |
| P0-6 | Corregir los errores conversacionales comprobados: "cuánto cuesta" convertido en simplificación, `active_topic`, cadena de temas y "¿Puedes precisar?" convertido en ruta documental. | B1, B2, B3, B5 | A | M | S-M | P1-1 recomendado | No (con LLM simulado) |

### P1 — Altas

| ID | Mejora | Hallazgos | E |
|---|---|---|---|
| P1-1 | Intérprete único con salida estricta (`json_schema`, enum) que produzca `standalone_query`, `topic` y `needs_prior_evidence`, y eliminar la reinterpretación con regex. | B4, B7, F4 | M |
| P1-2 | Respuestas parciales seguras y abstenciones con causa (modelo y mensajes). | D4, F6, H3 | M |
| P1-3 | Tipos de respuesta: definición, requisitos, procedimiento por pasos, prohibición o condición, monto o plazo, y ejemplo ilustrativo validado. | D1, D2, D3, H9 | M-L |
| P1-4 | Desacoplar el chat de `evaluation/`: módulo `chat/`, configuración propia y validación por hash del corpus, no del código. | A1, A2, A3, A6 | M |
| P1-5 | Embeddings persistentes (5.1) y búsqueda sin enviar el corpus en cada consulta. | A4, A5 | S-M |
| P1-6 | Evaluación de las 32 formulaciones: (a) recuperación sin conexión con vectores reales guardados (requiere un embebido pagado único de unos USD 0.001); (b) extremo a extremo pagado con autorización. | I3, C2, B11 | M |
| P1-7 | Descartar solo el padre incompleto. | C1 | S |
| P1-8 | Reproducibilidad de pruebas: marcar las suites históricas (`-m historical`), versionar o regenerar los artefactos que faltan y dejar `pytest` en verde en un clon limpio. | I1, I2 | S |
| P1-9 | Experiencia mínima: mensaje inmediato, `aria-live`, mensajes de espera por etapas y botones de ejemplo dentro de la cobertura. | H1, H2, H5, H6 | S-M |

### P2 — Medias

- Calibrar `min_similarity` y la puntuación con recall@4 (C2).
- Búsqueda determinista por número de artículo (C7).
- Metadatos de vigencia (C4) y revisión del art. 17 (C5).
- Bloqueo por sesión y sesiones LRU (G5, G6).
- Lectura en *stream* del cuerpo (G7).
- Eventos acotados (G4).
- Ajustar la reserva con `tiktoken` (G3).
- `verify-full` con CA fijada (G9).
- Tipografía y contraste (H4).
- Vista de operador separada (H7).
- Limpiar el repositorio (A7).
- Estado de resultados en `RAGState` (F5).
- Compilar el grafo una sola vez (F3).

### P3 — Futuras

- Registro de dominios (5.4) para licencias y anuncios, con su propio corpus y revisión jurídica.
- Incorporar el TUPA vigente.
- Autenticación y despliegue del piloto (TLS, límite de solicitudes, sesiones persistentes).
- Integración con Telegram o WhatsApp sobre el mismo motor.
- Recuperación híbrida o *reranker* **solo si** la evaluación P1-6 muestra fallos de recuperación que no se resuelven con lo anterior.
- Verificación semántica con LLM juez **solo si** la tasa de afirmaciones dudosas tras P0-2 lo justifica.

---

## 5. Arquitectura propuesta

**Conservar:**

- El grafo documental acíclico.
- `Catalog` inmutable.
- Las citas literales verificadas.
- La recuperación por artículo completo.
- La reserva previa de presupuesto.
- Los registros con hashes.
- El endurecimiento HTTP del simulador.
- La separación del legacy.
- La exclusión de los artículos sustituidos.

**Modificar:**

- El validador (P0-2).
- El intérprete (P1-1).
- El presupuesto (P0-4).
- Los mensajes de abstención (P1-2).

**Simplificar:**

- Eliminar la doble interpretación y los `local_reply` triplicados.
- Quitar los *flags* mutables del generador.
- Eliminar la dependencia del chat respecto de `PLAN_ID` y `evaluation/`.

**Añadir:**

- Tipos de respuesta.
- Respuesta parcial.
- Embeddings persistentes.
- Estado de corpus explícito.
- Metadatos de vigencia.
- Registro de dominios.

```
app/rag_v2/chat/
  config.py         # corpus_manifest, estado (experimental|approved), límites, timeouts
  interpreter.py    # 1 llamada → {route, standalone_query, topic, needs_prior_evidence} (json_schema)
  graph.py          # interpret → {general | documentary | followup | clarify}  (LangGraph, estado tipado)
  retrieval.py      # ParentRetriever + búsqueda por artículo + vector store persistente
  answer_types.py   # definition | requirements | procedure | rule | amount_deadline | example
  validation.py     # reglas bidireccionales (tabla de modalidad, números, condiciones)
  abstention.py     # causa → mensaje ciudadano
  budget.py         # reserva + circuit breaker (sin bloqueo permanente por fallo transitorio)
app/rag_v2/evaluation/  # consume chat/, nunca al revés
```

### 5.1 Decisión: almacén vectorial

| Opción | Pros | Contras |
|---|---|---|
| A) Tabla pgvector experimental (`rag_v2.chunks` con `corpus_status`) | Escala a licencias y anuncios, sirve con varias instancias y reutiliza `SEARCH_SQL` | Requiere migración y escrituras en Supabase (hoy prohibidas por diseño) |
| B) Vectores guardados en archivo local, con clave `content_sha256`, y búsqueda en memoria (numpy) | Sin red, sin costo al reiniciar y latencia mínima. Con 95 fragmentos es más que suficiente | No sirve con varias instancias ni con miles de fragmentos |
| C) Lo actual (CTE con el corpus en cada consulta) | Ninguna escritura | ~3 MB por consulta, nuevo embebido pagado en cada arranque y sin índice |

**Recomendación:** B ahora (esfuerzo S, sin cambiar la frontera de "no escrituras remotas"). A cuando se incorporen licencias y anuncios o haya despliegue de piloto. Retirar C.

### 5.2 Decisión: validación

Opción (b) + (e) + (f) de la sección 3.E. Un LLM juez solo si, tras P0-2 y P1-6, más del 5 % de las afirmaciones reales quedan como "dudosas" en revisión humana.

### 5.3 Respuestas guiadas para procedimientos

`procedure` = lista ordenada de pasos. Cada paso es una afirmación validada con su cita y una condición literal si existe. Se completa con "Antes de empezar" (requisitos) y "Lo que no pude confirmar" (por ejemplo, el monto si falta el TUPA). Se presenta como `<ol>`. Así se cubren los procedimientos de más de 3 pasos sin aflojar la validación.

### 5.4 Extensibilidad a licencias y anuncios

Hoy hay vocabulario en el código: `CONCEPT_PATTERNS`, `LEGAL`, `SPECIFIC_REQUEST`, las frases de `PrivateProcedureRetriever` y los saludos que mencionan "comercio ambulatorio". Propuesta: `data/domains/<dominio>.json`, con corpus, sinónimos documentados, anclas de procedimiento y mensajes de cobertura. El motor no cambia; cada dominio necesita su ingesta, su revisión jurídica y su propio banco de preguntas.

---

## 6. Plan de implementación

Cada fase es pequeña, se puede verificar y no toca el legacy, los documentos originales ni los resultados históricos.

| Fase | Alcance | Criterios de aceptación | Pruebas |
|---|---|---|---|
| **F0 · Línea base** (S) | P0-1 (decisión operativa), P1-8 (pytest verde en clon limpio) y libro de presupuesto y registros en `data/runtime/rag_v2/` (migrando el libro actual sin perder datos). | `pytest` sin errores en un clon limpio; suites históricas marcadas y omitidas con un motivo explícito. | CI local que replique un clon limpio. |
| **F1 · Validador** (M) | P0-3 primero (pruebas en rojo) y luego P0-2. | 100 % de la batería *golden*; los casos 1 y 7 de la sección 3.E rechazados; 2, 3, 5 y 6 aceptados; 4 y 5 con el mismo veredicto; códigos de rechazo correctos; las pruebas actuales de reparación siguen en verde. | Sin conexión y deterministas. |

> **Corrección (F1, 29-11-2026):** el caso 4 no es un falso aceptado. "Tienes que presentar" equivale a "Debes presentar" (caso 5), y en las ordenanzas "presentará" expresa una obligación (futuro deóntico). El defecto real era la **incoherencia**: dos paráfrasis equivalentes recibían veredictos distintos. Ahora ambas se aceptan. Una obligación realmente inventada ("podrá presentar" convertido en "tienes que presentar") se rechaza: caso golden `mod-03`.
| **F2 · Conversación** (M) | P0-5, P0-6, P1-1. | Guiones de varios turnos sin conexión (LLM simulado): costo como seguimiento, cadena de 3 temas, postres o feria convertido en ruta documental, enum inválido y *timeout*; nunca "¿Puedes precisar?" si hay una consulta municipal completa. | `test_private_hybrid` ampliado y guiones JSON. |
| **F3 · Respuestas** (M-L) | P1-2, P1-3, P1-7. | Procedimiento de 5 pasos validado y presentado como lista; respuesta parcial con "no pude confirmar"; abstención con causa; ejemplo ilustrativo solo derivado de afirmaciones validadas. | Sin conexión con fuentes reales del corpus y LLM simulado. |
| **F4 · Motor** (M) | P1-4, P1-5, P0-4. | El chat arranca sin `PLAN_ID`; reiniciar no genera llamadas pagadas de embebido (vectores guardados); ninguna consulta envía el corpus a Postgres; un error transitorio no bloquea el presupuesto. | Pruebas de arranque y de presupuesto. |
| **F5 · Evaluación** (M) | P1-6 + 30–50 preguntas reales de ciudadanos (anonimizadas, aportadas por la municipalidad). | Métricas de la sección 7 calculadas y umbrales del piloto cumplidos. | **Requiere autorización de gasto** (estimado: 32 preguntas por unos USD 0.10–0.20 reales y USD 0.5 de reserva; hace falta `RAG_V2_ALLOW_HIGHER_BUDGET`). |
| **F6 · Experiencia** (S-M) | P1-9, H4, H7, H8. | 👁 Revisión visual a 360 px y con zoom al 200 %; lector de pantalla anuncia las respuestas; prueba con 3–5 personas mayores. | Pruebas de estructura HTML + revisión manual. |
| **F7 · Escala** (L) | P3: dominios, TUPA, despliegue del piloto. | Licencias y anuncios con su propio banco de preguntas aprobado. | Por dominio. |

> **Hallazgos durante la implementación (29-11-2026):**
> - **F4:** en el commit auditado el chat privado no podía arrancar. `PrivateFreeChat._limits()` pedía `llm_calls=2` y `GraphLimits` solo admite 0 o 1. Las pruebas no lo detectaban porque creaban el chat sin su constructor.
> - **F3:** LangGraph descarta en silencio las claves que no están en `RAGState`. En el grafo real se perdían `citations` y `validated_context`, así que el chat nunca mostraba citas y "explícamelo más fácil" no podía reutilizar la evidencia. Las pruebas usaban grafos simulados. Ahora el chat compila el grafo con su propio estado (`PrivateRAGState`) y hay una prueba de extremo a extremo con el corpus real.

Orden de dependencias: F0 → F1 → (F2 ∥ F4) → F3 → F5 → F6 → F7. F1 es la que más reduce el riesgo jurídico.

---

## 7. Estrategia de evaluación

**Banco de pruebas** (versionado y sin respuestas inventadas: cada caso esperado lleva su ancla en el corpus):

1. Las 32 formulaciones (8 intenciones × formal, coloquial, indirecta y con errores ortográficos).
2. 30–50 preguntas reales de ciudadanos (registro o mesa de partes), etiquetadas por un revisor.
3. Preguntas que deben producir abstención: costos sin TUPA, licencias, anuncios, una dirección concreta ("¿mi esquina está prohibida?"), conflictos (renovación).
4. 10 guiones de varios turnos (seguimiento, pronombres, "más fácil", "dame un ejemplo", cambio de tema).
5. Batería *golden* del validador (P0-3).
6. Casos adversos: instrucciones dentro de la pregunta y textos fuera de dominio.

**Métricas y umbrales sugeridos para un piloto:**

| Métrica | Cómo se mide | Umbral |
|---|---|---|
| Afirmaciones jurídicamente incorrectas (derecho, obligación, excepción, monto o sanción inventados, o sentido invertido) | Revisión humana de cada afirmación | **0 críticas**; ≤ 2 % menores |
| Falsos aceptados del validador | Batería *golden* | 0 % |
| Respuesta en preguntas que sí se pueden responder | Bancos 1 y 2 | ≥ 80 % (completa o parcial) |
| Abstención correcta en preguntas que no se pueden responder | Banco 3 | ≥ 95 % |
| Aclaraciones innecesarias | Bancos 1, 2 y 4 | ≤ 5 % |
| Recall@4 del artículo esperado | Ranking guardado en los registros | ≥ 90 % por intención |
| Precisión de las citas (la cita respalda la afirmación) | Revisión humana | ≥ 95 % |
| Resolución de seguimientos | Banco 4 | ≥ 90 % |
| Latencia p50 / p95 | Registros | ≤ 8 s / ≤ 20 s |
| Costo real por pregunta | Libro de presupuesto | Reportado; objetivo ≤ USD 0.005 |

**Controles de seguridad:**

- Las métricas de costo e incorrección se miden sin texto del ciudadano en los registros. El texto solo aparece en un banco anonimizado.
- Revisión jurídica del corpus antes del piloto.
- Ejecución pagada solo con autorización explícita y presupuesto declarado.

---

## 8. Conclusión: ¿listo para piloto?

**No todavía.** La base técnica es sólida en trazabilidad, aislamiento y control de costos, pero hoy:

1. El validador **acepta respuestas con el sentido invertido, obligaciones inventadas y condiciones omitidas** (comprobado), y a la vez rechaza paráfrasis correctas.
2. **Todo el corpus está pendiente de revisión jurídica**, y el código impide usarlo una vez aprobado.
3. El chat **no se puede desplegar** tal cual: solo funciona en localhost, con sesiones en memoria, un candado global y un presupuesto que se bloquea ante cualquier error.
4. No hay evaluación del chat ciudadano con preguntas reales (la evaluación 04 no aplica).

**Condiciones mínimas para pasar a piloto:**

- F0–F5 completadas.
- 0 afirmaciones críticas incorrectas en el banco de evaluación revisado por una persona.
- Revisión jurídica del corpus de comercio ambulatorio (incluidos el art. 17 y el conflicto de renovación).
- Estado del legacy en Render resuelto.
- Abstenciones con causa y camino alternativo validado por la municipalidad.
- Revisión de UX con usuarios mayores (F6).
- Autenticación y límite de solicitudes para el entorno del piloto.

El piloto debe limitarse a **comercio ambulatorio**. Licencias y anuncios no tienen corpus y deben responder con una abstención explícita hasta tenerlo.
