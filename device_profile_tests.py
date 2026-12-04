import unittest

from pc_assistant.device_profile import build_device_profile, format_device_profile


class DeviceProfileTests(unittest.TestCase):
    def test_builds_device_facts_and_personal_baseline(self):
        facts = {
            "os": "Windows",
            "os_version": "test-version",
            "architecture": "AMD64",
            "processor": "Test CPU",
            "cpu_cores": 6,
            "cpu_threads": 12,
            "ram_total_gb": 16.0,
            "system_drive": "D:\\",
            "disk_total_gb": 500.0,
            "disk_free_gb": 120.0,
        }
        samples = [
            {"cpu_percent": cpu, "ram_percent": ram}
            for cpu, ram in [(10, 40), (20, 42), (30, 44), (40, 46), (50, 48)]
        ]

        profile = build_device_profile(
            {"mode": "gaming"},
            samples=samples,
            facts=facts,
        )

        self.assertEqual(profile["processor"], "Test CPU")
        self.assertEqual(profile["cpu_threads"], 12)
        self.assertEqual(profile["ram_total_gb"], 16.0)
        self.assertEqual(profile["baseline_cpu_percent"], 30)
        self.assertEqual(profile["baseline_ram_percent"], 44)
        self.assertEqual(profile["profile_mode"], "gaming")

    def test_insufficient_samples_do_not_invent_baseline(self):
        profile = build_device_profile(
            {"mode": "normal"},
            samples=[{"cpu_percent": 20, "ram_percent": 40}],
            facts={"ram_total_gb": 8},
        )
        self.assertIsNone(profile["baseline_cpu_percent"])
        self.assertIsNone(profile["baseline_ram_percent"])

    def test_invalid_samples_are_ignored(self):
        profile = build_device_profile(
            samples=[
                {"cpu_percent": float("nan"), "ram_percent": 50},
                {"cpu_percent": 20, "ram_percent": 150},
                {"cpu_percent": 20, "ram_percent": 55},
                {"cpu_percent": 30, "ram_percent": 60},
                {"cpu_percent": 40, "ram_percent": 70},
                {"cpu_percent": 50, "ram_percent": 80},
                {"cpu_percent": 60, "ram_percent": 90},
            ],
            facts={},
        )
        self.assertEqual(profile["baseline_cpu_percent"], 40)
        self.assertEqual(profile["baseline_ram_percent"], 70)

    def test_formatter_handles_missing_profile(self):
        self.assertIn("недоступен", format_device_profile(None).lower())


if __name__ == "__main__":
    unittest.main()
