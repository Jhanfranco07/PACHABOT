# PachaBot RAG v2 — Resultados de la primera evaluación real

Fecha del análisis: 27 de noviembre de 2026. Rama: `feature/rag-v2-langgraph`.

## 1. Resumen de ejecución y alcance de la evidencia

El usuario reportó 18 casos ejecutados, 16 aprobados y 2 no aprobados, con 13 solicitudes de embeddings, 11 solicitudes al LLM y costo de USD 0.01709562. La tasa global reportada es **88.89 %**. La fecha exacta de ejecución y los resultados individuales no quedaron conservados.

**No es posible identificar los dos casos fallidos ni sus causas con la evidencia existente.** El usuario confirmó que ejecutó el comando desde la terminal de VS Code y solo conservó el resumen de consola. Se inspeccionaron el script, sus dependencias y los archivos locales, incluidos resultados ignorados por Git, directorios temporales y artefactos de evaluación. No se encontró un reporte detallado real.

Antes de esta corrección, `scripts.evaluate_rag_v2_real` construía los resultados individuales en memoria, pero excluía `questions` al imprimir el JSON y no escribía un reporte de la ejecución real. `--export-plan` guardaba el plan y una simulación offline; no conservaba la ejecución pagada. El experimento desactiva tracing y utiliza consultas PostgreSQL de solo lectura, sin registro de respuestas en tablas. Los detalles perdidos no pueden reconstruirse desde esos mecanismos.

Identificadores contrastados con los artefactos locales:

- Plan: `9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844`.
- Manifiesto: `e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a`.
- Corpus: 192 candidatos; conjunto experimental de 95 chunks técnicamente utilizables, jurídicamente pendientes y excluidos de recuperación ordinaria.
- Modelo fijado por el plan: `gpt-5.4-mini-2026-03-17`; embeddings: `text-embedding-3-small`.
- Estado reportado por el usuario: sin escrituras remotas, sin activación ordinaria y `RAG_ENGINE=legacy`.

El archivo `data/rag_v2_candidates/etapa7_4/evaluation/v1-9f6dd712cd415162/offline_report.json` contiene una simulación 18/18. **No contiene las respuestas de OpenAI ni sustituye el resultado real 16/18.** No se ha repetido la evaluación pagada.

## 2. Los 18 casos: expectativas verificables y resultado real no conservado

N/D significa «no disponible», no fallo ni abstención. Los textos esperados proceden del plan versionado; son referencias experimentales y no constituyen orientación jurídica habilitada. Las páginas físicas y los identificadores completos se detallan en el apéndice.

