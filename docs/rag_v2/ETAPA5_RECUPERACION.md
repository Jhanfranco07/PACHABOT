# Etapa 5: recuperador vectorial desacoplado

La evaluación controlada posterior está en
[EVALUACION_SEMANTICA.md](EVALUACION_SEMANTICA.md). La prueba real de ingesta de
3 chunks fue confirmada por el usuario después de cerrar esta etapa; las
referencias siguientes a tablas vacías describen su inspección histórica.

El motor público permanece en `RAG_ENGINE=legacy`. Este componente no se
registra en FastAPI, el simulador web, Telegram ni los servicios anteriores.
No llama a OpenAI, no ingiere documentos y no implementa LangGraph.

## Interfaces y uso

```python
from app.rag_v2.repositories.vector_search import PostgresVectorStore
from app.rag_v2.retrieval.service import VectorRetriever

# query_vector debe venir del MISMO modelo usado en la ingesta:
# text-embedding-3-small, 1536 dimensiones. No se genera aquí.
retriever = VectorRetriever(PostgresVectorStore())
hits = retriever.retrieve(query_vector, top_k=4, min_similarity=0.35)
```

- `QueryEmbeddingProvider`: protocolo con `embed_query`, compatible con el
  proveedor LangChain existente. Se define la interfaz pero no se invoca.
- `VectorDocumentStore`: contrato de búsqueda sobre un vector ya calculado.
- `VectorRetriever`: valida parámetros y vector; delega al store inyectado.
- `PostgresVectorStore`: implementación de lectura con psycopg.
- `RetrievalResult`: UUID de chunk/documento, claves de fuente, título, tipo,
  número de documento, URL, contenido original, artículo, sección, tipo de
  contenido, capa documental, modificación, metadatos separados del documento
  y del fragmento, y similitud.

No hay listas cerradas de trámites ni un filtro exclusivo de comercio
ambulatorio. Los tipos y metadatos admiten TUPA, licencias y otras normas.
No se duplican el procesamiento jurídico ni la validación de dimensiones:
se reutiliza `validate_vectors` del proveedor existente.

## Esquema e índice realmente inspeccionados

Inspección de solo lectura el 2 de noviembre de 2026:

- pgvector 0.8.2 instalado en el esquema `extensions`.
- `rag_v2.chunks.embedding`: `vector(1536)`; FK a `documents.id` ya existente.
- Índice `rag_v2_chunks_embedding_hnsw_idx`: HNSW con `vector_cosine_ops`.
- Ambas tablas estaban vacías: no había datos que habilitar o recuperar.

Se usa `OPERATOR(extensions.<=>)` y el tipo `extensions.vector(1536)` para no
depender del search_path. La distancia se ordena ascendentemente con LIMIT
en la consulta interior, forma compatible con el índice existente. No se crea
ningún índice, tabla ni política. El planificador decide si usar HNSW o un
recorrido secuencial; no se afirma que siempre utilice el índice.

