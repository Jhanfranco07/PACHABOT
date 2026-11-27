# Etapa 7.1 Saneamiento documental y manifiesto de revisión

El consumidor y la autorización separada de lotes se documentan en
[README_ETAPA7_2.md](README_ETAPA7_2.md). El paquete de revisión de esta etapa
se conserva inmutable; ninguna decisión se convierte automáticamente en ingesta.

## Resultado y alcance

Se preparó una versión separada de **175 candidatos**, con **70 técnicamente
válidos pendientes de aprobación jurídica**. Ningún fragmento está aprobado
para embeddings o recuperación ordinaria. Los 167 candidatos de etapa 7
permanecen intactos y sirven como antecedente de cada nueva entrada.

Se trabajó solo con comercio ambulatorio. Licencias de funcionamiento,
comercio ambulatorio y anuncios publicitarios siguen siendo las tres áreas de
PachaBot, sin prioridad funcional. No se añadieron fuentes para otras áreas.
`RAG_ENGINE=legacy` sigue activo y la ingesta pagada continúa suspendida.

| Estado técnico | Candidatos | Tratamiento |
|---|---:|---|
| Técnicamente válido, pendiente de aprobación jurídica | **70** | Pool potencial para revisión individual; no autoriza ingesta |
| Bloqueado por integridad documental | **10** | Requiere cotejo o fuente completa antes de una nueva versión |
| Histórico o sustituido | **21** | Archivo; sin promoción automática a vigente |
| Explicación derivada, no fuente primaria | **49** | Alinear con fuentes verificadas, fuera de la primera selección |
| Rechazado | **25** | Contexto no operativo, encabezados o fórmula de cierre |
| Total sin aprobación jurídica | **175** | Todos excluidos y `ready_for_embedding=false` |

Los 70 forman la cola propuesta para revisión jurídica. No se propone revisar
los otros 105 para la primera ingesta sin resolver antes su categoría técnica.
Que todos tengan estado jurídico pendiente no significa que todos deban llegar
a vectorizarse. La preintroducción de la guía, antes mezclada con rechazos,
ahora se clasifica coherentemente como explicación derivada.

## Correcciones respaldadas por fuentes existentes

### Disposiciones finales mal agrupadas

El intervalo `[37651, 40267)` de
`data/cleaned/ordenanza_108_2012.cleaned.txt` contiene las disposiciones
finales Primera a Octava y la fórmula final. La etapa 7 lo trataba como
`section_context`, rechazando su contenido junto con los títulos.

Se separaron los ocho rótulos literales existentes, el encabezado y la fórmula
`REGISTRESE...`. No se reescribieron los cuerpos ni se añadieron disposiciones.
Siete disposiciones pasan a texto técnicamente utilizable pendiente de revisión;
la Octava queda bloqueada por la referencia al Anexo 1 no disponible para
corroboración. Una disposición temporal completa no se presume vigente hoy.
Los campos `article=null` y `provision=Primera...Octava` evitan inventar números
de artículo para estas cláusulas.

El hallazgo resuelto `F-final-provisions-split` identifica los ocho nuevos
chunks, sus rótulos exactos y los spans de evidencia. La nueva cantidad de
candidatos también refleja los encabezados restaurados y el mismo límite de
512 tokens, no documentación jurídica adicional.

### Encabezados y referencias

Se restauraron subtítulos literales del texto limpio, por ejemplo
`TITULO II | DE LOS FINES Y ALCANCES`, sin utilizar una etiqueta inferida del
LLM. **81 entradas candidatas** tienen un contexto de sección corregido;
no son 81 documentos o encabezados distintos. `F-headings-restored` conserva
sus IDs y evidencia deduplicada de las líneas originales.

Las referencias diferencian el artículo objetivo de la disposición de la
modificatoria. Cada entrada lleva ID del documento, hash del raw, archivo,
artículo o disposición de origen, sección, offsets en cleaned, relaciones
modificatorias y vínculos con todos los candidatos anteriores que solapan el
mismo tramo. Los chunks divididos conservan padre y vecinos.

Los IDs de documento son UUID5 locales derivados de fuente y hash: **no son
UUID consultados de Supabase**. La futura persistencia deberá mantener una
correspondencia explícita entre estos IDs de revisión y los de la base.

### Separación de metadatos y duplicados

El estado técnico se separó del jurídico y de las banderas operativas. Un
texto completo puede ser `technically_valid_pending_legal` y seguir excluido,
como el artículo 39. Las relaciones de modificación declaradas no equivalen
a comprobar su alcance o vigencia. El alcance de la modificación del título I
queda señalado para revisión en las entradas correspondientes.

