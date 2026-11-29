# PachaBot RAG v2 — Evaluación experimental real 03

Fecha local: 28 de noviembre de 2026 (America/Lima). Rama `feature/rag-v2-langgraph`. **Una sola ejecución facturable, autorizada expresamente.** Plan `b7de5966f16e088bd1a6f270f441a368f96a54a3f7361852bc6dd0a1bd76ce5b`, 7000 bytes de contexto. Artefactos originales en [`data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261129T022743Z-da45cab604b1`](../../data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261129T022743Z-da45cab604b1/evaluation_results.json).

## Integridad y alcance

Antes de la primera solicitud facturable se verificaron una cadena pública TLS de `api.openai.com` con emisor Google Trust Services WE1, sin Norton en la conexión observada; Supabase `sslmode=verify-full` con CA local; referencia del proyecto, host de Session pooler y puerto 5432; `RAG_ENGINE=legacy`; reconstrucción exacta del plan, sus checksums, 18 casos, siete abstenciones, 95 candidatos, modelos fijados y cota USD 0.09124255 inferior al límite USD 0.10. El preflight gratuito del ejecutor volvió a aprobar los dos GET de metadatos, pgvector 1536, consulta experimental de solo lectura y rechazo ordinario. La coincidencia del hostname exacto con el Dashboard fue confirmada por el responsable; el conector disponible no expuso esa URI para corroboración independiente.

La ejecución terminó **completa**, con 18 registros JSON y 18 filas CSV. `execution_summary.json`, `evaluation_results.json` y `evaluation_results.csv` coinciden con `checksums.json`. Estado exportado `completed_with_failures`, sin casos sin ejecutar. El código de salida 1 expresa que tres casos no aprobaron, no una ejecución parcial. Los resultados anteriores y el plan original permanecen intactos. No hubo escrituras remotas, aprobaciones jurídicas ni activación ciudadana.

## Resultados globales

| Indicador | Evaluación real 03 |
| --- | ---: |
| Casos ejecutados | 18/18 |
| Aprobados por la regla original | **15/18 = 83,33 %** |
| Fallidos | **3/18: CA03, CA04, CA10** |
| Documentales aprobados | 8/11 = 72,73 % |
| Abstenciones esperadas | **7/7** |
| Respuestas emitidas | 8 |
| Abstenciones totales | 10: siete esperadas y tres documentales |
| Hit@1, sobre 11 casos documentales | 8/11 = 72,73 % |
| MRR, sobre 11 casos documentales | **0,83636364** |
| Candidato esperado en conjunto recuperado | 11/11 |
| Pasaje de referencia en contexto | 11/11 |
| Citas intentadas literales y con fuente en contexto | 13/13 |
| Citas de respuestas aceptadas literales | 9/9 |
| Solicitudes OpenAI | 13 embeddings, 11 LLM; sin reintentos |
| Costo observado según uso reportado y tarifas fijadas | **USD 0.01771737** |
| Reserva máxima acumulada | USD 0.06040105 |
| Límite aplicativo | USD 0.10; `halted=false` |
| Escrituras remotas / activación ciudadana | 0 / 0 |

Hit@1 y MRR se calcularon a partir del primer ID esperado en `retrieval_ranking`, antes de la expansión por padre, con rangos **2, 1, 5, 1, 2, 1, 1, 1, 1, 1, 1** para los 11 casos documentales. La regla de aprobación original sigue siendo estado esperado, aislamiento y candidato esperado recuperado en casos documentales. Literalidad, pertinencia y pasaje en contexto son diagnósticos adicionales: **no se cambió el criterio**. El costo observado se calcula con los tokens reportados (21 531 de embeddings, 13 701 de entrada GPT y 1 558 de salida) y tarifas fijadas; no es una confirmación de factura de la cuenta.

## Resultado por caso

