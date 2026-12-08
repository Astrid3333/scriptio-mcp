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

# El campo <Status> de una escena guarda un entero, no un texto: PyWriter
# (implementacion independiente del formato .yw7 de yWriter 7) lo lee con
# int() y su modelo declara 1=Outline, 2=Draft, 3=1st Edit, 4=2nd Edit,
# 5=Done. Escribir el nombre ("Draft") produce un archivo que yWriter y
# PyWriter no pueden leer.
SCENE_STATUS_CODES = {
    "Outline": 1,
    "Draft": 2,
    "1st Edit": 3,
    "2nd Edit": 4,
    "Done": 5,
}
SCENE_STATUS_NAMES = {code: name for name, code in SCENE_STATUS_CODES.items()}
SCENE_STATUS_BY_NAME = {name.lower(): code for name, code in SCENE_STATUS_CODES.items()}
# Nombres que el propio MCP uso antes de conocer el formato; se conservan
# como alias, en el mismo orden de progreso que los nombres reales.
SCENE_STATUS_ALIASES = {
    "not started": 1,
    "revised": 3,
    "proofed": 4,
}
DEFAULT_SCENE_STATUS = 1


def scene_status_code(value) -> int:
    """Convierte un estado de escena al entero que guarda el archivo.

    Acepta el nombre canonico de yWriter ("Outline", "1st Edit"...), los
    alias historicos del MCP, un entero o su texto ("4").
    """
    if isinstance(value, bool):
        raise Yw7Error(f"Estado de escena desconocido: {value!r}")
    if isinstance(value, int):
        code = value
    else:
        text = str(value).strip()
        if text.isdigit():
            code = int(text)
        else:
            key = text.lower()
            code = SCENE_STATUS_BY_NAME.get(key, SCENE_STATUS_ALIASES.get(key))
            if code is None:
                raise Yw7Error(
                    f"Estado de escena desconocido: {value!r}. "
                    "Valores: "
                    + ", ".join(
                        f"{name} ({code})" for name, code in SCENE_STATUS_CODES.items()
                    )
                    + " (tambien se admite el numero)"
                )
    if code not in SCENE_STATUS_NAMES:
        raise Yw7Error(
            f"Estado de escena fuera de rango: {value!r} "
            f"(valores 1-5: {', '.join(SCENE_STATUS_NAMES[c] for c in sorted(SCENE_STATUS_NAMES))})"
        )
    return code


def scene_status_name(value) -> str:
    """Nombre canonico del estado; cadena vacia si el archivo no lo tiene."""
    try:
        code = scene_status_code(value)
    except Yw7Error:
        return ""
    return SCENE_STATUS_NAMES[code]


# Orden canonico de las etiquetas dentro de una escena. yWriter no exige un
# orden (el corpus tiene 57 secuencias distintas) y PyWriter lee cada
# etiqueta por nombre, asi que esta lista solo sirve para insertar las
# etiquetas nuevas en un sitio razonable sin reordenar las existentes.
SCENE_TAG_ORDER = (
    "ID",
    "Title",
    "Desc",
    "Tags",
    "ImageFile",
    "RTFFile",
    "Notes",
    "Unused",
    "Fields",
    "BelongsToChID",
    "Minute",
    "Hour",
    "Day",
    "SpecificDateMode",
    "SpecificDateTime",
    "LastsMinutes",
    "LastsHours",
    "LastsDays",
    "Field1",
    "Field2",
    "Field3",
    "Field4",
    "Status",
    "WordCount",
    "LetterCount",
    "Characters",
    "Locations",
    "Items",
    "SceneContent",
    "Goal",
    "Conflict",
    "Outcome",
)

CHAPTER_TAG_ORDER = (
    "ID",
    "Title",
    "Desc",
    "Unused",
    "Fields",
    "SortOrder",
    "Type",
    "ChapterType",
    "SectionStart",
    "Scenes",
)

# Tipos de escena segun yWriter 7.1.3: la pareja <Unused> + <Field_SceneType>
# dentro de <Fields> es la que la aplicacion lee para saber si una escena es
# normal, de notas, de tareas o esta sin usar.
SCENE_TYPE_CODES = {"normal": "", "notes": "1", "todo": "2", "unused": "0"}
SCENE_TYPE_NAMES = {code: name for name, code in SCENE_TYPE_CODES.items() if code}

# Secciones de un proyecto yWriter 7 en el orden en que las guarda la
# aplicacion. yWriter no exige un orden concreto (el corpus tiene 57
# secuencias distintas) y PyWriter lee cada seccion por nombre, pero al
# crear un proyecto desde cero se sigue el de la aplicacion.
NEW_PROJECT_SECTIONS = (
    "PROJECT",
    "LOCATIONS",
    "ITEMS",
    "CHARACTERS",
    "PROJECTNOTES",
    "PROJECTVARS",
    "PROJECTEXPS",
    "SCENES",
    "CHAPTERS",
)

# Nombres por defecto de las cuatro valoraciones del proyecto (Field1..Field4).
DEFAULT_FIELD_TITLES = ("Relevance", "Tension", "Humour", "Quality")

