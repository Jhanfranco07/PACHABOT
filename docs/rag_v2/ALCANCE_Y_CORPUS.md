# Alcance del proyecto y corpus disponible

PachaBot orienta sobre trámites y autorizaciones de la Municipalidad Distrital
de Pachacámac en tres áreas, sin prioridad funcional entre ellas:

1. Licencias de funcionamiento: requisitos y procedimientos de establecimientos comerciales.
2. Comercio ambulatorio: autorizaciones, renovaciones, requisitos y restricciones en espacios públicos.
3. Anuncios publicitarios: requisitos, procedimientos y autorizaciones de publicidad exterior.

La frecuencia de consultas de una de las áreas no modifica ese alcance ni
establece una jerarquía funcional.

## Cobertura documental actual

Solo comercio ambulatorio tiene documentación recopilada, limpiada, consolidada
y procesada. Es el primer corpus real para validar LangChain, PostgreSQL,
pgvector y LangGraph. Sus fuentes locales son:

- `ordenanza_108_2012.txt`.
- `ordenanza_227_2019.txt`.
- `base_conocimiento_comercio_ambulatorio_pachacamac.txt`.

Disponer de esos archivos no equivale a aprobar jurídicamente todos sus
fragmentos. Se conservan vigencia, revisión, exclusiones, modificaciones,
advertencias y referencias. No se cambia un estado para obtener un resultado
positivo en una prueba. El texto truncado o no verificable sigue restringido.

Las pruebas actuales con documentos reales usan únicamente ese corpus. No se
presume cobertura de licencias de funcionamiento o anuncios publicitarios ni se
inventan requisitos, normas o documentos para completar esas áreas.

## Prueba local vigente

```powershell
.\.venv\Scripts\python.exe -m scripts.check_rag_v2_graph --offline
```

Lee el corpus local existente mediante el adaptador de ingesta, sin escribir
artefactos. Usa embeddings y recuperación simulados para comprobar el flujo,
no para medir semántica. Conserva la revisión pendiente de los fragmentos;
por ello el resultado esperado es abstención y cero llamadas al generador.
Los identificadores son locales, no una lectura de UUID de Supabase.

Los tests unitarios de contratos pueden simular estados aprobados para probar
transiciones técnicas; esos dobles no son fuentes jurídicas incorporadas y no
cambian documentos ni registros. No sustituyen una prueba positiva con un corpus
jurídicamente revisado.

## Antecedentes y ampliación posterior

La evaluación anterior de cuatro fichas ficticias se conserva como antecedente
técnico, junto con sus métricas reportadas. No constituye documentación municipal
ni valida la cobertura de áreas no incorporadas. Su ejecución pagada se retiró
del script histórico para evitar usarla como plan actual.

Licencias de funcionamiento y anuncios publicitarios se incorporarán después
mediante la misma arquitectura, con sus propios documentos, revisión jurídica,
trazabilidad y nuevas evaluaciones. No requieren cambiar el alcance del proyecto.

`RAG_ENGINE=legacy` permanece activo hasta validar y autorizar expresamente la
nueva arquitectura. Esta corrección no modifica servicios, endpoints o canales.
