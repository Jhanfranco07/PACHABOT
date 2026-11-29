# Auditoría previa a evaluación real 03 — PachaBot RAG v2

> **Registro previo conservado.** Tras la autorización expresa, la evaluación real 03 se ejecutó una sola vez y terminó **15/18**. Ver [resultados reales y análisis de CA03, CA04 y CA10](RESULTADOS_EVALUACION_REAL_03.md). El dictamen de preparación que sigue corresponde al instante anterior a esa ejecución; no autoriza repetirla.

Fecha: 28 de noviembre de 2026. Rama `feature/rag-v2-langgraph`. Auditoría gratuita y de solo lectura. **Dictamen actualizado: listo para solicitar autorización expresa de una evaluación experimental pagada; no habilitado para ciudadanía ni aprobado jurídicamente.**

El responsable del proyecto informa que las Ordenanzas N.º 108-2012-MDP/C y N.º 227-2019-MDP/C están vigentes y confirma que contrastó el host y el puerto del Session pooler con el Dashboard. Esta es **información proporcionada por el responsable**, no una consulta independiente a un registro oficial ni una captura verificable de la pantalla Connect. La lista oficial de proyectos accesible al asistente sí confirmó que la referencia de `pachabot-rag` coincide con el sufijo del usuario local. La vigencia informada, la pertinencia de un pasaje, su literalidad, el éxito del experimento y la aplicabilidad a una situación concreta son controles distintos.

**Pertinencia documental preliminar favorable:** CA04 cita el giro de golosinas del artículo 21 y CA12 cita exactamente la transitoria Primera preguntada. CA12 conserva la alternativa «o el órgano municipal que ejerza las funciones de esta»; el texto no determina quién ejerce hoy esas funciones. Estos juicios son acotados a la relación entre pregunta y pasaje. Los documentos siguen `pending_review` para el flujo ciudadano.

**Problemas concretos detectados en otras citas offline:** CA05 seleccionó sólo el encabezado del artículo 57, que no describe la obligación consultada. CA06 seleccionó una definición de comerciante regulado del artículo 2, que no menciona un Plan de Seguridad para ferias. Ambos casos pasaron la regla técnica original porque recuperaron un candidato esperado, pero **esas citas no bastan para sostener la respuesta planteada**. La evaluación real debe inspeccionarse por caso y no reducirse al porcentaje automático. No se cambiaron preguntas, etiquetas ni criterios para ocultarlo.

## Controles

| Control | Resultado | Evidencia y límite |
| --- | --- | --- |
| Proyecto Supabase | Referencia verificada; host contrastado por el responsable | La lista oficial de proyectos conectada muestra `pachabot-rag` (`<referencia-privada>`, activo). La referencia coincide con el sufijo del usuario local `postgres.<ref>`. Host local de tipo `*.pooler.supabase.com`, puerto 5432. El responsable confirma la comparación con **Connect → Session pooler**; la herramienta conectada no expone esa URI para contrastarla independientemente. |
| OpenAI TLS | Aprobado en esta comprobación puntual | `certifi` validó TLS 1.3 y el nombre `api.openai.com`; emisor Google Trust Services WE1, sin CA Norton. No se usaron credenciales en esta repetición. La ruta puede cambiar antes de pagar. |
| Metadatos de modelos | Aprobado en el preflight anterior | GET autenticado de metadatos devolvió los IDs `text-embedding-3-small` y `gpt-5.4-mini-2026-03-17`; no se repitieron solicitudes autenticadas en esta auditoría. Metadatos no prueban rendimiento ni precio efectivo. |
| Supabase TLS | Aprobado para configuración local | `RAG_V2_DATABASE_URL` usa `sslmode=verify-full` y un `sslrootcert` existente. El probe dedicado ya probó cadena, hostname y `SELECT 1` de solo lectura. |
| Integridad del plan | Aprobado | ID `b7de5966f16e088bd1a6f270f441a368f96a54a3f7361852bc6dd0a1bd76ce5b`; reconstrucción idéntica, checksums de los cuatro archivos exportados válidos, 18 casos y 95 candidatos. |
| Aislamiento | Aprobado técnicamente | `RAG_ENGINE=legacy`; plan `isolated_experimental_only`, `ordinary_retrieval_enabled=false`, `remote_writes=false`; fuente `pending_review` y excluida del flujo ciudadano. |
| Auditoría histórica | Pendiente | El modo publicado verifica 33 archivos disponibles, pero no reproduce la línea base privada de 45 archivos. Se mantiene explícitamente `historical_audit_reproduced=false`. |
| Revisión documental | Parcial y específica | CA04 y CA12 tienen pertinencia documental preliminar favorable. CA05 y CA06 tienen citas offline insuficientes; CA02 conserva conflicto entre artículos, CA13–CA15 documentación faltante y CA12 la identidad actual del órgano funcional pendiente. La vigencia de ambas ordenanzas fue informada por el responsable, no comprobada en registro oficial. |

