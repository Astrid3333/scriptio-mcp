# Scriptio MCP — servidores MCP para yWriter 7 y Trelby

Dos servidores MCP propios (FastMCP, stdio) que leen y editan guiones
**sin abrir la aplicación gráfica** y **sin Wine**:

- **`mcp/ywriter-mcp/`** — proyectos yWriter 7 (`.yw7`).
- **`mcp/trelby-mcp/`** — guiones Trelby (`.trelby`).
- **`mcp/scriptio/safety.py`** — capa de seguridad compartida por ambos.
- **`mcp/scriptio/web.py`** — interfaz web local para los mismos guiones.

Además de los dos servidores MCP hay una **interfaz web local** (sin
dependencias nuevas, con la biblioteca estándar) que ofrece las mismas
lecturas y escrituras desde el navegador.

El punto de partida es que un MCP de guion no debe *escribir* en el archivo de
la aplicación: por eso toda escritura pasa por precondiciones → respaldo →
escritura atómica, y los parsers se validan contra los **lectores reales**
(PyWriter y el propio Trelby), no solo contra tests propios.

## Instalación

```bash
git clone https://github.com/Astrid3333/scriptio-mcp.git
cd scriptio-mcp
python3 -m pip install mcp lxml          # o un venv con esas dos
```

Requiere Python 3.11+ con el SDK oficial `mcp` y `lxml`.

## Registro en un cliente MCP

En Claude Desktop / OpenCode / cualquier cliente que hable MCP por stdio:

```json
{
  "mcpServers": {
    "ywriter": {
      "command": "/ruta/a/scriptio-mcp/mcp/ywriter-mcp/run_server.sh"
    },
    "trelby": {
      "command": "/ruta/a/scriptio-mcp/mcp/trelby-mcp/run_server.sh"
    }
  }
}
```

`run_server.sh` fija `PYTHONPATH` a `$PWD:$PWD/..` (para que `scriptio` se
importe) y admite `YWRITER_MCP_PYTHON` / `TRELBY_MCP_PYTHON` para elegir
intérprete.

## Interfaz web local

```bash
./mcp/scriptio/run_web.sh --dir ~/guiones --port 8765
```

Abre <http://127.0.0.1:8765/>: lista los guiones del directorio, muestra el
índice de escenas por capítulos, permite editar el texto, el estado, el
objetivo, el conflicto, el desenlace, las etiquetas y las valoraciones de
cada escena (en `.yw7`), crear escenas, aplicar plantillas de estructura y
consultar el historial de cambios.

No es una vista de solo lectura: **escribe con la misma capa de seguridad que
el MCP** (`mcp/scriptio/commit.py`), de modo que respeta las precondiciones,
guarda el respaldo fechado y anota el historial. Por defecto escucha solo en
`127.0.0.1`; con `--token` las peticiones deben enviar la cabecera
`X-Scriptio-Token`, y las peticiones con un origen distinto al del servidor se
rechazan.

## Herramientas

### `ywriter-mcp` (24)

| Lectura | Escritura |
|---|---|
| `yw_project_info`, `yw_list_scenes`, `yw_read_scene`, `yw_list_chapters`, `yw_list_characters`, `yw_list_locations`, `yw_search` | `yw_update_scene`, `yw_append_scene`, `yw_create_scene`, `yw_update_chapter`, `yw_set_scene_status`, `yw_set_scene_characters`, `yw_delete_scene` |
| `yw_get_scene_metadata`, `yw_stats`, `yw_character_scenes`, `yw_screen_time`, `yw_history`, `yw_list_templates`, `yw_export_fountain` | `yw_set_scene_metadata`, `yw_apply_template`, `yw_import_fountain` |

`yw_get_scene_metadata` devuelve los campos de escena que yWriter 7 guarda de
verdad (objetivo, conflicto, desenlace, etiquetas, hora, línea temporal,
reacción, subtrama, campos libres) y `yw_stats` cuenta escenas, capítulos,
personajes, palabras y páginas estimadas. La escena **no** guarda POV: se
devuelve derivado del primer personaje y marcado como tal.

