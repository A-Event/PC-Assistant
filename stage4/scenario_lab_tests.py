import unittest
from datetime import datetime, timezone

from pc_assistant.stage4.scenario_lab import build_scenario
from pc_assistant.stage4.recommendation_engine import build_recommendations


class Stage4ScenarioLabTests(unittest.TestCase):
    def run_named(self, name):
        inputs = build_scenario(
            name,
            now=datetime(2026, 12, 8, 12, 0, tzinfo=timezone.utc),
        )
        return build_recommendations(**inputs)

    def test_healthy_scenario_has_no_recommendations(self):
        result = self.run_named("healthy")
        self.assertEqual(result["status"], "no_active_issues")
        self.assertEqual(result["items"], [])

    def test_cpu_scenario_generates_specific_process_advice(self):
        result = self.run_named("cpu")
        self.assertEqual(result["status"], "available")
        self.assertTrue(any(
            "sample_game.exe" in item["title"]
            for item in result["items"]
        ))

    def test_critical_ram_remains_critical(self):
        result = self.run_named("critical")
        self.assertTrue(result["items"])
        self.assertTrue(all(
            item["diagnostic_level"] == "critical"
            for item in result["items"]
        ))

    def test_stage2_history_adds_context_only_to_existing_warning(self):
        result = self.run_named("history")
        self.assertTrue(any(
            "повторялось наблюдение" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stage3_personal_context_adds_note(self):
        result = self.run_named("personal")
        self.assertTrue(any(
            "индивидуальной истории" in note
            for item in result["items"]
            for note in item["context_notes"]
        ))

    def test_stale_process_snapshot_is_not_named(self):
        result = self.run_named("stale")
        self.assertTrue(result["items"])
        self.assertFalse(any(
            "old_sample.exe" in item["title"]
            for item in result["items"]
        ))

    def test_unknown_issue_gets_generic_recommendation(self):
        result = self.run_named("unknown")
        self.assertEqual(result["status"], "available")
        self.assertTrue(result["items"])
        self.assertTrue(any(
            "review_and_recheck" in item["recommendation_id"]
            for item in result["items"]
        ))


if __name__ == "__main__":
    unittest.main()