No se encontraron duplicados exactos de contenido en esta versión. No se
eliminó texto normativo por similitud: solapamientos controlados, versiones
históricas y modificatorias no se consideran duplicados intercambiables.
Todos los cuerpos se validaron contra sus spans del texto limpio; se conserva
el 100% de sus caracteres no blancos, incluyendo piezas rechazadas. Esto no
demuestra que la publicación original esté completa.

## Bloqueos que no se pueden resolver técnicamente con este corpus

| Hallazgo | Evidencia disponible | Estado |
|---|---|---|
| `F-truncation` | Ordenanza 227, artículo 57, disposición Vigesimo Primero, intervalo `[38772,40476)` del cleaned; termina en `por ...` | Pendiente de fuente íntegra/cotejo externo |
| `F-ellipsis-*` | Ocho ocurrencias con offsets, contexto, hash y chunks afectados: preámbulo y artículos 2, 5, 43 y 57 | No se decide si son omisiones o continuaciones editoriales; se mantienen los marcadores |
| `F-missing_numeral_23_5` | Artículo 23 de la 227, disposición Decimo Primero, intervalo `[31406,32217)`; anuncia 23.5 y desarrolla 23.1–23.4 | No se completa 23.5 usando la FAQ, la explicación o inferencias |
| `F-renewal_conflict` | Artículo 39 de la 108: 15 días; artículo 5 modificado por la 227: treinta (30) días. Ambos tramos se adjuntan | La diferencia textual es verificable; su resolución es jurídica humana |
| `F-annex-1` | Disposición final Octava de la 108 remite al Anexo 1; no hay material íntegro de ese anexo acreditado en el corpus | No se inventan especificaciones o modelos |

Son **12 registros de hallazgo pendientes**: ocho marcadores de elipsis y
cuatro casos nominales. Algunos se refieren al mismo problema o padre; no
son doce errores jurídicos independientes ni equivalen a los diez chunks
bloqueados. Los dos hallazgos técnicos resueltos están registrados aparte.

El manifiesto enlaza las advertencias del consolidado por JSON Pointer y hash
para los artículos 23, 39 y 57. El consolidado no es evidencia independiente:
deriva de las mismas fuentes y no repara su ausencia. No hubo recuperaciones
de texto truncado por extracción porque las fuentes disponibles no aportan
una versión adicional completa. Se conservaron los textos y se registró el bloqueo.

## Manifiesto generado y verificación

Versión activa:

```text
data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d/
  candidates.jsonl
  review_manifest.json
  review_template.jsonl
  summary.json
  checksums.json
```

Identidad completa del manifiesto:

```text
8b3c5c746c0add0d2782b6bdb0d98e4c0bc39c4f6ad5a74c7ce842b33e4c7b73
```

Esquema `1.0`, política `etapa7.1-v1`. Se usa JSON canónico y SHA-256 para
identidad, contenido, entradas y fuentes. Los nombres de versión dependen del
contenido, no de una fecha autogenerada. La exportación es idempotente y rechaza
la sobrescritura de archivos diferentes. Los artefactos derivados siguen
ignorados en Git; el código y esta documentación permiten reproducirlos.

`review_manifest.json` contiene:

- Tres documentos con IDs locales y hashes de sus archivos raw.
- 175 entradas por chunk con hash del contenido, padre, origen, estado técnico,
  estado jurídico, motivos de exclusión y evidencia de revisión técnica.
- Evidencias con archivo, hash, offsets, texto literal y hash del extracto.
- Referencias al consolidado, reglas modificatorias declaradas, conflictos
  pendientes y correspondencias con los candidatos de etapa 7.
- Registro de hallazgos resueltos y pendientes, hashes de entrada y huella de
  la comparación con los 45 archivos protegidos.

