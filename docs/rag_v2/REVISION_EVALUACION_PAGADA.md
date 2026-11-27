# Revisión previa de evaluación experimental pagada

Revisión del 27 de noviembre de 2026, rama `feature/rag-v2-langgraph`.
Este documento técnico sustituye el comando experimental histórico de 7.4.
No cambia su documentación jurídica, fuentes, candidatos ni manifiesto.

**Resultado: controles locales preparados, pero preflight remoto incompleto.**
Los GET gratuitos de metadatos de modelo funcionaron. La conexión PostgreSQL
falló con `OperationalError`, sin SQLSTATE disponible; no se confirmó el SELECT
real de pgvector. No se ejecutaron embeddings ni generación. La ruta pagada
ahora exige ese preflight satisfactorio antes de crear clientes de generación.

## Inspección y cambios técnicos

Se inspeccionaron `scripts/evaluate_rag_v2_real.py`, `real_corpus.py`,
`OpenAIEmbeddings`, el adaptador GPT, LangGraph, el conector TLS/solo lectura,
el SELECT experimental y los filtros ordinarios.

El comando anterior comparaba una estimación agregada con US$0,10, sin
reservar costes antes de cada solicitud. Además fijaba un modelo deprecado.
Se modificaron únicamente el script experimental y `real_corpus.py`; se
añadieron `app/rag_v2/evaluation/budget.py` y
`tests/rag_v2/test_evaluation_budget.py`. Los componentes ordinarios y jurídicos
permanecen intactos.

## Modelo y disponibilidad

