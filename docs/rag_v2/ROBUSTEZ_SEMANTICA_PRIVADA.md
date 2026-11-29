# Diagnóstico de nueva abstención y línea base de robustez semántica

Fecha local: 29 de noviembre de 2026. Sin llamadas pagadas ni escrituras remotas durante esta auditoría.

## Ejecución demostrada

La pregunta exacta «¿Cómo puedo tramitar mi autorización para vender en la vía pública en Pachacámac?» coincide por SHA-256 con la tercera fila de la bitácora híbrida. Su `request_id` documental es `69fd3be2efebec1b`. El LLM eligió `municipal_documentary`. La pregunta se reformuló, pero solo se conserva el SHA-256 de la consulta enviada al recuperador, no su texto. El historial tenía cero turnos y no había evidencia anterior.

Se generó un embedding y se consultó pgvector. El ranking conservó 95 candidatos; entre los artículos esenciales, el 32 de la Ordenanza 108-2012 quedó en posición 6 (0,699206), el 30 modificado por la 227-2019 en posición 31 (0,581201) y el 31 de la 108-2012 en posición 32 (0,579100). La selección privada incorporó los tres artículos íntegros, con sus IDs y metadatos, en un contexto de **2052/7000 bytes**; SHA-256 `48690a198ad3c03d0f8a9fc0e0a6b479958ad9f6e5f8e21678d14d1f826c81d4`. La recuperación fue `ok`. No faltó la evidencia procedimental seleccionada.

El generador hizo una llamada LLM y terminó con `stop`. Su salida estructurada registró `sufficient_evidence=true` y tres afirmaciones. El validador privado rechazó el borrador con `paraphrase_unsupported`; no hubo respuesta ni citas aprobadas. El texto del borrador y la cita específica que falló **no fueron conservados**, por lo que no puede determinarse cuál de las tres afirmaciones ni qué subregla causó el rechazo real. Tampoco puede calificarse ese rechazo como excesivo solo por el código genérico. El costo observado fue USD 0.00037575 para decisión y USD 0.00232292 para el tramo documental: USD 0.00269867 total.

Una prueba controlada con una línea literal del artículo 31 aceptó una paráfrasis con vocabulario coincidente y rechazó otra que añadía «Debes» sin que esa modalidad apareciera en la cita. Esto demuestra cómo opera el filtro, **no** que el modelo real haya escrito esa frase. Se conserva intacta la política de rechazo. La traza futura diferenciará `term_overlap`, `number_not_quoted`, `example_not_quoted`, `polarity_or_modality` y `permission_scope`, además del índice 0–2 de la afirmación, sin guardar su texto.

## Conjunto independiente de formulaciones

El archivo `tests/rag_v2/fixtures/semantic_paraphrases.json` contiene **8 intenciones × 4 estilos = 32 preguntas** nuevas: formal, coloquial, indirecto y con error ortográfico. No modifica las 18 preguntas históricas. Cada intención registra anclas documentales técnicas, una condición que no debe omitirse y un dato no confirmado. Las anclas existen en los 95 candidatos; son objetivos de recuperación para pruebas, **no aprobación jurídica ni garantía de respuesta completa**.

| Intención | Anclas técnicas | Límite o abstención relevante |
|---|---|---|
| Autorización inicial | 108 art. 31 y 32; 227 art. 30 modificado | La solicitud no autoriza comerciar. |
| Requisitos documentales | 227 art. 30 modificado | TUPA actual no verificado. |
| Renovación | 108 art. 39; 227 art. 5 | Posible conflicto de plazos; revisión humana. |
| Giros comerciales | 227 art. 21 para golosinas | No extender sus condiciones a otros giros. |
| Zonas rígidas | 227 art. 17.4 | Una dirección concreta exige verificación territorial. |
| Sanciones | 227 art. 63 para feria | No extrapolar a otros ámbitos ni inventar montos. |
| Costos y tasas | 108 art. 34 | Sin TUPA vigente no hay monto actual verificable. |
| Venta en espacio público | 227 art. 2; 108 art. 32 | Solicitar no equivale a autorización otorgada. |

Las formulaciones con nombre de lugar, producto, plazo o costo pueden exigir documentación adicional y **no son automáticamente equivalentes** a la pregunta ancla. Los estilos informales y los errores ortográficos no recibieron embeddings nuevos.

## Métricas y alcance

Para **la única consulta real registrada** y tomando los artículos 31, 30 modificado y 32 como anclas técnicas, el ranking vectorial bruto tuvo Recall@3=0, Recall@5=0, Hit@1=0 y MRR=0,1667 (primera ancla en rango 6). Tras la selección privada, los tres artículos quedaron en las tres posiciones: Recall@3=1, Recall@5=1, Hit@1=1 y MRR=1. Estas métricas describen **un solo recorrido**, no la robustez entre paráfrasis ni la calidad de la respuesta final, que fue abstención. Cobertura de artículos esenciales en el contexto: 3/3. Tasa de abstención observada para este recorrido: 1/1; su justificación jurídica no puede determinarse sin el borrador.

Se distinguen cuatro niveles: (A) pruebas deterministas de selección y validación; (B) puntuaciones sintéticas de pruebas portables; (C) la única traza con embeddings reales existentes descrita arriba; (D) embeddings nuevos para las otras 32 preguntas, **no ejecutados**. No se calculan Recall, Hit@1, MRR, consistencia ni tasa de abstención por intención para D porque faltan esas ejecuciones. Reutilizar el vector de la pregunta real para otras formulaciones sería un contrafactual de selector, no recuperación semántica real.

## Cambio y siguiente comprobación

La última abstención no demuestra un defecto de recuperación; los tres pasajes pertinentes sí llegaron al generador. Por ello no se cambió el ranking, el corpus, el prompt, el generador ni el umbral de aceptación. Solo se hizo más específico el diagnóstico **privado** del validador, sin aceptar afirmaciones antes rechazadas. Una evaluación real posterior, con autorización separada y presupuesto preflight, debería escoger un subconjunto de las 32 formulaciones, registrar consulta reformulada, IDs, decisión y submotivo, revisar manualmente citas y comparar respuestas por intención. Hasta entonces no se afirma robustez semántica ni resolución de la abstención.

Validación gratuita ejecutada: suite portable **366 aprobadas, 4 omitidas, 2 deseleccionadas y 2 advertencias**; integración local **89 aprobadas y 2 advertencias**; `pip check` sin errores. Los checksums de los resultados de la evaluación real 04 siguen válidos. El servidor privado escucha solo en `127.0.0.1:8769`. Ninguna de estas pruebas generó embeddings o respuestas facturables.
