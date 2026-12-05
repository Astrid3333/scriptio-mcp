"""Importacion de guiones a .trelby: Fountain, Final Draft XML (FDX) y Celtx.

Los importadores replican la logica de ``trelby/myimport.py`` de Trelby 2.4.
La cabecera del ``.trelby`` generado sale de una plantilla creada por la propia
aplicacion (``templates/blank.trelby``), de modo que el archivo resultante se
abre en Trelby con su configuracion por defecto y solo hay que sustituir el
cuerpo del guion.

Opciones del importador de Fountain: Trelby pregunta al usuario si quiere
importar la portada, los titulos como accion, quitar el marcado Markdown y
convertir secciones y sinopsis en notas. Aqui se usan los equivalentes mas
utiles: la portada se importa como titulos, el marcado se quita y las
secciones y sinopsis se conservan como notas.
"""
from __future__ import annotations

import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

from trelby_format import ScriptLine, TrelbyError

TEMPLATE = Path(__file__).resolve().parent / "templates" / "blank.trelby"

TWOSPACE = "  "

# Tipos de elemento de Trelby en su nombre textual.
LT_ACTION = "action"
LT_SCENE = "scene"
LT_CHARACTER = "character"
LT_DIALOGUE = "dialogue"
LT_PAREN = "parenthetical"
LT_TRANSITION = "transition"
LT_SHOT = "shot"
LT_ACTBREAK = "act_break"
LT_NOTE = "note"

# Caracter con el que Trelby guarda cada tipo en el archivo .trelby.
TYPE_CHARS = {
    LT_SCENE: "\\",
    LT_ACTION: ".",
    LT_CHARACTER: "_",
    LT_DIALOGUE: ":",
    LT_PAREN: "(",
    LT_TRANSITION: "/",
    LT_SHOT: "=",
    LT_ACTBREAK: "@",
    LT_NOTE: "%",
}

FDX_TYPES = {
    "Action": LT_ACTION,
    "Character": LT_CHARACTER,
    "Dialogue": LT_DIALOGUE,
    "Parenthetical": LT_PAREN,
    "Scene Heading": LT_SCENE,
    "Shot": LT_SHOT,
    "Transition": LT_TRANSITION,
}

CELTX_TYPES = {
    "action": LT_ACTION,
    "character": LT_CHARACTER,
    "dialog": LT_DIALOGUE,
    "parenthetical": LT_PAREN,
    "sceneheading": LT_SCENE,
    "shot": LT_SHOT,
    "transition": LT_TRANSITION,
    "act": LT_ACTBREAK,
}

# Expresiones regulares del marcado Markdown que Trelby quita al importar.
_FDX_RE_BOLD = re.compile(r"\*\*(?=\S)(.+?[*_]*)(?<=\S)\*\*")
_FDX_RE_ITALIC = re.compile(r"\*([^\s].*?)\*(?!\*)")
_FDX_RE_UNDERLINE = re.compile(r"_(?=\S)([^_]+)(?<=\S)_")
_BONEYARD_RE = re.compile(r"/\*.*?\*/", flags=re.DOTALL)
_LITERAL_STAR = "Aq7RR"

# Portada: Trelby reemplaza los titulos por defecto (Titulo, Autor, Contacto)
# o anade los nuevos al final de la pagina.
_TITLE_KEYWORD = re.compile(r"^([A-za-z][^:]+:)")
_TITLE_CONTINUE = re.compile(r"^\s\s\s+")


@dataclass
class TitleString:
    """Una linea de la portada, con el formato que guarda Trelby."""

    items: list[str]
    x: float = 0.0
    y: float = 0.0
    size: int = 12
    is_centered: bool = True
    is_right_justified: bool = False
    is_bold: bool = False
    is_italic: bool = False
    is_underlined: bool = False
    font: str = "Courier"

    def to_line(self) -> str:
        flags = ""
        for char, value in zip(
            "crbiu",
            (
                self.is_centered,
                self.is_right_justified,
                self.is_bold,
                self.is_italic,
                self.is_underlined,
            ),
        ):
            if value:
                flags += char
        items = "\\n".join(item.replace("\\", "\\\\") for item in self.items)
        return "#Title-String %f,%f,%d,%s,%s,,%s" % (
            self.x,
            self.y,
            self.size,
            flags,
            self.font,
            items,
        )


