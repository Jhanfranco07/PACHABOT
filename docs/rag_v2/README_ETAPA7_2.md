# Etapa 7.2 Consumidor seguro del manifiesto y planificación de ingesta

## Resultado y límites

Se implementó un consumidor local con integridad de manifiesto, revisión humana
y autorización de ingesta como controles separados. No existe ejecución remota
en la CLI de esta etapa. No se generaron embeddings ni escrituras PostgreSQL.

El manifiesto soportado es el de etapa 7.1:

```text
data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d/
manifest_id: 8b3c5c746c0add0d2782b6bdb0d98e4c0bc39c4f6ad5a74c7ce842b33e4c7b73
```

Tiene 175 candidatos, 70 técnicamente válidos y ninguna aprobación jurídica.
Se conserva ese paquete sin cambios; las decisiones se leen de archivos
separados. El único corpus disponible sigue siendo comercio ambulatorio.
El alcance general conserva licencias de funcionamiento, comercio ambulatorio
y anuncios publicitarios sin prioridad funcional. `RAG_ENGINE=legacy` permanece.

## Componentes creados o modificados

- `app/rag_v2/ingestion/manifest_consumer.py`: contratos estrictos, lectura,
  selección, presupuesto, plan inmutable y adaptación al pipeline existente.
- `scripts/plan_rag_v2_ingestion.py`: dry-run y plantillas pendientes locales;
  no acepta `--execute` ni construye clientes OpenAI/PostgreSQL.
- `tests/rag_v2/test_manifest_consumer.py`: 40 pruebas nuevas.
- `app/rag_v2/repositories/postgres.py`: nuevo `save_selected`, reutilizando
  los upserts existentes sin la operación que invalida fragmentos ausentes.
  `save` conserva su comportamiento previo.

No hay dependencias nuevas, cambios de esquema o modificaciones de servicios
legacy, documentos jurídicos, simulador, Telegram o endpoints.

## Cuatro estados diferentes

| Estado | Procedencia | Consecuencia |
|---|---|---|
| Técnicamente válido | Clasificación del manifiesto verificado | Puede ser presentado a revisión, no vectorizado automáticamente |
| Jurídicamente aprobado | Decisión humana `approved` ligada a documento, chunk, hash y versión | Permite considerarlo para una autorización de ingesta; no la concede |
| Autorizado para ingesta | Otro documento con decisión `authorized`, operaciones, límites y selección explícita | Permite preparar un lote; este comando no lo ejecuta |
| Habilitado para recuperación ordinaria | Proceso posterior, fuera de esta etapa | Nunca se deriva de los tres estados anteriores |

El manifiesto inmutable mantiene su `legal_status=pending_review`. El estado
jurídico efectivo de un plan se obtiene únicamente de decisiones explícitas
del ledger externo, sin editar ni aprobar automáticamente el manifiesto.

El payload preparado conserva el registro humano en metadata y puede indicar
`legal_review_status=approved` porque esa es la decisión documentada, no porque
se haya autorizado un gasto. Aun así fuerza `excluded=true`,
`exclude_from_retrieval=true`, `requires_review=true` y
`validity_status=pending_review`; no presume vigencia activa. El documento
PostgreSQL nuevo también permanecería pendiente. El campo histórico
`ready_for_embedding=false` del candidato no se modifica: el plan autorizado
se representa por separado, sin reinterpretar esa bandera como un permiso.

## Integridad y selección que fallan de forma segura

El consumidor reutiliza `verify_bundle` y `verify_ledger` de etapa 7.1:

1. Verifica los cinco artefactos, checksums, identidad del manifiesto, fuentes,
   offsets, referencias, relaciones y reproducción de la política soportada.
   Incluye la comparación con los 45 archivos protegidos.
2. Fija explícitamente el manifiesto soportado. No acepta silenciosamente una
   nueva versión de fuentes o de política.
3. Captura hashes de los artefactos y ledger antes/después de leerlos para
   rechazar una lectura inconsistente. La autorización también se comprueba
   antes/después de su lectura.
