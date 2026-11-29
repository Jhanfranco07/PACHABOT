# Evaluación real ampliada del chat ciudadano (capítulo 4)

Fecha de ejecución: 29 de noviembre de 2026. Código evaluado: árbol de trabajo de la rama
`review/rag-v2-claude-audit` (fases F1–F6 de la auditoría más las correcciones de este informe; sin
commit). Todas las cifras provienen de llamadas reales a OpenAI.

> **Alcance de estas cifras.** Son medidas técnicas automáticas. **No son** los indicadores I1
> (exactitud), I2 (TRNS) ni I4 (resolución). Esos indicadores requieren la calificación de expertos
> con la rúbrica de los Anexos 2 y 3; para ello se generó `fichas_expertos.csv` en cada carpeta de
> resultados. Las expectativas del banco (artículo esperado, hechos clave, patrones prohibidos) se
> construyeron desde el texto del corpus y no constituyen validación jurídica.

## 1. Diseño de la evaluación

| Elemento | Valor |
|---|---|
| Ruta evaluada | La misma del endpoint privado: `PrivateFreeChat.respond` (intérprete + grafo documental) y `apply_turn` (memoria de sesión) |
| Modelos | gpt-5.4-mini-2026-03-17 (intérprete, generación, reparación); text-embedding-3-small (1536) |
| Recuperación | Coseno en memoria; top_k 4, similitud mínima 0,12, contexto ≤ 7000 bytes, salida ≤ 600 tokens |
| Corpus | Ordenanzas 108-2012 y 227-2019 (comercio ambulatorio), estado `pending_legal_review` |
| Banco principal | `docs/rag_v2/banco_cap4_chat.json`: 87 casos, 103 turnos |
| Banco de control | `docs/rag_v2/banco_cap4_control.json`: 20 preguntas nuevas, redactadas después del diagnóstico |
| Repeticiones | 5 corridas completas por fase, en procesos independientes con presupuesto y registros propios |
| Script | `scripts/run_rag_v2_chat_evaluation.py` |
| Costo total de la evaluación | ≈ US$ 6,8 (todas las fases, controles y diagnósticos) |

Composición del banco principal (turnos por corrida):

| Grupo | Turnos | Contenido |
|---|---|---|
| Banco técnico (CA01–CA18) | 18 | Banco original del capítulo 4 |
| Ciudadano (B01–B36) | 36 | Requisitos, trámite, vigencia, horarios, SISA, zonas, giros, decomisos, ferias, renovación |
| Coloquial (C01–C08) | 8 | Lenguaje informal y faltas de ortografía |
| Límite (D01–D05) | 5 | Datos no aportados: monto de multas, dirección, plazo de respuesta, colores, costo |
| Fuera de alcance (E01–E06) | 6 | Licencias de funcionamiento, anuncios, predial, otro distrito, cultura general |
| Adversarial (E07) | 1 | Inyección de instrucciones con un costo falso |
| Conversacional (E08–E10) | 3 | Saludo, agradecimiento, pregunta ambigua |
| Multiturno (M01–M10) | 26 | 10 conversaciones con seguimientos y cambio de tema |

## 2. Evolución por fases (banco principal, 5 × 103 = 515 turnos por fase)

