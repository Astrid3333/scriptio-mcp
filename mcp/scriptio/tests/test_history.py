"""Tests del historial de cambios (mcp/scriptio/history.py)."""
from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from scriptio import history  # noqa: E402


class HistoryTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.script = self.root / "guion.yw7"
        self.script.write_bytes(b"linea 1\nlinea 2\n")
        self._old_root = history.HISTORY_ROOT
        history.HISTORY_ROOT = self.root / "historial"

    def tearDown(self):
        history.HISTORY_ROOT = self._old_root
        self.tmp.cleanup()

    def test_append_entry_writes_a_jsonl_file(self):
        entry = history.append_entry(
            self.script, action="yw_update_scene", author="ana"
        )
        dest = history.history_file(self.script)
        self.assertTrue(dest.exists())
        lines = dest.read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0]), entry)

    def test_entry_records_author_action_and_line_changes(self):
        before = b"linea 1\nlinea 2\n"
        after = b"linea 1\nlinea 2 cambiada\nlinea 3\n"
        entry = history.append_entry(
            self.script,
            action="yw_update_scene",
            author="ana",
            before=before,
            after=after,
        )
        self.assertEqual(entry["author"], "ana")
        self.assertEqual(entry["action"], "yw_update_scene")
        self.assertEqual(entry["added_lines"], 2)
        self.assertEqual(entry["removed_lines"], 1)
        self.assertNotEqual(entry["before_sha256"], entry["after_sha256"])
        self.assertEqual(entry["bytes_before"], len(before))
        self.assertEqual(entry["bytes_after"], len(after))

    def test_entry_has_a_timestamp_in_utc(self):
        entry = history.append_entry(self.script, action="x")
        self.assertTrue(entry["ts"].endswith("+00:00"))

    def test_read_entries_returns_the_newest_first(self):
        history.append_entry(self.script, action="primera")
        history.append_entry(self.script, action="segunda")
        entries = history.read_entries(self.script)
        self.assertEqual([e["action"] for e in entries], ["segunda", "primera"])

    def test_read_entries_respects_the_limit(self):
        for i in range(5):
            history.append_entry(self.script, action=f"accion{i}")
        self.assertEqual(len(history.read_entries(self.script, limit=2)), 2)

    def test_read_entries_of_an_unknown_script_is_empty(self):
        self.assertEqual(history.read_entries(self.root / "otro.yw7"), [])

    def test_history_file_depends_on_the_full_path(self):
        other = self.root / "sub" / "guion.yw7"
        other.parent.mkdir()
        other.write_bytes(b"x")
        self.assertNotEqual(
            history.history_file(self.script), history.history_file(other)
        )

    def test_author_falls_back_to_the_environment(self):
        old = os.environ.get("GUIONES_AUTHOR")
        os.environ["GUIONES_AUTHOR"] = "equipo"
        try:
            self.assertEqual(history.detect_author(), "equipo")
        finally:
            if old is None:
                del os.environ["GUIONES_AUTHOR"]
            else:
                os.environ["GUIONES_AUTHOR"] = old

    def test_explicit_author_wins(self):
        self.assertEqual(history.detect_author(explicit="ana"), "ana")

    def test_author_without_context_is_unknown(self):
        self.assertEqual(history.detect_author(), "desconocido")


if __name__ == "__main__":
    unittest.main(verbosity=2)
