import unittest

from pc_assistant.stage4.recommendation_catalog import (
    GENERIC_TEMPLATE,
    ISSUE_METRICS,
    ISSUE_PATTERNS,
    TEMPLATES,
)


REQUIRED_FIELDS = ("id", "title", "action", "why", "expected", "verify")
SUPPORTED_ISSUES = {
    "cpu_pressure",
    "ram_pressure",
    "ram_growth",
    "joint_resource_growth",
    "combined_resource_pressure",
    "disk_space_pressure",
}


class RecommendationCatalogTests(unittest.TestCase):

    def test_each_supported_issue_has_a_catalog_and_context_mapping(self):
        self.assertEqual(set(TEMPLATES), SUPPORTED_ISSUES)
        self.assertEqual(set(ISSUE_METRICS), SUPPORTED_ISSUES)
        self.assertEqual(set(ISSUE_PATTERNS), SUPPORTED_ISSUES)

    def test_every_template_has_all_required_nonempty_fields(self):
        for issue_id, templates in TEMPLATES.items():
            with self.subTest(issue_id=issue_id):
                self.assertIsInstance(templates, (list, tuple))
                self.assertTrue(templates)
                for template in templates:
                    for field in REQUIRED_FIELDS:
                        self.assertIsInstance(template.get(field), str)
                        self.assertTrue(template[field].strip())

    def test_template_ids_are_unique_within_each_issue(self):
        for issue_id, templates in TEMPLATES.items():
            with self.subTest(issue_id=issue_id):
                identifiers = [template["id"] for template in templates]
                self.assertEqual(len(identifiers), len(set(identifiers)))

    def test_generic_fallback_has_complete_explanation(self):
        for field in REQUIRED_FIELDS:
            with self.subTest(field=field):
                self.assertIsInstance(GENERIC_TEMPLATE.get(field), str)
                self.assertTrue(GENERIC_TEMPLATE[field].strip())

    def test_catalog_does_not_contain_direct_system_execution_commands(self):
        all_text = " ".join(
            template[field]
            for templates in TEMPLATES.values()
            for template in templates
            for field in REQUIRED_FIELDS
        ).casefold()
        for forbidden in ("taskkill", "stop-process", "shutdown /s", "reg delete"):
            with self.subTest(forbidden=forbidden):
                self.assertNotIn(forbidden, all_text)


if __name__ == "__main__":
    unittest.main()
