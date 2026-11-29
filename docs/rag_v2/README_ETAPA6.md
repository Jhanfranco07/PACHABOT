# Etapa 6: primera orquestación LangGraph de RAG v2

Alcance vigente: licencias de funcionamiento, comercio ambulatorio y anuncios
publicitarios, sin prioridad funcional entre áreas. Solo comercio ambulatorio
dispone de corpus real incorporado. Véase [ALCANCE_Y_CORPUS.md](ALCANCE_Y_CORPUS.md).

## Alcance y auditoría

El usuario confirmó la evaluación semántica real previa: Hit@1 positivo=1.0,
MRR positivo=1.0 y rechazo del negativo a umbral 0.35 sobre cuatro fichas
ficticias. Son resultados preliminares, no validación jurídica de un corpus real.
No se repiten llamadas pagadas ni consultas remotas en esta etapa.

La aplicación continúa en `RAG_ENGINE=legacy`. No se cambia FastAPI, simulador,
Telegram, TF-IDF ni el LLM anterior. El nuevo grafo se construye explícitamente
por inyección de servicios y no se importa desde el contenedor de producción.

Se reutilizan:

- `QueryEmbeddingProvider` y `create_embeddings` existentes.
- `validate_vectors`: 1536 dimensiones, valores finitos y vector no nulo.
- `VectorRetriever`, `PostgresVectorStore`, SQL y filtros jurídicos anteriores.
- `RetrievalResult` con títulos, artículos, secciones, modificaciones y metadata.

La nueva interfaz `AnswerGenerator.generate(question, context, max_output_tokens)`
desacopla el grafo del proveedor LLM. El adaptador OpenAI usa el SDK existente,
el modelo configurado en `OPENAI_MODEL`, endpoint oficial y cero reintentos.
No modifica `llm_service.py` ni utiliza su fallback conversacional.

## Dependencias

Añadidas y fijadas en requirements:

```text
langgraph==1.0.1
langgraph-checkpoint==3.0.1
langgraph-prebuilt==1.0.1
langgraph-sdk==0.2.15
```

La resolución conserva `langchain-core==0.3.86`, `langchain-openai==0.3.32`,
`openai==1.99.9` y `pydantic==2.11.7`. No se actualizan para forzar la versión
más reciente de LangGraph. Checkpoint/prebuilt/sdk son dependencias del paquete,
pero no se configuran persistencia, agentes prebuilt ni servicios de LangGraph.

## Estado y transiciones

`RAGState` es un TypedDict con pregunta original y normalizada, vector, chunks
recuperados, evidencia aceptada, contexto limitado, referencias, estado de
recuperación, respuesta, errores por código, contadores y trazas de nodos.

```mermaid
flowchart TD
    A[Validar consulta] -->|válida| B[Generar embedding]
    A -->|inválida| F[Abstenerse]
    B -->|vector válido| C[Recuperar con filtros existentes]
    B -->|error o presupuesto agotado| F
    C -->|consulta correcta| D[Evaluar evidencia y contexto]
    C -->|error o presupuesto agotado| F
    D -->|evidencia aceptada| E[LLM selecciona citas]
    D -->|vacío o evidencia rechazada| F
    E -->|citas sustentadas| G[Respuesta con referencias]
    E -->|error, insuficiencia o citas inválidas| F
```

Es un `StateGraph` compilado, acíclico, sin retries ni bucles de reparación.
Cada invocación inicia un estado limpio; no acepta evidencia, respuestas o
contadores suministrados por el llamador. Se usa límite de recursión 10.
La abstención no inventa un motivo jurídico: informa falta de evidencia
habilitada y suficiente y sugiere verificar el procedimiento municipal.

## Evidencia, referencias y control de alucinaciones

El repositorio PostgreSQL conserva íntegros sus predicados: documento y chunk
activos, aprobación explícita de ambos, modelo coincidente, flags de exclusión
y revisión respetados y rechazo de smoke tests. No se habilitan documentos.

