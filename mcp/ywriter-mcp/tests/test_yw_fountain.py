"""Pruebas del puente entre Fountain y yWriter 7.

Se comprueba:

* el parser compartido clasifica como lo hace Trelby (secciones y sinopsis
  como notas, saltos de acto, dialogos);
* el proyecto generado se puede volver a leer con el lector propio y
  contiene lo que corresponde: capitulos, escenas, personajes,
  localizaciones, notas y descripciones;
* el viaje de ida y vuelta conserva el contenido del guion;
* la escritura pasa por el ciclo de escritura segura (no se pisa un archivo
  existente sin permiso y queda respaldo).
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
sys.path.insert(0, str(HERE.parent.parent))

from scriptio import commit  # noqa: E402
from scriptio import fountain as fountain_lib  # noqa: E402
from yw7 import Yw7Project  # noqa: E402
from yw7_fountain import (  # noqa: E402
    fountain_to_project,
    location_from_heading,
    project_to_fountain,
)

FOUNTAIN_FIXTURES = HERE.parent.parent / "trelby-mcp/tests/fixtures"

SIMPLE = """Title: GUION DE PRUEBA
Author: ANA

INT. HABITACION - DIA

Una habitacion vacia.

ANA
(hablando sola)
Esto es una prueba.

EXT. CALLE - NOCHE

Lluvia sobre el asfalto.
"""

WITH_ACTS = """Title: CON ACTOS

FADE IN:

INT. HABITACION - DIA

Una habitacion.

===

INT. CALLE - NOCHE