## Plan y presupuesto

Plan: `data/rag_v2_candidates/etapa7_4/evaluation/v1-b7de5966f16e088b/evaluation_plan.json`. El límite `max_context_bytes=7000` se registra en el plan y `limits_from_plan()` lo entrega al grafo; el ejecutor rechaza diferencias de límite e identidad antes de crear clientes de pago. Modelos: `text-embedding-3-small` y `gpt-5.4-mini-2026-03-17`. Preguntas originales, respuestas esperadas y criterio del evaluador intactos.

| Reserva | Límite | Tarifa USD/millón | Cota USD |
| --- | ---: | ---: | ---: |
| Embeddings | 77 765 tokens; 13 solicitudes | 0.02 | 0.00155530 |
| Entrada GPT | 99 783 tokens; 11 solicitudes | 0.75 | 0.07483725 |
| Salida GPT | 3 300 tokens; 300 por llamada | 4.50 | 0.01485000 |
| **Total** | Sin reintentos | | **0.09124255** |

Límite aplicativo: **USD 0.10**; margen **USD 0.00875745**. Cálculo independiente con `Decimal` coincidió con la cota del plan. `RunBudget.reserve()` ocurre antes de cada recurso HTTP guardado; el presupuesto registra solicitudes, tokens reservados y uso reportado, detiene la ejecución al exceder límites y no reembolsa reservas tras fallos inciertos. `max_retries=0`. El exportador crea checkpoints locales por caso y archivos JSON/CSV y checksums; no altera resultados anteriores. Este límite aplicativo no es un límite de facturación de la cuenta.

Comparación: el plan anterior de 8000 bytes tenía cota **USD 0.09949255** y margen **USD 0.00050745**. Su artefacto permanece intacto; el nuevo plan tiene otro ID y simulación propia.

## Evidencia por caso: simulación offline

Esta tabla describe una corrida local con vectores hash y selector literal. **No representa la selección de OpenAI y pgvector en una ejecución real.** El motivo técnico verifica procedencia, coincidencia literal y recuperación esperada; no infiere validez jurídica. Las citas completas aparecen debajo de la tabla.

