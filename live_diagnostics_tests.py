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


    def test_extreme_ram_percent_alone_does_not_create_high_confidence(self):
        result = self.ram_warning(
            self.analyze(ram=98, available_ram=4.0, streak=16)
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_very_low_available_ram_without_high_utilization_stays_medium(self):
        result = self.ram_warning(
            self.analyze(ram=70, available_ram=0.3, streak=16)
        )
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)


class LiveDiagnosticsCpuPressureTests(unittest.TestCase):

    def analyze(self, cpu=95, streak=8):
        return analyze_system(
            cpu=cpu,
            ram=50,
            available_ram=8.0,
            cpu_high_streak=streak,
            by_cpu=[],
            by_ram=[],
            cpu_limit=85,
            ram_limit=90,
            ram_pressure_streak=0,
        )

    def cpu_warning(self, diagnoses):
        return next(
            (item for item in diagnoses if item.get("issue_id") == "cpu_pressure"),
            None,
        )

    def test_seven_samples_do_not_create_cpu_warning(self):
        self.assertIsNone(self.cpu_warning(self.analyze(streak=7)))

    def test_eight_samples_create_medium_confidence_warning(self):
        result = self.cpu_warning(self.analyze(streak=8))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")

    def test_fifteen_extreme_samples_are_not_yet_high_confidence(self):
        result = self.cpu_warning(self.analyze(cpu=97, streak=15))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")

    def test_sixteen_extreme_samples_create_high_confidence(self):
        result = self.cpu_warning(self.analyze(cpu=97, streak=16))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "high")

    def test_sustained_but_not_extreme_cpu_stays_medium(self):
        result = self.cpu_warning(self.analyze(cpu=94, streak=20))
        self.assertIsNotNone(result)
        self.assertEqual(result["confidence"], "medium")
        self.assertEqual(result["priority"], 2)

    def test_invalid_cpu_streak_cannot_raise_confidence(self):
        for value in (None, -1, float("nan"), "invalid", True, 2.5):
            with self.subTest(value=value):
                result = self.cpu_warning(self.analyze(streak=value))
                self.assertIsNone(result)


if __name__ == "__main__":
    unittest.main()



class LiveDiagnosticsDiskPressureTests(unittest.TestCase):

    def analyze(self, disk_percent=95, disk_free_gb=12, disk_limit=90):
        return analyze_system(
            cpu=20,
            ram=50,
            available_ram=8,
            cpu_high_streak=0,
            by_cpu=[],
            by_ram=[],
            cpu_limit=85,
            ram_limit=90,
            disk_used_percent=disk_percent,
            disk_free_gb=disk_free_gb,
            disk_limit=disk_limit,
        )

    def disk_signal(self, results):
        return next(
            (item for item in results if item.get("issue_id") == "disk_space_pressure"),
            None,
        )

    def test_disk_threshold_creates_warning(self):
        result = self.disk_signal(self.analyze())
        self.assertIsNotNone(result)
        self.assertEqual(result["level"], "warning")
        self.assertEqual(result["confidence"], "high")

    def test_very_low_free_space_creates_critical_signal(self):
        result = self.disk_signal(self.analyze(disk_percent=70, disk_free_gb=1.5))
        self.assertIsNotNone(result)
        self.assertEqual(result["level"], "critical")
        self.assertEqual(result["priority"], 1)

    def test_normal_state_reports_when_disk_metrics_are_checked(self):
        results = self.analyze(disk_percent=60, disk_free_gb=120, disk_limit=90)
        normal = next(
            item for item in results
            if item.get("issue_id") == "system_normal_state"
        )
        self.assertIn("Занято на диске: 60.0%", normal["evidence"])
        self.assertIn("свободно: 120.00 ГБ", normal["evidence"])
        self.assertIn("также проверен", normal["explanation"])

    def test_invalid_disk_metrics_are_explicitly_not_evaluated(self):
        results = self.analyze(disk_percent=105, disk_free_gb=120, disk_limit=90)
        normal = next(
            item for item in results
            if item.get("issue_id") == "system_normal_state"
        )
        self.assertIn("диск не оценён", normal["evidence"].lower())
        self.assertIn("не оценён", normal["explanation"].lower())

    def test_invalid_disk_measurements_are_ignored(self):
        for percent, free in ((None, 5), (float("nan"), 5), (105, 5), (80, -1)):
            with self.subTest(percent=percent, free=free):
                self.assertIsNone(
                    self.disk_signal(self.analyze(percent, free))
                )

    def test_old_call_without_disk_data_remains_compatible(self):
        results = analyze_system(
            cpu=20,
            ram=50,
            available_ram=8,
            cpu_high_streak=0,
            by_cpu=[],
            by_ram=[],
            cpu_limit=85,
            ram_limit=90,
        )
        normal = next(
            item for item in results
            if item.get("issue_id") == "system_normal_state"
        )
        self.assertEqual(
            normal["title"],
            "Отклонений в проверенных показателях не обнаружено",
        )
        self.assertIn("системный диск не оценён", normal["evidence"].lower())
