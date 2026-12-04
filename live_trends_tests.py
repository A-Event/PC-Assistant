import unittest

from pc_assistant.live_trends import SystemTrendAnalyzer


class LiveTrendAnalyzerInputTests(unittest.TestCase):
    def test_cpu_and_ram_must_be_in_range(self):
        analyzer = SystemTrendAnalyzer()
        analyzer.add_sample(0, -1, 50)
        analyzer.add_sample(1, 101, 50)
        analyzer.add_sample(2, 50, -1)
        analyzer.add_sample(3, 50, 101)
        self.assertEqual(len(analyzer.samples), 0)

    def test_invalid_non_finite_cpu_is_ignored(self):
        analyzer = SystemTrendAnalyzer()
        analyzer.add_sample(0, float("nan"), 50)
        analyzer.add_sample(1, float("inf"), 50)
        self.assertEqual(len(analyzer.samples), 0)

    def test_same_timestamp_replaces_previous_sample(self):
        analyzer = SystemTrendAnalyzer()
        analyzer.add_sample(1, 20, 40)
        analyzer.add_sample(1, 30, 50)
        self.assertEqual(len(analyzer.samples), 1)
        self.assertEqual(analyzer.samples[-1]["cpu"], 30)
        self.assertEqual(analyzer.samples[-1]["ram"], 50)

    def test_out_of_order_sample_is_rejected(self):
        analyzer = SystemTrendAnalyzer()
        analyzer.add_sample(2, 20, 40)
        analyzer.add_sample(1, 30, 50)
        self.assertEqual(len(analyzer.samples), 1)
        self.assertEqual(analyzer.samples[-1]["time"], 2)


if __name__ == "__main__":
    unittest.main()
