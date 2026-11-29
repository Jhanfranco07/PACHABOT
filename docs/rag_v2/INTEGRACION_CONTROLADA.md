# Integración local controlada de RAG v2

La app ciudadana `app.main:app` conserva `/chat`, Telegram y `/simulator` con el servicio legacy. No se montó ninguna ruta RAG v2 en esa app ni se modificaron sus interfaces. El corpus experimental cubre **comercio ambulatorio**; no cubre licencias de funcionamiento ni anuncios publicitarios. Las respuestas siguen siendo experimentales y requieren revisión jurídica humana.

**Actualización de etapa 10:** el simulador web es la interfaz prioritaria de pruebas. Telegram queda fuera de esta etapa: no se modificó ni ejecutó. La vista `GET /experimental/simulator` se sirve sólo desde la app privada en loopback cuando la habilitación local está activa; no existe en `app.main:app`. Los archivos HTML, CSS y JS viven en `app/rag_v2/private_simulator.*`, no en el simulador ciudadano. La vista local muestra un formulario de token temporal y obtiene los casos exactos del plan mediante `GET /experimental/cases`; las consultas siguen exigiendo `Authorization: Bearer` en el backend. Para un caso concluyente, el backend exige además `acknowledge_cost=true`. Este reconocimiento evita envíos accidentales, pero **no sustituye autorización expresa del propietario**. La vista usa texto plano para mostrar respuestas y referencias, sin insertar HTML documental.

Véase [Prueba E2E privada](PRUEBA_E2E_PRIVADA.md) para los controles gratuitos, el recorrido de navegador con mock y el preflight de CA04. No se hizo ninguna consulta facturable desde la vista.

## Entrada privada

`app.rag_v2.private_api:app` es una aplicación ASGI **separada**. `scripts/serve_rag_v2_private.py` sólo la inicia en `127.0.0.1:8769`, con proxy headers y access log desactivados. Su ruta `POST /experimental/query` recibe únicamente `{"case_id":"CA01"}` a `CA18`; no acepta una pregunta pública arbitraria ni parámetros que seleccionen motor. La ruta `POST /experimental/disable` apaga inmediatamente las consultas de ese proceso. No hay OpenAPI/Swagger público.

El acceso exige simultáneamente `APP_ENV=development`, `RAG_ENGINE=legacy`, `RAG_V2_PRIVATE_API_ENABLED=1`, cliente loopback y `Authorization: Bearer <token>` con token de al menos 32 caracteres en `RAG_V2_PRIVATE_API_TOKEN`. Todas las condiciones se comprueban antes de construir clientes externos. El servidor se niega a iniciar sin la habilitación explícita. Detener el proceso o deshabilitarlo deja intacta la app legacy. No se debe publicar ni montar esta app detrás de un proxy o en producción.

En PowerShell local, tras **autorización independiente para cualquier prueba que consuma API**, un operador puede generar un token temporal sin imprimirlo y arrancar la app:

```powershell
$env:APP_ENV = 'development'
$env:RAG_ENGINE = 'legacy'
$env:RAG_V2_PRIVATE_API_ENABLED = '1'
$env:RAG_V2_PRIVATE_API_TOKEN = & .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
.\.venv\Scripts\python.exe -m scripts.serve_rag_v2_private
```

No se agregó un token a `.env` ni se ejecutó una consulta real desde este endpoint. Un cliente privado debe enviar el token en la cabecera y un ID de caso del plan. No compartir el token ni registrar la cabecera. Para volver a legacy, detener el servidor privado o llamar a `/experimental/disable` con el token; Telegram y el simulador nunca cambian de motor.

## Controles internos

