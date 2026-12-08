"""Parser de Fountain: guiones en texto plano con tipos neutrales.

La clasificacion de cada linea reproduce la del importador de Trelby 2.4
(``trelby/myimport.py``), que es la que el crosscheck contrasta con la
aplicacion original. Los tipos son neutrales: cada formato decide que hacer
con ellos. Trelby los convierte en lineas de screenplay; yWriter los
convierte en escenas, dialogo, notas y localizaciones.

Decisiones que se Away de la aplicacion original:

* Las secciones (``# Titulo``) y las sinopsis (``= Resumen``) se conservan
  como notas. Es lo que hace Trelby con su opcion por defecto ("Import
  section/synopsis as notes") y lo que la documentacion del importador
  prometia; antes se descartaban, que era una divergencia invisible porque
  el corpus de verificacion no tenia ninguna linea de ese tipo.
* La linea ``===`` se marca como salto de pagina (``page_break``) pero se
  clasifica como accion, igual que en Trelby, para no cambiar como se
  agrupan los elementos.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

# Tipos de linea neutrales.
FT_ACTION = "action"
FT_SCENE = "scene"
FT_CHARACTER = "character"
FT_DIALOGUE = "dialogue"
FT_PAREN = "parenthetical"
FT_TRANSITION = "transition"
FT_NOTE = "note"

# Subtipos de las notas: distinguishlas permite que cada formato las
# coloque donde le resulta natural.
FK_NOTE = "note"
FK_SECTION = "section"
FK_SYNOPSIS = "synopsis"

TWOSPACE = "  "

# Expresiones regulares del marcado Markdown que se quita al importar.
_FDX_RE_BOLD = re.compile(r"\*\*(?=\S)(.+?[*_]*)(?<=\S)\*\*")
_FDX_RE_ITALIC = re.compile(r"\*([^\s].*?)\*(?!\*)")
_FDX_RE_UNDERLINE = re.compile(r"_(?=\S)([^_]+)(?<=\S)_")
_BONEYARD_RE = re.compile(r"/\*.*?\*/", flags=re.DOTALL)
_LITERAL_STAR = "Aq7RR"

# Portada: la primera linea con una sola ":" y sin "fade" al principio es
# el inicio de la portada; las claves continues son las que llevan tres o
# mas espacios al principio.
_TITLE_KEYWORD = re.compile(r"^([A-za-z][^:]+:)")
_TITLE_CONTINUE = re.compile(r"^\s\s\s+")


class FountainError(ValueError):
    """El texto no se puede leer como un guion Fountain."""


@dataclass
class FountainLine:
    """Una linea clasificada del guion."""

    type: str
    text: str
    last: bool = False
    kind: str = ""

    @property
    def page_break(self) -> bool:
        """True si la linea es un salto de Fountain (``===``)."""
        return self.kind == "page_break"

    @property
    def section(self) -> bool:
        """True si la linea es una seccion (``#``) o una sinopsis (``=``)."""
        return self.kind in (FK_SECTION, FK_SYNOPSIS)


@dataclass
class FountainDocument:
    """Un guion Fountain clasificado."""

    titles: list[tuple[str, list[str]]] = field(default_factory=list)
    lines: list[FountainLine] = field(default_factory=list)

    @property
    def elements(self) -> list[list[FountainLine]]:
        """Agrupa las lineas en elementos (cada uno termina con salto final)."""
        elements: list[list[FountainLine]] = []
        current: list[FountainLine] = []
        for line in self.lines:
            current.append(line)
            if line.last:
                elements.append(current)
                current = []
        if current:
            elements.append(current)
        return elements

    def title_value(self, *keys: str) -> str:
        """Valor de la portada para la primera clave que exista."""
        wanted = {key.lower().rstrip(":") for key in keys}
        for key, values in self.titles:
            if key.lower().rstrip(":") in wanted and values:
                return values[0]
        return ""


def fix_newlines(text: str) -> str:
    """Equivalente de ``util.fixNL`` de Trelby: un solo tipo de salto."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def to_input_str(text: str) -> str:
    """Equivalente de ``util.toInputStr``: quita el salto de pagina yTabs."""
    return str(text).replace("\f", "").replace("\t", "|")


def unmarkdown(text: str) -> str:
    """Quita el marcado Markdown como hace el importador de Trelby."""
    text = text.replace("\\*", _LITERAL_STAR)
    for pattern in (_FDX_RE_BOLD, _FDX_RE_ITALIC, _FDX_RE_UNDERLINE):
        text = pattern.sub(r"\1", text)
    return text.replace(_LITERAL_STAR, "*")


def _is_scene(text: str) -> bool:
    if text.endswith(TWOSPACE):
        return False
    if text.startswith(".") and not text.startswith(".."):
        return True
    upper = text.upper()
    if re.match(r"^(INT|EXT|EST)[ .]", upper):
        return True
    if re.match(r"^(INT\.?/EXT\.?)[ .]", upper):
        return True
    if re.match(r"^I/E[ .]", upper):
        return True
    return False


def _is_transition(text: str) -> bool:
    return (text.isupper() and text.endswith("TO:")) or (
        text.startswith(">") and not text.endswith("<")
    )


def _is_centered(text: str) -> bool:
    return text.startswith(">") and text.endswith("<")


def _is_page_break(text: str) -> bool:
    return text.startswith("===") and text.lstrip("=") == ""


def _is_note(text: str) -> bool:
    return text.startswith("[[") and text.endswith("]]")


def _is_section(text: str) -> bool:
    return text.startswith("#")


def _is_synopsis(text: str) -> bool:
    return text.startswith("=") and not text.startswith("==")


def _extract_titles(prelines: list[str]) -> tuple[list[tuple[str, list[str]]], list[str]]:
    """Separa la portada inicial del cuerpo del guion, como hace Trelby.

    Devuelve los pares (clave, valores) de la portada y las lineas que
    pertenecen al guion.
    """
    count = 0
    while count < len(prelines) and prelines[count] != "":
        count += 1
    if count == 0:
        return [], prelines
    first = prelines[0].expandtabs(4).lstrip().lower()
    if first.startswith("fade") or first.count(":") != 1:
        return [], prelines

    gathered: list[tuple[str, list[str]]] = []
    rejects: list[str] = []
    index = 0
    line = prelines[0]
    while line != "" and index < len(prelines):
        match = [part.strip() for part in _TITLE_KEYWORD.split(line)]
        if len(match) == 3:
            if match[2] == "":
                follows: list[str] = []
                index += 1
                while index < len(prelines) and _TITLE_CONTINUE.match(prelines[index]):
                    follows.append(prelines[index].strip("_* \t"))
                    index += 1
                index -= 1
                gathered.append((match[1], follows))
            else:
                gathered.append((match[1], [match[2].strip("_* \t")]))
        else:
            line += TWOSPACE
            rejects.append(line)
        index += 1
        line = prelines[index] if index < len(prelines) else ""
    return gathered, rejects + prelines[count + 1 :]


def parse_fountain_text(text: str) -> FountainDocument:
    """Clasifica un guion Fountain en lineas con tipo neutral.

    El algoritmo sigue el del importador de Trelby: primera pasada para
    clasificar cada linea y segunda pasada para marcar los finales de
    elemento.
    """
    if not text.strip():
        raise FountainError("El texto Fountain esta vacio.")
    data = fix_newlines(text)
    data = _BONEYARD_RE.sub("", data)
    prelines = data.split("\n")
    for index, line in enumerate(prelines):
        try:
            line.encode("ISO-8859-1")
        except UnicodeEncodeError:
            prelines[index] = line.encode("UTF-8", "ignore").decode("UTF-8", "ignore")

    gathered, prelines = _extract_titles(prelines)

    tab_width = 4
    lines = [
        to_input_str(line.expandtabs(tab_width)) if line != TWOSPACE else TWOSPACE
        for line in prelines
    ]

    classified: list[FountainLine] = []

    def previous_type() -> str:
        if not classified:
            return FT_ACTION
        return classified[-1].type

    def previous_empty() -> bool:
        return bool(classified) and classified[-1].text == ""

    def previous_is(ltype: str) -> bool:
        return bool(classified) and classified[-1].type == ltype

    def next_empty(index: int) -> bool:
        return index + 1 < len(lines) and lines[index + 1] == ""

    skip = False
    for index, text in enumerate(lines):
        if skip:
            skip = False
            continue
        stripped = text.lstrip()
        line = FountainLine(FT_ACTION, text)
        if text == "" or _is_centered(text) or _is_page_break(text):
            if _is_page_break(text):
                line.kind = "page_break"
        elif text == TWOSPACE:
            line.type = previous_type()
        elif _is_scene(text):
            line.type = FT_SCENE
            line.text = stripped[1:] if stripped.startswith(".") else stripped
        elif _is_transition(stripped) and previous_empty() and next_empty(index):
            line.type = FT_TRANSITION
            if line.text.startswith(">"):
                line.text = stripped[1:].lstrip()
        elif text.isupper() and previous_empty() and not next_empty(index):
            line.type = FT_CHARACTER
            if text.endswith(TWOSPACE):
                line.type = FT_ACTION
        elif stripped.startswith("(") and stripped.endswith(")") and (
            previous_is(FT_CHARACTER) or previous_is(FT_DIALOGUE)
        ):
            line.type = FT_PAREN
        elif (
            previous_is(FT_CHARACTER)
            or previous_is(FT_DIALOGUE)
            or previous_is(FT_PAREN)
        ):
            line.type = FT_DIALOGUE
        elif _is_note(stripped):
            line.type = FT_NOTE
            line.text = stripped.strip("[]")
            line.kind = FK_NOTE
        elif _is_section(text) or _is_synopsis(text):
            line.type = FT_NOTE
            line.text = stripped.lstrip("=#")
            line.kind = FK_SECTION if _is_section(text) else FK_SYNOPSIS

        if line.text == TWOSPACE:
            pass
        elif line.type != FT_ACTION:
            line.text = line.text.lstrip()
        else:
            trimmed = line.text.rstrip()
            if _is_centered(trimmed):
                trimmed = trimmed[1:-1].strip()
                width = 60
                if len(trimmed) < width:
                    trimmed = " " * ((width - len(trimmed)) // 2) + trimmed
            line.text = trimmed
        line.text = unmarkdown(line.text)
        if line.type == FT_CHARACTER and line.text.endswith("^"):
            line.text = line.text[:-1]
        classified.append(line)

    result: list[FountainLine] = []

    def last_is_forced() -> bool:
        """True si la ultima linea sigue abierta (aun no cierra su elemento)."""
        return bool(result) and not result[-1].last

    def make_last_last() -> None:
        if result:
            result[-1].last = True

    for line in classified:
        if line.text == "":
            if last_is_forced():
                make_last_last()
            else:
                result.append(line)
        elif not result or result[-1].type != line.type:
            make_last_last()
            result.append(line)
        else:
            result.append(line)
    make_last_last()
    if not result:
        raise FountainError("El texto Fountain no contiene lineas importables.")
    return FountainDocument(titles=gathered, lines=result)


def parse_fountain(path: str | Path) -> FountainDocument:
    """Clasifica un archivo Fountain (``.fountain``)."""
    data = Path(path).read_bytes().decode("utf-8", "replace")
    return parse_fountain_text(data)
