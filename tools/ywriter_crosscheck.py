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

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "mcp" / "ywriter-mcp"))
sys.path.insert(0, str(REPO / "mcp"))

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
                str(cid): {"title": loc.title, "desc": loc.desc}
                for cid, loc in novel.locations.items()
            },
        }
    except Exception as exc:
        out[path] = {"error": "%s: %s" % (type(exc).__name__, exc)}
print(json.dumps(out))
"""

# Lectura de los campos concretos que escribimos, con el orden de las
# escenas intacto: sirve para comprobar que lo que escribimos se lee igual.
WRITE_REFERENCE_SCRIPT = """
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
            "scenes": {
                str(sid): {
                    "title": scn.title,
                    "status": scn.status,
                    "goal": scn.goal,
                    "conflict": scn.conflict,
                    "outcome": scn.outcome,
                    "tags": sorted(scn.tags or []),
                    "field1": scn.field1,
                    "field2": scn.field2,
                    "content": scn.sceneContent,
                    "scnArcs": scn.scnArcs,
                    "scType": scn.scType,
                }
                for sid, scn in novel.scenes.items()
            },
            "chapters": {
                str(cid): {"title": chp.title, "scenes": list(chp.srtScenes)}
                for cid, chp in novel.chapters.items()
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
    return json.loads(proc.stdout)


def pywriter_write_reference(paths: list[Path]) -> dict | None:
    """Relee con PyWriter los campos concretos que escribimos."""
    src = PYWRITER_SRC / "src"
    if not src.is_dir():
        return None
    proc = subprocess.run(
        [
            PYWRITER_PYTHON,
            "-c",
            WRITE_REFERENCE_SCRIPT,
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
    return json.loads(proc.stdout)


def _normalize(value):
    """PyWriter deja None donde el campo no existe; nosotros devolvemos ""."""
    if isinstance(value, dict):
        return {k: _normalize(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_normalize(v) for v in value]
    if value is None:
        return ""
    return value


WRITE_SCENE_TITLE = "Escena creada por la verificacion de escritura"
WRITE_GOAL = "Objetivo de prueba"
WRITE_CONFLICT = "Conflicto de prueba"
WRITE_OUTCOME = "Desenlace de prueba"
WRITE_ARCS = "Arco de prueba"
WRITE_CHAPTER_TITLE = "Capitulo creado por la verificacion"


def project_template(project) -> dict:
    """Aplica la plantilla de tres actos al proyecto abierto.

    Se comprueba con PyWriter que los capitulos, las escenas y sus
    metadatos narrativos quedan como yWriter espera leerlos.
    """
    from scriptio import templates as templates_lib

    tpl = templates_lib.get_template("tres_actos")
    chapters = []
    scenes = []
    for chapter in tpl.chapters:
        created = project.create_chapter(chapter.title, chapter.desc)
        chapters.append((created["chapter_id"], chapter.title))
        for scene in chapter.scenes:
            result = project.create_scene(
                scene.title, content="", chapter_id=created["chapter_id"]
            )
            project.set_scene_metadata(
                result["scene_id"],
                goal=scene.goal,
                conflict=scene.conflict,
                outcome=scene.outcome,
            )
            scenes.append((result["scene_id"], scene.title, scene.goal))
    return {"chapters": chapters, "scenes": scenes}


def write_verification(path: Path, source) -> tuple[int, list[str]]:
    """Escribe con nuestro editor y comprueba que PyWriter lee lo escrito.

    Es la comprobacion que faltaba: hasta ahora solo se comparaba la
    lectura. Si escribimos un estado donde yWriter espera un numero, o una
    escena que no entra en la lista del capitulo, PyWriter (y yWriter)
    fallan al abrir el archivo; aqui se detecta antes.
    """
    import shutil
    import tempfile

    from yw7 import Yw7Project

    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / path.name
        shutil.copyfile(path, copy)
        try:
            project = Yw7Project.load(copy)
            scenes = project.scenes()
            if not scenes:
                return 0, [f"{path.name}: no hay escenas donde probar la escritura"]
            first = scenes[0]
            chapter_id = first.chapter_id
            if not chapter_id:
                chapters = project.chapters()
                if not chapters:
                    return 0, [f"{path.name}: no hay capitulos donde probar"]
                chapter_id = chapters[0].id

            project.update_scene(first.id, status="2nd edit")
            project.set_scene_metadata(
                first.id,
                goal=WRITE_GOAL,
                conflict=WRITE_CONFLICT,
                outcome=WRITE_OUTCOME,
                tags=["Verificacion", "Escritura"],
                campos_libres={"Field1": "3"},
                variables_escena={"Field_SceneArcs": WRITE_ARCS},
            )
            created = project.create_scene(
                WRITE_SCENE_TITLE,
                content="Texto de la escena de prueba.",
                chapter_id=chapter_id,
            )
            new_id = created["scene_id"]
            project.move_scene(new_id, first.id)

            new_chapter = project.create_chapter(WRITE_CHAPTER_TITLE)
            chapter_scene = project.create_scene(
                "Escena del capitulo nuevo",
                content="Texto.",
                chapter_id=new_chapter["chapter_id"],
            )
            template = project_template(project)
            copy.write_bytes(project.to_bytes())
        except Exception as exc:
            return 1, [
                f"{path.name}: la escritura fallo ({type(exc).__name__}: {exc})"
            ]

        ref = source([copy])
        expected = ref.get(str(copy)) if ref else None
        if not expected:
            return 1, [f"{path.name}: PyWriter no pudo releer el archivo editado"]
        if "error" in expected:
            return 1, [
                f"{path.name}: PyWriter no pudo leer el archivo editado: "
                f"{expected['error']}"
            ]
        scenes_ref = expected["scenes"]
        if first.id not in scenes_ref:
            return 1, [f"{path.name}: la escena editada ya no esta en el archivo"]
        edited = scenes_ref[first.id]
        if edited.get("status") != 4:
            problems.append(
                f"{path.name}: el estado se leyo como {edited.get('status')!r}, "
                "se esperaba 4 (2nd Edit)"
            )
        if edited.get("goal") != WRITE_GOAL:
            problems.append(f"{path.name}: el objetivo no se leyo bien")
        if edited.get("conflict") != WRITE_CONFLICT:
            problems.append(f"{path.name}: el conflicto no se leyo bien")
        if edited.get("outcome") != WRITE_OUTCOME:
            problems.append(f"{path.name}: el desenlace no se leyo bien")
        if sorted(edited.get("tags") or []) != ["Escritura", "Verificacion"]:
            problems.append(f"{path.name}: las etiquetas no se leyeron bien")
        if str(edited.get("field1")) != "3":
            problems.append(
                f"{path.name}: la valoracion Field1 se leyo como "
                f"{edited.get('field1')!r}, se esperaba '3'"
            )
        if edited.get("scnArcs") != WRITE_ARCS:
            problems.append(
                f"{path.name}: la variable Field_SceneArcs no se leyo bien "
                f"({edited.get('scnArcs')!r})"
            )
        if new_id not in scenes_ref:
            problems.append(f"{path.name}: la escena nueva no esta en el archivo")
        else:
            if scenes_ref[new_id].get("title") != WRITE_SCENE_TITLE:
                problems.append(f"{path.name}: el titulo de la escena nueva no se leyo")
            order = expected["chapters"].get(chapter_id, {}).get("scenes", [])
            if new_id not in order:
                problems.append(
                    f"{path.name}: la escena nueva no esta en la lista del "
                    f"capitulo {chapter_id}"
                )
            elif first.id in order and order.index(new_id) != order.index(first.id) + 1:
                problems.append(
                    f"{path.name}: la escena nueva no quedo justo despues de la "
                    "escena de referencia"
                )
        new_chapter_ref = expected["chapters"].get(new_chapter["chapter_id"])
        if not new_chapter_ref:
            problems.append(f"{path.name}: el capitulo nuevo no esta en el archivo")
        else:
            if new_chapter_ref.get("title") != WRITE_CHAPTER_TITLE:
                problems.append(
                    f"{path.name}: el titulo del capitulo nuevo se leyo como "
                    f"{new_chapter_ref.get('title')!r}"
                )
            if chapter_scene["scene_id"] not in new_chapter_ref.get("scenes", []):
                problems.append(
                    f"{path.name}: la escena del capitulo nuevo no esta en su "
                    "lista <ScID>"
                )
        if template:
            for chapter_id, chapter_title in template["chapters"]:
                chapter_ref = expected["chapters"].get(chapter_id)
                if not chapter_ref:
                    problems.append(
                        f"{path.name}: el capitulo de la plantilla no esta en el "
                        "archivo"
                    )
                    continue
                if chapter_ref.get("title") != chapter_title:
                    problems.append(
                        f"{path.name}: el titulo del capitulo de la plantilla se "
                        f"leyo como {chapter_ref.get('title')!r}"
                    )
                for scene_id, scene_title, goal in template["scenes"]:
                    if scene_id not in scenes_ref:
                        problems.append(
                            f"{path.name}: la escena de la plantilla no esta en "
                            "el archivo"
                        )
                        continue
                    scene_ref = scenes_ref[scene_id]
                    if scene_ref.get("title") != scene_title:
                        problems.append(
                            f"{path.name}: el titulo de la escena de la plantilla "
                            f"se leyo como {scene_ref.get('title')!r}"
                        )
                    if scene_ref.get("goal") != goal:
                        problems.append(
                            f"{path.name}: el objetivo de la escena de la "
                            "plantilla no se leyo bien"
                        )
    return len(problems), problems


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
    # Verificacion de escritura: lo que escribimos tiene que volver a leerse
    # igual (y sin que PyWriter se caiga al abrir el archivo).
    write_ref = pywriter_write_reference([])
    if write_ref is None:
        if strict:
            print(
                "ERR: no se pudo ejecutar la verificacion de escritura contra "
                "PyWriter."
            )
            failures += 1
    else:
        for path in targets:
            count, problems = write_verification(path, pywriter_write_reference)
            if count:
                failures += count
                for problem in problems:
                    print(f"ERR {problem}")
            else:
                print(
                    f"OK  {path.name}: las escrituras (estado, metadatos, "
                    "valoracion, variables, escena nueva y orden) se releen "
                    "bien con PyWriter"
                )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