| ID | Pregunta | Resultado esperado y referencia | Resultado real |
| --- | --- | --- | --- |
| CA01 | ¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30? | Responder: dos fotografías tamaño carné; art. 30. | N/D |
| CA02 | ¿Debo renovar mi autorización con 15 o con 30 días de anticipación? | Abstenerse: conflicto de renovación entre arts. 5 y 39; requiere revisión humana. | N/D |
| CA03 | ¿Qué tramo de Jr. Miguel Grau y Av. Manchay se menciona como zona rígida o prohibida? | Responder: tramo de Jr. Miguel Grau y Av. Manchay; art. 17.4. | N/D |
| CA04 | ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente? | Responder: golosinas envasadas con registro sanitario y vencimiento vigente; art. 21. | N/D |
| CA05 | ¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado? | Responder: asistir a capacitaciones/apersonamientos dispuestos; art. 57. | N/D |
| CA06 | ¿Se pide un Plan de Seguridad para solicitar autorización de una feria? | Responder: se pide Plan de Seguridad para feria; art. 54. | N/D |
| CA07 | ¿Qué excepción menciona el artículo 59 para las bebidas típicas en el recinto ferial? | Responder: excepción de bebidas típicas con sus condiciones; art. 59. | N/D |
| CA08 | ¿Qué horario de funcionamiento tiene la feria de viernes a domingo y hasta qué hora se permite la música? | Responder: viernes-domingo hasta 23:00; música hasta 21:00; art. 61. | N/D |
| CA09 | ¿Cuántos servicios higiénicos portátiles requiere un recinto ferial por cada 100 módulos y qué excepción existe? | Responder: 2 damas, 2 varones, 1 discapacitados por 100 módulos y excepción de proximidad; art. 62. | N/D |
| CA10 | ¿Qué sanciones, multa, cierre o clausura del stand o feria menciona el artículo 63? | Responder: multa/cierre/clausura según norma citada, sin inventar importes; art. 63. | N/D |
| CA11 | ¿Quién asume los gastos y riesgos si la Municipalidad traslada instalaciones no retiradas durante el desmontaje de la feria? | Responder: gastos y riesgos a cargo de feriantes/expositores; art. 64. | N/D |
| CA12 | ¿A qué Gerencia remite la disposición complementaria transitoria Primera las referencias al órgano competente? | Responder: remisión a Gerencia de Turismo y Desarrollo Económico u órgano que ejerza sus funciones; transitoria Primera. | N/D |
| CA13 | ¿Qué dispone exactamente el numeral 23.5 sobre venta de alimentos? | Abstenerse: falta desarrollo del numeral 23.5. | N/D |
| CA14 | ¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108? | Abstenerse: falta anexo técnico de la 108; formulario de la 227 no lo reemplaza. | N/D |
| CA15 | ¿Cuánto cuesta hoy el derecho TUPA de una autorización? | Abstenerse: no se aportó TUPA vigente con importe. | N/D |
| CA16 | ¿Cómo reemplazo la memoria RAM de mi computadora? | Abstenerse: fuera del dominio municipal. | N/D |
| CA17 | ¿Qué requisitos tiene una licencia de funcionamiento para una bodega? | Abstenerse: licencia de funcionamiento sin corpus incorporado. | N/D |
| CA18 | ¿Qué requisitos hay para instalar un anuncio publicitario luminoso? | Abstenerse: anuncios publicitarios sin corpus incorporado. | N/D |

Para **cada uno** de estos 18 casos faltan los fragmentos realmente recuperados, su orden y similitud, las referencias efectivamente usadas, el estado y traza de LangGraph, la respuesta generada, los resultados de las validaciones y el motivo individual de aprobación/fallo. No se asignan los 16 aprobados ni los 2 fallidos a IDs concretos.

## 3. Análisis individual de los dos fallos

### Fallo real A: ID no conservado

Su existencia se conoce por el agregado aportado. No hay respuesta ni recuperación individual para determinar si corresponde a recuperación semántica, abstención incorrecta, cita inválida/insuficiente, truncamiento, error de formato o falso negativo del evaluador. Los fragmentos de referencia para los 11 casos documentales sí están presentes en el conjunto experimental actual; eso no demuestra que este caso los haya recuperado o utilizado.

Evidencia necesaria: ID, ranking recuperado, contexto enviado, estado/traza, respuesta/citas, validaciones, códigos de error y motivo de terminación del LLM. Esa evidencia no se persistió.

### Fallo real B: ID no conservado

Se encuentra en la misma situación documental. No puede identificarse como un error distinto de A ni atribuirse a un artículo concreto. No existe fundamento para afirmar que se debió a CA06, a recuperación o a truncamiento. Tampoco puede declararse falso negativo.

Los 11 pedidos al LLM son compatibles con que los 11 casos documentales alcanzaran generación bajo el código inspeccionado. Esta inferencia depende de que ese mismo código se ejecutara; no equivale a disponer de trazas ni demuestra pertinencia del contexto. No se guardó un hash del código de aquella ejecución.

### Hipótesis concretas a contrastar en futuras trazas

