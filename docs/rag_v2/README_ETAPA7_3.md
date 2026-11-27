# Etapa 7.3: cotejo PDF y regeneración selectiva con LangChain

El cotejo local del 27 de noviembre de 2026 reemplaza **8 candidatos por 10
chunks nuevos**, correspondientes a cuatro padres jurídicos de la Ordenanza
227: artículos 2, 5, 43 y 57. Los otros **167 candidatos y sus entradas de
manifiesto se conservan exactamente**, incluidos IDs, texto, hashes y metadatos.
El nuevo corpus contiene **177 candidatos**, todos pendientes de revisión
jurídica y excluidos de embeddings/recuperación ordinaria.

Se trabaja en `feature/rag-v2-langgraph`, con `RAG_ENGINE=legacy`. La inspección
anterior solo disponía de TXT; ahora se utilizan los dos PDF incorporados por
el usuario, directamente desde `data/raw/`.

## Fuentes y revisión visual

| Fuente | Páginas físicas | SHA-256 |
|---|---:|---|
| `data/raw/ORDENANZA N° 108-2012.pdf` | 15 | `4163e9db5a0ff7de4b93da6d5e72499cf390c5bfce02fe4087cf587f9ecf6718` |
| `data/raw/ORDENANZA N° 227-2019.pdf` | 20 | `35f772957658a1e0bb44640237884bf3c92c86e990cd112b78e3cb6370b6065e` |

La 108 es un escaneo sin capa de texto en sus 15 páginas. La 227 tiene capa
de texto con errores de reconocimiento; no se utiliza como transcripción
normativa automática. Se renderizaron las 35 páginas. La 108 se inspeccionó
en vista conjunta y se revisaron a tamaño legible las páginas 1, 2, 10, 11,
14 y 15. Los pasajes de la 227 se cotejaron visualmente en páginas 1, 4–7,
11–15 y 18–20. Las referencias usan **página física desde 1**: por ejemplo,
la página física 11 de la 108 lleva folio impreso 9.

Se trata de fuentes aportadas para cotejo. No se certificó autenticidad oficial
mediante firma digital ni vigencia jurídica actual. Los hashes fijan la
evidencia y no acreditan autoría o autoridad.

| TXT conservado | Bytes | SHA-256 |
|---|---:|---|
| `data/raw/ordenanza_108_2012.txt` | 41546 | `d15bc9714ec5fb0b31930f805088aebc2ab562eeb646f33788cd1d1399195dd9` |
| `data/raw/ordenanza_227_2019.txt` | 41708 | `74df28112c06de366a5ff1b06139d2c67ad41af07440c117a94adbcfffc01306` |

## Cotejo de los doce registros pendientes anteriores

| Hallazgo | Evidencia PDF | Resultado |
|---|---|---|
| `F-truncation` | 227, pp. 14–15: artículo 57 con numerales 1–12. El TXT omite el 1, comienzo del 2 y numeración; corta el 8 y omite 9–12. | Se transcriben los doce numerales, sin incorporar el artículo 58 posterior. |
| `F-ellipsis-40473` | 227, p. 15: el numeral 8 continúa después de «por». | Se recupera la continuación; comparte corrección con `F-truncation`. |
| `F-ellipsis-12304`, `F-ellipsis-12308` | 227, pp. 4–5: «Esta autorización» continúa con «no da derecho». El padre del artículo 2 termina en p. 6. | Se retiran ambos marcadores; no se cambia el resto del padre. |
| `F-ellipsis-18634`, `F-ellipsis-18639` | 227, pp. 6–7: «podrá solicitar la» continúa con «autorización municipal». | Se retiran marcadores y comilla de cierre espuria. No se modifica el plazo de renovación. |
| `F-ellipsis-35111`, `F-ellipsis-35116` | 227, pp. 12–13: «informales. Asi» continúa con «mismo, está facultada». | Se conserva el punto y se recompone «Asimismo» sin elipsis ni comilla espuria. |
| `F-ellipsis-2557` | 227, p. 1: la cita del artículo 40 termina literalmente en `(...)`. | Se conserva el marcador y el candidato original; se cierra como elipsis de la fuente, sin reparación textual. |
| `F-missing_numeral_23_5` | 227, p. 11: anuncia 23.5, desarrolla 23.1–23.4 e inicia Décimo Segundo. P. 12 continúa con artículo 30. | Ausencia confirmada en el PDF aportado. Sigue bloqueado; no se inventa 23.5 ni se borra el anuncio. |
| `F-annex-1` | 108, p. 15: Octava remite a especificaciones y modelos de módulos, pero el PDF termina con cierre y firmas; no incluye el anexo. | Sigue faltando el Anexo 1 técnico de la 108. |
| `F-renewal_conflict` | 108, art. 39, p. 11: 15 días; 227, art. 5, p. 6: treinta (30) días. | Diferencia corroborada. Interpretación, derogación y vigencia permanecen pendientes de revisión jurídica. |

De los doce registros: **ocho se resuelven por corrección de extracción**,
**uno se cierra conservando una elipsis literal** y **tres siguen pendientes**.
No son doce errores independientes. Los dos hallazgos técnicos ya resueltos
en 7.1 conservan su estado.

La 227 remite en p. 18 a su propio Anexo 01 y p. 20 contiene una
**solicitud/declaración jurada gratuita**. Este formulario no sustituye las
especificaciones técnicas y modelos del Anexo 1 de la 108. Se registra como
evidencia; sus casillas no se convierten en disposiciones normativas.

