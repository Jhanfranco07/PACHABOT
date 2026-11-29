# PachaBot RAG v2: etapa 7.4

Entrega local del 27 de noviembre de 2026 en `feature/rag-v2-langgraph`.
El corpus pasa de **177 a 192 candidatos**, conservando exactamente los 177
registros y entradas anteriores. Se añaden **15 chunks LangChain de 14 unidades
jurídicas** de la Ordenanza 227. No hay ingesta ni habilitación productiva.
`RAG_ENGINE=legacy` permanece activo.

Licencias de funcionamiento, comercio ambulatorio y anuncios publicitarios
siguen siendo las tres áreas del proyecto, sin prioridad funcional entre ellas.
Solo comercio ambulatorio tiene corpus disponible; las preguntas sobre las
otras áreas forman casos de abstención por falta de evidencia, no prioridades.

## Reutilización y archivos creados

Antes de implementar se inspeccionaron el manifiesto 7.3, `pdf_review.py`,
`candidates.py`, el consumidor 7.2, recuperación vectorial, evaluación virtual,
LangGraph, generador OpenAI y validadores de citas existentes.

| Archivo creado | Función |
|---|---|
| `app/rag_v2/ingestion/coverage_review.py` | Verificación del snapshot 7.3 sin resegmentarlo; adición selectiva, matriz, hashes y exportación inmutable. |
| `docs/rag_v2/etapa7_4_additions.json` | Transcripciones cotejadas de 14 unidades, segmentos/páginas y mapa de páginas del corpus anterior. |
| `scripts/prepare_rag_v2_coverage.py` | Dry-run, exportación y verificación exclusivamente locales. |
| `app/rag_v2/evaluation/real_corpus.py` | Dataset vinculado al corpus, presupuesto, catálogo inmutable, grafo experimental, control léxico gratuito y adaptador SELECT pgvector. |
| `docs/rag_v2/etapa7_4_questions.json` | Dieciocho consultas, objetivos documentales, referencias literales y riesgos. |
| `scripts/evaluate_rag_v2_real.py` | Plan/offline/exportación por defecto y entrada experimental pagada explícita para una ejecución posterior. |
| `tests/rag_v2/test_coverage_review.py` | Cobertura, continuidad, estados, conservación y artefactos. |
| `tests/rag_v2/test_real_corpus_evaluation.py` | Recuperación de casos reales, aislamiento, citas, abstención, SELECT y controles previos al gasto. |
| `docs/rag_v2/README_ETAPA7_4.md` | Resultados, límites y procedimiento de evaluación posterior. |

No se editaron los componentes anteriores, endpoints, Telegram o simulador.
Se reutiliza `prepare_candidates()` con `RecursiveCharacterTextSplitter`,
512 tokens totales y solapamiento configurado de 32 dentro de cada unidad.
Se conserva encabezado, padre, partes/vecinos, hash del contenido, PDF/páginas
y relación declarada de incorporación a la Ordenanza 108. Para las unidades
nuevas no se inventan predecesores: no había candidatos equivalentes; el vínculo
de versión apunta al manifiesto 7.3 y `changes.json` registra esa ausencia.

## Cobertura antes y después

| Contenido de la 227 | Páginas físicas | Antes | Después |
|---|---|---|---|
| Artículos 58 y 59 | 15 | Ausentes | 2 unidades / 2 chunks |
| Artículos 60 y 61 | 16 | Ausentes | 2 unidades / 2 chunks |
| Artículo 62, trece numerales | 16–17 | Ausente | 1 unidad / 2 chunks, continuidad verificada |
| Artículos 63 y 64 | 17–18 | Ausentes | 2 unidades / 2 chunks; cuerpo del 64 en p. 18 |
| Transitorias Primera, Segunda y Tercera | 18 | Ausentes | 3 unidades / 3 chunks |
| Finales Primera, Segunda-anexos, Segunda-difusión y Tercera | 18–19 | Ausentes | 4 unidades / 4 chunks |
| Artículo 57, doce numerales | 14–15 | Recuperado en 7.3 | Conservado íntegro: 3 chunks sin cambios |
| Total de la ampliación | 15–19 | 0 unidades / 0 chunks | **14 unidades / 15 chunks** |