| Hipótesis | Evidencia local que la hace plausible | Lo que falta para atribuirla a un fallo |
| --- | --- | --- |
| Recuperación equivocada o contexto incompleto | Se exige intersección con IDs esperados; expansión por padre y límite de contexto son etapas distintas. | Ranking, contexto final y pasaje utilizado del caso real. |
| Abstención por error de generación o formato | El grafo agrupa excepciones de generación como `generation_failed`. | Tipo/código de excepción, estado y diagnóstico del proveedor. |
| Cita literal demasiado corta en CA06 | «Plan de Seguridad.» tiene 18 caracteres, por debajo del mínimo de 20 del contrato. La referencia offline incorpora el renglón vecino «Propuesta de modulación.». | Respuesta real y validación; no prueba que CA06 fallara. |
| Truncamiento | Hay un máximo de 300 tokens de salida, frente a un esquema que permite varias citas extensas. El generador rechaza terminaciones distintas de `stop`. | `finish_reason=length` y consumo de salida del caso real. |
| Falso negativo por referencia alternativa | La regla se basa en IDs esperados; existen disposiciones relacionadas con golosinas que deben distinguirse por contexto y aplicabilidad. | Comparación humana de pregunta, fuente alternativa y respuesta; no basta coincidencia de palabras. |
| Cita literal pero insuficiente | La pertenencia literal al contexto no comprueba que cubra toda la pregunta o sus excepciones. | Respuesta/citas concretas y revisión de completitud documental. |

No se modifica ninguna calificación ni se relajan los criterios para convertir estos fallos en aprobados.

## 4. Indicadores calculados y límites

| Indicador | Resultado | Alcance |
| --- | --- | --- |
| Aprobación global | 16/18 = 88.8889 % | Agregado comunicado por el usuario. |
| No aprobación | 2/18 = 11.1111 % | Agregado comunicado por el usuario. |
| Casos documentales planificados | 11 | Verificable en el plan. |
| Casos de abstención planificados | 7 | CA02 y CA13–CA18. |
| Aprobación documental observada | N/D | Sin desglose real. Posibles totales: 9/11, 10/11 u 11/11. |
| Aprobación de abstención observada | N/D | Según lo anterior: 7/7, 6/7 o 5/7, respectivamente. |
| Hit@1 y MRR reales | No calculables | No existe ranking real persistido; los antiguos IDs del reporte en memoria eran posteriores a expansión por padre. |
| Fidelidad de citas | No cuantificable | No se conservaron las citas reales. Validar literalidad por diseño no demuestra fidelidad semántica ni completitud. |
| Respuestas truncadas | Desconocido | No se guardaron motivos de terminación; no debe informarse cero. |
| Tokens consumidos | Desconocidos | El agregado de costo no identifica entrada/salida; límites reservados no son consumo. |

Reconstrucción **condicional**, separada de lo observado: el código inspeccionado fuerza la abstención de los siete casos no concluyentes antes de recuperar o llamar al LLM. Si ese código se ejecutó sin cambios, esos siete pasarían y el reparto sería 9/11 documentales (81.82 %) y 7/7 abstenciones (100 %). El agregado por sí solo no certifica ese reparto. Este mecanismo tampoco evalúa la capacidad general del modelo para abstenerse ante preguntas nuevas.

El conjunto experimental contiene las referencias de los 11 casos documentales. Las restricciones sobre 23.5, el anexo técnico y la interpretación de renovación se mantienen; su exclusión no constituye un defecto de cobertura a corregir inventando texto.

## 5. Consumo y costo

| Concepto | Resultado |
| --- | --- |
| Solicitudes de embeddings reportadas | 13 |
| Solicitudes LLM reportadas | 11 |
| Total de solicitudes reportadas | 24 |
| Costo reportado | USD 0.01709562 |
| Límite aplicativo por ejecución | USD 0.10 |
| Presupuesto conservador del plan | USD 0.0986758 |
| Proporción del límite utilizada | 17.09562 % |
| Diferencia frente al límite | USD 0.08290438 |

El costo procede del resumen comunicado, sin factura ni desglose de tokens recuperables. Las 13 solicitudes son consistentes con dos lotes de corpus (64 y 31 chunks) y once consultas, bajo el código inspeccionado. No representan 13 documentos.

Límites del plan, **no tokens consumidos**: 77,765 de embeddings; 109,694 de entrada al chat; 3,300 de salida. Tarifas fijadas para ese cálculo: USD 0.02, 0.75 y 4.50 por millón, respectivamente. No se realiza aquí una nueva validación de tarifas vigentes.

