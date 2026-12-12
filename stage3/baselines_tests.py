import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage3.baselines import (
    build_context_baselines,
    compare_to_baseline,
)


class BaselineTests(unittest.TestCase):
    def make_rows(self, count=30, context="low_load", start=None, step=15):
        start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for index in range(count):
            rows.append({
                "timestamp": (start + timedelta(seconds=index * step)).isoformat(),
                "load_context": context,
                "cpu_percent": 5 + (index % 4),
                "ram_percent": 40 + (index % 3),
                "ram_available_gb": 8 - (index % 2) * 0.2,
                "disk_used_percent": 50 + (index % 2),
                "disk_free_gb": 250 - (index % 2),
            })
        return rows

    def test_builds_ready_baseline_for_sufficient_context_samples(self):
        result = build_context_baselines(
            self.make_rows(count=30),
            min_samples=20,
            min_span_seconds=300,
            max_gap_seconds=30,
        )
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "ready")
        self.assertEqual(cpu["sample_count"], 30)
        self.assertEqual(cpu["median"], 6.0)
        self.assertEqual(cpu["p90"], 8.0)
        self.assertEqual(cpu["confidence"], "low")

    def test_different_contexts_have_separate_baselines(self):
        rows = self.make_rows(count=30)
        rows.extend(self.make_rows(
            count=30,
            context="high_load",
            start=datetime(2026, 1, 2, tzinfo=timezone.utc),
            step=15,
        ))
        for row in rows[30:]:
            row["cpu_percent"] += 50
            row["ram_percent"] += 40

        result = build_context_baselines(rows)
        low = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        high = result["contexts"]["high_load"]["metrics"]["cpu_percent"]
        self.assertNotEqual(low["median"], high["median"])
        self.assertEqual(low["status"], "ready")
        self.assertEqual(high["status"], "ready")

    def test_excludes_unknown_context_and_invalid_values(self):
        rows = self.make_rows(count=25)
        rows.extend(self.make_rows(
            count=25,
            context="unknown",
            start=datetime(2026, 1, 2, tzinfo=timezone.utc),
        ))
        rows.append({
            "timestamp": "2026-01-03T00:00:00Z",
            "load_context": "low_load",
            "cpu_percent": float("nan"),
        })
        result = build_context_baselines(rows)
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["sample_count"], 25)
        self.assertEqual(result["excluded_unclassified_samples"], 25)

    def test_detects_value_outside_personal_baseline(self):
        history = self.make_rows(count=40)
        baseline = build_context_baselines(
            history,
            min_samples=20,
            min_span_seconds=300,
            max_gap_seconds=30,
        )
        result = compare_to_baseline(
            {"cpu_percent": 70, "ram_percent": 44},
            baseline,
            "low_load",
        )
        self.assertEqual(result["metrics"]["cpu_percent"]["status"], "higher_than_usual")
        self.assertEqual(result["metrics"]["ram_percent"]["status"], "within_usual_range")

    def test_insufficient_history_does_not_create_comparison_claim(self):
        baseline = build_context_baselines(self.make_rows(count=5))
        result = compare_to_baseline(
            {"cpu_percent": 90},
            baseline,
            "low_load",
        )
        self.assertEqual(result["metrics"]["cpu_percent"]["status"], "baseline_not_ready")
        self.assertIsNone(result["metrics"]["cpu_percent"]["difference"])

    def test_handles_duplicate_timestamps_and_timezone_offsets(self):
        rows = self.make_rows(count=25)
        duplicate = dict(rows[-1])
        duplicate["cpu_percent"] = 25
        duplicate["timestamp"] = rows[-1]["timestamp"].replace("+00:00", "Z")
        rows.append(duplicate)
        result = build_context_baselines(
            rows,
            min_samples=20,
            min_span_seconds=300,
            max_gap_seconds=30,
        )
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["sample_count"], 25)
        self.assertEqual(cpu["maximum"], 25)

    def test_long_offline_gaps_split_sessions_without_invalidating_baseline(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = self.make_rows(count=25, start=start, step=15)
        rows.extend(self.make_rows(
            count=25,
            start=start + timedelta(days=1),
            step=15,
        ))
        result = build_context_baselines(
            rows,
            min_samples=40,
            min_span_seconds=300,
            max_gap_seconds=30,
        )
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "ready")
        self.assertEqual(cpu["sample_count"], 50)
        self.assertEqual(cpu["session_count"], 2)
        self.assertGreater(cpu["wall_span_seconds"], 20 * 60 * 60)
        self.assertGreaterEqual(cpu["span_seconds"], 600)
        self.assertEqual(cpu["max_gap_seconds"], 15)

    def test_sparse_samples_inside_session_do_not_inflate_monitored_span(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = self.make_rows(count=20, start=start, step=300)
        result = build_context_baselines(
            rows,
            min_samples=10,
            min_span_seconds=300,
            max_gap_seconds=120,
        )
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "insufficient_span")
        self.assertEqual(cpu["span_seconds"], 0)
        self.assertEqual(cpu["session_count"], 20)

    def test_long_term_history_across_multiple_sessions_builds_reliable_baseline(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for session_index in range(4):
            rows.extend(self.make_rows(
                count=40,
                start=start + timedelta(days=session_index * 2),
                step=15,
            ))

        result = build_context_baselines(
            rows,
            min_samples=100,
            min_span_seconds=1800,
            max_gap_seconds=30,
        )
        cpu = result["contexts"]["low_load"]["metrics"]["cpu_percent"]

        self.assertEqual(cpu["status"], "ready")
        self.assertEqual(cpu["sample_count"], 160)
        self.assertEqual(cpu["session_count"], 4)
        self.assertEqual(cpu["span_seconds"], 2340)
        self.assertGreater(cpu["wall_span_seconds"], 6 * 24 * 60 * 60)
        self.assertEqual(cpu["confidence"], "high")

    def test_rejects_invalid_configuration(self):
        with self.assertRaises(ValueError):
            build_context_baselines([], min_span_seconds=float("nan"))
        with self.assertRaises(ValueError):
            build_context_baselines([], contexts=["game"])


if __name__ == "__main__":
    unittest.main()
