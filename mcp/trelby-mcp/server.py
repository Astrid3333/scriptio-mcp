"""Servidor MCP para leer y editar guiones Trelby (.trelby).

Herramientas de solo lectura:
  tr_info, tr_read_screenplay, tr_list_scenes, tr_read_scene,
  tr_scene_content, tr_list_characters, tr_search, tr_get_config, tr_stats,
  tr_character_report, tr_screen_time, tr_character_dialogues, tr_moods,
  tr_export (escribe una copia exportada, no toca el .trelby),
  tr_import (convierte fountain, fdx o celtx a un .trelby nuevo),
  tr_compare_scripts (compara dos guiones)

Herramientas de escritura (respaldan el archivo antes de tocarlo):
  tr_set_scene_heading, tr_update_element, tr_append_element,
  tr_insert_scene, tr_delete_element, tr_list_templates, tr_apply_template
"""
from __future__ import annotations

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio import history  # noqa: E402
from scriptio import templates as templates_lib  # noqa: E402
from scriptio.safety import (  # noqa: E402
    ScriptSafetyError,
    atomic_write_bytes,
    check_edit_preconditions,
    make_backup,
    resolve_script,
)
from trelby_compare import compare_scripts  # noqa: E402
from trelby_export import export_script  # noqa: E402
from trelby_format import TrelbyError, TrelbyScript  # noqa: E402
from trelby_import import import_to_trelby  # noqa: E402

mcp = FastMCP(
    "trelby-mcp",
    instructions=(
        "Lee y edita guiones Trelby (.trelby). "
        "Las escrituras requieren que Trelby este cerrado y guardan un respaldo automatico."
    ),
)

EXTENSIONS = (".trelby",)
APP_NAMES = ("Trelby",)


def _load(path: str) -> TrelbyScript:
    resolved = resolve_script(path, EXTENSIONS)
    return TrelbyScript.load(resolved)


def _commit(script: TrelbyScript, action: str, author: str = "") -> dict:
    check_edit_preconditions(script.path, APP_NAMES)
    before = script.path.read_bytes()
    backup = make_backup(script.path)
    data = script.to_bytes()
    atomic_write_bytes(script.path, data)
    entry = history.append_entry(
        script.path,
        action=action,
        author=history.detect_author(explicit=author),
        before=before,
        after=data,
        backup=str(backup),
    )
    return {
        "ok": True,
        "path": str(script.path),
        "backup": str(backup),
        "history": {
            "ts": entry["ts"],
            "author": entry["author"],
            "action": entry["action"],
            "added_lines": entry["added_lines"],
            "removed_lines": entry["removed_lines"],
        },
    }


@mcp.tool()
def tr_info(path: str) -> dict:
    """Informacion general del guion: version, numero de escenas, tipos de elemento."""
    return _load(path).info()


@mcp.tool()
def tr_read_screenplay(path: str, limit: int = 0) -> dict:
    """Devuelve todos los elementos del guion (escena, accion, dialogo...)."""
    script = _load(path)
    elements = script.elements
    if limit and limit > 0:
        elements = elements[:limit]
    return {
        "path": str(script.path),
        "element_count": len(script.elements),
        "elements": [element.as_dict() for element in elements],
    }


@mcp.tool()
def tr_list_scenes(path: str) -> list[dict]:
    """Lista las escenas con su numero y encabezado."""
    return _load(path).list_scenes()


@mcp.tool()
def tr_read_scene(path: str, scene_number: int) -> dict:
    """Devuelve el elemento de una escena por su numero."""
    return _load(path).read_scene(scene_number)


@mcp.tool()
def tr_scene_content(path: str, scene_number: int) -> dict:
    """Devuelve una escena con todos los elementos que la siguen hasta la siguiente escena."""
    return _load(path).scene_content(scene_number)


@mcp.tool()
def tr_list_characters(path: str) -> list[dict]:
    """Lista los personajes que hablan y cuantas veces."""
    return _load(path).list_characters()


