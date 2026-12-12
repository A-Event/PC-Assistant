import unittest
from unittest.mock import patch

from pc_assistant.stage2.history_integration import analyze_saved_history


class SavedHistoryIntegrationTests(unittest.TestCase):

    def test_runs_analytics_from_compacted_pid_identified_history(self):
        system_rows = [
            {"timestamp": "2026-01-01T00:00:00Z", "cpu_percent": 20}
        ]
        process_rows = [
            {
                "timestamp": "2026-01-01T00:00:00Z",
                "process_name": "app.exe",
                "process_pid": 123,
                "process_create_time": 1000.0,
                "memory_mb": 300,
                "cpu_percent": 5,
            }
        ]
        history_data = {
            "system_rows": system_rows,
            "process_rows": process_rows,
            "source": {
                "bucket_seconds": 300,
                "system_buckets": 1,
                "process_buckets": 1,
                "process_identity_mode": "pid_start_time",
                "lookback_seconds": 30 * 24 * 60 * 60,
            },
        }
        with patch(
            "pc_assistant.stage2.history_integration.history.get_stage2_history",
            return_value=history_data,
        ) as reader:
            result = analyze_saved_history(windows={"1h": 3600})

        reader.assert_called_once_with(
            bucket_seconds=300,
            system_limit=5000,
            process_limit=100000,
            lookback_seconds=3600,
        )
        self.assertEqual(result["source"]["process_identity_mode"], "pid_start_time")
        self.assertEqual(result["source"]["bucket_seconds"], 300)
        self.assertEqual(result["source"]["lookback_seconds"], 30 * 24 * 60 * 60)
        self.assertEqual(
            result["source"]["reference_timestamp"],
            "2026-01-01T00:00:00+00:00",
        )
        process = result["process_summaries"]["windows"]["1h"]["processes"][0]
        self.assertEqual(process["process_pid"], 123)

    def test_legacy_rows_are_reported_as_name_only(self):
        history_data = {
            "system_rows": [{"timestamp": "2026-01-01T00:00:00Z"}],
            "process_rows": [{
                "timestamp": "2026-01-01T00:00:00Z",
                "process_name": "legacy.exe",
                "memory_mb": 100,
                "cpu_percent": 2,
            }],
            "source": {
                "bucket_seconds": 300,
                "system_buckets": 1,
                "process_buckets": 1,
                "process_identity_mode": "legacy_name_only",
            },
        }
        with patch(
            "pc_assistant.stage2.history_integration.history.get_stage2_history",
            return_value=history_data,
        ):
            result = analyze_saved_history(windows={"1h": 3600})

        self.assertEqual(result["source"]["process_identity_mode"], "legacy_name_only")
        process = result["process_summaries"]["windows"]["1h"]["processes"][0]
        self.assertEqual(process["process_identity"], "name_only")
        self.assertEqual(process["process_name"], "legacy.exe")

    def test_empty_database_returns_insufficient_summaries(self):
        history_data = {
            "system_rows": [],
            "process_rows": [],
            "source": {
                "bucket_seconds": 300,
                "system_buckets": 0,
                "process_buckets": 0,
                "process_identity_mode": "no_process_data",
            },
        }
        with patch(
            "pc_assistant.stage2.history_integration.history.get_stage2_history",
            return_value=history_data,
        ):
            result = analyze_saved_history(windows={"1h": 3600})

        self.assertEqual(result["source"]["process_identity_mode"], "no_process_data")
        self.assertEqual(result["system_patterns"]["windows"]["1h"]["status"], "insufficient_data")
        self.assertEqual(result["process_summaries"]["windows"]["1h"]["processes"], [])



    def test_custom_window_requests_matching_source_lookback(self):
        history_data = {
            "system_rows": [],
            "process_rows": [],
            "source": {
                "bucket_seconds": 300,
                "system_buckets": 0,
                "process_buckets": 0,
                "process_identity_mode": "no_process_data",
                "lookback_seconds": 30 * 24 * 60 * 60,
            },
        }
        with patch(
            "pc_assistant.stage2.history_integration.history.get_stage2_history",
            return_value=history_data,
        ) as reader:
            result = analyze_saved_history(
                windows={"30d": 30 * 24 * 60 * 60}
            )

        reader.assert_called_once_with(
            bucket_seconds=300,
            system_limit=5000,
            process_limit=100000,
            lookback_seconds=30 * 24 * 60 * 60,
        )
        self.assertEqual(
            result["source"]["lookback_seconds"],
            30 * 24 * 60 * 60,
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)
