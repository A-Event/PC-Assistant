import unittest

from pc_assistant.recommendations import build_recommendation_guidance


class RecommendationGuidanceTests(unittest.TestCase):
    def test_cpu_guidance_has_context_expected_result_and_verification(self):
        guidance = build_recommendation_guidance(
            {"issue_id": "cpu_pressure", "category": "cpu"}
        )
        self.assertTrue(guidance["context"])
        self.assertTrue(guidance["expected_result"])
        self.assertTrue(guidance["verification"])

    def test_device_facts_add_relevant_context(self):
        guidance = build_recommendation_guidance(
            {"issue_id": "ram_pressure", "category": "ram"},
            {"ram_total_gb": 16, "system_drive": "D:\\"},
        )
        self.assertIn("16.0 ГиБ", guidance["context"])

        disk_guidance = build_recommendation_guidance(
            {"issue_id": "disk_space_pressure", "category": "disk"},
            {"system_drive": "D:\\"},
        )
        self.assertIn("D:\\", disk_guidance["context"])

    def test_current_load_is_compared_with_device_baseline(self):
        guidance = build_recommendation_guidance(
            {
                "issue_id": "cpu_pressure",
                "category": "cpu",
                "evidence": "CPU: 85.0%. Порог профиля: 70.0%.",
            },
            {"baseline_cpu_percent": 30.0},
        )
        self.assertIn("55.0 п.п. выше", guidance["context"])

    def test_unknown_signal_gets_conservative_guidance(self):
        guidance = build_recommendation_guidance(
            {"issue_id": "unknown_issue", "category": "unknown"}
        )
        self.assertIn("не гарантирует", guidance["expected_result"])


if __name__ == "__main__":
    unittest.main()
