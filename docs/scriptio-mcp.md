# Servidores MCP de guiones (ywriter-mcp, trelby-mcp)

Estado actual a 2026-12-03. Este repositorio es la version publicable del
subsistema; el codigo vive aqui, bajo `mcp/`.

## Que son

Dos servidores MCP propios (FastMCP, stdio) que leen y editan guiones
**sin abrir la aplicacion grafica** y **sin Wine**:

- `mcp/ywriter-mcp/` — proyectos yWriter 7 (`.yw7`).
- `mcp/trelby-mcp/` — guiones Trelby (`.trelby`).
- `mcp/scriptio/safety.py` — capa de seguridad compartida por ambos.

En un cliente MCP se registran con las claves `ywriter` y `trelby`
(ver `README.md` para el fragmento de configuracion). En la maquina de
desarrollo quedaron registrados en `.openscience/mcp.json` (clave `mcpServers`)
y en las tres configuraciones de OpenCode (`~/.config/opencode/opencode.json`,
`~/.config/opencode/mcp.json` y la config efectiva del escritorio en
`~/.local/share/com.ai4s.workbench/runtime/xdg-config/opencode/opencode.json`),
verificado con `opencode mcp list`: `✓ ywriter connected`, `✓ trelby connected`.

Interprete: `/usr/bin/python3` (3.12.3) con `mcp` y `lxml` del sistema; no
hace falta venv. `run_server.sh` fija `PYTHONPATH` a `$PWD:$PWD/..` y admite
`YWRITER_MCP_PYTHON` / `TRELBY_MCP_PYTHON` para cambiarlo.

## Tools

`ywriter-mcp` (24): lectura `yw_project_info`, `yw_list_scenes`,
`yw_read_scene`, `yw_list_chapters`, `yw_list_characters`,
`yw_list_locations`, `yw_search`, `yw_get_scene_metadata`, `yw_stats`,
`yw_character_scenes`, `yw_screen_time`, `yw_history`, `yw_list_templates`,
`yw_export_fountain`;
escritura `yw_update_scene`, `yw_append_scene`, `yw_create_scene`,
`yw_update_chapter`, `yw_set_scene_status`, `yw_set_scene_characters`,
`yw_delete_scene`, `yw_set_scene_metadata`, `yw_apply_template`,
`yw_import_fountain`.

`yw_import_fountain` convierte un Fountain en un proyecto `.yw7` nuevo
(actos, secciones, sinopsis, localizaciones, personajes y notas) y
`yw_export_fountain` devuelve el guion en Fountain; el `.yw7` guarda el texto
de la escena en plano, asi que la exportacion conserva el contenido, los
encabezados y los capitulos, pero no reconstruye quien habla en cada linea.

`yw_get_scene_metadata` expone los campos que yWriter 7 guarda de verdad
(objetivo, conflicto, desenlace, etiquetas, hora, linea temporal, reaccion,
subtrama y campos libres); `yw_stats` cuenta escenas, capitulos, personajes,
palabras y paginas estimadas. El POV no se guarda por escena: se devuelve
derivado del primer personaje y marcado como tal.

`yw_apply_template` y `tr_apply_template` crean el esqueleto de una historia
desde una plantilla de estructura (`tres_actos`, `beat_sheet`,
`historia_corta`; ver `yw_list_templates` / `tr_list_templates`, catalogo en
`mcp/scriptio/templates.py`). En yWriter se crea un capitulo por acto y una
escena por beat, con el objetivo, el conflicto y el desenlace en los campos que
la aplicacion ya guarda; en Trelby, un salto de acto por capitulo y una
escena por beat, con esos datos en una nota (las notas no se imprimen). La
plantilla se anade al final: no borra lo que ya habia.

`yw_history` y `tr_history` devuelven el historial de cambios del guion
(quien, cuando y que se cambio). Ni yWriter ni Trelby guardan historial: la
capa MCP lleva su propio registro en `mcp/scriptio/history.py` (un JSONL por
guion en `~/guiones/historial`, configurable con `GUIONES_HISTORY_DIR`). Cada
entrada lleva marca de tiempo UTC, autor, operacion, hash y tamano del
archivo antes y despues, lineas anadidas y quitadas y la ruta del respaldo
que permite deshacer el cambio. El autor es el que indica el cliente en el
parametro `author` de la escritura, o el nombre del cliente MCP.

`yw_search` admite filtros que funcionan sin texto: `character` (escenas con
ese personaje), `location` (escenas en esa localizacion) y `mood` (escenas
cuyo texto menciona ese estado de animo; heuristica, porque el formato no lo
guarda). `yw_character_scenes` lista las escenas de cada personaje y
`yw_screen_time` estima su tiempo en pantalla; como yWriter no marca quien
habla, las palabras de la escena se atribuyen al personaje que aparece en
ella y el resultado va etiquetado como estimacion.