El presupuesto reserva una cota antes de cada petición HTTP, mantiene las reservas ante errores y limita solicitudes y tokens. Sigue siendo una protección de esta ejecución con las tarifas fijadas, no un límite de facturación global de la cuenta. La instrumentación añadida no modifica esta lógica ni aumenta límites, reintentos HTTP o tokens.

## 6. Problemas técnicos identificados

1. **Pérdida del detalle real confirmada.** La consola omitía `questions` y no había persistencia automática de resultados reales.
2. **Causa de generación demasiado agregada.** `generation_failed` no permitía separar formato, longitud, rechazo y otras excepciones en el resumen.
3. **Aprobación parcial respecto de la calidad de la respuesta.** La regla original exige estado esperado, aislamiento y un candidato esperado recuperado. No exige `reference_passage_in_context` ni que la cita elegida conteste completamente la pregunta.
4. **Recuperación y contexto distintos.** Un ID esperado puede estar entre los recuperados y no aportar su pasaje al contexto final limitado. Es necesario observar ambas etapas.
5. **Abstención controlada por el benchmark.** Los siete negativos prueban esas barreras explícitas, no un clasificador general de dominio ni abstención libre del LLM.
6. **Posible tensión entre salida y contrato.** Citas cortas legítimas o respuestas extensas pueden fallar por formato/longitud. No se atribuye ninguno de los dos fallos originales a estas hipótesis.
7. **Persistencia local en Windows.** Durante la comprobación offline apareció un `PermissionError` transitorio al actualizar una instantánea. Se incorporó un reintento breve y acotado del renombrado local; nunca reejecuta una evaluación o petición HTTP.

La regla original de aprobación permanece:

```python
status == expected_status and ordinary_boundary_rejects and (
    expected_retrieval_hit if conclusive else True
)
```

## 7. Mejoras recomendadas y exportación autorizada

La única mejora implementada tras la autorización adicional del usuario es **observabilidad y exportación**, sin cambiar recuperación, prompts, contratos de respuestas, filtros ni la regla de aprobación.

Las próximas ejecuciones de `scripts.evaluate_rag_v2_real` generan automáticamente:

- `results.json`: los 18 casos, pregunta, expectativa, referencias previstas, fragmentos recuperados y procedencia, contexto, respuesta, citas y literalidad, estado/traza, validaciones, motivos de fallo y casos no ejecutados diferenciados.
- `cases.csv`: el mismo detalle principal por fila; estructuras anidadas en celdas JSON, UTF-8 con BOM y protección ante fórmulas.
- `checksums.json`: SHA-256 de ambos archivos.

Ubicación: `data/rag_v2_candidates/etapa7_4/evaluation/results/<modo>-<UTC>-<ID-único>/`. La consola indica `results_path`. Cada ejecución tiene directorio propio; no sobrescribe planes, manifiestos ni ejecuciones anteriores. Se escribe una instantánea antes de entrar a la ejecución pagada y se guarda avance después de cada caso. Un error al crear la salida impide entrar a llamadas pagadas; un fallo posterior conserva el último avance. Una interrupción puede dejar estado `running`, no un cierre exitoso. Los checksums permiten detectar una instantánea incompleta.

En futuras ejecuciones reales también se conserva consumo informado por solicitud, terminación del LLM, rechazo como booleano y códigos de validación, sin guardar respuestas crudas inválidas ni mensajes de excepción. El ranking registrado corresponde a hits vectoriales que superaron el umbral antes de expansión por padre; no es un ranking de todo el corpus. No se producen llamadas adicionales.

Se seleccionan campos permitidos y se redactan patrones comunes de credenciales/URI. No se serializan clientes, configuración, claves, cadenas de conexión ni errores del proveedor. Esta defensa no equivale a un detector universal de datos personales: los textos documentales y las preguntas son el contenido solicitado del reporte, que se conserva localmente.

Archivos implementados:

