"""Tests de la capa de seguridad compartida (mcp/scriptio/safety.py)."""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from scriptio import safety  # noqa: E402


class ResolveScriptTests(unittest.TestCase):
    def test_rejects_missing_file(self):
        with self.assertRaises(safety.ScriptSafetyError):
            safety.resolve_script("/no/existe.yw7", (".yw7",))

    def test_rejects_wrong_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "guion.txt"
            bad.write_text("x", encoding="utf-8")
            with self.assertRaises(safety.ScriptSafetyError):
                safety.resolve_script(str(bad), (".yw7",))

    def test_accepts_expected_extension(self):
        with tempfile.TemporaryDirectory() as tmp:
            good = Path(tmp) / "guion.yw7"
            good.write_text("x", encoding="utf-8")
            self.assertEqual(safety.resolve_script(str(good), (".yw7",)), good.resolve())


class BackupTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.backup_root = self.tmp / "respaldos"
        self._old_root = safety.BACKUP_ROOT
        safety.BACKUP_ROOT = self.backup_root

    def tearDown(self):
        safety.BACKUP_ROOT = self._old_root
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_backup_copies_original_content(self):
        source = self.tmp / "guion.yw7"
        source.write_bytes(b"contenido original")
        backup = safety.make_backup(source)
        self.assertTrue(backup.exists())
        self.assertEqual(backup.read_bytes(), b"contenido original")
        self.assertEqual(backup.parent, self.backup_root)
        self.assertTrue(backup.name.startswith("guion."))
        self.assertTrue(backup.name.endswith(".yw7"))

    def test_backup_name_has_timestamp(self):
        source = self.tmp / "guion.yw7"
        source.write_bytes(b"x")
        backup = safety.make_backup(source)
        stamp = backup.name[len("guion.") : -len(".yw7")]
        self.assertRegex(stamp, r"^\d{8}-\d{6}(-\d+)?$")

    def test_backup_collision_adds_counter(self):
        source = self.tmp / "guion.yw7"
        source.write_bytes(b"x")
        first = safety.make_backup(source)
        second = safety.make_backup(source)
        self.assertNotEqual(first, second)
        self.assertTrue(second.exists())


class AtomicWriteTests(unittest.TestCase):
    def test_write_replaces_content_and_leaves_no_temp(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "guion.yw7"
            target.write_bytes(b"viejo")
            safety.atomic_write_bytes(target, b"nuevo")
            self.assertEqual(target.read_bytes(), b"nuevo")
            leftovers = [p.name for p in Path(tmp).iterdir() if p.name != "guion.yw7"]
            self.assertEqual(leftovers, [])


class PreconditionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "guion.yw7"
        self.path.write_bytes(b"x")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fresh_file_is_rejected(self):
        pre = safety.check_edit_preconditions(self.path, ())
        self.assertFalse(pre.ok)
        self.assertTrue(any("modifico" in p for p in pre.problems))

    def test_old_file_is_accepted(self):
        old = self.tmp / "viejo.yw7"
        old.write_bytes(b"x")
        os.utime(old, (0, 0))
        pre = safety.check_edit_preconditions(old, ())
        self.assertTrue(pre.ok, pre.problems)

    def test_lock_file_is_detected(self):
        lock = self.tmp / ".guion.yw7.lock"
        lock.write_text("", encoding="utf-8")
        os.utime(self.path, (0, 0))
        pre = safety.check_edit_preconditions(self.path, ())
        self.assertFalse(pre.ok)
        self.assertTrue(any("bloqueo" in p for p in pre.problems))

    def test_running_app_is_detected(self):
        os.utime(self.path, (0, 0))
        # El nombre del proceso en marcha se lee de /proc/<pid>/comm, que en
        # Linux esta truncado a 15 caracteres. Se usa el comm real del propio
        # proceso de test para no depender de como se llame el interprete
        # (python3, python, python3.12...). El matching es por subcadena, asi
        # que un comm truncado sigue encontrandose.
        own_comm = Path("/proc/self/comm").read_text(encoding="utf-8").strip()
        pre = safety.check_edit_preconditions(self.path, (own_comm,))
        self.assertFalse(pre.ok)
        self.assertTrue(any("en marcha" in p for p in pre.problems))

    def test_open_handle_is_detected(self):
        os.utime(self.path, (0, 0))
        with open(self.path, "rb") as handle:
            pre = safety.check_edit_preconditions(self.path, ())
            self.assertFalse(pre.ok)
            self.assertTrue(any("abierto" in p for p in pre.problems))
            self.assertTrue(pre.open_handles)
            del handle


if __name__ == "__main__":
    unittest.main(verbosity=2)
