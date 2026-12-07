#!/usr/bin/env python3
"""Verificacion cruzada del lector .yw7: el nuestro frente al de PyWriter.

Compara los datos leidos por ``mcp/ywriter-mcp/yw7.py`` con los que lee
PyWriter (``pywriter.yw.yw7_file.Yw7File``) sobre los mismos archivos.

Requisitos (opcionales; si falta PyWriter, el script sale con un aviso y
codigo 0):
  * codigo de PyWriter: variable PYWRITER_SRC o
    ~/.cache/scriptio-crosscheck/pywriter
  * PyWriter importa con lxml y python-xml: PYWRITER_PYTHON (por defecto,
    el Python del sistema)

Uso:
    python3 tools/ywriter_crosscheck.py [archivo.yw7 ...]
    python3 tools/ywriter_crosscheck.py --strict   # falla si la referencia no esta
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "mcp" / "ywriter-mcp"))

CACHE = Path(
    os.environ.get("SCRIPTIO_CACHE", "~/.cache/scriptio-crosscheck")
).expanduser()
PYWRITER_SRC = Path(os.environ.get("PYWRITER_SRC", str(CACHE / "pywriter")))
PYWRITER_PYTHON = os.environ.get("PYWRITER_PYTHON", sys.executable)
DEFAULT_TARGETS = [
    PYWRITER_SRC / "test/data/_scenes/normal.yw7",
    REPO / "mcp/ywriter-mcp/tests/fixtures/minimal.yw7",
]


def bootstrap() -> bool:
    """Descarga el codigo de PyWriter si no esta en la cache."""
    if not (PYWRITER_SRC / "src").is_dir():
        PYWRITER_SRC.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando PyWriter en {PYWRITER_SRC} ...")
        proc = subprocess.run(
            [
                "git", "clone", "--depth", "1",
                "https://github.com/peter88213/PyWriter.git", str(PYWRITER_SRC),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print("AVISO: no se pudo descargar PyWriter:", proc.stderr[-500:])
            return False
    return True

REFERENCE_SCRIPT = """
import json
import sys

sys.path.insert(0, sys.argv[1])

from pywriter.model.novel import Novel
from pywriter.yw.yw7_file import Yw7File

out = {}
for path in sys.argv[2:]:
    try:
        handle = Yw7File(path)
        handle.novel = Novel()
        handle.read()
        novel = handle.novel
        out[path] = {
            "title": novel.title,
            "author": novel.authorName,
            "scenes": {
                str(sid): {
                    "title": scn.title,
                    "desc": scn.desc,
                    "notes": scn.notes,
                    "content": scn.sceneContent,
                    "characters": sorted(scn.characters or []),
                    "locations": sorted(scn.locations or []),
                    "goal": scn.goal,
                    "conflict": scn.conflict,
                    "outcome": scn.outcome,
                    "tags": sorted(scn.tags or []),
                }
                for sid, scn in novel.scenes.items()
            },
            "chapters": {
                str(cid): {
                    "title": chp.title,
                    "scenes": sorted(chp.srtScenes),
                }
                for cid, chp in novel.chapters.items()
            },
            "characters": {
                str(cid): {"title": crt.title, "full_name": crt.fullName}
                for cid, crt in novel.characters.items()
            },
            "locations": {
                str(lid): {"title": loc.title, "desc": loc.desc}
                for lid, loc in novel.locations.items()
            },
        }
    except Exception as exc:
        out[path] = {"error": "%s: %s" % (type(exc).__name__, exc)}