`trelby-mcp` (24): lectura `tr_info`, `tr_read_screenplay`, `tr_list_scenes`,
`tr_read_scene`, `tr_scene_content`, `tr_list_characters`, `tr_search`,
`tr_get_config`, `tr_stats`, `tr_export`, `tr_import`, `tr_compare_scripts`,
`tr_character_report`, `tr_screen_time`, `tr_character_dialogues`, `tr_moods`,
`tr_history`, `tr_list_templates`;
escritura
`tr_set_scene_heading`, `tr_update_element`, `tr_append_element`,
`tr_insert_scene`, `tr_delete_element`, `tr_apply_template`.

`tr_export` escribe una copia del guion en `txt`, `html`, `fdx` o `fountain`
sin modificar el `.trelby`. Los cuatro formatos coinciden byte a byte con los
exportadores de Trelby 2.4. PDF y RTF no se generan: dependen del motor de
paginado y de las fuentes de Trelby.

`tr_character_report` devuelve el reparto por personaje (intervenciones,
lineas de dialogo, palabras y escenas) con los mismos datos que el
*Character report* de Trelby; la verificacion cruzada comprueba que coinciden
personaje a personaje, escena a escena y palabra a palabra (para eso se
replica `util.splitToWords`, que separa por cualquier caracter no
alfanumerico salvo el apostrofo). `tr_screen_time` estima el tiempo en
pantalla (Trelby no lo calcula), `tr_character_dialogues` devuelve las
intervenciones de un personaje con su escena y sus acotaciones, y `tr_moods`
lista los estados de animo detectados en las acotaciones. `tr_search` admite
los mismos filtros que en yWriter: `character`, `location` y `mood`.

Nota de tipos: los clientes MCP serializan a veces los numeros como texto.
En ywriter, `scene_id` debe enviarse como **string** (`"1"`); con `int` el
SDK rechaza la llamada antes de llegar al handler.

## Interfaz web local (`mcp/scriptio/web.py`)

Un servidor HTTP de la biblioteca estandar que sirve una pagina para leer y
editar los guiones sin pasar por un cliente MCP:

- `mcp/scriptio/web.py`: servidor, rutas JSON y entrega de los estaticos.
- `mcp/scriptio/scripts.py`: capa de servicio con un adaptador por formato
  (`Yw7Script` y `TrelbyAdapter`) que sabe que operaciones admite cada uno y
  como se identifica una escena en cada formato.
- `mcp/scriptio/static/`: la pagina (`index.html`, `app.css`, `app.js`).

```bash
./mcp/scriptio/run_web.sh --dir ~/guiones --port 8765
```

La escritura pasa por el mismo `scriptio.commit` que los servidores MCP, de
modo que la interfaz no puede saltarse las precondiciones ni el respaldo. Por
defecto escucha solo en `127.0.0.1`; las peticiones POST con un `Origin`
distinto al del servidor se rechazan, y `--token` exige la cabecera
`X-Scriptio-Token`.

## Seguridad de escritura (`mcp/scriptio/safety.py` y `mcp/scriptio/commit.py`)

Toda escritura pasa por `commit.commit_bytes()`: precondiciones → respaldo →
escritura atomica → historial. Es la implementacion unica que comparten los
dos servidores MCP y la interfaz web.

1. `resolve_script()` exige que el archivo exista y tenga la extension
   esperada (`.yw7` o `.trelby`; no se acepta `.yw5`).
2. `check_edit_preconditions()` rechaza la escritura si:
   - el archivo esta abierto por algun proceso (handles en `/proc/<pid>/fd`),
   - hay lockfiles conocidos junto al proyecto (`.~lock.X#`, `.X.lock`,
     `X.yw7.lock`, `X.yw7.lck`, `<proyecto>_data/.yWriter.lock`, ...),
   - la aplicacion esta en marcha (`running_apps()` busca el nombre de
     proceso en `/proc/*/comm`),
   - el archivo se modifico hace menos de `GUIONES_RECENT_MTIME_SECONDS`
     (15 s por defecto), como senal de que la app esta guardando.
3. `make_backup()` copia el original a `GUIONES_BACKUP_DIR`
   (`~/guiones/respaldos`) con sello `YYYYMMDD-HHMMSS` y sufijo `-N` si
   hay colision.
4. `atomic_write_bytes()` escribe a un temporal, hace `fsync` y `os.replace`.

