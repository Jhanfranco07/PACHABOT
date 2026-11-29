# Reconstrucción local del JSON legacy

Fecha local: 28 de noviembre de 2026. Esta reconstrucción **no** reemplaza la auditoría histórica de 45 archivos.

`DocumentService.build_chunks()` lee los tres TXT de `data/raw`, aplica `clean_legal_document`, `split_text_into_chunks` con tamaño 700 y solapamiento 120, y escribe `data/processed/chunks.json`. `RetrievalService.load_index()` y `document_audit.audit()` consumen ese JSON. `protected_audit()` consume por separado `.venv/stage7_protected_hashes.json`, exige 45 rutas bajo `data/` y coteja sus SHA-256. Ese archivo histórico no está disponible y no se generó otro con su nombre.

Se ejecutó el pipeline legacy con las salidas `cleaned` y `consolidated` redirigidas a un directorio temporal. Sólo se copió el nuevo `chunks.json` a su ruta habitual. Los tres TXT originales, los documentos jurídicos, manifiestos y resultados de evaluación no se modificaron. Los TXT actuales tienen saltos CRLF; los dos de ordenanzas tienen BOM UTF-8. Los tres coinciden con la línea base **publicada** de 33 archivos, que no acredita igualdad con los 45 bytes históricos. Ya constaba una discrepancia histórica en el TXT ciudadano. La coincidencia de cantidad tampoco acredita igualdad byte a byte con el antiguo `chunks.json`.

| Fuente local | Chunks |
| --- | ---: |
| Base ciudadana de comercio ambulatorio | 74 |
| Ordenanza 108-2012 | 102 |
| Ordenanza 227-2019 | 87 |
| **Total** | **263** |

El JSON reconstruido es [data/processed/chunks.json](../../data/processed/chunks.json), SHA-256 `8cd8e9e92cfbd9fe299f7530b283b398e70072b2407f859438ce7539b15f8823`. La [nueva línea base local](../../data/processed/legacy_reconstruction_baseline_v1.json), SHA-256 `3f01242fe9477a2477ee999d8879919375935f4c8eb771f216585ddcf65bf9f7`, registra las cuatro rutas y hashes, fecha UTC, Python 3.13.17, Pydantic 2.11.7 y parámetros del fragmentador. Su nombre y tipo impiden confundirla con `.venv/stage7_protected_hashes.json`. Esta línea base debe mantenerse local; la fuente ciudadana puede contener datos sensibles.

Las pruebas `test_legacy_reconstruction_local.py` comprobaron estructura JSON, SHA-256 de fuentes y salida, reproducción exacta mediante el limpiador y fragmentador, e indexación y recuperación TF-IDF en un directorio temporal. Las pruebas legacy pertinentes terminaron con **19 aprobadas**. La selección portable ampliada terminó con **247 aprobadas, 4 omitidas, 2 deseleccionadas y una advertencia**. La suite RAG v2 completa terminó con **237 aprobadas, 6 fallidas, 127 errores, 4 omitidas y una advertencia**: los bloqueos restantes dependen de la línea base histórica privada y archivos asociados. Las cuatro omisiones y dos deselecciones no cuentan como aprobadas. No hubo llamadas pagadas ni escrituras remotas.

Para reproducir toda la auditoría histórica aún se necesita recuperar privadamente el archivo original de 45 entradas y **cada archivo exacto que enumera**, con sus rutas y bytes. Sin ese JSON no es posible enumerar ni verificar aquí las 45 rutas exactas. Una línea base nueva de cuatro archivos no se debe pasar a `protected_audit()`. También debe compararse el nuevo `chunks.json` con el original, si se obtiene, antes de afirmar igualdad histórica. `RAG_ENGINE=legacy` sigue activo y RAG v2 permanece aislado.
