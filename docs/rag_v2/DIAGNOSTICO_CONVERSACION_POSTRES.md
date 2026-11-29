# Diagnóstico de la conversación observada sobre postres

## Alcance de los registros

Las frases exactas «Explícame qué es un emprendimiento con un ejemplo sencillo» y «¿Y eso se puede vender en la vía pública?» no coinciden por SHA-256 con ninguna de las ocho filas de `.venv/rag_v2_real_queries.jsonl`. Esa bitácora registraba solo consultas documentales. No conserva decisiones generales, historial ni texto de las preguntas. No se puede atribuir a esas dos frases una decisión estructurada, consulta vectorial, evidencia seleccionada, código de rechazo o costo individual.

El presupuesto persistente leído durante la auditoría registraba USD 0.01763837 observados y USD 0.06356269 reservados, con 17 solicitudes de embeddings y 10 LLM. Son totales acumulados, no costos de las dos preguntas. La última fila documental, cuyo hash **no coincide** con la segunda frase, terminó en abstención por `paraphrase_unsupported`: recuperación `ok`, cuatro evidencias seleccionadas, borrador de tres afirmaciones y USD 0.00336974 observados. No prueba que ese haya sido el rechazo de la conversación sobre postres.

## Defectos demostrados y correcciones

La plantilla etiquetaba cualquier respuesta no documental y no simulada como «Conversación local · sin costo». Una respuesta general de GPT cumplía esas condiciones. La etiqueta ahora usa `reason=local_conversation` exclusivamente para lo local y `intent=general_knowledge` para mostrar respuesta con IA y costo de la consulta. El backend sigue exigiendo activación y presupuesto para preguntas no triviales.

La ruta documental podía recibir literalmente una pregunta con «eso» aunque el modelo no hubiera resuelto su referente en `retrieval_query`. Ahora, sin reformulación ni evidencia documental anterior, solicita aclaración antes de recuperar. Cuando el modelo resuelve el ejemplo previo, la pregunta documental incorpora «postres» y pasa por los controles normales de recuperación, cita y abstención. Una prueba con mocks confirma ambos recorridos; no demuestra que GPT real produzca la reformulación correcta ni que el corpus permita autorizar la venta de postres.

En futuras consultas, la nueva bitácora local `.venv/rag_v2_hybrid_queries.jsonl` registrará hashes de pregunta, historial y consulta de recuperación; número de turnos; presencia de evidencia documental previa; decisión estructurada; ruta y estado finales; razón; ID del diagnóstico documental; costo de decisión y costo total. No guardará preguntas, respuestas, historial, fuentes ni credenciales en claro. El ID enlazará la traza documental existente de ranking, selección y validación. No reconstruye ejecuciones pasadas.

El verificador literal, la pertinencia, el presupuesto y la abstención siguen activos. La respuesta parcial solo procede si las afirmaciones quedan sustentadas por citas válidas; este diagnóstico no prueba que exista evidencia suficiente para una respuesta parcial sobre postres.
