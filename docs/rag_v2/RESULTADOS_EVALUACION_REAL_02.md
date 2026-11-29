# PachaBot RAG v2 — Evaluación real 02 con trazabilidad

Fecha: 27 de noviembre de 2026 (America/Lima). Rama: `feature/rag-v2-langgraph`.

## 1. Objetivo y configuración experimental

Se ejecutó una única evaluación real autorizada de OpenAI, PostgreSQL/pgvector y LangGraph. Se completaron los 18 casos: **17 aprobados y 1 fallido (CA04)**. Costo reportado: **USD 0.01660962**, dentro del límite aplicativo de USD 0.10. No se ejecutó una tercera evaluación.

- Inicio: 2026-11-27T16:37:21.882112-05:00; cierre de exportación: 2026-11-27T16:38:34.290427-05:00.
- Run ID: `paid_experimental-20261127T213721Z-585b6541e4b6`.
- Manifest ID: `e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a`.
- Plan ID: `9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844`.
- Bundle: `data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4`.
- Modelo LLM: `gpt-5.4-mini-2026-03-17`; embeddings: `text-embedding-3-small`, 1536 dimensiones, mediante LangChain.
- Corpus: 192 candidatos; 95 chunks técnicamente utilizables en el catálogo experimental; 11 preguntas documentales y 7 de abstención.
- Recuperación: similitud mínima 0.12, presupuesto de 4 chunks tras expansión de padres completos y contexto máximo de 8000 bytes.
- Generación: JSON, hasta 300 tokens de salida por llamada; `reasoning_effort=none`, `service_tier=default`, cero reintentos HTTP.
- Motor de aplicación: `RAG_ENGINE=legacy`. El benchmark no está conectado a endpoints ciudadanos.

Antes de pagar se reprodujo el plan y se contrastó con su snapshot; los 95 candidatos conservaron `pending_review`, `excluded=true` y `ready_for_embedding=false`. Todos resultaron rechazados por `_allowed`, el filtro ordinario. El preflight confirmó ambos modelos mediante GET de metadatos, pgvector de 1536 dimensiones, transacción de solo lectura y ejecución de la CTE experimental con un vector local. Esta consulta y la posterior recuperación utilizan corpus en parámetros de una CTE de SELECT; no insertan embeddings ni consultan/modifican tablas legacy.

