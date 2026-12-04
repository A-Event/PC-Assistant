import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pc_assistant.system_info import get_system_info, resolve_system_drive


class SystemInfoTests(unittest.TestCase):
    def test_windows_system_drive_from_environment(self):
        self.assertEqual(
            resolve_system_drive("D:", "C:", "nt"),
            "D:\\",
        )

    def test_windows_home_drive_fallback(self):
        self.assertEqual(
            resolve_system_drive(None, "E:", "nt"),
            "E:\\",
        )

    def test_windows_default_drive_fallback(self):
        self.assertEqual(resolve_system_drive(None, None, "nt"), "C:\\")

    def test_non_windows_uses_root_mount(self):
        self.assertEqual(resolve_system_drive(None, None, "posix"), "/")

    @patch("pc_assistant.system_info.psutil.virtual_memory", side_effect=OSError("memory unavailable"))
    @patch("pc_assistant.system_info.psutil.disk_usage", side_effect=OSError("disk unavailable"))
    @patch("pc_assistant.system_info._read_cpu_frequency", return_value=None)
    @patch("pc_assistant.system_info._read_cpu_usage", return_value=None)
    @patch("pc_assistant.system_info._read_cpu_count", return_value=None)
    def test_missing_hardware_subsystems_remain_unknown_without_crashing(
        self,
        cpu_count_mock,
        cpu_usage_mock,
        cpu_frequency_mock,
        disk_mock,
        memory_mock,
    ):
        result = get_system_info()

        self.assertIsNone(result["ram_total_gb"])
        self.assertIsNone(result["ram_available_gb"])
        self.assertIsNone(result["ram_used_percent"])
        self.assertIsNone(result["disk_total_gb"])
        self.assertIsNone(result["disk_free_gb"])
        self.assertIsNone(result["disk_used_percent"])
        self.assertIsNone(result["cpu_usage_percent"])
        self.assertIsNone(result["cpu_cores"])
        self.assertIsNone(result["cpu_threads"])

    @patch("pc_assistant.system_info.psutil.virtual_memory")
    @patch("pc_assistant.system_info.psutil.disk_usage")
    @patch("pc_assistant.system_info._read_cpu_frequency", return_value=SimpleNamespace(current=2400))
    @patch("pc_assistant.system_info._read_cpu_usage", return_value=7.5)
    @patch("pc_assistant.system_info._read_cpu_count", side_effect=[4, 8])
    def test_returns_available_hardware_facts(
        self,
        cpu_count_mock,
        cpu_usage_mock,
        cpu_frequency_mock,
        disk_mock,
        memory_mock,
    ):
        memory_mock.return_value = SimpleNamespace(
            total=16 * 1024 ** 3,
            available=8 * 1024 ** 3,
            percent=50.0,
        )
        disk_mock.return_value = SimpleNamespace(
            total=500 * 1024 ** 3,
            free=200 * 1024 ** 3,
            percent=60.0,
        )

        result = get_system_info()

        self.assertEqual(result["ram_total_gb"], 16.0)
        self.assertEqual(result["ram_available_gb"], 8.0)
        self.assertEqual(result["ram_used_percent"], 50.0)
        self.assertEqual(result["disk_total_gb"], 500.0)
        self.assertEqual(result["disk_free_gb"], 200.0)
        self.assertEqual(result["disk_used_percent"], 60.0)
        self.assertEqual(result["cpu_usage_percent"], 7.5)
        self.assertEqual(result["cpu_cores"], 4)
        self.assertEqual(result["cpu_threads"], 8)

if __name__ == "__main__":
    unittest.main()