El nodo de evaluación añade una defensa en la frontera de servicios inyectados:
rechaza metadata no aprobada, flags ambiguos o de revisión, muestras smoke,
fuentes virtuales de evaluación, scores inválidos o bajo umbral y duplicados.
No sustituye el SQL: los estados jurídicos de columnas se controlan allí.
Un recuperador alternativo inyectado debe respetar el mismo contrato de filtrado.

No se interpreta similitud como prueba de vigencia o de suficiencia semántica.
La evaluación determinista comprueba admisibilidad y tamaño del contexto; no
comprende por sí misma si los fragmentos resuelven toda la pregunta. El LLM debe
abstenerse si el contexto no responde o es ambiguo.

La primera respuesta es **extractiva**, deliberadamente limitada: el LLM devuelve
JSON con `sufficient_evidence` y hasta tres citas asociadas a IDs S1, S2, etc.
El grafo valida el esquema, exige que cada cita sea un substring literal de
su fuente y que el ID pertenezca al contexto. Si falla algo, se abstiene.
No acepta prosa libre inventada por el modelo ni referencias no recuperadas.
La respuesta final se compone con esas citas y solo las referencias utilizadas.
Cada referencia conserva UUID de documento/chunk, claves de fuente, título,
artículo, sección, número, URL, modificación y los dos objetos de metadata.

Los textos se envían al LLM como datos JSON en mensaje user; las instrucciones
de selección y seguridad son un mensaje system separado. No hay herramientas,
shell, navegación, ejecución de documentos ni acciones autónomas. El formato
JSON no vuelve confiables los textos y una cita literal no garantiza una
interpretación jurídica correcta: puede omitir una condición o ser irrelevante.

## Presupuesto, privacidad y errores

Valores por defecto y techos configurables a la baja en `GraphLimits`:

| Límite | Valor |
|---|---:|
| Pregunta | 2048 bytes UTF-8 |
| Contexto JSON documental | 8000 bytes UTF-8 |
| Resultados recuperados | top_k=4 (máximo contractual 100) |
| Umbral de similitud | 0.35 |
| Embedding | máximo 1 invocación |
| Recuperación | máximo 1 invocación |
| LLM | máximo 1 invocación |
| Salida LLM | hasta 600 completion tokens |
| Citas | máximo 3, de 20 a 2000 caracteres cada una |

Los chunks se incorporan enteros o se omiten; no se cortan condiciones jurídicas
para ajustarlos al presupuesto. Si ninguno cabe, no se llama al LLM. Los bytes
son límites del texto, no un conteo exacto de tokens ni promesa de costo. El
prompt system y la envoltura JSON añaden entrada. El límite de salida puede
incluir razonamiento según el modelo; una respuesta truncada causa abstención.
El generador no requiere un número mínimo de citas para responder: la confianza
no se deriva de acumular fragmentos.

Los presupuestos pueden establecerse en cero para desactivar una etapa. Los
contadores representan intentos lógicos, también cuando fallan. Los adaptadores
remotos del comando desactivan reintentos; los proveedores alternativos deben
hacer lo mismo si se necesita conservar el techo de solicitudes HTTP.

No hay checkpoints, caché, persistencia de conversaciones ni escritura de logs
en Supabase. `invoke` desactiva tracing de LangSmith y callbacks externos.
El estado en memoria contiene pregunta/vector/contexto y no debe registrarse
completo en una futura integración. Errores externos se convierten a códigos
sin mensajes del proveedor, secretos ni datos del documento. Una falla de
generación conserva el estado de recuperación correcto y termina en abstención.

## Pruebas y comandos

```powershell
.\.venv\Scripts\python.exe -m pytest tests/rag_v2/test_graph.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m scripts.check_rag_v2_graph --offline
```

La prueba offline ejecuta LangGraph real con embedding y store simulados y
fragmentos del corpus local de comercio ambulatorio. Conserva su revisión
pendiente: debe abstenerse y no llamar al generador. No conecta servicios
ni aprueba fuentes para forzar una respuesta. Los tests técnicos también integran los
adaptadores reales de recuperación y generación con cursor/cliente simulados,
conservando el SQL completo de producción. No hay llamada OpenAI ni escritura
remota, y las integraciones PostgreSQL existentes continúan opt-in/omitidas.

