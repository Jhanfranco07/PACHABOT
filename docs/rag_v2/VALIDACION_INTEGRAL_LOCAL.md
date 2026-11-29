# Validación integral local y suites reproducibles

Fecha local: 28 de noviembre de 2026. Rama `feature/rag-v2-langgraph`. El motor ciudadano sigue en `RAG_ENGINE=legacy`.

## Suites y comandos PowerShell

El inventario ejecutable está en `scripts/run_rag_v2_local_suites.py`. Sus rutas y dos exclusiones individuales son explícitas. No se modificaron los criterios de las pruebas históricas.

```powershell
.\.venv\Scripts\python.exe -m scripts.run_rag_v2_local_suites portable
.\.venv\Scripts\python.exe -m scripts.run_rag_v2_local_suites integration
.\.venv\Scripts\python.exe -m scripts.run_rag_v2_local_suites historical
.\.venv\Scripts\python.exe -m pip check
```

| Suite | Alcance | Resultado observado |
| --- | --- | --- |
| Portable | RAG v2, corpus reconstruido, línea base publicada, recuperación legacy | **247 aprobadas, 0 fallidas, 4 omitidas, 2 deseleccionadas**, una advertencia |
| Integración local | Recuperador, servicio documental, conversación con dobles, FastAPI, simulador y aislamiento público | **78 aprobadas, 0 fallidas, 0 omitidas**, una advertencia |
| Histórica | Auditorías de revisión, PDF, manifiestos y reconstrucción original, más dos nodos excluidos de la portable | **Bloqueada**, código 2: falta `.venv/stage7_protected_hashes.json` original y los archivos que enumera; no ejecutada ni contada como aprobada |

Las dos deselecciones portables corresponden a pruebas de presupuesto/exportación que reconstruyen el corpus por la ruta histórica; están incluidas en la suite histórica. Las cuatro omisiones internas conservan su condición de omitidas. Las suites portable e integración **se solapan** en pruebas legacy, por lo que no deben sumarse sus aprobaciones como casos únicos. La corrida amplia anterior, antes de separar suites, registró 237 aprobadas, 6 fallidas, 127 errores y 4 omitidas; los fallos y errores restantes provenían de la dependencia histórica privada. `pip check` no reportó conflictos.

## Legacy reconstruido e integración pública

`data/processed/chunks.json` es una reconstrucción local de **263 fragmentos**: base ciudadana 74, Ordenanza 108 102 y Ordenanza 227 87. Su SHA-256 y procedencia figuran en [RECONSTRUCCION_LEGACY_LOCAL.md](RECONSTRUCCION_LEGACY_LOCAL.md). Las pruebas comprueban JSON, hashes, metadatos mínimos, repetición exacta del limpiador y fragmentador, y construcción/búsqueda TF-IDF en un directorio temporal. Las pruebas existentes del recuperador cubren artículos, prioridades y filtrado; las de conversación cubren respuestas y falta de evidencia con fixtures. Esto acredita compatibilidad técnica local, no igualdad byte a byte con el JSON de la PC anterior ni una aprobación jurídica del contenido.

`app/main.py` sigue sirviendo `/chat` y `/simulator` mediante el contenedor legacy. La prueba nueva de aislamiento verifica ambos endpoints y `/health` con el servicio de conversación simulado, sin proveedor externo, y comprueba que no existe una ruta pública RAG v2. Telegram conserva su entrada y comportamiento; no se modificó su código. El runner experimental separado exige `RAG_ENGINE=legacy`, plan y reconocimiento explícito. No se implementó un selector ciudadano nuevo ni un endpoint experimental. La vuelta segura consiste en conservar la configuración legacy actual y no iniciar el runner experimental; la integración ciudadana de RAG v2 sigue pendiente de diseño y autorización.

## RAG v2 local y plan corregido

Las pruebas portables cubren procesamiento, selección de evidencia, recuperación vectorial simulada, LangGraph, mocks de generación, literalidad, pertinencia, abstención, presupuesto y exportación. La línea base publicada verificó **33 archivos**; no representa los 45 originales. El plan `98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f` se reconstruyó **idéntico** al JSON guardado: 18 preguntas, 95 candidatos, límite de 7000 bytes, siete abstenciones esperadas y cota de referencia USD 0.0945343 frente al límite aplicativo USD 0.10. Los checksums del exportado son correctos. La simulación offline obtuvo **18/18** y **7/7** abstenciones.

La simulación usa vectores hash y un selector determinista: no predice recuperación semántica ni generación de OpenAI. La real 02 permanece en 17/18 y la real 03 en 15/18; sus resultados no fueron modificados. La revisión jurídica de las citas, el error histórico de CA03 y la restauración de la línea base privada siguen pendientes. No se recomienda solicitar aún autorización para una real 04 como validación final. Antes habría que cerrar la auditoría histórica, revisar la pertinencia documental y repetir un preflight de TLS, identidad de proyecto, disponibilidad de modelos y presupuesto bajo autorización nueva. No se hicieron llamadas pagadas, escrituras remotas, despliegues ni cambios en `main`, Telegram, el simulador o documentos originales.
