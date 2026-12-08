"""Guiones Fountain (texto plano) dentro de proyectos yWriter 7.

yWriter no lee Fountain; este modulo hace de puente:

* ``fountain_to_project`` convierte un guion Fountain en un proyecto .yw7
  con capitulos (actos y secciones), escenas (encabezados), personajes
  (indicaciones de personaje), localizaciones (deducidas del encabezado) y
  el texto de cada escena;
* ``project_to_fountain`` devuelve el proyecto como guion Fountain.

Como se traduce el guion:

===================  =========================================================
Elemento Fountain    Destino en yWriter
===================  =========================================================
``===``              salto de acto: empieza un capitulo nuevo
``# Seccion``        titulo del capitulo (si el capitulo aun esta vacio)
``= Sinopsis``       descripcion (<Desc>) de la escena siguiente
``INT. LUGAR - DIA`` escena; el lugar se crea como localizacion
``PERSONAJE``        personaje (ficha <CHARACTERS>) y escena que lo contiene
``(acotacion)``      linea del dialogo, dentro del bloque de dialogo
``[[nota]]``         notas de la escena (<Notes>)
accion / dialogo     texto de la escena (<SceneContent>)
===================  =========================================================

Lo que no se puede recuperar al exportar es la estructura del dialogo: el
formato .yw7 guarda el texto de la escena como texto plano, sin marcar quien
habla. La exportacion es fiel al contenido, pero no a la tipografia del
original.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio import fountain as fountain_lib  # noqa: E402
from yw7 import Yw7Error, Yw7Project  # noqa: E402

# Encabezado de escena: "INT. LUGAR - DIA", "EXT./INT. LUGAR", "I/E. LUGAR".
LOCATION_PREFIX_RE = re.compile(
    r"^(?:INT\.?/EXT\.?|INT\.?|EXT\.?|EST\.?|I/E)[ .]+", re.IGNORECASE
)
# Separador entre el lugar y el momento ("HABITACION - DIA").
TIME_SUFFIX_RE = re.compile(r"\s+-\s+.*$")

# Titulo de la escena que recoge el texto anterior al primer encabezado.
OPENING_SCENE_TITLE = "APERTURA"


class FountainImportError(Yw7Error):
    """El guion Fountain no se puede convertir en un proyecto yWriter."""


@dataclass
class _SceneDraft:
    """Una escena antes de escribirla en el proyecto."""

    title: str
    content: str = ""
    desc: str = ""
    notes: list[str] = field(default_factory=list)
    characters: list[str] = field(default_factory=list)
    location: str = ""


@dataclass
class _ChapterDraft:
    """Un capitulo antes de escribirlo en el proyecto."""

    title: str
    scenes: list[_SceneDraft] = field(default_factory=list)


def location_from_heading(heading: str) -> str:
    """Localizacion que sugiere un encabezado de escena.

    "INT. HABITACION - DIA" -> "HABITACION"; "EXT./INT. COCHE - NOCHE" ->
    "COCHE". Si el encabezado no trae lugar reconocible, se devuelve la
    cadena vacia.
    """
    text = heading.strip()
    if not LOCATION_PREFIX_RE.match(text):
        # Sin prefijo convencional (INT., EXT., EST., I/E) no hay lugar
        # que deducir: no se crea una localizacion inventada.
        return ""
    text = LOCATION_PREFIX_RE.sub("", text)
    text = TIME_SUFFIX_RE.sub("", text)
    return text.strip(" .:,-")


def _paragraphs_from_lines(lines: list[fountain_lib.FountainLine]) -> tuple[
    list[str], list[str], list[str]
]:
    """Convierte lineas de Fountain en (parrafos, personajes, notas).

    Cada parrafo es un bloque del texto de la escena. Un bloque de dialogo
    lleva el nombre del personaje, la acotacion (si la hay) y el texto,
    separados por saltos de linea, como se escribe en un guion.
    """
    paragraphs: list[str] = []
    characters: list[str] = []
    notes: list[str] = []
    current: list[str] = []
    character: str = ""

    def flush() -> None:
        nonlocal current, character
        if current:
            paragraphs.append("\n".join(current).strip())
        current = []
        character = ""

    for line in lines:
        if line.type == fountain_lib.FT_CHARACTER:
            flush()
            character = line.text.strip()
            if character and character not in characters:
                characters.append(character)
            current = [character]
        elif line.type == fountain_lib.FT_PAREN:
            if not current:
                current = []
            current.append(line.text.strip())
        elif line.type == fountain_lib.FT_DIALOGUE:
            if not current:
                current = []
            current.append(line.text.strip())
        elif line.type == fountain_lib.FT_TRANSITION:
            flush()
            if line.text.strip():
                paragraphs.append(line.text.strip())
        elif line.type == fountain_lib.FT_NOTE:
            flush()
            if line.kind == fountain_lib.FK_NOTE:
                if line.text.strip():
                    notes.append(line.text.strip())
            # Las secciones y sinopsis no son texto de la escena: se
            # resuelven fuera, al montar los capitulos.
        else:
            if line.text.strip():
                current.append(line.text.strip())
    flush()
    return paragraphs, characters, notes


def fountain_to_project(
    source: str | Path,
    output_path: str | Path,
    title: str = "",
    author: str = "",
    desc: str = "",
) -> dict:
    """Convierte un guion Fountain en un proyecto yWriter 7 en memoria.

    Devuelve el proyecto (sin escribir) y un resumen de lo que contiene.
    """
    path = Path(source)
    try:
        document = fountain_lib.parse_fountain(path)
    except fountain_lib.FountainError as exc:
        raise FountainImportError(f"No se pudo leer el guion Fountain: {path} ({exc})") from exc

    project_title = title or document.title_value("Title", "Titel") or path.stem
    project_author = author or document.title_value("Author", "Authors", "Autor")
    project_desc = desc or document.title_value("Credit", "Source", "Notes")

    chapters: list[_ChapterDraft] = []
    # El primer capitulo es el primer acto: un salto de acto ("===") en
    # Fountain se pone al empezar el acto siguiente.
    act_number = 1
    chapter = _ChapterDraft(title=f"Acto {act_number}")
    pending: list[fountain_lib.FountainLine] = []
    pending_synopsis = ""
    opening: list[str] = []

    def flush_block() -> None:
        """Convierte las lineas acumuladas en escena (o en contenido suelto)."""
        nonlocal pending, pending_synopsis, opening
        if not pending:
            return
        if pending[0].type == fountain_lib.FT_SCENE:
            paragraphs, characters, notes = _paragraphs_from_lines(pending[1:])
            scene = _SceneDraft(
                title=pending[0].text.strip(),
                content="\n\n".join(paragraphs),
                desc=pending_synopsis,
                notes=notes,
                characters=characters,
            )
            if opening:
                scene.content = "\n\n".join(opening + [scene.content]).strip()
                opening = []
            scene.location = location_from_heading(scene.title)
            chapter.scenes.append(scene)
        else:
            paragraphs, characters, notes = _paragraphs_from_lines(pending)
            if chapter.scenes:
                last = chapter.scenes[-1]
                extra = "\n\n".join(paragraphs)
                last.content = (last.content + "\n\n" + extra).strip()
                for name in characters:
                    if name not in last.characters:
                        last.characters.append(name)
                for note in notes:
                    if note not in last.notes:
                        last.notes.append(note)
            else:
                opening.extend(paragraphs)
        pending = []
        pending_synopsis = ""

    def close_chapter() -> None:
        nonlocal chapter
        flush_block()
        if chapter.scenes or chapter.title:
            chapters.append(chapter)
        chapter = _ChapterDraft(title="")

    for line in document.lines:
        if line.page_break:
            close_chapter()
            act_number += 1
            chapter = _ChapterDraft(title=f"Acto {act_number}")
            continue
        if line.type == fountain_lib.FT_NOTE and line.kind in (
            fountain_lib.FK_SECTION,
            fountain_lib.FK_SYNOPSIS,
        ):
            text = line.text.strip()
            if line.kind == fountain_lib.FK_SYNOPSIS:
                pending_synopsis = text
                continue
            flush_block()
            if chapter.scenes:
                close_chapter()
            chapter.title = text
            continue
        if line.type == fountain_lib.FT_SCENE:
            flush_block()
            pending = [line]
            continue
        pending.append(line)

    close_chapter()

    if not any(chapter.scenes for chapter in chapters):
        raise FountainImportError(f"El guion Fountain no contiene escenas: {path}")

    for item in chapters:
        if not item.title:
            item.title = project_title or "Guion"

    project = Yw7Project.create_empty(
        output_path, project_title, project_author, project_desc
    )

    character_ids: dict[str, str] = {}
    location_ids: dict[str, str] = {}
    created_chapters: list[str] = []
    created_scenes: list[str] = []

    for chapter_draft in chapters:
        if not chapter_draft.scenes:
            continue
        chapter_result = project.create_chapter(chapter_draft.title)
        chapter_id = chapter_result["chapter_id"]
        created_chapters.append(chapter_id)
        for scene_draft in chapter_draft.scenes:
            result = project.create_scene(
                scene_draft.title,
                content=scene_draft.content,
                chapter_id=chapter_id,
                desc=scene_draft.desc,
                status="Outline",
            )
            scene_id = result["scene_id"]
            created_scenes.append(scene_id)
            if scene_draft.notes:
                project.update_scene(scene_id, notes="\n".join(scene_draft.notes))
            ids = []
            for name in scene_draft.characters:
                if name not in character_ids:
                    created = project.create_character(name)
                    character_ids[name] = created["character_id"]
                ids.append(character_ids[name])
            if ids:
                project.set_scene_characters(scene_id, ids)
            if scene_draft.location:
                if scene_draft.location not in location_ids:
                    created_location = project.create_location(scene_draft.location)
                    location_ids[scene_draft.location] = created_location["location_id"]
                project.set_scene_locations(scene_id, [location_ids[scene_draft.location]])

    return {
        "project": project,
        "summary": {
            "source": str(path),
            "title": project_title,
            "author": project_author,
            "chapters": len(created_chapters),
            "scenes": len(created_scenes),
            "characters": len(character_ids),
            "locations": len(location_ids),
        },
    }


def project_to_fountain(project: Yw7Project) -> str:
    """Devuelve el proyecto yWriter como guion Fountain.

    El titulo y el autor salen de la portada del proyecto; cada capitulo se
    separa con un salto de acto y conserva su nombre como seccion; cada
    escena se convierte en un encabezado con su texto debajo.
    """
    info = project.project_info()
    lines: list[str] = []
    title = info.get("Title", "")
    author = info.get("AuthorName", "")
    if title:
        lines.append(f"Title: {title}")
    if author:
        lines.append(f"Author: {author}")
    if lines:
        lines.append("")

    chapter_scene_ids = {
        scene_id: index
        for index, scene_id in enumerate(
            scene_id
            for chapter in project.chapters()
            for scene_id in chapter.scene_ids
        )
    }
    first = True
    for chapter in project.chapters():
        scenes = [s for s in project.scenes() if s.id in chapter.scene_ids]
        scenes.sort(key=lambda s: chapter_scene_ids.get(s.id, 0))
        if not scenes:
            continue
        if not first:
            lines.append("===")
            lines.append("")
        first = False
        if chapter.title:
            lines.append(f"# {chapter.title}")
            lines.append("")
        for scene in scenes:
            lines.append(scene.title)
            lines.append("")
            if scene.content.strip():
                lines.append(scene.content.strip())
                lines.append("")
            if scene.notes.strip():
                lines.append(f"[[{scene.notes.strip()}]]")
                lines.append("")
    while lines and not lines[-1]:
        lines.pop()
    return "\n".join(lines) + "\n"