`yw_apply_template` y `tr_apply_template` crean el esqueleto de una historia
desde una plantilla de estructura (`tres_actos`, `beat_sheet`,
`historia_corta`; ver `yw_list_templates` / `tr_list_templates`). En yWriter se
crea un capítulo por acto y una escena por beat, con el objetivo, el conflicto
y el desenlace en los campos que la aplicación ya guarda; en Trelby, un salto
de acto por capítulo y una escena por beat, con esos datos en una nota (las
notas no se imprimen). La plantilla se añade al final: no borra lo que ya
había.

`yw_history` y `tr_history` devuelven el historial de cambios del guion: quién
editó, cuándo y qué se cambió. Ni yWriter ni Trelby guardan historial, así que
la capa MCP lleva su propio registro (un JSONL por guion en
`~/guiones/historial`, configurable con `GUIONES_HISTORY_DIR`); cada entrada
incluye la marca de tiempo, el autor, la operación, el hash y el tamaño del
archivo antes y después, las líneas añadidas y quitadas y la ruta del respaldo
que permite deshacer el cambio. El autor es el que indica el cliente en el
parámetro `author` de la escritura, o el nombre del cliente MCP.

`yw_import_fountain` convierte un guion Fountain (`.fountain`) en un proyecto
`.yw7` nuevo: `===` abre un acto (capítulo), `#` marca una sección, `=`
la sinopsis de la escena siguiente, `INT./EXT./I/E.` dan la localización,
los nombres en mayúsculas dan los personajes y `[[notas]]` van a las notas de
la escena. `yw_export_fountain` devuelve el guion en Fountain; el formato
`.yw7` guarda el texto de la escena en plano, así que la exportación conserva
el contenido, los encabezados y la estructura de capítulos, pero no
reconstruye quién habla en cada línea.

`yw_search` admite filtros que se pueden usar sin texto: `character` (escenas
con ese personaje), `location` (escenas en esa localización) y `mood`
(escenas cuyo texto menciona ese estado de ánimo; es una heurística, porque
el formato no lo guarda). `yw_character_scenes` lista las escenas de cada
personaje y `yw_screen_time` estima su tiempo en pantalla; como yWriter no
marca quién habla, las palabras de la escena se atribuyen al personaje que
aparece en ella, y el resultado va etiquetado como estimación.

### `trelby-mcp` (24)

| Lectura | Escritura |
|---|---|
| `tr_info`, `tr_read_screenplay`, `tr_list_scenes`, `tr_read_scene`, `tr_scene_content`, `tr_list_characters`, `tr_search`, `tr_get_config` | `tr_set_scene_heading`, `tr_update_element`, `tr_append_element`, `tr_insert_scene`, `tr_delete_element` |
| `tr_stats`, `tr_export`, `tr_import`, `tr_compare_scripts`, `tr_character_report`, `tr_screen_time`, `tr_character_dialogues`, `tr_moods`, `tr_history`, `tr_list_templates` | `tr_apply_template` |

`tr_export` escribe una copia del guion en `txt`, `html`, `fdx` o `fountain`
sin tocar el `.trelby`. Los cuatro formatos coinciden byte a byte con los
exportadores de Trelby 2.4 (verificación cruzada en CI). Trelby también
exporta a PDF y RTF; aquí no se generan, porque dependen de su motor de
paginado y de sus fuentes.

`tr_import` convierte un guion Fountain, Final Draft (`.fdx`) o Celtx
(`.celtx`) en un `.trelby` nuevo, con la configuración por defecto de Trelby
(la cabecera sale de una plantilla que generó la propia aplicación). En
Fountain, la portada (`Title`, `Author`, `Contact`) se importa como página de
títulos. La importación coincide línea a línea con la de Trelby, incluida la
portada, y Trelby relee sin cambios el `.trelby` generado.

`tr_compare_scripts` compara dos guiones y devuelve un resumen (elementos
iguales, cambiados, añadidos y eliminados, palabras añadidas y quitadas), el
detalle elemento a elemento y el diff unificado del texto, que es el mismo
que usa la comparación de Trelby.

