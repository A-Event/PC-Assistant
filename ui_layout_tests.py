import unittest

from pc_assistant.ui_layout import (
    calculate_section_offset,
    calculate_wraplength,
    format_process_snapshot,
)


class ResponsiveWraplengthTests(unittest.TestCase):
    def test_uses_available_viewport_width(self):
        self.assertEqual(calculate_wraplength(900), 828)

    def test_keeps_minimum_width_for_small_viewports(self):
        self.assertEqual(calculate_wraplength(500), 428)
        self.assertEqual(calculate_wraplength(250), 320)

    def test_caps_width_for_large_viewports(self):
        self.assertEqual(calculate_wraplength(1600), 1000)

    def test_supports_custom_padding_and_bounds(self):
        self.assertEqual(
            calculate_wraplength(700, horizontal_padding=100, minimum=250, maximum=800),
            600,
        )

    def test_invalid_dimensions_fall_back_safely(self):
        self.assertEqual(calculate_wraplength("not-a-number"), 320)
        self.assertEqual(calculate_wraplength(float("nan")), 320)
        self.assertEqual(
            calculate_wraplength(900, horizontal_padding=float("inf")),
            320,
        )

    def test_invalid_bounds_fall_back_safely(self):
        self.assertEqual(
            calculate_wraplength(900, minimum=500, maximum=400),
            500,
        )

    def test_section_navigation_offset_accounts_for_top_padding(self):
        self.assertEqual(calculate_section_offset(500), 492)
        self.assertEqual(calculate_section_offset(4), 0)

    def test_section_navigation_offset_handles_invalid_values(self):
        self.assertEqual(calculate_section_offset("unknown"), 0)
        self.assertEqual(calculate_section_offset(float("inf")), 0)

    def test_process_snapshot_waiting_for_first_update(self):
        self.assertEqual(
            format_process_snapshot([], "cpu_percent", "%", 0, 10),
            "Ожидание первого списка процессов...",
        )

    def test_process_snapshot_reports_stale_data(self):
        self.assertIn(
            "устарели",
            format_process_snapshot([], "cpu_percent", "%", 5, 10),
        )

    def test_process_snapshot_reports_empty_current_list(self):
        self.assertEqual(
            format_process_snapshot([], "cpu_percent", "%", 9, 10),
            "Нет процессов для отображения.",
        )

    def test_process_snapshot_formats_current_items(self):
        result = format_process_snapshot(
            [{"name": "python.exe", "cpu_percent": 12.5}],
            "cpu_percent",
            "%",
            9,
            10,
        )
        self.assertIn("python.exe", result)
        self.assertIn("12.5 %", result)

    def test_process_snapshot_skips_invalid_measurements(self):
        result = format_process_snapshot(
            [{"name": "bad.exe", "cpu_percent": float("nan")}],
            "cpu_percent",
            "%",
            9,
            10,
        )
        self.assertEqual(result, "Нет корректных данных о процессах.")


if __name__ == "__main__":
    unittest.main()
