# Auditoría funcional del chat real privado RAG v2

Fecha local: 29 de noviembre de 2026. Rama: `feature/rag-v2-langgraph`.

## Alcance y registros anteriores

La auditoría se hizo sin generar embeddings ni respuestas de OpenAI. Se leyeron el registro privado `.venv/rag_v2_real_queries.jsonl`, el presupuesto persistente, el corpus experimental publicado, el plan y el código. El registro antiguo tiene seis filas, sin ID de ejecución ni pregunta en claro. Conserva SHA-256 de la pregunta, estado final y costos, pero **no** conserva consulta reformulada, vector, ranking, puntuaciones, evidencia seleccionada, contexto enviado, respuesta estructurada, código de validación ni traza de LangGraph. Es imposible reconstruir exactamente esas etapas para las llamadas anteriores; ningún borrador del modelo se inventó para este informe.

Los hashes de las dos cadenas exactas facilitadas por el usuario coinciden con las filas 5 y 6. La fila 5 (`consulta que es comercio ambulatorio`) terminó `abstained`, con USD 0.00313718 observados y USD 0.00834764 reservados para esa consulta. La fila 6 (`puedo vender en la calle?`) terminó `abstained`, con USD 0.00254793 observados y USD 0.00658775 reservados. Las frases sociales se atienden localmente en la versión actual; el registro contiene también una fila histórica de `hola` anterior a esa clasificación. Ninguno de estos datos revela por sí solo qué pasaje recuperó OpenAI ni qué JSON produjo el LLM.

## Diagnóstico por etapa

| Etapa | `consulta que es comercio ambulatorio` | `puedo vender en la calle?` |
|---|---|---|
| Clasificación | Documental: coincide por SHA-256 con la fila 5 facturable. | Documental: coincide por SHA-256 con la fila 6 facturable. |
| Recuperación | Embedding y candidatos concretos no conservados; no es posible afirmar IDs ni puntuaciones. | Embedding y candidatos concretos no conservados; no es posible afirmar IDs ni puntuaciones. |
| Selección | No conservada. En el corpus hay candidatos con `comercio` y `ambulatorio`, pero su presencia no prueba que se recuperaran. | No conservada. En el corpus hay pasajes sobre autorización, comercialización y vía pública; no consta cuáles se eligieron. |
| Generación | Hubo costo observado; ni llamada concreta ni borrador JSON quedaron en la traza por consulta. | Igual: el costo no revela el texto generado ni su estado de formato. |
| Validación | Código de rechazo no conservado. El filtro literal podía rechazar la definición del artículo 2 si la cita decía «comercio en la vía pública» en vez de repetir «comercio ambulatorio». Esto es una posibilidad demostrable por código, no el resultado observado de aquella ejecución. | **Bloqueo determinista demostrado:** el filtro exigía dos términos idénticos de `puedo`, `vender`, `calle`. Ninguno de los 95 candidatos publicados contiene más de uno de esos términos; por tanto, ninguna cita del corpus podía superar ese filtro si el modelo llegaba a citarla. Pudo haber también otro fallo previo, no registrado. |
| Resultado | Abstención registrada; etapa exacta desconocida. | Abstención registrada; la antigua regla hacía imposible una respuesta aprobada con ese texto de pregunta y ese corpus. |

La comprobación determinista de términos usa los **95 candidatos publicados** y no vectores hash como prueba de calidad de OpenAI. En el artículo 2 de la Ordenanza 227-2019 existe una línea literal de 295 caracteres que define «Comercio en la vía pública» mediante actividad económica de conductores autorizados, comercialización de bienes o servicios y vía pública. Es una fuente candidata para revisión, pero el registro no demuestra que haya sido recuperada en esas dos consultas. La correspondencia jurídica definitiva entre formulaciones y norma requiere revisión humana.

## Comparación con la evaluación real 04