`tr_character_report` devuelve el reparto por personaje (intervenciones, líneas
de diálogo, palabras y escenas) con los mismos datos que el *Character report*
de Trelby: la verificación cruzada comprueba que coinciden personaje a
personaje. `tr_screen_time` estima el tiempo en pantalla (Trelby no lo
calcula), `tr_character_dialogues` devuelve las intervenciones de un personaje
con su escena y sus acotaciones, y `tr_moods` lista los estados de ánimo
detectados en las acotaciones. `tr_search` admite los mismos filtros que en
yWriter: `character`, `location` y `mood`.

**Nota de tipos**: algunos clientes MCP serializan los números como texto. En
`ywriter`, `scene_id` debe enviarse como **string** (`"1"`); con `int` el SDK
rechaza la llamada antes de llegar al handler.

## Seguridad de escritura

Toda escritura pasa por `commit_bytes()` en `mcp/scriptio/commit.py`, que es
la implementación compartida por los dos servidores MCP y por la interfaz web
(ciclo: precondiciones → respaldo → escritura atómica → historial).

1. `resolve_script()` exige que el archivo exista y tenga la extensión esperada
   (`.yw7` o `.trelby`; no se acepta `.yw5`).
2. `check_edit_preconditions()` rechaza la escritura si:
   - el archivo está abierto por algún proceso (handles en `/proc/<pid>/fd`),
   - hay lockfiles conocidos junto al proyecto (`.~lock.X#`, `.X.lock`,
     `X.yw7.lock`, `X.yw7.lck`, `<proyecto>_data/.yWriter.lock`, …),
   - la aplicación está en marcha (se busca el nombre de proceso en
     `/proc/*/comm`),
   - el archivo se modificó hace menos de `GUIONES_RECENT_MTIME_SECONDS`
     (15 s por defecto), como señal de que la app está guardando.
3. `make_backup()` copia el original a `GUIONES_BACKUP_DIR`
   (`~/guiones/respaldos`) con sello `YYYYMMDD-HHMMSS`, más sufijo `-N` si
   hay colisión.
4. `atomic_write_bytes()` escribe a un temporal, hace `fsync` y `os.replace`.

**Limitación honesta**: en Linux la detección de "aplicación abierta" es
heurística (handles, lockfiles, nombre de proceso, mtime reciente). No es una
prueba de que yWriter/Trelby estén cerrados. Por eso el respaldo existe
siempre: es la red de seguridad real.

## Formato `.yw7`

- XML plano, leído con `lxml` (`strip_cdata=False`, `remove_blank_text=False`)
  conservando CDATA, sangrías y saltos de línea originales.
- `to_bytes()` devuelve los bytes **idénticos** al original si no hubo cambios
  (verificado en 35 proyectos `.yw7` con finales de línea mixtos, BOM y sin
  BOM, tabs y espacios, y CDATA por instancia).
- Como lxml normaliza CRLF → LF, el final de línea se reaplica con un merge
  por líneas (`difflib.SequenceMatcher`): los bloques intactos se copian byte a
  byte del original y los modificados usan el final de línea estructural.
- El estilo de las etiquetas vacías (`<X/>`, `<X />`, `<X></X>`) se detecta por
  etiqueta y se restaura al serializar.
- `<Status>` guarda un **número**, no un texto: 1 Outline, 2 Draft, 3 1st Edit,
  4 2nd Edit, 5 Done. Escribir el nombre deja un archivo que yWriter y
  PyWriter no pueden leer; el MCP acepta el nombre o el número y siempre
  escribe el número.
- El **capítulo** de una escena lo deciden las listas `<ScID>` de cada
  capítulo (son las que yWriter y PyWriter usan para montar el manuscrito),
  no la sección `<SCENES>`, que es solo el almacén. `yw_list_scenes` devuelve
  las escenas en ese orden (`order="manuscript"`, por defecto) o en el del
  archivo (`order="file"`).
- `Field1`..`Field4` son las **valoraciones** de la escena (1 a 5); el nombre
  de cada una lo fija el proyecto en `FieldTitle1`..`FieldTitle4`. La API las
  llama `campos_libres` por compatibilidad, pero se validan como
  valoraciones.
- Las variables de escena (`Field_SceneType`, `Field_SceneArcs`) viven
  dentro de `<Fields>`, no como hijas directas de `<SCENE>`: PyWriter solo
  las lee ahí y las aplicaciones las ignoran en otro sitio.