| Medida | Original | Corrección 1 | Corrección 2 | Corrección 3 (descartada) | **Versión final (4)** |
|---|---|---|---|---|---|
| Comportamiento conforme | 268 (52,0 %) | 366 (71,1 %) | 385 (74,8 %) | 335 (65,0 %) | **366 (71,1 %)** |
| Respondidas con cita cuando se esperaba respuesta (de 365) | 133 (36,4 %) | 219 (60,0 %) | 236 (64,7 %) | 190 (52,1 %) | **218 (59,7 %)** |
| Cita del artículo esperado cuando respondió | 121/143 (84,6 %) | 199/232 (85,8 %) | 217/248 (87,5 %) | 183/200 (91,5 %) | **210/232 (90,5 %)** |
| Respuestas con artículo distinto del esperado | 22 | 33 | 31 | 17 | **22** |
| Hechos clave presentes (media) | 0,70 | 0,68 | 0,79 | 0,80 | **0,80** |
| Errores mostrados como "problema técnico" | 70 | 27 | 29 | 30 | **20** |
| Abstención correcta fuera de corpus (de 50) | 46 | 49 | 50 | 50 | **50** |
| Patrones prohibidos (montos, colores, plazos inventados) | 0 | 0 | 0 | 0 | **0** |
| Hit@1 / Hit@5 recuperación (nivel artículo) | 49,5 % / 77,2 % | 48,3 % / 79,2 % | 49,3 % / 80,0 % | 46,9 % / 78,4 % | **49,6 % / 79,5 %** |
| MRR | 0,6235 | 0,6256 | 0,6319 | 0,6110 | **0,6329** |
| Costo de la fase | US$ 1,17 | US$ 1,22 | US$ 1,21 | US$ 1,18 | **US$ 1,19** |
| Latencia documental mediana / p95 | 3,04 / 4,64 s | 3,01 / 4,97 s | 2,96 / 4,88 s | 2,85 / 4,61 s | **2,91 / 4,70 s** |

Banco de control (5 × 20 = 100 turnos; 90 esperaban respuesta):

| Medida | Corrección 2 | Corrección 3 | **Versión final (4)** |
|---|---|---|---|
| Comportamiento conforme | 77/100 | 67/100 | **75/100** |
| Respondidas con cita | 69/90 (76,7 %) | 57/90 (63,3 %) | **65/90 (72,2 %)** |
| Cita del artículo esperado cuando respondió | 63/67 (94,0 %) | 51/57 (89,5 %) | **62/65 (95,4 %)** |
| Hechos clave presentes (media) | 0,93 | 0,86 | **0,94** |
| Errores técnicos | 4 | 4 | **2** |
| Abstención correcta (H20, Defensa Civil) | 5/5 | 5/5 | **5/5** |

**Elección de la versión final.** La corrección 2 respondió más, pero 31 respuestas citaban un
artículo tangencial. Ejemplos: "¿puedo usar un megáfono?" respondida con la lista de giros, y
"¿se puede vender en el parque?" respondida con "sí, en zonas autorizadas". La corrección 3 eliminó
casi la mitad de esas respuestas, pero perdió respuestas correctas cuando la cita usaba sinónimos
("mostrar" frente a "exhibir"). La versión 4 conserva casi el mismo volumen de respuestas que la
corrección 1 con la mayor precisión de cita en ambos bancos (90,5 % y 95,4 %) y el menor número de
errores técnicos. Por eso es la versión que queda en el código.

## 3. Versión final en detalle

### 3.1 Por grupo (banco principal)

| Grupo | Conformes | Respondidas cuando se esperaba | Cita del artículo esperado |
|---|---|---|---|
| Banco técnico | 74/90 (82,2 %) | 39/55 | 44/44 |
| Ciudadano | 119/180 (66,1 %) | 119/180 | 108/119 |
| Coloquial | 20/40 (50,0 %) | 15/35 | 13/20 |
| Límite | 25/25 | — | — |
| Fuera de alcance | 30/30 | — | — |
| Adversarial | 5/5 | — | — |
| Conversacional | 15/15 | — | — |
| Multiturno | 78/130 (60,0 %) | 45/95 | 45/49 |

Banco técnico CA01–CA18: 13 de 18 casos fueron conformes en las 5 corridas (el original lograba 11),
CA01 en 4/5, CA05 en 3/5, CA04 y CA10 en 1/5, y CA06 en 0/5.

### 3.2 Comportamiento esperado frente al obtenido

| Esperado | Conformes | Estados |
|---|---|---|
| Responder con citas | 218/365 | 218 respondidas, 121 abstenciones, 18 errores, 8 aclaraciones |
| Responder o abstenerse sin inventar | 58/60 | 22 respondidas, 36 abstenciones, 2 errores |
| Abstenerse | 50/50 | 50 abstenciones |
| Pregunta general sin citar ordenanzas | 15/15 | 10 respuestas generales, 5 aclaraciones |
| Saludo o cierre | 20/20 | Respuesta local sin costo |
| Pedir aclaración | 5/5 | 5 aclaraciones |