Se añade `F-additional-pdf-material`: las pp. 15–19 de la 227 contienen
artículos 58–64 y disposiciones complementarias que faltan en el TXT y los
175 candidatos. Su extracción y cotejo específico quedan pendientes; no se
incorporan a esta regeneración limitada a padres existentes. Por ello
`corpus_complete=false`: el corpus de la 227 sigue siendo parcial.

## Implementación y trazabilidad

`app/rag_v2/ingestion/pdf_review.py` verifica el paquete 7.1, aplica solo las
tres sustituciones y la transcripción del artículo 57 registradas en
`etapa7_3_corrections.json`, y llama a `candidates.prepare_candidates()` una
vez por cada padre afectado. Usa `RecursiveCharacterTextSplitter` de LangChain:
512 tokens totales, solapamiento configurado de 32 y encabezado descontado
del cuerpo. Produce `langchain_core.documents.Document`.

La reproducción del paquete anterior verifica su integridad; no sustituye
sus candidatos. Solo los cuatro padres corregidos pasan a la nueva política
`etapa7.3-pdf-v1`. No se modifica el detector general de etapa 7: su advertencia
incondicional de artículo 57 truncado se elimina únicamente en la versión
con transcripción completa cotejada. El artículo 5 conserva el aviso jurídico.

| Artículo de la 227 | Candidatos reemplazados | Chunks nuevos |
|---|---:|---:|
| 2 | 3 | 3 |
| 5 | 3 | 3 |
| 43 | 1 | 1 |
| 57 | 1 | 3 |
| Total | **8** | **10** |

Los nuevos IDs/padres dependen del contenido y política, con vínculos a todos
los IDs anteriores del padre, hashes y vecinos. Los IDs lógicos de documento
se conservan vinculados al TXT; el PDF tiene ruta y hash separados. Los spans
nuevos apuntan a `artifact:corrected_units.json` y JSON Pointer, con hashes de
archivo y unidad; **no simulan offsets del cleaned legacy**. Los offsets y
hashes anteriores se conservan aparte. `source_text_sha256` conserva la
identidad textual del TXT y `corrected_unit_sha256` identifica la corrección.
Las páginas de los artículos 2, 5 y 43 cubren el padre completo; en el 57 los
spans distinguen pp. 14 y 15. Se verifica cobertura de todos los caracteres
no blancos de las unidades corregidas y el límite de tokens.

## Nuevo manifiesto

```text
data/rag_v2_candidates/etapa7_3/v1-7518821dc84d9d09/
  review_manifest.json
  candidates.jsonl
  corrected_units.json
  pdf_inventory.json
  review_template.jsonl
  summary.json
  checksums.json
```

Identidad completa:
`7518821dc84d9d09a79e15dea7b093fa9557eb21a45a17a46174f155a8234346`.
Manifiesto base conservado:
`8b3c5c746c0add0d2782b6bdb0d98e4c0bc39c4f6ad5a74c7ce842b33e4c7b73`.

El esquema 1.1 incluye hashes de artefactos anteriores, receta, inventario
de todas las páginas, evidencia visual, reemplazos y hallazgos antes/después.
Las 177 decisiones siguen `pending`, sin revisores inventados. Quedan
80 candidatos técnicamente válidos pendientes jurídicos, 2 bloqueados por
integridad, 21 históricos, 49 derivados y 25 rechazados.

El consumidor 7.2 sigue fijado al manifiesto 7.1 y **rechaza esta versión**.
No se amplía su autorización ni se añade ingesta. Una integración futura
deberá validar deliberadamente el esquema nuevo, obtener revisión jurídica
y autorización separadas, y conservar el pipeline RAG v2; no debe volver al
adaptador/segmentador legacy.

## Reproducción y pruebas

Dependencia opcional de cotejo, sin modificar los requisitos del servicio:

```powershell
.\.venv\Scripts\python.exe -m pip install -r docs/rag_v2/requirements-etapa7_3.txt
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_pdf_review --dry-run
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_pdf_review --export-review
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_pdf_review --verify data/rag_v2_candidates/etapa7_3/v1-7518821dc84d9d09
.\.venv\Scripts\python.exe -m pytest tests/rag_v2/test_pdf_review.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

El exportador es idempotente y rechaza sobrescribir un paquete diferente.
El verificador reproduce los artefactos desde fuentes y receta; rechaza
manipulación de PDF, páginas, hashes o contenido. No existe `--execute`.

Ejecutado: **18 pruebas nuevas aprobadas**; suite completa: **393 aprobadas,
4 omitidas y 1 advertencia** conocida de LangGraph sobre `allowed_objects`.
El paquete exportado se reprodujo correctamente y `pip check` no encontró
incompatibilidades. Las integraciones remotas opt-in no se ejecutaron.

Sin cambios: los 45 archivos de la línea base protegida y los 18 del snapshot
de fuentes y paquetes anteriores, incluidos los PDF. No se creó
`data/rag_v2_sources/`, ni se copiaron fuentes. TXT, cleaned, corpus/índice
TF-IDF, paquetes anteriores, motor y código legacy permanecen intactos.
No hubo aprobaciones automáticas, embeddings pagados, ingesta, escrituras
remotas, commits, push ni despliegues.
