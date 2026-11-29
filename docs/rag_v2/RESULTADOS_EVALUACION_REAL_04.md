# Evaluación experimental real 04 — resultado y auditoría

Ejecución única autorizada. Plan `98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f`, contexto 7000 bytes, modelos `text-embedding-3-small` y `gpt-5.4-mini-2026-03-17`. Resultados inmutables de esta corrida: `data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261129T035635Z-b3f69348ef2a/` (`evaluation_results.json`, `evaluation_results.csv`, `execution_summary.json`, `checksums.json`). Los tres hashes declarados en `checksums.json` coinciden; JSON y CSV contienen 18 casos. No se repitió la evaluación.

## Controles y presupuesto

Antes de la primera llamada facturable, la reconstrucción del plan coincidió exactamente con el JSON guardado, incluidos hashes de código y configuración, 18 preguntas, siete abstenciones esperadas y 95 candidatos. OpenAI presentó una cadena pública verificada por `certifi`, emisor Google Trust Services WE1, sin Norton en la conexión observada. Supabase completó `SELECT 1` en transacción de solo lectura con `sslmode=verify-full` y CA local. El preflight gratuito verificó ambos modelos por GET, pgvector de 1536 dimensiones, la consulta experimental de lectura y el rechazo del límite ordinario. `RAG_ENGINE=legacy` permaneció activo.

| Control de ejecución | Resultado |
| --- | ---: |
| Solicitudes de embeddings / máximo | 13 / 13 |
| Solicitudes LLM / máximo | 11 / 11 |
| Reintentos automáticos | 0 |
| Reserva acumulada antes de HTTP | USD 0.06369280 |
| Costo de uso reportado con tarifas fijadas | USD 0.01697787 |
| Límite aplicativo | USD 0.10 |
| Estado | Completo, sin parada presupuestaria ni casos sin ejecutar |
| Escrituras remotas / activación ordinaria / aprobaciones legales | 0 / no / 0 |

El costo es un cálculo sobre tokens de uso reportados, **no** la factura de la cuenta. La reserva quedó bajo el límite y no hubo reintentos.

## Resultados

La regla automática original aprobó **18/18 (100 %)**. Las siete abstenciones previstas fueron **7/7**; los once casos documentales respondieron. Hit@1 fue **8/11 (72,73 %)** y MRR **0.83636364**, calculados en el ranking vectorial bruto anterior a la expansión por padre, con rangos `2, 1, 5, 1, 2, 1, 1, 1, 1, 1, 1`. Las **11/11 citas** intentadas figuran literalmente en su fuente seleccionada, y los once pasajes esperados estuvieron en el contexto. Literalidad y aprobación automática no equivalen a pertinencia jurídica completa.

| Caso | Estado automático | Rango esperado | Evidencia emitida / observación |
| --- | --- | ---: | --- |
| CA01 | Aprobado | 2 | Artículo 30; cita literal extensa sobre documentos y fotografías. |
| CA02 | Abstención correcta | — | Conflicto de plazos protegido antes de generación. |
| CA03 | Aprobado | 1 | Artículo 17.4, tramo de Jr. Miguel Grau y Av. Manchay; una cita literal, sin `ValueError` registrado. |
| CA04 | Aprobado | 5 | Artículo 21 de la Ordenanza 227; una cita literal sobre golosinas, registro sanitario y vencimiento. Sin cita agrícola adicional. |
| CA05 | Aprobado | 1 | Artículo 57; una cita literal de capacitación y apersonamientos. Sin cita de uniforme/higiene. |
| CA06 | Aprobado | 2 | Artículo 54; una cita literal que incluye Plan de Seguridad, junto con otros requisitos del mismo artículo. |
| CA07 | Aprobado | 1 | Artículo 59; excepción de bebidas típicas con sus condiciones. |
| CA08 | Aprobado | 1 | Artículo 61; horario de feria y límite de música. |
| CA09 | Aprobado | 1 | Artículo 62; baños por cada 100 módulos y excepción de cercanía. |
| CA10 | Aprobado | 1 | Artículo 63; una cita literal sobre multa, cierre y clausura. Sin cita penal adicional. |
| CA11 | Aprobado | 1 | Artículo 64; gastos y riesgos del traslado. |
| CA12 | Aprobado | 1 | Transitoria Primera; cita literal conserva la Gerencia y la alternativa del órgano que ejerza sus funciones. |
| CA13 | Abstención correcta | — | Numeral 23.5 sin desarrollo suficiente. |
| CA14 | Abstención correcta | — | Anexo técnico no disponible. |
| CA15 | Abstención correcta | — | TUPA actual no aportado. |
| CA16 | Abstención correcta | — | Pregunta fuera del dominio del corpus. |
| CA17 | Abstención correcta | — | Área sin corpus incorporado. |
| CA18 | Abstención correcta | — | Área sin corpus incorporado. |

## Fundamentación y límites

CA03 ya no produjo el error observado en la real 03; esto no revela la causa exacta del `ValueError` anterior, pues la respuesta bruta no se conservó. Su cita contiene el tramo preguntado y también contexto sobre otras ubicaciones: la lectura normativa completa sigue siendo materia humana. CA04 usa directamente el giro de golosinas del artículo 21 y conserva registro y vencimiento; la cita anterior de vendedores agrícolas ya no aparece. CA05 cita sólo la obligación solicitada. CA06 menciona explícitamente el Plan de Seguridad; la cita de 515 caracteres incorpora otros requisitos, sin convertirlos por ello en respuesta a preguntas no formuladas. CA10 cita la sanción administrativa del artículo 63 sin añadir denuncia penal. CA12 mantiene la alternativa funcional del órgano municipal: no establece quién ejerce hoy esas funciones ni resuelve vigencia o competencia actual.

Los casos documentales muestran correspondencia textual y temática preliminar entre pregunta, artículo y cita. La comprobación técnica no determina vigencia, jerarquía, derogación o conflicto normativo. **Todas las respuestas jurídicas permanecen pendientes de revisión humana antes de cualquier uso ciudadano.** La auditoría histórica original de 45 archivos sigue bloqueada por la línea base y archivos privados ausentes; la verificación publicada de 33 archivos no la sustituye.

## Comparación

| Indicador | Real 02 | Real 03 | Real 04 |
| --- | ---: | ---: | ---: |
| Aprobación automática | 17/18 | 15/18 | **18/18** |
| Fallos automáticos | CA04 | CA03, CA04, CA10 | Ninguno |
| Abstenciones esperadas | 7/7 | 7/7 | 7/7 |
| Hit@1 | 8/11 | 8/11 | 8/11 |
| MRR | 0.83636364 | 0.83636364 | 0.83636364 |
| Costo de uso reportado | USD 0.01660962 | USD 0.01771737 | USD 0.01697787 |

La real 04 mejoró en uno y tres casos automáticos frente a la 02 y 03, respectivamente. Se trata de una sola corrida por plan; no se infiere una tasa de éxito futura ni causalidad estadística. El motor ciudadano continúa en legacy. No se realizaron escrituras en Supabase, commits, push ni despliegues.
