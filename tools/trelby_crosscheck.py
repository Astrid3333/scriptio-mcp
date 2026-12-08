#!/usr/bin/env python3
"""Verificacion cruzada del parser Trelby: nuestro formato frente al de Trelby.

Compara elemento a elemento el guion parseado por ``mcp/trelby-mcp/trelby_format.py``
con el parseado por el codigo real de Trelby (``trelby.screenplay``). La unica
diferencia admisible es el ajuste de visualizacion AllCaps que Trelby aplica a
las encabezados de escena: los tipos deben coincidir y el texto debe coincidir
salvo por mayusculas.

Requisitos (opcionales; si faltan, el script sale con un aviso y codigo 0):
  * codigo de Trelby: variable TRELPBY_SRC o ~/.cache/scriptio-crosscheck/trelby
  * interprete con lxml y reportlab: TRELPBY_PYTHON o
    ~/.cache/scriptio-crosscheck/trelby-env/bin/python

Uso:
    python3 tools/trelby_crosscheck.py [archivo.trelby ...]
    python3 tools/trelby_crosscheck.py --strict   # falla si la referencia no esta
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "mcp" / "trelby-mcp"))
sys.path.insert(0, str(REPO / "mcp"))

CACHE = Path(
    os.environ.get("SCRIPTIO_CACHE", "~/.cache/scriptio-crosscheck")
).expanduser()
TRELPBY_SRC = Path(os.environ.get("TRELPBY_SRC", str(CACHE / "trelby")))
TRELPBY_PYTHON = os.environ.get(
    "TRELPBY_PYTHON", str(CACHE / "trelby-env/bin/python")
)
DEFAULT_TARGETS = [
    TRELPBY_SRC / "trelby/sample.trelby",
    REPO / "mcp/trelby-mcp/tests/fixtures/minimal.trelby",
]


def bootstrap() -> bool:
    """Prepara el codigo de Trelby y un interprete con lxml y reportlab.

    Se cachean en ``~/.cache/scriptio-crosscheck`` para que /tmp pueda
    limpiarse sin perder la verificacion cruzada.
    """
    if not TRELPBY_SRC.is_dir():
        TRELPBY_SRC.parent.mkdir(parents=True, exist_ok=True)
        print(f"Descargando Trelby en {TRELPBY_SRC} ...")
        proc = subprocess.run(
            [
                "git", "clone", "--depth", "1", "--branch", "2.4.16.2",
                "https://github.com/trelby/trelby.git", str(TRELPBY_SRC),
            ],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print("AVISO: no se pudo descargar Trelby:", proc.stderr[-500:])
            return False
    if not Path(TRELPBY_PYTHON).exists():
        print("Preparando el interprete con lxml y reportlab ...")
        proc = subprocess.run(
            [sys.executable, "-m", "venv", str(CACHE / "trelby-env")],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            print("AVISO: no se pudo crear el entorno:", proc.stderr[-500:])
            return False
        pip = str(CACHE / "trelby-env/bin/pip")
        subprocess.run([pip, "install", "--quiet", "lxml", "reportlab"], check=False)
    return True

WX_STUB = '''
class _Stub:
    def __init__(self, *a, **k):
        pass
    def __getattr__(self, name):
        return _Stub()
    def __call__(self, *a, **k):
        return _Stub()
    def __iter__(self):
        return iter(())
    def __bool__(self):
        return False
    def __int__(self):
        return 0


for _n in (
    "Frame", "Dialog", "Window", "Panel", "App", "Colour", "Font", "Bitmap",
    "MemoryDC", "BoxSizer", "StaticText", "TextCtrl", "Button", "Menu",
    "MenuBar", "MenuItem", "ListBox", "ListCtrl", "TextEntryDialog",
    "MessageDialog", "ProgressDialog", "FileDialog", "DirDialog",
    "SingleChoiceDialog", "MultiChoiceDialog", "DatePickerCtrl",
    "CalendarCtrl", "Grid", "GridEvent", "Size", "Point", "Rect", "Timer",
    "Event", "CommandEvent", "MouseEvent", "KeyEvent", "CloseEvent",
    "PaintEvent", "AppConsole", "TheClipboard", "ClipboardData",
    "TextDataObject", "DataObject", "Sound", "HtmlWindow", "StyledTextCtrl",
    "SpinCtrl", "ComboBox", "CheckBox", "RadioButton", "Gauge", "StatusBar",
    "ToolBar", "Notebook", "Choice", "SearchCtrl", "TopLevelWindow",
    "TopLevelWindowGTK", "WindowNR", "AnyWindow", "ScrolledWindow",
    "SplitterWindow", "SingleSelectionDialog", "FileSelector",
):
    globals()[_n] = _Stub

_keys = {
    "WXK_BACK": 300, "WXK_TAB": 301, "WXK_RETURN": 302, "WXK_ESCAPE": 303,
    "WXK_DELETE": 304, "WXK_END": 305, "WXK_HOME": 306, "WXK_LEFT": 307,
    "WXK_UP": 308, "WXK_RIGHT": 309, "WXK_DOWN": 310, "WXK_PAGEUP": 311,
    "WXK_PAGEDOWN": 312, "WXK_SPACE": 313, "WXK_INSERT": 314,
    "FONTENCODING_ISO8859_1": 0, "FONTSTYLE_NORMAL": 0, "FONTWEIGHT_NORMAL": 0,
    "VERTICAL": 8, "HORIZONTAL": 4, "EXPAND": 0x2000, "ALL": 0xF,
    "OK": 0x00000004, "SYS_SCREEN_Y": 0, "SYS_SCREEN_X": 1,
    "TE_CENTRE": 0x03, "TE_RIGHT": 0x08, "TE_LEFT": 0x10,
    "TE_MULTILINE": 0x200, "TE_RICH2": 0x4000, "TE_READONLY": 0x0010,
    "TE_PROCESS_ENTER": 0x0400, "DefaultPosition": -1, "DefaultSize": -1,
    "RESIZE_BORDER": 0x40, "CAPTION": 0x20000000 | 0xC0000000,
    "CLOSE_BOX": 0x1000, "SYSTEM_MENU": 0x800, "MAXIMIZE_BOX": 0x0200,
    "MINIMIZE_BOX": 0x0400, "STAY_ON_TOP": 0x8000, "ICON": 0x00040000,
    "FRAME_FLOAT_ON_PARENT": 0x00000002, "BOTH": 0x0500, "LEFT": 0x0020,
    "RIGHT": 0x0040, "TOP": 0x0080, "BOTTOM": 0x0100, "ID_ANY": -1,
    "ID_OK": 5100, "ID_CANCEL": 5101, "ITEM_NORMAL": 0,
    "LIST_STATE_SELECTED": 1, "LIST_STATE_FOCUSED": 2, "FULLSCREEN": 0x01,
    "WINDOW_STYLE": 0, "RAISED_BORDER": 0x40000000,
    "SUNKEN_BORDER": 0x08000000, "TAB_TRAVERSAL": 0x00080000,
    "SIMPLE_BORDER": 0x00000004, "DONT_RESIZE": 0x0001,
    "TRANSPARENT_WINDOW": 0x0020, "NO_FULL_RECAPTURE": 0x0100,
    "VSCROLL": 0x80000000, "HSCROLL": 0x40000000,
}
for _i in range(1, 25):
    _keys["WXK_F%d" % _i] = 400 + _i
globals().update(_keys)
'''

TYPE_BY_CODE = {
    1: "scene",
    2: "action",
    3: "character",
    4: "dialogue",
    5: "parenthetical",
    6: "transition",
    7: "shot",
    8: "note",
    9: "act_break",
}

LB_BY_CODE = {1: ">", 2: "+", 3: "&", 4: "|", 5: "."}

IMPORT_REFERENCE_SCRIPT = """
import base64
import difflib
import json
import sys
from unittest import mock

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])

