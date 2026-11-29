# Reparación controlada de respuestas documentales privadas

Fecha local: 29 de noviembre de 2026. Esta corrección no modifica el generador histórico, el recuperador, el corpus, el evaluador ni los resultados reales.

## Motivo y alcance

La consulta real `69fd3be2efebec1b` recuperó los artículos 31, 30 modificado y 32; el modelo produjo tres afirmaciones y el validador registró `paraphrase_unsupported`. El borrador original no está disponible: no sabemos cuál afirmación falló ni si una reformulación habría sido correcta. La reparación nueva solo podrá medirse en una ejecución posterior. No se inventa el texto de aquella salida.

El validador privado exige referencia conocida, cita literal y pertinente, solapamiento de vocabulario o conceptos, cifras citadas y correspondencia de negación, obligación, permiso y prohibición. Antes, un rechazo de una sola afirmación abortaba todas. Ahora se inspeccionan por separado las afirmaciones de un borrador válido. La reparación es elegible únicamente si **todas** las citas están verificadas y los rechazos son `term_overlap` o `modality` —redacción o modalidad no presente en la cita—. El borrador con cifras no citadas, ejemplo sin fuente, negación o prohibición no citada, permiso de alcance diferente, cita inventada, referencia desconocida o formato incorrecto se rechaza de inmediato.

## Mecanismo privado

Se permite **una** segunda llamada LLM como máximo, con la misma pregunta y el mismo contexto ya recuperado; no se vuelve a generar embedding ni a consultar pgvector. La instrucción de reparación pide reescribir solo las afirmaciones. El backend exige que el resultado conserve la cantidad y orden de afirmaciones, cada `source_id` y cada `quote` byte por byte. Rechaza además una reparación que suprima negaciones, excepciones o condiciones explícitas presentes en su cita. Vuelve a ejecutar la validación completa de literalidad, cifras, modalidad, pertinencia y referencias. Si algo falla, conserva la abstención. No se acepta una respuesta parcial: no hay regla técnica suficiente para garantizar que omitir una afirmación no omita una condición jurídica esencial.

La llamada adicional usa el mismo recurso `GuardedChatResource`, sin reintentos de transporte. Antes de llamarlo, `PersistentRunBudget.can_reserve()` lee el libro sin mutarlo; el recurso vuelve a reservar de forma autoritativa justo antes de HTTP. Si falta presupuesto, no se envía la reparación. El límite adicional es **16 000 tokens de entrada reservados de forma conservadora y 600 de salida**. Con las tarifas fijadas de USD 0,75 y USD 4,50 por millón, la reserva adicional máxima es **USD 0,0147**. El costo observado solo puede conocerse después de una respuesta real; no se aumentó el límite aplicativo de USD 0,10.

La bitácora sanitizada futura añade número de afirmaciones iniciales y reparadas, índices y submotivos rechazados, indicador de intento de reparación, resultado de revalidación y número de llamadas. Conserva `request_id`, estado y costos existentes. No guarda texto de preguntas, afirmaciones, citas, fuentes ni credenciales. Los fallos de proveedor o formato no disparan otro intento.

## Pruebas y límites

Los mocks cubren respuesta válida sin reparación; paráfrasis reparada con la misma cita; obligación no sustentada; plazo inventado; negación; referencia y cita falsas; reparación aún inválida; condición negativa omitida; presupuesto insuficiente; formato incorrecto; fallo de transporte; y un borrador mixto que solo puede responder si **todas** las afirmaciones se revalidan. Suite portable: **382 aprobadas, 4 omitidas, 2 deseleccionadas y 2 advertencias**. Integración local: **89 aprobadas y 2 advertencias**. `pip check` sin errores. Los checksums del plan y del resultado de evaluación real 04 siguen válidos.

Estos resultados demuestran los controles de código con datos sintéticos. No demuestran que el modelo real genere una reparación útil para la consulta original, ni que una respuesta final sea jurídicamente pertinente. Una próxima comprobación real requiere autorización específica, presupuesto disponible y revisión humana de las citas y de cada afirmación.