**Limitacion honesta**: en Linux la deteccion de "aplicacion abierta" es
heuristica (handles, lockfiles, nombre de proceso, mtime reciente). No es una
prueba de que yWriter/Trelby esten cerrados. Por eso el respaldo existe
siempre: es la red de seguridad real.

## Formato `.yw7` (`mcp/ywriter-mcp/yw7.py`)

- XML plano. Se lee con `lxml` (`strip_cdata=False`, `remove_blank_text=False`)
  conservando CDATA, sangrias y saltos de linea originales.
- `to_bytes()` devuelve los bytes **identicos** al original si no hubo
  cambios. Verificado en 35 proyectos `.yw7` del corpus de PyWriter, con
  finales de linea mixtos, BOM y sin BOM, tabs y espacios, y CDATA por
  instancia de elemento.
- Como lxml normaliza CRLF → LF, el final de linea se reaplica con un merge
  por lineas (`difflib.SequenceMatcher`): los bloques intactos se copian byte
  a byte del original y los modificados usan el final de linea estructural.
- El estilo de las etiquetas vacias (`<X/>`, `<X />`, `<X></X>`) se detecta
  por etiqueta y se restaura al serializar.
- La semantica de sangria en `<Characters>`: `box.text` = `"\n" + nivel
  interno`; el `tail` de cada `<CharID>` = `"\n" + nivel interno` (el ultimo,
  `"\n" + nivel del contenedor`); `box.tail` = `"\n" + nivel del contenedor`.
  El nivel del contenedor se deduce del `tail` del primer hijo de `<SCENE>`
  y la unidad de sangria con `_indent_unit()`.

### Detalles de yWriter que solo se ven con un lector real

- `ITEMS`, `PROJECTVARS` y `PROJECTEXPS` son secciones que yWriter escribe
  siempre y **PyWriter las recorre sin comprobar que existan**: si faltan,
  PyWriter falla con `TypeError: 'NoneType' object is not iterable`. No se
  inyectan automaticamente (romperia el round-trip byte-identico de archivos
  reales que legtimamente no las tienen); `project_info()` informa de las
  que faltan en `missing_sections`.
- Las etiquetas con CDATA son una lista fija en PyWriter (`Title`,
  `AuthorName`, `Bio`, `Desc`, `AKA`, `ImageFile`, `FullName`, `Goals`,
  `Notes`, `RTFFile`, `SceneContent`, ...).

## Formato `.trelby` (`mcp/trelby-mcp/trelby_format.py`)

- UTF-8 con BOM. Cabecera `#Version 3`, secciones `#Begin-X `/`#End-X `,
  directivas `#Title-String`, `#Header-String`, `#Header-Empty-Lines N` y
  `#Start-Script ` (con espacio final). El cuerpo son lineas
  `<lbchar><ltchar><texto>` terminadas en `\n`.
