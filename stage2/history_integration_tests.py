import unittest
from unittest.mock import patch

from pc_assistant.stage2.history_integration import analyze_saved_history


class SavedHistoryIntegrationTests(unittest.TestCase):

    def test_prefers_pid_identified_process_history(self):
        system_rows = [
            {"timestamp": "2026-01-01T00:00:00+00:00", "cpu_percent": 20}
        ]
        process_rows = [
            {
                "timestamp": "2026-01-01T00:00:00+00:00",
                "process_name": "app.exe",
                "process_pid": 123,
                "process_create_time": 1000.0,
                "memory_mb": 300,
                "cpu_percent": 5,
            }
        ]
        with patch(
            "pc_assistant.stage2.history_integration.history.get_history",
            return_value=system_rows,
        ), patch(
            "pc_assistant.stage2.history_integration.history.get_process_instance_history",
            return_value=process_rows,
        ) as instance_reader, patch(
            "pc_assistant.stage2.history_integration.history.get_process_history"
        ) as legacy_reader:
            result = analyze_saved_history(windows={"1h": 3600})

        self.assertEqual(result["source"]["process_identity_mode"], "pid_start_time")
        self.assertEqual(result["source"]["process_samples"], 1)
        instance_reader.assert_called_once()
        legacy_reader.assert_not_called()
        process = result["process_summaries"]["windows"]["1h"]["processes"][0]
        self.assertEqual(process["process_pid"], 123)

    def test_falls_back_to_legacy_rows_when_no_instance_data_exists(self):
        system_rows = [{"timestamp": "2026-01-01T00:00:00+00:00"}]
        legacy_rows = [{
            "timestamp": "2026-01-01T00:00:00+00:00",
            "process_name": "legacy.exe",
            "memory_mb": 100,
            "cpu_percent": 2,
        }]
        with patch(
            "pc_assistant.stage2.history_integration.history.get_history",
            return_value=system_rows,
        ), patch(
            "pc_assistant.stage2.history_integration.history.get_process_instance_history",
            return_value=[],
        ), patch(
            "pc_assistant.stage2.history_integration.history.get_process_history",
            return_value=legacy_rows,
        ):
            result = analyze_saved_history(windows={"1h": 3600})

        self.assertEqual(result["source"]["process_identity_mode"], "legacy_name_only")
        process = result["process_summaries"]["windows"]["1h"]["processes"][0]
        self.assertEqual(process["process_identity"], "name_only")
        self.assertEqual(process["process_name"], "legacy.exe")

    def test_empty_database_returns_insufficient_summaries(self):
        with patch(
            "pc_assistant.stage2.history_integration.history.get_history",
            return_value=[],
        ), patch(
            "pc_assistant.stage2.history_integration.history.get_process_instance_history",
            return_value=[],
        ), patch(
            "pc_assistant.stage2.history_integration.history.get_process_history",
            return_value=[],
        ):
            result = analyze_saved_history(windows={"1h": 3600})

        self.assertEqual(result["source"]["process_identity_mode"], "no_process_data")
        self.assertEqual(result["system_patterns"]["windows"]["1h"]["status"], "insufficient_data")
        self.assertEqual(result["process_summaries"]["windows"]["1h"]["processes"], [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