def default_title_strings() -> list[TitleString]:
    """Portada por defecto de Trelby para un guion nuevo."""
    return [
        TitleString(
            ["UNTITLED SCREENPLAY"], y=105.0, size=24, is_bold=True, font="Helvetica"
        ),
        TitleString(["by", "", "My Name Here"], y=120.46),
        TitleString(
            ["123/456-7890", "no.such@thing.com"], x=15.0, y=248.46, is_centered=False
        ),
    ]


NAME_BY_CHAR = {value: key for key, value in TYPE_CHARS.items()}


def clean_input(text: str) -> str:
    """Limpieza de entrada de Trelby (identidad en la version actual)."""
    return text
def to_input_str(text: str) -> str:
    """Equivalente de ``util.toInputStr``: quita el salto de pagina yTabs."""
    return str(text).replace("\f", "").replace("\t", "|")


def fix_newlines(text: str) -> str:
    """Equivalente de ``util.fixNL``."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def unmarkdown(text: str) -> str:
    """Quita el marcado Markdown como hace el importador de Trelby."""
    text = text.replace("\\*", _LITERAL_STAR)
    for pattern in (_FDX_RE_BOLD, _FDX_RE_ITALIC, _FDX_RE_UNDERLINE):
        text = pattern.sub(r"\1", text)
    return text.replace(_LITERAL_STAR, "*")


def _add_element(lines: list[ScriptLine], lt: str, texts: list[str]) -> None:
    """Anade un elemento: lineas forzadas y la ultima con salto final."""
    if not texts:
        return
    if not texts[-1] and len(texts) > 1:
        texts = texts[:-1]
    char = TYPE_CHARS[lt]
    for text in texts[:-1]:
        lines.append(ScriptLine("|", char, clean_input(text)))
    lines.append(ScriptLine(".", char, clean_input(texts[-1])))


def import_fdx(path: str | Path) -> list[ScriptLine]:
    """Importa un Final Draft XML (``.fdx``) como lineas de Trelby."""
    data = Path(path).read_bytes().decode("utf-8", "replace")
    if not data.strip():
        raise TrelbyError(f"El archivo FDX esta vacio: {path}")
    data = data.replace("\u2028", "\n")
    try:
        root = etree.XML(data.encode("UTF-8"))
    except etree.XMLSyntaxError as exc:
        raise TrelbyError(f"No se pudo leer el FDX: {exc}") from exc

    lines: list[ScriptLine] = []
    for para in root.xpath("Content//Paragraph"):
        added_note = False
        para_type = para.get("Type")
        note_text = ""
        for note in para.xpath("ScriptNote/Paragraph/Text"):
            if note.text:
                note_text += note.text
            if note.get("AdornmentStyle") == "0":
                note_text += "\n"
        if note_text:
            _add_element(lines, LT_NOTE, note_text.split("\n"))
            added_note = True
        if para_type in (None, "General"):
            continue
        text = ""
        for node in para.xpath("Text"):
            if node.text:
                text += node.text
        if text or not added_note:
            lt = FDX_TYPES.get(para_type, LT_ACTION)
            _add_element(lines, lt, text.split("\n"))
    if not lines:
        raise TrelbyError(f"El archivo FDX no contiene lineas importables: {path}")
    return lines


def import_celtx(path: str | Path) -> list[ScriptLine]:
    """Importa un proyecto Celtx (``.celtx``) como lineas de Trelby."""
    try:
        archive = zipfile.ZipFile(path)
    except zipfile.BadZipFile as exc:
        raise TrelbyError(f"No es un archivo Celtx valido: {path}") from exc
    with archive:
        scripts = [name for name in archive.namelist() if name.startswith("script")]
        if not scripts:
            raise TrelbyError(f"No hay guion dentro del archivo Celtx: {path}")
        content = archive.read(scripts[0])
    if not content:
        raise TrelbyError(f"El guion del archivo Celtx esta vacio: {path}")
    parser = etree.HTMLParser()
    try:
        root = etree.XML(content, parser)
    except etree.XMLSyntaxError as exc:
        raise TrelbyError(f"No se pudo leer el Celtx: {exc}") from exc

    lines: list[ScriptLine] = []
    for para in root.xpath("/html/body/p"):
        items = []
        for text in para.itertext():
            text = text.replace("\n", " ").strip()
            if text:
                items.append(text)
        lt = CELTX_TYPES.get(para.get("class"), LT_ACTION)
        if items:
            _add_element(lines, lt, items)
    if not lines:
        raise TrelbyError(f"El archivo Celtx no contiene lineas importables: {path}")
    return lines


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


def _extract_fountain_titles(
    prelines: list[str],
) -> tuple[list[list[str]], list[str]]:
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

    gathered: list[list[str]] = []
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
                gathered.append([match[1], follows])
            else:
                gathered.append([match[1], [match[2].strip("_* \t")]])
        else:
            line += TWOSPACE
            rejects.append(line)
        index += 1
        line = prelines[index] if index < len(prelines) else ""
    return gathered, rejects + prelines[count + 1 :]


def _apply_fountain_titles(
    gathered: list[list[str]], pages: list[TitleString]
) -> None:
    """Coloca los titulos importados en la portada, como hace Trelby."""
    left_y = 220.0
    centre_y = 150.0
    for keyword, values in gathered:
        if keyword == "Title:":
            target = 0
        elif keyword in ("Author:", "Authors:"):
            target = 1
            values = ["by", ""] + values
        elif keyword == "Contact:":
            target = 2
        else:
            centred = keyword in ("Credit:", "Source:")
            if centred:
                y = centre_y
                centre_y += 5
            else:
                y = left_y
                left_y -= 5
            items = [keyword + " " + values[0]] if len(values) == 1 else [keyword] + values
            # Trelby calcula la coordenada x pero no la aplica: el titulo
            # queda centrado en el margen izquierdo de la pagina.
            pages.append(TitleString(items, y=y, is_centered=centred))
            continue
        if target < len(pages):
            pages[target].items = values


def import_fountain(
    path: str | Path,
) -> tuple[list[ScriptLine], list[TitleString]]:
    """Importa un guion Fountain (``.fountain``).

    Devuelve las lineas del guion y la portada con los titulos importados.
    """
    data = Path(path).read_bytes().decode("utf-8", "replace")
    if not data.strip():
        raise TrelbyError(f"El archivo Fountain esta vacio: {path}")
    data = fix_newlines(data)
    data = _BONEYARD_RE.sub("", data)
    prelines = data.split("\n")
    for index, line in enumerate(prelines):
        try:
            line.encode("ISO-8859-1")
        except UnicodeEncodeError:
            prelines[index] = line.encode("UTF-8", "ignore").decode("UTF-8", "ignore")

    gathered, prelines = _extract_fountain_titles(prelines)
    pages = default_title_strings()
    if gathered:
        _apply_fountain_titles(gathered, pages)

    tab_width = 4
    lines = [
        to_input_str(line.expandtabs(tab_width)) if line != TWOSPACE else TWOSPACE
        for line in prelines
    ]

    classified: list[ScriptLine] = []

    def previous_type() -> str:
        if not classified:
            return LT_ACTION
        return NAME_BY_CHAR.get(classified[-1].lt, LT_ACTION)

    def previous_empty() -> bool:
        return bool(classified) and classified[-1].text == ""

    def previous_is(lt: str) -> bool:
        return bool(classified) and classified[-1].lt == TYPE_CHARS[lt]

    def next_empty(index: int) -> bool:
        return index + 1 < len(lines) and lines[index + 1] == ""

    skip = False
    for index, text in enumerate(lines):
        if skip:
            skip = False
            continue
        stripped = text.lstrip()
        line = ScriptLine("|", TYPE_CHARS[LT_ACTION], text)
        if text == "" or _is_centered(text) or _is_page_break(text):
            pass
        elif text == TWOSPACE:
            line.lt = TYPE_CHARS[previous_type()]
        elif _is_scene(text):
            line.lt = TYPE_CHARS[LT_SCENE]
            line.text = stripped[1:] if stripped.startswith(".") else stripped
        elif _is_transition(stripped) and previous_empty() and next_empty(index):
            line.lt = TYPE_CHARS[LT_TRANSITION]
            if line.text.startswith(">"):
                line.text = stripped[1:].lstrip()
        elif text.isupper() and previous_empty() and not next_empty(index):
            line.lt = TYPE_CHARS[LT_CHARACTER]
            if text.endswith(TWOSPACE):
                line.lt = TYPE_CHARS[LT_ACTION]
        elif stripped.startswith("(") and stripped.endswith(")") and (
            previous_is(LT_CHARACTER) or previous_is(LT_DIALOGUE)
        ):
            line.lt = TYPE_CHARS[LT_PAREN]
        elif (
            previous_is(LT_CHARACTER)
            or previous_is(LT_DIALOGUE)
            or previous_is(LT_PAREN)
        ):
            line.lt = TYPE_CHARS[LT_DIALOGUE]
        elif _is_note(stripped):
            line.lt = TYPE_CHARS[LT_NOTE]
            line.text = stripped.strip("[]")
        elif _is_section(text) or _is_synopsis(text):
            if next_empty(index):
                skip = True
            continue

        if line.text == TWOSPACE:
            pass
        elif line.lt != TYPE_CHARS[LT_ACTION]:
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
        if line.lt == TYPE_CHARS[LT_CHARACTER] and line.text.endswith("^"):
            line.text = line.text[:-1]
        classified.append(line)

    result: list[ScriptLine] = []

    def last_is_forced() -> bool:
        return bool(result) and result[-1].lb == "|"

    def make_last_last() -> None:
        if result:
            result[-1].lb = "."

    for line in classified:
        if line.text == "":
            if last_is_forced():
                make_last_last()
            else:
                result.append(line)
        elif not result or result[-1].lt != line.lt:
            make_last_last()
            result.append(line)
        else:
            result.append(line)
    make_last_last()
    if not result:
        raise TrelbyError(f"El archivo Fountain no contiene lineas importables: {path}")
    return result, pages


def import_script(
    path: str | Path, fmt: str
) -> tuple[list[ScriptLine], list[TitleString]]:
    """Importa un guion externo y devuelve las lineas y la portada."""
    fmt = fmt.lower()
    if fmt in ("fdx", "finaldraft", "final_draft"):
        return import_fdx(path), []
    if fmt in ("celtx",):
        return import_celtx(path), []
    if fmt in ("fountain", "spmd"):
        return import_fountain(path)
    raise TrelbyError(
        f"Formato de importacion desconocido: {fmt} (usa fountain, fdx o celtx)"
    )


def lines_to_elements(lines: list[ScriptLine]) -> list[list[ScriptLine]]:
    """Agrupa las lineas en elementos (cada uno termina con salto final)."""
    elements: list[list[ScriptLine]] = []
    current: list[ScriptLine] = []
    for line in lines:
        current.append(line)
        if line.lb == ".":
            elements.append(current)
            current = []
    if current:
        current[-1].lb = "."
        elements.append(current)
    return elements


def build_trelby(
    elements: list[list[ScriptLine]],
    title_strings: list[TitleString] | None = None,
    template: Path | None = None,
) -> bytes:
    """Construye un archivo .trelby con los elementos indicados.

    La cabecera (configuracion, auto-completado, localizaciones) es la que
    genero Trelby al crear un guion nuevo; solo se sustituye el cuerpo y, si
    hay portada, se anaden sus lineas ``#Title-String``.
    """
    path = Path(template) if template else TEMPLATE
    if not path.exists():
        raise TrelbyError(f"Falta la plantilla .trelby: {path}")
    raw = path.read_bytes().decode("utf-8")
    marker = "#Start-Script \n"
    index = raw.find(marker)
    if index < 0:
        raise TrelbyError(f"La plantilla {path} no tiene la seccion de guion")
    header = raw[: index + len(marker)]
    if title_strings:
        extra = "".join(item.to_line() + "\n" for item in title_strings)
        header = header.replace(marker, extra + marker)
    body = []
    for element in elements:
        for line in element:
            body.append(f"{line.lb}{line.lt}{line.text}\n")
    return (header + "".join(body)).encode("utf-8")


def import_to_trelby(
    source: str | Path,
    fmt: str,
    output_path: str | Path,
    template: Path | None = None,
) -> dict:
    """Importa un guion externo y escribe el ``.trelby`` resultante."""
    lines, pages = import_script(source, fmt)
    elements = lines_to_elements(lines)
    data = build_trelby(elements, pages, template)
    target = Path(output_path)
    if target.suffix == "":
        target = target.with_suffix(".trelby")
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "format": fmt,
        "source": str(Path(source)),
        "path": str(target),
        "bytes": len(data),
        "elements": len(elements),
        "title_strings": len(pages),
    }