@mcp.tool()
def tr_search(
    path: str,
    query: str,
    element_type: str = "",
    character: str = "",
    location: str = "",
    mood: str = "",
) -> list[dict]:
    """Busca texto en el guion.

    Filtros opcionales: element_type (scene, action, dialogue...), character
    (solo lo que dice ese personaje), location (escenas cuyo encabezado la
    contiene) y mood (acotaciones que mencionan ese estado de animo; es una
    heuristica, el formato no lo guarda).
    """
    return _load(path).search(
        query,
        element_type or None,
        character or None,
        location or None,
        mood or None,
    )


@mcp.tool()
def tr_character_report(path: str) -> dict:
    """Reparto por personaje: intervenciones, lineas de dialogo, palabras y escenas.

    Son los mismos datos que calcula el "Character report" de Trelby.
    """
    return _load(path).character_report()


@mcp.tool()
def tr_screen_time(path: str) -> dict:
    """Tiempo en pantalla estimado por personaje.

    Es una estimacion propia (palabras por minuto y segundos por
    intervencion); Trelby no calcula el tiempo en pantalla.
    """
    return _load(path).screen_time()


@mcp.tool()
def tr_character_dialogues(path: str, character: str) -> list[dict]:
    """Devuelve las intervenciones de un personaje, con su escena y sus acotaciones."""
    return _load(path).character_dialogues(character)


@mcp.tool()
def tr_moods(path: str) -> list[dict]:
    """Estados de animo detectados en las acotaciones del guion (heuristica)."""
    return _load(path).moods()


@mcp.tool()
def tr_get_config(path: str) -> dict:
    """Devuelve las secciones de configuracion del archivo (font, margenes, autocompletado...)."""
    return _load(path).config()


@mcp.tool()
def tr_stats(path: str) -> dict:
    """Estadisticas del guion: palabras, reparto dialogo/accion, paginas
    estimadas y minutos de lectura por personaje.

    El paginado es una estimacion propia (palabras por pagina), no el
    paginado exacto de Trelby.
    """
    return _load(path).stats()


@mcp.tool()
def tr_export(path: str, fmt: str, output_path: str) -> dict:
    """Exporta el guion a txt, html, fdx o fountain y escribe el resultado.

    El archivo .trelby no se modifica. Si `output_path` no lleva extension se
    añade la del formato. Trelby tambien exporta a pdf y rtf, pero aqui no se
    generan: requieren su motor de paginado y sus fuentes.
    """
    script = _load(path)
    return export_script(script, fmt, output_path)


@mcp.tool()
def tr_import(source_path: str, fmt: str, output_path: str) -> dict:
    """Convierte un guion Fountain, Final Draft (.fdx) o Celtx a .trelby.

    Escribe un .trelby nuevo con la configuracion por defecto de Trelby y no
    toca el archivo de origen. En Fountain, la portada (Title, Author,
    Contact) se importa como pagina de titulos.
    """
    return import_to_trelby(source_path, fmt, output_path)


@mcp.tool()
def tr_compare_scripts(path: str, other_path: str) -> dict:
    """Compara dos guiones y devuelve los cambios entre ellos.

    Devuelve un resumen (elementos iguales, cambiados, anadidos y eliminados,
    palabras anadidas y quitadas), el detalle elemento a elemento y el diff
    unificado del texto, el mismo que usa la comparacion de Trelby.
    """
    return compare_scripts(_load(path), _load(other_path))


@mcp.tool()
def tr_history(path: str, limit: int = 50) -> list[dict]:
    """Historial de cambios del guion: quien, cuando y que se cambio.

    El historial no lo guarda Trelby: lo lleva la capa MCP en un archivo
    externo (JSONL) con una entrada por escritura.
    """
    resolved = resolve_script(path, EXTENSIONS)
    return history.read_entries(resolved, limit)