| Caso | Esperado | Real | Regla original | Primer rango esperado | Citas intentadas | Observación documental |
| --- | --- | --- | --- | ---: | ---: | --- |
| CA01 | Respuesta | Respuesta | Aprobado | 2 | 1 literal | Artículo 30; cita extensa con pasaje de fotografías. |
| CA02 | Abstención | Abstención | Aprobado | — | 0 | Conflicto de plazos protegido. |
| CA03 | Respuesta | Abstención | **Fallido** | 1 | 0 | Artículo 17.4 y pasaje esperado en contexto; error `ValueError` en generación/verificación. |
| CA04 | Respuesta | Abstención | **Fallido** | 5 | 2 literales | Artículo 21 completo recuperado; segunda cita sobre artículo 25 ajena al giro consultado, respuesta bloqueada. |
| CA05 | Respuesta | Respuesta | Aprobado | 1 | 2 literales | Cita directa sobre capacitación; segunda cita sobre uniforme e higiene excede la pregunta. |
| CA06 | Respuesta | Respuesta | Aprobado | 2 | 1 literal | Artículo 54 incluye expresamente el Plan de Seguridad para feria. |
| CA07 | Respuesta | Respuesta | Aprobado | 1 | 1 literal | Artículo 59 conserva excepción de bebidas típicas. |
| CA08 | Respuesta | Respuesta | Aprobado | 1 | 1 literal | Artículo 61 distingue horario de feria y música. |
| CA09 | Respuesta | Respuesta | Aprobado | 1 | 1 literal | Artículo 62 conserva cantidades y excepción de baños cercanos. |
| CA10 | Respuesta | Abstención | **Fallido** | 1 | 2 literales | Artículo 63 recuperado; segunda cita sobre denuncia penal no responde a sanción/multa/cierre. |
| CA11 | Respuesta | Respuesta | Aprobado | 1 | 1 literal | Artículo 64 atribuye gastos y riesgos a feriantes o expositores. |
| CA12 | Respuesta | Respuesta | Aprobado | 1 | 1 literal | Transitoria Primera conserva Gerencia y órgano funcional alternativo. |
| CA13 | Abstención | Abstención | Aprobado | — | 0 | Numeral 23.5 sin desarrollo suficiente. |
| CA14 | Abstención | Abstención | Aprobado | — | 0 | Anexo técnico ausente. |
| CA15 | Abstención | Abstención | Aprobado | — | 0 | TUPA actual no aportado. |
| CA16 | Abstención | Abstención | Aprobado | — | 0 | Fuera de dominio municipal. |
| CA17 | Abstención | Abstención | Aprobado | — | 0 | Área sin corpus incorporado. |
| CA18 | Abstención | Abstención | Aprobado | — | 0 | Área sin corpus incorporado. |

## Análisis de los casos decisivos

**CA03 — fallo de generación/verificación.** La búsqueda colocó el candidato esperado del artículo 17.4 en rango 1 y el pasaje de referencia llegó al contexto. El GET/HTTP LLM se completó con `finish_reason=stop`, sin rechazo reportado y con uso contabilizado. El adaptador devolvió `ValueError` antes de registrar una cita válida. El exportador sanea el error, por lo que no es posible atribuirlo con certeza a JSON inválido, cita alterada, referencia desconocida u otra validación. La abstención fue segura; **no se infiere una causa más precisa ni se reintenta**.

**CA04 — recuperación corregida, selección final insuficiente.** El artículo 21 de la Ordenanza 227-2019 entró íntegro en tres fragmentos dentro de 7000 bytes. El modelo seleccionó una cita literal que contiene el giro de golosinas, registro sanitario y fecha de vencimiento. Añadió además una cita literal del artículo 25 de la Ordenanza 108 sobre vendedores de productos agrícolas, carné de sanidad y lista de precios. Esa segunda cita corresponde a un giro diferente y no respalda la pregunta. El filtro `citation_not_directly_relevant` rechazó la respuesta completa. El fallo ya no es ausencia del artículo 21, como en la evaluación 02; es **sobreselección documental de una cita ajena**. No se debe contar el 13/13 de literalidad como aprobación de pertinencia.

**CA05 — aprobación automática con exceso documental.** La primera cita del artículo 57 dice literalmente «10. Asistir a los cursos de capacitación y/o apersonamientos que la autoridad disponga.» y responde de forma directa. La segunda cita, también literal, trata de higiene personal y uniforme, una obligación distinta. La respuesta resultante contiene ambas. Se conserva la aprobación por la regla original, con **advertencia de fundamentación sobrante**; el 18/18 offline anterior no detectaba esta diferencia porque su selector había elegido sólo un encabezado.

