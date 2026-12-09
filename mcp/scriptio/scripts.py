"""Capa de servicio: acceso uniforme a un guion .yw7 o a un guion .trelby.

Los servidores MCP y la interfaz web usan esta capa, de modo que las reglas
de edicion (que campos existen en cada formato, como se identifica una
escena, que operaciones son validas) viven en un solo sitio y la interfaz no
puede hacer algo que el formato no admita.

Cada adaptador expone:

* ``kind``: ``"yw7"`` o ``"trelby"``;
* ``overview()``: informacion del proyecto, capitulos, escenas y estadisticas;
* ``scenes()`` y ``scene(id)``: el indice de escenas y el detalle de una;
* ``apply(op, params)``: aplica una operacion de escritura en memoria;
* ``to_bytes()``: los bytes listos para escribir.
"""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

from . import safety

MCP_DIR = Path(__file__).resolve().parent.parent

_MODULE_CACHE: dict[str, object] = {}


class ScriptError(RuntimeError):
    """Operacion invalida sobre el guion."""


def _load_module(name: str, relative: str):
    """Carga un modulo del repo por ruta (los paquetes tienen guion en el nombre)."""
    if name in _MODULE_CACHE:
        return _MODULE_CACHE[name]
    path = MCP_DIR / relative
    if not path.exists():
        raise ScriptError(f"No encuentro el modulo {name} en {path}.")
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ScriptError(f"No puedo cargar el modulo {name}.")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    _MODULE_CACHE[name] = module
    return module


class BaseScript:
    """Interface comun a los dos formatos."""

    kind = ""
    extensions: tuple[str, ...] = ()
    app_names: tuple[str, ...] = ()

    def __init__(self, path: Path):
        self.path = Path(path)

    @classmethod
    def load(cls, path: str | Path) -> "BaseScript":
        raise NotImplementedError

    def to_bytes(self) -> bytes:
        raise NotImplementedError

    def overview(self) -> dict:
        raise NotImplementedError

    def scenes(self) -> list[dict]:
        raise NotImplementedError

    def scene(self, scene_id: str) -> dict:
        raise NotImplementedError

    def apply(self, op: str, params: dict) -> dict:
        raise NotImplementedError

    def operations(self) -> list[str]:
        """Operaciones de escritura que el formato admite."""
        return []

    def search(self, query: str, **filters) -> list[dict]:
        return []