wxMock = mock.Mock()
wxMock.ID_OK = 1
wxMock.Dialog.ShowModal.return_value = wxMock.ID_OK
sys.modules["wx"] = wxMock

import trelby.translations as translations

translations.trelby_translations_load()

import trelby.misc as misc

misc.init(doWX=False)


class FakeCheckBoxDlg:
    '''Sustituye al dialogo de opciones con los valores por defecto.

    El importador de Fountain pregunta al usuario si importa la portada, los
    titulos como accion, el marcado Markdown y las secciones. Sin este
    dialogo no habria forma de importar un Fountain de forma automatica; los
    valores por defecto son los que usa Trelby cuando se acepta el dialogo.
    '''

    def __init__(self, parent, title, cbil1, descr1, btns1, cbil2=None,
                 descr2=None, btns2=None):
        self.cbil1 = cbil1

    def ShowModal(self):
        return 1

    def Destroy(self):
        pass


misc.CheckBoxDlg = FakeCheckBoxDlg

import trelby.myimport as myimport
import trelby.translations as translations

translations.trelby_translations_load()

import trelby.screenplay as sp
import trelby.config as config
import trelby.characterreport as characterreport


class FakeCfgGl:
    honorSavedPos = False

    def __init__(self):
        self.cfg = config.Config()