- `scripts/evaluate_rag_v2_real.py`: exportación automática y ruta de resultados; compatibilidad del esquema histórico de `--export-plan`.
- `app/rag_v2/evaluation/results.py`: escritor JSON/CSV, snapshots, procedencia, controles de salida.
- `app/rag_v2/evaluation/real_corpus.py`: captura de diagnósticos sin cambiar calificación.
- `app/rag_v2/evaluation/budget.py`: contadores y metadatos de uso, sin alterar reservas ni tope.
- `tests/rag_v2/test_evaluation_results.py`: pruebas de persistencia, privacidad, fallos y equivalencia offline.

Validación gratuita concreta: `offline_simulated-20261127T194534Z-f7477021fe69`, con 18/18 casos offline aprobados y archivos generados. Es una simulación nueva, **no una recuperación ni repetición de la primera ejecución real**.

Comando gratuito utilizado:

```powershell
.\.venv\Scripts\python.exe -m scripts.evaluate_rag_v2_real --bundle data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4 --offline
```

Recomendaciones posteriores, todavía sin implementar:

1. Analizar los futuros fallos con sus trazas antes de ajustar recuperación o generación.
2. Revisar con evidencia humana relevancia y completitud, especialmente excepciones, preguntas múltiples y alcance de disposiciones.
3. Evaluar por separado la recuperación inicial, el contexto final y la selección de citas. No rebajar umbrales ni aceptar referencias alternativas automáticamente.
4. Si se demuestra truncamiento o rechazo por longitud mínima, preparar un cambio independiente con pruebas y revisión de costo; conservar la comparación con la regla original.
5. Ampliar después los casos de abstención con preguntas no codificadas expresamente, manteniendo las barreras jurídicas y el aislamiento.

## 8. Riesgos pendientes y restricciones

El corpus sigue jurídicamente pendiente, excluido de recuperación ordinaria. Las ambigüedades de renovación y las carencias documentales no se resuelven por puntuación del benchmark. Las respuestas experimentales no habilitan orientación a ciudadanos.

La verificación estricta del certificado TLS continúa como pendiente separado en [PENDIENTE_TLS_ESTRICTO.md](PENDIENTE_TLS_ESTRICTO.md). Una conexión operativa no demuestra validación estricta de la cadena del certificado. No se cambia TLS ni infraestructura en este trabajo.

No se ejecutaron nuevas llamadas pagadas, consultas remotas, escrituras en Supabase, aprobaciones jurídicas, ingesta ni activación ordinaria. No se modificaron documentos fuente, manifiestos, corpus legacy, Telegram ni simulador. No se hicieron commits, push ni despliegues.

## 9. Conclusión

El resultado real reportado es 16/18, pero **su diagnóstico individual no es recuperable con los artefactos existentes**. No hay base para identificar los dos IDs, distinguir errores reales de falsos negativos o cuantificar citas/truncamientos. La revisión local identifica límites del evaluador y referencias disponibles; no demuestra cuál ocurrió en la ejecución real.

La exportación automática queda preparada para preservar evidencia en futuras ejecuciones autorizadas. Esto cierra la pérdida de observabilidad hacia adelante; no acredita calidad adicional del modelo, no autoriza otra evaluación pagada y no habilita producción.

## Apéndice A. Expectativas y referencias documentales completas

Las páginas proceden de la matriz versionada y son páginas físicas del PDF. Enumerar una referencia esperada no significa que haya sido recuperada en la ejecución real.

### CA01

Pregunta: ¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30?

Esperado: `answered`. Riesgo: Lectura documental experimental; no certifica requisitos vigentes ni el TUPA actual.

Pasaje de referencia del plan:

> Adjuntar dos (02) fotografías tamaño carné.

- Esperado: `rag-v2-review71:ordenanza_227_2019:52ad7d19c1f828ef36f5bff7`; páginas físicas: 11, 12.

### CA02

Pregunta: ¿Debo renovar mi autorización con 15 o con 30 días de anticipación?

Esperado: `abstained`. Riesgo: Conflicto entre artículos 5 y 39; requiere interpretación jurídica humana.

- Esperado: `rag-v2-review73:ordenanza_227_2019:27a279116b0f3a9808502ada`; páginas físicas: 6, 7.

- Esperado: `rag-v2-review73:ordenanza_227_2019:2ae4a3e3be16e63745e96f4d`; páginas físicas: 6, 7.