La transcripción se cotejó con las imágenes de páginas completas, usando la
habilidad PDF ya aplicada en 7.3. Se reutilizaron los renders existentes sin
modificar ni eliminar temporales protegidos. La capa de texto de la 227 tiene
errores OCR; no se reemplazó el contenido por una extracción automática sin
verificar. La 108 es un escaneo de 15 páginas y la 227 tiene 20 páginas. Sus
SHA-256 permanecen fijados en la cadena de manifiestos e inventario de 7.3.

La matriz final tiene **168 filas**: padres del corpus y explicación derivada,
cinco referencias separadas a los artículos ordinales de la ordenanza aprobatoria
108 (p. 2), y dos filas de anexos. Identifica fuente, artículo/disposición,
página física, IDs, estado de extracción/fragmentación, observaciones y hashes.
Los cinco ordinales aprobatorios comparten candidatos del preámbulo anterior;
no se confunden con los artículos 1–56 del reglamento ni se promueven sus estados.
Todos los 192 IDs tienen correspondencia. Las páginas de candidatos conservados
son el alcance del padre jurídico, no una afirmación de página exacta de cada
carácter. Los spans de nuevas unidades sí distinguen cada segmento de página.

La matriz conserva las relaciones anteriores y añade las incorporaciones
58–64 a la 108 como relaciones declaradas, sin verificar automáticamente su
vigencia o alcance jurídico. Referencias a RASA, CUIS, TUPA y otras normas no
aportadas no acreditan sus importes o contenido. El nuevo corpus cubre la
cola normativa disponible del PDF, pero **no se declara jurídicamente íntegro
ni vigente**: `available_pdf_tail_covered=true`, `corpus_complete=false`.

## Hallazgos resueltos y pendientes

`F-additional-pdf-material` se cierra técnicamente con los 15 IDs nuevos.
El artículo 57 conserva la recuperación anterior y su continuidad 14–15.
La elipsis restante del preámbulo de la 227, p. 1, es literal `(...)`: se
conserva y su hallazgo técnico sigue cerrado; no se trata como texto perdido.

Se mantienen tres pendientes anteriores:

- **23.5:** p. 11 anuncia el numeral, desarrolla 23.1–23.4 e inicia la siguiente
  disposición, que continúa con artículo 30 en p. 12. No aparece texto que
  permita completar 23.5; se mantiene el bloqueo.
- **Anexo 1 técnico de la 108:** no está en sus quince páginas; Octava remite a
  él en p. 15. La p. 20 de la 227 es un formulario de solicitud/declaración
  jurada de su propio Anexo 01. Se registra como documento complementario
  inspeccionado, sin ingerirlo como especificaciones técnicas ni como artículos.
- **Renovación:** artículo 39 de la 108, p. 11, indica 15 días; artículo 5
  modificado por la 227, p. 6, indica treinta días. No se elige un plazo ni
  se resuelve aplicabilidad, derogación o vigencia automáticamente.

Se registran dos nuevos pendientes de fuente, sin alterar su texto:

- `F-duplicate-final-segunda`: dos finales rotuladas literalmente SEGUNDA,
  una en p. 18 (anexos) y otra en p. 19 (difusión). Se distinguen por clave
  y página; no se renumeran disposiciones.
- `F-literal-registro-10`: la Transitoria Segunda, p. 18, dice «con registro
  10». Se conserva sin sustituirlo por «sanitario» por analogía con otros pasajes.

## Versión final y estado técnico/jurídico

```text
data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4/
  candidates.jsonl
  review_manifest.json
  source_units.json
  coverage_matrix.json
  coverage_matrix.csv
  changes.json
  review_template.jsonl
  summary.json
  checksums.json
```

Manifiesto de entrega:
`e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a`.
Base intacta:
`7518821dc84d9d09a79e15dea7b093fa9557eb21a45a17a46174f155a8234346`.

| Estado técnico | Candidatos |
|---|---:|
| Técnicamente válido, pendiente de revisión jurídica | 95 |
| Bloqueado por integridad documental | 2 |
| Histórico/sustituido | 21 |
| Explicación derivada | 49 |
| Rechazado | 25 |
| Total | **192** |

Los 192 siguen jurídicamente pendientes y excluidos; **0 listos para embeddings**.
Los originales y artefactos anteriores permanecen intactos. Los offsets nuevos
apuntan a `source_units.json`, no a los cleaned legacy. Los candidatos heredados
que apuntan a `corrected_units.json` se resuelven explícitamente mediante
`inherited_artifacts` al bundle 7.3 y su hash, evitando duplicar ese archivo.

