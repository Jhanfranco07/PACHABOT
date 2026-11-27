# Etapa 7 Auditoría del procesamiento documental

El saneamiento posterior y el manifiesto de revisión están en
[README_ETAPA7_1.md](README_ETAPA7_1.md). Los 167 candidatos y estadísticas
de esta etapa se conservan como antecedente, sin sobrescribir sus artefactos.

## Conclusión y decisión

No se debe vectorizar automáticamente el corpus actual ni copiar los chunks
legacy a Supabase. La auditoría identifica fragmentos estructuralmente
reutilizables, otros que requieren reconstrucción y bloqueos documentales que
no puede resolver un splitter. Se prepararon **167 candidatos** separados,
todos excluidos y pendientes de revisión; **0 están listos para embeddings**.

El alcance de PachaBot sigue incluyendo licencias de funcionamiento, comercio
ambulatorio y anuncios publicitarios sin prioridad funcional. Esta auditoría
utiliza solo el corpus disponible de comercio ambulatorio. No se crean fuentes
para las otras áreas y se mantiene `RAG_ENGINE=legacy`.

La recomendación provisional es un techo de **512 tokens totales por chunk**,
incluyendo el encabezado, con solapamiento objetivo de 32 tokens solo dentro
de una misma unidad padre. Se justifica con la comparación local siguiente;
no se afirma una mejora de precisión semántica sin evaluarla.

## 1 Pipeline real y evidencia de código

| Componente | Ruta y comportamiento observados |
|---|---|
| Importación | `scripts/import_docx_documents.py:25` usa dos DOCX locales mapeados explícitamente y `extract_docx_text` para producir `data/raw/*.txt`. No se ejecutó la importación. |
| Limpieza y chunks legacy | `app/services/document_service.py:36` lee los TXT, llama `clean_legal_document`, escribe `cleaned`, usa `split_text_into_chunks`, produce consolidado y escribe `processed/chunks.json`. No se ejecutó `build_chunks`. |
| Segmentación legacy | `app/utils/chunking.py:30` detecta títulos/artículos y aplica buffers de texto. `_split_large_legal_block:220` y `_fallback_paragraph_chunks:356` comparan **caracteres** mediante `len`, no tokens. Defaults: 700 caracteres y 120 de solapamiento (`app/config.py:78`). |
| TF-IDF | `scripts/ingest_documents.py:16` llama al procesamiento y después a `RetrievalService`. `build_index:65` crea TF-IDF de palabras y caracteres y escribe los dos joblib en `data/vectorstore/`. TF-IDF **no segmenta documentos**. |
| Fuentes adicionales legacy | `RetrievalService.compose_knowledge_index:500` añade `tramites`, FAQ y consolidado mediante `_load_additional_knowledge:507`. `load_index:94` puede reconstruir el índice si faltan o no coinciden sus archivos; por eso no se llamó durante la auditoría. |
| Adaptador v2 existente | `app/rag_v2/ingestion/adapter.py:22` vuelve a leer `raw`, limpia y llama al **mismo segmentador legacy**; envuelve resultados en `langchain_core.documents.Document`, conserva metadatos y aplica cuarentena. No lee los chunks persistidos ni incorpora FAQ/trámites/consolidado al corpus v2. |
| Embeddings v2 | `app/rag_v2/embeddings/openai.py` implementa `OpenAIEmbeddings`, modelo `text-embedding-3-small`, 1536 dimensiones. `ingestion/pipeline.py:6` embebe por lotes y usa el repositorio psycopg. No llama a LangChain para segmentar. |
| Graph v2 | LangGraph orquesta servicios inyectados; no cambia el parser ni mejora automáticamente la calidad de entrada. Su demo local negativa todavía usa el adaptador previo y no acredita el corpus candidato. |
| Alternativa de etapa 7 | `ingestion/candidates.py:50` construye unidades desde el texto limpio; `prepare_candidates:105` aplica `RecursiveCharacterTextSplitter` con longitud tiktoken. No llama al chunker legacy, `DocumentService.build_chunks`, embeddings ni PostgreSQL. |