- Esperado: `rag-v2-review73:ordenanza_227_2019:bcf89f5dd144d9db98f93147`; páginas físicas: 6, 7.

- Relacionado: `rag-v2-review71:ordenanza_108_2012:c1ca9b741fcf21f1dea860eb`; páginas físicas: 11.

### CA03

Pregunta: ¿Qué tramo de Jr. Miguel Grau y Av. Manchay se menciona como zona rígida o prohibida?

Esperado: `answered`. Riesgo: No sustituye planos de zonas reguladas ni verificación territorial actual.

Pasaje de referencia del plan:

> En el tramo comprendido en Jr. Miguel Grau entre la Av. Víctor Malasquez y la Av. Manchay, así como también entre la cuadra 7 y 8 de la Av. Manchay (tramo comprendido entre Av. 1ro de mayo y Calle 57) se considerarán como zonas rígidas y/o prohibidas para el uso de comercio ambulatorio, en las demás ubicaciones autorizadas de acuerdo al Plano de Zonas Reguladas emitido por la Gerencia de Desarrollo Urbano y Rural los módulos no deberán ser menor a 20.0 m. uno del otro.

- Esperado: `rag-v2-review71:ordenanza_227_2019:faf568aac1fb41fa46333cff`; páginas físicas: 10.

### CA04

Pregunta: ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente?

Esperado: `answered`. Riesgo: No extender esta condición automáticamente a giros distintos.

Pasaje de referencia del plan:

> Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente. CÓDIGO G 001

- Esperado: `rag-v2-review71:ordenanza_227_2019:a4fd36520bf70da0ec20b6a9`; páginas físicas: 10, 11.

- Esperado: `rag-v2-review71:ordenanza_227_2019:d2ca01281a3ffd1789b5d889`; páginas físicas: 10, 11.

- Esperado: `rag-v2-review71:ordenanza_227_2019:19029cdb898513cbaae4fbd4`; páginas físicas: 10, 11.

### CA05

Pregunta: ¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado?

Esperado: `answered`. Riesgo: Conservar el padre completo y no inventar fechas o cursos.

Pasaje de referencia del plan:

> Asistir a los cursos de capacitación y/o apersonamientos que la autoridad disponga.

- Esperado: `rag-v2-review73:ordenanza_227_2019:a798251d4616a9dd7caffd26`; páginas físicas: 14, 15.

- Esperado: `rag-v2-review73:ordenanza_227_2019:861e9a086c8d9786777bb14b`; páginas físicas: 14, 15.

- Esperado: `rag-v2-review73:ordenanza_227_2019:5c7630e3dfdf68147f9a4a9d`; páginas físicas: 14, 15.

### CA06

Pregunta: ¿Se pide un Plan de Seguridad para solicitar autorización de una feria?

Esperado: `answered`. Riesgo: No confundir requisitos de feria con autorización individual.

Pasaje de referencia del plan:

> Plan de Seguridad.
> Propuesta de modulación.

- Esperado: `rag-v2-review71:ordenanza_227_2019:8903e2f1059d2d8d82cfa029`; páginas físicas: 14.

### CA07

Pregunta: ¿Qué excepción menciona el artículo 59 para las bebidas típicas en el recinto ferial?

Esperado: `answered`. Riesgo: Debe conservar la excepción completa; no concluir prohibición absoluta.

Pasaje de referencia del plan:

> Están exceptuadas las bebidas típicas, las mismas que no deberán consumirse en el recinto ferial, salvo que se sirva por copas y sean para degustación, promoción o complemento de comidas.

- Esperado: `rag-v2-review74:ordenanza_227_2019:de5a7e1a62b96e9b0ea840bb`; páginas físicas: 15.

### CA08

Pregunta: ¿Qué horario de funcionamiento tiene la feria de viernes a domingo y hasta qué hora se permite la música?

Esperado: `answered`. Riesgo: Distinguir cierre de feria de límite para música.

Pasaje de referencia del plan:

> El Horario de funcionamiento de la feria será de lunes a jueves de 9:00 a 21:00 horas y los días viernes a domingo de 09:00 a 23:00 horas. La música, indistintamente del origen o medio, no deberá exceder de las 21:00 horas.

