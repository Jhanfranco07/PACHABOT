# Prueba de integración controlada

Actualización: el usuario confirmó la ejecución real satisfactoria de esta
prueba (embeddings, persistencia, lectura, relaciones e idempotencia). La
auditoría posterior confirma tres registros todavía excluidos. Cualquier
repetición pagada sigue requiriendo autorización; las instrucciones siguientes
documentan el procedimiento original. La validación semántica posterior se
prepara en [EVALUACION_SEMANTICA.md](EVALUACION_SEMANTICA.md).

Preparada para comprobar OpenAI y PostgreSQL reales; no se ejecuta mediante
pytest ni durante el inicio de FastAPI. `RAG_ENGINE` debe continuar en `legacy`.
No requiere nuevas dependencias ni cambios de esquema.

## Comandos desde la raíz

Pruebas locales y previsualización, sin costo ni conexión remota:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
.\.venv\Scripts\python.exe -m scripts.check_rag_v2_embeddings --dry-run --max-chunks 3
```

**Solo después de autorización explícita**, ejecutar:

```powershell
.\.venv\Scripts\python.exe -m scripts.check_rag_v2_embeddings --execute --max-chunks 3
```

Puede elegirse `--max-chunks 1` o `2`; no se aceptan límites mayores a 3.
Sin `--execute` el comportamiento siempre es una previsualización offline.
No usar `scripts.ingest_rag_v2 --execute`: ese es el comando de ingesta completa.

## Variables y validación previa

Se usa el `.env` raíz existente, sin sobrescribirlo ni imprimir sus valores:

- `OPENAI_API_KEY`: presencia local; se valida realmente solo al llamar OpenAI.
- `RAG_V2_DATABASE_URL`: parseo local de host, base, usuario y contraseña.
- `RAG_ENGINE=legacy`: obligatorio para esta prueba.

La previsualización no autentica las credenciales ni comprueba conectividad.
La prueba real aplica `sslmode=require` si la URI no tiene sslmode; conserva
`verify-ca` o `verify-full` si se configuraron. Rechaza modos SSL más débiles.
Antes de llamar OpenAI verifica acceso de lectura a las tablas y al tipo vector.
Esto no garantiza que el rol tenga permisos de INSERT/UPDATE: un fallo posterior
de escritura puede producir un cargo de embeddings sin persistencia exitosa.

## Límite, aislamiento e integridad

1. Procesa el corpus local en memoria y selecciona como máximo 3 chunks,
   primero uno por fuente y después en orden round-robin. No modifica el pipeline
   completo ni sus límites actuales. No modifica los archivos originales.
2. Copia los metadatos y sustituye únicamente las claves de la muestra por el
   namespace `rag-v2-smoke:v1:`. Conserva las claves originales en metadata.
   Esto evita que el mecanismo de exclusión de chunks obsoletos del repositorio
   afecte a los documentos normales. Las claves son deterministas entre pruebas.
3. Rechaza muestras vacías, claves fuera del namespace, duplicados, datos no
   excluidos o más de 3000 bytes UTF-8 en total. Para el BPE del modelo, esos
   bytes son una cota conservadora del número de tokens. La estimación adicional
   de caracteres/3 es orientativa, no un conteo exacto ni consumo facturado.
4. Genera una sola tanda con `text-embedding-3-small`, 1536 dimensiones,
   `max_retries=0` y sin tokenización cliente ni descarga de tokenizer.
   La factory existente conserva sus valores por defecto para el pipeline normal.
5. Valida cantidad, dimensiones y números finitos; hace un upsert con el
   repositorio de etapa 4 y lee los registros confirmados en otra conexión.
6. Comprueba los vectores recuperados, su tolerancia float32, contenido, hash,
   modelo, JSONB, FK documento/chunk, recuentos y banderas de revisión.
7. Repite el upsert usando los mismos vectores en memoria (sin otra llamada a
   OpenAI), vuelve a leer y exige que se conserven los UUID y recuentos.

Todas las consultas y escrituras de datos apuntan exclusivamente a
`rag_v2.documents` y `rag_v2.chunks`. No se cambian índices, tablas, políticas,
endpoints ni servicios legacy. Ambas escrituras se confirman por separado para
probar persistencia real entre conexiones, no solo visibilidad dentro de una
transacción. Los SELECT de verificación leen deliberadamente la muestra
excluida, sin habilitarla para recuperación ordinaria.

## Consumo y efectos esperados

Con el corpus actual: 3 documentos / 3 chunks; aproximadamente 649 tokens,
con cota conservadora de 1984 tokens. Máximo absoluto por invocación: 3000.
La segunda escritura no agrega tokens. Repetir el comando real vuelve a llamar
a OpenAI y puede generar otro cargo; los upserts evitan nuevas filas para las
mismas claves. No se implementan reintentos automáticos en esta prueba.

Precio consultado el 28 de octubre de 2026: USD 0.02 por millón de tokens,
según la [ficha oficial del modelo](https://developers.openai.com/api/docs/models/text-embedding-3-small).
La muestra se estima en USD 0.000013; su cota conservadora equivale a USD 0.000040.
El límite de 3000 tokens equivale a USD 0.000060, sin incluir posibles costos
del servicio PostgreSQL. La factura real y las tarifas de la cuenta prevalecen.

## Riesgos y estado pendiente

- Se envía a OpenAI el texto de la muestra. No se imprime contenido, claves,
  vectores ni mensajes de excepción externos; tracing permanece desactivado.
- Quedarán como máximo 3 chunks seleccionados y hasta 3 documentos de prueba
  por ejecución, todos `pending_review`, `requires_review=true`, `excluded=true`.
  No se borran automáticamente al finalizar ni se promete una limpieza remota.
- Fallar después del primer commit puede dejar la muestra persistida. Fallar
  después de llamar OpenAI no revierte el costo. No hay transacción distribuida.
- Repetir con otra selección puede dejar muestras anteriores excluidas para
  auditoría; el máximo de 3 corresponde a los chunks enviados en cada ejecución.
- Usa el mismo advisory lock del repositorio; evitar ingestas simultáneas para
  no competir. La conexión de prueba limita espera de locks a 5s y sentencias
  a 15s. No ejecutar mientras alguien modifica manualmente esta muestra.
- Hasta contar con autorización y ejecutar `--execute`, **no se consideran
  verificados embeddings reales, persistencia, lectura ni idempotencia remota**.

Las pruebas unitarias cubren las verificaciones usando dobles; no disparan
integraciones reales, aunque existan credenciales en el entorno.
