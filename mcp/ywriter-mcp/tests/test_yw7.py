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

from yw7 import Yw7Error, Yw7Project  # noqa: E402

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


class MetadataTests(unittest.TestCase):
    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_metadata_reads_story_analysis_fields(self):
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["scene_id"], "1")
        self.assertEqual(meta["goal"], "")
        self.assertEqual(meta["tags"], [])
        self.assertIn("Field1", meta["campos_libres"])
        self.assertIn("day", meta["linea_temporal"])

    def test_metadata_pov_is_declared_as_derived(self):
        meta = self.project.scene_metadata("1")
        self.assertIsNotNone(meta["pov"])
        self.assertEqual(meta["pov"]["character_id"], "1")
        self.assertEqual(meta["pov"]["character_name"], "ANA")
        self.assertIn("derivado", meta["pov"]["origen"])

    def test_metadata_resolves_character_names(self):
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["characters"][0]["name"], "ANA")
        self.assertEqual(meta["locations"][0]["name"], "HABITACION")

    def test_set_metadata_writes_goal_conflict_outcome(self):
        result = self.project.set_scene_metadata(
            "1",
            goal="Quiere salir",
            conflict="La puerta esta cerrada",
            outcome="Consigue abrirla",
        )
        self.assertEqual(
            sorted(result["changed"]), ["Conflict", "Goal", "Outcome"]
        )
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["goal"], "Quiere salir")
        self.assertEqual(meta["conflict"], "La puerta esta cerrada")
        self.assertEqual(meta["outcome"], "Consigue abrirla")
        etree.fromstring(self.project.to_bytes())

    def test_set_metadata_writes_tags_separated_by_semicolon(self):
        self.project.set_scene_metadata("1", tags=["Tension alta", "Giro"])
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["tags"], ["Tension alta", "Giro"])
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Tags><![CDATA[Tension alta;Giro]]></Tags>", raw)

    def test_set_metadata_ignores_absent_fields(self):
        before = self.project.to_bytes()
        self.project.set_scene_metadata("1")
        self.assertEqual(self.project.to_bytes(), before)

    def test_set_metadata_writes_free_fields_and_timeline(self):
        self.project.set_scene_metadata(
            "1",
            campos_libres={"Field1": "7"},
            linea_temporal={"day": "3", "lasts_hours": "2"},
            estructura={"sub_plot": "1"},
        )
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["campos_libres"]["Field1"], "7")
        self.assertEqual(meta["linea_temporal"]["day"], "3")
        self.assertEqual(meta["linea_temporal"]["lasts_hours"], "2")
        self.assertEqual(meta["estructura"]["sub_plot"], "1")
        etree.fromstring(self.project.to_bytes())

    def test_set_metadata_rejects_unknown_free_field(self):
        with self.assertRaises(Yw7Error):
            self.project.set_scene_metadata("1", campos_libres={"Field9": "x"})

    def test_set_metadata_rejects_unknown_timeline_field(self):
        with self.assertRaises(Yw7Error):
            self.project.set_scene_metadata("1", linea_temporal={"week": "2"})

    def test_metadata_survives_reload(self):
        import tempfile

        self.project.set_scene_metadata("1", goal="Quiere salir", tags=["Giro"])
        with tempfile.NamedTemporaryFile(suffix=".yw7", delete=False) as fh:
            fh.write(self.project.to_bytes())
            name = fh.name
        reloaded = Yw7Project.load(name)
        meta = reloaded.scene_metadata("1")
        self.assertEqual(meta["goal"], "Quiere salir")
        self.assertEqual(meta["tags"], ["Giro"])


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_counts(self):
        stats = self.project.stats()
        self.assertEqual(stats["scenes"], 2)
        self.assertEqual(stats["chapters"], 1)
        self.assertEqual(stats["characters"], 2)
        self.assertEqual(stats["locations"], 1)
        self.assertEqual(stats["words"], 18)

    def test_words_per_chapter_and_character(self):
        stats = self.project.stats()
        self.assertEqual(stats["per_chapter"][0]["words"], 18)
        self.assertEqual(len(stats["per_character"]), 2)
        self.assertEqual(
            sorted(c["name"] for c in stats["per_character"]), ["ANA", "BRUNO"]
        )

    def test_pages_estimate_is_labelled_as_estimate(self):
        stats = self.project.stats()
        self.assertIn("estimacion", stats["pages_estimate_note"])
        self.assertGreater(stats["pages_estimate"], 0)

    def test_scene_without_content_is_counted(self):
        self.project.update_scene("1", content="")
        stats = self.project.stats()
        self.assertEqual(stats["scenes_without_content"], 1)


class SearchFilterTests(unittest.TestCase):
    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_search_without_text_or_filter_fails(self):
        with self.assertRaises(Yw7Error):
            self.project.search("")

    def test_search_by_character_returns_only_that_scenes(self):
        hits = self.project.search("", character="ANA")
        scene_ids = {hit["id"] for hit in hits if hit["kind"] == "scene"}
        self.assertEqual(scene_ids, {"1"})
        self.assertNotIn(
            "BRUNO", [hit["title"] for hit in hits if hit["kind"] == "character"]
        )

    def test_search_by_location_returns_only_that_scenes(self):
        hits = self.project.search("", location="HABITACION")
        scene_ids = {hit["id"] for hit in hits if hit["kind"] == "scene"}
        self.assertEqual(scene_ids, {"1"})

    def test_search_by_location_unknown_returns_nothing(self):
        hits = self.project.search("", location="PLAYA")
        self.assertEqual([h for h in hits if h["kind"] == "scene"], [])

    def test_search_by_mood_uses_the_scene_text(self):
        self.project.update_scene("1", content="Ana esta muy enfadada.")
        hits = self.project.search("", mood="enfadado")
        scene_ids = {hit["id"] for hit in hits if hit["kind"] == "scene"}
        self.assertEqual(scene_ids, {"1"})

    def test_search_combines_text_and_filters(self):
        hits = self.project.search("habitacion", character="ANA")
        self.assertTrue(all(hit["id"] == "1" for hit in hits))


class CharacterSceneTests(unittest.TestCase):
    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_character_scenes_counts_scenes_and_words(self):
        report = self.project.character_scenes()
        names = [c["name"] for c in report["characters"]]
        self.assertEqual(sorted(names), ["ANA", "BRUNO"])
        for entry in report["characters"]:
            self.assertEqual(entry["scenes"], 1)
            self.assertEqual(entry["words"], 9)

    def test_character_scenes_note_explains_the_estimate(self):
        report = self.project.character_scenes()
        self.assertIn("no marca quien habla", report["note"])

    def test_screen_time_is_labelled_as_an_estimate(self):
        result = self.project.screen_time()
        self.assertIn("Estimacion", result["note"])
        self.assertEqual(len(result["characters"]), 2)
        for entry in result["characters"]:
            self.assertGreater(entry["minutes_estimate"], 0)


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
