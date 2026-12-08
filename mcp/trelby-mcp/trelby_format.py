"""Lectura y escritura de guiones Trelby (.trelby).

Formato (ver trelby/fileformat.txt):
  * UTF-8 con BOM, lineas separadas por "\\n".
  * Cabecera: "#Version 3", secciones "#Begin-X "/"#End-X ", directivas
    "#Title-String ...", "#Header-String ...", "#Header-Empty-Lines N" y
    "#Start-Script " (formato 3).
  * Cuerpo del guion: cada linea empieza por dos caracteres, el tipo de
    salto de linea final y el tipo de linea; el resto es el texto.

    Saltos: ">" espacio, "+" doble espacio, "&" nada, "|" forzado, "." fin.
    Tipos: "\\" escena, "." accion, "_" personaje, ":" dialogo, "(" parentesis,
    "/" transicion, "=" plano, "%" nota, "@" salto de acto.

La escritura conserva la cabecera byte a byte y solo reconstruye el cuerpo.
"""
from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scriptio.moods import detect_moods  # noqa: E402

BOM = b"\xef\xbb\xbf"

# Palabras por pagina usadas para estimar el paginado. Es una aproximacion
# propia, no la paginacion de Trelby: se calibra contra los paginados reales
# de Trelby (4 archivos reales y 5 sinteticos) en tools/trelby_crosscheck.py.
WORDS_PER_PAGE = 250

LB_CHARS = {
    ">": "space",
    "+": "space2",
    "&": "none",
    "|": "forced",
    ".": "last",
}
LT_CHARS = {
    "\\": "scene",
    ".": "action",
    "_": "character",
    ":": "dialogue",
    "(": "parenthetical",
    "/": "transition",
    "=": "shot",
    "%": "note",
    "@": "act_break",
}
LB_NAME = {v: k for k, v in LB_CHARS.items()}
LT_NAME = {v: k for k, v in LT_CHARS.items()}

# Estados de animo que se reconocen en el texto de las acotaciones.
# Ni Trelby ni el formato .trelby guardan el estado de animo: esto es una
# heuristica sobre el texto, y por eso se marca como tal en la respuesta.


def split_to_words(text: str) -> list[str]:
    """Divide un texto en palabras como hace Trelby (`util.splitToWords`).

    Cualquier caracter no alfanumerico es separador, salvo el apostrofo:
    "don't" es una palabra y "guion--guion" son dos.
    """
    words: list[str] = []
    current: list[str] = []
    for char in text:
        if char == "'" or char.isalnum():
            current.append(char)
            continue
        if current:
            words.append("".join(current))
            current = []
    if current:
        words.append("".join(current))
    return words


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



class TrelbyError(Exception):
    """Error de formato o de edicion sobre un archivo .trelby."""


@dataclass
class ScriptLine:
    lb: str
    lt: str
    text: str

    @property
    def lb_name(self) -> str:
        return LB_CHARS.get(self.lb, "space")

    @property
    def lt_name(self) -> str:
        return LT_CHARS.get(self.lt, "action")

    def as_dict(self) -> dict:
        return {
            "lb": self.lb,
            "lb_type": self.lb_name,
            "lt": self.lt,
            "lt_type": self.lt_name,
            "text": self.text,
        }


@dataclass
class Element:
    """Bloque de lineas del mismo tipo que termina en un salto de linea final."""

    index: int
    lines: list[ScriptLine] = field(default_factory=list)

    @property
    def type(self) -> str:
        return self.lines[0].lt_name if self.lines else "action"

    @property
    def text(self) -> str:
        """Texto del elemento, una linea de la fuente por linea de salida."""
        return "\n".join(line.text for line in self.lines)

    @property
    def rendered(self) -> str:
        """Texto como lo compone Trelby al mostrar el guion.

        Las lineas de un elemento se unen segun el salto de la linea anterior:
        ">" espacio, "+" dos espacios, "&" nada, "|" salto forzado.
        """
        out = ""
        for line in self.lines:
            out += line.text
            if line.lb == ">":
                out += " "
            elif line.lb == "+":
                out += "  "
            elif line.lb == "|":
                out += "\n"
        return out


    def as_dict(self) -> dict:
        return {
            "index": self.index,
            "type": self.type,
            "text": self.text,
            "rendered": self.rendered,
            "lines": [line.as_dict() for line in self.lines],
        }