Lluvia.
"""


class FountainParserTests(unittest.TestCase):
    """El parser compartido clasifica las lineas como lo hace Trelby."""

    def test_scene_heading_is_scene(self):
        document = fountain_lib.parse_fountain_text(SIMPLE)
        types = [line.type for line in document.lines]
        self.assertIn(fountain_lib.FT_SCENE, types)

    def test_character_and_dialogue(self):
        document = fountain_lib.parse_fountain_text(SIMPLE)
        characters = [
            line.text for line in document.lines if line.type == fountain_lib.FT_CHARACTER
        ]
        dialogues = [
            line.text for line in document.lines if line.type == fountain_lib.FT_DIALOGUE
        ]
        self.assertEqual(characters, ["ANA"])
        self.assertEqual(dialogues, ["Esto es una prueba."])

    def test_titles_are_separated(self):
        document = fountain_lib.parse_fountain_text(SIMPLE)
        self.assertEqual(document.title_value("Title"), "GUION DE PRUEBA")
        self.assertEqual(document.title_value("Author"), "ANA")

    def test_section_and_synopsis_are_notes(self):
        """Las secciones y sinopsis se conservan como notas (no se pierden)."""
        text = (
            "INT. HABITACION - DIA\n"
            "\n"
            "= Resumen de la escena.\n"
            "\n"
            "Algo pasa.\n"
            "\n"
            "# SEGUNDA PARTE\n"
        )
        document = fountain_lib.parse_fountain_text(text)
        notes = [line for line in document.lines if line.type == fountain_lib.FT_NOTE]
        self.assertEqual(len(notes), 2)
        self.assertEqual(notes[0].text, "Resumen de la escena.")
        self.assertEqual(notes[0].kind, fountain_lib.FK_SYNOPSIS)
        self.assertEqual(notes[1].text, "SEGUNDA PARTE")
        self.assertEqual(notes[1].kind, fountain_lib.FK_SECTION)

    def test_page_break_is_marked(self):
        document = fountain_lib.parse_fountain_text(WITH_ACTS)
        breaks = [line for line in document.lines if line.page_break]
        self.assertEqual(len(breaks), 1)

    def test_empty_text_is_rejected(self):
        with self.assertRaises(fountain_lib.FountainError):
            fountain_lib.parse_fountain_text("   \n  ")


class LocationTests(unittest.TestCase):
    """El lugar se deduce del encabezado de escena."""

    def test_known_headings(self):
        self.assertEqual(location_from_heading("INT. HABITACION - DIA"), "HABITACION")
        self.assertEqual(location_from_heading("EXT. CALLE - NOCHE"), "CALLE")
        self.assertEqual(location_from_heading("INT./EXT. COCHE - DIA"), "COCHE")
        self.assertEqual(location_from_heading("I/E. CARRO - DIA"), "CARRO")

    def test_heading_without_place(self):
        self.assertEqual(location_from_heading("FADE IN:"), "")


class ImportTests(unittest.TestCase):
    """El proyecto generado tiene lo que corresponde."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def import_text(self, text: str, name: str = "guion.fountain"):
        source = self.dir / name
        source.write_text(text, encoding="utf-8")
        result = fountain_to_project(source, self.dir / "proyecto.yw7")
        return result

    def test_project_can_be_read_back(self):
        result = self.import_text(SIMPLE)
        project = result["project"]
        data = project.to_bytes()
        target = self.dir / "leido.yw7"
        target.write_bytes(data)
        reread = Yw7Project.load(target)
        self.assertEqual(reread.project_info().get("Title"), "GUION DE PRUEBA")
        self.assertEqual(reread.project_info().get("AuthorName"), "ANA")

    def test_scenes_characters_and_locations(self):
        result = self.import_text(SIMPLE)
        project = result["project"]
        scenes = project.scenes()
        self.assertEqual(len(scenes), 2)
        self.assertEqual(scenes[0].title, "INT. HABITACION - DIA")
        self.assertIn("ANA", [c.title for c in project.characters()])
        self.assertIn("HABITACION", [loc.title for loc in project.locations()])
        self.assertIn("CALLE", [loc.title for loc in project.locations()])

    def test_scene_text_keeps_the_dialogue_block(self):
        result = self.import_text(SIMPLE)
        scene = result["project"].scenes()[0]
        self.assertIn("ANA\n(hablando sola)\nEsto es una prueba.", scene.content)
        self.assertIn("Una habitacion vacia.", scene.content)

    def test_character_is_linked_to_the_scene(self):
        result = self.import_text(SIMPLE)
        project = result["project"]
        scene = project.scenes()[0]
        self.assertEqual(len(scene.character_ids), 1)
        character = project.characters()[0]
        self.assertEqual(character.id, scene.character_ids[0])

    def test_act_break_starts_a_chapter(self):
        result = self.import_text(WITH_ACTS)
        chapters = result["project"].chapters()
        self.assertEqual(len(chapters), 2)
        self.assertEqual(chapters[0].title, "Acto 1")
        self.assertEqual(chapters[1].title, "Acto 2")
        self.assertEqual(len(chapters[0].scene_ids), 1)
        self.assertEqual(len(chapters[1].scene_ids), 1)

    def test_section_names_the_chapter(self):
        text = (
            "# PRIMERA PARTE\n"
            "\n"
            "INT. HABITACION - DIA\n"
            "\n"
            "Algo pasa.\n"
        )
        result = self.import_text(text)
        chapters = result["project"].chapters()
        self.assertEqual(len(chapters), 1)
        self.assertEqual(chapters[0].title, "PRIMERA PARTE")

    def test_synopsis_goes_to_the_scene_description(self):
        text = (
            "INT. HABITACION - DIA\n"
            "\n"
            "= Resumen de la escena.\n"
            "\n"
            "Algo pasa.\n"
        )
        result = self.import_text(text)
        self.assertEqual(result["project"].scenes()[0].desc, "Resumen de la escena.")

    def test_note_goes_to_the_scene_notes(self):
        text = (
            "INT. HABITACION - DIA\n"
            "\n"
            "[[Revisar la luz.]]\n"
            "\n"
            "Algo pasa.\n"
        )
        result = self.import_text(text)
        self.assertEqual(result["project"].scenes()[0].notes, "Revisar la luz.")

    def test_script_without_scenes_is_rejected(self):
        from yw7_fountain import FountainImportError

        with self.assertRaises(FountainImportError):
            self.import_text("Title: VACIO\n\nFADE IN:\n")

    def test_import_of_the_repository_fixture(self):
        source = FOUNTAIN_FIXTURES / "import.fountain"
        if not source.exists():
            self.skipTest("falta el fixture de Fountain")
        result = fountain_to_project(source, self.dir / "proyecto.yw7")
        self.assertEqual(result["summary"]["scenes"], 2)
        self.assertEqual(result["summary"]["characters"], 1)


