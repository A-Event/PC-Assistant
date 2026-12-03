import unittest

from pc_assistant.live_diagnostics import analyze_system


class LiveDiagnosticsRamPressureTests(unittest.TestCase):

    def analyze(self, ram=95, available_ram=0.8, streak=8):
        return analyze_system(
            cpu=25,
            ram=ram,
            available_ram=available_ram,
            cpu_high_streak=0,
            by_cpu=[],
            by_ram=[],
            cpu_limit=85,
            ram_limit=90,
            ram_pressure_streak=streak,
        )

    def ram_warning(self, diagnoses):
        return next(
            (item for item in diagnoses if item.get("issue_id") == "ram_pressure"),
            None,
        )

    def test_single_ram_spike_does_not_create_warning(self):
        self.assertIsNone(self.ram_warning(self.analyze(streak=1)))

    def test_seven_samples_are_not_enough(self):
        self.assertIsNone(self.ram_warning(self.analyze(streak=7)))

    def test_eight_samples_create_medium_confidence_warning(self):
        result = self.ram_warning(self.analyze(streak=8))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_severe_ram_pressure_needs_sixteen_samples(self):
        result = self.ram_warning(self.analyze(ram=98, available_ram=0.3, streak=15))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_sustained_severe_pressure_gets_high_confidence(self):
        result = self.ram_warning(self.analyze(ram=98, available_ram=0.3, streak=16))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "high")
        self.assertEqual(result["priority"], 1)

    def test_sixteen_samples_without_severe_pressure_stay_medium(self):
        result = self.ram_warning(self.analyze(ram=95, available_ram=4.0, streak=16))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_high_ram_with_enough_available_memory(self):
        result = self.ram_warning(self.analyze(ram=95, available_ram=4.0, streak=8))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_normal_ram_does_not_create_warning(self):
        self.assertIsNone(self.ram_warning(self.analyze(ram=50, available_ram=8.0, streak=0)))

    def test_invalid_streak_is_safe(self):
        for value in (None, -1, float("nan"), "invalid", True, 2.5):
            with self.subTest(value=value):
                self.assertIsNone(self.ram_warning(self.analyze(streak=value)))


if __name__ == "__main__":
    unittest.main()