cfgGl = FakeCfgGl()
out = {}
for path, fmt in zip(sys.argv[3::2], sys.argv[4::2]):
    if fmt == "celtx":
        lines = myimport.importCeltx(path, mock.Mock())
        pages = []
    elif fmt == "fdx":
        lines = myimport.importFDX(path, mock.Mock())
        pages = []
    else:
        import trelby.titles as titles_mod

        title_pages = titles_mod.Titles()
        title_pages.addDefaults()
        lines, pages = myimport.importFountain(path, mock.Mock(), title_pages.pages)

    raw_lines = [[int(l.lt), l.lb, l.text] for l in lines]
    elements = []
    if lines:
        screenplay = sp.Screenplay(cfgGl)
        screenplay.lines = lines
        screenplay.reformatAll()
        elements = [[int(t), txt] for t, txt in screenplay.getElementsAsList()]

    reloaded = []
    generated = path + ".generated.trelby"
    try:
        raw = open(generated, "rb").read().decode("utf-8-sig")
    except OSError:
        raw = None
    if raw:
        sp2, _msgs = sp.Screenplay.load(raw, cfgGl)
        sp2.reformatAll()
        reloaded = [[int(t), txt] for t, txt in sp2.getElementsAsList()]

    out[path] = {
        "lines": raw_lines,
        "pages": [[str(p) for p in page] for page in pages],
        "elements": elements,
        "reloaded": reloaded,
    }
print(json.dumps(out))
"""

REFERENCE_SCRIPT = """
import base64
import difflib
import json
import sys

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])

import trelby.translations as translations

translations.trelby_translations_load()

import trelby.screenplay as sp
import trelby.config as config
import trelby.characterreport as characterreport


class FakeCfgGl:
    honorSavedPos = False

    def __init__(self):
        self.cfg = config.Config()


cfgGl = FakeCfgGl()
out = {}
texts = {}
for path in sys.argv[3:]:
    raw = open(path, "rb").read().decode("utf-8-sig")
    screenplay, _msgs = sp.Screenplay.load(raw, cfgGl)
    elements = [[int(t), txt] for t, txt in screenplay.getElementsAsList()]
    screenplay.reformatAll()
    screenplay.paginate()
    exports = {
        "txt": screenplay.generateText(False),
        "html": screenplay.generateHtml(True),
        "fdx": base64.b64encode(screenplay.generateFDX()).decode("ascii"),
        "fountain": screenplay.generateFountain(),
    }
    texts[path] = screenplay.generateText(False)
    report = characterreport.CharacterReport(screenplay)
    out[path] = {
        "character_report": {
            "characters": [
                {
                    "name": ci.name,
                    "speeches": ci.speechCnt,
                    "dialogue_lines": ci.lineCnt,
                    "words": ci.wordCnt,
                    "scenes": dict(ci.scenes),
                }
                for ci in report.cinfo
            ],
            "total_speeches": report.totalSpeechCnt,
            "total_words": report.totalWordCnt,
        },
        "elements": elements,
        "pages": len(screenplay.pages) - 1,
        "words": sum(len(line.text.split()) for line in screenplay.lines),
        "exports": exports,
    }

