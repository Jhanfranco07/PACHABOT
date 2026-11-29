# Validación gratuita del recuperador procedimental privado

Fecha: 29 de noviembre de 2026. Se reutilizaron las 95 puntuaciones de la última traza documental enlazada por `request_id=25f011a9b82dac71`, junto con los 95 candidatos publicados del plan `98bb0f74ef81aadcfcdf07bbde1f37b37ff046fef5cbd05d660c951b1291935f`. La pregunta de prueba fue «Quiero saber cómo tramitar mi permiso de comercio ambulatorio». No hubo llamadas a OpenAI ni a Supabase.

| Orden | Ordenanza y artículo | ID canónico | Similitud | Bytes | SHA-256 del texto |
|---:|---|---|---:|---:|---|
| 1 | 108-2012-MDP/C, art. 31 | `rag-v2-review71:ordenanza_108_2012:f9e9ed9867e908bb52ab5669` | 0,496202 | 737 | `5e8398fcd33cd243b434deb314851e5393bb26770903827b5264eb3c29840d04` |
| 2 | 227-2019-MDP/C, art. 30 modificado | `rag-v2-review71:ordenanza_227_2019:52ad7d19c1f828ef36f5bff7` | 0,535456 | 723 | `d936874ad2f5a6ca08e975e071f91ad9403e191c3531380599a9403338f587d8` |
| 3 | 108-2012-MDP/C, art. 32 | `rag-v2-review71:ordenanza_108_2012:cb7e6dc734913321fedb9f9b` | 0,632074 | 453 | `6f6f294bc9735c0d0de2f0f58632c2e67253c71dda68cdd54cd61f0fdbebd1c1` |

El artículo 31 describe presentación personal, evaluación, pago y emisión; el artículo 30 modificado enumera documentación; el artículo 32 aclara que presentar la solicitud no otorga por sí mismo derecho a comerciar. Son las disposiciones directamente relacionadas con el proceso y una condición esencial. Los tres IDs canónicos, metadatos de documento, artículo y sección, y el contenido completo coinciden con `Catalog`. No se recortó ningún texto. `FreeQuestionGraph._evaluate` generó tres referencias y un contexto de **2052 bytes**, por debajo del límite de **7000 bytes**; SHA-256 calculado del contexto: `48690a198ad3c03d0f8a9fc0e0a6b479958ad9f6e5f8e21678d14d1f826c81d4`.

La primera validación reveló que el recuperador todavía rellenaba el contexto con los artículos 34 (tasa) y 39 (renovación), ajenos a la pregunta de trámite inicial, y omitía el artículo 32. Se corrigió solo la selección privada para detener el relleno cuando encuentra pasajes procedimentales directos y conservar la condición sobre la solicitud. Consultas de renovación, costo y sanción mantienen la ruta ordinaria; al reutilizar puntuaciones vectoriales de otra pregunta, esta prueba **no evalúa** la relevancia real de esas tres rutas.

El generador ciudadano, la validación literal y el grafo histórico no se editaron. El plan exportado conserva sus tres checksums. La evaluación real 04 conserva sus tres checksums y su plan ID; no se recalculó ni reescribió. El diagnóstico futuro de una abstención incluirá IDs, documento, artículo, sección y puntuación de las evidencias seleccionadas sin guardar su texto en la bitácora.

Pendiente: la consulta reformulada por el LLM real no quedó en claro en los registros, por lo que no se puede garantizar que active esta priorización. Tampoco se probó una nueva generación real ni se validó jurídicamente la combinación de los artículos 31, 30 modificado y 32.

Validación final gratuita: suite portable **363 aprobadas, 4 omitidas, 2 deseleccionadas y 2 advertencias**; suite de integración **89 aprobadas y 2 advertencias**; `pip check` sin errores. El servidor privado quedó limitado a `127.0.0.1:8769`; el presupuesto persistente conservó 20 solicitudes de embeddings, 13 LLM y USD 0.02008072 observados, sin nuevas llamadas facturables.