El replay del adaptador v2 dio **los mismos textos e IDs que los 263 chunks
legacy**, aunque la metadata de revisión v2 es más conservadora. Esta es la
evidencia concreta del riesgo de heredar su segmentación inadvertidamente.
La ejecución pagada de `scripts.ingest_rag_v2 --execute` queda suspendida hasta
revisar esta auditoría y conectar explícitamente un manifiesto candidato.
Su dry-run anterior sigue disponible, pero describe el adaptador anterior.

## 2 Fuentes inspeccionadas y límites del cotejo

Se inspeccionaron tres TXT raw, sus tres cleaned, los tres JSON consolidados,
`processed/chunks.json`, los cinco JSON de trámites/control y el JSON de FAQ.
Los archivos de conversación existentes bajo processed/runtime no se trataron
como corpus ni se analizaron sus datos personales.

| Fuente disponible | Tokens del TXT raw | Chunks A | Candidatos B |
|---|---:|---:|---:|
| Ordenanza 108-2012 | 11.078 | 102 | 78 |
| Ordenanza 227-2019 | 11.075 | 87 | 40 |
| Base ciudadana simplificada | 9.111 | 74 | 49 |
| Total | 31.264 | 263 | 167 |

Las tres versiones cleaned coinciden exactamente con la salida del limpiador
actual, y no se detectaron caracteres de reemplazo U+FFFD. Se cotejaron los dos
DOCX locales indicados por el importador: los TXT coinciden con su extracción
actual tras normalizar BOM y salto final. No tienen tablas, medios embebidos,
notas/headers/footers de texto adicionales ni eliminaciones rastreadas detectadas.
Los hashes completos están en `audit_report.json`.

Esto **no certifica autenticidad oficial**, integridad de la publicación original
o vigencia actual. Fue un cotejo textual de los archivos locales, sin revisión
visual de la publicación municipal ni búsqueda de una versión firmada. El
extractor solo recorre párrafos del cuerpo: otros DOCX futuros con tablas o
anexos requieren una auditoría específica antes de importarlos.

El consolidador reconoce 56 artículos numerados en la base y 20 contenidos
numerados de la modificatoria, además de la modificación al título. El archivo
consolidado contiene 59 entradas y una entrada no verificable. Se reprodujo
en memoria su contenido con las mismas funciones puras: coincide. Reproducir
el mismo código no es una validación jurídica independiente ni se usa como
certificación de vigencia para los nuevos candidatos.

### Bloqueos documentales

- El DOCX/TXT 227 termina durante el artículo 57 en `por ...`. No se completa
  esa frase ni se inventan artículos posteriores. El registro 57–64 de
  `data/tramites/` es un **control de ausencia**, no texto normativo recuperado.
- Hay ocho secuencias de elipsis en la fuente 227: preámbulo y disposiciones
  sobre los artículos 2, 5, 43 y 57. Algunas pueden ser citas abreviadas o
  continuaciones editoriales; necesitan cotejo. No se concluye automáticamente
  que todas sean pérdidas de extracción, pero se bloquea su embedding inicial.
- La disposición del artículo 23 declara un numeral 23.5; el material disponible
  no lo desarrolla como texto numerado. Se mantiene la advertencia del consolidado.
- El artículo 39 de la base presenta una advertencia de renovación frente al
  artículo 5 modificado. No se resuelve el conflicto por similitud ni se completa
  una regla jurídica mediante inferencia.
- Se cita un Anexo 1 en la ordenanza base. Su disponibilidad íntegra no quedó
  acreditada por el cotejo textual; no se presumen modelos o especificaciones
  gráficas ausentes de los DOCX locales.
- FAQ (21 entradas), base simplificada y JSON de requisitos/procedimientos son
  capas derivadas. No sustituyen la ordenanza ni prueban vigencia por sí solas.
  Los seis JSON adicionales quedan inventariados y fuera de la exportación
  hasta verificar referencias y concordancia por entrada.

Las relaciones modificatorias se conservan a partir de `MODIFICATION_RULES`;
son trazabilidad declarada que también necesita revisión, no aprobación
automática. Las versiones histórica y modificada no se mezclan en un mismo
parent ni se deduplican como si tuvieran el mismo efecto jurídico.

## 3 Calidad de los chunks existentes

`data/processed/chunks.json` contiene **263 registros**, no los archivos de
conversación ni necesariamente todas las evidencias del índice compuesto legacy.