if len(texts) >= 2:
    first = list(texts)[0]
    last = list(texts)[-1]
    out["__diff__"] = {
        "first": first,
        "last": last,
        "lines": list(
            difflib.unified_diff(
                texts[first].split("\\n"), texts[last].split("\\n"), lineterm=""
            )
        ),
    }
print(json.dumps(out))
"""


def trelby_reference(paths: list[Path], stub_dir: Path) -> dict | None:
    if not TRELPBY_SRC.is_dir() or not Path(TRELPBY_PYTHON).exists():
        if not bootstrap():
            print(
                "AVISO: no hay codigo de Trelby o interprete con lxml/reportlab; "
                "se omite la verificacion cruzada."
            )
            return None
    stub = stub_dir / "wx"
    stub.mkdir(parents=True, exist_ok=True)
    (stub / "__init__.py").write_text(WX_STUB, encoding="utf-8")
    proc = subprocess.run(
        [
            TRELPBY_PYTHON,
            "-c",
            REFERENCE_SCRIPT,
            str(stub.parent),
            str(TRELPBY_SRC),
            *[str(p) for p in paths],
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print("AVISO: el parser de Trelby fallo:")
        print(proc.stderr[-2000:])
        return None
    return json.loads(proc.stdout)


def trelby_import_reference(
    targets: list[tuple[Path, str]], stub_dir: Path
) -> dict | None:
    """Ejecuta los importadores reales de Trelby sobre los archivos dados."""
    if not TRELPBY_SRC.is_dir() or not Path(TRELPBY_PYTHON).exists():
        if not bootstrap():
            print(
                "AVISO: no hay codigo de Trelby o interprete con lxml/reportlab; "
                "se omite la verificacion cruzada de importacion."
            )
            return None
    stub = stub_dir / "wx"
    stub.mkdir(parents=True, exist_ok=True)
    (stub / "__init__.py").write_text(WX_STUB, encoding="utf-8")
    args = []
    for path, fmt in targets:
        args.extend([str(path), fmt])
    proc = subprocess.run(
        [
            TRELPBY_PYTHON,
            "-c",
            IMPORT_REFERENCE_SCRIPT,
            str(stub.parent),
            str(TRELPBY_SRC),
            *args,
        ],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        print("AVISO: el importador de Trelby fallo:")
        print(proc.stderr[-2000:])
        return None
    return json.loads(proc.stdout)


def write_verification(path: Path, source, stub_dir: Path) -> tuple[int, list[str]]:
    """Escribe con nuestro editor y comprueba que Trelby lee lo escrito.

    Aplica la plantilla de estructura a una copia del guion y pide al
    parser real de Trelby que lo lea: si el salto de acto o las notas se
    escribieran con un tipo que Trelby no entiende, aqui se detecta.
    """
    import shutil
    from pathlib import Path as _Path

    from scriptio import templates as templates_lib
    from trelby_format import TrelbyScript

    problems: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = _Path(tmp) / path.name
        shutil.copyfile(path, copy)
        try:
            script = TrelbyScript.load(copy)
            tpl = templates_lib.get_template("tres_actos")
            expected_headings = []
            for chapter in tpl.chapters:
                script.append_element(
                    len(script.elements) - 1, chapter.title, "act_break", True
                )
                for scene in chapter.scenes:
                    note_lines = []
                    if scene.goal:
                        note_lines.append(f"Objetivo: {scene.goal}")
                    if scene.conflict:
                        note_lines.append(f"Conflicto: {scene.conflict}")
                    if scene.outcome:
                        note_lines.append(f"Desenlace: {scene.outcome}")
                    script.insert_scene(
                        None, scene.title, "\n".join(note_lines), "note"
                    )
                    expected_headings.append(scene.title)
            copy.write_bytes(script.to_bytes())
        except Exception as exc:
            return 1, [
                f"{path.name}: la escritura fallo ({type(exc).__name__}: {exc})"
            ]

        ref = source([copy], stub_dir)
        if not ref or str(copy) not in ref:
            return 1, [f"{path.name}: Trelby no pudo releer el archivo editado"]
        expected = [
            (TYPE_BY_CODE[int(t)], txt) for t, txt in ref[str(copy)]["elements"]
        ]
        mine = [(e.type, e.rendered) for e in TrelbyScript.load(copy).elements]
        if len(expected) != len(mine):
            return 1, [
                f"{path.name}: Trelby leyo {len(expected)} elementos y el parser "
                f"propio {len(mine)}"
            ]
        for index, (theirs, ours) in enumerate(zip(expected, mine)):
            if theirs[0] != ours[0]:
                problems.append(
                    f"{path.name}: el elemento {index} es de tipo {ours[0]!r} y "
                    f"Trelby lo lee como {theirs[0]!r}"
                )
                break
            # Trelby pasa a mayusculas los encabezados de escena y los saltos
            # de acto; es el mismo ajuste que admite la comparacion de lectura.
            if theirs[1].strip().upper() != ours[1].strip().upper():
                problems.append(
                    f"{path.name}: el elemento {index} se leyo como {ours[1]!r} y "
                    f"Trelby como {theirs[1]!r}"
                )
                break
        scenes = [
            text for kind, text in expected if kind == "scene" and text.strip()
        ]
        for heading in expected_headings:
            if heading.upper() not in [text.upper() for text in scenes]:
                problems.append(
                    f"{path.name}: la escena de la plantilla {heading!r} no esta "
                    "en el guion que lee Trelby"
                )
                break
    return len(problems), problems


def check_imports(tmp_dir: Path) -> int:
    """Compara nuestros importadores con los de Trelby.

    Para cada guion de entrada se compara linea a linea (tipo, salto y texto)
    el resultado de la importacion, la portada en el caso de Fountain y los
    elementos que Trelby lee de vuelta en el .trelby que generamos.
    """
    from trelby_export import export_fdx, export_fountain
    from trelby_format import TrelbyScript
    from trelby_import import build_trelby, import_script, lines_to_elements

    failures = 0
    work = tmp_dir / "imports"
    work.mkdir(parents=True, exist_ok=True)
    targets: list[tuple[Path, str]] = []

    sample = TRELPBY_SRC / "trelby/sample.trelby"
    if sample.exists():
        script = TrelbyScript.load(sample)
        fountain = work / "sample.fountain"
        fountain.write_text(export_fountain(script), encoding="utf-8")
        fdx = work / "sample.fdx"
        fdx.write_bytes(export_fdx(script))
        targets.append((fountain, "fountain"))
        targets.append((fdx, "fdx"))

    celtx = TRELPBY_SRC / "tests/fixtures/test.celtx"
    if celtx.exists():
        copied = work / "test.celtx"
        copied.write_bytes(celtx.read_bytes())
        targets.append((copied, "celtx"))

    own_fountain = REPO / "mcp/trelby-mcp/tests/fixtures/import.fountain"
    own_fdx = REPO / "mcp/trelby-mcp/tests/fixtures/import.fdx"
    # Fountain con secciones y sinopsis: sin este archivo el crosscheck no
    # comparaba esas lineas y la divergencia (descartarlas en vez de
    # guardarlas como notas) paso inadvertida.
    own_sections = REPO / "mcp/trelby-mcp/tests/fixtures/import_sections.fountain"
    if own_fountain.exists():
        copied = work / "import.fountain"
        copied.write_bytes(own_fountain.read_bytes())
        targets.append((copied, "fountain"))
    if own_sections.exists():
        copied = work / "import_sections.fountain"
        copied.write_bytes(own_sections.read_bytes())
        targets.append((copied, "fountain"))
    if own_fdx.exists():
        copied = work / "import.fdx"
        copied.write_bytes(own_fdx.read_bytes())
        targets.append((copied, "fdx"))

    if not targets:
        print("AVISO: no hay guiones de entrada para comparar la importacion.")
        return 0

    for path, fmt in targets:
        lines, pages = import_script(path, fmt)
        elements = lines_to_elements(lines)
        generated = Path(str(path) + ".generated.trelby")
        generated.write_bytes(build_trelby(elements, pages))

    ref = trelby_import_reference(targets, tmp_dir)
    if ref is None:
        print("ERR: no se pudo ejecutar la importacion de referencia de Trelby.")
        return 1

    for path, fmt in targets:
        key = str(path)
        if key not in ref:
            print(f"ERR {path.name}: Trelby no pudo importar el archivo")
            failures += 1
            continue
        lines, pages = import_script(path, fmt)
        ours = [(line.lt_name, line.lb, line.text) for line in lines]
        theirs = [
            (TYPE_BY_CODE[int(t)], LB_BY_CODE[int(lb)], txt)
            for t, lb, txt in ref[key]["lines"]
        ]
        if ours != theirs:
            index = next(
                i for i in range(max(len(ours), len(theirs)))
                if i >= len(ours) or i >= len(theirs) or ours[i] != theirs[i]
            )
            print(
                f"ERR {path.name}: la importacion difiere en la linea {index}: "
                f"trelby={theirs[index] if index < len(theirs) else None!r} "
                f"nuestro={ours[index] if index < len(ours) else None!r}"
            )
            failures += 1
            continue
        if fmt == "fountain":
            ours_pages = [
                [item.to_line().replace("#Title-String ", "") for item in pages]
            ]
            if ours_pages != ref[key]["pages"]:
                print(
                    f"ERR {path.name}: la portada importada difiere de Trelby: "
                    f"{ours_pages} != {ref[key]['pages']}"
                )
                failures += 1
                continue
        reloaded = [
            (TYPE_BY_CODE[int(t)], txt) for t, txt in ref[key]["reloaded"]
        ]
        imported = [
            (TYPE_BY_CODE[int(t)], txt) for t, txt in ref[key]["elements"]
        ]
        if reloaded != imported:
            print(
                f"ERR {path.name}: Trelby lee {len(reloaded)} elementos de nuestro "
                f".trelby y {len(imported)} de su propia importacion"
            )
            failures += 1
            continue
        print(
            f"OK  {path.name}: importacion {fmt} coincide con Trelby "
            f"({len(ours)} lineas"
            + (f", {len(pages)} titulos de portada" if fmt == "fountain" else "")
            + f"); Trelby relee {len(reloaded)} elementos de nuestro .trelby"
        )
    return failures


def main() -> int:
    from trelby_export import export_fdx, export_fountain, export_html, export_text
    from trelby_format import TrelbyScript

    args = sys.argv[1:]
    strict = "--strict" in args
    if strict:
        args.remove("--strict")
    targets = [Path(a) for a in args] or [
        p for p in DEFAULT_TARGETS if p.exists()
    ]
    if not targets:
        print("No hay archivos .trelby que comparar.")
        return 0 if not strict else 2

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        ref = trelby_reference(targets, Path(tmp))
        if ref is None:
            if strict:
                print(
                    "ERR: no se pudo ejecutar la verificacion cruzada contra "
                    "Trelby (referencia no disponible)."
                )
                return 2
            return 0
        for path in targets:
            key = str(path)
            if key not in ref:
                print(f"ERR {path.name}: Trelby no pudo leer el archivo")
                failures += 1
                continue
            expected = [
                (TYPE_BY_CODE[int(t)], txt) for t, txt in ref[key]["elements"]
            ]
            script = TrelbyScript.load(path)
            mine = [(e.type, e.rendered) for e in script.elements]
            if len(expected) != len(mine):
                print(
                    f"ERR {path.name}: {len(expected)} elementos en Trelby, "
                    f"{len(mine)} en el parser propio"
                )
                failures += 1
                continue
            bad = [
                (i, a, b)
                for i, (a, b) in enumerate(zip(expected, mine))
                if a != b and not (a[0] == b[0] and a[1].upper() == b[1].upper())
            ]
            if bad:
                i, a, b = bad[0]
                print(f"ERR {path.name}: elemento {i} difiere: {a!r} != {b!r}")
                failures += 1
                continue
            stats = script.stats()
            real_pages = ref[key]["pages"]
            real_words = ref[key]["words"]
            pages = stats["pages_estimate"]
            if abs(pages - real_pages) > 1:
                print(
                    f"ERR {path.name}: paginas estimadas {pages}, "
                    f"Trelby pagina {real_pages}"
                )
                failures += 1
                continue
            if stats["words"] != real_words:
                print(
                    f"ERR {path.name}: {stats['words']} palabras contadas por "
                    f"nosotros, {real_words} por Trelby"
                )
                failures += 1
                continue
            ours = {
                "txt": export_text(script),
                "html": export_html(script),
                "fdx": export_fdx(script).decode("utf-8"),
                "fountain": export_fountain(script),
            }
            theirs = ref[key]["exports"]
            bad_exports = []
            for fmt, text in ours.items():
                expected_text = theirs[fmt]
                if fmt == "fdx":
                    expected_text = base64.b64decode(expected_text).decode("utf-8")
                if expected_text != text:
                    bad_exports.append(fmt)
            if bad_exports:
                print(
                    f"ERR {path.name}: la exportacion no coincide con Trelby: "
                    + ", ".join(bad_exports)
                )
                failures += 1
                continue
            diff_note = ""
            if "__diff__" in ref:
                from trelby_compare import unified_diff

                first = TrelbyScript.load(ref["__diff__"]["first"])
                last = TrelbyScript.load(ref["__diff__"]["last"])
                if unified_diff(first, last) != ref["__diff__"]["lines"]:
                    print(
                        "ERR: el diff unificado entre guiones no coincide con "
                        "el que genera Trelby"
                    )
                    failures += 1
                    continue
                diff_note = "; el diff unificado coincide con Trelby"
            report = script.character_report()
            expected_report = ref[key].get("character_report")
            if expected_report:
                ours_by_name = {item["name"]: item for item in report["characters"]}
                theirs_by_name = {
                    item["name"]: item for item in expected_report["characters"]
                }
                mismatch = []
                for name, item in ours_by_name.items():
                    other = theirs_by_name.get(name)
                    if other is None:
                        mismatch.append(f"{name} no aparece en el informe de Trelby")
                        continue
                    for field in ("speeches", "dialogue_lines", "words"):
                        if item[field] != other[field]:
                            mismatch.append(
                                f"{name}.{field}: {item[field]} != {other[field]}"
                            )
                    scenes = {entry["name"]: entry["lines"] for entry in item["scenes"]}
                    if scenes != other["scenes"]:
                        mismatch.append(f"{name}.scenes: {scenes} != {other['scenes']}")
                if ours_by_name.keys() != theirs_by_name.keys():
                    mismatch.append("los conjuntos de personajes no coinciden")
                if mismatch:
                    print(
                        f"ERR {path.name}: el reparto por personaje no coincide "
                        f"con Trelby: {mismatch[0]}"
                    )
                    failures += 1
                    continue
                diff_note += (
                    f"; el reparto por {len(ours_by_name)} personajes coincide "
                    "con el Character report de Trelby"
                )
            print(
                f"OK  {path.name}: {len(mine)} elementos coinciden con Trelby"
                + (" (solo difiere el AllCaps de escenas)" if any(
                    a != b for a, b in zip(expected, mine)) else "")
                + f"; palabras {stats['words']} coinciden, paginas estimadas "
                f"{pages} frente a {real_pages} de Trelby"
                + "; exportaciones txt, html, fdx y fountain identicas"
                + diff_note
            )
        for path in targets:
            count, problems = write_verification(path, trelby_reference, Path(tmp))
            if count:
                for problem in problems:
                    print(f"ERR {problem}")
                failures += count
            else:
                print(
                    f"OK  {path.name}: la plantilla escrita (saltos de acto, "
                    "escenas y notas) se relee bien con Trelby"
                )
        failures += check_imports(Path(tmp))
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
