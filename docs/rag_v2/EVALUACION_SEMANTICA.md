# Validación semántica controlada previa a LangGraph

**Antecedente técnico histórico.** Las fichas sintéticas descritas aquí no
forman parte del corpus jurídico disponible. Su ejecución pagada está retirada;
las pruebas documentales actuales usan únicamente comercio ambulatorio.
El alcance de las tres áreas se define en [ALCANCE_Y_CORPUS.md](ALCANCE_Y_CORPUS.md).

Actualización posterior confirmada por el usuario: la evaluación real pasó con
Hit@1 positivo=1.0, MRR positivo=1.0 y abstención del negativo a umbral 0.35.
Los tres smoke tests continúan excluidos. El resto de esta página conserva el
registro histórico de preparación y pruebas de esa entrega; sus notas de
ejecución pendiente quedaron resueltas por esa confirmación. La orquestación
posterior se documenta en [README_ETAPA6.md](README_ETAPA6.md).

## Estado y alcance

El usuario confirmó que la prueba real de etapa 4 generó 3 vectores OpenAI,
verificó persistencia, lectura, relaciones e idempotencia. En esta etapa se
auditó Supabase mediante SELECT: 3 registros de prueba, 3 en cuarentena, 3
vectores de 1536 dimensiones y 0 elegibles para recuperación ordinaria.
Esa auditoría no vuelve a ejecutar la ingesta ni OpenAI.

Se prepara una evaluación nueva; **no se ha ejecutado con embeddings pagados**.
El motor continúa en `RAG_ENGINE=legacy` y no se implementa LangGraph.

## Corpus y consultas fijados antes de observar resultados

El corpus consta de cuatro fichas ficticias identificadas como FICHA-EVAL-01
a FICHA-EVAL-04: apertura de una bodega, renovación de comercio ambulatorio,
consulta de tasas del TUPA y compatibilidad de uso para un restaurante.
No afirman requisitos, plazos o importes legales reales; son material técnico
de evaluación y no deben presentarse como orientación normativa a ciudadanos.

| ID | Consulta | Primera ficha esperada |
|---|---|---|
| Q1 | Quiero abrir una bodega en un local. ¿Qué trámite de funcionamiento consulto? | Apertura/licencia |
| Q2 | Mi permiso para vender en la vía pública está por vencer. ¿Cómo continúo autorizado? | Renovación |
| Q3 | ¿Dónde consulto cuánto cuesta un trámite municipal y cómo pagarlo? | TUPA/tasas |
| Q4 | ¿Cómo verifico si puedo instalar un restaurante en la dirección de un local? | Compatibilidad de uso |
| Q5 | ¿Cómo reemplazo la memoria RAM de mi computadora? | Ninguna: abstención |

El código conserva una versión ASCII equivalente de esas consultas para que
el conteo no dependa de la consola Windows. Las expectativas se fijan antes de
la ejecución; no se ajustan umbrales después para presentar un pase artificial.

## Aislamiento y reutilización

`evaluation.postgres.VirtualVectorStore` convierte fichas y vectores en CTEs
parametrizadas con `jsonb_to_recordset`; se ejecuta exclusivamente SELECT.
Se reutilizan el SQL y **todos los predicados jurídicos** del recuperador de
producción, sustituyendo solo las dos tablas de entrada por filas virtuales.
Los estados `active/approved` son propiedades de esas fichas sintéticas durante
el SELECT, no actualizaciones ni aprobación de documentos reales pendientes.

La misma consulta virtual ya utilizada en las integraciones de etapa 5 se
centralizó en este módulo para evitar duplicar filtros o SQL. El store ordinario,
la ingesta y sus controles no cambian. No hay opción para desactivar filtros
del recuperador normal ni rutas nuevas en FastAPI.

En cada pregunta, se consulta también el store ordinario: la evaluación falla
si devuelve una ficha virtual o un registro `rag-v2-smoke:`. Antes de gastar,
se exige que los 3 registros remotos sigan íntegros y en cuarentena. No se
escriben informes en Supabase ni se usan `query_logs` o `evaluations`.

## Presupuesto y comandos

Previsualización completamente local:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_semantics --dry-run
```

Auditoría de solo lectura, sin OpenAI:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_semantics --audit-only
```

