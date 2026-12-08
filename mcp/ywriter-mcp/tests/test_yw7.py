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

from yw7 import (  # noqa: E402
    Yw7Error,
    Yw7Project,
    scene_status_code,
    scene_status_name,
)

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
            campos_libres={"Field1": "3"},
            linea_temporal={"day": "3", "lasts_hours": "2"},
            estructura={"sub_plot": "1"},
        )
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["campos_libres"]["Field1"], "3")
        self.assertEqual(meta["linea_temporal"]["day"], "3")
        self.assertEqual(meta["linea_temporal"]["lasts_hours"], "2")
        self.assertEqual(meta["estructura"]["sub_plot"], "1")
        etree.fromstring(self.project.to_bytes())

    def test_set_metadata_rejects_rating_out_of_range(self):
        with self.assertRaises(Yw7Error):
            self.project.set_scene_metadata("1", campos_libres={"Field1": "7"})

    def test_set_metadata_rejects_non_numeric_rating(self):
        with self.assertRaises(Yw7Error):
            self.project.set_scene_metadata("1", campos_libres={"Field1": "alta"})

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


class StatusTests(unittest.TestCase):
    """El campo <Status> guarda un numero, no un texto."""

    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_status_name_of_code(self):
        self.assertEqual(scene_status_name("1"), "Outline")
        self.assertEqual(scene_status_name("4"), "2nd Edit")
        self.assertEqual(scene_status_name("5"), "Done")

    def test_status_code_accepts_names_aliases_and_numbers(self):
        self.assertEqual(scene_status_code("Draft"), 2)
        self.assertEqual(scene_status_code("2nd edit"), 4)
        self.assertEqual(scene_status_code("Not Started"), 1)
        self.assertEqual(scene_status_code("proofed"), 4)
        self.assertEqual(scene_status_code(3), 3)
        self.assertEqual(scene_status_code("5"), 5)

    def test_unknown_status_is_rejected(self):
        with self.assertRaises(Yw7Error):
            scene_status_code("Terminado")

    def test_status_out_of_range_is_rejected(self):
        with self.assertRaises(Yw7Error):
            scene_status_code(9)

    def test_scene_exposes_status_name_and_code(self):
        scene = self.project.scene("1")
        self.assertEqual(scene.status, "Outline")
        self.assertEqual(scene.status_code, "1")
        self.assertEqual(scene.as_dict()["status"], "Outline")
        self.assertEqual(scene.as_dict()["status_code"], "1")

    def test_update_scene_writes_status_as_number(self):
        self.project.update_scene("1", status="2nd edit")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Status>4</Status>", raw)
        self.assertEqual(self.project.scene("1").status, "2nd Edit")

    def test_set_metadata_writes_status_as_number(self):
        self.project.set_scene_metadata("1", status="done")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Status>5</Status>", raw)


class FieldsTests(unittest.TestCase):
    """Las variables de escena viven dentro de <Fields>."""

    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_scene_arcs_are_written_inside_fields(self):
        self.project.set_scene_metadata(
            "1", variables_escena={"Field_SceneArcs": "Arco uno;Arco dos"}
        )
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Fields>", raw)
        self.assertIn("<Field_SceneArcs>Arco uno;Arco dos</Field_SceneArcs>", raw)
        self.assertLess(raw.index("<Fields>"), raw.index("<Field_SceneArcs>"))
        meta = self.project.scene_metadata("1")
        self.assertEqual(meta["variables_escena"]["Field_SceneArcs"], "Arco uno;Arco dos")

    def test_scene_type_notes_writes_unused_and_field(self):
        self.project.set_scene_metadata("1", variables_escena={"Field_SceneType": "1"})
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Unused>-1</Unused>", raw)
        self.assertIn("<Field_SceneType>1</Field_SceneType>", raw)
        self.assertEqual(self.project.scene_metadata("1")["tipo_escena"], "notes")

    def test_scene_type_normal_removes_unused(self):
        self.project.set_scene_metadata("1", variables_escena={"Field_SceneType": "1"})
        self.project.set_scene_metadata("1", variables_escena={"Field_SceneType": ""})
        raw = self.project.to_bytes().decode("utf-8")
        self.assertNotIn("<Unused>", raw)
        self.assertNotIn("<Field_SceneType>", raw)
        self.assertEqual(self.project.scene_metadata("1")["tipo_escena"], "normal")

    def test_scene_type_unused_writes_unused_and_zero(self):
        self.project.set_scene_metadata("1", variables_escena={"Field_SceneType": "0"})
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Unused>-1</Unused>", raw)
        self.assertIn("<Field_SceneType>0</Field_SceneType>", raw)
        self.assertEqual(self.project.scene_metadata("1")["tipo_escena"], "unused")

    def test_fields_container_keeps_the_file_indentation(self):
        self.project.set_scene_metadata(
            "1", variables_escena={"Field_SceneArcs": "Arco"}
        )
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("\t\t<Fields>\r\n\t\t\t<Field_SceneArcs>", raw)


