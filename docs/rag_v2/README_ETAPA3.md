# PachaBot 2.0 — Etapa 3: conexión PostgreSQL

Esta entrega **no cambia la arquitectura en producción**, no modifica `main.py` y **no crea ni modifica datos en Supabase**.

## Instalar
Desde la raíz del repositorio, con el entorno virtual activado:

```powershell
python -m pip install -r requirements.txt
```

Tras comprobar que funciona, registra una versión exacta en `requirements.txt` (o el lockfile que uses) para reproducibilidad.

## Variables
1. En Supabase, abrir `pachabot-rag` → **Connect**.
2. Elegir **Session pooler** si se usa una red IPv4 (normal en Windows/Render). Copiar la URI completa que Supabase muestra; no construir el hostname de memoria.
3. Colocar `RAG_V2_DATABASE_URL` en el `.env` **local que ya utiliza PachaBot**. Conservar intactas las otras variables.
4. No mostrar la URI ni contraseña en capturas o commits. Si la contraseña contiene `@`, `#`, `/`, etc. debe codificarse en formato URL en el componente contraseña.
5. Mantener `RAG_ENGINE=legacy`. La aplicación todavía no utiliza esa bandera; se conectará en una fase posterior.

## Probar
```powershell
python -m scripts.check_rag_v2_db
```

Resultado: imprime conexión OK, versión pgvector y las 4 tablas `rag_v2`.

## Seguridad
- La URL contiene una contraseña de BD con privilegios elevados: solo backend, nunca frontend.
- No exponer el esquema `rag_v2` como Data API.
- A futuro crear un rol limitado específicamente para RAG y configurar el pool de conexiones.
- No exponer `/health/db` públicamente con estos detalles.


## Integraci?n en este repositorio

- `app/rag_v2/db.py`: conexi?n independiente; carga el `.env` ra?z sin sobrescribir variables del entorno.
- `scripts/check_rag_v2_db.py`: comprobaci?n manual; no se ejecuta al iniciar FastAPI.
- `.env.example`: variables vac?as y `RAG_ENGINE=legacy`; ejemplo de URI en `docs/rag_v2/rag_v2.env.example`.
- `app/config.py`: bandera reservada con valor por defecto `legacy`, sin selecci?n de motor todav?a.
- `requirements.txt`: `psycopg[binary]==3.3.6`.

La comprobaci?n usa una transacci?n de solo lectura y un timeout de conexi?n de 10 segundos. Consulta metadatos de PostgreSQL, pgvector y las cuatro tablas; no ejecuta migraciones ni ingesta. Los errores del controlador se muestran sin su mensaje para evitar revelar credenciales. Las tablas listadas dependen de los permisos del rol conectado; esta comprobaci?n no valida pol?ticas RLS ni la calidad de documentos.

Ejecutar desde la ra?z con el entorno virtual activado. C?digo de salida 0 indica conexi?n y metadatos correctos; 1 indica configuraci?n ausente, conexi?n fallida o esquema incompleto. Sin URI real, la validaci?n remota queda pendiente.