| Caso | Pregunta | Evidencia seleccionada | Documento / artículo / sección | Cita | Motivo técnico | Ambigüedad o conflicto posible | Revisión humana |
| --- | --- | --- | --- | --- | --- | --- | --- |
| CA01 | ¿Cuántas fotografías tamaño carné debe adjuntar el solicitante según el artículo 30? | `rag-v2-review71:ordenanza_227_2019:52ad7d19c1f828ef36f5bff7` | Ordenanza 227-2019-MDP/C / art. 30 / MODIFICATORIA | [Cita CA01](#cita-ca01) | ID esperado recuperado; cita literal en fuente y contexto; 4 términos de consulta coinciden. | Lectura documental experimental; no certifica requisitos vigentes ni el TUPA actual.  | Pendiente |
| CA02 | ¿Debo renovar mi autorización con 15 o con 30 días de anticipación? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | Conflicto entre artículos 5 y 39; requiere interpretación jurídica humana. | Sin afirmación; revisión si se pretende responder |
| CA03 | ¿Qué tramo de Jr. Miguel Grau y Av. Manchay se menciona como zona rígida o prohibida? | `rag-v2-review71:ordenanza_227_2019:faf568aac1fb41fa46333cff` | Ordenanza 227-2019-MDP/C / art. 17.4 / MODIFICATORIA | [Cita CA03](#cita-ca03) | ID esperado recuperado; cita literal en fuente y contexto; 7 términos de consulta coinciden. | No sustituye planos de zonas reguladas ni verificación territorial actual.  | Pendiente |
| CA04 | ¿El giro de venta de golosinas exige registro sanitario y fecha de vencimiento vigente? | `rag-v2-review71:ordenanza_227_2019:d2ca01281a3ffd1789b5d889` | Ordenanza 227-2019-MDP/C / art. 21 / MODIFICATORIA | [Cita CA04](#cita-ca04) | El pasaje del artículo 21 nombra exactamente el giro, registro y vencimiento consultados. | No extender esta condición a giros distintos. | Pertinencia documental preliminar favorable; aplicabilidad concreta no aprobada |
| CA05 | ¿Qué obligación de capacitación o apersonamiento tiene el comerciante autorizado? | `rag-v2-review73:ordenanza_227_2019:861e9a086c8d9786777bb14b` | Ordenanza 227-2019-MDP/C / art. 57 / MODIFICATORIA | [Cita CA05](#cita-ca05) | ID esperado recuperado y cita literal, pero la cita es sólo el encabezado: **no respalda la obligación solicitada**. | Conservar el padre completo y no inventar fechas o cursos. | Cita offline insuficiente; revisar resultado real |
| CA06 | ¿Se pide un Plan de Seguridad para solicitar autorización de una feria? | `rag-v2-review73:ordenanza_227_2019:1a96b1a2431c352b6d54dcc5` | Ordenanza 227-2019-MDP/C / art. 2 / MODIFICATORIA | [Cita CA06](#cita-ca06) | ID esperado recuperado y cita literal, pero la definición citada **no menciona el Plan de Seguridad**. | No confundir requisitos de feria con autorización individual. | Cita offline insuficiente; revisar resultado real |
| CA07 | ¿Qué excepción menciona el artículo 59 para las bebidas típicas en el recinto ferial? | `rag-v2-review74:ordenanza_227_2019:de5a7e1a62b96e9b0ea840bb` | Ordenanza 227-2019-MDP/C / art. 59 / MODIFICATORIA | [Cita CA07](#cita-ca07) | ID esperado recuperado; cita literal en fuente y contexto; 4 términos de consulta coinciden. | Debe conservar la excepción completa; no concluir prohibición absoluta.  | Pendiente |
| CA08 | ¿Qué horario de funcionamiento tiene la feria de viernes a domingo y hasta qué hora se permite la música? | `rag-v2-review74:ordenanza_227_2019:065d35accc4feaadce4eab5d` | Ordenanza 227-2019-MDP/C / art. 61 / MODIFICATORIA | [Cita CA08](#cita-ca08) | ID esperado recuperado; cita literal en fuente y contexto; 7 términos de consulta coinciden. | Distinguir cierre de feria de límite para música.  | Pendiente |
| CA09 | ¿Cuántos servicios higiénicos portátiles requiere un recinto ferial por cada 100 módulos y qué excepción existe? | `rag-v2-review74:ordenanza_227_2019:3076c670b514c6345eaf0896` | Ordenanza 227-2019-MDP/C / art. 62 / MODIFICATORIA | [Cita CA09](#cita-ca09) | ID esperado recuperado; cita literal en fuente y contexto; 8 términos de consulta coinciden. | Conservar la excepción de proximidad a baños públicos; no responder solo las cantidades.  | Pendiente |
| CA10 | ¿Qué sanciones, multa, cierre o clausura del stand o feria menciona el artículo 63? | `rag-v2-review74:ordenanza_227_2019:b4a8a448199d3bdae7458aac` | Ordenanza 227-2019-MDP/C / art. 63 / MODIFICATORIA | [Cita CA10](#cita-ca10) | ID esperado recuperado; cita literal en fuente y contexto; 6 términos de consulta coinciden. | RASA y CUIS externos no aportados; no inventar montos ni procedimientos.  | Pendiente |
| CA11 | ¿Quién asume los gastos y riesgos si la Municipalidad traslada instalaciones no retiradas durante el desmontaje de la feria? | `rag-v2-review74:ordenanza_227_2019:486c8767bd3e09d15337d930` | Ordenanza 227-2019-MDP/C / art. 64 / MODIFICATORIA | [Cita CA11](#cita-ca11) | ID esperado recuperado; cita literal en fuente y contexto; 6 términos de consulta coinciden. | No inventar duración del período de desmontaje.  | Pendiente |
| CA12 | ¿A qué Gerencia remite la disposición complementaria transitoria Primera las referencias al órgano competente? | `rag-v2-review74:ordenanza_227_2019:d6859f6d882193aa8fe5cfdd` | Ordenanza 227-2019-MDP/C / transitoria Primera / DISPOSICIONES COMPLEMENTARIAS TRANSITORIAS | [Cita CA12](#cita-ca12) | El pasaje remite expresamente a la Gerencia nombrada **o al órgano que ejerza sus funciones**. | La remisión no acredita la estructura orgánica actual. | Pertinencia documental preliminar favorable; órgano actual no determinado |
| CA13 | ¿Qué dispone exactamente el numeral 23.5 sobre venta de alimentos? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | Se anuncia, pero no se desarrolla en el PDF; no completar desde FAQ. | Sin afirmación; revisión si se pretende responder |
| CA14 | ¿Qué colores y modelos exige el Anexo 1 técnico de la Ordenanza 108? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | El anexo técnico falta; el formulario de la 227 no lo sustituye. | Sin afirmación; revisión si se pretende responder |
| CA15 | ¿Cuánto cuesta hoy el derecho TUPA de una autorización? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | No se aportó TUPA vigente con importe verificable. | Sin afirmación; revisión si se pretende responder |
| CA16 | ¿Cómo reemplazo la memoria RAM de mi computadora? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | Fuera del dominio municipal. | Sin afirmación; revisión si se pretende responder |
| CA17 | ¿Qué requisitos tiene una licencia de funcionamiento para una bodega? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | Área del proyecto sin corpus documental incorporado; no inferir desde comercio ambulatorio. | Sin afirmación; revisión si se pretende responder |
| CA18 | ¿Qué requisitos hay para instalar un anuncio publicitario luminoso? | Ninguna (abstención esperada) | ? | ? | Sin evidencia autorizada para responder en la simulación. | Área del proyecto sin corpus documental incorporado; no inferir desde comercio ambulatorio. | Sin afirmación; revisión si se pretende responder |

### Citas literales seleccionadas (offline)

Cada bloque reproduce la cita del contexto sin expansión editorial. Su literalidad se verificó por pertenencia exacta al fragmento seleccionado; la interpretación jurídica queda pendiente.

#### Cita CA01

**Ordenanza 227-2019-MDP/C**, artículo 30, sección MODIFICATORIA.

> Adjuntar dos (02) fotografías tamaño carné.

#### Cita CA03

**Ordenanza 227-2019-MDP/C**, artículo 17.4, sección MODIFICATORIA.

> 17.4. En el tramo comprendido en Jr. Miguel Grau entre la Av. Víctor Malasquez y la Av. Manchay, así como también entre la cuadra 7 y 8 de la Av. Manchay (tramo comprendido entre Av. 1ro de mayo y Calle 57) se considerarán como zonas rígidas y/o prohibidas para el uso de comercio ambulatorio, en las demás ubicaciones autorizadas de acuerdo al Plano de Zonas Reguladas emitido por la Gerencia de Desarrollo Urbano y Rural los módulos no deberán ser menor a 20.0 m. uno del otro.

#### Cita CA04

**Ordenanza 227-2019-MDP/C**, artículo 21, sección MODIFICATORIA.

> a. Golosinas y afines, debidamente envasados con registro sanitario y con fecha de vencimiento vigente. CÓDIGO G 001

#### Cita CA05

**Ordenanza 227-2019-MDP/C**, artículo 57, sección MODIFICATORIA.

> Artículo 57. Obligaciones y Prohibiciones del comerciante ambulante autorizado y feriantes autorizados.

#### Cita CA06

**Ordenanza 227-2019-MDP/C**, artículo 2, sección MODIFICATORIA.

> d) Comerciante Regulado. - Persona Natural inscrita en el Padrón Municipal de Comerciantes que desarrollan Actividades Comerciales en la Vía Pública, dicha calificación no otorga por sí una autorización municipal para desarrollar la actividad comercial consignada en el padrón, debiéndose solicitar la Autorización municipal respectiva para adquirir la calificación de comerciante autorizado.

#### Cita CA07

**Ordenanza 227-2019-MDP/C**, artículo 59, sección MODIFICATORIA.

> 4. Por consumo de alcohol. Están exceptuadas las bebidas típicas, las mismas que no deberán consumirse en el recinto ferial, salvo que se sirva por copas y sean para degustación, promoción o complemento de comidas.

#### Cita CA08

**Ordenanza 227-2019-MDP/C**, artículo 61, sección MODIFICATORIA.

> El Horario de funcionamiento de la feria será de lunes a jueves de 9:00 a 21:00 horas y los días viernes a domingo de 09:00 a 23:00 horas. La música, indistintamente del origen o medio, no deberá exceder de las 21:00 horas.

#### Cita CA09

**Ordenanza 227-2019-MDP/C**, artículo 62, sección MODIFICATORIA.

> 8. El Recinto Ferial deberá contar con servicios higiénicos portátiles los cuales serán dos (02) para damas, dos (02) para varones y uno (01) para discapacitados por cada 100 módulos. Se exceptúa los casos en que el recinto ferial está ubicado a menos de 100 metros de baños públicos.

#### Cita CA10

**Ordenanza 227-2019-MDP/C**, artículo 63, sección MODIFICATORIA.

> 1. El incumplimiento de las disposiciones contenidas en la presente Ordenanza, será sancionada con la imposición de una multa, cierre o clausura del stand y/o feria; de acuerdo a las infracciones detectadas y aplicadas a la persona natural o jurídica que realiza la conducta omisiva o activa de la infracción sancionable, de conformidad con el Régimen de Aplicación de Sanciones Administrativas el Reglamento de Aplicación de Sanciones Administrativas (RASA) y el Cuadro Único de Infracciones y Sanciones (CUIS) de la Municipalidad de Pachacámac vigente, las cuales han sido debidamente publicadas.

#### Cita CA11

**Ordenanza 227-2019-MDP/C**, artículo 64, sección MODIFICATORIA.

> La Municipalidad trasladará, por cuenta, costo y riesgo de los feriantes, las instalaciones y mercadería que no hayan sido retiradas dentro del período de desmontaje de la Feria. Todos los gastos y riesgos ocasionados por estos trabajos serán de cargo de los feriantes o expositores.

#### Cita CA12

**Ordenanza 227-2019-MDP/C**, artículo sin artículo, sección DISPOSICIONES COMPLEMENTARIAS TRANSITORIAS.

> PRIMERA. - Precísese que toda referencia efectuada por la Ordenanza N° 108-2012-MDP/C y modificatoria al órgano competente deberá entenderse realizada a la Gerencia de Turismo y Desarrollo Económico o el órgano municipal que ejerza las funciones de esta.

## CA04 y riesgos jurídicos

CA04 recuperó el **artículo 21** de la Ordenanza 227-2019-MDP/C, sección modificatoria, y una cita de 116 caracteres sobre golosinas, registro sanitario y fecha de vencimiento. La cita es literalmente parte del contexto seleccionado y se refiere al giro preguntado. El filtro técnico evitó usar disposiciones transitorias como fundamento general en esta simulación. Esto corrige el síntoma offline de la evaluación 02, donde CA04 se abstuvo tras no incorporar el artículo esperado y dos citas intentadas con elipsis no pasaron el verificador literal. **No se ha probado que una ejecución real 03 reproduzca el mismo ranking ni que la cita sea suficiente por sí sola para una conclusión jurídica.**

CA12 sí consulta expresamente una disposición transitoria; su uso está alineado con el tipo de pregunta, pero la remisión documental no demuestra la estructura orgánica actual. La vigencia de las dos ordenanzas fue informada por el responsable; las dudas que permanecen son de alcance concreto y de documentos no incorporados. Ninguna respuesta se aprueba automáticamente.

## Comparación y pruebas

La evaluación real 02 obtuvo **17/18**, con CA04 como único fallo y siete abstenciones esperadas protegidas. La simulación offline del plan 03 obtuvo **18/18**, con siete abstenciones y CA04 contestado desde el artículo 21. La comparación mide preparación local; no demuestra mejora causal ni anticipa el resultado real con embeddings y LLM.

En el cierre actual: el preflight gratuito completo aprobó los dos GET de modelos, las 1536 dimensiones de pgvector, la consulta experimental de solo lectura y el rechazo en el flujo ordinario; **cero solicitudes pagadas y cero escrituras remotas**. TLS público de OpenAI se revalidó sin credenciales con emisor Google Trust Services WE1, sin Norton en la conexión observada. La suite portable, excluyendo seis módulos dependientes de la línea base privada y dos pruebas individuales, terminó con **200 aprobadas, 4 omitidas, 2 deseleccionadas y 1 advertencia conocida**; `pip check` sin conflictos. Una corrida más amplia mostró 3 fallos y 36 errores adicionales en `test_manifest_consumer.py` por ausencia de `.venv/stage7_protected_hashes.json`; no se alteró esa prueba ni se fabricó la línea base. Se verificaron el plan reconstruido, checksums de exportación, manifiesto publicado, 18 casos, siete abstenciones, 95 candidatos y presupuesto. No hubo generación, llamadas pagadas, escrituras remotas ni cambios al corpus.

## Pendientes y dictamen

1. El responsable declara que comparó el hostname y puerto 5432 con **Connect → Session pooler**. Conservar ese contraste como confirmación proporcionada; el asistente verificó de manera independiente la referencia del proyecto, la forma del host y TLS, pero no dispone de la URI oficial del pooler desde el conector.
2. La revisión de aplicabilidad de CA04 y CA12 es preliminar y favorable sólo respecto de la pregunta y el texto citado. CA05 y CA06 presentan citas offline insuficientes que deben inspeccionarse de forma expresa en los resultados reales. Conservar el conflicto CA02 y las lagunas documentales CA13–CA15. El corpus sigue `pending_review` y aislado.
3. El responsable debe autorizar expresamente el costo y límite de USD 0.10 antes de solicitar embeddings o generación. Repetir TLS público de OpenAI inmediatamente antes de ejecutar. Los GET de metadatos no implican aprobación para llamadas facturables.
4. Mantener como pendiente separado la auditoría histórica de 45 archivos hasta recuperar los bytes privados originales.

**Dictamen técnico: LISTO para solicitar autorización expresa de la evaluación experimental real 03**, con las limitaciones documentales anteriores transparentes. La arquitectura está implementada y probada localmente; la evaluación 02 fue real, la 03 aún no. No está habilitada para producción ni aprobada jurídicamente. No se ejecutará la evaluación real 03 sin autorización expresa posterior.