En la primera consulta autorizada, la app reconstruye el plan publicado de 7000 bytes y exige el ID `98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f`. Si existe el exportado local, coteja también su inventario, checksums y contenido. Exige `RAG_ENGINE=legacy`, 13 solicitudes máximas de embeddings, 11 LLM y cero reintentos. Revalida la cadena TLS pública de OpenAI, modelos por GET y pgvector con lectura antes de construir el grafo. Reutiliza `Catalog`, `ParentRetriever`, `ExperimentalPgStore` con SQL de sólo lectura, `ExperimentalGraph`, generador con cotejo literal y compuerta de pertinencia. Un caso no concluyente se abstiene sin construir proveedores. La respuesta expone sólo estado, texto experimental, referencias acotadas, aviso y costo de uso calculado.

El presupuesto `RunBudget` se comparte durante la vida del proceso, reserva antes de cada solicitud, no reembolsa solicitudes inciertas y detiene llamadas al alcanzar USD 0.10 o el máximo de solicitudes. Cada caso se intenta una sola vez por proceso. **El límite es por proceso y no es un tope de facturación de la cuenta**; reiniciar el servidor reinicia el contador y exige nueva autorización operacional. El código no escribe documentos en Supabase ni habilita evidencias pendientes en el flujo ordinario.

## Pruebas y estado

Las pruebas `test_private_api.py` verifican cierre por defecto, token, loopback, entorno de desarrollo, entrada estricta, ausencia de OpenAPI, desactivación, abstención sin proveedor, rechazo de repetición y detección de plan alterado antes de llamadas. `test_local_entrypoint_isolation.py` verifica que `/chat` y el simulador ciudadano sigan en legacy. La suite portable terminó con **256 aprobadas, 4 omitidas, 2 deseleccionadas** y dos advertencias; integración local, **83 aprobadas** y dos advertencias. También se invocó una vez la app privada por `TestClient` con CA02: HTTP 200, abstención, cero referencias y costo USD 0, tras preflight gratuito real. Las pruebas con dobles y esa consulta gratuita no constituyen una nueva evaluación pagada de este endpoint. La auditoría histórica de 45 archivos sigue bloqueada por archivos privados.

Antes de habilitar cualquier acceso más amplio hace falta autenticación y autorización institucional, un presupuesto y registro centralizado entre procesos, revisión jurídica de respuestas, control operativo de certificados, cobertura de las otras áreas y una decisión expresa de producto. La evaluación real 04 (18/18 automática) acreditó su plan y código evaluado; esta app privada se añadió después y no formó parte de esa corrida.

## Revisión previa a GitHub

La rama de trabajo sigue siendo `feature/rag-v2-langgraph`. No se hizo `git add`, commit, push ni merge. El diff no contiene secretos detectables con patrones de claves OpenAI o DSN con contraseña. Se retiraron rutas privadas de certificado y la referencia concreta de proyecto de los informes propuestos. Las síntesis de evaluaciones 03 y 04 contienen resultados agregados y referencias al corpus jurídico ya publicado, sin conversaciones privadas ni respuestas brutas del proveedor. **Archivos candidatos a versionar, pendientes de aprobación del propietario:**

```text
.gitignore
requirements.txt
app/rag_v2/evaluation/real_corpus.py
app/rag_v2/evaluation/results.py
app/rag_v2/evaluation/published_snapshot.py
app/rag_v2/orchestration/generator.py
app/rag_v2/orchestration/graph.py
app/rag_v2/private_api.py
scripts/check_rag_v2_tls_strict.py
scripts/evaluate_rag_v2_real.py
scripts/run_rag_v2_local_suites.py
scripts/serve_rag_v2_private.py
tests/rag_v2/test_experimental_context_plan.py
tests/rag_v2/test_experimental_selection_local.py
tests/rag_v2/test_legacy_reconstruction_local.py
tests/rag_v2/test_local_entrypoint_isolation.py
tests/rag_v2/test_post_real03_generation.py
tests/rag_v2/test_private_api.py
tests/rag_v2/test_published_snapshot.py
tests/rag_v2/test_tls_strict_probe.py
docs/rag_v2/AUDITORIA_PREVIA_EVALUACION_03.md
docs/rag_v2/CIERRE_TECNICO_ARQUITECTURA.md
docs/rag_v2/DIAGNOSTICO_Y_CORRECCIONES_POST_EVALUACION_03.md
docs/rag_v2/INTEGRACION_CONTROLADA.md
docs/rag_v2/PORTABILIDAD_Y_REPRODUCIBILIDAD.md
docs/rag_v2/PREFLIGHT_EVALUACION_REAL_03.md
docs/rag_v2/RECONSTRUCCION_LEGACY_LOCAL.md
docs/rag_v2/RESULTADOS_EVALUACION_REAL_03.md
docs/rag_v2/RESULTADOS_EVALUACION_REAL_04.md
docs/rag_v2/VALIDACION_INTEGRAL_LOCAL.md
docs/rag_v2/linea_base_publicada_v1.json
```