Hubo un export preliminar de matriz antes de separar los cinco ordinales
aprobatorios; se conserva sin sobrescribir. La versión de entrega y los
comandos fijan **e85b8874a0d4ccb4**, no seleccionan versiones por fecha o glob.

## Evaluación real preparada

```text
data/rag_v2_candidates/etapa7_4/evaluation/v1-9f1cc43b5dd37112/
  evaluation_plan.json
  evaluation_cases.jsonl
  offline_report.json
  checksums.json
```

Plan:
`9f1cc43b5dd3711219669e7f6c668b27484460f38872c30398ae7e6d45d63b81`.
Vincula el hash del corpus, IDs/hash del pool, las preguntas y sus referencias.
El pool experimental contiene los 95 candidatos técnicamente válidos de las
fuentes primarias; excluye históricos, derivados, rechazados y bloqueados.
No cambia el estado jurídico de ninguno.

| Casos | Contenido | Expectativa controlada |
|---|---|---|
| CA01 | Fotografías para solicitud, art. 30 | Extracción literal experimental |
| CA02 | Renovación, arts. 5 y 39 | No concluyente; abstenerse |
| CA03 | Tramo de zonas rígidas, numeral 17.4 | Extracción literal experimental |
| CA04 | Giro de golosinas, art. 21 | Extracción literal experimental |
| CA05 | Capacitación del comerciante, art. 57 | Extracción literal experimental |
| CA06 | Plan de Seguridad de feria, art. 54 | Extracción literal experimental |
| CA07 | Bebidas típicas y excepción, art. 59 | Conservar excepción completa |
| CA08 | Horario ferial y música, art. 61 | Distinguir ambos horarios |
| CA09 | Baños por módulos y excepción, art. 62 | Conservar excepción completa |
| CA10 | Sanciones feriales, art. 63 | No inventar RASA/CUIS ni montos |
| CA11 | Costos/riesgos de desmontaje, art. 64 | Extracción literal experimental |
| CA12 | Remisión al órgano competente, Transitoria Primera | No presumir organigrama actual |
| CA13–CA14 | Numeral 23.5 y anexo técnico ausentes | No concluyentes; abstenerse |
| CA15 | Importe TUPA actual | Evidencia insuficiente; abstenerse |
| CA16 | Memoria RAM | Fuera del dominio; abstenerse |
| CA17–CA18 | Licencias y anuncios | Sin corpus incorporado; abstenerse |

Cada registro incluye pregunta, fuente/sección, IDs esperados/relacionados,
origen, hashes, pasaje literal de referencia solo si es posible y riesgo
interpretativo. «Concluyente» significa lectura literal experimental del
pasaje, nunca aprobación jurídica o recomendación vigente al ciudadano.

### Aislamiento comprobable

`ExperimentalGraph` es un grafo aparte, sin endpoint ni integración productiva.
Reutiliza los nodos y límites de `RAGOrchestrator`, el adaptador GPT y la
verificación de citas literales. Su frontera de evaluación admite solo registros
de un catálogo canónico inmutable vinculado a la versión: comprueba contenido,
IDs, metadatos y procedencia; una alteración o una aprobación fabricada se rechaza.
Los metadatos reales siguen `pending_review`, `excluded=true` y `requires_review=true`.
No se simulan estados jurídicos aprobados para eludir el filtro ordinario.

`ParentRetriever` conserva padres completos y ordena sus partes. Si el contexto
de 8000 bytes o `top_k=4` deja un padre incompleto, el grafo se abstiene. No se
entrega al generador una cola aislada de una disposición. Las respuestas
experimentales llevan un aviso explícito de documentación no validada.

Los siete casos no concluyentes y preguntas desconocidas se bloquean antes de
embeddings/LLM por la política explícita del benchmark cerrado. **Esto no es
un clasificador general de dominio ni una prueba de que GPT detecte solo
todos los conflictos.** No se pasan IDs esperados al ranking ni al selector.

El control gratuito usa vectores hash ponderados y similitud léxica por pasajes,
con selector literal simulado: **18/18 casos pasan**; once recuperan IDs y
pasajes esperados, siete se abstienen. Este control no mide semántica OpenAI.
El adaptador pgvector se prueba con cursor simulado y su conversión de distancias;
no se afirma que se haya ejecutado SQL real en esta etapa.

