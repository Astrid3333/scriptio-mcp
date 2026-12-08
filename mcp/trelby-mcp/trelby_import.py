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

import sys
import zipfile
from dataclasses import dataclass
from pathlib import Path

from lxml import etree

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio import fountain as fountain_lib  # noqa: E402
from trelby_format import ScriptLine, TrelbyError  # noqa: E402

TEMPLATE = Path(__file__).resolve().parent / "templates" / "blank.trelby"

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

# Tipo neutral de ``scriptio.fountain`` -> tipo de Trelby. El mapeo es
# explicito (no se relya en que los nombres coincidan) para que anadir un
# tipo nuevo en el parser compartido no cambie el archivo importado.
FOUNTAIN_TYPE_TO_TRELBY = {
    fountain_lib.FT_SCENE: LT_SCENE,
    fountain_lib.FT_ACTION: LT_ACTION,
    fountain_lib.FT_CHARACTER: LT_CHARACTER,
    fountain_lib.FT_DIALOGUE: LT_DIALOGUE,
    fountain_lib.FT_PAREN: LT_PAREN,
    fountain_lib.FT_TRANSITION: LT_TRANSITION,
    fountain_lib.FT_NOTE: LT_NOTE,
}


def clean_input(text: str) -> str:
    """Limpieza de entrada de Trelby (identidad en la version actual)."""
    return text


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


def _apply_fountain_titles(
    gathered: list[tuple[str, list[str]]],
    pages: list[TitleString],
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

    La clasificacion la hace ``scriptio.fountain``, que reproduce el
    importador de Trelby; aqui solo se traduce el tipo neutral al caracter
    que Trelby guarda en el archivo.
    """
    data = Path(path).read_bytes().decode("utf-8", "replace")
    if not data.strip():
        raise TrelbyError(f"El archivo Fountain esta vacio: {path}")
    try:
        document = fountain_lib.parse_fountain_text(data)
    except fountain_lib.FountainError as exc:
        raise TrelbyError(f"El archivo Fountain no se puede importar: {path} ({exc})") from exc

    pages = default_title_strings()
    if document.titles:
        _apply_fountain_titles(document.titles, pages)

    result: list[ScriptLine] = []
    for line in document.lines:
        lt = TYPE_CHARS[FOUNTAIN_TYPE_TO_TRELBY.get(line.type, LT_ACTION)]
        result.append(ScriptLine("." if line.last else "|", lt, line.text))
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