class Yw7Script(BaseScript):
    """Adaptador de proyectos yWriter 7."""

    kind = "yw7"
    extensions = (".yw7",)
    app_names = ("yWriter",)

    def __init__(self, path: Path, project):
        super().__init__(path)
        self.project = project

    @classmethod
    def load(cls, path: str | Path) -> "Yw7Script":
        resolved = safety.resolve_script(str(path), cls.extensions)
        yw7 = _load_module("yw7", "ywriter-mcp/yw7.py")
        return cls(resolved, yw7.Yw7Project.load(resolved))

    def to_bytes(self) -> bytes:
        return self.project.to_bytes()

    def overview(self) -> dict:
        return {
            "kind": self.kind,
            "path": str(self.path),
            "info": self.project.project_info(),
            "chapters": [c.as_dict() for c in self.project.chapters()],
            "scenes": self.scenes(),
            "characters": [c.as_dict() for c in self.project.characters()],
            "locations": [c.as_dict() for c in self.project.locations()],
            "stats": self.project.stats(),
            "operations": self.operations(),
        }

    def scenes(self) -> list[dict]:
        out = []
        for scene in self.project.ordered_scenes():
            out.append(
                {
                    "id": scene.id,
                    "title": scene.title,
                    "chapter_id": self.project.scene_chapter(scene.id),
                    "status": scene.status,
                    "status_code": scene.status_code,
                    "word_count": scene.word_count,
                    "letter_count": scene.letter_count,
                }
            )
        return out

    def scene(self, scene_id: str) -> dict:
        scene = self.project.scene(scene_id)
        data = scene.as_dict(include_content=True)
        data["metadata"] = self.project.scene_metadata(scene_id)
        data["chapter_title"] = ""
        chapter_id = self.project.scene_chapter(scene_id)
        if chapter_id:
            try:
                data["chapter_title"] = self.project.chapter(chapter_id).title
            except Exception:
                data["chapter_title"] = ""
        return data

    def operations(self) -> list[str]:
        return [
            "save_scene",
            "update_scene",
            "append_scene",
            "create_scene",
            "set_status",
            "set_metadata",
            "update_chapter",
            "move_scene",
            "delete_scene",
            "apply_template",
        ]

    def apply(self, op: str, params: dict) -> dict:
        if op == "save_scene":
            # Una sola pasada en memoria y una sola escritura: hacer tres
            # escrituras seguidas del mismo archivo choca con la proteccion
            # que rechaza los archivos modificados hace nada (la segunda
            # escritura seria rechazada por la primera).
            scene_id = params["scene_id"]
            self.project.update_scene(
                scene_id,
                title=params.get("title"),
                desc=params.get("desc"),
                content=params.get("content"),
            )
            self.project.set_scene_metadata(
                scene_id,
                goal=params.get("goal"),
                conflict=params.get("conflict"),
                outcome=params.get("outcome"),
                tags=params.get("tags"),
                status=params.get("status"),
                campos_libres=params.get("campos_libres"),
            )
            return {"ok": True, "scene_id": scene_id}
        if op == "update_scene":
            return self.project.update_scene(
                params["scene_id"],
                title=params.get("title"),
                desc=params.get("desc"),
                content=params.get("content"),
            )
        if op == "append_scene":
            return self.project.append_scene_content(
                params["scene_id"],
                params.get("text", ""),
                params.get("separator", "\n\n"),
            )
        if op == "create_scene":
            return self.project.create_scene(
                params.get("title", "NEW SCENE"),
                content=params.get("content", ""),
                chapter_id=params.get("chapter_id"),
                desc=params.get("desc", ""),
                status=params.get("status", ""),
                after_scene_id=params.get("after_scene_id"),
            )
        if op == "set_status":
            return self.project.set_scene_metadata(
                params["scene_id"], status=params.get("status")
            )
        if op == "set_metadata":
            return self.project.set_scene_metadata(
                params["scene_id"],
                goal=params.get("goal"),
                conflict=params.get("conflict"),
                outcome=params.get("outcome"),
                tags=params.get("tags"),
                campos_libres=params.get("campos_libres"),
                variables_escena=params.get("variables_escena"),
                linea_temporal=params.get("linea_temporal"),
                estructura=params.get("estructura"),
            )
        if op == "update_chapter":
            return self.project.update_chapter(
                params["chapter_id"],
                title=params.get("title"),
                desc=params.get("desc"),
            )
        if op == "move_scene":
            return self.project.move_scene(
                params["scene_id"], params.get("after_scene_id")
            )
        if op == "delete_scene":
            return self.project.delete_scene(params["scene_id"])
        if op == "apply_template":
            return self.project.apply_template(params.get("template", "tres_actos"))
        raise ScriptError(f"Operacion desconocida: {op}")

    def search(self, query: str, **filters) -> list[dict]:
        return self.project.search(query, **filters)