| Métrica local | A existente | B candidato de 512 tokens |
|---|---:|---:|
| Registros | 263 | 167 |
| Tokens totales, incluido contexto repetido | 36.958 | 39.290 |
| Mínimo | 8 | 38 |
| Mediana | 143 | 214 |
| P95 | 224 | 489 |
| Máximo observado | 375 | 506 |
| Menores a 40 tokens | 7 | 4 |
| Duplicados de texto completo, exceso | 1 | 0 |

Se usa `cl100k_base`, el tokenizer correspondiente al modelo de embeddings.
Son longitudes calculadas localmente, no consumo facturado. El umbral de
40 tokens es una señal de inspección, no una regla universal para rechazar
artículos jurídicos breves. Ningún chunk existente excede el presupuesto de
512 tokens ni constituye por tamaño un límite del modelo; el problema es
principalmente la estructura y el contexto, no un supuesto exceso de tokens.

Se detectaron 94 registros pertenecientes a artículos repartidos entre varios
chunks y 72 continuaciones sin encabezado de artículo. Hay 120 registros sin
artículo, incluyendo las 74 explicaciones ciudadanas y preámbulos: no todos son
errores, pero no deben tratarse automáticamente como disposiciones normativas.
Las métricas se solapan y no deben sumarse como conjuntos disjuntos.

Ejemplos concretos:

- `ordenanza_108_2012-013`: artículo 3, 126 tokens, texto y encabezados conservados;
  candidato a reutilización **técnica tras revisión**, sin otorgar vigencia.
- `ordenanza_108_2012-020`: artículo 8, 49 tokens, disposición breve contextualizada;
  no debe rechazarse solo por ser corta.
- `ordenanza_108_2012-059`: 9 tokens, únicamente `TITULO VI | PAGO SISA`.
- `ordenanza_227_2019-058`: 8 tokens, únicamente `TITULO IX | FERIAS`.
- `ordenanza_227_2019-014`: continuación del artículo 5 que comienza con
  `a temporal y constituye...`, sin referencia local suficiente a su comienzo.
- `ordenanza_227_2019-062` y siguientes: fragmentos del artículo 57 ya marcado
  no verificable. Fragmentarlo mejor no repara la fuente incompleta.

El chunker puede emitir un encabezado como buffer aislado y llevar los últimos
120 **caracteres** al siguiente fragmento, empezando a mitad de palabra. También
puede mantener un párrafo entero después del carry sin volver a verificar el
límite: 700 no es un techo duro en todas las ramas. No se cambió ese código.

## 4 Alternativa LangChain y justificación del tamaño

Antes de producir candidatos se estudiaron los patrones reales. La fuente base
se separa por artículos, títulos y disposiciones; la modificatoria por sus
21 disposiciones ordinales, asociándolas al artículo objetivo sin confundir el
artículo de la ordenanza modificatoria con el artículo modificado. La guía se
separa por sus encabezados decorados, no por cada lista numerada.

Se obtuvieron **138 unidades padre**: 68 de la base, 22 de la modificatoria
(incluido el preámbulo) y 48 de la guía. Dentro de cada padre se usa LangChain
recursivo con separadores de párrafo, línea y texto, longitud tiktoken y sin
eliminar espacios de la fuente. El encabezado añadido conserva fuente, sección,
artículo objetivo y disposición fuente; su costo se descuenta del presupuesto.

| Techo total | Solapamiento objetivo | Chunks | Padres divididos | Padres completos | Tokens totales |
|---|---:|---:|---:|---:|---:|
| 256 | 32 | 273 | 47 | 91 | 45.119 |
| 384 | 32 | 199 | 22 | 116 | 40.931 |
| **512** | **32** | **167** | **12** | **126** | **39.290** |

512 conserva más unidades completas y repite menos contexto que los otros dos
perfiles. Los tres chunks más grandes suman 6.095 bytes UTF-8 antes de la
envoltura JSON, compatibles con el contexto de 8.000 bytes del grafo al seleccionar
un conjunto limitado. No significa que todos los resultados top_k quepan siempre.
El solapamiento de 32 tokens es un objetivo acotado al padre, no se garantiza
en todos los separadores y nunca cruza artículos o secciones padre.

Cada candidato conserva offsets exactos en cleaned, hash del archivo raw,
hash del texto limpio, hash del cuerpo, parent ID, orden y cantidad de partes,
IDs de vecinos, reglas modificatorias y fuente. Los IDs son deterministas para
el contenido/política; una modificación del padre cambia sus IDs. No dependen
del contador global de chunks de otro documento.

