#!/usr/bin/env python3
"""Servidor MCP para leer y editar proyectos yWriter 7 (.yw7).

Herramientas de solo lectura:
    yw_project_info, yw_list_scenes, yw_read_scene, yw_list_chapters,
    yw_list_characters, yw_list_locations, yw_search,
    yw_get_scene_metadata, yw_stats, yw_character_scenes, yw_screen_time

Herramientas de escritura (crean respaldo fechado antes de tocar el archivo y
se niegan a escribir si el proyecto esta abierto o acaba de ser modificado):
    yw_update_scene, yw_append_scene, yw_create_scene, yw_update_chapter,
    yw_set_scene_status, yw_set_scene_characters, yw_set_scene_metadata,
    yw_delete_scene
"""
from __future__ import annotations

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio import history, safety  # noqa: E402
from yw7 import Yw7Error, Yw7Project  # noqa: E402

mcp = FastMCP(
    "ywriter-mcp",
    instructions=(
        "Lee y edita guiones de yWriter 7 (.yw7). Toda escritura crea un "
        "respaldo fechado en ~/guiones/respaldos y se rechaza si el proyecto "
        "esta abierto en yWriter."
    ),
)

EXTENSIONS = (".yw7",)
APP_NAMES = ("yWriter",)


def _load(path: str) -> Yw7Project:
    resolved = safety.resolve_script(path, EXTENSIONS)
    return Yw7Project.load(resolved)


def _commit(
    path: str,
    project: Yw7Project,
    result: dict,
    action: str = "",
    author: str = "",
) -> dict:
    """Respaldar y escribir de forma atomica."""
    pre = safety.check_edit_preconditions(project.path, APP_NAMES)
    if not pre.ok:
        raise Yw7Error(
            "Escritura cancelada. Motivos:\n- " + "\n- ".join(pre.problems)
        )
    before = project.path.read_bytes()
    data = project.to_bytes()
    backup = safety.make_backup(project.path)
    safety.atomic_write_bytes(project.path, data)
    entry = history.append_entry(
        project.path,
        action=action,
        author=history.detect_author(explicit=author),
        before=before,
        after=data,
        backup=str(backup),
    )
    out = {
        "ok": True,
        "path": str(project.path),
        "backup": str(backup),
        "history": {
            "ts": entry["ts"],
            "author": entry["author"],
            "action": entry["action"],
            "added_lines": entry["added_lines"],
            "removed_lines": entry["removed_lines"],
        },
    }
    out.update(result)
    return out


# --------------------------------------------------------------- solo lectura


@mcp.tool()
def yw_project_info(path: str) -> dict:
    """Metadatos del proyecto yWriter.

    Titulo, autor, numero de escenas, capitulos y volumen de texto.
    """
    return _load(path).project_info()


@mcp.tool()
def yw_list_scenes(
    path: str,
    chapter_id: str | None = None,
    status: str | None = None,
) -> list[dict]:
    """Lista las escenas del proyecto; opcionalmente filtra por capitulo o por estado."""
    scenes = _load(path).scenes()
    if chapter_id is not None:
        scenes = [s for s in scenes if s.chapter_id == str(chapter_id)]
    if status is not None:
        wanted = status.lower()
        scenes = [s for s in scenes if s.status.lower() == wanted]
    return [s.as_dict() for s in scenes]


@mcp.tool()
def yw_read_scene(path: str, scene_id: str) -> dict:
    """Devuelve todos los datos de una escena, incluido el texto del guion."""
    return _load(path).scene(scene_id).as_dict(include_content=True)


@mcp.tool()
def yw_list_chapters(path: str) -> list[dict]:
    """Lista los capitulos y partes del proyecto con sus escenas asociadas."""
    return [c.as_dict() for c in _load(path).chapters()]


@mcp.tool()
def yw_list_characters(path: str) -> list[dict]:
    """Lista los personajes del proyecto."""
    return [c.as_dict() for c in _load(path).characters()]


@mcp.tool()
def yw_list_locations(path: str) -> list[dict]:
    """Lista las localizaciones del proyecto."""
    return [loc.as_dict() for loc in _load(path).locations()]


@mcp.tool()
def yw_search(
    path: str,
    query: str = "",
    scope: str = "all",
    character: str = "",
    location: str = "",
    mood: str = "",
) -> list[dict]:
    """Busca un texto en escenas, personajes y localizaciones.

    scope: all, title, desc, notes, content, character, location.

    Filtros opcionales (se pueden usar solos, sin texto):
      * character: solo escenas con ese personaje (por nombre o id);
      * location: solo escenas en esa localizacion;
      * mood: solo escenas cuyo texto menciona ese estado de animo
        (heuristica; yWriter no lo guarda como campo).
    """
    return _load(path).search(query, scope, character, location, mood)


@mcp.tool()
def yw_character_scenes(path: str) -> dict:
    """Escenas en las que aparece cada personaje, con sus palabras.

    yWriter no marca quien habla: las palabras de la escena se atribuyen al
    personaje que aparece en ella como estimacion.
    """
    return _load(path).character_scenes()


@mcp.tool()
def yw_screen_time(path: str) -> dict:
    """Tiempo en pantalla estimado por personaje.

    Estimacion propia (130 palabras por minuto repartidas entre los
    personajes de cada escena); yWriter no calcula el tiempo en pantalla.
    """
    return _load(path).screen_time()