class TrelbyAdapter(BaseScript):
    """Adaptador de guiones Trelby."""

    kind = "trelby"
    extensions = (".trelby",)
    app_names = ("Trelby",)

    def __init__(self, path: Path, script):
        super().__init__(path)
        self.script = script

    @classmethod
    def load(cls, path: str | Path) -> "TrelbyAdapter":
        resolved = safety.resolve_script(str(path), cls.extensions)
        trelby_format = _load_module("trelby_format", "trelby-mcp/trelby_format.py")
        return cls(resolved, trelby_format.TrelbyScript.load(resolved))

    def to_bytes(self) -> bytes:
        return self.script.to_bytes()

    def overview(self) -> dict:
        return {
            "kind": self.kind,
            "path": str(self.path),
            "info": self.script.info(),
            "chapters": [],
            "scenes": self.scenes(),
            "characters": self.script.list_characters(),
            "locations": [],
            "stats": self.script.stats(),
            "operations": self.operations(),
        }

    def scenes(self) -> list[dict]:
        out = []
        for scene in self.script.list_scenes():
            out.append(
                {
                    "id": str(scene["scene_number"]),
                    "title": scene["heading"],
                    "chapter_id": "",
                    "status": "",
                    "status_code": "",
                    "word_count": "",
                    "letter_count": "",
                    "element_index": scene["element_index"],
                }
            )
        return out

    def scene(self, scene_id: str) -> dict:
        number = self._scene_number(scene_id)
        content = self.script.scene_content(number)
        return {
            "id": str(number),
            "title": content["heading"],
            "content": content["text"],
            "elements": content["elements"],
            "metadata": {},
        }

    def operations(self) -> list[str]:
        return [
            "save_scene",
            "update_scene",
            "append_scene",
            "create_scene",
            "update_element",
            "delete_element",
            "apply_template",
        ]

    def _scene_number(self, scene_id: str) -> int:
        try:
            return int(scene_id)
        except (TypeError, ValueError) as exc:
            raise ScriptError(f"Identificador de escena invalido: {scene_id!r}") from exc

    def apply(self, op: str, params: dict) -> dict:
        if op == "save_scene":
            # Una sola escritura para toda la edicion de la escena (ver la
            # nota en el adaptador de yWriter).
            number = self._scene_number(params["scene_id"])
            result = self.script.set_scene_heading(
                number, params.get("title", "NEW SCENE")
            )
            if params.get("content") is not None:
                body = self._scene_body_elements(number)
                if body:
                    self.script.update_element(
                        body[0]["index"], params["content"].split("\n")
                    )
                    for extra in body[1:]:
                        self.script.delete_element(extra["index"])
                elif params["content"].strip():
                    self.script.append_element(
                        self._scene_element_index(number),
                        params["content"],
                        "action",
                    )
            return result
        if op == "update_scene":
            number = self._scene_number(params["scene_id"])
            result = self.script.set_scene_heading(
                number, params.get("title", "NEW SCENE")
            )
            if params.get("content") is not None:
                body = self._scene_body_elements(number)
                if body:
                    self.script.update_element(
                        body[0]["index"], params["content"].split("\n")
                    )
                    for extra in body[1:]:
                        self.script.delete_element(extra["index"])
                elif params["content"].strip():
                    self.script.append_element(
                        self._scene_element_index(number),
                        params["content"],
                        "action",
                    )
            return result
        if op == "append_scene":
            number = self._scene_number(params["scene_id"])
            return self.script.append_element(
                self._scene_element_index(number),
                params.get("text", ""),
                params.get("element_type", "action"),
            )
        if op == "create_scene":
            return self.script.insert_scene(
                params.get("after_scene_number"),
                params.get("title", "NEW SCENE"),
                params.get("content", ""),
                params.get("element_type", "action"),
            )
        if op == "update_element":
            return self.script.update_element(
                int(params["element_index"]),
                params.get("lines", []),
            )
        if op == "delete_element":
            return self.script.delete_element(int(params["element_index"]))
        if op == "apply_template":
            return self.script.apply_template(params.get("template", "tres_actos"))
        raise ScriptError(f"Operacion desconocida: {op}")

    def _scene_element_index(self, number: int) -> int:
        for scene in self.script.list_scenes():
            if scene["scene_number"] == number:
                return scene["element_index"]
        raise ScriptError(f"No existe la escena {number}.")

    def _scene_body_elements(self, number: int) -> list[dict]:
        content = self.script.scene_content(number)
        return [
            element
            for element in content["elements"]
            if element["index"] != content["element_index"]
        ]

    def search(self, query: str, **filters) -> list[dict]:
        return self.script.search(query, **filters)


def load_script(path: str | Path) -> BaseScript:
    """Carga el guion de la ruta, deduzcando el formato por la extension."""
    suffix = Path(path).expanduser().suffix.lower()
    if suffix == ".yw7":
        return Yw7Script.load(path)
    if suffix == ".trelby":
        return TrelbyAdapter.load(path)
    raise ScriptError(
        f"Formato no soportado: '{suffix}'. Se esperaba '.yw7' o '.trelby'."
    )


def list_scripts(directory: str | Path) -> list[dict]:
    """Lista los guiones de un directorio (los .yw7 y .trelby de primer nivel)."""
    root = Path(directory).expanduser()
    if not root.is_dir():
        raise ScriptError(f"No es un directorio: {root}")
    found = []
    for entry in sorted(root.iterdir()):
        if not entry.is_file():
            continue
        suffix = entry.suffix.lower()
        if suffix not in (".yw7", ".trelby"):
            continue
        stat = entry.stat()
        found.append(
            {
                "path": str(entry.resolve()),
                "name": entry.name,
                "kind": "yw7" if suffix == ".yw7" else "trelby",
                "size": stat.st_size,
                "mtime": stat.st_mtime,
            }
        )
    return found
