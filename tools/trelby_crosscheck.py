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

REFERENCE_SCRIPT = """
import base64
import json
import sys

sys.path.insert(0, sys.argv[1])
sys.path.insert(0, sys.argv[2])

import trelby.screenplay as sp
import trelby.config as config


class FakeCfgGl:
    honorSavedPos = False

    def __init__(self):
        self.cfg = config.Config()


cfgGl = FakeCfgGl()
out = {}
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
    out[path] = {
        "elements": elements,
        "pages": len(screenplay.pages) - 1,
        "words": sum(len(line.text.split()) for line in screenplay.lines),
        "exports": exports,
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
            print(
                f"OK  {path.name}: {len(mine)} elementos coinciden con Trelby"
                + (" (solo difiere el AllCaps de escenas)" if any(
                    a != b for a, b in zip(expected, mine)) else "")
                + f"; palabras {stats['words']} coinciden, paginas estimadas "
                f"{pages} frente a {real_pages} de Trelby"
                + "; exportaciones txt, html, fdx y fountain identicas"
            )
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
