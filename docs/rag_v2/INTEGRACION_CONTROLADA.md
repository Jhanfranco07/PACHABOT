# Integración local controlada de RAG v2

La app ciudadana `app.main:app` conserva `/chat`, Telegram y `/simulator` con el servicio legacy. No se montó ninguna ruta RAG v2 en esa app ni se modificaron sus interfaces. El corpus experimental cubre **comercio ambulatorio**; no cubre licencias de funcionamiento ni anuncios publicitarios. Las respuestas siguen siendo experimentales y requieren revisión jurídica humana.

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
