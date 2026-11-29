# Publicación segura y continuidad de RAG v2

Revisión: 27 de noviembre de 2026. Rama exclusiva: `feature/rag-v2-langgraph`.

## Credenciales y alcance

Se sustituyó la clave de `.env.render.example` por un placeholder. El usuario confirmó que la clave detectada es inválida; no se afirma haberla revocado. Si continuara vigente, requiere revocación. `.env` se conserva sin cambios y no se publica. Los ejemplos mantienen `RAG_ENGINE=legacy` y la conexión de RAG v2 vacía.

El escaneo local revisa el árbol candidato y el contenido preparado en Git: patrones de claves OpenAI, tokens de Telegram/GitHub, JWT, claves privadas, credenciales en URI y coincidencias exactas con secretos configurados. La salida solo identifica archivos y reglas, sin valores. No se encontraron detectores especializados instalados; se utilizó una revisión local por patrones y coincidencias exactas. Las coincidencias de pruebas corresponden a canarios ficticios, URI de pruebas en localhost y placeholders; no son credenciales de servicios reales. Esta revisión no es una garantía universal de ausencia de secretos.

Las dos ordenanzas PDF aportadas se conservan sin alterar sus bytes. Se revisaron sus 35 páginas como documentación municipal, incluyendo el formulario sin completar; no se detectaron anexos electrónicos ni campos cumplimentados privados. Sus firmas y sellos forman parte de los documentos institucionales. Su incorporación no certifica autenticidad, vigencia ni aprobación jurídica.

## Selección de archivos

Se incluyen:

- Módulos `app/rag_v2/`, scripts RAG v2, pruebas y documentación técnica.
- Dependencias fijadas, ejemplos saneados y configuración que conserva el motor legacy.
- Auditoría de etapa 7, manifiesto 7.1, plantillas **pendientes** 7.2 y revisión PDF 7.3, necesarios para la cadena de trazabilidad.
- Corpus 7.4 `v1-e85b8874a0d4ccb4`, sus 192 candidatos y matriz de 168 filas.
- Los tres planes offline versionados conservados, como evidencia histórica de la preparación y de los límites de la evaluación. No son tres ejecuciones pagadas.
- Resultado offline completo `offline_simulated-20261127T194534Z-f7477021fe69`, citado por el informe 01.
- Resultado real 02 `paid_experimental-20261127T213721Z-585b6541e4b6`: JSON, CSV, resumen y checksums. Resultado: 17/18, fallo CA04, costo reportado USD 0.01660962. El detalle real 01 no existe; solo se conserva su informe y agregado comunicado.
- PDF originales de las ordenanzas 108 y 227; los TXT y el corpus legacy previamente versionados no se modifican.

Quedan fuera y se conservan localmente:

- `.env`, variantes privadas, `.venv`, cachés, `.vscode`, `tmp/` y `tmp/pdfs/`.
- Conversaciones, trazas, estados de chat y otros datos runtime privados.
- Índices TF-IDF generados y archivos procesados locales, ya ignorados.
- La línea base local de protección y los archivos privados que verifica.
- Snapshot 7.4 `v1-ad13407d6bd245d2`, reemplazado por la versión con trazabilidad final.
- Dos salidas offline redundantes/incompletas y sus temporales. No se borran.
- Nuevas ejecuciones futuras: permanecen ignoradas hasta una revisión explícita.

Los atributos Git conservan los bytes de los artefactos RAG v2, recetas JSON, PDF y código experimental que tienen hashes registrados. No se renormalizan las fuentes legacy. Los checksums originales permanecen intactos.

## Continuar desde otra PC Windows

Instalar Git y una versión compatible de Python (entorno de origen: Python 3.13). En PowerShell:

```powershell
git clone --branch feature/rag-v2-langgraph --single-branch https://github.com/Jhanfranco07/PACHABOT.git
cd PACHABOT
py -3.13 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m pip install -r docs/rag_v2/requirements-etapa7_3.txt
if (-not (Test-Path .env)) { Copy-Item .env.example .env }
.\.venv\Scripts\python.exe -m pip check
```

Configurar credenciales válidas solamente en `.env` de la nueva PC, cuando sean necesarias. Mantener `RAG_ENGINE=legacy`. No copiar una credencial inválida ni incluir secretos en ejemplos o comandos. La configuración local de VS Code y el entorno virtual se recrean; no se copian desde Git.

### Límite de reproducibilidad pública: auditoría de 45 archivos

**El clon por sí solo no puede reproducir la auditoría histórica completa ni todas las pruebas del corpus.** `protected_audit` requiere `.venv/stage7_protected_hashes.json` y los 45 archivos originales con sus bytes exactos. Esa línea base incluye datos de sesiones y conversaciones privadas; por eso no se incorpora a Git. No se cambió esa dependencia ni la lógica RAG para hacer pasar las pruebas.

Para reproducir la suite completa y los constructores de manifiestos en la otra PC, el propietario debe trasladar adicionalmente, por un medio privado autorizado, la línea base y los archivos a los que hace referencia, preservando sus rutas relativas y bytes. No trasladar toda `.venv`: instalarla de nuevo y colocar únicamente el archivo de línea base en la ruta esperada. No publicar esa copia privada. Revisar el contenido y proteger el transporte antes de transferirlo.

También hay diferencias históricas entre LF y CRLF en el corpus legacy. No regenerar la línea base ni reescribir las fuentes para ocultar una discrepancia. Una restauración autorizada y byte a byte del conjunto original es necesaria para obtener los mismos hashes.

Después de restaurar privadamente los prerrequisitos:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m scripts.prepare_rag_v2_coverage --verify data/rag_v2_candidates/etapa7_4/v1-e85b8874a0d4ccb4
```

### Verificación pública de los checksums sin secretos ni red

Este comando comprueba los archivos ya exportados; no reconstruye corpus, no necesita la línea base privada y no llama a OpenAI ni a Supabase:

```powershell
@'
import hashlib, json
from pathlib import Path
files = list(Path('data/rag_v2_candidates').rglob('checksums.json'))
for manifest in files:
    for name, expected in json.loads(manifest.read_text(encoding='utf-8')).items():
        assert hashlib.sha256((manifest.parent/name).read_bytes()).hexdigest() == expected, str(manifest.parent/name)
print('Checksums correctos:', len(files))
'@ | .\.venv\Scripts\python.exe -
```

## Estado de validación y restricciones

Validación local de esta publicación: 497 pruebas aprobadas, 4 omitidas; `pip check` sin incompatibilidades. Auditoría original: 45 archivos protegidos intactos. Se verifican ocho archivos de checksums y se conservan las evidencias de las evaluaciones.

No se ejecutan evaluaciones pagadas, llamadas LLM/embeddings, escrituras remotas, cambios de Supabase, habilitaciones jurídicas ni despliegues durante la publicación. El pendiente TLS estricto código 19 sigue documentado en `PENDIENTE_TLS_ESTRICTO.md`. La rama experimental no se fusiona con `main`.
