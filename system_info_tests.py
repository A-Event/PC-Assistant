import unittest

from pc_assistant.system_info import resolve_system_drive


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


if __name__ == "__main__":
    unittest.main()