| Componente | Evaluación 04 | Chat privado antes de esta corrección | Estado tras la corrección |
|---|---|---|---|
| Embeddings y corpus | Modelo fijado, 95 candidatos y plan de 7000 bytes | Mismos componentes, con presupuesto privado persistente | Sin cambio |
| Recuperación y ranking | `ParentRetriever`, pgvector y selección de padres completos | Mismo recorrido para preguntas documentales | Sin cambio; la calidad de recuperación de estas dos preguntas sigue sin medirse en una llamada real |
| Validación de entrada | 18 preguntas del plan | Texto libre y contexto anafórico de sesión | Sin cambios en el plan histórico |
| Generación | Selector de citas literales, 300 tokens máximos | Política ciudadana v1 con afirmaciones y citas separadas, hasta 600 tokens | Política ciudadana v1 conservada |
| Pertinencia de citas | Coincidencia léxica mínima de dos términos | La misma regla aplicada a vocabulario cotidiano; rechazaba sinónimos documentales | Dos señales temáticas con equivalencias explícitas de vocabulario; permiso, costo, renovación o requisitos deben aparecer en la cita cuando la pregunta los solicita |
| Paráfrasis | El grafo histórico devolvía citas, sin redactar explicación ciudadana | Control privado de términos y modalidades con flexiones demasiado literales | Categorías técnicas separadas para paráfrasis, fuente, literalidad y formato; se conservan límites de cifras, negación y obligación |
| Abstención | Por falta de evidencia o fallo del grafo | Fallos técnicos y de formato podían mostrarse como «falta de evidencia» | Los fallos técnicos muestran un error comprensible; la falta de soporte documental mantiene abstención |

La evaluación 04 obtuvo 18/18 **con preguntas fijas y el generador histórico**. No evalúa la nueva política ciudadana ni prueba que estas dos preguntas libres funcionen con OpenAI. No se editaron aquel generador, el plan ni los resultados de las evaluaciones 02–04.

## Correcciones y trazabilidad nueva

Se modificaron `app/rag_v2/private_citizen_generation.py`, `app/rag_v2/private_api.py`, una línea de presentación en `app/web/index.html` y pruebas del chat privado. No se cambió el prompt en esta reparación. Las equivalencias se aplican únicamente al control **privado** de correspondencia entre pregunta, afirmación y cita: `vender`/`venta`/`comercializar`, `calle`/`vía pública`/`espacio público`, y formas de `autorización`/`permiso`, entre otras. Se mantienen al menos dos señales temáticas para preguntas con varios conceptos. Si se pide permiso, costo, renovación o requisitos, la cita debe contener ese concepto; una cita sobre venta y calle por sí sola no basta para responder sobre autorización. El pasaje publicado del artículo 2 supera ahora el control para las dos preguntas fallidas sin alterar sus bytes. Esto **no** garantiza que el recuperador o el LLM lo seleccionen en una ejecución real.

Cada nueva consulta documental privada registra un `request_id` y un diagnóstico local sanitizado en `.venv/rag_v2_real_queries.jsonl`: hashes de pregunta y consulta reformulada, estado, traza, códigos de error, estado de recuperación, IDs y puntuaciones del ranking, IDs recuperados y seleccionados, hash y tamaño del contexto, forma general del JSON del modelo, razón de finalización, presupuesto y costo. No guarda pregunta en claro, vector, texto de evidencias, borrador de respuesta, contraseña ni clave API. Las consultas anteriores no adquieren retrospectivamente estos datos. Un error de proveedor, formato, cita o conexión se presenta como problema técnico; una afirmación sin soporte sigue absteniéndose. El mensaje ciudadano no muestra los códigos internos.

## Pruebas gratuitas y límites

- Suite portable: **322 aprobadas, 4 omitidas, 2 deseleccionadas y 2 advertencias conocidas**.
- Suite de integración local: **89 aprobadas y 2 advertencias conocidas**.
- Las pruebas nuevas cubren las dos preguntas fallidas, definiciones y variaciones sobre vía pública, permiso y costo; comprueban la cita literal del artículo 2 publicado, el rechazo de una cita que no menciona costo o permiso, respuestas sin evidencia, errores técnicos diferenciados y la traza privada sin pregunta en claro.
- `pip check` sin dependencias rotas; `git diff --check` sin errores de espacio (solo aviso de conversión CRLF en un archivo de prueba preexistente). El plan reconstruido coincide exactamente con el guardado: 18 casos, 95 candidatos. Los cuatro manifiestos de checksums de resultados existentes no presentan diferencias.

