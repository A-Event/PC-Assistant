import unittest

from pc_assistant.diagnostics import analyze_system
from pc_assistant.user_profiles import PROFILE_LIMITS


class CompatibilityDiagnosticsTests(unittest.TestCase):
    def info(self, cpu=20, ram=40, disk=50, total_ram=16):
        return {
            "cpu_usage_percent": cpu,
            "ram_used_percent": ram,
            "disk_used_percent": disk,
            "ram_total_gb": total_ram,
        }

    def test_profile_thresholds_are_shared_with_live_configuration(self):
        for mode, thresholds in PROFILE_LIMITS.items():
            findings = analyze_system(
                self.info(cpu=thresholds["cpu"]),
                profile={"mode": mode},
            )
            self.assertTrue(any(
                item["component"] == "Процессор"
                for item in findings
            ))

    def test_zero_ram_capacity_does_not_divide_by_zero(self):
        findings = analyze_system(
            self.info(total_ram=0),
            processes={"by_ram": [{
                "name": "sample.exe",
                "memory_mb": 1000,
            }]},
        )
        self.assertTrue(findings)

    def test_invalid_or_missing_metrics_return_insufficient_data(self):
        for info in (None, {}, self.info(cpu=float("nan")), self.info(disk=150)):
            with self.subTest(info=info):
                findings = analyze_system(info)
                self.assertEqual(
                    findings[0]["problem"],
                    "Недостаточно данных для диагностики",
                )

    def test_malformed_process_data_is_ignored(self):
        findings = analyze_system(
            self.info(),
            processes={"by_ram": ["not-a-dict", None]},
        )
        self.assertEqual(
            findings[0]["component"],
            "Система",
        )

    def test_profile_thresholds_keep_distinct_values(self):
        self.assertNotEqual(
            PROFILE_LIMITS["gaming"]["cpu"],
            PROFILE_LIMITS["normal"]["cpu"],
        )
        self.assertNotEqual(
            PROFILE_LIMITS["advanced"]["ram"],
            PROFILE_LIMITS["normal"]["ram"],
        )


if __name__ == "__main__":
    unittest.main()