Modelo recomendado y fijado: **`gpt-5.4-mini-2026-03-17`**, sin fallback a alias.
Su [ficha oficial](https://developers.openai.com/api/docs/models/gpt-5.4-mini)
lo publica con Chat Completions, salida estructurada y `reasoning_effort=none`.
La ficha de [GPT-4.1 mini](https://developers.openai.com/api/docs/models/gpt-4.1-mini)
marca deprecado el modelo anterior. Se fija el snapshot para reproducibilidad,
`reasoning_effort=none` y `service_tier=default` exclusivamente en este
generador experimental, sin alterar el generador ordinario.

Consultas gratuitas a la cuenta configurada:

| Consulta | Resultado |
|---|---|
| GET metadatos `text-embedding-3-small` | Disponible; ID exacto confirmado |
| GET metadatos `gpt-5.4-mini-2026-03-17` | Disponible; ID exacto confirmado |
| Conexión PostgreSQL de solo lectura | Falló: `OperationalError` |
| SELECT pgvector real con CTE experimental | No validado por el fallo de conexión |

Disponibilidad de metadatos no certifica cuota, saldo ni éxito de una llamada
de generación. La compatibilidad del payload se verificó con documentación y
transporte HTTP simulado del SDK instalado, sin invocar generación real.
No se imprimieron credenciales, hosts ni mensajes de error con datos de conexión.

## Número de llamadas y presupuesto

Se conserva el mismo corpus: 192 candidatos, 95 en el pool experimental,
18 preguntas; once admiten generación y siete se abstienen antes de gastar.

| Operación | Máximo |
|---|---:|
| Embeddings del pool, lotes de 64 y 31 | 2 solicitudes / 95 textos |
| Embedding de consultas concluyentes | 11 solicitudes / 11 textos |
| Total embeddings | **13 solicitudes / 106 textos** |
| LLM extractivo | **11 solicitudes**, hasta 300 tokens de salida cada una |
| Total solicitudes pagadas | **24** |
| Reintentos automáticos | **0** |

El número real puede ser menor por falta de contexto, abstención o error. Un
error de transporte detiene la ejecución experimental sin reintento y sin
continuar gastando. La precomprobación añade dos GET gratuitos y dos SELECT
de solo lectura; la evaluación puede efectuar hasta once SELECT adicionales.
Los SET de sesión/transacción no modifican tablas ni esquema.

Tarifas verificadas en las fichas oficiales del
[LLM](https://developers.openai.com/api/docs/models/gpt-5.4-mini) y
[embeddings](https://developers.openai.com/api/docs/models/text-embedding-3-small):
US$0,75/M de entrada GPT, US$4,50/M de salida y US$0,02/M de embeddings.
Se presupuestan tokens de entrada por bytes UTF-8 y un margen de mensajes;
no se descuenta caché ni se presupone una tarifa promocional.

| Concepto | Cota de tokens | Cota de coste USD |
|---|---:|---:|
| Embeddings | 77765 | 0,0015553 |
| Entrada GPT | 109694 | 0,0822705 |
| Salida GPT | 3300 | 0,01485 |
| **Total conservador** | | **0,0986758** |
| **Límite aplicativo por ejecución** | | **0,10** |

### Límite efectivo

`RunBudget` comparte un contador entre los recursos HTTP de LangChain y GPT.
Antes de **cada** `.create`, reserva la entrada completa y salida máxima a
tarifa fijada. Rechaza la solicitud antes de llamar al transporte si excede
el saldo, número de llamadas o cuotas de tokens agregadas. Las reservas son
acumulativas, protegidas por lock y no se devuelven tras errores/timeouts,
porque un intento incierto puede haber sido facturado.

Se bloquean modelos distintos, salida superior a 300, streams, herramientas,
parámetros no revisados y uso asíncrono fuera del contador. Se fuerza la tarifa
de servicio estándar. Se verifica el modelo devuelto y el uso reportado por el
proveedor; si falta o supera la reserva, la ejecución se detiene.
El informe diferencia coste del uso reportado y cota reservada, para no
interpretar un timeout como coste cero.

Es un **límite aplicativo efectivo por invocación a las tarifas verificadas**;
no configura un tope de facturación de la cuenta OpenAI. Otros procesos o
nuevas ejecuciones tienen gastos separados. Una modificación de tarifas o
comportamiento del proveedor requiere revisar el plan antes de ejecutar.
No incluye costes de infraestructura PostgreSQL.

## Aislamiento y ausencia de escrituras

- No se modifica `PostgresVectorStore`, `ELIGIBILITY_SQL` ni el grafo ordinario.
- Los candidatos siguen `pending_review`, `excluded=true`, `requires_review=true`.
  El mismo material es rechazado por el flujo ordinario en las pruebas.
- La evaluación acepta exclusivamente el catálogo canónico de la versión,
  mantiene padres completos y verifica citas literales; no crea aprobaciones.
- Los vectores experimentales viajan como parámetros de un CTE SELECT;
  no se insertan en `rag_v2`, legacy ni tablas temporales.
- El conector exige TLS y transacción de solo lectura. El preflight comprueba
  `transaction_read_only=on`, dimensiones 1536 y la consulta CTE con un vector
  de prueba gratuito. No hay DML, DDL ni migraciones.
- `RAG_ENGINE=legacy` sigue siendo condición previa. No se editan endpoints,
  Telegram, simulador, índice TF-IDF ni archivos protegidos.

La garantía de SQL real queda condicionada a resolver el fallo de conexión y
pasar el preflight. Las comprobaciones de sintaxis/contrato y aislamiento local
no se presentan como ejecución satisfactoria del servidor remoto.

## Plan nuevo y comandos

El corpus mantiene el manifiesto
`e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a`.
El plan técnico nuevo fija modelo, límite de salida, tarifas y controles:

```text
data/rag_v2_candidates/etapa7_4/evaluation/v1-9f6dd712cd415162/
  evaluation_plan.json
  evaluation_cases.jsonl
  offline_report.json
  checksums.json
```

Plan completo:
`9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844`.
Las versiones anteriores se conservan sin sobrescribir. El comando pagado
exige ahora **ID del manifiesto y del plan**, además del reconocimiento del
material no validado. Si cualquiera cambia, rechaza antes de gastar.

Comprobación gratuita a repetir después de revisar conectividad/configuración
de PostgreSQL, sin mostrar ni cambiar credenciales automáticamente:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real `
  --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 `
  --preflight-only
```

Comando definitivo preparado, **no ejecutado**; requiere preflight satisfactorio
y autorización explícita posterior para el gasto:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real `
  --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 `
  --execute-experimental --acknowledge-unvalidated `
  --manifest-id e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a `
  --plan-id 9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844 `
  --chat-model gpt-5.4-mini-2026-03-17 --max-cost-usd 0.10
```

## Validaciones y riesgos restantes

Las 21 pruebas nuevas cubren rechazo previo al transporte, límite acumulado,
agotamiento de llamadas/tokens, errores sin devolución de reserva, ausencia
de reintentos ante HTTP 500, modelo/salida/servicio, uso faltante o excesivo y
preflight sin endpoints pagados. Con el SDK y LangChain reales sobre
`httpx.MockTransport` se comprobaron lotes 64/31, once consultas y once GPT:
24 solicitudes simuladas y bloqueo de una adicional, todas bajo un contador.
También se probó el cableado completo de `execute_experimental` con transporte
simulado, sin afirmar calidad semántica de sus respuestas ficticias.

Control documental offline actualizado: **18/18**. El selector simulado no
mide calidad semántica de OpenAI ni reproduce truncamientos del modelo.
La salida de 300 tokens limita el coste, pero una cita/JSON demasiado larga
puede terminar truncada: el adaptador se abstiene y no reintenta para ocultarlo.
Tampoco se garantiza la calidad jurídica o actualidad normativa por esta prueba.

Resultados finales: **467 pruebas aprobadas, 4 omitidas y 1 advertencia**
conocida de LangGraph sobre `allowed_objects`. `pip check` sin incompatibilidades.
Manifiesto 7.4 reproducido, 192 candidatos jurídicamente pendientes y excluidos,
45 archivos protegidos intactos y checksums del plan nuevo correctos.
`RAG_ENGINE=legacy` y la rama requerida se confirmaron al finalizar.
No se ejecutaron llamadas pagadas, escrituras remotas, cambios jurídicos,
aprobaciones, commits, push ni despliegues.
