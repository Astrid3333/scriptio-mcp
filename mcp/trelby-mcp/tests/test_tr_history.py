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

import importlib.util  # noqa: E402

from scriptio import safety  # noqa: E402

MODULE_NAME = "trelby_server_under_test"


def _load_server():
    """Carga el servidor de este directorio con un nombre propio.

    Las dos suites (ywriter y trelby) tienen un modulo `server.py`: si ambas
    lo importaran por su nombre, la segunda recibiria el primero de la cache
    de Python y los tests comprobarian el servidor equivocado.
    """
    path = HERE.parent / "server.py"
    spec = importlib.util.spec_from_file_location(MODULE_NAME, path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[MODULE_NAME] = module
    spec.loader.exec_module(module)
    return module


server = _load_server()

FIXTURE = HERE / "fixtures" / "minimal.trelby"


class HistoryEndToEndTests(unittest.TestCase):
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

    def test_update_element_records_the_change(self):
        result = server.tr_update_element(
            str(self.path), 3, ["Texto completamente distinto."], author="ana"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(result["history"]["author"], "ana")
        self.assertEqual(result["history"]["action"], "tr_update_element")
        entries = server.history.read_entries(self.path)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["author"], "ana")
        self.assertEqual(entries[0]["action"], "tr_update_element")
        self.assertTrue(Path(entries[0]["backup"]).exists())
        self.assertGreater(entries[0]["added_lines"] + entries[0]["removed_lines"], 0)

    def test_history_tool_returns_the_entries(self):
        server.tr_update_element(str(self.path), 3, ["Otro texto."], author="bea")
        entries = server.tr_history(str(self.path))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["author"], "bea")

    def test_history_is_empty_before_any_write(self):
        self.assertEqual(server.tr_history(str(self.path)), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