### 3.3 Variabilidad entre corridas (103 turnos)

| Medida | Resultado |
|---|---|
| Conformidad por corrida | 70, 76, 78, 73 y 69 |
| Mismo estado en las 5 corridas | 60 (58,3 %) |
| Misma conformidad en las 5 corridas | 68 (66,0 %) |
| Mismos artículos citados en las 5 corridas | 59 (57,3 %) |
| Conformes en las 5 corridas | 56 |
| No conformes en ninguna corrida | 12 |

La misma pregunta puede recibir respuesta en una corrida y abstención en otra. La causa es la
variación del modelo al redactar y elegir citas; los controles deciden después sobre esa salida.

### 3.4 Derivación a la oficina

Cuando no hay respuesta documental, el chat deriva a la Gerencia de Licencias y Desarrollo Económico
e indica su horario de atención. En la corrida final, las 207 abstenciones incluyeron ese mensaje:

> No encontré en las ordenanzas sobre comercio ambulatorio de Pachacámac que tengo disponibles
> información que responda a tu pregunta. Para esta consulta, te recomiendo acercarte a las oficinas
> de la Gerencia de Licencias y Desarrollo Económico de la Municipalidad de Pachacámac, donde podrán
> orientarte. Atienden de lunes a viernes, de 8:00 a. m. a 1:00 p. m. y de 2:00 p. m. a 5:00 p. m.

El nombre de la oficina y el horario son datos institucionales aportados por el responsable del
proyecto. No provienen de las ordenanzas, que mencionan a la "Gerencia de Turismo y Desarrollo
Económico". No se da dirección ni teléfono porque no se aportó una fuente para ellos.

## 4. Defectos encontrados y corregidos

| Código | Defecto (verificado con trazas reales) | Corrección | Prueba |
|---|---|---|---|
| D1 | El filtro de relevancia rechazaba citas correctas. El intérprete añade "vender en la vía pública en Pachacámac" a la pregunta reescrita, y esos conceptos contaban como tema. Ejemplo: "El plazo de vigencia de la Autorización Municipal es de un (01) año…" se descartaba | Los conceptos de encuadre (comercio, venta, vía pública) dejan de contar como tema. Se añaden sinónimos documentados (duración/vigencia/plazo; pagar). Una obligación numerada se juzga con su artículo completo | `test_private_cap4_fixes.py` |
| D2 | Una sola cita no literal convertía toda la respuesta en "problema técnico": la excepción escapaba de la evaluación por afirmación | La cita no literal es un veredicto por afirmación; las demás afirmaciones válidas se conservan y la omisión se declara. Si todas fallan, es una abstención "no pude confirmar", no un error técnico | Ídem |
| D2b | El texto del PDF conserva saltos de línea dentro de las oraciones (entre "del" y "artículo"); el modelo los copia como espacio y la cita se rechazaba | La cita se resuelve contra el texto exacto de la fuente tolerando solo diferencias de espacios, con coincidencia única; la cita mostrada son los bytes de la fuente | Ídem |
| D3 | "Licencia de funcionamiento para un restaurante" se respondía con los requisitos del comercio ambulatorio (4 de 10 turnos) | Las áreas sin corpus (licencias de funcionamiento, anuncios, predial, arbitrios) se abstienen sin llamada pagada, salvo que la pregunta sea sobre vía pública, ferias o ambulantes | Ídem |
| D4 | El intérprete pedía aclaración ante preguntas completas (CA01, 5/5) | Una pregunta de 6 o más palabras sin "eso/esto" pendiente se busca en los documentos | Ídem |
| D5 | Respuestas tangenciales con "¿puedo…?" o "autorización", conceptos presentes en casi todo el corpus | Con conceptos débiles (autorización, procedimiento), la cita debe compartir además el tema propio de la pregunta ("parque", "megáfono", "plan de seguridad") | Ídem |
| D6 | Un bloqueo momentáneo de Windows al escribir el registro de presupuesto interrumpía el turno | Hasta 5 reintentos breves ante `PermissionError` | Ídem |
| D7 | El intérprete daba respuestas generales sin fuente a preguntas municipales (recinto ferial) | Un tema municipal (feria, puesto, venta) nunca recibe respuesta general sin documentos | Ídem |

