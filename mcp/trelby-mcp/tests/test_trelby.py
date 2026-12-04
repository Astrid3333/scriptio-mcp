"""Tests del parser/escritor de Trelby.

Las pruebas usan siempre el fixture incluido en el repositorio
(``tests/fixtures/minimal.trelby``). Si esta disponible el archivo
``sample.trelby`` del proyecto Trelby, se comprueba tambien el round-trip
sobre el.
"""
from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from trelby_format import TrelbyError, TrelbyScript  # noqa: E402

FIXTURE = HERE / "fixtures" / "minimal.trelby"
EXTERNAL = Path(
    os.environ.get(
        "TRELPBY_SAMPLE",
        str(Path.home() / ".cache/scriptio-crosscheck/trelby/trelby/sample.trelby"),
    )
)


class RoundTripTests(unittest.TestCase):
    def test_fixture_round_trip_is_byte_identical(self):
        raw = FIXTURE.read_bytes()
        script = TrelbyScript.load(FIXTURE)
        self.assertEqual(script.to_bytes(), raw)

    def test_external_round_trip_is_byte_identical(self):
        if not EXTERNAL.exists():
            self.skipTest("No hay sample.trelby disponible")
        raw = EXTERNAL.read_bytes()
        script = TrelbyScript.load(EXTERNAL)
        self.assertEqual(script.to_bytes(), raw)

    def test_parses_scenes_and_characters(self):
        script = TrelbyScript.load(FIXTURE)
        scenes = script.list_scenes()
        self.assertEqual(len(scenes), 1)
        self.assertEqual(scenes[0]["heading"], "INT. HABITACION - DIA")
        characters = script.list_characters()
        self.assertEqual([c["name"] for c in characters], ["ANA"])

    def test_rejects_non_trelby_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "bad.trelby"
            bad.write_text("no soy un guion\n", encoding="utf-8")
            with self.assertRaises(TrelbyError):
                TrelbyScript.load(bad)

    def test_rejects_mixed_types_in_one_element(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "mixed.trelby"
            bad.write_bytes(
                "﻿#Version 3\n#Start-Script \n>.ACCION\n._PERSONAJE\n".encode("utf-8")
            )
            with self.assertRaises(TrelbyError):
                TrelbyScript.load(bad)

    def test_rejects_unterminated_last_line(self):
        with tempfile.TemporaryDirectory() as tmp:
            bad = Path(tmp) / "unterminated.trelby"
            bad.write_bytes(
                "﻿#Version 3\n#Start-Script \n..ACCION\n>SIN TERMINAR\n".encode("utf-8")
            )
            with self.assertRaises(TrelbyError):
                TrelbyScript.load(bad)

    def test_config_sections_are_parsed(self):
        config = TrelbyScript.load(FIXTURE).config()
        self.assertIn("Auto-Completion", config)
        self.assertIn("values", config["Auto-Completion"])


class EditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.path = self.tmp / "copy.trelby"
        shutil.copy(FIXTURE, self.path)
        self.script = TrelbyScript.load(self.path)

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _write_and_reload(self) -> TrelbyScript:
        self.path.write_bytes(self.script.to_bytes())
        return TrelbyScript.load(self.path)

    def test_set_scene_heading_persists(self):
        scene = self.script.list_scenes()[0]
        self.script.set_scene_heading(scene["scene_number"], "INT. LABORATORIO - NOCHE")
        reloaded = self._write_and_reload()
        self.assertEqual(reloaded.list_scenes()[0]["heading"], "INT. LABORATORIO - NOCHE")

    def test_append_element_adds_typed_line(self):
        before = len(self.script.elements)
        self.script.append_element(0, "UNA ACCION NUEVA", "action")
        self.assertEqual(len(self.script.elements), before + 1)
        self.assertEqual(self.script.elements[1].type, "action")
        self.assertEqual(self.script.elements[1].text, "UNA ACCION NUEVA")

    def test_append_element_splits_multiline_text(self):
        self.script.append_element(0, "PRIMERA\nSEGUNDA", "action")
        element = self.script.elements[1]
        self.assertEqual([line.lb for line in element.lines], [">", "."])
        self.assertEqual(element.text, "PRIMERA\nSEGUNDA")

    def test_update_element_keeps_type_and_ends_with_last_break(self):
        scene = self.script.list_scenes()[0]
        element = self.script.read_element(scene["element_index"])
        self.script.update_element(element.index, ["PRIMERA LINEA", "SEGUNDA LINEA"])
        self.assertEqual(element.type, "scene")
        self.assertEqual([line.lb for line in element.lines], [">", "."])
        self.assertEqual(element.text, "PRIMERA LINEA\nSEGUNDA LINEA")

    def test_insert_scene_at_end(self):
        before = len(self.script.list_scenes())
        self.script.insert_scene(None, "INT. COCHE - DIA", "Conduce.", "action")
        after = len(self.script.list_scenes())
        self.assertEqual(after, before + 1)

    def test_insert_scene_keeps_element_types_separate(self):
        result = self.script.insert_scene(None, "INT. COCHE - DIA", "Conduce.", "action")
        scene_element = self.script.read_element(result["scene_element_index"])
        body_element = self.script.read_element(result["body_element_index"])
        self.assertEqual(scene_element.type, "scene")
        self.assertEqual(body_element.type, "action")
        reloaded = self._write_and_reload()
        self.assertEqual(len(reloaded.list_scenes()), 2)

    def test_insert_scene_without_body(self):
        result = self.script.insert_scene(None, "INT. COCHE - DIA")
        self.assertNotIn("body_element_index", result)
        self.assertEqual(self.script.read_element(result["scene_element_index"]).type, "scene")

    def test_delete_element(self):
        before = len(self.script.elements)
        self.script.delete_element(0)
        self.assertEqual(len(self.script.elements), before - 1)

    def test_search_finds_text(self):
        hits = self.script.search("habitacion")
        self.assertGreater(len(hits), 0)
        self.assertTrue(all("element_index" in hit for hit in hits))


if __name__ == "__main__":
    unittest.main(verbosity=2)