def _parse_value(raw: str):
    if raw == "True":
        return True
    if raw == "False":
        return False
    if re.fullmatch(r"-?\d+", raw):
        return int(raw)
    if re.fullmatch(r"-?\d+\.\d+", raw):
        return float(raw)
    return raw


class TrelbyScript:
    """Guion Trelby cargado en memoria."""

    def __init__(self, path: Path, header: str, body_lines: list[str], version: str, raw: bytes):
        self.path = Path(path)
        self._header = header
        self._body_lines = body_lines
        self.version = version
        self._raw = raw
        self._has_bom = raw.startswith(BOM)
        self._newline = "\r\n" if b"\r\n" in raw else "\n"
        self.elements: list[Element] = []
        self.warnings: list[str] = []
        self._parse_elements()

    # ------------------------------------------------------------------ carga

    @classmethod
    def load(cls, path: str | Path) -> "TrelbyScript":
        p = Path(path)
        raw = p.read_bytes()
        text = raw.decode("utf-8-sig")
        if "\r\n" in text:
            text = text.replace("\r\n", "\n")
        lines = text.split("\n")
        if lines and lines[-1] == "":
            lines.pop()
        if not lines:
            raise TrelbyError(f"{p} esta vacio.")
        if not lines[0].startswith("#Version"):
            raise TrelbyError(f"{p} no empieza por #Version: no es un archivo Trelby.")
        version = lines[0].split("#Version", 1)[1].strip()

        start = None
        for i, line in enumerate(lines):
            if line.startswith("#Start-Script"):
                start = i
                break
        if start is None:
            raise TrelbyError(
                f"{p} no tiene la linea #Start-Script: solo se admite el formato 3 (Trelby 2.4+)."
            )
        header = "\n".join(lines[: start + 1]) + "\n"
        body = lines[start + 1 :]
        return cls(p, header, body, version, raw)

    def _parse_elements(self) -> None:
        current: list[ScriptLine] = []
        for number, raw_line in enumerate(self._body_lines, start=1):
            if len(raw_line) < 2:
                self.warnings.append(f"Linea {number} demasiado corta, se ignora.")
                continue
            lb, lt = raw_line[0], raw_line[1]
            text = raw_line[2:]
            if lb not in LB_CHARS:
                self.warnings.append(
                    f"Linea {number}: salto de linea desconocido {lb!r}, "
                    "se trata como espacio."
                )
                lb = ">"
            if lt not in LT_CHARS:
                self.warnings.append(
                    f"Linea {number}: tipo de linea desconocido {lt!r}, "
                    "se trata como accion."
                )
                lt = "."
            if current and current[0].lt != lt:
                raise TrelbyError(
                    f"Linea {number}: tipo de linea {lt!r} ({LT_CHARS[lt]}) dentro de un "
                    f"elemento de tipo {current[0].lt!r} ({LT_CHARS[current[0].lt]}). "
                    "Trelby exige que todas las lineas de un elemento sean del mismo tipo."
                )
            current.append(ScriptLine(lb, lt, text))
            if lb == ".":
                self.elements.append(Element(len(self.elements), current))
                current = []
        if current:
            raise TrelbyError(
                "El guion no termina en linea: la ultima linea debe llevar el "
                "salto '.' final (Trelby rechaza el archivo si no)."
            )

    @staticmethod
    def _lines_for(text: str, lt: str) -> list[ScriptLine]:
        """Convierte un texto multilinea en lineas de Trelby del mismo tipo."""
        parts = text.split("\n")
        lines = []
        for i, part in enumerate(parts):
            lb = "." if i == len(parts) - 1 else ">"
            lines.append(ScriptLine(lb, lt, part))
        return lines

    # ------------------------------------------------------------ serializado

    def to_bytes(self) -> bytes:
        body = "".join(
            line.lb + line.lt + line.text + "\n" for line in self._iter_lines()
        )
        text = self._header + body
        data = text.replace("\n", self._newline).encode("utf-8")
        return BOM + data if self._has_bom else data

    def _iter_lines(self):
        for element in self.elements:
            for line in element.lines:
                yield line

    def iter_lines(self):
        """Lineas del guion en orden, como las ve Trelby."""
        return self._iter_lines()

    def header_lines(self) -> list[str]:
        """Cabecera del archivo (configuracion, portadas, cabeceras)."""
        return self._header.split("\n")

    # ---------------------------------------------------------------- lectura

    def info(self) -> dict:
        types: dict[str, int] = {}
        for element in self.elements:
            types[element.type] = types.get(element.type, 0) + 1
        return {
            "path": str(self.path),
            "version": self.version,
            "has_bom": self._has_bom,
            "line_ending": "CRLF" if self._newline == "\r\n" else "LF",
            "element_count": len(self.elements),
            "scene_count": types.get("scene", 0),
            "element_types": types,
            "warnings": list(self.warnings),
        }

    def list_scenes(self) -> list[dict]:
        scenes = []
        number = 0
        for element in self.elements:
            if element.type != "scene":
                continue
            number += 1
            scenes.append(
                {
                    "scene_number": number,
                    "element_index": element.index,
                    "heading": element.lines[0].text,
                }
            )
        return scenes

    def read_element(self, element_index: int) -> Element:
        for element in self.elements:
            if element.index == element_index:
                return element
        raise TrelbyError(f"No existe el elemento {element_index}.")

    def read_scene(self, scene_number: int) -> dict:
        scenes = self.list_scenes()
        for scene in scenes:
            if scene["scene_number"] == scene_number:
                element = self.read_element(scene["element_index"])
                out = element.as_dict()
                out["scene_number"] = scene_number
                return out
        raise TrelbyError(f"No existe la escena {scene_number}.")

    def scene_content(self, scene_number: int) -> dict:
        """Devuelve la escena y los elementos que la siguen hasta la siguiente escena."""
        scenes = self.list_scenes()
        target = next((s for s in scenes if s["scene_number"] == scene_number), None)
        if target is None:
            raise TrelbyError(f"No existe la escena {scene_number}.")
        start = target["element_index"]
        end = len(self.elements)
        for scene in scenes:
            if scene["scene_number"] > scene_number:
                end = scene["element_index"]
                break
        elements = [self.elements[i].as_dict() for i in range(start, end)]
        return {
            "scene_number": scene_number,
            "heading": target["heading"],
            "element_index": start,
            "elements": elements,
            "text": "\n\n".join(e["text"] for e in elements),
        }

    def list_characters(self) -> list[dict]:
        seen: dict[str, int] = {}
        for element in self.elements:
            if element.type != "character":
                continue
            name = element.lines[0].text.strip()
            seen[name] = seen.get(name, 0) + 1
        return [{"name": name, "dialogues": count} for name, count in sorted(seen.items())]

    # ------------------------------------------------------------ estadisticas

    def stats(self) -> dict:
        """Estadisticas del guion.

        A diferencia de .yw7, el formato .trelby si guarda el tipo de cada
        elemento, asi que aqui si se puede medir el reparto entre dialogo y
        accion.
        """
        by_type: dict[str, int] = {}
        words_by_type: dict[str, int] = {}
        total_words = 0
        for element in self.elements:
            kind = element.type
            by_type[kind] = by_type.get(kind, 0) + 1
            words = len(element.text.split())
            words_by_type[kind] = words_by_type.get(kind, 0) + words
            total_words += words

        dialogue_words = words_by_type.get("dialogue", 0) + words_by_type.get(
            "parenthetical", 0
        )
        action_words = (
            words_by_type.get("action", 0)
            + words_by_type.get("scene", 0)
            + words_by_type.get("transition", 0)
            + words_by_type.get("shot", 0)
        )
        narrative_words = dialogue_words + action_words

        per_character: dict[str, dict] = {}
        current = ""
        scene_words: dict[int, int] = {}
        scene_number = 0
        for element in self.elements:
            kind = element.type
            words = len(element.text.split())
            if kind == "scene":
                scene_number += 1
                scene_words.setdefault(scene_number, 0)
                current = ""
            if kind == "character":
                current = element.lines[0].text.strip()
                entry = per_character.setdefault(
                    current, {"name": current, "dialogues": 0, "words": 0}
                )
                entry["dialogues"] += 1
                continue
            if kind in ("dialogue", "parenthetical") and current:
                per_character[current]["words"] += words
            if scene_number:
                scene_words[scene_number] += words

        characters = sorted(
            per_character.values(), key=lambda e: (-e["words"], e["name"])
        )
        for entry in characters:
            entry["share_pct"] = (
                round(100 * entry["words"] / dialogue_words, 1)
                if dialogue_words
                else 0.0
            )

        scenes = [el for el in self.elements if el.type == "scene"]
        longest = max(scene_words.items(), key=lambda kv: kv[1]) if scene_words else None
        pages = -(-total_words // WORDS_PER_PAGE) if total_words else 0
        if pages == 0 and total_words:
            pages = 1
        return {
            "elements": len(self.elements),
            "elements_by_type": by_type,
            "words": total_words,
            "words_by_type": words_by_type,
            "dialogue_words": dialogue_words,
            "action_words": action_words,
            "dialogue_pct": (
                round(100 * dialogue_words / narrative_words, 1)
                if narrative_words
                else 0.0
            ),
            "action_pct": (
                round(100 * action_words / narrative_words, 1)
                if narrative_words
                else 0.0
            ),
            "characters": characters,
            "scenes": len(scenes),
            "words_per_scene": (
                round(total_words / len(scenes), 1) if scenes else 0.0
            ),
            "longest_scene": (
                {"scene_number": longest[0], "words": longest[1]} if longest else None
            ),
            "pages_estimate": pages,
            "pages_estimate_note": (
                f"{WORDS_PER_PAGE} palabras por pagina; estimacion propia, no la "
                "paginacion de Trelby"
            ),
            "reading_time_minutes": round(total_words / 200, 1),
        }

    def search(
        self,
        query: str,
        element_type: str | None = None,
        character: str | None = None,
        location: str | None = None,
        mood: str | None = None,
    ) -> list[dict]:
        """Busca texto en el guion, con filtros de personaje, lugar y animo.

        `character` acota a lo que dice ese personaje (dialogo y acotaciones),
        `location` a lo que ocurre en las escenas cuyo encabezado la
        contiene y `mood` a las acotaciones que mencionan ese estado de
        animo. El estado de animo es una heuristica sobre el texto: ni
        Trelby ni el formato lo guardan.
        """
        needle = query.lower()
        hits = []
        for element, context in self._iter_context(character, location, mood):
            if element_type and element.type != element_type:
                continue
            if character and not context["character_matches"]:
                continue
            if location and not context["location_matches"]:
                continue
            if mood and not context["mood_matches"]:
                continue
            for line_number, line in enumerate(element.lines):
                if needle in line.text.lower():
                    hit = {
                        "element_index": element.index,
                        "element_type": element.type,
                        "line_number": line_number,
                        "text": line.text,
                        "scene": context["scene"],
                        "character": context["character"],
                    }
                    if character:
                        hit["character_match"] = context["character_match"]
                    if location:
                        hit["location_match"] = context["location_match"]
                    if mood:
                        hit["mood_match"] = context["mood_match"]
                    hits.append(hit)
        return hits

    def _iter_context(self, character: str | None, location: str | None, mood: str | None):
        """Recorre los elementos con su escena, personaje y acotacion vigente."""
        scene = ""
        current_character = ""
        current_parenthetical = ""
        for element in self.elements:
            if element.type not in ("character", "dialogue", "parenthetical"):
                current_character = ""
                current_parenthetical = ""
            if element.type == "scene":
                scene = element.lines[0].text.strip()
                current_character = ""
                current_parenthetical = ""
            elif element.type == "character":
                current_character = element.lines[0].text.strip()
                current_parenthetical = ""
            elif element.type == "parenthetical":
                current_parenthetical = element.rendered

            character_match = None
            if character:
                character_match = (
                    current_character.upper() == character.strip().upper()
                )
            location_match = None
            if location:
                location_match = location.strip().lower() in scene.lower()
            mood_match = None
            if mood:
                text = element.rendered
                if element.type != "parenthetical" and current_parenthetical:
                    text = current_parenthetical + " " + text
                mood_match = any(
                    mood.strip().lower() in found for found in detect_moods(text)
                )
            yield element, {
                "scene": scene,
                "character": current_character,
                "parenthetical": current_parenthetical,
                "character_matches": character_match,
                "location_matches": location_match,
                "mood_matches": mood_match,
                "character_match": character_match,
                "location_match": location_match,
                "mood_match": mood_match,
            }

    def character_report(self) -> dict:
        """Reparto por personaje, con los mismos datos que el informe de Trelby.

        Trelby cuenta sobre las lineas ya reajustadas: por eso aqui se usan
        las lineas canonicas y no las guardadas en el archivo.
        """
        lines, _starts = canonical_lines(self)
        entries: dict[str, dict] = {}
        scene = "(NO SCENE NAME)"
        name = ""
        speech_lines = 0
        for line in lines:
            type_name = line.lt_name
            if type_name == "scene" and line.lb == ".":
                scene = line.text.upper()
                name = ""
                speech_lines = 0
            elif type_name == "character" and line.lb == ".":
                name = line.text.upper()
                speech_lines = 0
            elif type_name in ("dialogue", "parenthetical") and name:
                entry = entries.setdefault(
                    name,
                    {
                        "name": name,
                        "speeches": 0,
                        "dialogue_lines": 0,
                        "words": 0,
                        "scenes": {},
                    },
                )
                entry["scenes"][scene] = entry["scenes"].get(scene, 0) + 1
                if speech_lines == 0:
                    entry["speeches"] += 1
                speech_lines += 1
                if type_name == "dialogue":
                    entry["dialogue_lines"] += 1
                    entry["words"] += len(split_to_words(line.text))
        characters = []
        for entry in entries.values():
            scenes = entry["scenes"]
            entry["scenes"] = [
                {"name": name, "lines": count} for name, count in sorted(scenes.items())
            ]
            entry["scene_count"] = len(scenes)
            characters.append(entry)
        characters.sort(key=lambda item: item["name"])
        return {
            "characters": characters,
            "total_speeches": sum(item["speeches"] for item in characters),
            "total_dialogue_lines": sum(item["dialogue_lines"] for item in characters),
            "total_words": sum(item["words"] for item in characters),
        }

    def screen_time(self) -> dict:
        """Tiempo en pantalla estimado por personaje.

        Trelby no calcula el tiempo en pantalla; esta es una estimacion
        propia: las palabras habladas a 130 palabras por minuto mas dos
        segundos por intervencion.
        """
        words_per_minute = 130
        seconds_per_speech = 2
        report = self.character_report()
        characters = []
        for entry in report["characters"]:
            minutes = entry["words"] / words_per_minute
            minutes += entry["speeches"] * seconds_per_speech / 60
            characters.append(
                {
                    "name": entry["name"],
                    "speeches": entry["speeches"],
                    "words": entry["words"],
                    "minutes_estimate": round(minutes, 2),
                }
            )
        characters.sort(key=lambda item: item["minutes_estimate"], reverse=True)
        return {
            "characters": characters,
            "total_minutes_estimate": round(
                sum(item["minutes_estimate"] for item in characters), 2
            ),
            "note": (
                "estimacion propia: palabras / 130 palabras por minuto + 2 s "
                "por intervencion; Trelby no calcula el tiempo en pantalla"
            ),
        }

    def character_dialogues(self, character: str) -> list[dict]:
        """Devuelve las intervenciones de un personaje, con su escena."""
        wanted = character.strip().upper()
        out: list[dict] = []
        scene = ""
        current = ""
        pending: dict | None = None
        for element in self.elements:
            if element.type == "scene":
                scene = element.lines[0].text.strip()
                current = ""
                pending = None
                continue
            if element.type == "character":
                current = element.lines[0].text.strip().upper()
                pending = None
                continue
            if not current or current != wanted:
                continue
            if element.type == "dialogue":
                if pending is None:
                    pending = {
                        "character": character.strip(),
                        "scene": scene,
                        "element_index": element.index,
                        "dialogue": [],
                        "parentheticals": [],
                    }
                    out.append(pending)
                pending["dialogue"].append(element.rendered)
            elif element.type == "parenthetical":
                if pending is None:
                    pending = {
                        "character": character.strip(),
                        "scene": scene,
                        "element_index": element.index,
                        "dialogue": [],
                        "parentheticals": [],
                    }
                    out.append(pending)
                pending["parentheticals"].append(element.rendered)
        for entry in out:
            entry["dialogue"] = " ".join(entry["dialogue"])
            entry["parentheticals"] = " ".join(entry["parentheticals"])
            entry["words"] = len(entry["dialogue"].split())
        return out

    def moods(self) -> list[dict]:
        """Estados de animo detectados en las acotaciones.

        Es una heuristica: ni Trelby ni el formato .trelby guardan el estado
        de animo de un personaje.
        """
        found: dict[str, int] = {}
        for element in self.elements:
            if element.type != "parenthetical":
                continue
            for mood in detect_moods(element.rendered):
                found[mood] = found.get(mood, 0) + 1
        return [
            {"mood": mood, "count": count} for mood, count in sorted(found.items())
        ]

    def config(self) -> dict:
        """Devuelve las secciones de configuracion parseadas."""
        sections: dict[str, dict] = {}
        current = None
        for line in self._header.split("\n"):
            if line.startswith("#Begin-"):
                current = line[len("#Begin-") :].strip()
                sections[current] = {"values": {}, "lists": {}}
                continue
            if line.startswith("#End-"):
                current = None
                continue
            if current is None or not line or ":" not in line:
                continue
            key, _, value = line.partition(":")
            key = key.strip()
            value = value.strip()
            data = sections[current]
            if key.endswith("/"):
                continue
            match = re.match(r"^(.*)/(\d+)$", key)
            if match:
                base, index = match.group(1), int(match.group(2))
                data["lists"].setdefault(base, {})[index] = value
            else:
                data["values"][key] = _parse_value(value)
        for data in sections.values():
            for base, items in data["lists"].items():
                data["values"][base] = [items[i] for i in sorted(items)]
        return sections

    # --------------------------------------------------------------- escritura

    def _next_index(self) -> int:
        return len(self.elements)

    def set_scene_heading(self, scene_number: int, heading: str) -> dict:
        scenes = self.list_scenes()
        target = next((s for s in scenes if s["scene_number"] == scene_number), None)
        if target is None:
            raise TrelbyError(f"No existe la escena {scene_number}.")
        element = self.read_element(target["element_index"])
        element.lines[0].text = heading
        return {"scene_number": scene_number, "element_index": element.index, "heading": heading}

    def update_element(self, element_index: int, lines: list[str]) -> dict:
        element = self.read_element(element_index)
        if not lines:
            raise TrelbyError("El elemento nuevo no puede estar vacio.")
        lt = element.lines[0].lt
        pattern = [line.lb for line in element.lines]
        new_lines = []
        for i, text in enumerate(lines):
            if i == len(lines) - 1:
                lb = "."
            else:
                lb = pattern[i] if i < len(pattern) else ">"
                if lb == ".":
                    lb = ">"
            new_lines.append(ScriptLine(lb, lt, text))
        element.lines = new_lines
        return element.as_dict()

    def append_element(
        self,
        element_index: int,
        text: str,
        element_type: str = "action",
        after: bool = True,
    ) -> dict:
        if element_type not in LT_NAME:
            raise TrelbyError(f"Tipo de elemento desconocido: {element_type}")
        lt = LT_NAME[element_type]
        new_element = Element(self._next_index(), self._lines_for(text, lt))
        position = element_index + 1 if after else element_index
        position = max(0, min(position, len(self.elements)))
        self.elements.insert(position, new_element)
        self._reindex()
        return new_element.as_dict()

    def insert_scene(
        self,
        after_scene_number: int | None = None,
        heading: str = "NEW SCENE",
        body: str = "",
        element_type: str = "action",
    ) -> dict:
        """Inserta una escena.

        Trelby exige que cada elemento contenga lineas de un solo tipo, asi que
        el encabezado de escena y el cuerpo son dos elementos distintos.
        """
        if element_type not in LT_NAME:
            raise TrelbyError(f"Tipo de elemento desconocido: {element_type}")
        scene = Element(
            self._next_index(), [ScriptLine(".", LT_NAME["scene"], heading)]
        )
        new_elements = [scene]
        if body:
            new_elements.append(
                Element(self._next_index() + 1, self._lines_for(body, LT_NAME[element_type]))
            )
        if after_scene_number is None:
            position = len(self.elements)
        else:
            scenes = self.list_scenes()
            target = next((s for s in scenes if s["scene_number"] == after_scene_number), None)
            if target is None:
                raise TrelbyError(f"No existe la escena {after_scene_number}.")
            position = target["element_index"] + 1
        self.elements[position:position] = new_elements
        self._reindex()
        result = {"scene_element_index": scene.index, "heading": heading}
        if len(new_elements) > 1:
            result["body_element_index"] = new_elements[1].index
        return result

    def delete_element(self, element_index: int) -> dict:
        element = self.read_element(element_index)
        self.elements.remove(element)
        self._reindex()
        return {"deleted_element_index": element_index}

    def apply_template(self, template: str = "tres_actos") -> dict:
        """Inserta un salto de acto por capitulo y una escena por beat.

        El encabezado de cada escena lleva el nombre del beat (sustituyelo
        por el encabezado real) y en una nota debajo quedan el objetivo, el
        conflicto y el desenlace; las notas no se imprimen. La plantilla se
        anade al final: no borra ni modifica lo que ya hay.
        """
        from scriptio import templates as templates_lib

        try:
            tpl = templates_lib.get_template(template)
        except ValueError as exc:
            raise TrelbyError(str(exc)) from exc
        act_breaks: list[int] = []
        scenes: list[dict] = []
        for chapter in tpl.chapters:
            act = self.append_element(
                len(self.elements) - 1, chapter.title, "act_break", True
            )
            act_breaks.append(act["index"])
            for scene in chapter.scenes:
                note_lines = []
                if scene.goal:
                    note_lines.append(f"Objetivo: {scene.goal}")
                if scene.conflict:
                    note_lines.append(f"Conflicto: {scene.conflict}")
                if scene.outcome:
                    note_lines.append(f"Desenlace: {scene.outcome}")
                result = self.insert_scene(
                    None, scene.title, "\n".join(note_lines), "note"
                )
                scenes.append(result)
        return {
            "template": tpl.name,
            "act_breaks": act_breaks,
            "scenes": scenes,
            "scene_count": len(scenes),
        }

    def _reindex(self) -> None:
        for i, element in enumerate(self.elements):
            element.index = i
