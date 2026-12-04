import unittest

from pc_assistant.analytics import format_trend, summarize_system_history


class AnalyticsTests(unittest.TestCase):
    def test_summarize_returns_cpu_ram_and_disk_trends(self):
        rows = [
            {
                "cpu_percent": 10 + index * 3,
                "ram_percent": 40 + index * 2,
                "disk_percent": 50,
            }
            for index in range(8)
        ]
        result = summarize_system_history(rows)

        self.assertEqual(result["sample_count"], 8)
        self.assertEqual(result["cpu"]["status"], "rising")
        self.assertEqual(result["ram"]["status"], "rising")
        self.assertEqual(result["disk"]["status"], "stable")
        self.assertEqual(result["latest"], rows[-1])

    def test_invalid_values_are_ignored_by_trend_calculator(self):
        rows = [
            {"cpu_percent": 20, "ram_percent": 50, "disk_percent": 40},
            {"cpu_percent": None, "ram_percent": "bad", "disk_percent": 40},
            {"cpu_percent": 25, "ram_percent": 55, "disk_percent": 40},
            {"cpu_percent": 30, "ram_percent": 60, "disk_percent": 40},
            {"cpu_percent": 35, "ram_percent": 65, "disk_percent": 40},
            {"cpu_percent": 40, "ram_percent": 70, "disk_percent": 40},
        ]
        summary = summarize_system_history(rows)
        self.assertEqual(summary["cpu"]["status"], "rising")
        self.assertEqual(summary["ram"]["status"], "rising")

    def test_empty_history_is_safe(self):
        summary = summarize_system_history([])
        self.assertEqual(summary["sample_count"], 0)
        self.assertEqual(summary["cpu"]["status"], "insufficient_data")
        self.assertIn("недостаточно", format_trend("CPU", summary["cpu"]))


if __name__ == "__main__":
    unittest.main()