Quedan **excluidos** `.env` y sus copias, la CA descargada, `.venv`, `data/processed/chunks.json`, `data/processed/legacy_reconstruction_baseline_v1.json`, el exportado local del plan de 7000 bytes y los JSON/CSV/checksums individuales de las evaluaciones reales 03 y 04. `.gitignore` protege además extensiones de certificado `.crt` y `.cer`. El script de la app privada reconstruye y compara el ID del plan a partir del snapshot publicado, por lo que no necesita versionar el exportado local ignorado. Los resultados de la real 02 ya estaban versionados antes de esta etapa y no se tocaron.

## Simulador web original en entorno privado

La misma plantilla `app/web/index.html` se sirve en `/experimental/original` desde la aplicación ASGI separada en loopback. La ruta ciudadana `/simulator` conserva legacy y sus endpoints `/chat` y `/ollama/config`. La variante privada sólo aparece si el backend local habilitado entrega la plantilla con marcador privado. Un parámetro HTTP del navegador no selecciona el motor. Preguntas libres, historial visual, sugerencias, referencias y abstenciones se probaron primero con `DemoChat` sintético sin OpenAI ni Supabase.

**Demo gratuita:** únicamente el servidor `serve_rag_v2_demo.py`, con `RAG_V2_DEMO_MODE=1`, sirve `/experimental/original`, `/experimental/private-config` y `/experimental/free-chat` sin token a clientes loopback. El backend instancia exclusivamente `DemoChat` para esas preguntas. Los parámetros HTTP adicionales son rechazados; la vista ciudadana y Telegram no reciben cambios por este ajuste.

El adaptador real `PrivateFreeChat` reutiliza el plan publicado, recuperador de padres, selección de evidencia, LangGraph, generador y validación literal con límites y reserva de presupuesto. Su punto de entrada separado requiere activación local explícita. Los controles de modelo, pensamiento, temperatura y tokens del simulador quedan bloqueados en modo privado; no alteran el plan ni el generador. Véase `PRUEBA_E2E_PRIVADA.md` para el recorrido comprobado y los límites.

## Activación real local vigente

El servidor `scripts/serve_rag_v2_private_chat.py` escucha sólo en `127.0.0.1:8769`. Exige `APP_ENV=development`, `RAG_ENGINE=legacy`, `RAG_V2_PRIVATE_API_ENABLED=1`, `RAG_V2_REAL_CHAT_ENABLED=1` y `RAG_V2_REAL_BUDGET_USD` entre 0 y USD 0.10. El backend entrega una cookie de sesión local `HttpOnly` y `SameSite=Strict` al abrir el simulador original; las solicitudes de activación, chat y desactivación requieren además origen local y cabecera privada. El usuario debe marcar la confirmación de posibles cargos y activar la sesión antes de que `/experimental/free-chat` construya recursos facturables. Cualquier proceso local con acceso al mismo loopback sigue estando dentro del límite de confianza de esta solución; no se publica una ruta remota.