4. Rechaza claves JSON duplicadas, NaN/Infinity, campos desconocidos, registros
   incompletos y tipos coercionados (por ejemplo, enteros en lugar de booleanos).
5. Rechaza IDs duplicados o inexistentes, documento equivocado y hash distinto.
   No hay wildcard ni selección implícita de los 70 candidatos.
6. Exige una decisión humana `approved` para cada ID seleccionado. Una revisión
   `pending`, ausente o rechazada no se sustituye por una autorización de gasto.
7. Rechaza bloqueados, históricos, derivados y rechazados. Una decisión humana
   no puede cambiar su categoría técnica en esta versión.
8. Exige autorización separada ligada al SHA-256 exacto del ledger. Una edición
   del ledger invalida esa autorización, aunque solo cambie su formato.
9. Rechaza autorización anterior a la revisión, permisos de operación ausentes,
   otro modelo/dimensiones, selección vacía y límites excedidos.

Los hashes deben expresarse en hexadecimal minúsculo. La referencia canónica
de contenido incluye encabezados; el cuerpo también está vinculado por los
spans y hashes del manifiesto. No se resegmentan ni completan textos al consumirlos.

## Contratos de entrada

### Ledger humano JSONL

Cada línea debe contener los campos reales del template de etapa 7.1:

```text
manifest_id, document_id, chunk_id, content_sha256,
decision, reviewer, reviewed_at, rationale, evidence
```

`decision` admite pending/approved/rejected. Para una decisión distinta de
pending se requieren persona revisora, fecha ISO con zona horaria, fundamento
y referencias de evidencia no vacías. Cada ID aparece una sola vez. El ledger
puede incluir solo los fragmentos revisados; la ausencia de un ID no lo aprueba.

### Autorización de ingesta JSON

Es un contrato nuevo, separado del ledger:

| Campo | Regla |
|---|---|
| `schema_version` | `1.0` |
| `manifest_id` | Identidad exacta del manifiesto soportado |
| `review_ledger_sha256` | SHA-256 de los bytes del ledger final |
| `authorization_id` | Identificador humano no vacío al autorizar |
| `decision` | pending o authorized |
| `authorized_by`, `authorized_at`, `rationale` | Obligatorios al autorizar; fecha con zona horaria, posterior o igual a la revisión |
| `operations.generate_embeddings` | Debe autorizarse explícitamente para preparar el lote completo |
| `operations.store_postgres` | Debe autorizarse explícitamente, por separado del anterior |
| `operations.enable_ordinary_retrieval` | Obligatoriamente false |
| `operations.preserve_quarantine` | Obligatoriamente true |
| `embedding_model`, `dimensions` | text-embedding-3-small y 1536 |
| `max_chunks` | Entero entre 1 y 3 para el primer lote controlado |
| `max_input_tokens` | Entero entre 1 y 1536; se comprueba con tiktoken |
| `max_cost_usd` | Cadena decimal no negativa; cota de presupuesto de referencia |
| `selected` | Lista explícita de document_id, chunk_id y content_sha256, sin duplicados |

