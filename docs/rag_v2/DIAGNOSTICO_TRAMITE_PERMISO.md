# Diagnóstico de abstención sobre trámite de permiso

Fecha local: 29 de noviembre de 2026. No se realizaron llamadas a OpenAI ni escrituras en Supabase durante este diagnóstico.

## Identificación y límites de atribución

La frase exacta facilitada, «Quiero saber cómo tramitar mi permiso de comercio ambulatorio», no coincide por SHA-256 con ninguna fila. La ejecución más reciente se identifica por el enlace entre la bitácora conversacional y la documental mediante `request_id=25f011a9b82dac71`; ambos archivos se actualizaron a las 14:36:18 (hora local). Su correspondencia con la consulta relatada es **probable por recencia**, no una identidad textual demostrada. La bitácora conserva hashes y no permite recuperar la pregunta ni la reformulación exactas. No se inventaron esos textos.

| Control | Registro más reciente |
|---|---|
| Decisión estructurada | `municipal_documentary`; historial acotado de 2 turnos; sin evidencia documental previa. |
| Consulta de recuperación | Reformulada: su hash difiere del de la pregunta original. Texto no conservado. |
| Embedding y pgvector | Embedding presente; recuperación `ok`. Ranking vectorial de 95 candidatos; artículo 34 de la Ordenanza 108-2012 en posición 1 (0,723337), artículo 39 en posición 2 (0,711177). |
| Evidencia elegida | Artículos 34, 39 y dos fragmentos del artículo 1 de la Ordenanza 108-2012; cuatro fragmentos, 3714 bytes de contexto. |
| Generación | Una llamada LLM documental; finalización `stop`; borrador estructurado con `sufficient_evidence=false` y cero afirmaciones. No se conserva el texto del borrador. |
| Validación y estado | `insufficient_evidence`, sin fallos de formato, referencia, cita literal ni paráfrasis registrados. Abstención tras generar. |
| Costos | Decisión conversacional USD 0.00065700; tramo documental USD 0.00143960; total de esta ejecución USD 0.00209660. |

Los pasajes elegidos hablan de tasa, renovación y criterios generales; no describen el trámite inicial completo. En el corpus publicado también figuran el artículo 31 de la Ordenanza 108-2012, que enumera presentación, evaluación, pago y emisión, y el artículo 30 modificado por la Ordenanza 227-2019, que enumera documentación. En el ranking real quedaron en posiciones 40 (0,496202) y 27 (0,535456), fuera de los cuatro fragmentos elegidos. Esta evidencia permite atribuir a **selección insuficiente** una causa técnica de contexto incompleto. No permite afirmar que el generador hubiera contestado correctamente con un contexto distinto ni resolver vigencia jurídica sin revisión humana.

Con el ranking de 95 puntuaciones registrado y la pregunta facilitada, una reproducción offline de la selección anterior eligió los mismos cuatro fragmentos. La selección privada ahora prioriza padres jurídicos completos que describen directamente un procedimiento cuando la consulta solicita tramitar, solicitar u obtener. En una prueba controlada coloca los artículos 31 y 30 dentro de cuatro fragmentos, mantiene el catálogo canónico, el filtro de ámbito y el límite de contexto. El recuperador y el plan históricos permanecen intactos. Esta mejora no elimina abstenciones ni certifica que una nueva ejecución real responda.

## Presupuesto

Antes de las correcciones, el libro persistente indicaba USD 0.07977538 reservados y USD 0.02008072 observados, con 20 llamadas de embeddings y 13 LLM. `reserve()` acumulaba el costo máximo antes de HTTP y `settle()` anotaba el uso observado, pero no liberaba el excedente incluso tras una respuesta exitosa. La diferencia es una reserva conservadora acumulada, **no gasto observado**. La implementación privada ahora libera únicamente el excedente de llamadas cuya respuesta y uso fueron confirmados; una llamada fallida o incierta retiene toda su reserva. No se recalcularon ni redujeron reservas anteriores, porque el libro persistente no conserva pruebas suficientes para decidir cuáles son liberables. El límite de USD 0.10 y los contadores de solicitudes siguen vigentes.

## Validación y pendiente

Pruebas dirigidas: 42 aprobadas. Suite portable: 359 aprobadas, 4 omitidas y 2 deseleccionadas; dos advertencias conocidas. La prueba de ranking usa puntuaciones sintéticas, guiadas por el diagnóstico real; no genera embeddings nuevos. Falta comprobar la respuesta del LLM real y la pertinencia jurídica del artículo 31 junto con la modificación de 2019. No se repitió la consulta pagada.
