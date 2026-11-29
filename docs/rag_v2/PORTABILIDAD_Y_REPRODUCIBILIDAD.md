# Etapa 8 — Portabilidad y reproducibilidad desde esta PC

Fecha de la nueva línea base: 28 de noviembre de 2026. Rama `feature/rag-v2-langgraph`.

## Tres niveles de verificación

| Nivel | Entrada | Afirmación permitida | Límite |
| --- | --- | --- | --- |
| Histórico | `build_plan(..., verification_mode="historical")`, `protected_audit`, `verify_bundle`, `verify_coverage_bundle` | Reproducción de la cadena original y auditoría de 45 archivos, solo si están todos sus bytes | En esta PC faltan `.venv/stage7_protected_hashes.json`, `data/processed/chunks.json` y archivos privados. Falla cerrado. |
| Publicado | `verify_published_bundle` y `build_plan(..., verification_mode="published")` | Integridad de **33 archivos disponibles** según la nueva [línea base](linea_base_publicada_v1.json), checksums previos, identidad del manifiesto y preguntas | No reproduce la auditoría de 45 archivos, ni la construcción histórica del corpus, ni valida vigencia jurídica. |
| Experimental | Plan publicado + `--execute-experimental` explícito, con manifiesto/plan, presupuesto y reconocimiento de corpus no validado | Prueba aislada del RAG v2 sobre candidatos versionados y jurídicamente pendientes | No activa el recuperador ciudadano, no aprueba documentos y requiere autorización separada para llamadas pagadas. |

El CLI conserva el modo histórico por defecto. Para usar el modo publicado se exige `--verification-mode published`. El modo de ejecución pagada es otro interruptor, `--execute-experimental`; verificar bytes no lo activa. El plan publicado incluye hashes del código relevante y de la línea base nueva, por lo que recibe un ID nuevo cuando cambian esos bytes. El modo histórico y sus pruebas no fueron reemplazados.

## Dependencias históricas y alcance publicado

- `protected_audit()` lee la línea base privada de 45 entradas y compara cada archivo original bajo `data/`. `review_manifest.build_bundle`, `coverage_review.load_baseline`, `coverage_review.build_coverage_bundle`, la revisión PDF y los verificadores que reconstruyen snapshots dependen de ella.
- `document_audit.audit()` lee `data/processed/chunks.json` legacy. Ese archivo no forma parte del corpus experimental versionado.
- Antes, `real_corpus.build_plan()` solo aceptaba la reconstrucción histórica mediante `verify_coverage_bundle`. Ahora el modo publicado valida los bytes existentes sin llamar a los constructores históricos. `evaluation_cases`, el pool experimental de 95 chunks, LangGraph, la evaluación offline y el exportador pueden ejecutarse desde los artefactos publicados.
- El bundle 7.4 conserva 192 candidatos; el plan experimental usa 95 técnicamente utilizables, aún con `pending_review`, `excluded=true` y `ready_for_embedding=false`. `_allowed` del recuperador ordinario los rechaza. Las 18 preguntas, respuestas de referencia y regla de aprobación permanecen intactas.

La nueva línea base registra ruta, SHA-256 de bytes actuales, fecha y procedencia del checkout para 33 archivos: bundle 7.4, fuentes y PDF disponibles, recetas, preguntas y snapshots publicados referenciados. Sus hashes detectan alteraciones; no reemplazan los hashes de los manifiestos previos. La verificación publicada compara además esos manifiestos y referencias cuando sus bytes históricos coinciden.

**Discrepancia conocida:** `data/raw/base_conocimiento_comercio_ambulatorio_pachacamac.txt` tiene CRLF en este checkout; el manifiesto histórico registra el hash de LF. Normalizar una copia en memoria reproduce ese hash, pero eso no prueba identidad de bytes ni autoriza reescribir el archivo. La nueva línea base registra el hash CRLF actual y reporta la discrepancia. La procedencia histórica completa permanece sin verificar.

## Plan 03 local y límites de la simulación

Comando gratuito reproducible, sin archivos privados:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 --verification-mode published --export-plan
```

El plan local resultante está en `data/rag_v2_candidates/etapa7_4/evaluation/v1-914a464f24619872/`, con `plan_id=914a464f24619872bfb11f23c8ef14182cdefc210763dde87ad82d28fc980ea3`. Está ignorado por Git, es nuevo y no sobrescribe planes ni resultados históricos. Se verificaron sus tres checksums. La simulación offline obtuvo 18/18, CA04 desde el artículo 21 y siete abstenciones antes de llamadas. Usa vectores hash y un selector local: no vuelve a demostrar resultados de OpenAI ni pgvector, ni pertinencia jurídica general.

La cota del plan es USD 0.09949255 a tarifas fijadas, con máximo 13 solicitudes de embeddings y 11 de LLM, cero reintentos, límite aplicativo USD 0.10. Antes de una evaluación real 03: confirmar disponibilidad de modelos, tarifas y presupuesto, revisar el plan nuevo y obtener autorización explícita. El preflight gratuito `--preflight-only` no completó en esta sesión por `APIConnectionError` al consultar metadatos de modelos; no se hicieron reintentos pagados. PostgreSQL respondió `SELECT 1`, transacción de solo lectura y pgvector 0.8.2.

## Pruebas y seguridad

- Unitarias portables: `test_experimental_selection_local.py`, `test_published_snapshot.py`, pruebas de grafo, selección, presupuesto y exportador con dobles locales. Una copia temporal alterada de un candidato y de una fuente fue rechazada por la nueva línea base.
- Integración local portable: 364 aprobadas, 4 omitidas, 4 pruebas individuales deseleccionadas y cinco módulos históricos omitidos de esta corrida, 2 advertencias. `pip check` sin conflictos. No se deben presentar las pruebas fuera de la corrida como aprobadas.
- Auditoría histórica: continúa bloqueada. Una prueba antigua exige igualdad exacta con un reporte offline anterior; su expectativa de salida debe revisarse por separado cuando la ruta histórica sea ejecutable, sin alterar sus criterios para simular éxito.
- Integración real: OpenAI/pgvector con el flujo actualizado, TLS estricto y validación jurídica siguen pendientes. No hubo llamadas pagadas ni escrituras remotas en esta etapa.

PyMuPDF 2.2 ahora importa y abrió los PDF originales de 15 y 20 páginas, coincidentes con el inventario publicado. Eso no sustituye las pruebas PDF históricas, que invocan la línea base privada.

La [documentación de Supabase](https://supabase.com/docs/guides/database/connecting-to-postgres) indica descargar la CA oficial del proyecto en Database Settings y configurar `sslmode=verify-full` con `sslrootcert` para comprobar cadena y hostname. La URI actual no configura `sslrootcert`; el conector usa `require`. Verificar procedencia del certificado y el hostname del pooler, probar una conexión de solo lectura con `verify-full` y recién entonces considerar un cambio de configuración. No desactivar TLS ni controles de Windows.

## Integración posterior

Antes de conectar RAG v2 con Telegram o el simulador: evaluación real 03 autorizada y revisada por caso; revisión humana de vigencia, conflictos, anexos y documentos pendientes; cobertura comprobada para licencias y anuncios además de comercio ambulatorio; pruebas de abstención fuera del conjunto fijo; TLS estricto; límites de costo y observabilidad; y autorización explícita para cambiar `RAG_ENGINE=legacy`. Hasta entonces el experimento permanece aislado.