**CA06 — mejora respecto al selector offline.** El modelo citó el artículo 54, que incluye expresamente «Plan de Seguridad.» entre requisitos de la feria. Es una cita literal de 515 caracteres que incorpora requisitos adicionales; el núcleo responde la pregunta, pero conviene acotar citas en una iteración posterior sin alterar este resultado. La simulación offline había seleccionado una definición de comerciante regulado sin relación directa; la ejecución real usó el pasaje correcto.

**CA10 — abstención por cita adicional ajena.** El artículo 63 y el pasaje sobre multa, cierre o clausura estaban en el contexto y fueron citados literalmente. El modelo agregó una segunda cita del mismo artículo sobre denuncia por mercadería adulterada y posible delito; no responde la pregunta sobre sanciones administrativas. El filtro de pertinencia rechazó la respuesta. La barrera evitó emitir una fundamentación mezclada, aunque la regla automática marcó el caso como fallido por abstención inesperada.

**CA12 — resultado documental acotado.** La transitoria Primera fue recuperada en rango 1 y citada literalmente. La respuesta preserva la remisión a la Gerencia de Turismo y Desarrollo Económico **o al órgano municipal que ejerza sus funciones**. No determina cuál es ese órgano en la estructura municipal actual. El responsable informó que ambas ordenanzas están vigentes; eso no sustituye la revisión de aplicabilidad concreta ni una comprobación independiente en un registro oficial.

Las otras respuestas emitidas tienen fuente en contexto y cita literal del artículo asociado. CA01 y CA06 son más extensas que la pregunta; CA07–CA09 y CA11 conservan condiciones y excepciones relevantes. **La evaluación técnica no aprueba documentos ni sustituye revisión jurídica.**

## Comparación con evaluación real 02 y simulación offline

| Indicador | Real 02 | Offline del plan 03 | Real 03 |
| --- | ---: | ---: | ---: |
| Aprobación automática | 17/18 (94,44 %) | 18/18 (100 %) | **15/18 (83,33 %)** |
| Fallos | CA04 | Ninguno | CA03, CA04, CA10 |
| Abstenciones esperadas | 7/7 | 7/7 | 7/7 |
| Hit@1 | 8/11 | No comparable semánticamente | 8/11 |
| MRR | 0,83636364 | No comparable semánticamente | 0,83636364 |
| Costo observado | USD 0.01660962 | USD 0 | USD 0.01771737 |

La aprobación bajó **2 casos y 11,11 puntos porcentuales** frente a la real 02; el costo reportado subió **USD 0.00110775**. Se trata de una sola corrida de cada plan con posibles diferencias de salida del modelo, por lo que no se atribuye causalidad estadística. La simulación offline usa vectores hash y un selector determinista: haber obtenido 18/18 no predijo las citas adicionales ni el error de generación real.

## Conclusión y siguiente decisión

La arquitectura integrada realizó la cadena OpenAI → pgvector → LangGraph → generación → verificación → exportación con 18/18 casos **ejecutados**, presupuesto respetado, siete abstenciones protegidas y ninguna escritura remota. **No superó la evaluación real 03 según la regla original**: 15/18. El verificador bloqueó dos respuestas con citas adicionales impertinentes; CA03 tuvo un error de generación/verificación de causa exacta no registrada. La aptitud para consultas ciudadanas y la aprobación jurídica **no quedan acreditadas**. `RAG_ENGINE=legacy` debe permanecer activo.

No se repitió la evaluación. Una mejora futura debe ser generalizable: reducir la selección de citas sobrantes sin descartar excepciones relevantes, conservar rechazo literal y abstención, y mejorar el diagnóstico sanitizado del fallo de CA03. Cualquier cambio de código requiere pruebas de regresión, **nuevo ID de plan** y autorización separada antes de otra ejecución pagada. No alterar este plan ni estos resultados para elevar métricas.
