import tempfile
import unittest
from pathlib import Path

from pc_assistant.preferences import load_settings, save_settings


class PreferencesTests(unittest.TestCase):
    def test_save_and_load_style(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertTrue(save_settings({"explanation_style": "gamer"}, path))
            self.assertEqual(
                load_settings(path)["explanation_style"],
                "gamer",
            )

    def test_invalid_or_missing_settings_use_default(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertIsNone(load_settings(path)["explanation_style"])
            path.write_text("{ broken", encoding="utf-8")
            self.assertIsNone(load_settings(path)["explanation_style"])

    def test_unknown_style_is_normalized_safely(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertTrue(save_settings({"explanation_style": "not-a-style"}, path))
            self.assertEqual(load_settings(path)["explanation_style"], "casual")

    def test_non_dictionary_settings_are_rejected(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            self.assertFalse(save_settings([], path))


if __name__ == "__main__":
    unittest.main()
