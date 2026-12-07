"""Test de extremo a extremo: una escritura deja entrada en el historial.

Comprueba el camino completo (tool MCP -> _commit -> historial) sobre una
copia temporal del fixture, con el historial y los respaldos redirigidos a
un directorio temporal.
"""
from __future__ import annotations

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

import server  # noqa: E402

FIXTURE = HERE / "fixtures" / "minimal.yw7"
MODULE_NAME = "ywriter_server_under_test"


class HistoryEndToEndTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = self.root / "minimal.yw7"
        shutil.copy2(FIXTURE, self.path)
        # La ventana de "modificado hace poco" rechazaria un archivo recien copiado.
        old = time.time() - 600
        os.utime(self.path, (old, old))
        self._old_history = server.history.HISTORY_ROOT
        self._old_backup = server.safety.BACKUP_ROOT
        server.history.HISTORY_ROOT = self.root / "historial"
        server.safety.BACKUP_ROOT = self.root / "respaldos"

    def tearDown(self):
        server.history.HISTORY_ROOT = self._old_history
        server.safety.BACKUP_ROOT = self._old_backup
        self.tmp.cleanup()

    def test_update_scene_records_the_change(self):
        result = server.yw_update_scene(
            str(self.path), "1", title="Titulo nuevo", author="ana"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["history"]["author"], "ana")
        self.assertEqual(result["history"]["action"], "yw_update_scene")
        entries = server.history.read_entries(self.path)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["author"], "ana")
        self.assertEqual(entries[0]["action"], "yw_update_scene")
        self.assertTrue(entries[0]["backup"])
        self.assertTrue(Path(entries[0]["backup"]).exists())
        self.assertGreater(entries[0]["added_lines"] + entries[0]["removed_lines"], 0)

    def test_history_tool_returns_the_entries(self):
        server.yw_update_scene(str(self.path), "1", title="Otro titulo", author="bea")
        entries = server.yw_history(str(self.path))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["author"], "bea")

    def test_history_is_empty_before_any_write(self):
        self.assertEqual(server.yw_history(str(self.path)), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
