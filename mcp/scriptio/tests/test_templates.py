"""Tests del catalogo de plantillas de estructura narrativa."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent.parent))

from scriptio.templates import (  # noqa: E402
    TEMPLATES,
    describe_templates,
    get_template,
    template_names,
)


class TemplateCatalogTests(unittest.TestCase):
    def test_catalog_has_the_expected_templates(self):
        self.assertEqual(
            template_names(), ["beat_sheet", "historia_corta", "tres_actos"]
        )

    def test_every_template_has_chapters_and_scenes(self):
        for name, template in TEMPLATES.items():
            self.assertTrue(template.chapters, name)
            self.assertGreater(template.scene_count, 0, name)

    def test_scene_titles_are_unique_inside_a_template(self):
        for name, template in TEMPLATES.items():
            titles = [
                scene.title
                for chapter in template.chapters
                for scene in chapter.scenes
            ]
            self.assertEqual(len(titles), len(set(titles)), name)

    def test_scenes_have_a_goal(self):
        for name, template in TEMPLATES.items():
            for chapter in template.chapters:
                for scene in chapter.scenes:
                    self.assertTrue(scene.goal.strip(), f"{name}: {scene.title}")

    def test_get_template_accepts_case_and_spaces(self):
        self.assertIs(get_template("Tres_Actos"), TEMPLATES["tres_actos"])

    def test_get_template_rejects_unknown_names(self):
        with self.assertRaises(ValueError):
            get_template("estructura_inventada")

    def test_describe_templates_lists_the_outline(self):
        described = describe_templates()
        self.assertEqual(len(described), len(TEMPLATES))
        for item in described:
            self.assertIn("outline", item)
            self.assertEqual(
                item["scenes"], sum(len(c["scenes"]) for c in item["outline"])
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
