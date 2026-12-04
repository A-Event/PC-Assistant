import unittest
from datetime import datetime, timedelta, timezone

from pc_assistant.stage2.process_summaries import summarize_process_history


class ProcessSummaryTests(unittest.TestCase):

    def test_summaries_rank_processes_and_detect_recurring_usage(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(6):
            timestamp = (start + timedelta(hours=index * 3)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.extend([
                {
                    "timestamp": timestamp,
                    "process_name": "heavy.exe",
                    "memory_mb": 700 + index * 5,
                    "cpu_percent": 28 + index,
                },
                {
                    "timestamp": timestamp,
                    "process_name": "light.exe",
                    "memory_mb": 180 + index,
                    "cpu_percent": 4 + index,
                },
            ])

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        window = result["windows"]["24h"]
        self.assertEqual(window["status"], "available")
        self.assertEqual(window["processes_observed"], 2)
        self.assertEqual(window["rankings"]["cpu"][0]["process_name"], "heavy.exe")
        self.assertEqual(window["rankings"]["memory"][0]["process_name"], "heavy.exe")

        heavy = next(
            item for item in window["processes"]
            if item["process_name"] == "heavy.exe"
        )
        self.assertEqual(heavy["recorded_snapshot_ratio"], 1.0)
        self.assertTrue(heavy["cpu"]["statistics"]["high_usage"]["recurring"])
        self.assertTrue(heavy["memory"]["statistics"]["high_usage"]["recurring"])

    def test_single_high_usage_bucket_is_not_recurring(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        offsets = [0, 600, 1200, 3 * 3600, 9 * 3600, 15 * 3600]
        system_rows = []
        process_rows = []
        for index, offset in enumerate(offsets):
            timestamp = (start + timedelta(seconds=offset)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.append({
                "timestamp": timestamp,
                "process_name": "burst.exe",
                "memory_mb": 700 if index < 3 else 200,
                "cpu_percent": 35 if index < 3 else 5,
            })

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        burst = result["windows"]["24h"]["processes"][0]
        self.assertFalse(burst["cpu"]["statistics"]["high_usage"]["recurring"])
        self.assertFalse(burst["memory"]["statistics"]["high_usage"]["recurring"])

    def test_missing_process_rows_are_not_treated_as_zero(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(8):
            timestamp = (start + timedelta(hours=index * 2)).isoformat()
            system_rows.append({"timestamp": timestamp})
            if index % 2 == 0:
                process_rows.append({
                    "timestamp": timestamp,
                    "process_name": "intermittent.exe",
                    "memory_mb": 300,
                    "cpu_percent": 8,
                })

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
            min_samples=4,
        )
        process = result["windows"]["24h"]["processes"][0]
        self.assertEqual(process["recorded_snapshot_ratio"], 0.5)
        self.assertEqual(process["memory"]["statistics"]["samples"], 4)
        self.assertFalse(process["memory"]["statistics"]["high_usage"]["recurring"])

    def test_stale_process_rows_are_excluded_from_current_window(self):
        now = datetime(2026, 1, 3, tzinfo=timezone.utc)
        system_rows = [
            {"timestamp": (now - timedelta(hours=index)).isoformat()}
            for index in range(6)
        ]
        process_rows = [
            {
                "timestamp": (now - timedelta(days=4, hours=index)).isoformat(),
                "process_name": "old.exe",
                "memory_mb": 900,
                "cpu_percent": 40,
            }
            for index in range(6)
        ]
        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        old = result["windows"]["24h"]["processes"][0]
        self.assertEqual(old["observations"], 0)
        self.assertEqual(old["memory"]["statistics"]["status"], "insufficient_data")
        self.assertEqual(old["recorded_snapshot_ratio"], 0.0)

    def test_irregular_sampling_with_large_gap_keeps_low_confidence(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        offsets = [index * 5 for index in range(6)]
        offsets.extend(975 + index * 5 for index in range(6))
        system_rows = []
        process_rows = []
        for index, offset in enumerate(offsets):
            timestamp = (start + timedelta(seconds=offset)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.append({
                "timestamp": timestamp,
                "process_name": "irregular.exe",
                "memory_mb": 300 + index * 10,
                "cpu_percent": 10 + index * 2,
            })

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"custom": 1000},
            min_samples=12,
        )
        process = result["windows"]["custom"]["processes"][0]
        self.assertEqual(process["cpu"]["trend"]["confidence"], "low")
        self.assertGreater(process["cpu"]["trend"]["max_gap_seconds"], 900)

    def test_same_process_name_with_different_pids_stays_separate(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(6):
            timestamp = (start + timedelta(hours=index * 3)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.extend([
                {
                    "timestamp": timestamp,
                    "process_name": "worker.exe",
                    "process_pid": 111,
                    "process_create_time": 1000.0,
                    "memory_mb": 250 + index,
                    "cpu_percent": 10 + index,
                },
                {
                    "timestamp": timestamp,
                    "process_name": "worker.exe",
                    "process_pid": 222,
                    "process_create_time": 2000.0,
                    "memory_mb": 750 + index,
                    "cpu_percent": 40 + index,
                },
            ])

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        processes = result["windows"]["24h"]["processes"]
        self.assertEqual(len(processes), 2)
        self.assertEqual({item["process_pid"] for item in processes}, {111, 222})
        self.assertEqual(
            result["windows"]["24h"]["rankings"]["cpu"][0]["process_pid"],
            222,
        )
        self.assertTrue(all(
            item["process_identity"] == "pid_start_time"
            for item in processes
        ))

    def test_pid_reuse_with_new_start_time_creates_new_identity(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(6):
            timestamp = (start + timedelta(hours=index * 3)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.append({
                "timestamp": timestamp,
                "process_name": "reused.exe",
                "process_pid": 123,
                "process_create_time": 1000.0 if index < 3 else 9000.0,
                "memory_mb": 300 if index < 3 else 900,
                "cpu_percent": 8 if index < 3 else 55,
            })

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        processes = result["windows"]["24h"]["processes"]
        self.assertEqual(len(processes), 2)
        self.assertEqual(
            {item["process_create_time"] for item in processes},
            {1000.0, 9000.0},
        )
        self.assertEqual(
            {item["process_pid"] for item in processes},
            {123},
        )

    def test_legacy_name_only_rows_do_not_merge_with_pid_rows(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(6):
            timestamp = (start + timedelta(hours=index * 3)).isoformat()
            system_rows.append({"timestamp": timestamp})
            process_rows.extend([
                {
                    "timestamp": timestamp,
                    "process_name": "mixed.exe",
                    "memory_mb": 200,
                    "cpu_percent": 5,
                },
                {
                    "timestamp": timestamp,
                    "process_name": "mixed.exe",
                    "process_pid": 999,
                    "process_create_time": 1234.0,
                    "memory_mb": 800,
                    "cpu_percent": 35,
                },
            ])

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
        )
        processes = result["windows"]["24h"]["processes"]
        self.assertEqual(len(processes), 2)
        self.assertEqual(
            {item["process_identity"] for item in processes},
            {"name_only", "pid_start_time"},
        )

    def test_invalid_rows_and_empty_history_are_safe(self):
        result = summarize_process_history(
            [{"timestamp": "not-a-timestamp"}],
            [
                {"timestamp": "invalid", "process_name": "bad.exe", "cpu_percent": 99},
                {"timestamp": "2026-01-01T00:00:00Z", "process_name": "", "cpu_percent": 10},
            ],
            windows={"1h": 3600},
        )
        self.assertEqual(result["process_count"], 0)
        self.assertEqual(result["windows"]["1h"]["status"], "insufficient_data")
        self.assertEqual(result["windows"]["1h"]["rankings"]["cpu"], [])

    def test_thresholds_and_top_n_are_configurable(self):
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        system_rows = []
        process_rows = []
        for index in range(6):
            timestamp = (start + timedelta(hours=index * 3)).isoformat()
            system_rows.append({"timestamp": timestamp})
            for name, cpu in [("a.exe", 12), ("b.exe", 45)]:
                process_rows.append({
                    "timestamp": timestamp,
                    "process_name": name,
                    "memory_mb": 250,
                    "cpu_percent": cpu,
                })

        result = summarize_process_history(
            system_rows,
            process_rows,
            windows={"24h": 24 * 60 * 60},
            cpu_high_threshold=10,
            memory_high_threshold_mb=200,
            top_n=1,
        )
        window = result["windows"]["24h"]
        self.assertEqual(len(window["rankings"]["cpu"]), 1)
        self.assertEqual(window["rankings"]["cpu"][0]["process_name"], "b.exe")
        self.assertTrue(window["rankings"]["cpu"][0]["high_usage"]["recurring"])
        self.assertTrue(window["rankings"]["memory"][0]["high_usage"]["recurring"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
