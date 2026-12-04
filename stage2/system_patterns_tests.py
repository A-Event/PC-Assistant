import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage2.system_patterns import summarize_system_history


class SystemPatternTests(unittest.TestCase):

    def make_rows(self, values, start=None, step_seconds=600):
        start = start or datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = []
        for index, value in enumerate(values):
            timestamp = (start + timedelta(seconds=index * step_seconds)).isoformat()
            rows.append({
                "timestamp": timestamp,
                "cpu_percent": value,
                "ram_percent": 50.0,
                "ram_available_gb": 8.0,
                "disk_percent": 50.0,
                "disk_free_gb": 200.0,
            })
        return rows

    def test_detects_high_cpu_repeated_across_independent_buckets(self):
        values = [90, 92, 40, 45, 91, 94, 40, 42, 89, 90, 38, 40]
        rows = self.make_rows(values, step_seconds=2 * 3600)
        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "available")
        self.assertTrue(cpu["recurring"])
        self.assertGreaterEqual(cpu["condition_buckets"], 2)

    def test_high_values_inside_one_bucket_are_not_recurring(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        offsets = [0, 600, 1200, 3 * 3600, 6 * 3600, 9 * 3600, 12 * 3600, 15 * 3600]
        rows = []
        for index, offset in enumerate(offsets):
            timestamp = (start + timedelta(seconds=offset)).isoformat()
            rows.append({
                "timestamp": timestamp,
                "cpu_percent": 95 if index < 3 else 30,
                "ram_percent": 40,
                "ram_available_gb": 8,
                "disk_percent": 40,
                "disk_free_gb": 100,
            })

        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "available")
        self.assertFalse(cpu["recurring"])
        self.assertEqual(cpu["condition_buckets"], 1)

    def test_detects_low_available_ram_with_lte_threshold(self):
        rows = self.make_rows([20] * 12, step_seconds=2 * 3600)
        for index, row in enumerate(rows):
            row["ram_available_gb"] = 0.5 if index in (0, 1, 6, 7) else 4.0

        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        ram = result["windows"]["24h"]["metrics"]["ram_available_gb"]
        self.assertEqual(ram["operator"], "lte")
        self.assertTrue(ram["recurring"])

    def test_insufficient_temporal_coverage_does_not_claim_recurrence(self):
        rows = self.make_rows([95, 96, 97, 30, 40, 50], step_seconds=2)
        result = summarize_system_history(rows, windows={"1h": 3600})
        cpu = result["windows"]["1h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["status"], "insufficient_coverage")
        self.assertIsNone(cpu["recurring"])

    def test_one_high_sample_is_not_enough(self):
        rows = self.make_rows([95] + [30] * 11, step_seconds=2 * 3600)
        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["condition_samples"], 1)
        self.assertFalse(cpu["recurring"])

    def test_sparse_missing_metrics_are_not_counted_as_zero(self):
        rows = self.make_rows([40] * 12, step_seconds=2 * 3600)
        for row in rows:
            row["ram_available_gb"] = None

        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        ram = result["windows"]["24h"]["metrics"]["ram_available_gb"]
        self.assertEqual(ram["samples"], 0)
        self.assertEqual(ram["status"], "insufficient_data")
        self.assertIsNone(ram["recurring"])

    def test_custom_threshold_is_respected(self):
        rows = self.make_rows([75] * 12, step_seconds=2 * 3600)
        result = summarize_system_history(
            rows,
            windows={"24h": 24 * 3600},
            thresholds={"cpu_percent": {"operator": "gte", "value": 70}},
        )
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["threshold"], 70)
        self.assertTrue(cpu["recurring"])

    def test_invalid_rows_and_duplicate_timestamps_are_handled(self):
        rows = self.make_rows([30, 40, 50, 60, 70, 80], step_seconds=4 * 3600)
        rows.extend([
            {"timestamp": "not-a-date", "cpu_percent": 100},
            {"timestamp": rows[-1]["timestamp"], "cpu_percent": 90},
        ])
        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["samples"], 6)
        self.assertEqual(cpu["peak"], 90)

    def test_reference_timestamp_is_shared_and_old_data_is_excluded(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        rows = self.make_rows([95] * 6, start=start, step_seconds=60)
        latest = datetime(2026, 1, 5, tzinfo=timezone.utc)
        rows.append({
            "timestamp": latest.isoformat(),
            "cpu_percent": 20,
            "ram_percent": 50,
            "ram_available_gb": 8,
            "disk_percent": 50,
            "disk_free_gb": 100,
        })
        result = summarize_system_history(rows, windows={"24h": 24 * 3600})
        cpu = result["windows"]["24h"]["metrics"]["cpu_percent"]
        self.assertEqual(cpu["samples"], 1)
        self.assertEqual(cpu["status"], "insufficient_data")
        self.assertEqual(result["reference_timestamp"], latest.isoformat())

    def test_empty_history_and_invalid_configuration_are_safe(self):
        empty = summarize_system_history([], windows={"1h": 3600})
        self.assertEqual(empty["windows"]["1h"]["status"], "insufficient_data")

        with self.assertRaises(ValueError):
            summarize_system_history(self.make_rows([1] * 6), windows={})
        with self.assertRaises(ValueError):
            summarize_system_history(
                self.make_rows([1] * 6),
                thresholds={"not_a_metric": {"operator": "gte", "value": 1}},
            )
        with self.assertRaises(ValueError):
            summarize_system_history(
                self.make_rows([1] * 6),
                thresholds={"cpu_percent": {"operator": "equals", "value": 1}},
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