# Etiquetas que un proyecto nuevo lleva siempre en cada escena, aunque
# todavia no haya ninguna: son las que escribe yWriter.
NEW_PROJECT_SCENE_TAGS = ("BelongsToChID", "Field1")

# Contadores de palabras y letras: el mismo algoritmo de PyWriter (que es el
# que usa yWriter), para que un archivo creado aqui no aparezca con
# contadores que la aplicacion corrigeria al guardar.
_ADDITIONAL_WORD_LIMITS = re.compile(r"--|—|–")
_NO_WORD_LIMITS = re.compile(r"\[.+?\]|/\*.+?\*/|-|^\>", re.MULTILINE)
_NON_LETTERS = re.compile(r"\[.+?\]|/\*.+?\*/|\n|\r")


def count_words(text: str) -> int:
    """Palabras del texto de escena, como las cuenta PyWriter."""
    cleaned = _NO_WORD_LIMITS.sub("", _ADDITIONAL_WORD_LIMITS.sub(" ", text or ""))
    return len(cleaned.split())


def count_letters(text: str) -> int:
    """Letras del texto de escena, como las cuenta PyWriter."""
    return len(_NON_LETTERS.sub("", text or ""))


def _element_children(el) -> list:
    """Hijos que son etiquetas (ignora comentarios y Processing Instructions)."""
    return [child for child in el if isinstance(child.tag, str)]


def _mode(values: list[str]) -> str:
    """Valor mas frecuente; en caso de empate gana el primero."""
    if not values:
        return ""
    counts: dict[str, int] = {}
    for value in values:
        counts[value] = counts.get(value, 0) + 1
    best = values[0]
    for value in values:
        if counts[value] > counts[best]:
            best = value
    return best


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


def _cdata_text(text: str) -> str:
    """Cierra el CDATA sin romperlo si el texto contiene "]]>"."""
    return str(text).replace("]]>", "]]]]><![CDATA[>")


def build_new_project(title: str = "", author: str = "", desc: str = "") -> bytes:
    """Construye un proyecto yWriter 7 vacio, como lo guarda la aplicacion.

    El archivo lleva la cabecera, la seccion <PROJECT> con el titulo, el
    autor y los nombres de las cuatro valoraciones, y el resto de secciones
    vacias. Es la base sobre la que se anaden capitulos y escenas.
    """
    root = etree.Element("YWRITER7")
    root.text = "\n\t"
    sections = {}
    for name in NEW_PROJECT_SECTIONS:
        sections[name] = etree.SubElement(root, name)
    children = list(root)
    for index, child in enumerate(children):
        child.tail = "\n\t" if index < len(children) - 1 else "\n"

    project = sections["PROJECT"]
    project.text = "\n\t\t"
    values = [
        ("Ver", "7", False),
        ("Title", title, True),
        ("AuthorName", author, True),
        ("Desc", desc, True),
    ]
    for number, field_title in enumerate(DEFAULT_FIELD_TITLES, start=1):
        values.append((f"FieldTitle{number}", field_title, True))
    for index, (tag, value, cdata) in enumerate(values):
        child = etree.SubElement(project, tag)
        if cdata:
            child.text = etree.CDATA(_cdata_text(value))
        else:
            child.text = value
        child.tail = "\n\t\t" if index < len(values) - 1 else "\n\t"

    for name in NEW_PROJECT_SECTIONS:
        if name != "PROJECT":
            sections[name].text = "\n\t"

    body = etree.tostring(root, encoding="unicode")
    header = '<?xml version="1.0" encoding="utf-8"?>\n'
    return (header + body).encode("utf-8")


