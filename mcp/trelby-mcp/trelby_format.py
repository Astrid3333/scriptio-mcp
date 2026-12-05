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
from dataclasses import dataclass, field
from pathlib import Path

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

    def search(self, query: str, element_type: str | None = None) -> list[dict]:
        needle = query.lower()
        hits = []
        for element in self.elements:
            if element_type and element.type != element_type:
                continue
            for line_number, line in enumerate(element.lines):
                if needle in line.text.lower():
                    hits.append(
                        {
                            "element_index": element.index,
                            "element_type": element.type,
                            "line_number": line_number,
                            "text": line.text,
                        }
                    )
        return hits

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

    def _reindex(self) -> None:
        for i, element in enumerate(self.elements):
            element.index = i