class ChapterTests(unittest.TestCase):
    """El capitulo de una escena lo deciden las listas <ScID>."""

    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def _add_second_chapter(self, scene_ids):
        """Clona el capitulo 1 como capitulo 2 con las escenas indicadas."""
        from copy import deepcopy

        section = self.project._section("CHAPTERS")
        source = section.findall("CHAPTER")[0]
        source_box = source.find("Scenes")
        for scid in list(source_box.findall("ScID")):
            if (scid.text or "").strip() in {str(s) for s in scene_ids}:
                source_box.remove(scid)
        clone = deepcopy(source)
        clone.find("ID").text = "2"
        clone.find("Title").text = "Segundo capitulo"
        box = clone.find("Scenes")
        for scid in list(box.findall("ScID")):
            box.remove(scid)
        for sid in scene_ids:
            scid = etree.SubElement(box, "ScID")
            scid.text = str(sid)
        source.addnext(clone)
        return clone

    def test_chapter_comes_from_the_scid_list(self):
        self.assertEqual(self.project.scene("1").chapter_id, "1")

    def test_create_scene_registers_the_scene_in_the_chapter(self):
        result = self.project.create_scene("Escena nueva", content="Texto.")
        new_id = result["scene_id"]
        chapter = self.project.chapter("1")
        self.assertIn(new_id, chapter.scene_ids)
        self.assertEqual(self.project.scene(new_id).chapter_id, "1")

    def test_create_scene_writes_a_numeric_status(self):
        result = self.project.create_scene("Escena nueva")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn(f"<ID>{result['scene_id']}</ID>", raw)
        self.assertIn("<Status>1</Status>", raw)
        self.assertNotIn("<Status></Status>", raw)
        self.assertNotIn("<Status/>", raw)

    def test_create_scene_does_not_copy_tags_from_another_scene(self):
        self.project.update_scene("1", status="done")
        self.project.set_scene_metadata("1", goal="Objetivo ajeno")
        self.project.create_scene("Escena nueva")
        new_id = self.project.scene("2").id
        created = [s for s in self.project.scenes() if s.title == "Escena nueva"][0]
        self.assertEqual(created.status, "Outline")
        self.assertEqual(created.goal, "")
        self.assertNotEqual(new_id, "")

    def test_create_scene_counts_words_and_letters(self):
        result = self.project.create_scene("Escena", content="Una frase de prueba.")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<WordCount>4</WordCount>", raw)
        self.assertIn("<LetterCount>20</LetterCount>", raw)
        self.assertTrue(result["scene_id"])

    def test_move_scene_rejects_an_anchor_in_another_chapter(self):
        self._add_second_chapter(["2"])
        with self.assertRaises(Yw7Error):
            self.project.move_scene("2", "1")

    def test_update_scene_moves_the_scene_to_another_chapter(self):
        self._add_second_chapter([])
        self.project.update_scene("2", chapter_id="2")
        self.assertEqual(self.project.chapter("1").scene_ids, ["1"])
        self.assertEqual(self.project.chapter("2").scene_ids, ["2"])
        self.assertEqual(self.project.scene("2").chapter_id, "2")

    def test_move_scene_reorders_the_scid_list(self):
        result = self.project.create_scene("Escena nueva", content="Texto.")
        new_id = result["scene_id"]
        self.project.move_scene(new_id, "1")
        self.assertEqual(self.project.chapter("1").scene_ids, ["1", new_id, "2"])


class WhitespaceTests(unittest.TestCase):
    """La escritura no debe pegar el texto a las etiquetas."""

    def setUp(self):
        self.project = Yw7Project.load(FIXTURE)

    def test_new_tags_do_not_glue_text_to_the_previous_tag(self):
        self.project.set_scene_metadata(
            "1", goal="Quiere salir", conflict="La puerta", outcome="Sale"
        )
        raw = self.project.to_bytes().decode("utf-8")
        self.assertNotIn("</SceneContent><", raw.replace("\r\n", "\n"))
        self.assertIn("<Goal><![CDATA[Quiere salir]]></Goal>", raw)

    def test_scene_content_is_not_pasted_to_the_status(self):
        self.project.update_scene("1", status="draft")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("<Status>2</Status>", raw)

    def test_written_file_is_wellformed_and_reloadable(self):
        self.project.set_scene_metadata("1", goal="G", variables_escena={"Field_SceneArcs": "A"})
        self.project.create_scene("Nueva", content="Texto.", chapter_id="1")
        data = self.project.to_bytes()
        etree.fromstring(data)
        import tempfile

        with tempfile.NamedTemporaryFile(suffix=".yw7", delete=False) as fh:
            fh.write(data)
            name = fh.name
        reloaded = Yw7Project.load(name)
        self.assertEqual(reloaded.scene_metadata("1")["goal"], "G")
        self.assertEqual(
            reloaded.scene_metadata("1")["variables_escena"]["Field_SceneArcs"], "A"
        )

    def test_new_scene_uses_the_file_indentation(self):
        self.project.create_scene("Nueva", content="Texto.", chapter_id="1")
        raw = self.project.to_bytes().decode("utf-8")
        self.assertIn("\t<SCENE>\r\n\t\t<ID>", raw)


if __name__ == "__main__":
    unittest.main(verbosity=2)
