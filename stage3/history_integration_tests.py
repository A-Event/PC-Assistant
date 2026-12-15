import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from pc_assistant.stage3.history_integration import analyze_saved_device_context


class DeviceContextHistoryIntegrationTests(unittest.TestCase):
    def make_rows(self, count=70):
        rows = []
        for index in range(count):
            minute, offset = divmod(index * 5, 60)
            rows.append({
                "timestamp": f"2026-01-01T00:{minute:02d}:{offset:02d}+00:00",
                "load_context": "low_load",
                "confidence": "medium",
                "tracker_status": "stable",
                "sample_count": 240,
                "coverage_ratio": 0.98,
                "max_gap_seconds": 0.25,
                "cpu_percent": 5 + index % 4,
                "ram_percent": 40 + index % 3,
                "ram_available_gb": 8.0,
                "disk_used_percent": 50.0,
                "disk_free_gb": 250.0,
            })
        return rows

    def test_uses_persisted_history_for_baselines_and_current_comparison(self):
        rows = self.make_rows()
        with patch(
            "pc_assistant.stage3.history_integration.history.get_device_context_history",
            return_value=rows,
        ) as reader:
            latest = datetime.fromisoformat(rows[-1]["timestamp"])
            result = analyze_saved_device_context(
                {"processor": "Test CPU"},
                limit=1234,
                lookback_seconds=3600,
                now=latest + timedelta(seconds=10),
            )
        reader.assert_called_once_with(limit=1234, lookback_seconds=3600)
        self.assertEqual(result["source"]["samples"], 70)
        self.assertEqual(result["source"]["classified_samples"], 70)
        self.assertEqual(result["source"]["history_status"], "fresh")
        self.assertEqual(result["baselines"]["contexts"]["low_load"]["status"], "ready")
        self.assertIn("cpu_percent", result["comparison"]["metrics"])

    def test_sparse_15_second_persistence_can_classify_context(self):
        rows = self.make_rows(count=4)
        start = datetime(2026, 1, 1, tzinfo=timezone.utc)
        for index, row in enumerate(rows):
            row["timestamp"] = (
                start + timedelta(seconds=index * 15)
            ).isoformat()

        latest = datetime.fromisoformat(rows[-1]["timestamp"])
        with patch(
            "pc_assistant.stage3.history_integration.history.get_device_context_history",
            return_value=rows,
        ):
            result = analyze_saved_device_context(
                {},
                now=latest + timedelta(seconds=10),
            )

        self.assertEqual(result["source"]["history_status"], "fresh")
        self.assertEqual(result["load_context"]["status"], "classified")
        self.assertEqual(result["load_context"]["context"], "low_load")
        self.assertEqual(result["load_context"]["samples"], 4)

    def test_stale_history_keeps_baselines_but_withholds_current_comparison(self):
        rows = self.make_rows()
        latest = datetime.fromisoformat(rows[-1]["timestamp"])
        with patch(
            "pc_assistant.stage3.history_integration.history.get_device_context_history",
            return_value=rows,
        ):
            result = analyze_saved_device_context(
                {"processor": "Test CPU"},
                now=latest + timedelta(minutes=10),
            )

        self.assertEqual(result["source"]["history_status"], "stale")
        self.assertGreater(result["source"]["latest_age_seconds"], 45)
        self.assertEqual(result["load_context"]["context"], "unknown")
        self.assertEqual(
            result["baselines"]["contexts"]["low_load"]["status"],
            "ready",
        )
        self.assertEqual(
            result["comparison"]["metrics"]["cpu_percent"]["status"],
            "unavailable",
        )

    def test_invalid_now_timestamp_is_rejected(self):
        with patch(
            "pc_assistant.stage3.history_integration.history.get_device_context_history",
            return_value=[],
        ):
            with self.assertRaises(ValueError):
                analyze_saved_device_context({}, now="not-a-timestamp")

    def test_empty_history_returns_learning_state(self):
        with patch(
            "pc_assistant.stage3.history_integration.history.get_device_context_history",
            return_value=[],
        ):
            result = analyze_saved_device_context({})
        self.assertEqual(result["source"]["samples"], 0)
        self.assertEqual(result["source"]["history_status"], "empty")
        self.assertEqual(result["load_context"]["context"], "unknown")
        self.assertEqual(
            result["comparison"]["metrics"]["cpu_percent"]["status"],
            "unavailable",
        )


if __name__ == "__main__":
    unittest.main()
