import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from pc_assistant.app_paths import get_app_data_dir, get_database_path, get_settings_path


class AppPathsTests(unittest.TestCase):
    def test_windows_path_uses_local_app_data(self):
        with tempfile.TemporaryDirectory() as folder:
            with patch("pc_assistant.app_paths.os.name", "nt"), patch.dict(
                os.environ,
                {"LOCALAPPDATA": folder, "APPDATA": folder},
                clear=False,
            ):
                directory = get_app_data_dir()
                self.assertEqual(directory, Path(folder) / "PC Assistant")
                self.assertTrue(directory.exists())

    def test_database_and_settings_share_app_directory(self):
        database = get_database_path()
        settings = get_settings_path()
        self.assertEqual(database.parent, settings.parent)
        self.assertEqual(database.name, "pc_assistant.db")
        self.assertEqual(settings.name, "settings.json")


if __name__ == "__main__":
    unittest.main()