Referencias: [Supabase HNSW](https://supabase.com/docs/guides/ai/vector-indexes/hnsw-indexes)
y [pgvector](https://github.com/pgvector/pgvector).

## Semántica de relevancia

`similarity = 1 - cosine_distance`, con rango teórico [-1, 1]:

- 1: dirección idéntica; 0: ortogonales; -1: opuestos.
- `min_similarity` es inclusivo, con valor por defecto 0.35.
- No es una probabilidad ni un porcentaje de confianza jurídica; necesita
  calibración con consultas municipales y documentos revisados.
- `top_k` es el máximo de resultados, entre 1 y 100; por defecto 4.
- El modelo se filtra por `text-embedding-3-small`. Tener 1536 dimensiones no
  garantiza que un vector del llamador provenga de ese modelo: es su contrato.

El SQL filtra habilitación y modelo antes del límite, selecciona candidatos
por distancia y aplica el umbral en una consulta exterior materializada.
Ordena los resultados por distancia y después por clave del fragmento; los
empates justo en el límite no garantizan selección idéntica con ANN.
Se acota el score devuelto a [-1, 1] por redondeo float32.

HNSW es aproximado: puede omitir vecinos y producir menos de top_k resultados
tras aplicar filtros. Se configura `hnsw.iterative_scan='strict_order'` en la
transacción (disponible en pgvector 0.8.2) para continuar el escaneo cuando se
rechazan candidatos. No implica recall perfecto; evaluarlo con datos reales
antes de producción. No hay fallback silencioso a TF-IDF ni a fuentes sin revisar.

## Habilitación documental: criterio conservador

Se exigen simultáneamente:

1. `documents.status='active'` y `chunks.validity_status='active'`.
2. `chunks.excluded=false` y `chunks.requires_review=false`.
3. `metadata.legal_review_status='approved'` en documento **y** chunk.
4. Si existen `exclude_from_retrieval`, `requires_review`, `excluded` o
   `integration_probe` en los metadatos de cualquiera, deben ser JSON `false`.
   Ausencia de esas banderas opcionales equivale a false. Valores ambiguos
   como `"false"`, null o números no habilitan un registro.
5. No tener marca `superseded_by_ingestion` en el chunk; tampoco se permite
   una clave de documento o fragmento con prefijo `rag-v2-smoke:`.
6. Vector no nulo y modelo coincidente.

La vigencia legacy `vigente` nunca sustituye la aprobación explícita.
Los fragmentos de la etapa 4 y los de prueba siguen excluidos. Esta etapa no
implementa cambios de estado ni una herramienta de revisión. La futura revisión
debe actualizar coherentemente las columnas y los metadatos; cambiar únicamente
`validity_status` no basta. Las referencias originales y reglas de modificación
se devuelven intactas en metadata, no se reinterpretan por similitud.

Estos filtros son de calidad documental; no sustituyen permisos de usuario,
RLS o controles de autorización que necesite una aplicación futura con usuarios.

## Conexiones, errores y secretos

Solo usa `RAG_V2_DATABASE_URL`. La conexión exige TLS (`require` si no se
especifica, o conserva `verify-ca`/`verify-full`) y tiene timeout de conexión
de 10s y de sentencia de 15s. Se aplica `SET TRANSACTION READ ONLY`
explícitamente, incluso cuando el pooler ignora opciones de inicio de sesión.
Los ajustes son locales a la transacción y no modifican datos ni esquema.

Vectores de dimensión incorrecta, no finitos o nulos y opciones inválidas fallan
antes de conectar. Una búsqueda válida sin coincidencias devuelve `[]`.
Errores de conexión, permisos, SQL o conversión producen `RetrievalUnavailable`
con mensaje genérico, sin imprimir consultas, credenciales ni contenido. No se
disfrazan errores operativos como resultados vacíos. No hay logging de consultas
del usuario, vectores o textos en este componente.

## Pruebas y diferencia entre simulación e integración

Suite gratuita habitual (las integraciones remotas se omiten por defecto):

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Pruebas reales, opt-in, exclusivamente de lectura:

```powershell
$env:RAG_V2_TEST_READONLY_DB='1'
.\.venv\Scripts\python.exe -m pytest tests/rag_v2/test_vector_retrieval_postgres_readonly.py -q
Remove-Item Env:RAG_V2_TEST_READONLY_DB
```

La variable se configura solo para ese proceso/sesión, sin editar `.env`.
No requiere `OPENAI_API_KEY` ni hace llamadas de embeddings.

- Unitarias: validación de vectores y parámetros, delegación del servicio,
  mapeo de metadatos, parámetros SQL, contrato de solo lectura y errores
  sanitizados. Cursores simulados; no prueban el motor de PostgreSQL.
- Integración PostgreSQL: reutiliza el mismo SQL de producción, sustituyendo
  únicamente las dos tablas de entrada por CTEs con datos virtuales enviados
  como JSON parametrizado. PostgreSQL y pgvector reales calculan distancias,
  ranking, umbrales, top_k, metadatos, vacío y los filtros de exclusión.
  Las filas virtuales existen durante el SELECT; no se insertan ni requieren
  rollback de datos, tablas temporales, DDL o DML.
- Compatibilidad real: inspecciona tipo e índice, ejecuta EXPLAIN del SQL sobre
  las tablas reales y ejecuta el adaptador completo contra ellas. Con las tablas
  vacías prueba ejecución y resultado vacío, no recuperación de filas persistidas.

No se prueba todavía el recorrido pregunta -> embedding OpenAI -> búsqueda,
recuperación de embeddings realmente ingeridos, rendimiento del índice poblado
ni precisión jurídica del ranking. Tampoco se ha ejecutado la prueba pagada de
3 chunks de la etapa anterior.

## Antes de LangGraph

Presentar y aprobar esta etapa; contar con créditos/autorización para la prueba
controlada ya preparada; completar revisión jurídica con el contrato de
habilitación; construir un conjunto de evaluación municipal para calibrar
umbrales y recall. Luego un nodo puede recibir el vector y llamar al
`VectorRetriever` inyectado, manejando por separado resultados vacíos y errores.
También habrá que definir el estado del grafo, rutas de abstención y evaluación
sin activar v2 públicamente hasta validar el flujo completo.