@dataclass
class Scene:
    id: str
    title: str = ""
    desc: str = ""
    notes: str = ""
    chapter_id: str = ""
    status: str = ""
    status_code: str = ""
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
            "status_code": self.status_code,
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
        self._unit_cache: str | None = None
        self._sep_cache: dict[str, str] = {}
        # Etiquetas que este proyecto lleva siempre, aunque todavia no haya
        # ninguna escena que las use (proyectos creados desde cero).
        self._forced_tags: set[str] = set()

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

    @classmethod
    def create_empty(
        cls,
        path: str | Path,
        title: str = "",
        author: str = "",
        desc: str = "",
    ) -> "Yw7Project":
        """Prepara en memoria un proyecto yWriter 7 vacio (no lo escribe).

        El proyecto tiene todas las secciones que yWriter espera y las
        etiquetas que la aplicacion pone en cada escena, para que al
        anadir capitulos y escenas el archivo sea indistinguible de uno
        creado a mano.
        """
        data = build_new_project(title, author, desc)
        parser = etree.XMLParser(
            remove_blank_text=False,
            resolve_entities=False,
            strip_cdata=False,
            huge_tree=True,
        )
        try:
            root = etree.fromstring(data, parser)
        except etree.XMLSyntaxError as exc:  # pragma: no cover - defensivo
            raise Yw7Error(f"El proyecto generado no es XML valido: {exc}") from exc
        project = cls(Path(path), etree.ElementTree(root), data)
        project._forced_tags.update(NEW_PROJECT_SCENE_TAGS)
        return project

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

    def _indent_unit(self) -> str:
        """Unidad de sangria deducida del propio documento."""
        if self._unit_cache is None:
            unit = "\t"
            for el in self.root.iter():
                if el is self.root:
                    continue
                kids = _element_children(el)
                if not kids:
                    continue
                parent_level = self._level(el)
                child_level = self._level(kids[0])
                if child_level.startswith(parent_level) and len(child_level) > len(
                    parent_level
                ):
                    unit = child_level[len(parent_level) :]
                    break
            self._unit_cache = unit
        return self._unit_cache

    def _level(self, el) -> str:
        """Sangria de la linea en la que se abre `el`.

        En XML plano el espacio entre etiquetas vive en `parent.text` (antes
        del primer hijo) y en `child.tail` (despues de cada hijo), asi que la
        sangria de un elemento se deduce del hermano anterior o, si es el
        primero, del texto de su padre.
        """
        prev = el.getprevious()
        if prev is not None:
            return _line_indent(prev.tail)
        parent = el.getparent()
        if parent is not None:
            return _line_indent(parent.text)
        return ""

    def _sep_for_level(self, level: str) -> str:
        """Espacio que el documento usa entre dos hermanos de esa sangria."""
        if level in self._sep_cache:
            return self._sep_cache[level]
        tails: list[str] = []
        for el in self.root.iter():
            kids = _element_children(el)
            if len(kids) < 2:
                continue
            if self._level(kids[0]) != level:
                continue
            tails.extend(k.tail or "" for k in kids[:-1])
        sep = _mode(tails) if tails else "\n" + level
        self._sep_cache[level] = sep
        return sep

    def _sep_for(self, parent, child_tag: str, level: str) -> str:
        """Separador entre los hijos de `parent`.

        Se busca primero en otros contenedores con hijos del mismo tipo (la
        convencion del archivo) y, si no hay, en los hermanos de esa sangria.
        """
        if child_tag:
            candidates: list[str] = []
            for el in self.root.iter():
                if el is parent:
                    continue
                kids = _element_children(el)
                if len(kids) < 2 or kids[0].tag != child_tag:
                    continue
                candidates.extend(k.tail or "" for k in kids[:-1])
            if candidates:
                return _mode(candidates)
        return self._sep_for_level(level)

    def _sep_close(self, parent, child_tag: str = "") -> tuple[str, str]:
        """(separador entre hijos, cierre tras el ultimo hijo) de un contenedor.

        En los archivos de yWriter todos los hijos de un contenedor se
        separan igual y el ultimo deja el espacio que lleva al cierre del
        contenedor. Los valores se copian del archivo: no se imponen.
        """
        kids = _element_children(parent)
        if len(kids) >= 2:
            sep = _mode([k.tail or "" for k in kids[:-1]])
            return sep, (kids[-1].tail or "")
        if len(kids) == 1:
            close = kids[0].tail or ""
            return self._sep_for(parent, child_tag, self._level(kids[0])), close
        level = self._level(parent)
        close = parent.text or "\n" + level
        return self._sep_for(parent, child_tag, level + self._indent_unit()), close

    def _insert(self, parent, tag: str, index: int | None = None, text=None):
        """Crea un hijo respetando la sangria y los saltos de linea del archivo.

        El patron se copia del propio documento: el separador entre hermanos
        y el cierre del contenedor se deducen de los hijos que ya hay.
        """
        kids = _element_children(parent)
        if not kids:
            level = self._level(parent)
            close = parent.text or "\n" + level
            parent.text = "\n" + level + self._indent_unit()
            new = etree.SubElement(parent, tag)
            new.text = text
            new.tail = close
            return new
        child_level = self._level(kids[0])
        sep, close = self._sep_close(parent, tag)
        if index is None:
            new = etree.SubElement(parent, tag)
            new.text = text
            new.tail = close
            prev = kids[-1]
            if _line_indent(prev.tail or "") != child_level:
                prev.tail = sep
            return new
        new = etree.Element(tag)
        new.text = text
        parent.insert(index, new)
        following = new.getnext()
        prev = new.getprevious()
        if following is None:
            new.tail = close
            if prev is not None and _line_indent(prev.tail or "") != child_level:
                prev.tail = sep
        else:
            new.tail = sep
            if prev is not None and _line_indent(prev.tail or "") != child_level:
                prev.tail = sep
            if _line_indent(following.tail or "") != child_level:
                following.tail = sep
        return new

    def _remove(self, parent, child) -> None:
        """Quita un hijo dejando el espacio del documento coherente."""
        prev = child.getprevious()
        tail = child.tail
        parent.remove(child)
        if prev is not None:
            if tail is not None:
                prev.tail = tail
            return
        if not _element_children(parent):
            parent.text = "\n" + self._level(parent)

    def _canonical_index(self, parent, order, tag: str) -> int | None:
        """Posicion en la que insertar `tag` segun el orden canonico.

        No reordena las etiquetas que ya hay: inserta la nueva despues de la
        ultima etiqueta existente que, en el orden canonico, va antes que ella.
        """
        if tag not in order:
            return None
        target = order.index(tag)
        kids = _element_children(parent)
        previous = None
        for child in kids:
            if child.tag in order and order.index(child.tag) < target:
                previous = child
        if previous is None:
            return 0 if kids else None
        if previous is kids[-1]:
            return None
        return list(parent).index(previous) + 1

    def _set_text(
        self,
        parent,
        tag: str,
        value: str | None,
        cdata: bool = False,
        order=None,
    ):
        """Escribe el texto de un hijo, creandolo si falta."""
        if value is None:
            return None
        child = parent.find(tag)
        if child is None:
            index = None
            if order is not None:
                index = self._canonical_index(parent, order, tag)
            child = self._insert(parent, tag, index=index)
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
        chapter_map = self._scene_chapter_map()
        for el in section.findall("SCENE"):
            scene_id = self._txt(el, "ID")
            status_code = self._txt(el, "Status").strip()
            fields_el = el.find("Fields")
            out.append(
                Scene(
                    id=scene_id,
                    title=self._txt(el, "Title"),
                    desc=self._txt(el, "Desc"),
                    notes=self._txt(el, "Notes"),
                    chapter_id=chapter_map.get(scene_id)
                    or self._txt(el, "BelongsToChID"),
                    status=scene_status_name(status_code) if status_code else "",
                    status_code=status_code,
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
                    scene_type=self._txt(fields_el, "Field_SceneType"),
                    scene_arcs=self._txt(fields_el, "Field_SceneArcs"),
                )
            )
        return out

    def _scene_chapter_map(self) -> dict[str, str]:
        """Capitulo de cada escena segun las listas <ScID> de los capitulos.

        Las listas `<ScID>` son la fuente autoritativa: son las que yWriter y
        PyWriter usan para ordenar el proyecto (PyWriter reconstruye la
        lista al guardar). `<BelongsToChID>` es solo una pista: en los
        proyectos de PyWriter no existe.
        """
        mapping: dict[str, str] = {}
        for chapter in self.chapters():
            for scene_id in chapter.scene_ids:
                mapping.setdefault(scene_id, chapter.id)
        return mapping

    def scene_chapter(self, scene_id: str) -> str:
        """Capitulo al que pertenece la escena ('' si no esta en ninguno)."""
        return self._scene_chapter_map().get(str(scene_id), "")

    def ordered_scenes(self) -> list[Scene]:
        """Escenas en el orden con el que se monta el manuscrito.

       Ese orden es el de las listas <ScID> de cada capitulo, tomadas en el
        orden de los capitulos; la seccion <SCENES> del archivo es solo el
        almacen y no coincide con el (es la razon de que `move_scene`
        reordene la lista <ScID> y no la seccion). Las escenas que no
        pertenecen a ningun capitulo van al final, en el orden en que
        aparecen en el archivo.
        """
        by_id = {scene.id: scene for scene in self.scenes()}
        ordered: list[Scene] = []
        seen: set[str] = set()
        for chapter in self.chapters():
            for scene_id in chapter.scene_ids:
                scene = by_id.get(str(scene_id))
                if scene is not None and scene.id not in seen:
                    ordered.append(scene)
                    seen.add(scene.id)
        for scene in self.scenes():
            if scene.id not in seen:
                ordered.append(scene)
                seen.add(scene.id)
        return ordered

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
            "status_code": scene.status_code,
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
            "campos_libres_nota": (
                "Field1..Field4 son las valoraciones (rating) de la escena, "
                "de 1 a 5; el nombre de cada una lo fija el proyecto en "
                "FieldTitle1..FieldTitle4."
            ),
            "variables_escena": {
                "Field_SceneType": scene.scene_type,
                "Field_SceneArcs": scene.scene_arcs,
            },
            "tipo_escena": self._scene_type_kind(scene.id),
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

    def _scene_type_kind(self, scene_id: str) -> str:
        """Tipo de escena segun yWriter: normal, notes, todo o unused.

        yWriter 7.1.3 codifica el tipo con la pareja <Unused> y
        <Fields><Field_SceneType>:

        | tipo   | <Unused> | Field_SceneType |
        |--------|----------|-----------------|
        | normal | no       | no / 0          |
        | notes  | si       | 1               |
        | todo   | si       | 2               |
        | unused | si       | no / 0          |
        """
        el = self._scene_element(scene_id)
        fields_el = el.find("Fields")
        code = self._txt(fields_el, "Field_SceneType").strip()
        if code == "1":
            return "notes"
        if code == "2":
            return "todo"
        if el.find("Unused") is not None:
            return "unused"
        return "normal"

    def _fields_element(self, scene_el, create: bool = False):
        """Contenedor <Fields> de una escena.

        yWriter guarda las variables de escena (Field_SceneType,
        Field_SceneArcs) dentro de <Fields>, no como etiquetas sueltas: es
        donde PyWriter las busca al leer.
        """
        fields = scene_el.find("Fields")
        if fields is None and create:
            index = self._canonical_index(scene_el, SCENE_TAG_ORDER, "Fields")
            fields = self._insert(scene_el, "Fields", index=index)
            fields.tail = self._fields_tail(self._level(fields))
        return fields

    def _fields_tail(self, level: str) -> str:
        """Espacio que el archivo deja despues de un bloque <Fields>.

        yWriter separa el bloque <Fields> con una linea en blanco; se copia
        la convencion del propio archivo.
        """
        for el in self.root.iter():
            if el.tag == "Fields":
                newlines = max((el.tail or "").count("\n"), 1)
                return "\n" * newlines + level
        return "\n" + level

    def _set_field(self, scene_el, name: str, value: str | None):
        """Escribe (o borra) una variable dentro de <Fields>."""
        if value is None:
            fields = scene_el.find("Fields")
            if fields is None:
                return None
            child = fields.find(name)
            if child is None:
                return None
            self._remove(fields, child)
            return None
        fields = self._fields_element(scene_el, create=True)
        child = fields.find(name)
        if child is None:
            child = self._insert(fields, name)
        child.text = str(value)
        return child

    def _set_scene_type(self, scene_el, kind: str) -> None:
        """Escribe el tipo de escena con la codificacion de yWriter."""
        if kind not in SCENE_TYPE_CODES:
            raise Yw7Error(
                f"Tipo de escena desconocido: {kind!r}. "
                "Valores: " + ", ".join(sorted(SCENE_TYPE_CODES))
            )
        code = SCENE_TYPE_CODES[kind]
        unused = scene_el.find("Unused")
        if kind == "normal":
            if unused is not None:
                self._remove(scene_el, unused)
            self._set_field(scene_el, "Field_SceneType", None)
            return
        if unused is None:
            index = self._canonical_index(scene_el, SCENE_TAG_ORDER, "Unused")
            unused = self._insert(scene_el, "Unused", index=index)
        unused.text = "-1"
        self._set_field(scene_el, "Field_SceneType", code)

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
            self._set_text(el, tag, value, cdata=cdata, order=SCENE_TAG_ORDER)
            changed.append(tag)

        write("Goal", goal, cdata=True)
        write("Conflict", conflict, cdata=True)
        write("Outcome", outcome, cdata=True)
        if tags is not None:
            cleaned = [t.strip() for t in tags if t and t.strip()]
            write("Tags", ";".join(cleaned), cdata=True)
        if status is not None:
            code = scene_status_code(status)
            self._set_text(el, "Status", str(code), order=SCENE_TAG_ORDER)
            changed.append("Status")

        for key, value in (campos_libres or {}).items():
            tag = key if key.startswith("Field") else f"Field{key}"
            if tag not in {f"Field{i}" for i in range(1, 5)}:
                raise Yw7Error(f"Campo libre desconocido: {key} (usa Field1..Field4)")
            rating = str(value).strip()
            if not rating.isdigit() or not 1 <= int(rating) <= 5:
                raise Yw7Error(
                    f"Valoracion invalida en {tag}: {value!r}. "
                    "Field1..Field4 son valoraciones de 1 a 5."
                )
            write(tag, rating)

        for key, value in (variables_escena or {}).items():
            if key not in ("Field_SceneType", "Field_SceneArcs"):
                raise Yw7Error(
                    f"Variable de escena desconocida: {key} "
                    "(usa Field_SceneType o Field_SceneArcs)"
                )
            if key == "Field_SceneType":
                kind = {"1": "notes", "2": "todo", "0": "unused"}.get(
                    str(value).strip(), "normal"
                )
                self._set_scene_type(el, kind)
                changed.append("Field_SceneType")
            else:
                self._set_field(el, key, str(value))
                changed.append(key)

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
            self._set_text(el, "Title", title, cdata=True, order=SCENE_TAG_ORDER)
            changed.append("title")
        if desc is not None:
            self._set_text(el, "Desc", desc, cdata=True, order=SCENE_TAG_ORDER)
            changed.append("desc")
        if notes is not None:
            self._set_text(el, "Notes", notes, cdata=True, order=SCENE_TAG_ORDER)
            changed.append("notes")
        if content is not None:
            self._set_text(
                el, "SceneContent", content, cdata=True, order=SCENE_TAG_ORDER
            )
            changed.append("content")
            self._set_text(el, "WordCount", str(count_words(content)))
            self._set_text(el, "LetterCount", str(count_letters(content)))
        if status is not None:
            code = scene_status_code(status)
            self._set_text(el, "Status", str(code), order=SCENE_TAG_ORDER)
            changed.append("status")
        if chapter_id is not None:
            self._move_scene_to_chapter(scene_id, str(chapter_id))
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

    def _uses_tag(self, tag: str) -> bool:
        """True si alguna escena del proyecto usa esa etiqueta."""
        if tag in self._forced_tags:
            return True
        section = self._section("SCENES")
        if section is None:
            return False
        for el in section.findall("SCENE"):
            if el.find(tag) is not None:
                return True
        return False

    def _chapter_element(self, chapter_id: str):
        section = self._section("CHAPTERS")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion CHAPTERS.")
        for el in section.findall("CHAPTER"):
            if self._txt(el, "ID") == str(chapter_id):
                return el
        raise Yw7Error(f"No existe el capitulo ID={chapter_id}")

    def _chapter_scene_box(self, chapter_el, create: bool = False):
        """Caja <Scenes> de un capitulo (la lista de <ScID>)."""
        box = chapter_el.find("Scenes")
        if box is None and create:
            index = self._canonical_index(chapter_el, CHAPTER_TAG_ORDER, "Scenes")
            box = self._insert(chapter_el, "Scenes", index=index)
        return box

    def _find_scid(self, box, scene_id: str):
        for scid in box.findall("ScID"):
            if (scid.text or "").strip() == str(scene_id):
                return scid
        return None

    def _add_scene_to_chapter(
        self, chapter_el, scene_id: str, after_scene_id: str | None = None
    ) -> None:
        """Anade la escena al final (o tras otra) de la lista del capitulo."""
        box = self._chapter_scene_box(chapter_el, create=True)
        if after_scene_id:
            anchor = self._find_scid(box, str(after_scene_id))
            if anchor is None:
                raise Yw7Error(
                    f"La escena ID={after_scene_id} no esta en el capitulo; "
                    "no se puede colocar la escena nueva despues de ella."
                )
            sep, close = self._sep_close(box, "ScID")
            scid = etree.Element("ScID")
            scid.text = str(scene_id)
            anchor.addnext(scid)
            anchor.tail = sep
            following = scid.getnext()
            scid.tail = close if following is None else sep
        else:
            scid = self._insert(box, "ScID")
            scid.text = str(scene_id)

    def _remove_scene_from_chapter(self, chapter_el, scene_id: str) -> bool:
        box = self._chapter_scene_box(chapter_el)
        if box is None:
            return False
        scid = self._find_scid(box, str(scene_id))
        if scid is None:
            return False
        self._remove(box, scid)
        return True

    def _move_scene_to_chapter(self, scene_id: str, chapter_id: str) -> None:
        """Cambia de capitulo una escena (mueve su <ScID>)."""
        target = self._chapter_element(chapter_id)
        current = self.scene_chapter(scene_id)
        if current and current != chapter_id:
            self._remove_scene_from_chapter(self._chapter_element(current), scene_id)
        if current != chapter_id:
            self._add_scene_to_chapter(target, scene_id)
        el = self._scene_element(scene_id)
        if self._uses_tag("BelongsToChID"):
            self._set_text(el, "BelongsToChID", chapter_id, order=SCENE_TAG_ORDER)

    def _resolve_chapter(self, chapter_id: str | None, after_scene_id: str | None):
        """Capitulo donde crear una escena y su identificador."""
        if chapter_id:
            return self._chapter_element(chapter_id), str(chapter_id)
        if after_scene_id:
            owner = self.scene_chapter(str(after_scene_id))
            if not owner:
                raise Yw7Error(
                    f"La escena ID={after_scene_id} no pertenece a ningun capitulo; "
                    "indica chapter_id para saber donde crear la escena nueva."
                )
            return self._chapter_element(owner), owner
        chapters = self.chapters()
        if len(chapters) == 1:
            return self._chapter_element(chapters[0].id), chapters[0].id
        if not chapters:
            raise Yw7Error(
                "El proyecto no tiene capitulos; crea uno antes de anadir escenas."
            )
        raise Yw7Error(
            "El proyecto tiene varios capitulos: indica chapter_id "
            "(o after_scene_id) para decidir donde crear la escena."
        )

    def create_scene(
        self,
        title: str,
        content: str = "",
        chapter_id: str | None = None,
        desc: str = "",
        status: str = "",
        after_scene_id: str | None = None,
    ) -> dict:
        """Crea una escena nueva y la registra en el capitulo que le toca.

        La escena se escribe con las etiquetas que yWriter espera (id, titulo,
        estado como numero, contadores y cajas de personajes, localizaciones e
        items) y con la misma convencion de sangrias que el archivo. No se
        copian las etiquetas de otra escena: una escena nueva no hereda el
        estado ni las notas de otra.
        """
        section = self._section("SCENES")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion SCENES.")
        chapter_el, owner = self._resolve_chapter(chapter_id, after_scene_id)
        new_id = self._next_id("SCENES", "SCENE")
        el = self._insert(section, "SCENE")
        self._set_text(el, "ID", new_id, order=SCENE_TAG_ORDER)
        self._set_text(el, "Title", title, cdata=True, order=SCENE_TAG_ORDER)
        if desc:
            self._set_text(el, "Desc", desc, cdata=True, order=SCENE_TAG_ORDER)
        if self._uses_tag("BelongsToChID"):
            self._set_text(el, "BelongsToChID", owner, order=SCENE_TAG_ORDER)
        if self._uses_tag("Field1"):
            for i in range(1, 5):
                self._set_text(el, f"Field{i}", "1", order=SCENE_TAG_ORDER)
        code = scene_status_code(status) if status else DEFAULT_SCENE_STATUS
        self._set_text(el, "Status", str(code), order=SCENE_TAG_ORDER)
        self._set_text(el, "WordCount", str(count_words(content)))
        self._set_text(el, "LetterCount", str(count_letters(content)))
        for box_tag in ("Characters", "Locations", "Items"):
            index = self._canonical_index(el, SCENE_TAG_ORDER, box_tag)
            box = self._insert(el, box_tag, index=index)
            box.text = "\n" + self._level(box)
        self._set_text(el, "SceneContent", content, cdata=True, order=SCENE_TAG_ORDER)
        self._add_scene_to_chapter(chapter_el, new_id, after_scene_id)
        return {"scene_id": new_id, "title": title, "chapter_id": owner}

    def move_scene(self, scene_id: str, after_scene_id: str) -> dict:
        """Reordena una escena dentro de su capitulo.

        El orden de las escenas es el de las listas <ScID> de cada capitulo
        (es el orden con el que yWriter y PyWriter montan el manuscrito); la
        seccion <SCENES> del archivo es solo el almacen.
        """
        scene_id = str(scene_id)
        after = str(after_scene_id)
        if scene_id == after:
            raise Yw7Error("No se puede mover una escena tras si misma.")
        chapter_id = self.scene_chapter(scene_id)
        if not chapter_id:
            raise Yw7Error(
                f"La escena ID={scene_id} no pertenece a ningun capitulo "
                "(no esta en ninguna lista <ScID>)."
            )
        anchor_chapter = self.scene_chapter(after)
        if not anchor_chapter:
            raise Yw7Error(
                f"La escena ID={after} no pertenece a ningun capitulo, "
                "asi que no se puede usar como referencia."
            )
        if anchor_chapter != chapter_id:
            raise Yw7Error(
                f"La escena ID={scene_id} esta en el capitulo {chapter_id} y "
                f"la escena ID={after} en el {anchor_chapter}: no se puede "
                "reordenar dentro de capitulos distintos."
            )
        box = self._chapter_scene_box(self._chapter_element(chapter_id))
        scid = self._find_scid(box, scene_id)
        anchor = self._find_scid(box, after)
        if scid is None or anchor is None:
            raise Yw7Error(
                f"No se puede reordenar: la escena ID={scene_id} no esta en la "
                f"lista <ScID> del capitulo {chapter_id}."
            )
        sep, close = self._sep_close(box, "ScID")
        box.remove(scid)
        anchor.addnext(scid)
        anchor.tail = sep
        following = scid.getnext()
        scid.tail = close if following is None else sep
        last = _element_children(box)[-1]
        if last.tail != close:
            last.tail = close
        return {
            "scene_id": scene_id,
            "after": after,
            "chapter_id": chapter_id,
        }

    def delete_scene(self, scene_id: str) -> dict:
        section = self._section("SCENES")
        el = self._scene_element(scene_id)
        section.remove(el)
        chapters = self._section("CHAPTERS")
        if chapters is not None:
            for chapter in chapters.findall("CHAPTER"):
                scenes = chapter.find("Scenes")
                if scenes is None:
                    continue
                for scid in scenes.findall("ScID"):
                    if (scid.text or "").strip() == str(scene_id):
                        self._remove(scenes, scid)
        return {"scene_id": str(scene_id), "deleted": True}

    def create_chapter(self, title: str, desc: str = "") -> dict:
        """Crea un capitulo nuevo (vacio) al final de la seccion CHAPTERS.

        El capitulo se escribe con la forma que usa yWriter 7: ID, Title,
        SortOrder, Type y ChapterType (0 = capitulo normal), y su lista
        <Scenes> vacia, lista para ir anclando escenas con su <ScID>.
        """
        section = self._section("CHAPTERS")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion CHAPTERS.")
        chapter_id = self._next_id("CHAPTERS", "CHAPTER")
        chapter = self._insert(section, "CHAPTER")
        self._set_text(chapter, "ID", chapter_id, order=CHAPTER_TAG_ORDER)
        self._set_text(chapter, "Title", title, cdata=True, order=CHAPTER_TAG_ORDER)
        if desc:
            self._set_text(chapter, "Desc", desc, cdata=True, order=CHAPTER_TAG_ORDER)
        sort_order = len(section.findall("CHAPTER"))
        self._set_text(chapter, "SortOrder", str(sort_order), order=CHAPTER_TAG_ORDER)
        self._set_text(chapter, "Type", "0", order=CHAPTER_TAG_ORDER)
        self._set_text(chapter, "ChapterType", "0", order=CHAPTER_TAG_ORDER)
        box = self._chapter_scene_box(chapter, create=True)
        if not box.findall("ScID"):
            box.text = self._sep_for_level(self._level(box))
        return {"chapter_id": chapter_id, "title": title}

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

    def apply_template(self, template: str = "tres_actos") -> dict:
        """Crea un capitulo por acto y una escena por beat de la plantilla.

        La plantilla se anade al final: no borra ni modifica lo que ya hay.
        Es la misma operacion que ofrece el MCP, para que la interfaz web y
        las herramientas den exactamente el mismo resultado.
        """
        from scriptio import templates as templates_lib

        try:
            tpl = templates_lib.get_template(template)
        except ValueError as exc:
            raise Yw7Error(str(exc)) from exc
        created_chapters: list[str] = []
        created_scenes: list[str] = []
        for chapter in tpl.chapters:
            chapter_result = self.create_chapter(chapter.title, chapter.desc)
            chapter_id = chapter_result["chapter_id"]
            created_chapters.append(chapter_id)
            for scene in chapter.scenes:
                result = self.create_scene(
                    scene.title,
                    content="",
                    chapter_id=chapter_id,
                )
                scene_id = result["scene_id"]
                created_scenes.append(scene_id)
                if scene.goal or scene.conflict or scene.outcome:
                    self.set_scene_metadata(
                        scene_id,
                        goal=scene.goal or None,
                        conflict=scene.conflict or None,
                        outcome=scene.outcome or None,
                    )
        return {
            "template": tpl.name,
            "chapters": created_chapters,
            "scenes": created_scenes,
            "chapter_count": len(created_chapters),
            "scene_count": len(created_scenes),
        }

    def create_character(
        self,
        title: str,
        full_name: str = "",
        aka: str = "",
        bio: str = "",
    ) -> dict:
        """Crea un personaje en la seccion <CHARACTERS>.

        La ficha lleva las etiquetas que yWriter escribe (ID, Title,
        SortOrder, AKA, Bio y FullName) con la sangria del documento.
        """
        section = self._section("CHARACTERS")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion CHARACTERS.")
        new_id = self._next_id("CHARACTERS", "CHARACTER")
        el = self._insert(section, "CHARACTER")
        self._set_text(el, "ID", new_id)
        self._set_text(el, "Title", title, cdata=True)
        sort_order = len(section.findall("CHARACTER"))
        self._set_text(el, "SortOrder", str(sort_order))
        self._set_text(el, "AKA", aka, cdata=True)
        self._set_text(el, "Bio", bio, cdata=True)
        self._set_text(el, "FullName", full_name, cdata=True)
        return {"character_id": new_id, "title": title}

    def create_location(self, title: str, desc: str = "") -> dict:
        """Crea una localizacion en la seccion <LOCATIONS>."""
        section = self._section("LOCATIONS")
        if section is None:
            raise Yw7Error("El proyecto no tiene seccion LOCATIONS.")
        new_id = self._next_id("LOCATIONS", "LOCATION")
        el = self._insert(section, "LOCATION")
        self._set_text(el, "ID", new_id)
        self._set_text(el, "Title", title, cdata=True)
        self._set_text(el, "Desc", desc, cdata=True)
        sort_order = len(section.findall("LOCATION"))
        self._set_text(el, "SortOrder", str(sort_order))
        return {"location_id": new_id, "title": title}

    def set_scene_locations(self, scene_id: str, location_ids: list[str]) -> dict:
        """Sustituye la lista de localizaciones de una escena."""
        el = self._scene_element(scene_id)
        box = el.find("Locations")
        if box is None:
            index = self._canonical_index(el, SCENE_TAG_ORDER, "Locations")
            box = self._insert(el, "Locations", index=index)
        ids: list[str] = []
        for lid in location_ids:
            lid = str(lid).strip()
            if lid and lid not in ids:
                ids.append(lid)
        for child in list(box):
            self._remove(box, child)
        if not ids:
            box.text = "\n" + self._level(box)
            return {"scene_id": str(scene_id), "location_ids": ids}
        for lid in ids:
            node = self._insert(box, "LocID")
            node.text = lid
        return {"scene_id": str(scene_id), "location_ids": ids}

    def set_scene_characters(self, scene_id: str, character_ids: list[str]) -> dict:
        """Sustituye la lista de personajes de una escena.

        Mantiene la sangria del documento: `<Characters>` queda al nivel de
        sus hermanos dentro de `<SCENE>`, cada `<CharID>` un nivel mas
        adentro y la etiqueta de cierre al nivel del contenedor.
        """
        el = self._scene_element(scene_id)
        box = el.find("Characters")
        if box is None:
            index = self._canonical_index(el, SCENE_TAG_ORDER, "Characters")
            box = self._insert(el, "Characters", index=index)
        ids: list[str] = []
        for cid in character_ids:
            cid = str(cid).strip()
            if cid and cid not in ids:
                ids.append(cid)
        for child in list(box):
            self._remove(box, child)
        if not ids:
            box.text = "\n" + self._level(box)
            return {"scene_id": str(scene_id), "character_ids": ids}
        for cid in ids:
            node = self._insert(box, "CharID")
            node.text = cid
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