class ExportTests(unittest.TestCase):
    """La exportacion conserva el contenido del proyecto."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_round_trip_keeps_the_scenes(self):
        source = self.dir / "guion.fountain"
        source.write_text(SIMPLE, encoding="utf-8")
        result = fountain_to_project(source, self.dir / "proyecto.yw7")
        text = project_to_fountain(result["project"])
        self.assertIn("Title: GUION DE PRUEBA", text)
        self.assertIn("INT. HABITACION - DIA", text)
        self.assertIn("Una habitacion vacia.", text)
        self.assertIn("Esto es una prueba.", text)

    def test_round_trip_can_be_imported_again(self):
        source = self.dir / "guion.fountain"
        source.write_text(SIMPLE, encoding="utf-8")
        result = fountain_to_project(source, self.dir / "proyecto.yw7")
        text = project_to_fountain(result["project"])
        again = self.dir / "guion2.fountain"
        again.write_text(text, encoding="utf-8")
        second = fountain_to_project(again, self.dir / "proyecto2.yw7")
        first_scenes = [s.title for s in result["project"].scenes()]
        second_scenes = [s.title for s in second["project"].scenes()]
        self.assertEqual(first_scenes, second_scenes)

    def test_export_keeps_the_chapters(self):
        source = self.dir / "guion.fountain"
        source.write_text(WITH_ACTS, encoding="utf-8")
        result = fountain_to_project(source, self.dir / "proyecto.yw7")
        text = project_to_fountain(result["project"])
        self.assertIn("===", text)
        self.assertIn("# Acto 1", text)
        self.assertIn("# Acto 2", text)


class CommitTests(unittest.TestCase):
    """La escritura del proyecto importado usa el ciclo seguro."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.source = self.dir / "guion.fountain"
        self.source.write_text(SIMPLE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_new_file_is_created(self):
        result = fountain_to_project(self.source, self.dir / "proyecto.yw7")
        out = commit.commit_new_bytes(
            result["project"].path, result["project"].to_bytes(), "test"
        )
        self.assertTrue(out["created"])
        self.assertTrue((self.dir / "proyecto.yw7").exists())

    def test_existing_file_is_not_replaced_silently(self):
        target = self.dir / "proyecto.yw7"
        target.write_bytes(b"contenido previo")
        result = fountain_to_project(self.source, target)
        with self.assertRaises(commit.CommitError):
            commit.commit_new_bytes(
                result["project"].path, result["project"].to_bytes(), "test"
            )
        self.assertEqual(target.read_bytes(), b"contenido previo")

    def test_overwrite_keeps_a_backup(self):
        target = self.dir / "proyecto.yw7"
        target.write_bytes(b"contenido previo")
        # El ciclo de escritura rechaza los archivos modificados hace poco
        # (la aplicacion podria estar guardando).
        old = time.time() - 600
        os.utime(target, (old, old))
        result = fountain_to_project(self.source, target)
        out = commit.commit_new_bytes(
            result["project"].path,
            result["project"].to_bytes(),
            "test",
            overwrite=True,
        )
        self.assertTrue(out["backup"])
        self.assertTrue(Path(out["backup"]).exists())
        self.assertEqual(Path(out["backup"]).read_bytes(), b"contenido previo")


if __name__ == "__main__":
    unittest.main()
