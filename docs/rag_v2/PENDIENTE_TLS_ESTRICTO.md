# Pendiente separado: verificación estricta del certificado PostgreSQL

Estado observado el 27 de noviembre de 2026: **pendiente**.

La conexión PostgreSQL y el preflight experimental ya funcionan después de
la reactivación del proyecto Supabase. Este registro distingue esa validación
funcional de la verificación estricta de identidad del servidor TLS.

## Evidencia del diagnóstico gratuito

- Conexión configurada: pooler de sesión, puerto 5432.
- SSL efectivo del evaluador: `require`; configuración sin cambios.
- Solicitud PostgreSQL de TLS aceptada.
- Prueba adicional con `ssl.create_default_context()` y nombre de servidor:
  `SSLCertVerificationError`, `certificate_verify_code=19`
  (cadena con certificado autofirmado no confiable para ese contexto).
- No se desactivó la verificación del probe ni se añadió una CA sin revisar.

`require` no equivale a `verify-full`: el éxito funcional de la conexión no
acredita por sí mismo la validación estricta de cadena e identidad del servidor.
El pendiente no se considera resuelto por reactivar el proyecto.

## Comprobaciones funcionales independientes que sí pasaron

- Sesión PostgreSQL y `SELECT 1`, con transacción de solo lectura.
- pgvector de 1536 dimensiones y CTE experimental con vector local de prueba.
- Consulta gratuita de metadatos de `text-embedding-3-small` y
  `gpt-5.4-mini-2026-03-17`.
- Catálogo experimental jurídicamente pendiente y excluido; rechazo por el
  filtro ordinario. No se necesita aprobar documentos para esta evaluación.
- Manifiesto intacto:
  `e85b8874a0d4ccb4e6bdcc65e7378c3f561ca89cba1ef4d296d8aa1a992f344a`.
- Plan intacto:
  `9f6dd712cd415162315181c79cd3c9fbef8c7f89a6abae7bccf57a849e5fd844`.
- Límite aplicativo por ejecución: USD 0.10; cota conservadora USD 0.0986758.
- Cero solicitudes pagadas y cero escrituras remotas en esta revisión.

## Tratamiento posterior

1. Contrastar la cadena y CA correspondiente al endpoint actual mediante una
   fuente oficial de Supabase; revisar también el almacén de confianza local.
2. Verificar procedencia y nombre de servidor antes de incorporar una CA.
3. Configurar y comprobar `verify-full` en una intervención explícita separada;
   no cambiar automáticamente la URI, credenciales ni configuración SSL.
4. Repetir el diagnóstico estricto y el preflight funcional, ambos de lectura.

No usar `sslmode=disable`, no omitir controles del probe y no registrar este
pendiente como certificado verificado. La evaluación experimental está
funcionalmente preparada bajo la configuración actual `require`; aún no fue
ejecutada ni se autoriza por este registro.
