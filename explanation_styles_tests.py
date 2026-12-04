import unittest

from pc_assistant.explanation_styles import (
    STYLES,
    adapt_explanation,
    default_style_for_profile,
    normalize_style,
)


class ExplanationStyleTests(unittest.TestCase):
    def test_all_supported_styles_have_distinct_labels(self):
        self.assertEqual(set(STYLES), {"casual", "professional", "gamer"})
        labels = {value["context_label"] for value in STYLES.values()}
        self.assertEqual(len(labels), 3)

    def test_profile_only_selects_a_default_style(self):
        self.assertEqual(default_style_for_profile("gaming"), "gamer")
        self.assertEqual(default_style_for_profile("advanced"), "professional")
        self.assertEqual(default_style_for_profile("normal"), "casual")

    def test_aliases_are_normalized(self):
        self.assertEqual(normalize_style("Профессионал"), "professional")
        self.assertEqual(normalize_style("Игровой"), "gamer")
        self.assertEqual(normalize_style("unknown"), "casual")

    def test_adaptation_preserves_diagnostic_facts(self):
        source = {
            "issue_id": "cpu_pressure",
            "level": "warning",
            "priority": 1,
            "confidence": "medium",
            "title": "Высокая нагрузка CPU",
            "evidence": "CPU: 95%",
            "actions": ["Проверить процессы."],
        }
        original = dict(source)
        casual = adapt_explanation(source, "casual")
        gamer = adapt_explanation(source, "gamer")
        professional = adapt_explanation(source, "professional")

        for adapted in (casual, gamer, professional):
            for key, value in source.items():
                self.assertEqual(adapted[key], value)

        self.assertNotEqual(casual["context_label"], gamer["context_label"])
        self.assertNotEqual(gamer["context_label"], professional["context_label"])
        self.assertEqual(source, original)


if __name__ == "__main__":
    unittest.main()