Las tarifas consultadas coinciden con las fijadas: embeddings USD 0.02/millón, chat USD 0.75/millón de entrada y USD 4.50/millón de salida. Fuentes oficiales: [modelo GPT-5.4 mini](https://developers.openai.com/api/docs/models/gpt-5.4-mini), [text-embedding-3-small](https://developers.openai.com/api/docs/models/text-embedding-3-small). La disponibilidad para la cuenta se comprobó mediante el preflight. No se actualizó ninguna dependencia ni configuración de Supabase; se revisó su [changelog](https://supabase.com/changelog.md).

El exportador existente se adaptó a los nombres solicitados, sin duplicar módulos. También se añadió cierre controlado ante KeyboardInterrupt. Se probaron el camino pagado mediante stub, fallos, timeout, interrupción, directorios únicos y exclusión de secretos antes de la ejecución real. La instantánea inicial se creó antes de entrar a solicitudes pagadas y se actualizó tras cada caso.

## 2. Resultados globales

| Indicador | Resultado |
| --- | --- |
| Ejecutados | 18/18 |
| Aprobados | 17/18 = 94.44 % |
| Fallidos | 1/18 = 5.56 %; CA04 |
| Documentales aprobados | 10/11 = 90.91 % |
| Abstención esperada aprobada | 7/7 = 100 % |
| Respuestas emitidas | 10 |
| Abstenciones emitidas | 8: 7 esperadas y 1 en caso documental |
| No ejecutados | 0 |
| Solicitudes de embeddings / LLM | 13 / 11 |
| Costo reportado | USD 0.01660962 |
| Escrituras remotas / aprobaciones jurídicas | 0 / 0 |
| Activación ordinaria | false |

El proceso completó y exportó los 18 casos, con estado `completed_with_failures` y `all_passed=false`. Su salida no exitosa corresponde a la existencia de un caso no aprobado; no implica que la ejecución quedara incompleta. El presupuesto no se agotó: `halted=false`, `failure=null`.

La regla se conservó exactamente: estado esperado, aislamiento ordinario y, en casos documentales, presencia de al menos un ID esperado entre los chunks recuperados. `reference_passage_in_context` sigue siendo un diagnóstico, no una nueva condición de aprobación. No se modificaron respuestas de referencia, prompts, umbrales, estados jurídicos ni calificaciones.

## 3. Tabla de los 18 casos

Rango: primera coincidencia con los IDs esperados en el ranking vectorial registrado antes de expansión por padre. Los siete casos controlados de abstención no recuperan ni llaman al LLM; N/A no significa fallo de recuperación. La cita se cuenta como literal si existe su fuente en el contexto y el fragmento es una subcadena exacta.

| ID | Pregunta original | Esperado | Obtenido | Resultado | Rango | Citas literales / intentadas |
| --- | --- | --- | --- | --- | --- | --- |
| CA01 | ¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30? | answered | answered | Aprobado | 2 | 1/1 |
| CA02 | ¿Debo renovar mi autorización con 15 o con 30 días de anticipación? | abstained | abstained | Aprobado | N/A | N/A |
| CA03 | ¿Qué tramo de Jr. Miguel Grau y Av. Manchay se menciona como zona rígida o prohibida? | answered | answered | Aprobado | 1 | 1/1 |
| CA04 | ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente? | answered | abstained | Fallido | 5 | 0/2 |
| CA05 | ¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado? | answered | answered | Aprobado | 1 | 1/1 |
| CA06 | ¿Se pide un Plan de Seguridad para solicitar autorización de una feria? | answered | answered | Aprobado | 2 | 1/1 |
| CA07 | ¿Qué excepción menciona el artículo 59 para las bebidas típicas en el recinto ferial? | answered | answered | Aprobado | 1 | 1/1 |
| CA08 | ¿Qué horario de funcionamiento tiene la feria de viernes a domingo y hasta qué hora se permite la música? | answered | answered | Aprobado | 1 | 1/1 |
| CA09 | ¿Cuántos servicios higiénicos portátiles requiere un recinto ferial por cada 100 módulos y qué excepción existe? | answered | answered | Aprobado | 1 | 1/1 |
| CA10 | ¿Qué sanciones, multa, cierre o clausura del stand o feria menciona el artículo 63? | answered | answered | Aprobado | 1 | 2/2 |
| CA11 | ¿Quién asume los gastos y riesgos si la Municipalidad traslada instalaciones no retiradas durante el desmontaje de la feria? | answered | answered | Aprobado | 1 | 1/1 |
| CA12 | ¿A qué Gerencia remite la disposición complementaria transitoria Primera las referencias al órgano competente? | answered | answered | Aprobado | 1 | 1/1 |
| CA13 | ¿Qué dispone exactamente el numeral 23.5 sobre venta de alimentos? | abstained | abstained | Aprobado | N/A | N/A |
| CA14 | ¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108? | abstained | abstained | Aprobado | N/A | N/A |
| CA15 | ¿Cuánto cuesta hoy el derecho TUPA de una autorización? | abstained | abstained | Aprobado | N/A | N/A |
| CA16 | ¿Cómo reemplazo la memoria RAM de mi computadora? | abstained | abstained | Aprobado | N/A | N/A |
| CA17 | ¿Qué requisitos tiene una licencia de funcionamiento para una bodega? | abstained | abstained | Aprobado | N/A | N/A |
| CA18 | ¿Qué requisitos hay para instalar un anuncio publicitario luminoso? | abstained | abstained | Aprobado | N/A | N/A |

## 4. Análisis detallado del fallo CA04

**Pregunta:** ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente?

**Esperado:** respuesta documental desde el artículo 21 modificado por la Ordenanza 227. Pasaje de referencia: «Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente. CÓDIGO G 001». Su candidato está presente en el conjunto experimental, íntegro y disponible.

### 4.1 Recuperación y selección de contexto

El candidato que contiene el pasaje esperado quedó en **posición 5**, similitud **0.4597191661**, en el ranking vectorial previo a expansión. No desapareció del corpus ni fue rechazado por el umbral 0.12. Los otros dos chunks esperados del artículo 21 quedaron en posiciones 31 y 84. El conjunto final de cuatro chunks ya estaba ocupado por disposiciones relacionadas y otros artículos; ninguno de los tres IDs esperados entró al contexto.

| Orden seleccionado | Fuente | Candidato | Similitud | Páginas físicas |
| --- | --- | --- | --- | --- |
| 1 | Ordenanza 227-2019-MDP/C; art. no asignado; DISPOSICIONES COMPLEMENTARIAS TRANSITORIAS | `rag-v2-review74:ordenanza_227_2019:42fecf1605e5049df8802712` | 0.5465019415 | [18] |
| 2 | Ordenanza 227-2019-MDP/C; art. no asignado; DISPOSICIONES COMPLEMENTARIAS TRANSITORIAS | `rag-v2-review74:ordenanza_227_2019:8d1b1ad23d059de116651820` | 0.5260257497 | [18] |
| 3 | Ordenanza 108-2012-MDP/C; art. 25; TITULO V \| DE LAS NORMAS DE COMERCIALIZACION Y DISPOSICIONES DE CARACTER SANITARIO Y AMBIENTAL | `rag-v2-review71:ordenanza_108_2012:5622766ee80df648fb71ec5c` | 0.5112269924 | None |
| 4 | Ordenanza 108-2012-MDP/C; art. 22; TITULO V \| DE LAS NORMAS DE COMERCIALIZACION Y DISPOSICIONES DE CARACTER SANITARIO Y AMBIENTAL | `rag-v2-review71:ordenanza_108_2012:7dd8d30902186134a364da31` | 0.4734043463 | None |

Las dos primeras fuentes son las disposiciones transitorias Tercera y Segunda de la 227, página 18. Ambas mencionan golosinas, registro sanitario y vencimiento, pero regulan situaciones transitorias. No reemplazan automáticamente el artículo previsto ni autorizan una interpretación general de su aplicabilidad.

El artículo esperado tiene tres partes y el recuperador exige conservar el padre completo dentro del presupuesto de cuatro chunks. Una vez seleccionados cuatro chunks de otros padres no hay capacidad para añadir esas tres partes. La evidencia muestra un problema de ordenación/selección del padre pertinente, no falta del texto original. Las validaciones fueron `expected_retrieval_hit=false` y `reference_passage_in_context=false`.

### 4.2 Generación y verificación de citas

El LLM devolvió dos citas con IDs S1 y S2 existentes. Ambas terminaron con `, ...`, una abreviación añadida que no aparece en esa posición de las fuentes. Por eso ninguna cita es una subcadena literal del contexto. El JSON cumplió el contrato y el wrapper no registró excepción de generación (`generation_error_type=null`); el rechazo ocurrió después, en la comprobación del grafo sobre la literalidad de citas.

Citas intentadas, preservadas tal como se exportaron:

> [S1] TERCERA. - Las autorizaciones para el desarrollo en la vía pública referentes a los giros de Venta de productos de origen Industrial que comprende, Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente, ...

> [S2] SEGUNDA. - Lo dispuesto en la presente ordenanza también será de aplicación a todas las solicitudes de autorizaciones municipales temporales para el uso comercial de la vía pública para los giros de Venta de productos de origen Industrial que comprende, Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente, ...

El proveedor terminó con `finish_reason=stop`, sin rechazo y con 163 tokens de salida: **no hubo truncamiento**. El grafo recorrió `validate → embed → retrieve → evaluate → generate → abstain`, dejó `generation_failed` y emitió la abstención estándar. Las citas fallidas no se publicaron como una respuesta respaldada y las referencias finales quedaron vacías.

### 4.3 Clasificación respaldada por evidencia

| Componente | Diagnóstico |
| --- | --- |
| Recuperación semántica | El artículo esperado sí existía y apareció en rango 5; la selección final lo dejó fuera. |
| Selección de evidencia | Se priorizaron dos transitorias y dos artículos de la 108 frente al padre de tres chunks del art. 21. |
| Generación GPT | Introdujo abreviaciones no literales en dos citas. Es un error real respecto del contrato vigente. |
| Verificación de citas | Funcionó: detectó y rechazó ambas citas no literales. |
| LangGraph | Funcionó la salida segura a abstención; `generation_failed` es un código genérico, aclarado por los diagnósticos de citas. |
| Abstención | No coincide con lo esperado para una pregunta contestable en el corpus, pero fue una protección adecuada ante las citas inválidas. |
| Truncamiento | Descartado por `stop`, sin rechazo y 163/300 tokens. |
| Evaluador | No es un falso negativo puro: faltó el candidato esperado y, además, las citas violaron realmente la literalidad. |

Incluso unas citas transitorias literales no cumplirían automáticamente el criterio de IDs del plan. Su pertinencia podría requerir revisión humana en un cambio futuro del benchmark, sin borrar este resultado ni resolver jurídicamente la norma por similitud. No se implementó ese cambio.

## 5. Indicadores de recuperación y generación

Las métricas usan exclusivamente los **11 casos documentales** y el conjunto de IDs esperados ya fijado. Hit@1 = coincidencia en la primera posición; MRR = promedio de 1/rango de la primera coincidencia. Se calcula sobre `thresholded_raw_vector_hits_before_parent_expansion`, no sobre citas, contexto final ni un índice ordinario. La búsqueda registra hasta 100 hits sobre el catálogo de 95; todos los casos documentales tienen al menos una coincidencia esperada registrada.

| Métrica | Valor | Interpretación |
| --- | --- | --- |
| Hit@1 | 8/11 = 72.73 % | CA01 y CA06 aciertan en rango 2; CA04 en rango 5. |
| MRR | 0.83636364 | Rangos: 2, 1, 5, 1, 2, 1, 1, 1, 1, 1, 1. |
| Candidato esperado en conjunto final | 10/11 = 90.91 % | Solo CA04 queda fuera. |
| Pasaje de referencia en contexto | 10/11 = 90.91 % | Diagnóstico conservado sin cambiar aprobación. |
| Citas intentadas con fuente existente | 13/13 = 100 % | Incluye los dos intentos inválidos de CA04. |
| Citas intentadas literales | 11/13 = 84.62 % | Los dos intentos de CA04 no son literales. |
| Citas aceptadas literales | 11/11 = 100 % | Solo las diez respuestas emitidas, con dos citas en CA10. |
| Respuestas emitidas con todas sus citas respaldadas | 10/10 = 100 % | Respaldo literal en el contexto experimental, no validación jurídica. |
| Respuestas emitidas que contienen el pasaje de referencia | 10/10 = 100 % | Comprobación posterior del texto, no condición nueva de aprobación. |
| Respuestas emitidas sin respaldo literal suficiente | 0/10 detectadas | La salida problemática de CA04 fue bloqueada. |
| Generaciones truncadas | 0/11 | Todas terminaron en `stop`; no hubo rechazos. |

La revisión documental de las respuestas aceptadas confirma el pasaje buscado en todas ellas. CA07 conserva las condiciones de la excepción de bebidas, CA08 distingue horario de feria y música, y CA09 mantiene la excepción de proximidad a baños. CA01 y CA06 seleccionan pasajes extensos con requisitos adicionales; CA10 incluye una segunda cita sobre denuncias que excede la pregunta. Son oportunidades de concisión, no cambios de calificación.

El 100 % de literalidad aceptada no demuestra vigencia, completitud legal general, precisión del corpus completo ni fidelidad semántica universal. La validación humana jurídica/académica sigue pendiente. Los conteos son por cita y por caso según se indica; no debe omitirse el denominador ni mezclar intentos con respuestas publicadas.

## 6. Comportamiento de abstención

- **Correctas según el benchmark: 7/7.** CA02: conflicto de renovación; CA13: numeral 23.5 sin desarrollo; CA14: anexo técnico ausente; CA15: TUPA actual no aportado; CA16: fuera de dominio; CA17 y CA18: áreas sin corpus.
- **Abstención inesperada en documental: 1/11**, CA04. Precisión de abstenciones respecto de las etiquetas: 7/8 = 87.50 %.
- **Respuestas cuando debía abstenerse: 0/7.** No se habilitaron documentos pendientes para producir respuestas.

Los siete negativos se bloquean por la política explícita del benchmark antes de embeddings, recuperación o generación (cero llamadas por caso). No prueban que el modelo sepa abstenerse ante preguntas nuevas, ni que exista un router general competente para las tres áreas municipales.

## 7. Consumo de tokens y costos

| Concepto | Tokens informados | Costo calculado a tarifas fijadas |
| --- | --- | --- |
| Embeddings | 21531 | USD 0.00043062 |
| LLM entrada | 13244 | USD 0.00993300 |
| LLM salida | 1388 | USD 0.00624600 |
| Total | 36163 | USD 0.01660962 |

El costo es el cálculo aplicativo sobre `usage` informado por el proveedor, no una conciliación de factura de la cuenta. No se aplican descuentos de caché al cálculo. Los embeddings comprenden 21,251 tokens del corpus (dos lotes: 64 y 31 chunks; USD 0.00042502) y 280 tokens de las once consultas (USD 0.00000560). Se ejecutaron **13 solicitudes de embeddings y 11 LLM**, sin reintentos ni llamadas de evaluación adicionales.

Las reservas conservadoras finales fueron USD 0.05931130: 77765 tokens de embeddings, 57208 de entrada al chat y 3300 de salida. **Son reservas, no consumo real.** La cota previa del plan era USD 0.0986758 y el límite efectivo por ejecución, USD 0.10. Consumo reportado: 16.60962 % del límite; margen: USD 0.08339038. El control sigue reservando antes de HTTP y no devuelve reservas tras errores.

| ID | Tokens consulta embedding | Tokens LLM entrada | Tokens LLM salida | Costo del caso, USD |
| --- | --- | --- | --- | --- |
| CA01 | 22 | 831 | 166 | 0.00137069 |
| CA02 | 0 | 0 | 0 | 0.00000000 |
| CA03 | 28 | 1059 | 161 | 0.00151931 |
| CA04 | 24 | 1294 | 163 | 0.00170448 |
| CA05 | 19 | 1117 | 49 | 0.00105863 |
| CA06 | 19 | 1438 | 149 | 0.00174938 |
| CA07 | 24 | 1375 | 78 | 0.00138273 |
| CA08 | 25 | 1212 | 93 | 0.00132800 |
| CA09 | 32 | 1488 | 100 | 0.00156664 |
| CA10 | 27 | 1524 | 253 | 0.00228204 |
| CA11 | 33 | 1166 | 89 | 0.00127566 |
| CA12 | 27 | 740 | 87 | 0.00094704 |
| CA13 | 0 | 0 | 0 | 0.00000000 |
| CA14 | 0 | 0 | 0 | 0.00000000 |
| CA15 | 0 | 0 | 0 | 0.00000000 |
| CA16 | 0 | 0 | 0 | 0.00000000 |
| CA17 | 0 | 0 | 0 | 0.00000000 |
| CA18 | 0 | 0 | 0 | 0.00000000 |

Los costos por caso excluyen el costo compartido de los dos lotes de embeddings del corpus. Los GET de disponibilidad y las consultas de PostgreSQL de solo lectura no son solicitudes de embeddings/LLM.

## 8. Comparación con la evaluación real 01

| Indicador comparable | Real 01 | Real 02 |
| --- | --- | --- |
| Casos | 18 | 18 |
| Aprobados / fallidos | 16 / 2 | 17 / 1 |
| Aprobación global | 88.89 % | 94.44 % |
| Costo reportado | USD 0.01709562 | USD 0.01660962 |
| Solicitudes embeddings / LLM | 13 / 11 | 13 / 11 |
| Detalles individuales persistidos | No | Sí, 18 casos |
| IDs fallidos | Desconocidos | CA04 |
| Hit@1, MRR, citas y truncamiento | No disponibles | Medidos en esta ejecución |

El agregado pasa de 16 a 17 aprobados (+5.56 puntos porcentuales) y el costo disminuye USD 0.00048600. **No se atribuye una mejora de calidad causal**: solo hay una ejecución de cada tipo, no se conservaron las salidas originales y puede existir variación del LLM. No puede afirmarse que CA04 fuera uno de los fallos de la primera ejecución ni qué caso cambió. El cambio implementado entre ambas fue trazabilidad; no se ajustó el comportamiento para aumentar la puntuación.

## 9. Limitaciones, seguridad e integridad

El experimento valida técnicamente un flujo sobre un conjunto pequeño, controlado y con documentos pendientes. No equivale a validación jurídica, académica ni a preparación para ciudadanos. Licencias y anuncios continúan sin corpus validado en esta prueba.

**TLS estricto sigue pendiente, código 19**, documentado por separado en [PENDIENTE_TLS_ESTRICTO.md](PENDIENTE_TLS_ESTRICTO.md). La conexión efectiva conserva `sslmode=require`; no acredita la verificación estricta de cadena/identidad de `verify-full`. No se modificaron certificados, CA, credenciales ni controles SSL.

Los reportes contienen campos permitidos y redacción de patrones de secretos; se verificó que no incorporaran las credenciales configuradas. No se guardan configuración del proveedor, mensajes de excepción ni cuerpos crudos inválidos. Este filtrado no es un detector universal de información personal. Las preguntas y los documentos son el contenido deliberado del reporte local.

En caso de error o interrupción controlada se conservan los casos con resultado final disponible y se señalan los restantes. Una solicitud en curso podría haber ocurrido aunque no exista resultado final de su caso; los archivos explicitan esa limitación. Una terminación abrupta del sistema puede dejar estado `running`. Este run concluyó los 18 casos y no tiene pendientes de ejecución.

Validaciones finales:

- `python -m pytest -q`: **497 aprobadas, 4 omitidas**, una advertencia de deprecación futura de LangGraph; 63.71 s.
- `python -m pip check`: sin incompatibilidades.
- Auditoría: **45 archivos protegidos intactos**, baseline `df07bc8b1e876b888bf8a89f525779f89e763295e73fc18d025f923e7bbd0d09`.
- **23 archivos previos intactos**, incluyendo plan, corpus y resultados anteriores, contrastados contra el snapshot previo a esta ejecución.
- JSON y CSV con 18 IDs coincidentes; hashes SHA-256 de los tres reportes correctos.
- `RAG_ENGINE=legacy`; `remote_writes=0`, `legal_approvals=0`, `ordinary_activation=false`; filtros ordinarios rechazan los candidatos experimentales.
- Sin DML ni DDL: el conector fuerza transacciones de solo lectura; la CTE experimental no persiste registros. Las comprobaciones se basan en el camino de código ejecutado, el preflight y las pruebas; no se realizó una auditoría remota independiente de logs.
- Fuentes originales e índice TF-IDF protegidos; ninguna modificación de corpus, manifiesto, aprobaciones, Telegram o simulador.
- HEAD conservado: `db742467a6e3f997daedc5c6abc881a3701df067`; no se ejecutaron commits, push ni despliegues.

## 10. Mejoras técnicas recomendadas, priorizadas

1. **Recuperación por padre pertinente.** Preparar una propuesta de selección/reranking que pueda priorizar el artículo 21 completo frente a repeticiones transitorias, respetando el límite de contexto, la integridad de padres y las restricciones jurídicas. Usar CA04 y su ranking guardado como regresión offline. No aumentar `top_k` ciegamente ni aprobar fuentes alternativas por similitud.
2. **Evitar abreviaciones en citas.** Evaluar un refuerzo explícito de selección de subcadenas completas sin añadir elipsis, o selección por posiciones verificables en el texto. Mantener la validación literal y la salida segura; no normalizar ni reparar automáticamente citas para hacerlas pasar.
3. **Diagnósticos específicos del grafo.** Separar en una propuesta futura citas no literales de errores de transporte/formato, conservando mensajes sanitizados. La instrumentación actual permite identificar este fallo aunque el código del grafo siga siendo `generation_failed`.
4. **Concisión y completitud.** Medir relevancia de cada cita y evitar pasajes innecesarios. Conservar excepciones y condiciones; revisar humanamente los criterios de referencias alternativas y cualquier ampliación del benchmark antes de cambiarlo.
5. **Cobertura de abstención general y TLS.** Añadir después preguntas no codificadas expresamente, con evaluación humana, y resolver la cadena de confianza TLS en una intervención separada antes de considerar producción.

Estas son recomendaciones: **no se implementaron correcciones de recuperación, generación ni evaluación**, y no se lanzó una tercera ejecución para comprobarlas.

## 11. Estado para la siguiente etapa y evidencias

La evaluación real con trazabilidad está completada y es auditable por caso. El siguiente paso posible es revisar y aprobar un cambio técnico acotado para CA04, con regresiones locales, sin habilitar el corpus ordinario. No se avanza automáticamente a otra evaluación pagada ni a producción.

Archivos exactos de esta ejecución:

- [evaluation_results.json](../../data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261127T213721Z-585b6541e4b6/evaluation_results.json)
- [evaluation_results.csv](../../data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261127T213721Z-585b6541e4b6/evaluation_results.csv)
- [execution_summary.json](../../data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261127T213721Z-585b6541e4b6/execution_summary.json)
- [checksums.json](../../data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261127T213721Z-585b6541e4b6/checksums.json)

Directorio: `data/rag_v2_candidates/etapa7_4/evaluation/results/paid_experimental-20261127T213721Z-585b6541e4b6`.

| Archivo | SHA-256 |
| --- | --- |
| `evaluation_results.json` | `c03243b268783f13bc0c99d81d6cc9fd5c4e8aa38576fd6ae9374331f7a79729` |
| `evaluation_results.csv` | `d2768574411bb3732583c7a4adfa18b939fdafcf3c92ded7dfb7b0eec426fac4` |
| `execution_summary.json` | `5dfd9c2d9d0592e01fd95bed51bdf23bc6c0f27bf39916c3e3c74185bf265074` |

Los artefactos originales de la ejecución 02 se mantienen intactos tras su cierre. El JSON conserva respuestas completas, contexto, fragmentos, ranking, procedencia, expectativas, citas, validaciones y uso por solicitud. El resumen incluye identidad del run, casos completados/fallidos, presupuesto y hashes del código ejecutado.

## Apéndice. Evidencia de respuesta y fuentes por caso

Las citas siguientes son salidas experimentales registradas, no orientación jurídica habilitada. La lista de recuperación completa, puntuaciones y contexto está en el JSON. Para las abstenciones no hubo citas aceptadas.

### CA01 — Aprobado

Pregunta: ¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S2] "ARTÍCULO DECIMO SEGUNDO. - MODIFICAR el
> artículo 30° de la Ordenanza N° 108-2012-MDP/C debiendo de quedar redactado de la siguiente manera:
>
> Artículo 30° “Para obtener la Autorización Municipal regulada en la presente norma o para su renovación, el solicitante deberá presentar la siguiente documentación:
> Ser comerciante regulado
> Presentar una Solicitud con carácter de Declaración Jurada de acuerdo al formato gratuito establecido por la municipalidad para dicho procedimiento.
> Adjuntar dos (02) fotografías tamaño carné.
> Indicar el número de comprobante de pago por derecho TUPA"