- Saltos: `>` espacio, `+` dos espacios, `&` nada, `|` forzado, `.` fin de
  elemento. Tipos: `\` escena, `.` accion, `_` personaje, `:` dialogo,
  `(` parentesis, `/` transicion, `=` plano, `%` nota, `@` salto de acto.
- **Gramatica validada al cargar** (Trelby la impone y rechaza el archivo):
  todas las lineas de un elemento deben compartir tipo, y la ultima linea del
  guion debe llevar el salto `.` final. Sin esta validacion, el parser
  propio aceptaba archivos que Trelby rechaza.
- La cabecera se conserva verbatim; solo se reconstruye el cuerpo.
- `Element.text` une las lineas con `\n` (estructura del archivo) y
  `Element.rendered` las une como lo muestra Trelby (`>` → espacio,
  `+` → dos espacios, `&` → nada, `|` → salto).

## Verificacion

### Tests

Cada suite lleva su propio fixture en `tests/fixtures/`, asi que no depende
de `/tmp` ni de descargas:

```bash
python3 -m unittest discover -s mcp/ywriter-mcp/tests   # 80 tests
python3 -m unittest discover -s mcp/trelby-mcp/tests    # 67 tests
python3 -m unittest discover -s mcp/scriptio/tests      # 46 tests
python3 -m pytest mcp/scriptio/tests mcp/ywriter-mcp/tests mcp/trelby-mcp/tests -q  # 193
```

### Verificacion cruzada contra las aplicaciones reales

```bash
python3 tools/ywriter_crosscheck.py
python3 tools/trelby_crosscheck.py
```

Se autoaprovisionan en `~/.cache/scriptio-crosscheck` (clon de Trelby
2.4.16.2 y de PyWriter, mas un venv con `lxml` y `reportlab`).

- `tools/ywriter_crosscheck.py` usa `pywriter.yw.yw7_file.Yw7File` y compara
  titulo, autor, escenas, capitulos, personajes y localizaciones. Resultado:
  **59 escenas, 36 capitulos y 12 personajes coinciden** en el corpus de
  PyWriter y en el fixture propio. Tambien comprueba que el reparto por
  personaje (escenas de cada personaje) coincide con el mapa de PyWriter.
- `tools/trelby_crosscheck.py` ejecuta `trelby.screenplay` con un stub de
  `wx` (la app es grafica) y compara elemento a elemento. Resultado:
  **316 elementos coinciden**; la unica diferencia admisible es el AllCaps de
  visualizacion que Trelby aplica a los encabezados de escena. Tambien
  compara palabras y paginas, y las exportaciones `txt`, `html`, `fdx` y
  `fountain` **byte a byte** contra los exportadores de Trelby. Ademas
  compara el reparto por personaje contra `trelby.characterreport`:
  **14 personajes, 83 intervenciones y 1260 palabras coinciden**.
- `tools/ywriter_crosscheck.py` compara tambien los metadatos de escena
  (objetivo, conflicto, desenlace y etiquetas) contra PyWriter.
- Ademas, **ambos** scripts verifican la escritura: editan una copia (estado,
  metadatos, valoracion, variables de escena, capitulo y escena nuevos, orden
  de las escenas, plantilla) y piden a la aplicacion real que la relea. Sin
  esta comprobacion, una escritura que dejara el archivo ilegible pasaria la
  verificacion de lectura y solo se descubriria al abrir el guion.

### Interfaz web

`mcp/scriptio/tests/test_web.py` arranca el servidor HTTP real en un puerto
efimero y comprueba la pagina, la API, la escritura (respaldo + historial +
archivo que el lector del formato sigue entendiendo), el rechazo de un guion
modificado hace nada y el rechazo de peticiones de otro origen.

### Sonda MCP

`tools/mcp_probe.py` (JSON-RPC por stdio) verifica el handshake:
`ywriter-mcp` (24 tools) y `trelby-mcp` (24 tools), ambas respondiendo
`serverInfo` con el nombre esperado.

## Errores reales encontrados y corregidos

1. `make_backup(script.path, script.to_bytes())` — la firma es de un solo
   argumento; el respaldo debe hacerse del archivo original en disco.
2. `set_scene_characters()` mezclaba tabs con dos espacios al reescribir
   `<CharID>`. Ahora deduce el nivel del contenedor del `tail` del primer
   hijo de `<SCENE>`.
3. `insert_scene` de Trelby creaba un elemento con dos tipos (escena +
   accion). Trelby rechaza ese archivo. Ahora el encabezado y el cuerpo son
   dos elementos, y el cuerpo multilinea se divide en lineas con lb `>` y `.`
   final.
4. El parser de Trelby no validaba la gramatica: aceptaba archivos que
   Trelby rechaza (tipos mezclados, ultima linea sin `.`).
5. `update_element` dejaba un lb `.` en lineas no finales.
6. `yw_set_scene_status` escribia el estado como texto (`Draft`) en el
   `<Status>` de la escena; PyWriter lo lee con `int()` y yWriter espera un
   numero. Ahora se escribe el codigo (1..5) y se acepta el nombre, el
   alias historico o el numero.
7. `set_scene_metadata` escribia las variables de escena (`Field_SceneType`,
   `Field_SceneArcs`) como hijas directas de `<SCENE>`, donde la aplicacion
   las ignora. Ahora van dentro de `<Fields>`.
8. Las escenas nuevas no se registraban en la lista `<ScID>` del capitulo, y
   el orden de las escenas se tomaba de la seccion `<SCENES>` (que es solo el
   almacen). Ahora `create_scene` anade el `<ScID>` y `move_scene` reordena
   esa lista.
9. `create_scene` copiaba de otra escena etiquetas que no debian copiarse
   (estado, unused, ...) y no recalculaba los contadores de palabras y
   letras con el algoritmo de PyWriter.
10. Al anadir una etiqueta se usaba el texto del primer hijo como separador:
    el texto se pegaba al cierre de la etiqueta anterior y el archivo dejaba
    de ser legible.
11. El servidor de Trelby comprobaba las precondiciones pero **ignoraba el
    resultado**: escribia igual sobre un guion que la aplicacion podia tener
    abierto, aunque su documentacion dijera que la escritura requiere que
    Trelby este cerrado. Ahora el ciclo de escritura vive en
    `scriptio.commit`, que si comprueba el resultado, y hay un test que lo
    demuestra.
12. La aplicacion de plantilla estaba duplicada en los dos servidores MCP;
    ahora vive en el formato (`Yw7Project.apply_template` y
    `TrelbyScript.apply_template`), de modo que la interfaz web y el MCP
    producen exactamente el mismo resultado.