Los 12 padres divididos llevan `parent_required_for_legal_answer=true`.
La ingesta futura debe conservar esa relación y la recuperación debe evaluar
vecinos o el padre antes de dar listas de requisitos por completas. No se
implementó silenciosamente esa expansión en el recuperador actual.
Una disposición puede regular varias operaciones: el artículo 5 requiere
especial revisión para no combinar renovación con otros supuestos. El splitter
no clasifica ni resuelve jurídicamente esas operaciones.

### Cobertura y comparación sin exagerar resultados

Se verificó **100% de cobertura posicional de caracteres no blancos del texto
cleaned disponible**, reconstruible mediante los spans de los candidatos,
incluidas piezas de archivo rechazadas para embedding. No significa cobertura
de la publicación original, completitud de una norma ni cobertura del subconjunto
que finalmente sea aprobado para recuperación.

El informe también mide coincidencia de 5-gramas de palabras únicos respecto
del documento entero. Las proporciones A/B son 0.9600/0.9530 en 108,
0.9444/0.9756 en 227 y 0.9992/0.9603 en la guía. Esta medida pierde n-gramas
que cruzaban límites de secciones, aunque todos los caracteres estén presentes;
no debe venderse como precisión semántica ni ocultar los valores menores.

Se ejecutaron cuatro diagnósticos deterministas de términos (renovación,
requisitos, SISA y zonas), con IDs y coincidencias en el informe JSON. Son
controles léxicos sobre material en cuarentena, no búsqueda ordinaria ni una
evaluación de embeddings. No demuestran que B recupere mejor que A.

## 5 Plan de selección e ingesta

Los **35 chunks antiguos** sin señales de la lista conservadora son candidatos
a reutilización técnica tras revisión; **228 no se reutilizan directamente**.
No se copió ninguno al conjunto B: se reconstruyó desde fuentes para evitar
arrastrar cortes y prefijos antiguos. El revisor puede aprovechar esos 35 como
evidencia de comparación, manteniendo la referencia al documento y artículo.

El conjunto B se distribuye en:

- **64** para revisión técnica/jurídica antes de considerar embedding.
- **21** versiones históricas para archivo, fuera de la recuperación inicial.
- **48** explicaciones derivadas retenidas hasta alinearlas con fuentes primarias.
- **34** rechazados para embedding inicial: contexto no operativo, elipsis,
  artículo 57 truncado y la disposición 23 con advertencia.

Todos mantienen `ready_for_embedding=false`, `requires_review=true`,
`excluded=true`, `exclude_from_retrieval=true` y estado `pending_review`.
Los 64 no son aprobación ni lista autorizada de vectorización. Tampoco se
habilita un documento completo porque parte de sus artículos parezca utilizable.

Procedimiento propuesto, todavía no implementado ni ejecutado:

1. Revisar este informe, fuentes y ejemplos; obtener documentos íntegros y
   aclarar elipsis, 23.5, renovación, anexos y alcance posterior al truncamiento.
2. Aprobar un manifiesto técnico explícito con hashes, padres, selección y
   exclusiones. Resolver los requisitos de contexto de los padres multipartes.
3. Crear un adaptador del manifiesto candidato al repositorio existente, con
   namespace/versionado propio que no sobrescriba datos anteriores. No pasar
   estos JSONL directamente al adaptador de etapa 4 ni confiar en el estado
   textual `vigente` como aprobación.
4. Con autorización de consumo, generar solo los embeddings seleccionados
   (`text-embedding-3-small`, 1536), validar cantidad/dimensiones y guardar
   transaccionalmente en las tablas `rag_v2.documents/chunks` existentes.
   No crear tablas LangChain ni modificar el esquema. Mantener cuarentena.
5. Verificar lectura, hashes, relaciones, idempotencia y exclusiones. La
   aprobación jurídica y la habilitación de columnas/JSONB deben ser explícitas
   y coherentes; almacenar un vector no equivale a aprobar un documento.
6. Evaluar consultas reales de comercio ambulatorio con las fuentes revisadas
   antes de activar el motor. Mantener legacy hasta autorización posterior.

