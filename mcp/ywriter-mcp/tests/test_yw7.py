"""Pruebas del modulo yw7 (round-trip y ediciones basicas).

Las pruebas usan siempre el fixture incluido en el repositorio
(``tests/fixtures/minimal.yw7``). Si ademas esta disponible el corpus
externo de PyWriter, se comprueba tambien el round-trip sobre todas sus
muestras.
"""
from __future__ import annotations

import os
import sys
import unittest
from pathlib import Path

from lxml import etree

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from yw7 import Yw7Project  # noqa: E402

FIXTURE = HERE / "fixtures" / "minimal.yw7"
EXTERNAL = Path(
    os.environ.get(
        "PYWRITER_SAMPLES",
        str(Path.home() / ".cache/scriptio-crosscheck/pywriter/test/data"),
    )
)


def external_samples() -> list[Path]:
    if not EXTERNAL.exists():
        return []
    return sorted(EXTERNAL.glob("_*/*.yw7"))


class RoundTripTests(unittest.TestCase):
    def test_fixture_round_trip_is_byte_identical(self):
        raw = FIXTURE.read_bytes()
        project = Yw7Project.load(FIXTURE)
        self.assertEqual(project.to_bytes(), raw)

    def test_external_round_trip_is_byte_identical(self):
        paths = external_samples()
        if not paths:
            self.skipTest("No hay corpus externo de PyWriter disponible")
        for path in paths:
            raw = path.read_bytes()
            project = Yw7Project.load(path)
            self.assertEqual(project.to_bytes(), raw, f"round-trip fallo en {path.name}")

    def test_edit_keeps_original_line_endings(self):
        for path in [FIXTURE] + external_samples():
            raw = path.read_bytes()
            project = Yw7Project.load(path)
            project.update_scene("1", title="TITULO EDITADO")
            data = project.to_bytes()
            self.assertEqual(
                data.count(b"\r\n"),
                raw.count(b"\r\n"),
                f"cambio de finales de linea en {path.name}",
            )
            self.assertEqual(
                data.count(b"\n") - data.count(b"\r\n"),
                raw.count(b"\n") - raw.count(b"\r\n"),
                f"cambio de LF sueltos en {path.name}",
            )

    def test_xml_is_still_wellformed(self):
        project = Yw7Project.load(FIXTURE)
        etree.fromstring(project.to_bytes())


class ReadTests(unittest.TestCase):
    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_project_info(self):
        info = self.project.project_info()
        self.assertEqual(info["Title"], "Guion de prueba")
        self.assertEqual(info["scene_count"], 2)
        self.assertEqual(info["chapter_count"], 1)
        self.assertEqual(info["character_count"], 2)
        self.assertEqual(info["location_count"], 1)

    def test_scene_fields(self):
        scene = self.project.scene("1")
        self.assertEqual(scene.title, "INT. HABITACION - DIA")
        self.assertTrue(scene.desc)
        self.assertTrue(scene.content)
        self.assertEqual(scene.character_ids, ["1"])
        self.assertEqual(scene.location_ids, ["1"])

    def test_search_finds_content(self):
        hits = self.project.search("habitacion", scope="content")
        self.assertTrue(hits)
        self.assertTrue(all(h["kind"] == "scene" for h in hits))

    def test_search_finds_characters(self):
        hits = self.project.search("ana", scope="character")
        self.assertTrue(hits)
        self.assertTrue(all(h["kind"] == "character" for h in hits))


class EditTests(unittest.TestCase):
    def setUp(self):
        self.path = FIXTURE
        self.project = Yw7Project.load(FIXTURE)

    def _reload(self, data: bytes) -> Yw7Project:
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".yw7", delete=False) as fh:
            fh.write(data)
            tmp = Path(fh.name)
        try:
            return Yw7Project.load(tmp)
        finally:
            tmp.unlink()

    def test_update_scene_title(self):
        before = self.project.scene("1").title
        self.project.update_scene("1", title="Titulo nuevo")
        again = self._reload(self.project.to_bytes())
        self.assertEqual(again.scene("1").title, "Titulo nuevo")
        self.assertNotEqual(again.scene("1").title, before)

    def test_create_scene_is_valid(self):
        result = self.project.create_scene("Escena de prueba", content="Texto.")
        data = self.project.to_bytes()
        etree.fromstring(data)
        self.assertIn(result["scene_id"], [s.id for s in self.project.scenes()])

    def test_append_scene_content(self):
        before = len(self.project.scene("2").content)
        self.project.append_scene_content("2", "Texto anadido")
        self.assertGreater(len(self.project.scene("2").content), before)

    def test_delete_scene(self):
        self.project.delete_scene("2")
        self.assertNotIn("2", [s.id for s in self.project.scenes()])

    def test_set_scene_characters_keeps_indentation(self):
        original = self.path.read_bytes()
        before = self.project.scene("1").character_ids
        self.project.set_scene_characters("1", list(before))
        self.assertEqual(
            self.project.to_bytes(),
            original,
            "reescribir los mismos personajes no debe cambiar los bytes",
        )

    def test_set_scene_characters_replaces_list(self):
        self.project.set_scene_characters("1", ["2"])
        self.assertEqual(self.project.scene("1").character_ids, ["2"])
        etree.fromstring(self.project.to_bytes())

    def test_set_scene_characters_empty_list(self):
        self.project.set_scene_characters("1", [])
        self.assertEqual(self.project.scene("1").character_ids, [])
        etree.fromstring(self.project.to_bytes())

    def test_set_scene_characters_deduplicates(self):
        self.project.set_scene_characters("1", ["2", "2", "1"])
        self.assertEqual(self.project.scene("1").character_ids, ["2", "1"])

    def test_update_chapter_title(self):
        self.project.update_chapter("1", title="Nuevo capitulo")
        again = self._reload(self.project.to_bytes())
        self.assertEqual(again.chapter("1").title, "Nuevo capitulo")


if __name__ == "__main__":
    unittest.main(verbosity=2)
