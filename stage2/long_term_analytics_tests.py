import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage2.long_term_analytics import (
    analyze_metric_history,
    analyze_process_history,
    analyze_system_history,
)


class LongTermAnalyticsTests(unittest.TestCase):

    def make_rows(self, values, start=None, step_seconds=10, key="cpu_percent"):
        start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        return [
            {
                "timestamp": (start + timedelta(seconds=index * step_seconds)).isoformat(),
                key: value,
            }
            for index, value in enumerate(values)
        ]

    def test_requires_enough_samples(self):
        result = analyze_metric_history(
            self.make_rows([10, 20, 30, 40, 50]),
            "cpu_percent",
            windows={"test": 60},
        )

        self.assertEqual(
            result["windows"]["test"]["status"],
            "insufficient_data",
        )

    def test_detects_sustained_rise_across_time_window(self):
        values = [20, 21, 19, 20, 21, 22, 30, 31, 32, 33, 34, 35]
        result = analyze_metric_history(
            self.make_rows(values, step_seconds=10),
            "cpu_percent",
            windows={"2m": 120},
            threshold=5,
        )

        window = result["windows"]["2m"]
        self.assertEqual(window["status"], "rising")
        self.assertGreater(window["change"], 5)
        self.assertGreaterEqual(window["coverage_ratio"], 0.8)

    def test_stable_metric_is_not_mislabeled_as_rising(self):
        result = analyze_metric_history(
            self.make_rows([40, 41, 39, 40, 41, 39, 40, 41, 39, 40]),
            "cpu_percent",
            windows={"2m": 120},
            threshold=5,
        )

        self.assertEqual(result["windows"]["2m"]["status"], "stable")

    def test_insufficient_coverage_is_reported_separately(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = self.make_rows(
            [10, 11, 12, 13, 14, 15, 16, 17],
            start=start,
            step_seconds=2,
        )
        result = analyze_metric_history(
            rows,
            "cpu_percent",
            windows={"1h": 3600},
        )

        self.assertEqual(
            result["windows"]["1h"]["status"],
            "insufficient_coverage",
        )

    def test_out_of_order_rows_are_sorted(self):
        rows = self.make_rows([10, 11, 12, 13, 14, 15, 16, 17])
        rows.reverse()

        result = analyze_metric_history(
            rows,
            "cpu_percent",
            windows={"2m": 120},
            threshold=2,
        )

        self.assertEqual(result["windows"]["2m"]["status"], "rising")
        self.assertEqual(result["valid_samples"], 8)

    def test_duplicate_timestamps_keep_last_observation(self):
        timestamp = "2026-01-01T00:00:00+00:00"
        rows = [
            {"timestamp": timestamp, "cpu_percent": 10},
            {"timestamp": timestamp, "cpu_percent": 90},
        ]

        result = analyze_metric_history(
            rows,
            "cpu_percent",
            windows={"1m": 60},
        )

        self.assertEqual(result["valid_samples"], 1)
        self.assertEqual(
            result["windows"]["1m"]["status"],
            "insufficient_data",
        )

    def test_invalid_and_non_finite_measurements_are_ignored(self):
        rows = self.make_rows([10, 11, 12, 13, 14, 15, 16, 17])
        rows.extend([
            {"timestamp": "not-a-date", "cpu_percent": 99},
            {"timestamp": "2026-01-02T00:00:00+00:00", "cpu_percent": float("nan")},
            {"timestamp": "2026-01-02T00:00:00+00:00", "cpu_percent": None},
        ])

        result = analyze_metric_history(
            rows,
            "cpu_percent",
            windows={"2m": 120},
            threshold=2,
        )

        self.assertEqual(result["valid_samples"], 8)
        self.assertEqual(result["windows"]["2m"]["status"], "rising")

    def test_old_samples_are_excluded_from_shorter_window(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = self.make_rows(
            [10, 11, 12, 13, 14, 15, 16, 17, 18, 19],
            start=start,
            step_seconds=60,
        )

        result = analyze_metric_history(
            rows,
            "cpu_percent",
            windows={"2m": 120, "15m": 900},
        )

        self.assertLess(
            result["windows"]["2m"]["samples"],
            result["windows"]["15m"]["samples"],
        )

    def test_system_analysis_returns_each_saved_metric(self):
        rows = []
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for index in range(10):
            rows.append({
                "timestamp": (start + timedelta(seconds=index * 10)).isoformat(),
                "cpu_percent": 20 + index,
                "ram_percent": 50 + index,
                "ram_available_gb": 8 - index * 0.2,
                "disk_percent": 40,
                "disk_free_gb": 300 - index,
            })

        result = analyze_system_history(
            rows,
            windows={"2m": 120},
        )

        self.assertEqual(
            set(result),
            {
                "cpu_percent",
                "ram_percent",
                "ram_available_gb",
                "disk_percent",
                "disk_free_gb",
            },
        )
        self.assertEqual(
            result["cpu_percent"]["windows"]["2m"]["status"],
            "rising",
        )

    def test_process_analysis_filters_by_name_and_tracks_resources(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for index, memory in enumerate([100, 105, 110, 115, 130, 145, 160, 175]):
            timestamp = (start + timedelta(seconds=index * 10)).isoformat()
            rows.append({
                "timestamp": timestamp,
                "process_name": "sample.exe",
                "memory_mb": memory,
                "cpu_percent": 2 + index * 2,
            })
            rows.append({
                "timestamp": timestamp,
                "process_name": "other.exe",
                "memory_mb": 900,
                "cpu_percent": 80,
            })

        result = analyze_process_history(
            rows,
            "sample.exe",
            windows={"2m": 120},
        )

        self.assertEqual(result["observations"], 8)
        self.assertEqual(
            result["memory"]["windows"]["2m"]["status"],
            "rising",
        )
        self.assertEqual(
            result["cpu"]["windows"]["2m"]["status"],
            "rising",
        )

    def test_empty_process_history_is_safe(self):
        result = analyze_process_history(
            [],
            "missing.exe",
            windows={"1h": 3600},
        )

        self.assertEqual(result["observations"], 0)
        self.assertEqual(
            result["memory"]["windows"]["1h"]["status"],
            "insufficient_data",
        )

    def test_rejects_invalid_window_configuration(self):
        with self.assertRaises(ValueError):
            analyze_metric_history(
                self.make_rows([1, 2, 3, 4, 5, 6]),
                "cpu_percent",
                windows={},
            )

        with self.assertRaises(ValueError):
            analyze_metric_history(
                self.make_rows([1, 2, 3, 4, 5, 6]),
                "cpu_percent",
                windows={"bad": -1},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