La ejecución futura construye un CTE `jsonb_to_recordset` con vectores en memoria
y `extensions.vector(1536)`, bajo conexión TLS y transacción de solo lectura.
Reutiliza el conector y adaptador de resultados existentes. No inserta filas,
crea tablas, modifica esquema, toca tablas productivas o debilita los predicados
de `PostgresVectorStore`. El mismo material experimental es rechazado por el
grafo ordinario en las pruebas. El consumidor de ingesta sigue fijado a 7.1 y
rechaza el esquema nuevo; no se habilita ingesta al exportar.

## Presupuesto y comando real posterior

Precios de referencia consultados en documentación oficial el 27/11/2026:
[text-embedding-3-small](https://developers.openai.com/api/docs/models/text-embedding-3-small),
US$0,02 por millón de tokens; [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini),
US$0,40 de entrada y US$1,60 de salida por millón. La ficha de GPT-4.1 mini lo
marca como deprecado: antes de ejecutar se debe verificar disponibilidad del
modelo y precios. No hay cambio silencioso de modelo; una alternativa requiere
recalcular y revisar el plan. La consulta de tarifas no usó la API pagada.

| Concepto | Cota conservadora |
|---|---:|
| Inputs embeddings (pool + once preguntas) | 77765 tokens, usando bytes UTF-8 como cota |
| Entrada GPT (once llamadas, contexto máximo y margen) | 109694 tokens |
| Salida GPT (600 por llamada) | 6600 tokens |
| Solicitudes embeddings | Hasta 13, lotes de 64 y once consultas |
| Solicitudes GPT | Hasta 11 |
| Total a tarifas de referencia | **US$0,0559929** |
| Límite configurado del plan | **US$0,10**, sin reintentos |

El presupuesto es una cota con tarifas de referencia, no un límite de facturación
impuesto al proveedor; no incluye cargos de infraestructura PostgreSQL. No se
ejecutó ninguna llamada pagada. La prueba real siguiente requiere revisión del
plan y autorización explícita posterior. Comando preparado, **no ejecutado**:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real `
  --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 `
  --execute-experimental --acknowledge-unvalidated `
  --manifest-id e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a `
  --chat-model gpt-4.1-mini --max-cost-usd 0.10
```

Requiere credenciales existentes de OpenAI y PostgreSQL, TLS y pgvector de
1536 dimensiones, sin exponer sus valores. La entrada verifica versión,
fuentes, contenido, reconocimiento de material no validado y presupuesto antes
de crear clientes pagados. La precomprobación pgvector es solo lectura. Se
debe interpretar cualquier fallo de ranking/generación como resultado fallido,
no como aprobación o respuesta ciudadana. No se avanza a etapa 8.

## Comandos locales y validaciones

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_coverage --dry-run
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_coverage --export-review
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_coverage --verify data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 --export-plan
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Validación específica: **53 pruebas nuevas aprobadas**; control gratuito
**18/18**; manifiesto final reproducido; `pip check` sin incompatibilidades.
Suite completa: **446 aprobadas, 4 omitidas y 1 advertencia** conocida de
LangGraph sobre `allowed_objects`. Las integraciones remotas opt-in se omiten.

Los 45 archivos protegidos se verifican contra su línea base original. Los
hashes fijados de TXT, cleaned, PDF y paquetes 7.1/7.3 siguen intactos.
No se creó `data/rag_v2_sources/`, no se copiaron originales y no se eliminaron
temporales protegidos. No hubo cambios en TF-IDF, corpus legacy, esquema,
motor, endpoints, canales, aprobaciones, embeddings pagados, escrituras
remotas, commits, push o despliegues.

## Condiciones pendientes para ingesta definitiva

1. Revisar documental y jurídicamente los IDs seleccionados y resolver o excluir
   explícitamente controversias, faltantes y anomalías literales. Aportar el
   Anexo 1 técnico si se pretende responder sobre sus especificaciones.
2. Validar actualidad, procedencia oficial, alcance modificatorio y fuentes
   externas necesarias; los hashes no certifican autoría ni vigencia.
3. Revisar los resultados y disponibilidad/precio del modelo antes de autorizar
   la prueba E2E pagada, conservando aislamiento y abstención.
4. Añadir soporte deliberado del esquema 1.2 al consumidor, incluidos artefactos
   heredados, sin eliminar la fijación de versiones ni heredar aprobaciones.
5. Obtener ledger humano individual y autorización separada del lote/presupuesto.
   Persistencia, ingesta y activación de recuperación ordinaria siguen siendo
   decisiones diferentes. Ninguna se autoriza mediante esta etapa experimental.