Comandos locales, sin OpenAI ni PostgreSQL:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_review --dry-run
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_review --export-review
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_review --verify data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d
```

La verificación revisa checksums y la identidad del manifiesto y reproduce la
política soportada con las fuentes locales sin cambios. Cambiar un archivo,
una clasificación o una aprobación dentro del paquete provoca rechazo. Se
necesita la línea base original `.venv/stage7_protected_hashes.json`; no debe
regenerarse silenciosamente con archivos que hayan cambiado. No se exportan
los nombres privados de conversaciones contenidos en esa línea base.

Los hashes permiten detectar cambios y vincular una revisión a contenido
preciso; **no autentican al autor de los documentos ni al revisor**. No hay
firma digital, gestión de usuarios o atribución automática de autoridad jurídica.

## Revisión humana individual

El template tiene 175 decisiones `pending`, sin revisor, fecha o evidencia
jurídica inventados. Para revisar, copiarlo a un archivo separado fuera del
paquete inmutable, sin sobrescribir revisiones existentes, o crear un ledger
con solo las entradas seleccionadas.

Cada decisión se vincula a `manifest_id`, `document_id`, `chunk_id` y
`content_sha256`. Una decisión distinta de pending requiere persona revisora,
fecha ISO con zona horaria, fundamento y referencias de evidencia. El archivo
permite una decisión por chunk; el historial y la autoridad de quien revisa
deben gestionarse por el procedimiento humano correspondiente.

Ejemplo de verificación de un ledger creado y completado por personas:

```powershell
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_review --verify data/rag_v2_candidates/etapa7_1/v1-8b3c5c746c0add0d --review-ledger data/rag_v2_candidates/etapa7_1/decisiones_humanas.jsonl
```

Ese archivo no se creó con aprobaciones en esta entrega. El validador acepta
una decisión de aprobación solo para una entrada técnicamente válida en esa
versión; los bloqueados, históricos, derivados y rechazados requieren un nuevo
proceso/versionado técnico antes de poder promoverlos. Detecta versiones,
documentos o hashes distintos y revisiones incompletas o duplicadas.

Validar una decisión **no la aplica** a documentos, JSONB, base de datos o
recuperación. El manifiesto original sigue con todas sus entradas pendientes
y `ready_for_embedding=false`. Tampoco aprobar un fragmento prueba que su padre
completo responda una consulta: deben conservarse condiciones y contexto.

## Pool para una futura ingesta

Los únicos candidatos propuestos para revisión inicial son las 70 entradas
con `technical_status=technically_valid_pending_legal`. Sus IDs apuntan al
archivo `candidates.jsonl` de esta versión. **No se debe ingerir el JSONL entero**
ni reutilizar automáticamente los 167 anteriores.

Antes de la primera ingesta:

1. Revisar este manifiesto y documentar decisiones humanas individuales,
   procedencia oficial y cualquier cuestión normativa aplicable.
2. Para los casos incompletos, incorporar una fuente completa como nueva versión
   autorizada, sin sobrescribir los originales; volver a auditar y generar otro
   manifiesto. No rellenar huecos desde explicaciones secundarias.
3. Fijar una selección de IDs y hashes revisados, alcance y presupuesto. Los
   padres multipartes necesitan una política de contexto/vecinos que aún no
   se ha conectado al recuperador.
4. Implementar y probar un consumidor explícito de manifiesto y ledger, con
   namespace de versión y correspondencia de IDs locales/PostgreSQL. No existe
   todavía ese consumidor ni un comando de ejecución en esta etapa.
5. Obtener autorización separada para consumir embeddings y escribir el lote
   seleccionado. Almacenar en cuarentena no equivale a habilitar respuestas.
6. Para recuperación ordinaria, aplicar aprobaciones coherentes del documento
   y del fragmento, tanto en columnas como en metadatos, mediante un proceso
   autorizado. No habilitar todo un documento por la revisión de una parte.

La etapa no ejecuta esa ingesta ni activa ningún estado. No hay dependencias
nuevas, endpoints, selección de motor ni cambios de Telegram o simulador.

## Implementación y validaciones

- `app/rag_v2/ingestion/review_manifest.py`: correcciones, clasificación,
  paquete versionado, verificación y validación de decisiones humanas.
- `scripts/prepare_rag_v2_review.py`: dry-run, exportación y verificación locales.
- `tests/rag_v2/test_review_manifest.py`: pruebas de contenido, evidencia,
  estados, manipulación, hashes, versiones y ausencia de activación/red.
- `candidates.py`: punto de extensión para unidades y política versionadas;
  conserva íntegramente los defaults y resultados de etapa 7.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pip check
```

Las 26 pruebas nuevas pasaron con proveedores remotos bloqueados en las
pruebas pertinentes. Comprueban cobertura íntegra del cleaned disponible,
ocho disposiciones finales, encabezados literales, ausencia de aprobación,
integridad de los 45 archivos y conservación de los tres artefactos de etapa 7.
Las pruebas de decisiones aprobadas usan registros ficticios solo en memoria;
no crean aprobaciones reales ni modifican los paquetes exportados.

Resultados finales ejecutados:

- `python -m pytest -q`: **335 aprobadas, 4 omitidas y 1 advertencia** conocida
  del serializador LangGraph. No se ejecutaron las integraciones remotas opt-in.
- `python -m pip check`: sin incompatibilidades.
- Verificación del paquete exportado: hashes e identidad reproducibles.
- **45 archivos protegidos sin cambios** y **3 artefactos de etapa 7 sin cambios**.
- `RAG_ENGINE=legacy` confirmado; servicios y canales anteriores sin modificaciones.
- Cero aprobaciones jurídicas reales, embeddings, ingestas o operaciones remotas.

No se hicieron commits, push, despliegues, cambios de esquema o escrituras
en Supabase. El siguiente paso es la revisión humana del manifiesto, no la ingesta.
