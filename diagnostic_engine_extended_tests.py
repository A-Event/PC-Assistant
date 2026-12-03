
import unittest

from pc_assistant.diagnostic_engine import DiagnosticEngine


class DiagnosticEngineExtendedTests(unittest.TestCase):

    def setUp(self):
        self.engine = DiagnosticEngine()

    def test_all_signal_ids_are_preserved(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_ram_high",
                "source": "live_diagnostics",
                "evidence": "RAM: 95%",
            },
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_low_available_ram",
                "source": "system_correlations",
                "evidence": "Доступно RAM: 0.8 ГБ",
            },
        ])

        self.assertEqual(len(results), 1)
        self.assertEqual(
            results[0]["signal_ids"],
            ["signal_ram_high", "signal_low_available_ram"],
        )

    def test_all_evidence_is_preserved_in_main_field(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_1",
                "evidence": "RAM: 95%",
            },
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_2",
                "evidence": "Доступно RAM: 0.8 ГБ",
            },
        ])

        evidence = results[0]["evidence"]

        self.assertIn("RAM: 95%", evidence)
        self.assertIn("Доступно RAM: 0.8 ГБ", evidence)

    def test_sources_are_preserved(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "source": "live_diagnostics",
            },
            {
                "issue_id": "ram_pressure",
                "source": "system_correlations",
            },
        ])

        self.assertEqual(
            results[0]["sources"],
            ["live_diagnostics", "system_correlations"],
        )

    def test_duplicate_signal_ids_are_removed(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_ram_high",
            },
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_ram_high",
            },
        ])

        self.assertEqual(
            results[0]["signal_ids"],
            ["signal_ram_high"],
        )

    def test_confidence_remains_conservative(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_1",
                "confidence": "high",
            },
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_2",
                "confidence": "low",
            },
        ])

        self.assertEqual(results[0]["confidence"], "low")

    def test_different_issue_ids_remain_separate(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "signal_id": "signal_1",
            },
            {
                "issue_id": "cpu_pressure",
                "signal_id": "signal_2",
            },
        ])

        self.assertEqual(len(results), 2)

    def test_missing_issue_ids_remain_separate(self):
        results = self.engine.analyze([
            {"signal_id": "signal_1"},
            {"signal_id": "signal_2"},
        ])

        self.assertEqual(len(results), 2)

    def test_original_input_is_not_modified(self):
        original = {
            "issue_id": "ram_pressure",
            "signal_id": "signal_1",
            "evidence": "RAM: 95%",
        }

        original_copy = dict(original)

        self.engine.analyze([original])

        self.assertEqual(original, original_copy)

    def test_string_actions_are_preserved(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "actions": "Проверить процессы",
            }
        ])

        self.assertEqual(
            results[0]["actions"],
            ["Проверить процессы"],
        )

    def test_explanations_are_combined(self):
        results = self.engine.analyze([
            {
                "issue_id": "ram_pressure",
                "explanation": "Высокое использование RAM.",
            },
            {
                "issue_id": "ram_pressure",
                "explanation": "Доступной памяти осталось мало.",
            },
        ])

        self.assertIn(
            "Высокое использование RAM.",
            results[0]["explanation"],
        )
        self.assertIn(
            "Доступной памяти осталось мало.",
            results[0]["explanation"],
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
