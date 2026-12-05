"""Exportadores de guiones Trelby.

Reproducen los mismos formatos que genera Trelby 2.4 (texto, HTML, Final
Draft XML y Fountain) sin abrir la aplicacion. La fidelidad se comprueba
byte a byte contra los generadores reales de Trelby en
``tools/trelby_crosscheck.py``.

La tipografia (sangrias, espacios y mayusculas) sale de la seccion
``#Begin-Config`` del propio archivo .trelby; si falta algun ajuste se usa el
valor por defecto de Trelby 2.4.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from lxml import etree

from trelby_format import ScriptLine, TrelbyError, TrelbyScript

# Nombre del tipo en la configuracion de Trelby ("Act break" lleva espacio).
CONFIG_TYPE_NAMES = {
    "scene": "Scene",
    "action": "Action",
    "character": "Character",
    "dialogue": "Dialogue",
    "parenthetical": "Parenthetical",
    "transition": "Transition",
    "shot": "Shot",
    "act_break": "Act break",
    "note": "Note",
}

# Tipos de linea de Trelby (numeros que usa la aplicacion).
LT_SCENE = 1
LT_ACTION = 2
LT_CHARACTER = 3
LT_DIALOGUE = 4
LT_PAREN = 5
LT_TRANSITION = 6
LT_SHOT = 7
LT_NOTE = 8
LT_ACTBREAK = 9


@dataclass
class ElementStyle:
    """Tipografia de un tipo de elemento, como la usa Trelby."""

    indent: int = 0
    before_spacing: int = 0
    intra_spacing: int = 0
    width: int = 60
    export_caps: bool = False
    export_bold: bool = False
    export_italic: bool = False
    export_underlined: bool = False


# Valores por defecto de Trelby 2.4 (trelby/config.py).
DEFAULT_STYLES = {
    "scene": ElementStyle(0, 10, 0, 60, export_caps=True),
    "action": ElementStyle(0, 10, 0, 60),
    "character": ElementStyle(22, 10, 0, 38, export_caps=True),
    "dialogue": ElementStyle(10, 0, 0, 35),
    "parenthetical": ElementStyle(16, 0, 0, 25),
    "transition": ElementStyle(45, 10, 0, 20, export_caps=True),
    "shot": ElementStyle(0, 10, 0, 60, export_caps=True),
    "act_break": ElementStyle(25, 10, 0, 10, export_caps=True, export_underlined=True),
    "note": ElementStyle(5, 10, 0, 55, export_italic=True),
}

FDX_TYPE_NAMES = {
    LT_SCENE: "Scene Heading",
    LT_ACTION: "Action",
    LT_CHARACTER: "Character",
    LT_DIALOGUE: "Dialogue",
    LT_PAREN: "Parenthetical",
    LT_TRANSITION: "Transition",
    LT_SHOT: "Shot",
    LT_NOTE: "Action",
    LT_ACTBREAK: "New Act",
}

HTML_CLASSES = {
    LT_SCENE: "sc",
    LT_ACTION: "ac",
    LT_CHARACTER: "ch",
    LT_DIALOGUE: "di",
    LT_PAREN: "pa",
    LT_TRANSITION: "tr",
    LT_SHOT: "sh",
    LT_NOTE: "nt",
    LT_ACTBREAK: "ab",
}

HTML_HEADER = """
<!DOCTYPE HTML PUBLIC "-//W3C//DTD HTML 4.01 Transitional//EN" "http://www.w3.org/TR/html4/loose.dtd">
<html>
<head>
<meta http-equiv="Content-Type" content="text/html; charset=utf-8">
<title>Exported Screenplay</title>
<style type="text/css">
body {background: #ffffff; color: #000000; text-align: center;}
pre, p {font: 12px/14px Courier, "Courier New", monospace !important;}
pre {text-align: left !important; letter-spacing: 0 !important; """\
    """margin-top: 0px !important; margin-bottom: 0px !important;}
p {text-align: center;}
.title, .footer {margin: 15px;}
.spcenter {margin: 0 auto; width: 500px;}
.sc, .ab {font-weight: bold !important;}
.nt {color: blue; font-style: italic !important;}
</style>
</head>
<body>
"""

HTML_FOOTER = """<p class = "footer">***<br>
Generated with <a href="http://www.trelby.org">Trelby</a>.</p>
</body>
</html>"""

FOUNTAIN_SCENE_STARTS = ("INT", "EXT", "EST", "INT./EXT", "INT/EXT", "I/E", "I./E")


def _type_code(type_name: str) -> int:
    for name, code in (
        ("scene", LT_SCENE),
        ("action", LT_ACTION),
        ("character", LT_CHARACTER),
        ("dialogue", LT_DIALOGUE),
        ("parenthetical", LT_PAREN),
        ("transition", LT_TRANSITION),
        ("shot", LT_SHOT),
        ("note", LT_NOTE),
        ("act_break", LT_ACTBREAK),
    ):
        if name == type_name:
            return code
    raise TrelbyError(f"Tipo de elemento desconocido: {type_name}")


def styles(script: TrelbyScript) -> dict[str, ElementStyle]:
    """Tipografia de cada tipo, con los ajustes del archivo si los hay."""
    result = {name: ElementStyle(**vars(style)) for name, style in DEFAULT_STYLES.items()}
    values = script.config().get("Config", {}).get("values", {})
    for name, config_name in CONFIG_TYPE_NAMES.items():
        style = result[name]
        for key, attr in (
            ("Indent", "indent"),
            ("BeforeSpacing", "before_spacing"),
            ("IntraSpacing", "intra_spacing"),
            ("Width", "width"),
        ):
            value = values.get(f"Element/{config_name}/{key}")
            if isinstance(value, (int, float)):
                setattr(style, attr, int(value))
        for key, attr in (
            ("AllCaps", "export_caps"),
            ("Bold", "export_bold"),
            ("Italic", "export_italic"),
            ("Underlined", "export_underlined"),
        ):
            value = values.get(f"Element/{config_name}/Export/{key}")
            if value is None:
                value = values.get(f"Element/{config_name}/{key}")
            if isinstance(value, bool):
                setattr(style, attr, value)
    return result


def _unescape_strings(text: str) -> list[str]:
    """Convierte los escapes \\n de Trelby en una lista de lineas."""
    if not text:
        return []
    items: list[str] = []
    current = ""
    i = 0
    while i < len(text) - 1:
        ch = text[i]
        if ch != "\\":
            current += ch
            i += 1
            continue
        nxt = text[i + 1]
        if nxt == "n":
            items.append(current)
            current = ""
        else:
            current += nxt
        i += 2
    if i < len(text):
        current += text[i]
    items.append(current)
    return items


@dataclass
class TitleString:
    """Una cadena de la portada del guion."""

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

    @classmethod
    def load(cls, raw: str) -> "TitleString | None":
        parts = raw.split(",", 6)
        if len(parts) != 7:
            return None
        flags = parts[3]
        font = parts[4] if parts[4] in ("Courier", "Helvetica", "Times") else "Courier"
        return cls(
            items=_unescape_strings(parts[6]),
            x=_to_float(parts[0]),
            y=_to_float(parts[1]),
            size=_to_int(parts[2], 12),
            is_centered="c" in flags,
            is_right_justified="r" in flags,
            is_bold="b" in flags,
            is_italic="i" in flags,
            is_underlined="u" in flags,
            font=font,
        )


def _to_float(raw: str) -> float:
    try:
        return float(raw)
    except ValueError:
        return 0.0


def _to_int(raw: str, default: int) -> int:
    try:
        return int(raw)
    except ValueError:
        return default


def title_pages(script: TrelbyScript) -> list[list[TitleString]]:
    """Portadas del guion, en el orden en que las lee Trelby."""
    pages: list[list[TitleString]] = []
    for line in script.header_lines():
        match = re.match(r"^#([a-zA-Z0-9-]+) (.*)$", line)
        if not match:
            continue
        key, value = match.group(1), match.group(2)
        if key == "Title-Page":
            pages.append([])
        elif key == "Title-String":
            parsed = TitleString.load(value)
            if parsed is None:
                continue
            if not pages:
                pages.append([])
            pages[-1].append(parsed)
    return pages


def elements_as_list(script: TrelbyScript) -> list[tuple[int, str]]:
    """Elementos del guion como pares (tipo, texto), igual que Trelby."""
    style_map = styles(script)
    out: list[tuple[int, str]] = []
    for element in script.elements:
        code = _type_code(element.type)
        style = style_map[element.type]
        text = ""
        for line in element.lines:
            chunk = line.text.upper() if style.export_caps else line.text
            text += chunk
            if line.lb == ".":
                out.append((code, text))
                text = ""
            elif line.lb == ">":
                text += " "
            elif line.lb == "|":
                text += "\n"
        if text:
            out.append((code, text))
    return out


def _wrap_text(text: str, width: int, is_paren: bool) -> list[tuple[str, str]]:
    """Reparte el texto de un elemento en lineas, como el wrapLine de Trelby.

    Devuelve pares (salto de linea, texto): ">" une con un espacio, "&" une
    sin espacio y "." cierra el elemento.
    """
    out: list[tuple[str, str]] = []
    while True:
        limit = width - 1 if (is_paren and out) else width
        if len(text) <= limit:
            out.append((".", text))
            return out
        index = text.rfind(" ", 0, limit + 1)
        if index == limit:
            index += 1
            while text[index : index + 1] == " ":
                index += 1
            if index == len(text):
                out.append((".", text))
                return out
            out.append((">", text[0 : index - 1]))
            text = text[index:]
        elif index >= 0:
            out.append((">", text[0:index]))
            text = text[index + 1 :]
        else:
            out.append(("&", text[0:limit]))
            text = text[limit:]


def canonical_lines(script: TrelbyScript) -> tuple[list[ScriptLine], set[int]]:
    """Lineas del guion en la disposicion canonica de Trelby.

    Trelby reajusta el texto de cada elemento al ancho configurado al abrir
    el archivo; aqui se hace lo mismo, para que las exportaciones coincidan
    con las de la aplicacion incluso si el archivo guarda otros saltos.

    Devuelve las lineas y los indices de la primera linea de cada elemento.
    """
    style_map = styles(script)
    out: list[ScriptLine] = []
    element_starts: set[int] = set()
    for element in script.elements:
        style = style_map[element.type]
        text = element.rendered
        if style.export_caps:
            text = text.upper()
        element_starts.add(len(out))
        for lb, chunk in _wrap_text(
            text, style.width, element.type == "parenthetical"
        ):
            out.append(ScriptLine(lb, element.lines[0].lt, chunk))
    return out, element_starts


def export_text(script: TrelbyScript) -> str:
    """Exporta el guion como texto plano, como el "Formatted text" de Trelby."""
    style_map = styles(script)
    out: list[str] = []
    lines, element_starts = canonical_lines(script)
    for i, line in enumerate(lines):
        type_name = line.lt_name
        style = style_map[type_name]
        text = line.text
        if i != 0:
            previous = lines[i - 1]
            spacing = (
                style.before_spacing
                if previous.lb == "."
                else style.intra_spacing
            )
            out.append("\n" * (spacing // 10))
        if text and type_name == "parenthetical" and i not in element_starts:
            text = " " + text
        out.append(" " * style.indent + text + "\n")
    return "".join(out)


def export_fdx(script: TrelbyScript) -> bytes:
    """Exporta el guion como Final Draft XML (.fdx)."""
    root = etree.Element("FinalDraft")
    root.set("DocumentType", "Script")
    root.set("Template", "No")
    root.set("Version", "1")
    content = etree.SubElement(root, "Content")
    for code, text in elements_as_list(script):
        if code == LT_NOTE:
            dummy = etree.SubElement(content, "Paragraph")
            dummy.set("Type", FDX_TYPE_NAMES[code])
            scriptnote = etree.SubElement(dummy, "ScriptNote")
            scriptnote.set("ID", "1")
            para = etree.SubElement(scriptnote, "Paragraph")
        else:
            para = etree.SubElement(content, "Paragraph")
            para.set("Type", FDX_TYPE_NAMES[code])
        paratxt = etree.SubElement(para, "Text")
        paratxt.text = str(text)
    settings = etree.SubElement(root, "ElementSettings")
    settings.set("Type", FDX_TYPE_NAMES[LT_ACTBREAK])
    font = etree.SubElement(settings, "FontSpec")
    font.set("Style", "Underline+AllCaps")
    paragraph = etree.SubElement(settings, "ParagraphSpec")
    paragraph.set("Alignment", "Center")
    return etree.tostring(
        root, xml_declaration=True, encoding="UTF-8", pretty_print=True
    )


def _looks_like_scene(text: str) -> bool:
    upper = text.upper()
    return any(upper.startswith(prefix) for prefix in FOUNTAIN_SCENE_STARTS)


def export_fountain(script: TrelbyScript) -> str:
    """Exporta el guion en formato Fountain."""
    lines: list[str] = []
    two_spaces = "  "

    def add_title_string(
        keyword: str,
        title_line: TitleString,
        start_at: int,
        line_prefix: str,
        line_suffix: str,
    ) -> None:
        items = title_line.items
        if len(items) - start_at > 1:
            lines.append(keyword)
            for index, part in enumerate(items):
                if start_at > 0:
                    start_at -= 1
                    continue
                lines.append("    " + line_prefix + part + line_suffix)
        elif len(items) == 1 and keyword == items[0]:
            lines.append(keyword)
        else:
            lines.append(keyword + " " + items[start_at])

    title_needed = True
    kw_pattern = re.compile(r"^([A-za-z][^:]+:)")
    for page in title_pages(script):
        for title_line in page:
            first = title_line.items[0] if title_line.items else ""
            if title_needed and title_line.is_bold and title_line.is_centered:
                add_title_string("Title:", title_line, 0, "_**", "**_")
                title_needed = False
            elif first == "by":
                add_title_string("Author:", title_line, 2, "", "")
            elif kw_pattern.match(first):
                add_title_string(first, title_line, 0, "", "")
            else:
                add_title_string("Contact:", title_line, 0, "", "")

    for code, text in elements_as_list(script):
        parts = text.split("\n")
        if code in (
            LT_SCENE,
            LT_ACTION,
            LT_CHARACTER,
            LT_TRANSITION,
            LT_SHOT,
            LT_ACTBREAK,
            LT_NOTE,
        ):
            if lines and lines[-1] != "":
                lines.append("")
        if code == LT_SCENE:
            if not _looks_like_scene(text):
                text = "." + text
        elif code == LT_ACTION:
            out = []
            for part in parts:
                if part and (part.isupper() or _looks_like_scene(text)):
                    out.append(part + two_spaces)
                else:
                    out.append(part)
            text = "\n".join(out)
        elif code == LT_TRANSITION:
            if not text.endswith("TO:"):
                text = "> " + text
        elif code == LT_DIALOGUE:
            text = "\n".join(two_spaces if not part else part for part in parts)
        elif code == LT_NOTE:
            text = "[[" + text + "]]"
        elif code == LT_ACTBREAK:
            text = ">" + text + "<"
        elif code == LT_SHOT:
            text += two_spaces
        lines.append(text)
    return "\n".join(lines)


def export_html(script: TrelbyScript, include_notes: bool = True) -> str:
    """Exporta el guion como HTML, igual que el exportador de Trelby."""
    style_map = styles(script)
    content = etree.Element("div")
    content.set("class", "spcenter")
    for page in title_pages(script):
        for title_line in page:
            for item in title_line.items:
                para = etree.SubElement(content, "p")
                para.set("class", "title")
                para.text = item
        para = etree.SubElement(content, "p")
        para.set("class", "title")
        para.text = "***"

    element_starts: set[int] = set()
    for element in script.elements:
        if element.lines:
            element_starts.add(id(element.lines[0]))
    lines, element_starts = canonical_lines(script)
    for i, line in enumerate(lines):
        type_name = line.lt_name
        code = _type_code(type_name)
        if not include_notes and code == LT_NOTE:
            continue
        style = style_map[type_name]
        text = line.text
        if text and type_name == "parenthetical" and i not in element_starts:
            text = " " + text
        text = " " * style.indent + text
        spacing = 0
        if i != 0:
            previous = lines[i - 1]
            spacing = (
                style.before_spacing
                if previous.lb == "."
                else style.intra_spacing
            )
        for _ in range(spacing // 10):
            para = etree.SubElement(content, "pre")
            para.set("class", HTML_CLASSES[code])
            para.text = " "
        para = etree.SubElement(content, "pre")
        para.set("class", HTML_CLASSES[code])
        para.text = str(text)
    body = etree.tostring(content, encoding="UTF-8", pretty_print=True).decode()
    return HTML_HEADER + body + HTML_FOOTER


def export_script(script: TrelbyScript, fmt: str, output_path: str) -> dict:
    """Escribe el guion exportado en `output_path` y devuelve un resumen."""
    fmt = fmt.lower()
    if fmt == "txt":
        data = export_text(script).encode("utf-8")
        suffix = ".txt"
    elif fmt == "html":
        data = export_html(script).encode("utf-8")
        suffix = ".html"
    elif fmt == "fdx":
        data = export_fdx(script)
        suffix = ".fdx"
    elif fmt == "fountain":
        data = export_fountain(script).encode("utf-8")
        suffix = ".fountain"
    else:
        raise TrelbyError(
            f"Formato de exportacion desconocido: {fmt} "
            "(usa txt, html, fdx o fountain)"
        )
    from pathlib import Path

    target = Path(output_path)
    if target.suffix == "":
        target = target.with_suffix(suffix)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(data)
    return {
        "format": fmt,
        "path": str(target),
        "bytes": len(data),
        "elements": len(script.elements),
    }