Se verifican rutas completas, errores de embedding/PostgreSQL/LLM, dimensiones,
queries inválidas, ausencia de resultados, budgets cero, límites de contexto,
metadata, citas inexistentes o inventadas, referencias, duplicados, independencia
entre invocaciones, prompt con datos no confiables y tracing desactivado.

Resultados ejecutados:

- **289 pruebas aprobadas, 4 omitidas y 1 advertencia** en la suite completa;
  incluye 49 pruebas nuevas del grafo. Las 4 omitidas requieren PostgreSQL real
  opt-in y no se volvieron a ejecutar en esta etapa.
- `pip check`: sin incompatibilidades.
- E2E offline original: `answered` con ficha ficticia (antecedente técnico).
  Tras alinear el alcance y corpus, la prueba vigente usa comercio ambulatorio
  real en revisión pendiente: espera `abstained` y llm=0, sin solicitudes remotas.
- `git diff --check` de los archivos de esta etapa: sin problemas de whitespace.
- Backend, servicios legacy, simulador y canales sin diferencias nuevas;
  `RAG_ENGINE=legacy` confirmado. Cambios locales anteriores conservados.

Comando end-to-end **remoto pendiente de autorización**, no ejecutado:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_rag_v2_graph --execute --question "Que debo consultar para renovar una autorizacion de comercio ambulatorio?"
```

Requiere las variables existentes `OPENAI_API_KEY`, `OPENAI_MODEL` y
`RAG_V2_DATABASE_URL`, además de mantener `RAG_ENGINE=legacy`. No se editan
secretos. Máximo: un embedding pagado, una búsqueda de lectura y una llamada
LLM pagada solo si hay evidencia habilitada. Si el corpus solo contiene las
muestras excluidas, el resultado esperado es abstención y **cero llamadas LLM**;
no deben habilitarse para forzar un recorrido exitoso. Un error en PostgreSQL
después del embedding puede generar cargo sin respuesta. El retorno del script
es 1 si existen errores por código; una abstención normal sin resultados es 0.

## Riesgos y pendientes

- No se ha probado este grafo con servicios remotos ni el nuevo generador con
  el modelo configurado. Compatibilidad de JSON mode, límites, negativas del
  modelo y costos reales deben verificarse con autorización. Errores abstienen.
- Las respuestas extractivas son menos naturales y pueden citar fragmentos
  incompletos o perder matices. Se requiere evaluación humana de relevancia,
  cobertura, conflictos y abstención, además de la revisión jurídica del corpus.
- El umbral 0.35 pasó una muestra semántica pequeña; no acredita calidad general
  de licencias, TUPA o casos municipales nuevos. HNSW sigue siendo aproximado.
- La dependencia emite un `LangChainPendingDeprecationWarning` sobre el valor
  futuro de `allowed_objects` del serializador al importar LangGraph. No se
  oculta: el grafo no configura ni utiliza checkpoints/caché y no carga estados
  externos, pero una futura persistencia requiere revisar ese contrato.
- El flujo es síncrono, de una consulta, sin historial conversacional ni stream.
  No se certifican concurrencia productiva, autenticación o presupuestos por usuario.

## Integración futura de simulador y Telegram

Después de validación y autorización, inyectar un único adaptador de aplicación
que llame a `RAGOrchestrator.invoke` y traduzca respuesta/referencias a los
contratos actuales de cada canal. Usar la bandera de motor en el punto de
composición; no duplicar el grafo por canal. Como el flujo es síncrono, invocarlo
desde un executor en handlers async. Renderizar citas y títulos como datos,
escapando HTML/Markdown según el canal. No exponer vector/contexto/metadata interna.

Antes de activar v2: validar con corpus revisado, tests de contrato de canales,
timeouts, presupuesto, evaluación de respuestas y abstenciones, y rollback a
legacy. No se implementa esa selección ni se habilita v2 en esta entrega.

Referencias consultadas: [LangGraph Graph API](https://docs.langchain.com/oss/python/langgraph/graph-api)
y [OpenAI Structured Outputs / JSON mode](https://developers.openai.com/api/docs/guides/structured-outputs).