- `ITEMS`, `PROJECTVARS` y `PROJECTEXPS` son secciones que yWriter escribe
  siempre y **PyWriter las recorre sin comprobar que existan**: si faltan,
  PyWriter falla con `TypeError: 'NoneType' object is not iterable`. No se
  inyectan automáticamente (rompería el round-trip byte-idéntico); se
  reportan en `project_info()["missing_sections"]`.

## Formato `.trelby`

- UTF-8 con BOM. Cabecera `#Version 3`, secciones `#Begin-X `/`#End-X `,
  directivas `#Title-String`, `#Header-String`, `#Header-Empty-Lines N` y
  `#Start-Script ` (con espacio final). El cuerpo son líneas
  `<lbchar><ltchar><texto>` terminadas en `\n`.
- Saltos: `>` espacio, `+` dos espacios, `&` nada, `|` forzado, `.` fin de
  elemento. Tipos: `\` escena, `.` acción, `_` personaje, `:` diálogo,
  `(` paréntesis, `/` transición, `=` plano, `%` nota, `@` salto de acto.
- **Gramática validada al cargar** (Trelby la impone y rechaza el archivo):
  todas las líneas de un elemento deben compartir tipo, y la última línea del
  guion debe llevar el salto `.` final.
- La cabecera se conserva verbatim; solo se reconstruye el cuerpo.
- `Element.text` une las líneas con `\n` (estructura del archivo) y
  `Element.rendered` las une como lo muestra Trelby.

## Verificación

### Tests (193, sin depender de red)

Cada suite lleva su propio fixture en `tests/fixtures/`:

```bash
python3 -m pytest mcp/scriptio/tests mcp/ywriter-mcp/tests mcp/trelby-mcp/tests -q
```

### Verificación cruzada contra las aplicaciones reales

```bash
python3 tools/ywriter_crosscheck.py --strict
python3 tools/trelby_crosscheck.py --strict
```

Los scripts se autoaprovisionan en `~/.cache/scriptio-crosscheck` (clon de
PyWriter y de Trelby 2.4.16.2, más un venv con `lxml` y `reportlab`):

- `ywriter_crosscheck.py` usa `pywriter.yw.yw7_file.Yw7File` y compara título,
  autor, escenas, capítulos, personajes y localizaciones. Resultado: **59
  escenas, 36 capítulos y 12 personajes coinciden** en el corpus de PyWriter.
  Además **verifica la escritura**: edita una copia (estado, metadatos,
  valoración, variables de escena, capítulo y escena nuevos, orden de las
  escenas y plantilla) y pide a PyWriter que la relea; si una escritura
  dejara el archivo ilegible para yWriter, el job falla.
- `trelby_crosscheck.py` ejecuta `trelby.screenplay` con un stub de `wx` (la
  app es gráfica) y compara elemento a elemento. Resultado: **316 elementos
  coinciden**; la única diferencia admisible es el AllCaps de visualización que
  Trelby aplica a los encabezados de escena. También verifica la escritura:
  aplica la plantilla a una copia y comprueba que Trelby relee los saltos de
  acto, las escenas y las notas.

Con `--strict`, si la referencia no está disponible el script **falla** en vez
de omitirse en silencio.

### Interfaz web

Los tests de `mcp/scriptio/tests/test_web.py` arrancan el servidor HTTP real
en un puerto efímero y comprueban la página, la API, la escritura (respaldo,
historial y archivo legible), el rechazo de un guion recién modificado y el
rechazo de peticiones de otro origen.

### Sonda MCP

`tools/mcp_probe.py` (JSON-RPC por stdio) verifica el handshake:
`ywriter-mcp` (24 tools) y `trelby-mcp` (24 tools).

```bash
python3 tools/mcp_probe.py --command "python3 server.py" --cwd mcp/ywriter-mcp
```

## Documentación

`docs/scriptio-mcp.md` recoge el detalle del formato, la semántica de
sangría, los errores reales encontrados y corregidos, y las decisiones de
diseño.

## Licencia

MIT. Las aplicaciones y formatos de terceros (yWriter, Trelby, PyWriter) son
propiedad de sus autores; este proyecto no los distribuye, solo los usa como
referencia de verificación.