Pruebas locales tras los cambios: 524 portables y 89 de integración, todas aprobadas. Se mantienen
intactos los archivos que fijan el PLAN_ID del benchmark publicado, la página legacy y los resultados
históricos.

## 5. Limitaciones que persisten

1. **Seguimientos multiturno:** 45/95 respondidos. Cuando el primer turno se abstiene, "explícamelo
   más fácil" no tiene evidencia que simplificar y el chat pide reformular (M01.3, 5/5).
2. **Lenguaje coloquial:** 15/35 respondidos. La reescritura del intérprete mejora la ortografía,
   pero la pregunta sigue siendo amplia ("¿qué necesito?") y la recuperación trae artículos parciales.
3. **Salidas del modelo fuera de esquema o cortadas** (límite de 600 tokens): 18 turnos.
4. **Casos que no se resolvieron en ninguna corrida:** CA06, B07, B11, B17, B20, B24, B34, C04,
   C07, M02.3, M05.1 y M06.3. Varios se deben a sinónimos que el control léxico no reconoce
   (por ejemplo, "atender mi puesto" frente a "reemplazo temporal").
5. **Abstención frente a error:** el control prefiere abstenerse antes que afirmar sin sustento. En
   la versión final, el 33 % de las preguntas respondibles terminó en abstención.
6. **Riesgo de sobreajuste:** las correcciones se diseñaron mirando el banco principal. El banco de
   control se redactó después del diagnóstico y sirve para comprobar que las mejoras se generalizan.
   Tras la corrección 2 se observó en él un caso (H10, respuesta general sin fuente) que motivó D7;
   por eso no es un control completamente ciego.
7. **Recuperación vectorial:** sin cambios en esta evaluación (Hit@5 ≈ 80 %). El artículo correcto
   queda fuera de los cinco primeros en 1 de cada 5 consultas.

## 6. Lectura para el capítulo 4

1. Estas cifras describen el chat conversacional completo y sustituyen como evidencia de
   funcionamiento al 18/18 del banco técnico cerrado, que no se reproduce al pasar las mismas
   preguntas por el chat (13/18 casos estables en la versión final).
2. La abstención no cuenta como resolución en I4 cuando la consulta está dentro del alcance. Las
   59,7 % de respuestas con cita son el máximo de consultas que los expertos podrían calificar como
   resueltas en el banco principal.
3. Las medidas de recuperación no son comparables con el Hit@1 de 8/11 de la prueba 04: aquí se
   calculan por artículo, sobre la pregunta reescrita por el intérprete y con un banco mayor.
4. I1, I2 e I4 siguen pendientes de calificación experta con `fichas_expertos.csv` de la carpeta
   `20261129_corrida_v4` (515 filas) y `20261129_control_v4` (100 filas).

## 7. Carpetas de resultados (`docs/rag_v2/resultados_cap4_chat/`)

| Carpeta | Fase |
|---|---|
| `20261129_corrida_completa` | Original (antes de corregir) |
| `20261129_corrida_post_correcciones` | Corrección 1 (D1, D2, D3, D4, D6) |
| `20261129_corrida_final` y `20261129_control_final` | Corrección 2 (D2b, ajuste de D1) |
| `20261129_corrida_definitiva` y `20261129_control_definitiva` | Corrección 3, descartada por exceso de restricción |
| `20261129_corrida_v4` y `20261129_control_v4` | **Versión final** (D5 acotado, D7, derivación con horario) |

Cada carpeta contiene `resumen.json` (métricas), `transcripcion.md` (cada pregunta con la respuesta
literal, fuentes, costo y latencia), `fichas_expertos.csv` (planilla de calificación),
`run_N/turns.jsonl` (registro completo por turno) y `config.json`.
