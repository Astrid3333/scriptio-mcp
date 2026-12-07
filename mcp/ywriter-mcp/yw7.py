"""Lector y escritor de proyectos yWriter 7 (archivos .yw7).

El formato .yw7 es XML plano. Este modulo:

* lee el documento conservando CDATA, sangrias y saltos de linea originales
  (lxml con ``strip_cdata=False`` no toca el texto entre nodos);
* expone el proyecto como escenas, capitulos, personajes, localizaciones y
  notas de proyecto;
* reescribe solo los nodos modificados y devuelve los bytes finales con el
  mismo BOM, salto de linea y estilo de etiquetas vacias que tenia el
  archivo original.

La logica de escritura (respaldo, archivo abierto, escritura atomica) vive
en ``scriptio.safety``; aqui solo se prepara el contenido.
"""
from __future__ import annotations

import difflib
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio.moods import detect_moods  # noqa: E402

SCENE_STATUSES = (
    "Not Started",
    "Draft",
    "Revised",
    "Proofed",
    "Done",
)

_EMPTY_TAG_SPACE_RE = re.compile(r"<([A-Za-z0-9_]+) />")
_EMPTY_TAG_COMPACT_RE = re.compile(r"<([A-Za-z0-9_]+)/>")
_EMPTY_TAG_EXPANDED_RE = re.compile(r"<([A-Za-z0-9_]+)></\1>")


class Yw7Error(RuntimeError):
    """El archivo no es un proyecto yWriter valido o la operacion no aplica."""


def _line_indent(text: str | None) -> str:
    """Ultimo fragmento de sangria de un texto con saltos de linea."""
    if not text:
        return ""
    if "\n" in text:
        return text.rsplit("\n", 1)[1]
    return ""


@dataclass
class Scene:
    id: str
    title: str = ""
    desc: str = ""
    notes: str = ""
    chapter_id: str = ""
    status: str = ""
    content: str = ""
    word_count: str = ""
    letter_count: str = ""
    rtf_file: str = ""
    day: str = ""
    image_file: str = ""
    fields: dict[str, str] = field(default_factory=dict)
    character_ids: list[str] = field(default_factory=list)
    location_ids: list[str] = field(default_factory=list)
    item_ids: list[str] = field(default_factory=list)
    goal: str = ""
    conflict: str = ""
    outcome: str = ""
    tags: list[str] = field(default_factory=list)
    hour: str = ""
    minute: str = ""
    specific_date_mode: str = ""
    specific_date_time: str = ""
    lasts_minutes: str = ""
    lasts_hours: str = ""
    lasts_days: str = ""
    reaction_scene: str = ""
    sub_plot: str = ""
    append_to_prev: str = ""
    scene_type: str = ""
    scene_arcs: str = ""

    def as_dict(self, include_content: bool = False) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "desc": self.desc,
            "notes": self.notes,
            "chapter_id": self.chapter_id,
            "status": self.status,
            "word_count": self.word_count,
            "letter_count": self.letter_count,
            "character_ids": self.character_ids,
            "location_ids": self.location_ids,
            "item_ids": self.item_ids,
        }
        if include_content:
            data["content"] = self.content
        return data


def _split_tags(raw: str) -> list[str]:
    """Etiquetas de yWriter: separadas por ';' (PyWriter usa el mismo separador)."""
    out: list[str] = []
    for part in raw.split(";"):
        tag = part.strip()
        if tag and tag not in out:
            out.append(tag)
    return out


@dataclass
class Chapter:
    id: str
    title: str = ""
    desc: str = ""
    type: str = ""
    sort_order: str = ""
    scene_ids: list[str] = field(default_factory=list)

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "desc": self.desc,
            "type": self.type,
            "sort_order": self.sort_order,
            "scene_ids": self.scene_ids,
        }


@dataclass
class Character:
    id: str
    title: str = ""
    aka: str = ""
    full_name: str = ""
    bio: str = ""
    goals: str = ""
    image_file: str = ""
    sort_order: str = ""

    def as_dict(self, include_bio: bool = False) -> dict:
        data = {
            "id": self.id,
            "title": self.title,
            "aka": self.aka,
            "full_name": self.full_name,
            "image_file": self.image_file,
            "sort_order": self.sort_order,
        }
        if include_bio:
            data["bio"] = self.bio
            data["goals"] = self.goals
        return data


@dataclass
class Location:
    id: str
    title: str = ""
    desc: str = ""
    sort_order: str = ""

    def as_dict(self) -> dict:
        return {
            "id": self.id,
            "title": self.title,
            "desc": self.desc,
            "sort_order": self.sort_order,
        }


