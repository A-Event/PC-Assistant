
import unittest

from pc_assistant.system_correlations import SystemCorrelationAnalyzer


class SystemCorrelationAnalyzerTests(unittest.TestCase):

    def make_analyzer(self):
        return SystemCorrelationAnalyzer(
            window_seconds=30,
            min_samples=8,
            cpu_limit=85,
            ram_limit=85,
            available_ram_limit=1.5,
        )

    def add_series(
        self,
        analyzer,
        cpu_values,
        ram_values,
        available_values,
    ):
        for index, (cpu, ram, available) in enumerate(
            zip(cpu_values, ram_values, available_values)
        ):
            analyzer.add_sample(
                timestamp=index * 30 / (len(cpu_values) - 1),
                cpu=cpu,
                ram=ram,
                available_ram=available,
            )

    def test_insufficient_data(self):
        analyzer = self.make_analyzer()

        for index in range(5):
            analyzer.add_sample(index, 20, 40, 8)

        self.assertEqual(analyzer.analyze(), [])

    def test_insufficient_time_window(self):
        analyzer = self.make_analyzer()

        for index in range(10):
            analyzer.add_sample(index, 20, 40, 8)

        self.assertEqual(analyzer.analyze(), [])

    def test_stable_system(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20] * 10,
            [40] * 10,
            [8] * 10,
        )

        self.assertEqual(analyzer.analyze(), [])

    def test_combined_high_load(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [90] * 10,
            [92] * 10,
            [1.0] * 10,
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertIn("combined_resource_pressure", issue_ids)
        combined = next(item for item in results if item["issue_id"] == "combined_resource_pressure")
        self.assertEqual(combined["confidence"], "medium")
        self.assertTrue(combined["confidence_reason"])

    def test_ram_growth(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20] * 10,
            [40, 42, 44, 46, 48, 50, 52, 54, 56, 58],
            [8, 8, 7.8, 7.5, 7.2, 6.8, 6.5, 6.2, 5.8, 5.5],
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertIn("ram_growth", issue_ids)
        growth = next(item for item in results if item["issue_id"] == "ram_growth")
        self.assertEqual(growth["confidence"], "medium")

    def test_joint_cpu_ram_growth(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20, 22, 25, 30, 35, 40, 45, 50, 55, 60],
            [30, 32, 35, 38, 42, 46, 50, 54, 58, 62],
            [8] * 10,
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertIn("joint_resource_growth", issue_ids)
        growth = next(item for item in results if item["issue_id"] == "joint_resource_growth")
        self.assertEqual(growth["confidence"], "medium")

    def test_low_available_ram_requires_repeated_measurements(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20] * 10,
            [90] * 10,
            [5, 5, 5, 5, 5, 1.0, 1.0, 1.0, 1.0, 1.0],
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertIn("ram_pressure", issue_ids)
        pressure = next(item for item in results if item["issue_id"] == "ram_pressure")
        self.assertEqual(pressure["confidence"], "medium")

    def test_single_low_ram_measurement_is_not_enough(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20] * 10,
            [90] * 10,
            [5, 5, 5, 5, 5, 5, 5, 5, 5, 1.0],
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertNotIn("ram_pressure", issue_ids)

    def test_single_endpoint_spike_does_not_create_growth_signal(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [20] * 9 + [90],
            [40] * 9 + [95],
            [8] * 9 + [1.0],
        )

        results = analyzer.analyze()
        issue_ids = {item["issue_id"] for item in results}

        self.assertNotIn("ram_growth", issue_ids)
        self.assertNotIn("joint_resource_growth", issue_ids)

    def test_invalid_measurement_is_skipped(self):
        analyzer = self.make_analyzer()

        self.assertFalse(
            analyzer.add_sample(0, None, 50, 5)
        )
        self.assertFalse(
            analyzer.add_sample(1, 50, float("nan"), 5)
        )
        self.assertFalse(
            analyzer.add_sample(2, 50, 50, -1)
        )

        self.assertEqual(len(analyzer.history), 0)

    def test_out_of_order_sample_is_rejected(self):
        analyzer = self.make_analyzer()

        self.assertTrue(analyzer.add_sample(10, 20, 40, 8))
        self.assertFalse(analyzer.add_sample(5, 30, 50, 7))

        self.assertEqual(len(analyzer.history), 1)
        self.assertEqual(analyzer.history[-1]["timestamp"], 10)

    def test_same_timestamp_replaces_last_sample(self):
        analyzer = self.make_analyzer()

        analyzer.add_sample(10, 20, 40, 8)
        analyzer.add_sample(10, 30, 50, 7)

        self.assertEqual(len(analyzer.history), 1)
        self.assertEqual(analyzer.history[-1]["cpu"], 30)

    def test_signal_schema(self):
        analyzer = self.make_analyzer()

        self.add_series(
            analyzer,
            [90] * 10,
            [92] * 10,
            [1.0] * 10,
        )

        results = analyzer.analyze()
        self.assertTrue(results)

        required_fields = {
            "signal_id",
            "issue_id",
            "source",
            "category",
            "level",
            "priority",
            "priority_label",
            "confidence",
            "confidence_label",
            "title",
            "explanation",
            "evidence",
            "possible_cause",
            "actions",
        }

        for result in results:
            self.assertTrue(required_fields.issubset(result.keys()))
            self.assertEqual(result["source"], "system_correlations")

    def test_reset(self):
        analyzer = self.make_analyzer()
        analyzer.add_sample(0, 20, 40, 8)

        analyzer.reset()

        self.assertEqual(len(analyzer.history), 0)
        self.assertEqual(analyzer.analyze(), [])


    def test_combined_load_at_minimum_ratio_has_low_confidence(self):
        analyzer = self.make_analyzer()
        self.add_series(
            analyzer,
            [90] * 6 + [20] * 4,
            [92] * 6 + [40] * 4,
            [8] * 10,
        )

        result = next(
            item for item in analyzer.analyze()
            if item["issue_id"] == "combined_resource_pressure"
        )
        self.assertEqual(result["confidence"], "low")
        self.assertTrue(result["confidence_reason"])

    def test_ram_growth_at_minimum_threshold_has_low_confidence(self):
        analyzer = self.make_analyzer()
        self.add_series(
            analyzer,
            [20] * 10,
            [40] * 5 + [45] * 5,
            [8] * 5 + [7.5] * 5,
        )

        result = next(
            item for item in analyzer.analyze()
            if item["issue_id"] == "ram_growth"
        )
        self.assertEqual(result["confidence"], "low")

    def test_joint_growth_at_minimum_thresholds_has_low_confidence(self):
        analyzer = self.make_analyzer()
        self.add_series(
            analyzer,
            [20] * 5 + [35] * 5,
            [30] * 5 + [38] * 5,
            [8] * 10,
        )

        result = next(
            item for item in analyzer.analyze()
            if item["issue_id"] == "joint_resource_growth"
        )
        self.assertEqual(result["confidence"], "low")

    def test_low_available_ram_with_marginal_recent_ratio_has_low_confidence(self):
        analyzer = self.make_analyzer()
        self.add_series(
            analyzer,
            [20] * 10,
            [90] * 10,
            [5] * 7 + [1.0, 1.0, 5.0],
        )

        result = next(
            item for item in analyzer.analyze()
            if item["issue_id"] == "ram_pressure"
        )
        self.assertEqual(result["confidence"], "low")

    def test_correlations_never_claim_high_confidence(self):
        analyzer = self.make_analyzer()
        self.add_series(
            analyzer,
            [95] * 10,
            [95] * 10,
            [0.5] * 10,
        )

        results = analyzer.analyze()
        self.assertTrue(results)
        self.assertTrue(
            all(item["confidence"] in ("low", "medium") for item in results)
        )
        self.assertTrue(
            all(item.get("confidence_reason") for item in results)
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