@mcp.tool()
def yw_get_scene_metadata(path: str, scene_id: str) -> dict:
    """Metadatos narrativos de una escena.

    Devuelve los campos que yWriter 7 guarda de verdad en el archivo:
    objetivo (`goal`), conflicto (`conflict`), resultado (`outcome`),
    etiquetas (`tags`), los cuatro campos libres (`campos_libres`), las
    variables de escena (`variables_escena`), la linea temporal y los
    indicadores de estructura.

    Ojo: el formato .yw7 **no** guarda un POV por escena. El campo `pov` que
    aparece en la respuesta es una lectura derivada del primer personaje de
    la lista, no un dato del archivo.
    """
    return _load(path).scene_metadata(scene_id)


@mcp.tool()
def yw_stats(path: str) -> dict:
    """Estadisticas del proyecto: escenas, capitulos, palabras, paginas
    estimadas, reparto por capitulo y por personaje.

    El texto de escena en .yw7 no guarda el tipo de cada linea (accion o
    dialogo), asi que aqui no se puede calcular ese reparto.
    """
    return _load(path).stats()


# ------------------------------------------------------------------- escritura


@mcp.tool()
def yw_history(path: str, limit: int = 50) -> list[dict]:
    """Historial de cambios del proyecto: quien, cuando y que se cambio.

    El historial no lo guarda yWriter: lo lleva la capa MCP en un archivo
    externo (JSONL) con una entrada por escritura.
    """
    resolved = safety.resolve_script(path, EXTENSIONS)
    return history.read_entries(resolved, limit)


@mcp.tool()
def yw_update_scene(
    path: str,
    scene_id: str,
    title: str | None = None,
    desc: str | None = None,
    notes: str | None = None,
    content: str | None = None,
    status: str | None = None,
    chapter_id: str | None = None,
    author: str = "",
) -> dict:
    """Actualiza campos de una escena. Solo se modifican los campos indicados (None = no tocar)."""
    project = _load(path)
    result = project.update_scene(
        scene_id,
        title=title,
        desc=desc,
        notes=notes,
        content=content,
        status=status,
        chapter_id=chapter_id,
    )
    return _commit(path, project, result, "yw_update_scene", author)


@mcp.tool()
def yw_append_scene(
    path: str,
    scene_id: str,
    text: str,
    separator: str = "\n\n",
    author: str = "",
) -> dict:
    """Anade texto al final del guion de una escena."""
    project = _load(path)
    result = project.append_scene_content(scene_id, text, separator)
    return _commit(path, project, result, "yw_append_scene", author)


@mcp.tool()
def yw_create_scene(
    path: str,
    title: str,
    content: str = "",
    chapter_id: str | None = None,
    desc: str = "",
    status: str = "",
    after_scene_id: str | None = None,
    author: str = "",
) -> dict:
    """Crea una escena nueva al final del proyecto (o justo despues de after_scene_id)."""
    project = _load(path)
    result = project.create_scene(
        title,
        content=content,
        chapter_id=chapter_id,
        desc=desc,
        status=status,
        after_scene_id=after_scene_id,
    )
    return _commit(path, project, result, "yw_create_scene", author)


@mcp.tool()
def yw_update_chapter(
    path: str,
    chapter_id: str,
    title: str | None = None,
    desc: str | None = None,
    author: str = "",
) -> dict:
    """Actualiza el titulo o la descripcion de un capitulo."""
    project = _load(path)
    result = project.update_chapter(chapter_id, title=title, desc=desc)
    return _commit(path, project, result, "yw_update_chapter", author)


@mcp.tool()
def yw_set_scene_metadata(
    path: str,
    scene_id: str,
    goal: str | None = None,
    conflict: str | None = None,
    outcome: str | None = None,
    tags: list[str] | None = None,
    status: str | None = None,
    campos_libres: dict[str, str] | None = None,
    variables_escena: dict[str, str] | None = None,
    linea_temporal: dict[str, str] | None = None,
    estructura: dict[str, str] | None = None,
    author: str = "",
) -> dict:
    """Escribe los metadatos narrativos de una escena.

    Solo se modifican los campos indicados (None = no tocar). Los cuatro
    `campos_libres` (Field1..Field4) son los que yWriter deja libres: un
    uso habitual es guardar ahi tension, romance, humor o suspense, pero el
    archivo no les da un significado fijo, asi que la etiqueta la decide
    quien los escribe.
    """
    project = _load(path)
    result = project.set_scene_metadata(
        scene_id,
        goal=goal,
        conflict=conflict,
        outcome=outcome,
        tags=tags,
        status=status,
        campos_libres=campos_libres,
        variables_escena=variables_escena,
        linea_temporal=linea_temporal,
        estructura=estructura,
    )
    return _commit(path, project, result, "yw_set_scene_metadata", author)


@mcp.tool()
def yw_set_scene_status(
    path: str, scene_id: str, status: str, author: str = ""
) -> dict:
    """Cambia el estado de una escena (Not Started, Draft, Revised, Proofed, Done)."""
    project = _load(path)
    result = project.update_scene(scene_id, status=status)
    return _commit(path, project, result, "yw_set_scene_status", author)


@mcp.tool()
def yw_set_scene_characters(
    path: str, scene_id: str, character_ids: list[str], author: str = ""
) -> dict:
    """Fija la lista de personajes que aparecen en una escena."""
    project = _load(path)
    result = project.set_scene_characters(scene_id, character_ids)
    return _commit(path, project, result, "yw_set_scene_characters", author)


@mcp.tool()
def yw_delete_scene(path: str, scene_id: str, author: str = "") -> dict:
    """Elimina una escena del proyecto y la quita de su capitulo."""
    project = _load(path)
    result = project.delete_scene(scene_id)
    return _commit(path, project, result, "yw_delete_scene", author)


if __name__ == "__main__":
    mcp.run()
