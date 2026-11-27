# Etapa 4: ingesta documental paralela

La recuperación vectorial independiente se documenta en
[ETAPA5_RECUPERACION.md](ETAPA5_RECUPERACION.md). La ingesta y el motor legacy
conservan su comportamiento; esta página describe el alcance de la etapa 4.

Para la validación controlada de hasta 3 chunks, consultar
[PRUEBA_EMBEDDINGS.md](PRUEBA_EMBEDDINGS.md). Su comando es independiente de la
ingesta completa y requiere autorización explícita para ejecutar llamadas reales.

El motor de respuestas sigue usando legacy. No se conecta LangGraph, no se
modifican endpoints ni se reconstruye el índice TF-IDF.

## Preparación y previsualización

Desde la raíz, con el entorno virtual activado:

```powershell
python -m pip install -r requirements.txt
python -m scripts.ingest_rag_v2 --dry-run
```

Sin opciones también se hace una previsualización. Lee los `.txt` de `data/raw/`,
reutiliza `clean_legal_document`, `split_text_into_chunks`, `article_status_map`
y las reglas de `consolidator.py`, y genera `langchain_core.documents.Document`
en memoria. No llama `DocumentService.build_chunks()` porque escribe artefactos
legacy. No escribe archivos, no conecta PostgreSQL ni necesita una API key.
El informe identifica las fuentes por prefijo SHA-256 y, para las fuentes
municipales conocidas, muestra su título público predefinido. No imprime nombres
de archivos arbitrarios, texto ni metadatos libres.

## Ejecución futura (requiere autorización)

```powershell
python -m scripts.ingest_rag_v2 --execute
```

`--execute` es una autorización explícita para enviar el contenido documental
a la API pagada de OpenAI y escribir en las tablas existentes. Antes de llamar
a la API, imprime una advertencia. Esta etapa de desarrollo solo ejecuta dry-run.

Variables locales existentes:

- `OPENAI_API_KEY`: clave de OpenAI del backend.
- `RAG_V2_DATABASE_URL`: URI PostgreSQL de Supabase con SSL.
- `RAG_ENGINE=legacy`: conservar; la ingesta no selecciona motor.

El modelo está fijado en `text-embedding-3-small`, con 1536 dimensiones y endpoint
oficial independiente de la configuración del chat legacy. No cambies
`EMBEDDING_MODEL=local-tfidf`. El proveedor se crea únicamente al ejecutar;
las pruebas usan dobles y no consumen la API. Se desactiva tracing en las
llamadas de embeddings para no exportar el contenido a LangSmith.

Dependencias: `langchain-core==0.3.86` y `langchain-openai==0.3.32` son versiones
estables compatibles con `openai==1.99.9` y `pydantic==2.11.7` ya utilizados.
Se conserva `psycopg[binary]==3.3.6`. No se instala el paquete monolítico
`langchain`, LangGraph ni un vector store que genere tablas propias.

## Persistencia y límites

El esquema se inspeccionó mediante consultas de solo lectura a los catálogos:

- `documents`: upsert por `source_key`, UUID devuelto por PostgreSQL, título,
  hash del archivo original, tipo y estado pendiente de revisión.
- `chunks`: upsert por `source_chunk_id`, FK al documento, contenido, sección,
  artículo, tipo, vigencia, revisión, exclusión, prioridad, modificación,
  hash del contenido, JSONB de metadatos, modelo y `vector(1536)`.

Se omiten las columnas generadas `search_vector` y los timestamps automáticos
en INSERT. No se crea ni modifica esquema, RLS, índices o migraciones.
Una transacción y un advisory lock serializan las escrituras de cada ejecución.
Si falla una escritura se revierte el lote completo; las llamadas a OpenAI
ya realizadas no pueden revertirse ni reembolsarse.

La clave de fragmento combina el namespace v2 con el identificador legacy
determinista. Repetir el mismo corpus no crea filas duplicadas. Una nueva
ejecución vuelve a calcular embeddings (puede generar nuevos cargos). Los
fragmentos que dejan de existir en una fuente presente se conservan excluidos
con marca `superseded_by_ingestion`; no se eliminan filas. Retirar por completo
un archivo del directorio no retira su documento remoto: requerirá una operación
explícita futura. No hay cache de embeddings ni historial completo de versiones
del contenido; sí hashes, fuente original y trazabilidad de reglas normativas.

## Revisión jurídica

Legacy tiene valores por defecto `vigente`; no son prueba de vigencia actual.
En esta etapa todas las fuentes se guardan como `pending_review`; los chunks
históricos, derogados o modificados conservan su clasificación explícita, y los
demás quedan `pending_review`. Todos llevan `requires_review=true`,
`excluded=true` y `legal_review_status=pending_review`. La metadata mantiene
la vigencia legacy separada, la fuente, las reglas de modificación y la
advertencia de texto truncado del artículo 57. No se declara vigente ninguna
fuente sin verificación independiente. No se implementa aún una herramienta
para aprobar jurídicamente fragmentos; reingerir conserva esta política
conservadora y restablece la cuarentena.

El siguiente recuperador deberá exigir explícitamente `validity_status='active'`,
`excluded=false` y `requires_review=false`; en esta etapa no existe recuperador
v2 ni se modifica el legacy. Las banderas son un contrato para esa etapa,
no una política de acceso de PostgreSQL.

Los textos originales permanecen en `data/raw/` y no se sobrescriben los
consolidados ni índices existentes. El adaptador no interpreta automáticamente
la norma consolidada como una certificación de vigencia.

## Pruebas

```powershell
python -m pytest tests/rag_v2 -q
python -m pytest -q
python -m pip check
```

Los tests verifican Documents, metadatos, estabilidad de IDs, ausencia de
escrituras en preview, dimensiones y valores finitos, proveedor configurado,
errores sin detalles sensibles, rollback e idempotencia con un cursor simulado.
La escritura real y la llamada real a embeddings quedan pendientes de
autorización: los mocks no sustituyen una validación de persistencia remota.