`PersistentRunBudget` guarda en `.venv/rag_v2_real_budget.json` la reserva previa a cada HTTP, uso reportado, llamadas y límites. Usa escritura temporal, sincronización a disco y reemplazo atómico; el límite guardado no aumenta al reiniciar aunque la variable de entorno sea mayor. Los errores inciertos detienen el presupuesto. `.venv/rag_v2_real_queries.jsonl` registra por pregunta sólo el hash de la consulta, estado y costos, sin texto ciudadano ni claves. La sesión limita ocho preguntas por proceso; los límites del plan de 13 solicitudes de embeddings, 11 LLM y 7000 bytes de contexto siguen aplicándose al total guardado. El consumo de la interfaz es una estimación/uso reportado a tarifas fijadas; no representa la factura definitiva de OpenAI.

El servidor real se inició tras preflight gratuito con el motor **desactivado** y presupuesto inicial de USD 0.10. Sólo las preguntas que el usuario envíe después de activar la sesión pueden producir llamadas pagadas. La ruta ciudadana permanece legacy y Telegram no participa.

## Conversación local y seguimiento en el simulador privado

`app/rag_v2/private_conversation.py` reconoce exclusivamente mensajes sociales completos: saludos, despedidas, agradecimientos, capacidades y ayuda inicial. Produce respuestas controladas sin construir embeddings, recuperador, pgvector ni generador. Un mensaje mixto como «hola, ¿cómo renuevo mi autorización?» no coincide con esas frases completas y conserva el flujo documental. Los seguimientos breves pueden usar la última **pregunta documental del usuario** conservada sólo en la sesión; no se incorpora ninguna respuesta anterior como evidencia. Si falta referente o el contexto supera el límite de pregunta, PachaBot pide aclaración neutral sin afirmar reglas municipales. El grafo sigue seleccionando y verificando todas las citas documentales.

El aviso general de prototipo y revisión jurídica pendiente se muestra de forma permanente en la cabecera del simulador privado. El backend sigue devolviendo el metadato `notice`; el adaptador separa el prefijo general del texto de respuesta sin cambiar la implementación de la evaluación histórica. La vista no repite ese aviso dentro de cada burbuja y sí conserva motivos específicos de abstención. La ruta ciudadana legacy y Telegram no fueron modificados para esta función.

La presentación se ajustó posteriormente: **PachaBot | Versión de pruebas** ocupa el encabezado privado y la explicación jurídica se encuentra en **Acerca de esta versión**, dentro del panel lateral. El envío de saludos funciona antes de activar el motor real; las preguntas documentales sin activación reciben HTTP 409 y permanecen en el campo. El botón y Enter comparten la misma ruta, y los controles de presupuesto y activación permanecen en el backend. El diseño visual de la plantilla compartida cambió, pero el motor ciudadano sigue en legacy.
# Conversación híbrida privada (29 de noviembre de 2026)

El simulador original privado utiliza `HybridConversation` en `app/rag_v2/private_hybrid.py`. Un grafo LangGraph enruta saludos exactos a respuesta local gratuita; preguntas generales a una llamada GPT con JSON estructurado y presupuesto persistente; preguntas municipales al recuperador RAG v2 y al validador literal existente; preguntas sin referente a aclaración. La ruta general puede derivar a documental, pero no puede afirmar reglas municipales sin fuentes. La selección determinista de términos jurídicos es una barrera conservadora, no un dictamen jurídico ni un clasificador semántico completo.

La sesión privada conserva como máximo ocho mensajes breves y la última evidencia documental validada. El historial sirve para resolver el referente, jamás como fuente normativa. «Nueva conversación» elimina ambos. El endpoint real mantiene activación y presupuesto; el ciudadano legacy y el evaluador histórico siguen separados. Las pruebas gratuitas cubren rutas y sesión con mocks; no certifican la calidad de GPT ni la pertinencia jurídica de una respuesta real.

El ajuste LLM-first lleva todos los mensajes no triviales a una única decisión estructurada del modelo. Puede devolver una respuesta general o solicitar RAG sin duplicar la llamada inicial. Para RAG, la generación documental sigue separada y protegida por el presupuesto. El backend rechaza una respuesta general que intente resolver una consulta municipal específica y mantiene la abstención documental. Las pruebas con mocks y la prueba visual sintética no constituyen validación del modelo real.