class Yw7Project:
    """Proyecto yWriter 7 abierto en memoria."""

    def __init__(self, path: Path, tree: etree._ElementTree, raw: bytes):
        self.path = Path(path)
        self._tree = tree
        self._raw = raw
        self._has_bom = raw.startswith(b"\xef\xbb\xbf")
        text = raw.decode("utf-8-sig")
        self._orig_text = text
        crlf = text.count("\r\n")
        lf_only = text.count("\n") - crlf
        self._newline = "\r\n" if crlf >= lf_only else "\n"
        first_lf = text.find("\n")
        if first_lf > 0 and text[first_lf - 1] == "\r":
            self._struct_newline = "\r\n"
        elif first_lf >= 0:
            self._struct_newline = "\n"
        else:
            self._struct_newline = self._newline
        if _EMPTY_TAG_EXPANDED_RE.search(text):
            self._empty_style = "expanded"
        elif _EMPTY_TAG_SPACE_RE.search(text):
            self._empty_style = "space"
        else:
            self._empty_style = "compact"
        self._empty_style_by_tag: dict[str, str] = {}
        for tag in set(_EMPTY_TAG_EXPANDED_RE.findall(text)):
            self._empty_style_by_tag[tag] = "expanded"
        for tag in set(_EMPTY_TAG_SPACE_RE.findall(text)):
            self._empty_style_by_tag.setdefault(tag, "space")
        for tag in set(_EMPTY_TAG_COMPACT_RE.findall(text)):
            self._empty_style_by_tag.setdefault(tag, "compact")
        trailing = text.rsplit(">", 1)[-1]
        self._trailing = trailing.replace("\r\n", "\n") if trailing.strip() == "" else ""
        self.root = tree.getroot()
        if self.root is None or self.root.tag != "YWRITER7":
            raise Yw7Error(
                f"No parece un proyecto yWriter 7 (raiz <{getattr(self.root, 'tag', '?')}>)."
            )

    # ------------------------------------------------------------------ carga

    @classmethod
    def load(cls, path: str | Path) -> "Yw7Project":
        p = Path(path)
        raw = p.read_bytes()
        parser = etree.XMLParser(
            remove_blank_text=False,
            resolve_entities=False,
            strip_cdata=False,
            huge_tree=True,
        )
        try:
            tree = etree.parse(str(p), parser)
        except etree.XMLSyntaxError as exc:
            raise Yw7Error(f"XML invalido en {p}: {exc}") from exc
        return cls(p, tree, raw)

    # ------------------------------------------------------------- utilidades

    @staticmethod
    def _txt(el, tag: str, default: str = "") -> str:
        if el is None:
            return default
        child = el.find(tag)
        if child is None:
            return default
        return "".join(child.itertext())

    @staticmethod
    def _ids(el, container: str, item: str) -> list[str]:
        if el is None:
            return []
        box = el.find(container)
        if box is None:
            return []
        return [c.text or "" for c in box.findall(item)]

    def _section(self, name: str):
        return self.root.find(name)

    def _indent_unit(self, parent) -> str:
        """Unidad de sangria deducida del propio documento."""
        parent_indent = _line_indent(parent.tail)
        for child in parent:
            if not isinstance(child.tag, str):
                continue
            child_indent = _line_indent(child.tail)
            if child_indent.startswith(parent_indent) and len(child_indent) > len(
                parent_indent
            ):
                return child_indent[len(parent_indent) :]
            if child_indent and parent_indent == "":
                return child_indent
        return "\t" if "\t" in (parent.text or "") else "  "

    def _append_element(self, parent, tag: str, reference=None):
        """Crea un elemento hijo respetando sangria y orden de la seccion."""
        children = [c for c in parent if isinstance(c.tag, str)]
        new = etree.SubElement(parent, tag)
        if reference is not None:
            for child in reference:
                if isinstance(child.tag, str):
                    etree.SubElement(new, child.tag)
            lead = reference.text or ""
            close_indent = (
                _line_indent(children[-1].tail)
                if children
                else _line_indent(parent.tail)
            )
        elif children:
            lead = children[0].text or ""
            close_indent = _line_indent(children[-1].tail)
        else:
            unit = self._indent_unit(parent)
            lead = "\n" + _line_indent(parent.tail) + unit
            close_indent = _line_indent(parent.tail)
        new.text = lead
        if children:
            children[-1].tail = lead
        new.tail = close_indent
        return new

    def _set_text(self, parent, tag: str, value: str | None, cdata: bool = False):
        """Escribe el texto de un hijo, creandolo si falta."""
        if value is None:
            return None
        child = parent.find(tag)
        if child is None:
            child = self._append_element(parent, tag)
        text = "" if value is None else str(value)
        if cdata and "]]>" not in text:
            child.text = etree.CDATA(text)
        else:
            child.text = text
        return child

    # --------------------------------------------------------------- lectura

    def project_info(self) -> dict:
        proj = self._section("PROJECT")
        info = {}
        if proj is not None:
            for child in proj:
                if not isinstance(child.tag, str):
                    continue
                if len(child):
                    continue
                info[child.tag] = "".join(child.itertext())
        scenes = self.scenes()
        chapters = self.chapters()
        info["scene_count"] = len(scenes)
        info["chapter_count"] = len(chapters)
        info["character_count"] = len(self.characters())
        info["location_count"] = len(self.locations())
        total = sum(len(s.content) for s in scenes)
        info["content_chars"] = total
        missing = [
            tag
            for tag in ("ITEMS", "PROJECTVARS", "PROJECTEXPS")
            if self.root.find(tag) is None
        ]
        if missing:
            info["missing_sections"] = missing
        return info

    def scenes(self) -> list[Scene]:
        section = self._section("SCENES")
        out: list[Scene] = []
        if section is None:
            return out
        for el in section.findall("SCENE"):
            out.append(
                Scene(
                    id=self._txt(el, "ID"),
                    title=self._txt(el, "Title"),
                    desc=self._txt(el, "Desc"),
                    notes=self._txt(el, "Notes"),
                    chapter_id=self._txt(el, "BelongsToChID"),
                    status=self._txt(el, "Status"),
                    content=self._txt(el, "SceneContent"),
                    word_count=self._txt(el, "WordCount"),
                    letter_count=self._txt(el, "LetterCount"),
                    rtf_file=self._txt(el, "RTFFile"),
                    day=self._txt(el, "Day"),
                    image_file=self._txt(el, "ImageFile"),
                    fields={
                        f"Field{i}": self._txt(el, f"Field{i}")
                        for i in range(1, 5)
                    },
                    character_ids=self._ids(el, "Characters", "CharID"),
                    location_ids=self._ids(el, "Locations", "LocID"),
                    item_ids=self._ids(el, "Items", "ItemID"),
                    goal=self._txt(el, "Goal"),
                    conflict=self._txt(el, "Conflict"),
                    outcome=self._txt(el, "Outcome"),
                    tags=_split_tags(self._txt(el, "Tags")),
                    hour=self._txt(el, "Hour"),
                    minute=self._txt(el, "Minute"),
                    specific_date_mode=self._txt(el, "SpecificDateMode"),
                    specific_date_time=self._txt(el, "SpecificDateTime"),
                    lasts_minutes=self._txt(el, "LastsMinutes"),
                    lasts_hours=self._txt(el, "LastsHours"),
                    lasts_days=self._txt(el, "LastsDays"),
                    reaction_scene=self._txt(el, "ReactionScene"),
                    sub_plot=self._txt(el, "SubPlot"),
                    append_to_prev=self._txt(el, "AppendToPrev"),
                    scene_type=self._txt(el, "Field_SceneType"),
                    scene_arcs=self._txt(el, "Field_SceneArcs"),
                )
            )
        return out

    def chapters(self) -> list[Chapter]:
        section = self._section("CHAPTERS")
        out: list[Chapter] = []
        if section is None:
            return out
        for el in section.findall("CHAPTER"):
            out.append(
                Chapter(
                    id=self._txt(el, "ID"),
                    title=self._txt(el, "Title"),
                    desc=self._txt(el, "Desc"),
                    type=self._txt(el, "Type"),
                    sort_order=self._txt(el, "SortOrder"),
                    scene_ids=self._ids(el, "Scenes", "ScID"),
                )
            )
        return out

    def characters(self) -> list[Character]:
        section = self._section("CHARACTERS")
        out: list[Character] = []
        if section is None:
            return out
        for el in section.findall("CHARACTER"):
            out.append(
                Character(
                    id=self._txt(el, "ID"),
                    title=self._txt(el, "Title"),
                    aka=self._txt(el, "AKA"),
                    full_name=self._txt(el, "FullName"),
                    bio=self._txt(el, "Bio"),
                    goals=self._txt(el, "Goals"),
                    image_file=self._txt(el, "ImageFile"),
                    sort_order=self._txt(el, "SortOrder"),
                )
            )
        return out

    def locations(self) -> list[Location]:
        section = self._section("LOCATIONS")
        out: list[Location] = []
        if section is None:
            return out
        for el in section.findall("LOCATION"):
            out.append(
                Location(
                    id=self._txt(el, "ID"),
                    title=self._txt(el, "Title"),
                    desc=self._txt(el, "Desc"),
                    sort_order=self._txt(el, "SortOrder"),
                )
            )
        return out

    def project_notes(self) -> list[dict]:
        section = self._section("PROJECTNOTES")
        out = []
        if section is None:
            return out
        for el in section.findall("PROJECTNOTE"):
            out.append(
                {
                    "id": self._txt(el, "ID"),
                    "title": self._txt(el, "Title"),
                    "desc": self._txt(el, "Desc"),
                    "sort_order": self._txt(el, "SortOrder"),
                }
            )
        return out

    def scene(self, scene_id: str) -> Scene:
        for s in self.scenes():
            if s.id == str(scene_id):
                return s
        raise Yw7Error(f"No existe la escena ID={scene_id}")

    def chapter(self, chapter_id: str) -> Chapter:
        for c in self.chapters():
            if c.id == str(chapter_id):
                return c
        raise Yw7Error(f"No existe el capitulo ID={chapter_id}")

    # ------------------------------------------------------ metadatos de escena

    def scene_metadata(self, scene_id: str) -> dict:
        """Metadatos narrativos de una escena.

        Se exponen solo los campos que el formato .yw7 guarda de verdad.
        yWriter 7 no almacena un POV por escena: el campo `pov` es una
        lectura derivada del primer personaje de la lista, no un dato del
        archivo.
        """
        scene = self.scene(scene_id)
        characters = {c.id: c for c in self.characters()}
        locations = {loc.id: loc for loc in self.locations()}
        pov = None
        if scene.character_ids:
            first = characters.get(scene.character_ids[0])
            pov = {
                "character_id": scene.character_ids[0],
                "character_name": first.title if first else "",
                "origen": "derivado: primer personaje de la lista de la escena",
            }
        return {
            "scene_id": scene.id,
            "title": scene.title,
            "status": scene.status,
            "goal": scene.goal,
            "conflict": scene.conflict,
            "outcome": scene.outcome,
            "tags": scene.tags,
            "pov": pov,
            "characters": [
                {
                    "id": cid,
                    "name": characters[cid].title if cid in characters else "",
                }
                for cid in scene.character_ids
            ],
            "locations": [
                {"id": lid, "name": locations[lid].title if lid in locations else ""}
                for lid in scene.location_ids
            ],
            "items": list(scene.item_ids),
            "campos_libres": dict(scene.fields),
            "variables_escena": {
                "Field_SceneType": scene.scene_type,
                "Field_SceneArcs": scene.scene_arcs,
            },
            "linea_temporal": {
                "day": scene.day,
                "hour": scene.hour,
                "minute": scene.minute,
                "specific_date_mode": scene.specific_date_mode,
                "specific_date_time": scene.specific_date_time,
                "lasts_days": scene.lasts_days,
                "lasts_hours": scene.lasts_hours,
                "lasts_minutes": scene.lasts_minutes,
            },
            "estructura": {
                "reaction_scene": scene.reaction_scene,
                "sub_plot": scene.sub_plot,
                "append_to_prev": scene.append_to_prev,
            },
            "word_count": scene.word_count,
            "letter_count": scene.letter_count,
            "chapter_id": scene.chapter_id,
        }

    def set_scene_metadata(
        self,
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
    ) -> dict:
        """Escribe metadatos de escena; solo se tocan los campos indicados."""
        el = self._scene_element(scene_id)
        changed: list[str] = []

        def write(tag: str, value: str | None, cdata: bool = False) -> None:
            if value is None:
                return
            self._set_text(el, tag, value, cdata=cdata)
            changed.append(tag)

        write("Goal", goal, cdata=True)
        write("Conflict", conflict, cdata=True)
        write("Outcome", outcome, cdata=True)
        if tags is not None:
            cleaned = [t.strip() for t in tags if t and t.strip()]
            write("Tags", ";".join(cleaned), cdata=True)
        write("Status", status)

        for key, value in (campos_libres or {}).items():
            tag = key if key.startswith("Field") else f"Field{key}"
            if tag not in {f"Field{i}" for i in range(1, 5)}:
                raise Yw7Error(f"Campo libre desconocido: {key} (usa Field1..Field4)")
            write(tag, str(value))

        for key, value in (variables_escena or {}).items():
            if key not in ("Field_SceneType", "Field_SceneArcs"):
                raise Yw7Error(
                    f"Variable de escena desconocida: {key} "
                    "(usa Field_SceneType o Field_SceneArcs)"
                )
            write(key, str(value))

        timeline_tags = {
            "day": "Day",
            "hour": "Hour",
            "minute": "Minute",
            "specific_date_mode": "SpecificDateMode",
            "specific_date_time": "SpecificDateTime",
            "lasts_days": "LastsDays",
            "lasts_hours": "LastsHours",
            "lasts_minutes": "LastsMinutes",
        }
        for key, value in (linea_temporal or {}).items():
            if key not in timeline_tags:
                raise Yw7Error(f"Campo de linea temporal desconocido: {key}")
            write(timeline_tags[key], str(value))

        structure_tags = {
            "reaction_scene": "ReactionScene",
            "sub_plot": "SubPlot",
            "append_to_prev": "AppendToPrev",
        }
        for key, value in (estructura or {}).items():
            if key not in structure_tags:
                raise Yw7Error(f"Campo de estructura desconocido: {key}")
            write(structure_tags[key], str(value))

        return {"scene_id": str(scene_id), "changed": changed}

    # -------------------------------------------------------------- estadisticas

    def stats(self) -> dict:
        """Estadisticas del proyecto.

        El formato .yw7 guarda el texto de escena sin tipo (no distingue
        accion de dialogo), asi que el reparto dialogo/accion no se puede
        calcular aqui: si no en la aplicacion original.
        """
        scenes = self.scenes()
        chapters = self.chapters()
        characters = self.characters()
        locations = self.locations()
        chapter_names = {c.id: c.title for c in chapters}
        per_chapter: dict[str, dict] = {}
        total_words = 0
        total_chars = 0
        scenes_without_content = 0
        for scene in scenes:
            words = len(scene.content.split())
            total_words += words
            total_chars += len(scene.content)
            if not scene.content.strip():
                scenes_without_content += 1
            key = scene.chapter_id or ""
            entry = per_chapter.setdefault(
                key,
                {
                    "chapter_id": key,
                    "chapter_title": chapter_names.get(key, ""),
                    "scenes": 0,
                    "words": 0,
                },
            )
            entry["scenes"] += 1
            entry["words"] += words
        per_character: dict[str, dict] = {}
        for scene in scenes:
            for cid in scene.character_ids:
                entry = per_character.setdefault(
                    cid, {"character_id": cid, "scenes": 0, "words": 0}
                )
                entry["scenes"] += 1
                entry["words"] += len(scene.content.split())
        names = {c.id: c.title for c in characters}
        for entry in per_character.values():
            entry["name"] = names.get(entry["character_id"], "")
        return {
            "scenes": len(scenes),
            "chapters": len(chapters),
            "characters": len(characters),
            "locations": len(locations),
            "words": total_words,
            "characters_count": total_chars,
            "scenes_without_content": scenes_without_content,
            "pages_estimate": round(total_words / 180, 2),
            "pages_estimate_note": (
                "180 palabras por pagina; estimacion, no la paginacion de yWriter"
            ),
            "reading_time_minutes": round(total_words / 200, 1),
            "per_chapter": list(per_chapter.values()),
            "per_character": sorted(
                per_character.values(), key=lambda e: (-e["words"], e["name"])
            ),
            "scenes_with_goal": sum(1 for s in scenes if s.goal),
            "scenes_with_conflict": sum(1 for s in scenes if s.conflict),
            "scenes_with_outcome": sum(1 for s in scenes if s.outcome),
        }

    def _filter_scenes(
        self, character: str = "", location: str = "", mood: str = ""
    ) -> set[str] | None:
        """Ids de escena que pasan los filtros; None si no hay ningun filtro.

        `character` y `location` se comparan con el titulo o con el id de los
        elementos; `mood` busca la palabra en el texto de la escena (es una
        heuristica: el formato no guarda el estado de animo).
        """
        if not character and not location and not mood:
            return None
        char_ids = set()
        if character:
            needle = character.lower()
            for ch in self.characters():
                if needle in (ch.id.lower(), ch.title.lower()):
                    char_ids.add(ch.id)
        loc_ids = set()
        if location:
            needle = location.lower()
            for loc in self.locations():
                if needle in (loc.id.lower(), loc.title.lower()):
                    loc_ids.add(loc.id)
        selected = set()
        for scene in self.scenes():
            if character and not char_ids.intersection(scene.character_ids):
                continue
            if location and not loc_ids.intersection(scene.location_ids):
                continue
            if mood:
                text = " ".join(
                    [scene.title, scene.desc, scene.notes, scene.content]
                )
                if mood.lower() not in detect_moods(text):
                    continue
            selected.add(scene.id)
        return selected

    def character_scenes(self) -> dict:
        """Escenas en las que aparece cada personaje.

        yWriter guarda el texto de escena sin tipo: no se puede separar lo que
        dice un personaje de la accion, asi que las palabras de la escena se
        atribuyen al personaje como estimacion.
        """
        scenes = self.scenes()
        names = {c.id: c.title for c in self.characters()}
        per_character: dict[str, dict] = {}
        for scene in scenes:
            words = len(scene.content.split())
            for cid in scene.character_ids:
                entry = per_character.setdefault(
                    cid,
                    {
                        "character_id": cid,
                        "name": names.get(cid, ""),
                        "scenes": 0,
                        "words": 0,
                        "scene_ids": [],
                    },
                )
                entry["scenes"] += 1
                entry["words"] += words
                entry["scene_ids"].append(scene.id)
        return {
            "characters": sorted(
                per_character.values(), key=lambda e: (-e["words"], e["name"])
            ),
            "note": (
                "Las palabras son las de las escenas completas en las que "
                "aparece el personaje: yWriter no marca quien habla."
            ),
        }

    def screen_time(self) -> dict:
        """Tiempo en pantalla estimado por personaje.

        Estimacion propia: se reparten las palabras de cada escena entre los
        personajes que aparecen en ella (130 palabras por minuto y 2 s por
        intervencion). yWriter no calcula el tiempo en pantalla.
        """
        scenes = self.scenes()
        names = {c.id: c.title for c in self.characters()}
        per_character: dict[str, dict] = {}
        for scene in scenes:
            words = len(scene.content.split())
            minutes = words / 130
            if scene.character_ids:
                share = minutes / len(scene.character_ids)
            else:
                share = 0.0
            for cid in scene.character_ids:
                entry = per_character.setdefault(
                    cid,
                    {
                        "character_id": cid,
                        "name": names.get(cid, ""),
                        "scenes": 0,
                        "words": 0,
                        "minutes_estimate": 0.0,
                    },
                )
                entry["scenes"] += 1
                entry["words"] += words
                entry["minutes_estimate"] += share
        for entry in per_character.values():
            entry["minutes_estimate"] = round(entry["minutes_estimate"], 2)
        return {
            "characters": sorted(
                per_character.values(),
                key=lambda e: (-e["minutes_estimate"], e["name"]),
            ),
            "note": (
                "Estimacion: 130 palabras por minuto repartidas entre los "
                "personajes de cada escena; yWriter no calcula tiempo en pantalla."
            ),
        }

    def search(
        self,
        query: str,
        scope: str = "all",
        character: str = "",
        location: str = "",
        mood: str = "",
    ) -> list[dict]:
        """Busca texto en titulos, descripciones, notas y contenido.

        Filtros opcionales: `character` (escenas con ese personaje), `location`
        (escenas en esa localizacion) y `mood` (escenas cuyo texto menciona ese
        estado de animo; es una heuristica, el formato no lo guarda).
        """
        if not query and not (character or location or mood):
            raise Yw7Error("La busqueda necesita un texto o un filtro.")
        needle = query.lower()
        allowed_scenes = self._filter_scenes(character, location, mood)
        char_ids = set()
        if character:
            needle_char = character.lower()
            for ch in self.characters():
                if needle_char in (ch.id.lower(), ch.title.lower()):
                    char_ids.add(ch.id)
        loc_ids = set()
        if location:
            needle_loc = location.lower()
            for loc in self.locations():
                if needle_loc in (loc.id.lower(), loc.title.lower()):
                    loc_ids.add(loc.id)
        hits: list[dict] = []
        for scene in self.scenes():
            if allowed_scenes is not None and scene.id not in allowed_scenes:
                continue
            fields = {
                "title": scene.title,
                "desc": scene.desc,
                "notes": scene.notes,
                "content": scene.content,
            }
            for name, value in fields.items():
                if scope not in ("all", name) and scope != name:
                    continue
                if value and needle in value.lower():
                    line_no = None
                    if name == "content":
                        idx = value.lower().find(needle)
                        line_no = value.count("\n", 0, idx) + 1
                    hits.append(
                        {
                            "kind": "scene",
                            "id": scene.id,
                            "title": scene.title,
                            "field": name,
                            "line": line_no,
                            "excerpt": self._excerpt(value, needle),
                        }
                    )
        scene_char_ids: set[str] = set()
        scene_loc_ids: set[str] = set()
        if allowed_scenes is not None:
            for scene in self.scenes():
                if scene.id in allowed_scenes:
                    scene_char_ids.update(scene.character_ids)
                    scene_loc_ids.update(scene.location_ids)
        if scope in ("all", "character", "characters"):
            for ch in self.characters():
                if character and ch.id not in char_ids:
                    continue
                if not character and allowed_scenes is not None and ch.id not in scene_char_ids:
                    continue
                for name, value in (("title", ch.title), ("bio", ch.bio)):
                    if value and needle in value.lower():
                        hits.append(
                            {
                                "kind": "character",
                                "id": ch.id,
                                "title": ch.title,
                                "field": name,
                                "line": None,
                                "excerpt": self._excerpt(value, needle),
                            }
                        )
        if scope in ("all", "location", "locations"):
            for loc in self.locations():
                if location and loc.id not in loc_ids:
                    continue
                if not location and allowed_scenes is not None and loc.id not in scene_loc_ids:
                    continue
                for name, value in (("title", loc.title), ("desc", loc.desc)):
                    if value and needle in value.lower():
                        hits.append(
                            {
                                "kind": "location",
                                "id": loc.id,
                                "title": loc.title,
                                "field": name,
                                "line": None,
                                "excerpt": self._excerpt(value, needle),
                            }
                        )
        return hits

    @staticmethod
    def _excerpt(text: str, needle: str, width: int = 160) -> str:
        idx = text.lower().find(needle)
        if idx < 0:
            return text[:width]
        start = max(0, idx - width // 3)
        end = min(len(text), idx + len(needle) + width // 2)
        return ("..." if start > 0 else "") + text[start:end].replace("\n", " | ") + (
            "..." if end < len(text) else ""
        )

    # -------------------------------------------------------------- escritura

    def _scene_element(self, scene_id: str):
        section = self._section("SCENES")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion SCENES.")
        for el in section.findall("SCENE"):
            if self._txt(el, "ID") == str(scene_id):
                return el
        raise Yw7Error(f"No existe la escena ID={scene_id}")

    def update_scene(
        self,
        scene_id: str,
        title: str | None = None,
        desc: str | None = None,
        notes: str | None = None,
        content: str | None = None,
        status: str | None = None,
        chapter_id: str | None = None,
    ) -> dict:
        el = self._scene_element(scene_id)
        changed = []
        if title is not None:
            self._set_text(el, "Title", title)
            changed.append("title")
        if desc is not None:
            self._set_text(el, "Desc", desc, cdata=True)
            changed.append("desc")
        if notes is not None:
            self._set_text(el, "Notes", notes, cdata=True)
            changed.append("notes")
        if content is not None:
            self._set_text(el, "SceneContent", content, cdata=True)
            changed.append("content")
        if status is not None:
            self._set_text(el, "Status", status)
            changed.append("status")
        if chapter_id is not None:
            self._set_text(el, "BelongsToChID", str(chapter_id))
            changed.append("chapter_id")
        return {"scene_id": str(scene_id), "changed": changed}

    def append_scene_content(self, scene_id: str, text: str, separator: str = "\n\n") -> dict:
        el = self._scene_element(scene_id)
        current = self._txt(el, "SceneContent")
        new_content = current + separator + text if current else text
        self._set_text(el, "SceneContent", new_content, cdata=True)
        return {
            "scene_id": str(scene_id),
            "previous_length": len(current),
            "new_length": len(new_content),
        }

    def _next_id(self, section_name: str, element_name: str) -> str:
        section = self._section(section_name)
        if section is None:
            return "1"
        ids = []
        for el in section.findall(element_name):
            raw = self._txt(el, "ID")
            if raw.isdigit():
                ids.append(int(raw))
        return str(max(ids) + 1 if ids else 1)

    def create_scene(
        self,
        title: str,
        content: str = "",
        chapter_id: str | None = None,
        desc: str = "",
        status: str = "",
        after_scene_id: str | None = None,
    ) -> dict:
        section = self._section("SCENES")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion SCENES.")
        existing = section.findall("SCENE")
        reference = existing[0] if existing else None
        new_id = self._next_id("SCENES", "SCENE")
        el = self._append_element(section, "SCENE", reference=reference)
        self._set_text(el, "ID", new_id)
        self._set_text(el, "Title", title)
        if desc:
            self._set_text(el, "Desc", desc, cdata=True)
        if chapter_id:
            self._set_text(el, "BelongsToChID", str(chapter_id))
        if status:
            self._set_text(el, "Status", status)
        self._set_text(el, "WordCount", "0")
        self._set_text(el, "LetterCount", "0")
        if content:
            self._set_text(el, "SceneContent", content, cdata=True)
        if after_scene_id:
            self.move_scene(new_id, after_scene_id)
        return {"scene_id": new_id, "title": title}

    def move_scene(self, scene_id: str, after_scene_id: str) -> dict:
        """Reordena una escena: la coloca justo despues de otra."""
        section = self._section("SCENES")
        el = self._scene_element(scene_id)
        anchor = self._scene_element(after_scene_id)
        if el is anchor:
            raise Yw7Error("No se puede mover una escena tras si misma.")
        section.remove(el)
        anchor.addnext(el)
        return {"scene_id": str(scene_id), "after": str(after_scene_id)}

    def delete_scene(self, scene_id: str) -> dict:
        section = self._section("SCENES")
        el = self._scene_element(scene_id)
        section.remove(el)
        for chapter in self._section("CHAPTERS").findall("CHAPTER"):
            scenes = chapter.find("Scenes")
            if scenes is None:
                continue
            for scid in scenes.findall("ScID"):
                if (scid.text or "") == str(scene_id):
                    scenes.remove(scid)
        return {"scene_id": str(scene_id), "deleted": True}

    def update_chapter(
        self,
        chapter_id: str,
        title: str | None = None,
        desc: str | None = None,
    ) -> dict:
        section = self._section("CHAPTERS")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion CHAPTERS.")
        target = None
        for el in section.findall("CHAPTER"):
            if self._txt(el, "ID") == str(chapter_id):
                target = el
                break
        if target is None:
            raise Yw7Error(f"No existe el capitulo ID={chapter_id}")
        changed = []
        if title is not None:
            self._set_text(target, "Title", title)
            changed.append("title")
        if desc is not None:
            self._set_text(target, "Desc", desc, cdata=True)
            changed.append("desc")
        return {"chapter_id": str(chapter_id), "changed": changed}

    def set_scene_characters(self, scene_id: str, character_ids: list[str]) -> dict:
        """Sustituye la lista de personajes de una escena.

        Mantiene la sangria del documento: `<Characters>` queda al nivel de
        sus hermanos dentro de `<SCENE>`, cada `<CharID>` un nivel mas
        adentro y la etiqueta de cierre al nivel del contenedor.
        """
        el = self._scene_element(scene_id)
        box = el.find("Characters")
        if box is None:
            box = self._append_element(el, "Characters")
        ids: list[str] = []
        for cid in character_ids:
            cid = str(cid).strip()
            if cid and cid not in ids:
                ids.append(cid)
        for child in list(box):
            box.remove(child)
        level = ""
        for child in el:
            if not isinstance(child.tag, str):
                continue
            indent = _line_indent(child.tail)
            if indent:
                level = indent
                break
        if not level:
            level = _line_indent(el.tail) + self._indent_unit(el)
        unit = self._indent_unit(el)
        inner = level + unit
        for cid in ids:
            node = etree.SubElement(box, "CharID")
            node.text = cid
            node.tail = "\n" + inner
        if ids:
            box[-1].tail = "\n" + level
            box.text = "\n" + inner
        else:
            box.text = "\n" + level
        box.tail = "\n" + level
        return {"scene_id": str(scene_id), "character_ids": ids}

    # ------------------------------------------------------------ serializado

    def _serialize_lf(self) -> str:
        """Serializa el arbol con saltos de linea LF (sin BOM)."""
        body = etree.tostring(self.root, encoding="unicode")
        body = body.replace("\r\n", "\n")
        if self._trailing and not body.endswith(self._trailing):
            body += self._trailing
        for tag, style in self._empty_style_by_tag.items():
            if style == "space":
                body = body.replace(f"<{tag}/>", f"<{tag} />")
            elif style == "expanded":
                body = body.replace(f"<{tag}/>", f"<{tag}></{tag}>")
        header = '<?xml version="1.0" encoding="utf-8"?>\n'
        return header + body

    @staticmethod
    def _split_units(text: str) -> list[tuple[str, str]]:
        """Divide el texto en (contenido, final_de_linea) respetando CRLF/LF."""
        units: list[tuple[str, str]] = []
        i = 0
        n = len(text)
        while i < n:
            j = text.find("\n", i)
            if j < 0:
                units.append((text[i:], ""))
                break
            if j > i and text[j - 1] == "\r":
                units.append((text[i : j - 1], "\r\n"))
            else:
                units.append((text[i:j], "\n"))
            i = j + 1
        return units

    def _merge_endings(self, new_text: str) -> str:
        """Reaplica los finales de linea originales en las partes no modificadas.

        Los bloques intactos se copian byte a byte del archivo original (asi se
        conservan CRLF estructurales y LF dentro del texto de las escenas); los
        bloques modificados usan el final de linea estructural del archivo.
        """
        orig_units = self._split_units(self._orig_text)
        new_units = self._split_units(new_text)
        matcher = difflib.SequenceMatcher(
            None,
            [content for content, _ in orig_units],
            [content for content, _ in new_units],
            autojunk=False,
        )
        out: list[str] = []
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag == "equal":
                for content, ending in orig_units[i1:i2]:
                    out.append(content + ending)
            else:
                for content, _ in new_units[j1:j2]:
                    out.append(content + self._struct_newline)
        return "".join(out)

    def to_bytes(self) -> bytes:
        new_text = self._serialize_lf()
        orig_norm = self._orig_text.replace("\r\n", "\n")
        if new_text == orig_norm:
            merged = self._orig_text
        else:
            merged = self._merge_endings(new_text)
        data = merged.encode("utf-8")
        return b"\xef\xbb\xbf" + data if self._has_bom else data