Para presupuestar se conserva la referencia documentada de USD 0.02 por millón
de tokens, consultada el 2 de noviembre de 2026 en la
[ficha oficial del modelo](https://developers.openai.com/api/docs/models/text-embedding-3-small).
No es una cotización en vivo. Antes de cualquier ejecución futura deben
comprobarse precio vigente y presupuesto; esta etapa solo prepara un plan.

El límite inicial de 3 chunks impide que un archivo de autorización transforme
accidentalmente esta prueba en una ingesta de 70 o 175 registros. No trunca
selecciones automáticamente: las rechaza. Los 1536 tokens son la suma de
entrada permitida para el lote; no deben confundirse con las 1536 dimensiones.

## Integración con el pipeline existente

`PreparedBatch` es un snapshot inmutable: IDs, contenido y configuración quedan
serializados. `as_sources()` produce copias nuevas de `Source` y LangChain
`Document`, compatibles con `ingestion.pipeline.ingest`; modificar esas copias
no cambia el plan. La integración `ingest_manifest_batch` vuelve a verificar
manifiesto, ledger y autorización antes de construir el lote.

Ese límite de integración se probó únicamente con proveedores simulados. La
CLI no lo invoca ni ofrece una ruta para ejecución real en esta entrega.

Se utiliza el namespace:

```text
rag-v2-manifest72:<manifest_id>:<source_key o chunk_id original>
```

Evita colisiones con legacy, smoke tests y versiones anteriores. El mismo
fragmento de la misma versión conserva su clave de almacenamiento aunque
aparezca en autorizaciones posteriores; se prevén upserts, no nuevas filas
duplicadas por cada lote. La idempotencia real requiere aún validación remota.

`save_selected` actualiza solo documentos seleccionados y los chunks listados;
no ejecuta el UPDATE de `superseded_by_ingestion` sobre IDs ausentes. El método
anterior `save` mantiene esa lógica para sus consumidores previos. No hay
borrados, migraciones, tablas nuevas o operaciones sobre el índice TF-IDF.

Los IDs de documento del manifiesto siguen siendo locales, no UUID consultados
de PostgreSQL. El repositorio resolvería su FK mediante el ID retornado al
upsert del documento. Los IDs locales quedan conservados como referencias.

Los vecinos no se seleccionan implícitamente: se conservan enlaces del
manifiesto y se indica qué vecinos faltan en el lote. Solo se traducen a claves
de almacenamiento los vecinos autorizados en la misma selección. Un lote
parcial no constituye un artículo completo ni habilita respuestas jurídicas.

## Comandos disponibles y dry-run ejecutado

Las únicas plantillas creadas son pendientes:

```text
data/rag_v2_candidates/etapa7_2/
  reviews.pending.jsonl       # 175 decisiones pending, sin aprobaciones
  authorization.pending.json # permisos false, sin actor y selected=[]
```

Se exportan con creación exclusiva o comparación del contenido existente;
el comando se niega a sobrescribir cambios humanos.

```powershell
# Crear únicamente plantillas pendientes locales
.\.venv\Scripts\python.exe -m scripts.plan_rag_v2_ingestion --write-templates

# Inspeccionar la situación real, sin autorización ni llamadas remotas
.\.venv\Scripts\python.exe -m scripts.plan_rag_v2_ingestion --dry-run

# Inspeccionar las plantillas pendientes explícitas
.\.venv\Scripts\python.exe -m scripts.plan_rag_v2_ingestion --dry-run --reviews data/rag_v2_candidates/etapa7_2/reviews.pending.jsonl --authorization data/rag_v2_candidates/etapa7_2/authorization.pending.json
```

Resultado real del dry-run:

| Dato | Resultado |
|---|---:|
| Documentos / candidatos verificados | 3 / 175 |
| Técnicamente válidos | 70 |
| Decisiones humanas pendientes / aprobadas | 175 / 0 |
| IDs y hashes seleccionados para ingesta | Ninguno |
| Tokens y costo estimado del lote | 0 / USD 0 |
| Solicitudes de embeddings previstas | 0 |
| Upserts de documentos / chunks previstos | 0 / 0 |
| Cambios de esquema, borrados u operaciones reales | 0 |
| Recuperación ordinaria habilitada | No |

El retorno 2 es el bloqueo esperado por ausencia de revisión aprobada o
autorización. Retorno 1 indica entradas inválidas o inconsistentes; retorno 0
indica un plan válido o plantillas exportadas, **nunca ejecución de ingesta**.
Un plan válido informa IDs, hashes, origen, tokens, costo de referencia,
vecinos no seleccionados y los upserts previstos.

Después de una revisión y autorización humanas reales, el comando seguiría
siendo exclusivamente un dry-run, por ejemplo:

```powershell
.\.venv\Scripts\python.exe -m scripts.plan_rag_v2_ingestion --dry-run --reviews data/rag_v2_candidates/etapa7_2/reviews.human.jsonl --authorization data/rag_v2_candidates/etapa7_2/authorization.human.json
```

Esos archivos humanos no se fabricaron ni completaron en esta entrega. No
existe `--execute`: el parser lo rechaza antes de cualquier operación.

## Procedimiento humano y pendientes antes de una ingesta real

1. Conservar el paquete 7.1 inmutable y revisar fuentes/evidencia de cada ID
   técnicamente válido. Resolver externamente los casos bloqueados en una
   nueva versión técnica; no saltar sus controles editando el manifiesto.
2. Copiar sin sobrescribir la plantilla a un ledger humano, o escribir solo
   las decisiones revisadas, con responsable, fecha, fundamento y evidencia.
3. Cerrar la versión del ledger y calcular su hash exacto en minúsculas:

   ```powershell
   (Get-FileHash -LiteralPath data/rag_v2_candidates/etapa7_2/reviews.human.jsonl -Algorithm SHA256).Hash.ToLowerInvariant()
   ```

4. Una persona autorizada prepara un archivo separado, con operaciones,
   presupuesto y hasta tres ternas de ID de documento/chunk/hash. No concede
   permisos de recuperación y no selecciona automáticamente todos los revisados.
5. Ejecutar y revisar el dry-run; si cambia el contenido, versión o ledger,
   repetir la autorización correspondiente.
6. Antes de ejecutar remotamente: validar autoridad de revisores, revocaciones,
   precio vigente, política de reintentos, impacto sobre el namespace y estado
   existente en PostgreSQL, y obtener consentimiento explícito de ejecución.
7. Incorporar una entrada de ejecución controlada en una etapa posterior. Las
   aprobaciones documentales, la ingesta y la activación para recuperación
   seguirán siendo decisiones distintas. La última no está implementada aquí.

### Límites de seguridad y evidencia

Los archivos son contratos locales de un operador de confianza. Se verifica
su integridad, completitud y vínculo con el contenido; **no se prueba mediante
un string que la persona sea quien dice ser o tenga autoridad jurídica**.
No hay autenticación de revisores, firmas digitales, registro central de
autorizaciones o revocación. Esas garantías son pendientes para ejecución real
o exposición de esta funcionalidad a usuarios no confiables.

La estimación no es un techo facturado del proveedor ni incluye reintentos
ocultos de un cliente inyectado. Los futuros proveedores deberán limitar esos
reintentos y mantener controles de costo antes de la llamada. Un fallo de
persistencia después de embeddings puede generar gasto sin ingesta exitosa.

No se consultó el estado remoto actual ni se probó SQL real de `save_selected`.
Las pruebas de esa operación usan un cursor simulado. El manifiesto requiere
sus artefactos y la línea base local original de 45 archivos; no debe regenerarse
silenciosamente la línea base tras cambios. Los logs de la CLI muestran conteos,
IDs, hashes y códigos; no nombres de revisores, contenido de decisiones o secretos.

## Pruebas y regresiones

```powershell
.\.venv\Scripts\python.exe -m pytest tests/rag_v2/test_manifest_consumer.py -q
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Resultados ejecutados:

- **375 aprobadas, 4 omitidas y 1 advertencia** conocida de LangGraph en la suite.
- Incluye 40 pruebas nuevas del consumidor, autorización y repositorio selectivo.
- `pip check`: sin incompatibilidades.
- **45 archivos protegidos sin cambios**, manifiesto 7.1 verificado y 0
  aprobaciones jurídicas añadidas al paquete.
- Regresiones legacy incluidas; servicios, canales, simulador y endpoints sin
  modificaciones. No hubo commits, push, despliegues ni escrituras remotas.

Los recorridos positivos usan revisores y autorizaciones explícitamente
ficticios en archivos temporales de pytest, embeddings simulados y repositorio
simulado. Demuestran que la selección autorizada se convierte al contrato del
pipeline sin ampliar IDs ni activar recuperación; no constituyen aprobaciones
reales. Los casos negativos cubren hashes alterados, documento cambiado por
simulación, versiones, registros incompletos, IDs inexistentes, duplicados,
revisión ausente/pendiente, categorías excluidas y activación automática.
