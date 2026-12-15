import unittest

from pc_assistant.stage3.device_profile import (
    build_hardware_profile,
    format_hardware_profile,
)


class HardwareProfileTests(unittest.TestCase):
    def test_normalizes_available_hardware_facts(self):
        profile = build_hardware_profile({
            "os": "Windows",
            "os_version": "11-test",
            "architecture": "AMD64",
            "processor": "Test CPU",
            "cpu_cores": 4,
            "cpu_threads": 8,
            "cpu_frequency_mhz": 3200,
            "ram_total_gb": 16,
            "ram_available_gb": 7,
            "gpu_name": "Test GPU",
            "gpu_memory_gb": 8,
            "gpu_driver_version": "test-driver",
            "system_drive": "D:\\",
            "disk_total_gb": 500,
            "disk_free_gb": 125,
        })

        self.assertEqual(profile["schema_version"], 1)
        self.assertEqual(profile["cpu"]["physical_cores"], 4)
        self.assertEqual(profile["cpu"]["logical_threads"], 8)
        self.assertEqual(profile["memory"]["total_gb"], 16)
        self.assertEqual(profile["gpu"]["model"], "Test GPU")
        self.assertEqual(profile["system_disk"]["used_percent"], 75)
        self.assertTrue(profile["capabilities"]["gpu_memory"])

    def test_unknown_or_impossible_values_remain_unknown(self):
        profile = build_hardware_profile({
            "cpu_cores": -2,
            "cpu_threads": 3.5,
            "ram_total_gb": 8,
            "ram_available_gb": 9,
            "disk_total_gb": 100,
            "disk_free_gb": 150,
            "gpu_memory_gb": float("nan"),
        })

        self.assertIsNone(profile["cpu"]["physical_cores"])
        self.assertIsNone(profile["cpu"]["logical_threads"])
        self.assertIsNone(profile["memory"]["available_gb"])
        self.assertIsNone(profile["system_disk"]["free_gb"])
        self.assertIsNone(profile["gpu"]["memory_gb"])
        self.assertFalse(profile["capabilities"]["gpu_memory"])

    def test_formatter_handles_unknown_fields(self):
        text = format_hardware_profile(build_hardware_profile({}))
        self.assertIn("не определена", text.lower())
        self.assertIn("Не определена", text)

    def test_invalid_facts_object_is_safe(self):
        profile = build_hardware_profile(None)
        self.assertEqual(profile["platform"]["os"], "Неизвестно")


if __name__ == "__main__":
    unittest.main()
