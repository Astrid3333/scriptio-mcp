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
    yw_delete_scene, yw_list_templates, yw_apply_template,
    yw_import_fountain

Interoperabilidad con otros formatos:
    yw_import_fountain (escribe un .yw7 nuevo a partir de un Fountain),
    yw_export_fountain (devuelve el proyecto como guion Fountain)
"""
from __future__ import annotations

import sys
from pathlib import Path

from mcp.server.fastmcp import FastMCP

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio import commit, history, safety  # noqa: E402
from scriptio import templates as templates_lib  # noqa: E402
from yw7 import Yw7Error, Yw7Project  # noqa: E402
from yw7_fountain import (  # noqa: E402
    FountainImportError,
    fountain_to_project,
    project_to_fountain,
)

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
    """Respaldar y escribir de forma atomica.

    El ciclo completo (precondiciones, respaldo, escritura atomica e
    historial) vive en `scriptio.commit`, que tambien usa la interfaz web.
    """
    try:
        out = commit.commit_bytes(
            project.path, project.to_bytes(), action, author, APP_NAMES
        )
    except commit.CommitError as exc:
        raise Yw7Error(str(exc)) from exc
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
    order: str = "manuscript",
) -> list[dict]:
    """Lista las escenas del proyecto; opcionalmente filtra por capitulo o por estado.

    El estado se puede filtrar por su nombre de yWriter (Outline, Draft,
    1st Edit, 2nd Edit, Done) o por su numero (1 a 5).

    `order` decide el orden de la lista: "manuscript" (el orden con el que se
    monta el manuscrito: capitulo a capitulo y, dentro de cada uno, el de su
    lista <ScID>) o "file" (tal y como estan guardadas en el archivo).
    """
    project = _load(path)
    scenes = project.ordered_scenes() if order == "manuscript" else project.scenes()
    if chapter_id is not None:
        scenes = [s for s in scenes if s.chapter_id == str(chapter_id)]
    if status is not None:
        wanted = str(status).strip().lower()
        scenes = [
            s
            for s in scenes
            if s.status.lower() == wanted or s.status_code == wanted
        ]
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
    etiquetas (`tags`), las cuatro valoraciones (`campos_libres`, Field1..Field4
    con valores de 1 a 5), las variables de escena (`variables_escena`), la
    linea temporal y los indicadores de estructura.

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
    """Actualiza campos de una escena. Solo se modifican los campos indicados (None = no tocar).

    `status` admite el nombre de yWriter (Outline, Draft, 1st Edit, 2nd Edit,
    Done) o su numero. `chapter_id` mueve la escena a otro capitulo.
    """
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
    """Crea una escena nueva y la registra en el capitulo que le toca.

    El capitulo se decide asi: si se da `chapter_id`, se usa ese; si se da
    `after_scene_id`, se usa el capitulo de esa escena; si el proyecto tiene
    un solo capitulo, se usa ese; si no, hay que indicar `chapter_id`.

    `after_scene_id` coloca la escena nueva justo despues de otra (es el
    orden con el que yWriter monta el manuscrito).
    """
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

    Solo se modifican los campos indicados (None = no tocar).

    `campos_libres` son las cuatro valoraciones de la escena (Field1..Field4),
    con un valor de 1 a 5; el nombre de cada una lo fija el proyecto en
    FieldTitle1..FieldTitle4 (tension, romance... depende del proyecto).

    `variables_escena` acepta `Field_SceneType` (1 = notas, 2 = tareas,
    0 = escena sin usar; se escribe tambien la marca `<Unused>` que yWriter
    espera) y `Field_SceneArcs` (los arcos a los que pertenece la escena).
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
    """Cambia el estado de una escena.

    Los estados de yWriter 7 son: Outline (1), Draft (2), 1st Edit (3),
    2nd Edit (4) y Done (5). Se admite el nombre o el numero; tambien los
    nombres antiguos del MCP (Not Started, Revised, Proofed).
    """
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


@mcp.tool()
def yw_list_templates() -> list[dict]:
    """Lista las plantillas de estructura narrativa disponibles.

    Cada plantilla indica sus capitulos y sus escenas, con el objetivo, el
    conflicto y el desenlace de cada una.
    """
    return templates_lib.describe_templates()


@mcp.tool()
def yw_apply_template(
    path: str,
    template: str = "tres_actos",
    author: str = "",
) -> dict:
    """Aplica una plantilla de estructura al proyecto.

    Crea un capitulo por cada acto de la plantilla y una escena por cada
    beat, con el objetivo, el conflicto y el desenlace en los campos que
    yWriter ya entiende. Las escenas quedan en estado Outline y anadidas al
    final de cada capitulo.

    Plantillas: tres_actos, beat_sheet, historia_corta (ver yw_list_templates).

    La plantilla se anade al proyecto: no borra ni modifica lo que ya hay.
    """
    project = _load(path)
    result = project.apply_template(template)
    return _commit(path, project, result, "yw_apply_template", author)


# ------------------------------------------------------- interoperabilidad


@mcp.tool()
def yw_import_fountain(
    source: str,
    output_path: str,
    project_title: str = "",
    project_author: str = "",
    project_desc: str = "",
    overwrite: bool = False,
    author: str = "",
) -> dict:
    """Convierte un guion Fountain (``.fountain``) en un proyecto yWriter 7.

    Crea el archivo `output_path` con los capitulos (actos y secciones), las
    escenas (encabezados), los personajes (indicaciones de personaje) y las
    localizaciones que se deducen del encabezado, y escribe el texto de cada
    escena.

    El titulo y el autor del proyecto salen de la portada del Fountain; se
    pueden sustituir con `project_title`, `project_author` y `project_desc`.

    Si el archivo ya existe se rechaza, salvo que se pida `overwrite`: en ese
    caso se guarda un respaldo antes de sustituirlo.
    """
    try:
        result = fountain_to_project(
            source,
            output_path,
            title=project_title,
            author=project_author,
            desc=project_desc,
        )
    except FountainImportError as exc:
        raise Yw7Error(str(exc)) from exc
    project = result["project"]
    try:
        out = commit.commit_new_bytes(
            project.path,
            project.to_bytes(),
            "yw_import_fountain",
            author,
            APP_NAMES,
            overwrite=overwrite,
        )
    except commit.CommitError as exc:
        raise Yw7Error(str(exc)) from exc
    out.update(result["summary"])
    return out


@mcp.tool()
def yw_export_fountain(path: str) -> dict:
    """Devuelve el proyecto yWriter como guion Fountain.

    El titulo y el autor salen de la portada del proyecto; cada capitulo se
    separa con un salto de acto y conserva su nombre como seccion; cada
    escena se convierte en un encabezado con su texto debajo.

    Ojo: el formato .yw7 guarda el texto de la escena como texto plano, sin
    marcar quien habla, asi que la exportacion es fiel al contenido pero no
    reconstruye la estructura del dialogo.
    """
    project = _load(path)
    return {
        "path": str(project.path),
        "fountain": project_to_fountain(project),
    }


if __name__ == "__main__":
    mcp.run()