Comando histórico, actualmente bloqueado por el script; no usar como plan vigente:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_semantics --execute --min-similarity 0.35
```

La ejecución real envía 4 textos de fichas y 5 consultas: **9 entradas de
embedding en una sola solicitud**, sin reintentos automáticos. Se contabilizan
también las fichas contra el límite de 10. Modelo: `text-embedding-3-small`;
dimensiones: 1536. Los vectores se reutilizan para todas las comparaciones.
No se vuelven a generar embeddings para top_k, umbrales, vacío o aislamiento.

Estimación actual: unos 408 tokens. Cota conservadora: 1222 tokens (bytes UTF-8
de las entradas ASCII). No es el consumo facturado observado. El plan rechaza
más de 10 entradas o más de 6000 bytes antes de llamar OpenAI. No descarga un
tokenizer durante la previsualización y no modifica el presupuesto de otros
scripts. Cada repetición autorizada de `--execute` puede generar otro cargo.

Se requieren las variables existentes `OPENAI_API_KEY`, `RAG_V2_DATABASE_URL`
y `RAG_ENGINE=legacy`. No se modifican `.env` ni se imprimen credenciales.
La conexión de lectura reutiliza TLS y transacciones de solo lectura del
recuperador. El tracing de embeddings está desactivado.

## Verificaciones y lectura del informe

El script emite un informe JSON sin vectores, secretos ni contenido remoto:

- Ranking completo de las 4 fichas con sus similitudes y referencias sintéticas.
- Consistencia de top_k=1, top_k=2 y top_k=4; umbral inclusivo sobre coseno.
- Integridad de texto, título, sección/artículo de evaluación y trazabilidad.
- Ausencia técnica de resultados al consultar un corpus virtual vacío.
- Ausencia semántica esperada para Q5 a umbral 0.35, reportada por separado:
  no se fuerza a pasar subiendo el umbral o vaciando el corpus.
- Ausencia de contaminación del recuperador ordinario.
- Hit@1 y MRR sobre los cuatro positivos, abstención del negativo y resultado
  por consulta después del umbral.

`technical_pass=true` solo significa que los controles técnicos pasaron.
`semantic_pass=true` exige los cuatro primeros resultados esperados después
del umbral y la abstención del negativo. Una mala calidad semántica produce
código de salida 2 y conserva el informe; un error técnico produce salida 1
con detalles sensibles omitidos. Una ejecución satisfactoria produce salida 0.
El modo dry-run produce salida 0 sin afirmar que la evaluación real pasó.

## Pruebas sin costo

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Integraciones gratuitas en PostgreSQL con vectores deterministas:

```powershell
$env:RAG_V2_TEST_READONLY_DB='1'
.\.venv\Scripts\python.exe -m pytest tests/rag_v2/test_vector_retrieval_postgres_readonly.py tests/rag_v2/test_semantic_evaluation.py -q
Remove-Item Env:RAG_V2_TEST_READONLY_DB
```

Los tests no llaman OpenAI, aunque existan claves. Los unitarios simulan
ranking, resultados negativos, errores, aislamiento, presupuesto y auditoría.
La integración nueva ejecuta el flujo completo en pgvector con vectores
ortogonales deterministas y la auditoría de los tres registros persistidos.
Pasar con esos vectores demuestra consistencia técnica, no calidad semántica
de OpenAI. Las pruebas de etapa 5 continúan validando los filtros jurídicos.

Resultados ejecutados en esta entrega:

- Suite completa: **240 aprobadas, 4 omitidas** (integraciones remotas opt-in).
- Comando opt-in de los dos módulos: **18 aprobadas**, de las cuales 4 son
  integraciones reales de PostgreSQL y 14 son unitarias sin red.
- `pip check`: sin incompatibilidades.
- Auditoría remota final: 3 muestras, 3 excluidas, 3 vectores válidos y 0
  elegibles para recuperación ordinaria.
- Evaluación semántica OpenAI nueva: **no ejecutada**, pendiente de autorización.
  No hay similitudes o métricas semánticas reales nuevas que reportar todavía.

## Limitaciones y decisión sobre LangGraph

El corpus tiene solo cuatro fichas diferenciadas y cercanas lexicalmente a las
consultas, un único negativo y expectativas elaboradas manualmente. No mide
calidad jurídica, cobertura de licencias reales, confusiones normativas, recall
del índice HNSW poblado, latencia o rendimiento productivo. Las CTEs realizan
búsqueda exacta sobre un corpus pequeño; no prueban el recall aproximado.

Aunque el modelo pase, es una señal preliminar. Se necesita posteriormente un
corpus revisado y una evaluación municipal representativa con más negativos,
consultas ambiguas y casos fuera de dominio. Similaridad no equivale a vigencia
ni certeza jurídica, y no se debe relajar el filtro para obtener más resultados.

Las interfaces están preparadas para conectar nodos de LangGraph. Falta ejecutar
y revisar esta evaluación semántica real con autorización; no se declara cerrado
ese requisito ni se empieza LangGraph en esta entrega. No se condiciona el pase
técnico a inventar o anticipar resultados semánticos.
