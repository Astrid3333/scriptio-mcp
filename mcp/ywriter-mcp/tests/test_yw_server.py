"""Tests del servidor MCP de yWriter: orden de escenas y filtros de estado.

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

FIXTURE = HERE / "fixtures" / "minimal.yw7"


def _load_server():
    name = "ywriter_server_under_test"
    if name in sys.modules:
        return sys.modules[name]
    spec = importlib.util.spec_from_file_location(name, HERE.parent / "server.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


server = _load_server()


class ListScenesTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = str(self.root / "minimal.yw7")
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

    def test_default_order_is_the_manuscript_order(self):
        scenes = server.yw_list_scenes(self.path)
        self.assertEqual([s["id"] for s in scenes], ["1", "2"])
        self.assertEqual(scenes[0]["chapter_id"], "1")

    def test_file_order_can_be_asked_for(self):
        scenes = server.yw_list_scenes(self.path, order="file")
        self.assertEqual([s["id"] for s in scenes], ["1", "2"])

    def test_filter_by_status_name(self):
        server.yw_update_scene(self.path, "1", status="done", author="test")
        scenes = server.yw_list_scenes(self.path, status="Done")
        self.assertEqual([s["id"] for s in scenes], ["1"])

    def test_filter_by_status_number(self):
        server.yw_update_scene(self.path, "1", status="done", author="test")
        scenes = server.yw_list_scenes(self.path, status="5")
        self.assertEqual([s["id"] for s in scenes], ["1"])

    def test_filter_by_chapter(self):
        scenes = server.yw_list_scenes(self.path, chapter_id="1")
        self.assertEqual([s["id"] for s in scenes], ["1", "2"])


class TemplateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.path = str(self.root / "minimal.yw7")
        shutil.copy2(FIXTURE, self.path)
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

    def test_list_templates(self):
        names = [t["name"] for t in server.yw_list_templates()]
        self.assertIn("tres_actos", names)
        self.assertIn("beat_sheet", names)

    def test_apply_template_creates_chapters_and_scenes(self):
        result = server.yw_apply_template(self.path, "tres_actos", author="test")
        self.assertEqual(result["chapter_count"], 3)
        self.assertEqual(result["scene_count"], 9)
        self.assertEqual(len(result["chapters"]), 3)

    def test_applied_scenes_keep_their_narrative_metadata(self):
        server.yw_apply_template(self.path, "tres_actos", author="test")
        scenes = server.yw_list_scenes(self.path)
        titled = [s for s in scenes if s["title"].startswith("1.1")]
        self.assertEqual(len(titled), 1)
        metadata = server.yw_get_scene_metadata(self.path, titled[0]["id"])
        self.assertTrue(metadata["goal"])
        self.assertTrue(metadata["conflict"])
        self.assertTrue(metadata["outcome"])

    def test_applied_scenes_are_in_the_new_chapter(self):
        result = server.yw_apply_template(self.path, "tres_actos", author="test")
        chapter_id = result["chapters"][0]
        scenes = server.yw_list_scenes(self.path, chapter_id=chapter_id)
        self.assertEqual(len(scenes), 3)
        self.assertEqual([s["title"] for s in scenes][0], "1.1 Situacion inicial")

    def test_applying_a_template_keeps_the_previous_scenes(self):
        before = len(server.yw_list_scenes(self.path))
        server.yw_apply_template(self.path, "historia_corta", author="test")
        after = len(server.yw_list_scenes(self.path))
        self.assertEqual(after, before + 5)

    def test_unknown_template_is_rejected(self):
        with self.assertRaises(Exception):
            server.yw_apply_template(self.path, "inventada", author="test")


if __name__ == "__main__":
    unittest.main(verbosity=2)
