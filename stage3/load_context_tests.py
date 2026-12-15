import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage3.load_context import classify_load_context


class LoadContextTests(unittest.TestCase):
    def make_rows(self, cpu_values, ram_values=None, start=None, step=15):
        start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        ram_values = ram_values or [45] * len(cpu_values)
        return [
            {
                "timestamp": (start + timedelta(seconds=index * step)).isoformat(),
                "cpu_percent": cpu,
                "ram_percent": ram_values[index],
            }
            for index, cpu in enumerate(cpu_values)
        ]

    def test_classifies_sustained_low_load(self):
        result = classify_load_context(
            self.make_rows([3, 5, 6, 4, 5, 7], [40, 41, 42, 40, 43, 42]),
            window_seconds=90,
        )
        self.assertEqual(result["context"], "low_load")
        self.assertEqual(result["status"], "classified")

    def test_classifies_sustained_high_cpu_load(self):
        result = classify_load_context(
            self.make_rows([70, 75, 80, 72, 78, 76], [60, 61, 62, 60, 63, 62]),
            window_seconds=90,
        )
        self.assertEqual(result["context"], "high_load")

    def test_high_memory_pressure_is_not_mislabeled_as_idle(self):
        result = classify_load_context(
            self.make_rows([4, 5, 6, 5, 4, 5], [92, 93, 91, 94, 92, 93]),
            window_seconds=90,
        )
        self.assertEqual(result["context"], "high_load")

    def test_returns_unknown_for_insufficient_samples(self):
        result = classify_load_context(
            self.make_rows([5, 7], [40, 41]),
            window_seconds=90,
        )
        self.assertEqual(result["context"], "unknown")
        self.assertEqual(result["confidence"], "none")

    def test_returns_unknown_for_low_window_coverage(self):
        result = classify_load_context(
            self.make_rows([5, 7, 8, 6, 5], [40, 41, 42, 40, 43], step=2),
            window_seconds=120,
        )
        self.assertEqual(result["status"], "insufficient_coverage")
        self.assertEqual(result["context"], "unknown")

    def test_duplicate_timestamps_keep_last_valid_observation(self):
        stamp = "2026-01-01T00:00:00Z"
        rows = [
            {"timestamp": stamp, "cpu_percent": 4, "ram_percent": 40},
            {"timestamp": stamp, "cpu_percent": 75, "ram_percent": 70},
        ]
        result = classify_load_context(rows, window_seconds=60, min_samples=3)
        self.assertEqual(result["samples"], 1)
        self.assertEqual(result["context"], "unknown")

    def test_ignores_malformed_and_non_finite_samples(self):
        rows = self.make_rows([5, 6, 7, 5, 4, 6], [40, 41, 42, 40, 43, 42])
        rows.extend([
            {"timestamp": "not-a-date", "cpu_percent": 99, "ram_percent": 99},
            {"timestamp": "2026-01-01T02:00:00Z", "cpu_percent": float("nan"), "ram_percent": 30},
        ])
        result = classify_load_context(rows, window_seconds=90)
        self.assertEqual(result["samples"], 6)
        self.assertEqual(result["context"], "low_load")

    def test_rejects_invalid_thresholds(self):
        with self.assertRaises(ValueError):
            classify_load_context([], thresholds={"high_cpu_median_min": 101})


if __name__ == "__main__":
    unittest.main()