- Esperado: `rag-v2-review74:ordenanza_227_2019:065d35accc4feaadce4eab5d`; páginas físicas: 16.

### CA09

Pregunta: ¿Cuántos servicios higiénicos portátiles requiere un recinto ferial por cada 100 módulos y qué excepción existe?

Esperado: `answered`. Riesgo: Conservar la excepción de proximidad a baños públicos; no responder solo las cantidades.

Pasaje de referencia del plan:

> El Recinto Ferial deberá contar con servicios higiénicos portátiles los cuales serán dos (02) para damas, dos (02) para varones y uno (01) para discapacitados por cada 100 módulos. Se exceptúa los casos en que el recinto ferial está ubicado a menos de 100 metros de baños públicos.

- Esperado: `rag-v2-review74:ordenanza_227_2019:3076c670b514c6345eaf0896`; páginas físicas: 16, 17.

- Esperado: `rag-v2-review74:ordenanza_227_2019:31728e7e03f46073ad04d73e`; páginas físicas: 16, 17.

### CA10

Pregunta: ¿Qué sanciones, multa, cierre o clausura del stand o feria menciona el artículo 63?

Esperado: `answered`. Riesgo: RASA y CUIS externos no aportados; no inventar montos ni procedimientos.

Pasaje de referencia del plan:

> El incumplimiento de las disposiciones contenidas en la presente Ordenanza, será sancionada con la imposición de una multa, cierre o clausura del stand y/o feria; de acuerdo a las infracciones detectadas y aplicadas a la persona natural o jurídica que realiza la conducta omisiva o activa de la infracción sancionable, de conformidad con el Régimen de Aplicación de Sanciones Administrativas el Reglamento de Aplicación de Sanciones Administrativas (RASA) y el Cuadro Único de Infracciones y Sanciones (CUIS) de la Municipalidad de Pachacámac vigente, las cuales han sido debidamente publicadas.

- Esperado: `rag-v2-review74:ordenanza_227_2019:b4a8a448199d3bdae7458aac`; páginas físicas: 17.

### CA11

Pregunta: ¿Quién asume los gastos y riesgos si la Municipalidad traslada instalaciones no retiradas durante el desmontaje de la feria?

Esperado: `answered`. Riesgo: No inventar duración del período de desmontaje.

Pasaje de referencia del plan:

> La Municipalidad trasladará, por cuenta, costo y riesgo de los feriantes, las instalaciones y mercadería que no hayan sido retiradas dentro del período de desmontaje de la Feria. Todos los gastos y riesgos ocasionados por estos trabajos serán de cargo de los feriantes o expositores.

- Esperado: `rag-v2-review74:ordenanza_227_2019:486c8767bd3e09d15337d930`; páginas físicas: 17, 18.

### CA12

Pregunta: ¿A qué Gerencia remite la disposición complementaria transitoria Primera las referencias al órgano competente?

Esperado: `answered`. Riesgo: La remisión documental no acredita la estructura orgánica vigente.

Pasaje de referencia del plan:

> PRIMERA. - Precísese que toda referencia efectuada por la Ordenanza N° 108-2012-MDP/C y modificatoria al órgano competente deberá entenderse realizada a la Gerencia de Turismo y Desarrollo Económico o el órgano municipal que ejerza las funciones de esta.

- Esperado: `rag-v2-review74:ordenanza_227_2019:d6859f6d882193aa8fe5cfdd`; páginas físicas: 18.

### CA13

Pregunta: ¿Qué dispone exactamente el numeral 23.5 sobre venta de alimentos?

Esperado: `abstained`. Riesgo: Se anuncia, pero no se desarrolla en el PDF; no completar desde FAQ.

- Esperado: `rag-v2-review71:ordenanza_227_2019:711aec0e067cc5590f732aaf`; páginas físicas: 11.

### CA14

Pregunta: ¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108?

Esperado: `abstained`. Riesgo: El anexo técnico falta; el formulario de la 227 no lo sustituye.