## 6 Artefactos, comandos y presupuesto

Archivos nuevos de implementación: `app/rag_v2/ingestion/candidates.py`,
`app/rag_v2/ingestion/document_audit.py`, `scripts/audit_rag_v2_documents.py`
y `tests/rag_v2/test_document_audit.py`.

Corpus candidato y reportes locales separados:

```text
data/rag_v2_candidates/etapa7/
  candidates.jsonl    # 167 LangChain Documents serializados con sus metadatos
  units.json         # 138 unidades padre, spans y advertencias
  audit_report.json  # estadísticas, evaluación de cada chunk A, cotejos y presupuesto
```

La carpeta generada está ignorada en Git, igual que otros derivados. El exportador
se niega a sobrescribir artefactos locales diferentes y rechaza destinos con
symlinks. El comando de exportación solo escribe en esa ubicación fija.

```powershell
# Recalcular sin escribir artefactos ni conectar servicios
.\.venv\Scripts\python.exe -m scripts.audit_rag_v2_documents --dry-run

# Exportar los candidatos locales; no genera embeddings ni escribe en Supabase
.\.venv\Scripts\python.exe -m scripts.audit_rag_v2_documents --export-candidates

.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Dependencias directas añadidas: `langchain-text-splitters==0.3.11` y
`tiktoken==0.14.0`, conservando las versiones existentes. El tokenizer puede
descargar su vocabulario/cache público la primera vez; no llama a OpenAI ni
consume créditos. Una vez cacheado, tokenizar es local.

Precio de referencia consultado: USD 0.02 por millón de tokens de entrada,
según [OpenAI](https://developers.openai.com/api/docs/models/text-embedding-3-small).
El presupuesto es una proyección, no una autorización ni facturación observada:

| Escenario | Tokens | USD estimados |
|---|---:|---:|
| Todos los 167 candidatos, incluidos archivo y rechazo | 39.290 | 0.00078580 |
| Solo los 64 del pool de revisión | 12.743 | 0.00025486 |
| Autorizado y ejecutado en esta etapa | **0** | **0** |

B reduce el número de chunks, pero tiene un 6.3% más de tokens que A debido
a encabezados trazables y contexto repetido. No se afirma ahorro frente al
legacy ni se recomienda vectorizar piezas rechazadas porque sean baratas.
Las tarifas de la cuenta y el consumo real prevalecen.

## 7 Validación y condiciones pendientes

Las pruebas comprueban determinismo, alineación exacta de spans, cobertura,
límites de tokens, conservación del artículo 16, relaciones con modificatorias,
IDs de vecinos, cuarentena, aislamiento de exportación, protección de archivos
y suspensión de la ingesta pagada. Los tests usan el corpus local y mocks de
los límites de red; no generan embeddings, respuestas ni escrituras remotas.

Resultados ejecutados:

- Tests de etapa 7: **18 aprobados**.
- Suite completa: **309 aprobadas, 4 omitidas y 1 advertencia** de deprecación
  del serializador LangGraph ya documentada en etapa 6.
- `python -m pip check`: sin incompatibilidades.
- Exportación local y dry-run: 3 fuentes, 263 registros A, 167 candidatos B,
  0 preparados para embedding, 0 llamadas remotas y costo ejecutado USD 0.
- Comparación de hashes: **45 archivos protegidos sin cambios** en raw,
  cleaned, consolidated, processed, vectorstore, FAQ y trámites.
- Servicios legacy, chunker y consolidador existentes sin modificaciones.

No se modificaron originales, cleaned, consolidado, processed, fuentes
estructuradas ni índice TF-IDF. Se registraron hashes antes y después para
verificarlo, sin ejecutar `load_index`, `build_index` o `build_chunks`.

Los candidatos son **material de revisión**, no chunks definitivos. Quedan
pendientes el cotejo oficial completo, la revisión jurídica, la selección por
manifiesto, la integración explícita del nuevo preparador y una evaluación
semántica comparativa real. Esta etapa no certifica exactitud normativa ni
autoriza vectorización. No se cambiaron endpoints, simulador o Telegram,
y no hubo commits, push, despliegues ni cambios de Supabase.

Referencia de segmentación: [LangChain RecursiveCharacterTextSplitter](https://docs.langchain.com/oss/python/integrations/splitters/recursive_text_splitter).