La recuperación semántica con embeddings de OpenAI y la salida real de GPT para estas dos preguntas **no se han repetido**. Una prueba con mocks verifica las reglas de código, no la calidad del modelo. La validación de paráfrasis sigue siendo un filtro técnico conservador, no una aprobación jurídica. Las citas y respuestas deben revisarse humanamente, en especial en cuestiones de permiso y alcance territorial.

## Procedimiento para la próxima comprobación real

No ejecutar automáticamente. En una nueva sesión privada, comprobar primero TLS público de OpenAI, `sslmode=verify-full`, identidad del plan, corpus, presupuesto disponible y `RAG_ENGINE=legacy`. Tras **autorización expresa para una sola consulta facturable**, enviar una de las preguntas fallidas desde `http://127.0.0.1:8769/experimental/original` y anotar el `request_id` devuelto por el backend. Leer la nueva fila local correspondiente y determinar si llegó a recuperación, qué candidatos se ordenaron y seleccionaron, qué forma produjo el LLM, qué validación decidió el estado y cuánto costó. Revisar manualmente la cita y la explicación. No repetir ni ampliar la prueba sin autorización adicional.
# Actualización: arquitectura híbrida privada

Se añadió un grafo LangGraph privado con rutas `conversation`, `general_knowledge`, `municipal_documentary`, `follow_up` y `clarification`. La ruta general emplea una única llamada guardada y JSON estructurado; no usa embeddings ni pgvector. Las preguntas municipales siguen usando el grafo documental, selección de evidencia, citas literales y abstención. Un resultado general que contiene indicadores de reglas municipales se rechaza. La sesión guarda ocho mensajes breves como contexto, y evidencia validada por separado; el reinicio borra ambos. No se tocó el generador ni los planes de evaluación histórica.

Pruebas ejecutadas: suite portable 343 aprobadas, 4 omitidas, 2 deseleccionadas; integración local 89 aprobadas. `pip check` sin errores. Estas comprobaciones usan mocks y validan rutas de código, no la calidad semántica del modelo. Sigue pendiente revisar con autorización una consulta real general y una documental, sus costos y su fundamentación jurídica.

## Corrección LLM-first del enrutamiento (29 de noviembre de 2026)

La regla anterior trataba cualquier mensaje que comenzara por «explícame» como simplificación de una respuesta previa y pedía aclaración si no existía evidencia anterior. Por eso una pregunta completa sobre emprendimiento podía recibir «¿A qué te refieres?». Otra regla interpretaba el «y» inicial como seguimiento obligatorio; sin pregunta documental anterior, `resolve_followup` rechazaba incluso «¿Y puedo vender en la calle?». El código actual no contiene una definición fija de emprendimiento: la supuesta respuesta local observada para «Osea qué es un emprendimiento» no puede atribuirse a una rama local concreta sin registro de aquella respuesta.

Ahora solo los saludos y expresiones sociales exactas y las preguntas breves sin referente evidente usan una ruta gratuita. Los demás mensajes pasan por una decisión JSON del LLM: respuesta general, recuperación documental, seguimiento con evidencia validada o aclaración. La llamada puede responder directamente a una pregunta general, sin segunda llamada. Si elige RAG, la generación documental requiere otra llamada y la recuperación requiere embeddings. El backend fuerza la ruta documental cuando una respuesta general intenta contestar una solicitud municipal específica. Una reformulación documental corta puede incorporar el tema de la sesión; los datos previos no se convierten en evidencia. El presupuesto persistente y las citas literales permanecen vigentes.

Suite portable: 352 aprobadas, 4 omitidas, 2 deseleccionadas; integración local: 89 aprobadas. Una prueba visual de los tres mensajes originales usó respuestas sintéticas y cero llamadas a OpenAI. La pertinencia real de la decisión y la calidad de las respuestas siguen sin verificarse con GPT real; una reformulación errónea o una consulta mixta pueden requerir revisión humana. El detector final de solicitudes municipales es una barrera conservadora y no sustituye interpretación jurídica.