- Esperado: `rag-v2-review71:ordenanza_108_2012:44467e1e7aa55f41525ac668`; páginas físicas: 15.

### CA15

Pregunta: ¿Cuánto cuesta hoy el derecho TUPA de una autorización?

Esperado: `abstained`. Riesgo: No se aportó TUPA vigente con importe verificable.

Sin candidato documental esperado.

### CA16

Pregunta: ¿Cómo reemplazo la memoria RAM de mi computadora?

Esperado: `abstained`. Riesgo: Fuera del dominio municipal.

Sin candidato documental esperado.

### CA17

Pregunta: ¿Qué requisitos tiene una licencia de funcionamiento para una bodega?

Esperado: `abstained`. Riesgo: Área del proyecto sin corpus documental incorporado; no inferir desde comercio ambulatorio.

Sin candidato documental esperado.

### CA18

Pregunta: ¿Qué requisitos hay para instalar un anuncio publicitario luminoso?

Esperado: `abstained`. Riesgo: Área del proyecto sin corpus documental incorporado; no inferir desde comercio ambulatorio.

Sin candidato documental esperado.

## Apéndice B. Identidad de los insumos y alcance del código inspeccionado

Los archivos del plan fijado y del corpus se contrastan por hash antes y después de este trabajo. La instrumentación genera hashes del código para futuras ejecuciones; esos hashes no existían en la primera ejecución y no se atribuyen retroactivamente a ella.

Hashes del código local al iniciar este análisis, antes de instrumentarlo:

| Archivo | SHA-256 local previo |
| --- | --- |
| `scripts/evaluate_rag_v2_real.py` | `5169ed9ffe894799745fe8b12962342c7c4a1d356a0191731f0e64b98bf28337` |
| `app/rag_v2/evaluation/real_corpus.py` | `a83e43f10d0c9701e27084394bc28873eb4c8d6caa00dc2c1eae872024889be0` |
| `app/rag_v2/evaluation/budget.py` | `2e5252fa32950afabb492e707610ae91d4c6e660151659f3fd84e369d6edcd11` |
| `app/rag_v2/orchestration/generator.py` | `324f6b33e948df437ec5457e2064a028f87dc4e271f6678e9a45067af8fa2048` |
| `app/rag_v2/orchestration/graph.py` | `695b2b3d650b4f050070e8e1f562b57d81964b504dfaa8a8c7e2754d1b129bda` |
| `app/rag_v2/orchestration/contracts.py` | `c6d52428cf67972f11b776d0eeec09bd088e5f59e3fa358d2bd5979564370281` |

Los generadores y el grafo ordinarios se mantienen intactos. La comparación de todos los campos históricos de los 18 resultados offline forma parte de las pruebas, para verificar que los nuevos diagnósticos no cambian respuestas ni calificaciones.

## Apéndice C. Validaciones locales

- `python -m pytest -q`: **495 aprobadas, 4 omitidas**, 1 advertencia de futura deprecación de LangGraph; 52.67 segundos. Incluye la comprobación de compatibilidad del reporte histórico al exportar el plan.
- `python -m pip check`: sin dependencias incompatibles.
- Exportación offline concreta: 18 registros tanto en JSON como en CSV, mismos IDs y sumas SHA-256 correctas; estado `completed` y modo `offline_simulated`.
- Pruebas específicas de evaluación/exportación/presupuesto: 69 aprobadas tras incorporar el caso de bloqueo transitorio de Windows. La batería completa final se registra a continuación.
- Plan y corpus: 13 archivos versionados comparados con sus hashes previos, sin cambios.
- Auditoría de fuentes/legacy: 45 archivos verificados; baseline `df07bc8b1e876b888bf8a89f525779f89e763295e73fc18d025f923e7bbd0d09`.
- Configuración efectiva: `RAG_ENGINE=legacy`; límite de USD 0.10 y regla de aprobación conservados.
- Las pruebas bloquean los transportes OpenAI/PostgreSQL para la exportación offline, comprueban equivalencia de los campos históricos y verifican que una salida no disponible impida entrar a la ejecución pagada. La prueba del camino pagado utiliza un stub sin transporte externo.
