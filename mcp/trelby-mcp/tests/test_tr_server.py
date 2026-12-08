"""Tests del servidor MCP de Trelby para la aplicacion de plantillas.

El servidor se carga con un nombre de modulo propio para que no choque con
el `server.py` de otro MCP importado en la misma sesion de pytest.
"""
from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))

from scriptio import safety  # noqa: E402
from trelby_format import TrelbyScript  # noqa: E402

MODULE_NAME = "trelby_server_under_test"


def _load_server():
    name = MODULE_NAME
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


server = _load_server()

FIXTURE = HERE / "fixtures" / "minimal.trelby"


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "minimal.trelby"
        shutil.copy2(FIXTURE, self.path)
        old = time.time() - 600
        os.utime(self.path, (old, old))
        self._old_history = server.history.HISTORY_ROOT
        self._old_backup = safety.BACKUP_ROOT
        server.history.HISTORY_ROOT = self.root / "historial"
        safety.BACKUP_ROOT = self.root / "respaldos"

    def tearDown(self):
        server.history.HISTORY_ROOT = self._old_history
        safety.BACKUP_ROOT = self._old_backup
        self.tmp.cleanup()

    def _script(self) -> TrelbyScript:
        return TrelbyScript.load(self.path)

    def test_list_templates(self):
        names = [t["name"] for t in server.tr_list_templates()]
        self.assertIn("tres_actos", names)
        self.assertIn("beat_sheet", names)

    def test_apply_template_inserts_acts_and_scenes(self):
        result = server.tr_apply_template(str(self.path), "tres_actos", author="test")
        self.assertEqual(result["scene_count"], 9)
        self.assertEqual(len(result["act_breaks"]), 3)
        script = self._script()
        acts = [e for e in script.elements if e.type == "act_break"]
        self.assertEqual(len(acts), 3)
        self.assertEqual(acts[0].text, "Acto I - Plantamiento")

    def test_notes_carry_the_beat_metadata(self):
        server.tr_apply_template(str(self.path), "historia_corta", author="test")
        notes = [e for e in self._script().elements if e.type == "note"]
        self.assertEqual(len(notes), 5)
        self.assertTrue(notes[0].text.startswith("Objetivo:"))
        self.assertIn("Conflicto:", notes[0].text)
        self.assertIn("Desenlace:", notes[0].text)

    def test_apply_template_keeps_the_previous_scenes(self):
        before = len(self._script().list_scenes())
        server.tr_apply_template(str(self.path), "historia_corta", author="test")
        after = len(self._script().list_scenes())
        self.assertEqual(after, before + 5)

    def test_written_file_is_still_a_trelby_file(self):
        server.tr_apply_template(str(self.path), "tres_actos", author="test")
        raw = self.path.read_bytes()
        self.assertTrue(raw.startswith(b"\xef\xbb\xbf"))
        self.assertIn(b"#Version 3", raw)

    def test_unknown_template_is_rejected(self):
        with self.assertRaises(Exception):
            server.tr_apply_template(str(self.path), "inventada", author="test")

class PreconditionTests(unittest.TestCase):
    """La escritura se rechaza si el guion se acaba de tocar.

    Antes el servidor comprobaba las precondiciones pero ignoraba el
    resultado, de modo que escribia igual sobre un guion que la aplicacion
    podia tener abierto. Ahora la comprobacion se comparte con el resto de
    las herramientas (`scriptio.commit`).
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "minimal.trelby"
        shutil.copy2(FIXTURE, self.path)
        self._old_history = server.history.HISTORY_ROOT
        self._old_backup = safety.BACKUP_ROOT
        server.history.HISTORY_ROOT = self.root / "historial"
        safety.BACKUP_ROOT = self.root / "respaldos"

    def tearDown(self):
        server.history.HISTORY_ROOT = self._old_history
        safety.BACKUP_ROOT = self._old_backup
        self.tmp.cleanup()

    def test_write_is_refused_when_the_file_was_touched_just_now(self):
        now = time.time()
        os.utime(self.path, (now, now))
        before = self.path.read_bytes()
        with self.assertRaises(safety.ScriptSafetyError):
            server.tr_apply_template(str(self.path), "historia_corta", author="test")
        self.assertEqual(self.path.read_bytes(), before)

    def test_write_is_refused_when_the_file_has_an_open_handle(self):
        old = time.time() - 600
        os.utime(self.path, (old, old))
        before = self.path.read_bytes()
        with open(self.path, "rb"):
            with self.assertRaises(safety.ScriptSafetyError):
                server.tr_apply_template(
                    str(self.path), "historia_corta", author="test"
                )
        self.assertEqual(self.path.read_bytes(), before)


if __name__ == "__main__":
    unittest.main(verbosity=2)