@mcp.tool()
def tr_set_scene_heading(
    path: str, scene_number: int, heading: str, author: str = ""
) -> dict:
    """Cambia el encabezado de una escena."""
    script = _load(path)
    result = script.set_scene_heading(scene_number, heading)
    result.update(_commit(script, "tr_set_scene_heading", author))
    return result


@mcp.tool()
def tr_update_element(
    path: str, element_index: int, lines: list[str], author: str = ""
) -> dict:
    """Reemplaza el texto de un elemento (mismo tipo de linea) por las lineas dadas."""
    script = _load(path)
    result = script.update_element(element_index, list(lines))
    result.update(_commit(script, "tr_update_element", author))
    return result


@mcp.tool()
def tr_append_element(
    path: str,
    element_index: int,
    text: str,
    element_type: str = "action",
    after: bool = True,
    author: str = "",
) -> dict:
    """Anade un elemento nuevo despues (o antes) de un elemento existente."""
    script = _load(path)
    result = script.append_element(element_index, text, element_type, after)
    result.update(_commit(script, "tr_append_element", author))
    return result


@mcp.tool()
def tr_insert_scene(
    path: str,
    heading: str,
    body: str = "",
    after_scene_number: int = 0,
    element_type: str = "action",
    author: str = "",
) -> dict:
    """Inserta una escena nueva. after_scene_number=0 la anade al final."""
    script = _load(path)
    after = None if not after_scene_number else after_scene_number
    result = script.insert_scene(after, heading, body, element_type)
    result.update(_commit(script, "tr_insert_scene", author))
    return result


@mcp.tool()
def tr_delete_element(path: str, element_index: int, author: str = "") -> dict:
    """Elimina un elemento del guion."""
    script = _load(path)
    result = script.delete_element(element_index)
    result.update(_commit(script, "tr_delete_element", author))
    return result


@mcp.tool()
def tr_list_templates() -> list[dict]:
    """Lista las plantillas de estructura narrativa disponibles.

    Cada plantilla indica sus capitulos y sus escenas, con el objetivo, el
    conflicto y el desenlace de cada una.
    """
    return templates_lib.describe_templates()


@mcp.tool()
def tr_apply_template(
    path: str,
    template: str = "tres_actos",
    author: str = "",
) -> dict:
    """Aplica una plantilla de estructura al guion.

    Inserta un salto de acto por cada capitulo de la plantilla y una escena
    por cada beat. El encabezado de cada escena lleva el nombre del beat
    (sustituyelo por el encabezado real: INT. LUGAR - DIA) y en una nota
    debajo quedan el objetivo, el conflicto y el desenlace; las notas no se
    imprimen.

    Plantillas: tres_actos, beat_sheet, historia_corta (ver tr_list_templates).

    La plantilla se anade al final del guion: no borra ni modifica lo que ya
    hay.
    """
    try:
        tpl = templates_lib.get_template(template)
    except ValueError as exc:
        raise TrelbyError(str(exc)) from exc
    script = _load(path)
    acts: list[int] = []
    scenes: list[dict] = []
    for chapter in tpl.chapters:
        act = script.append_element(
            len(script.elements) - 1, chapter.title, "act_break", True
        )
        acts.append(act["index"])
        for scene in chapter.scenes:
            note_lines = []
            if scene.goal:
                note_lines.append(f"Objetivo: {scene.goal}")
            if scene.conflict:
                note_lines.append(f"Conflicto: {scene.conflict}")
            if scene.outcome:
                note_lines.append(f"Desenlace: {scene.outcome}")
            result = script.insert_scene(
                None, scene.title, "\n".join(note_lines), "note"
            )
            scenes.append(result)
    result = {
        "template": tpl.name,
        "act_breaks": acts,
        "scenes": scenes,
        "scene_count": len(scenes),
    }
    result.update(_commit(script, "tr_apply_template", author))
    return result


if __name__ == "__main__":
    try:
        mcp.run()
    except (TrelbyError, ScriptSafetyError) as exc:  # pragma: no cover
        print(f"trelby-mcp: {exc}", file=sys.stderr)
        sys.exit(1)
