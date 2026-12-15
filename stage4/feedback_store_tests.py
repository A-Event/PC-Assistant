import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pc_assistant.stage4.feedback_store import RecommendationFeedbackStore


NOW = datetime(2026, 12, 5, 18, 0, tzinfo=timezone.utc)


class RecommendationFeedbackStoreTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.database = Path(self.temp_dir.name) / "feedback.sqlite3"
        self.store = RecommendationFeedbackStore(self.database)

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_store_creates_its_own_table(self):
        self.store.initialize()
        self.assertTrue(self.database.exists())

    def test_helpfulness_and_outcome_can_be_saved_separately(self):
        feedback_id = "12345678-1234-4234-8234-123456789abc"
        first = self.store.record_feedback(
            "cpu_pressure:review_cpu_processes",
            "cpu_pressure",
            feedback_id=feedback_id,
            helpfulness="helpful",
            now=NOW,
        )
        second = self.store.record_feedback(
            "cpu_pressure:review_cpu_processes",
            "cpu_pressure",
            feedback_id=feedback_id,
            outcome="improved",
            now=NOW + timedelta(minutes=5),
        )

        self.assertEqual(first["helpfulness"], "helpful")
        self.assertIsNone(first["outcome"])
        self.assertEqual(second["helpfulness"], "helpful")
        self.assertEqual(second["outcome"], "improved")
        self.assertEqual(second["created_at"], first["created_at"])
        self.assertGreater(second["updated_at"], first["updated_at"])

    def test_feedback_can_be_updated_without_creating_duplicate_record(self):
        feedback_id = "22345678-1234-4234-8234-123456789abc"
        self.store.record_feedback(
            "ram_pressure:review_ram",
            "ram_pressure",
            feedback_id=feedback_id,
            helpfulness="unsure",
            now=NOW,
        )
        updated = self.store.record_feedback(
            "ram_pressure:review_ram",
            "ram_pressure",
            feedback_id=feedback_id,
            helpfulness="helpful",
            now=NOW + timedelta(minutes=1),
        )
        summary = self.store.get_feedback_summary(now=NOW + timedelta(days=1))

        self.assertEqual(updated["helpfulness"], "helpful")
        self.assertEqual(summary["total_responses"], 1)
        self.assertEqual(summary["helpfulness"]["helpful"], 1)

    def test_outcome_choices_are_preserved_exactly(self):
        choices = ("improved", "unchanged", "worsened", "not_checked")
        for index, choice in enumerate(choices):
            feedback_id = f"32345678-1234-4234-8234-{index:012d}"
            row = self.store.record_feedback(
                "disk_space_pressure:check_storage",
                "disk_space_pressure",
                feedback_id=feedback_id,
                outcome=choice,
                now=NOW,
            )
            self.assertEqual(row["outcome"], choice)

    def test_feedback_id_cannot_be_reused_for_another_recommendation(self):
        feedback_id = "42345678-1234-4234-8234-123456789abc"
        self.store.record_feedback(
            "cpu_pressure:review_cpu",
            "cpu_pressure",
            feedback_id=feedback_id,
            helpfulness="helpful",
            now=NOW,
        )
        with self.assertRaises(ValueError):
            self.store.record_feedback(
                "ram_pressure:review_ram",
                "ram_pressure",
                feedback_id=feedback_id,
                outcome="improved",
                now=NOW,
            )

    def test_invalid_feedback_choices_are_rejected(self):
        with self.assertRaises(ValueError):
            self.store.record_feedback(
                "cpu_pressure:review_cpu",
                "cpu_pressure",
                helpfulness="maybe",
                now=NOW,
            )
        with self.assertRaises(ValueError):
            self.store.record_feedback(
                "cpu_pressure:review_cpu",
                "cpu_pressure",
                outcome="fixed",
                now=NOW,
            )
        with self.assertRaises(ValueError):
            self.store.record_feedback(
                "cpu_pressure:review_cpu",
                "cpu_pressure",
                now=NOW,
            )

    def test_malformed_identifiers_are_rejected(self):
        for recommendation_id, issue_id in (
            ("title with spaces", "cpu_pressure"),
            ("cpu_pressure:template", "issue with spaces"),
            ("", "cpu_pressure"),
        ):
            with self.subTest(recommendation_id=recommendation_id, issue_id=issue_id):
                with self.assertRaises(ValueError):
                    self.store.record_feedback(
                        recommendation_id,
                        issue_id,
                        helpfulness="helpful",
                        now=NOW,
                    )

    def test_summary_separates_helpfulness_and_observed_outcome(self):
        self.store.record_feedback(
            "cpu_pressure:review_cpu",
            "cpu_pressure",
            helpfulness="helpful",
            outcome="improved",
            now=NOW,
        )
        self.store.record_feedback(
            "ram_pressure:review_ram",
            "ram_pressure",
            helpfulness="not_helpful",
            outcome="unchanged",
            now=NOW,
        )
        summary = self.store.get_feedback_summary(now=NOW + timedelta(days=1))

        self.assertEqual(summary["total_responses"], 2)
        self.assertEqual(summary["helpfulness"]["helpful"], 1)
        self.assertEqual(summary["helpfulness"]["not_helpful"], 1)
        self.assertEqual(summary["outcomes"]["improved"], 1)
        self.assertEqual(summary["outcomes"]["unchanged"], 1)
        self.assertFalse(summary["ranking_changed"])
        self.assertEqual(len(summary["by_recommendation"]), 2)

    def test_summary_can_be_filtered_by_issue_and_period(self):
        self.store.record_feedback(
            "cpu_pressure:review_cpu",
            "cpu_pressure",
            helpfulness="helpful",
            now=NOW,
        )
        self.store.record_feedback(
            "ram_pressure:review_ram",
            "ram_pressure",
            helpfulness="not_helpful",
            now=NOW - timedelta(days=120),
        )

        cpu_summary = self.store.get_feedback_summary(
            days=30,
            issue_id="cpu_pressure",
            now=NOW,
        )
        all_recent = self.store.get_feedback_summary(days=30, now=NOW)

        self.assertEqual(cpu_summary["total_responses"], 1)
        self.assertEqual(all_recent["total_responses"], 1)
        self.assertEqual(cpu_summary["by_recommendation"][0]["issue_id"], "cpu_pressure")

    def test_summary_rejects_unsafe_period_values(self):
        for value in (0, -1, 3651, "wrong", True, 1.5):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    self.store.get_feedback_summary(days=value, now=NOW)

    def test_feedback_history_is_bounded(self):
        store = RecommendationFeedbackStore(self.database, max_records=10)
        for index in range(12):
            store.record_feedback(
                f"cpu_pressure:template_{index}",
                "cpu_pressure",
                helpfulness="helpful",
                feedback_id=f"52345678-1234-4234-8234-{index:012d}",
                now=NOW + timedelta(seconds=index),
            )
        summary = store.get_feedback_summary(days=10, now=NOW + timedelta(days=1))
        self.assertEqual(summary["total_responses"], 10)



    def test_summary_excludes_feedback_with_future_timestamps(self):
        self.store.record_feedback(
            "cpu_pressure:review_cpu",
            "cpu_pressure",
            helpfulness="helpful",
            now=NOW + timedelta(days=2),
        )
        summary = self.store.get_feedback_summary(now=NOW)
        self.assertEqual(summary["total_responses"], 0)

    def test_feedback_id_must_be_a_real_uuid(self):
        with self.assertRaises(ValueError):
            self.store.record_feedback(
                "cpu_pressure:review_cpu",
                "cpu_pressure",
                feedback_id="----------------",
                helpfulness="helpful",
                now=NOW,
            )

if __name__ == "__main__":
    unittest.main()