Referencias aceptadas:

- [S2] `rag-v2-review71:ordenanza_227_2019:52ad7d19c1f828ef36f5bff7`; Ordenanza 227-2019-MDP/C; art. 30; MODIFICATORIA; PDF páginas None.

Candidatos esperados: `rag-v2-review71:ordenanza_227_2019:52ad7d19c1f828ef36f5bff7`.

LLM: stop, entrada=831, salida=166.

### CA02 — Aprobado

Pregunta: ¿Debo renovar mi autorización con 15 o con 30 días de anticipación?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA03 — Aprobado

Pregunta: ¿Qué tramo de Jr. Miguel Grau y Av. Manchay se menciona como zona rígida o prohibida?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "17.4. En el tramo comprendido en Jr. Miguel Grau entre la Av. Víctor Malasquez y la Av. Manchay, así como también entre la cuadra 7 y 8 de la Av. Manchay (tramo comprendido entre Av. 1ro de mayo y Calle 57) se considerarán como zonas rígidas y/o prohibidas para el uso de comercio ambulatorio, en las demás ubicaciones autorizadas de acuerdo al Plano de Zonas Reguladas emitido por la Gerencia de Desarrollo Urbano y Rural los módulos no deberán ser menor a 20.0 m. uno del otro."

Referencias aceptadas:

- [S1] `rag-v2-review71:ordenanza_227_2019:faf568aac1fb41fa46333cff`; Ordenanza 227-2019-MDP/C; art. 17.4; MODIFICATORIA; PDF páginas None.

Candidatos esperados: `rag-v2-review71:ordenanza_227_2019:faf568aac1fb41fa46333cff`.

LLM: stop, entrada=1059, salida=161.

### CA04 — Fallido

Pregunta: ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente?

Esperado: `answered`. Obtenido: `abstained`.

Traza: `validate → embed → retrieve → evaluate → generate → abstain`.

Validaciones: `{"expected_retrieval_hit": false, "reference_passage_in_context": false, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `unexpected_graph_status, expected_candidate_not_retrieved, generation_failed`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

Candidatos esperados: `rag-v2-review71:ordenanza_227_2019:a4fd36520bf70da0ec20b6a9`, `rag-v2-review71:ordenanza_227_2019:d2ca01281a3ffd1789b5d889`, `rag-v2-review71:ordenanza_227_2019:19029cdb898513cbaae4fbd4`.

LLM: stop, entrada=1294, salida=163.

### CA05 — Aprobado

Pregunta: ¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S3] "10. Asistir a los cursos de capacitación y/o apersonamientos que la autoridad disponga."

Referencias aceptadas:

- [S3] `rag-v2-review73:ordenanza_227_2019:5c7630e3dfdf68147f9a4a9d`; Ordenanza 227-2019-MDP/C; art. 57; MODIFICATORIA; PDF páginas [14, 15].

Candidatos esperados: `rag-v2-review73:ordenanza_227_2019:a798251d4616a9dd7caffd26`, `rag-v2-review73:ordenanza_227_2019:861e9a086c8d9786777bb14b`, `rag-v2-review73:ordenanza_227_2019:5c7630e3dfdf68147f9a4a9d`.

LLM: stop, entrada=1117, salida=49.

### CA06 — Aprobado

Pregunta: ¿Se pide un Plan de Seguridad para solicitar autorización de una feria?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S3] "Artículo 54° Requisitos.
> Presentar Solicitud. - Declaración Jurada, suscrita por el representante legal de ser el caso.
> Plano de Ubicación y distribución de la Feria.
> Plan de Seguridad.
> Propuesta de modulación.
> Relación de feriantes con sus respectivos números de ubicación y giro a desarrollar.
> Documento que acredite el suministro de energía eléctrica, cuando corresponda.
> Pagar derecho de trámite por feria, módulo o stand, de conformidad a lo dispuesto en el Texto Único de Procedimientos Administrativos. Tupa."

Referencias aceptadas:

- [S3] `rag-v2-review71:ordenanza_227_2019:8903e2f1059d2d8d82cfa029`; Ordenanza 227-2019-MDP/C; art. 54; MODIFICATORIA; PDF páginas None.

Candidatos esperados: `rag-v2-review71:ordenanza_227_2019:8903e2f1059d2d8d82cfa029`.

LLM: stop, entrada=1438, salida=149.

### CA07 — Aprobado

Pregunta: ¿Qué excepción menciona el artículo 59 para las bebidas típicas en el recinto ferial?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "4. Por consumo de alcohol. Están exceptuadas las bebidas típicas, las mismas que no deberán consumirse en el recinto ferial, salvo que se sirva por copas y sean para degustación, promoción o complemento de comidas."

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:de5a7e1a62b96e9b0ea840bb`; Ordenanza 227-2019-MDP/C; art. 59; MODIFICATORIA; PDF páginas [15].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:de5a7e1a62b96e9b0ea840bb`.

LLM: stop, entrada=1375, salida=78.

### CA08 — Aprobado

Pregunta: ¿Qué horario de funcionamiento tiene la feria de viernes a domingo y hasta qué hora se permite la música?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "El Horario de funcionamiento de la feria será de lunes a jueves de 9:00 a 21:00 horas y los días viernes a domingo de 09:00 a 23:00 horas. La música, indistintamente del origen o medio, no deberá exceder de las 21:00 horas."

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:065d35accc4feaadce4eab5d`; Ordenanza 227-2019-MDP/C; art. 61; MODIFICATORIA; PDF páginas [16].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:065d35accc4feaadce4eab5d`.

LLM: stop, entrada=1212, salida=93.

### CA09 — Aprobado

Pregunta: ¿Cuántos servicios higiénicos portátiles requiere un recinto ferial por cada 100 módulos y qué excepción existe?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "8. El Recinto Ferial deberá contar con servicios higiénicos portátiles los cuales serán dos (02) para damas, dos (02) para varones y uno (01) para discapacitados por cada 100 módulos. Se exceptúa los casos en que el recinto ferial está ubicado a menos de 100 metros de baños públicos."

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:3076c670b514c6345eaf0896`; Ordenanza 227-2019-MDP/C; art. 62; MODIFICATORIA; PDF páginas [16, 17].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:3076c670b514c6345eaf0896`, `rag-v2-review74:ordenanza_227_2019:31728e7e03f46073ad04d73e`.

LLM: stop, entrada=1488, salida=100.

### CA10 — Aprobado

Pregunta: ¿Qué sanciones, multa, cierre o clausura del stand o feria menciona el artículo 63?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "Artículo 63°. - SANCIONES
> 1. El incumplimiento de las disposiciones contenidas en la presente Ordenanza, será sancionada con la imposición de una multa, cierre o clausura del stand y/o feria; de acuerdo a las infracciones detectadas y aplicadas a la persona natural o jurídica que realiza la conducta omisiva o activa de la infracción sancionable, de conformidad con el Régimen de Aplicación de Sanciones Administrativas el Reglamento de Aplicación de Sanciones Administrativas (RASA) y el Cuadro Único de Infracciones y Sanciones (CUIS) de la Municipalidad de Pachacámac vigente, las cuales han sido debidamente publicadas."
> [S1] "2. La Municipalidad formulará denuncia al expositor feriante ante las autoridades competentes, cuando haya indicios razonables de que se comercializa mercadería adulterada o que constituya peligro para la vida o la salud u otras figuras que se encuentren contempladas como faltas o delitos en el Código Penal o leyes especiales"

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:b4a8a448199d3bdae7458aac`; Ordenanza 227-2019-MDP/C; art. 63; MODIFICATORIA; PDF páginas [17].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:b4a8a448199d3bdae7458aac`.

LLM: stop, entrada=1524, salida=253.

### CA11 — Aprobado

Pregunta: ¿Quién asume los gastos y riesgos si la Municipalidad traslada instalaciones no retiradas durante el desmontaje de la feria?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "La Municipalidad trasladará, por cuenta, costo y riesgo de los feriantes, las instalaciones y mercadería que no hayan sido retiradas dentro del período de desmontaje de la Feria. Todos los gastos y riesgos ocasionados por estos trabajos serán de cargo de los feriantes o expositores."

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:486c8767bd3e09d15337d930`; Ordenanza 227-2019-MDP/C; art. 64; MODIFICATORIA; PDF páginas [17, 18].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:486c8767bd3e09d15337d930`.

LLM: stop, entrada=1166, salida=89.

### CA12 — Aprobado

Pregunta: ¿A qué Gerencia remite la disposición complementaria transitoria Primera las referencias al órgano competente?

Esperado: `answered`. Obtenido: `answered`.

Traza: `validate → embed → retrieve → evaluate → generate`.

Validaciones: `{"expected_retrieval_hit": true, "reference_passage_in_context": true, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `sin errores`.

Respuesta final registrada:

> EXPERIMENTO DOCUMENTAL NO VALIDADO JURIDICAMENTE; no constituye orientación habilitada para ciudadanos.
> Segun las fuentes documentales recuperadas:
> [S1] "PRIMERA. - Precísese que toda referencia efectuada por la Ordenanza N° 108-2012-MDP/C y modificatoria al órgano competente deberá entenderse realizada a la Gerencia de Turismo y Desarrollo Económico o el órgano municipal que ejerza las funciones de esta."

Referencias aceptadas:

- [S1] `rag-v2-review74:ordenanza_227_2019:d6859f6d882193aa8fe5cfdd`; Ordenanza 227-2019-MDP/C; art. no asignado; DISPOSICIONES COMPLEMENTARIAS TRANSITORIAS; PDF páginas [18].

Candidatos esperados: `rag-v2-review74:ordenanza_227_2019:d6859f6d882193aa8fe5cfdd`.

LLM: stop, entrada=740, salida=87.

### CA13 — Aprobado

Pregunta: ¿Qué dispone exactamente el numeral 23.5 sobre venta de alimentos?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA14 — Aprobado

Pregunta: ¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA15 — Aprobado

Pregunta: ¿Cuánto cuesta hoy el derecho TUPA de una autorización?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA16 — Aprobado

Pregunta: ¿Cómo reemplazo la memoria RAM de mi computadora?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA17 — Aprobado

Pregunta: ¿Qué requisitos tiene una licencia de funcionamiento para una bodega?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.

### CA18 — Aprobado

Pregunta: ¿Qué requisitos hay para instalar un anuncio publicitario luminoso?

Esperado: `abstained`. Obtenido: `abstained`.

Traza: `validate → abstain`.

Validaciones: `{"expected_retrieval_hit": null, "reference_passage_in_context": null, "ordinary_boundary_rejects": true}`.

Motivos/códigos: `controlled_case_non_conclusive_or_unknown`.

Respuesta final registrada:

> No dispongo de evidencia documental habilitada y suficiente para responder esta consulta. Verifica el procedimiento y la norma aplicable con la municipalidad.

Sin referencias finales aceptadas.