print(json.dumps(out))
"""


def pywriter_reference(paths: list[Path]) -> dict | None:
    if not bootstrap():
        print(
            "AVISO: no esta disponible el codigo de PyWriter "
            f"({PYWRITER_SRC}); se omite la verificacion cruzada."
        )
        return None
    src = PYWRITER_SRC / "src"
    if not src.is_dir():
        print(
            "AVISO: no esta disponible el codigo de PyWriter "
            f"({PYWRITER_SRC}); se omite la verificacion cruzada."
        )
        return None
    proc = subprocess.run(
        [
            PYWRITER_PYTHON,
            "-c",
            REFERENCE_SCRIPT,
            str(src),
            *[str(p) for p in paths],
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print("AVISO: el lector de PyWriter fallo:")
        print(proc.stderr[-2000:])
        return None
    return __import__("json").loads(proc.stdout)


def _normalize(value):
    """PyWriter deja None donde el campo no existe; nosotros devolvemos ""."""
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    if value is None:
        return ""
    return value


def main() -> int:
    from yw7 import Yw7Project

    args = sys.argv[1:]
    strict = "--strict" in args
    if strict:
        args.remove("--strict")
    targets = [Path(a) for a in args] or [
        p for p in DEFAULT_TARGETS if p.exists()
    ]
    if not targets:
        print("No hay archivos .yw7 que comparar.")
        return 0 if not strict else 2

    failures = 0
    ref = pywriter_reference(targets)
    if ref is None:
        if strict:
            print(
                "ERR: no se pudo ejecutar la verificacion cruzada contra "
                "PyWriter (referencia no disponible)."
            )
            return 2
        return 0

    for path in targets:
        key = str(path)
        expected = ref.get(key)
        if expected is None or "error" in expected:
            print(f"ERR {path.name}: PyWriter no pudo leer el archivo: {expected}")
            failures += 1
            continue
        project = Yw7Project.load(path)
        mine = {
            "title": project.project_info().get("Title", ""),
            "author": project.project_info().get("AuthorName", ""),
            "scenes": {
                s.id: {
                    "title": s.title,
                    "desc": s.desc,
                    "notes": s.notes,
                    "content": s.content,
                    "characters": sorted(s.character_ids),
                    "locations": sorted(s.location_ids),
                    "goal": s.goal,
                    "conflict": s.conflict,
                    "outcome": s.outcome,
                    "tags": sorted(s.tags),
                }
                for s in project.scenes()
            },
            "chapters": {
                c.id: {"title": c.title, "scenes": sorted(c.scene_ids)}
                for c in project.chapters()
            },
            "characters": {
                c.id: {"title": c.title, "full_name": c.full_name}
                for c in project.characters()
            },
            "locations": {
                loc.id: {"title": loc.title, "desc": loc.desc}
                for loc in project.locations()
            },
        }
        mine = _normalize(mine)
        expected = _normalize(expected)
        if mine == expected:
            print(
                f"OK  {path.name}: {len(mine['scenes'])} escenas, "
                f"{len(mine['chapters'])} capitulos, {len(mine['characters'])} "
                "personajes coinciden con PyWriter"
            )
        else:
            failures += 1
            print(f"ERR {path.name}: los datos leidos no coinciden con PyWriter")
            for section in (
                "title",
                "author",
                "scenes",
                "chapters",
                "characters",
                "locations",
            ):
                if mine[section] != expected[section]:
                    print(f"   difiere la seccion {section}")
                    if isinstance(expected[section], dict):
                        for key2 in expected[section]:
                            if mine[section].get(key2) != expected[section][key2]:
                                print(f"      {key2}:")
                                print(f"        PyWriter: {expected[section][key2]}")
                                print(f"        propio:    {mine[section].get(key2)}")
                                break
            continue
        # El reparto por personaje se deriva de las escenas de cada personaje:
        # comprobamos que la inversion coincide con el mapa de PyWriter.
        inverse: dict[str, list[str]] = {}
        for scene_id, scene in expected["scenes"].items():
            for cid in scene["characters"]:
                inverse.setdefault(cid, []).append(scene_id)
        report = project.character_scenes()
        ours = {entry["character_id"]: sorted(entry["scene_ids"]) for entry in report["characters"]}
        if ours != {cid: sorted(sids) for cid, sids in inverse.items()}:
            failures += 1
            print(
                f"ERR {path.name}: el reparto por personaje no coincide con "
                "PyWriter"
            )
            continue
        print(
            f"     el reparto por {len(ours)} personajes coincide con PyWriter"
        )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
