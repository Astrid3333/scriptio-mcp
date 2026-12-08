"""Tests del ciclo de escritura compartida (`scriptio.commit`).

Es el camino que usan los dos servidores MCP y la interfaz web, asi que
aqui se comprueba el ciclo entero: precondiciones, respaldo fechado,
escritura atomica y entrada de historial.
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
sys.path.insert(0, str(HERE.parent.parent))

from scriptio import history, safety  # noqa: E402
from scriptio.commit import CommitError, commit_bytes  # noqa: E402


class CommitTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="scriptio-commit-"))
        self.path = self.tmp / "guion.txt"
        self.path.write_bytes(b"contenido original\n")
        old = time.time() - 600
        os.utime(self.path, (old, old))
        self._old_backup = safety.BACKUP_ROOT
        self._old_history = history.HISTORY_ROOT
        safety.BACKUP_ROOT = self.tmp / "respaldos"
        history.HISTORY_ROOT = self.tmp / "historial"

    def tearDown(self):
        safety.BACKUP_ROOT = self._old_backup
        history.HISTORY_ROOT = self._old_history
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_write_creates_backup_and_history_entry(self):
        result = commit_bytes(
            self.path, b"contenido nuevo\n", "prueba", author="tester"
        )
        self.assertTrue(result["ok"])
        self.assertEqual(self.path.read_bytes(), b"contenido nuevo\n")
        backup = Path(result["backup"])
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_bytes(), b"contenido original\n")
        entries = history.read_entries(self.path)
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["action"], "prueba")
        self.assertEqual(entries[0]["author"], "tester")
        self.assertEqual(entries[0]["added_lines"], 1)
        self.assertEqual(entries[0]["removed_lines"], 1)

    def test_recently_modified_file_is_refused(self):
        now = time.time()
        os.utime(self.path, (now, now))
        with self.assertRaises(CommitError):
            commit_bytes(self.path, b"nuevo\n", "prueba")
        self.assertEqual(self.path.read_bytes(), b"contenido original\n")

    def test_open_handle_blocks_the_write(self):
        old = time.time() - 600
        os.utime(self.path, (old, old))
        with open(self.path, "rb"):
            with self.assertRaises(CommitError):
                commit_bytes(self.path, b"nuevo\n", "prueba")
        self.assertEqual(self.path.read_bytes(), b"contenido original\n")

    def test_lockfile_blocks_the_write(self):
        old = time.time() - 600
        os.utime(self.path, (old, old))
        lock = self.path.with_name(f".{self.path.name}.lock")
        lock.write_text("x", encoding="utf-8")
        with self.assertRaises(CommitError):
            commit_bytes(self.path, b"nuevo\n", "prueba")
        self.assertEqual(self.path.read_bytes(), b"contenido original\n")


if __name__ == "__main__":
    unittest.main()
