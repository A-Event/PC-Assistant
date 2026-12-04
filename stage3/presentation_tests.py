import unittest

from pc_assistant.stage3.presentation import format_device_context_summary


class Stage3PresentationTests(unittest.TestCase):
    def test_formats_ready_baseline_and_personal_deviation(self):
        analysis = {
            "source": {
                "samples": 90,
                "classified_samples": 80,
                "context_counts": {"low_load": 80, "unknown": 10},
            },
            "load_context": {"context": "low_load", "confidence": "high"},
            "baselines": {
                "contexts": {
                    "low_load": {
                        "metrics": {
                            "cpu_percent": {
                                "status": "ready",
                                "sample_count": 50,
                                "median": 8,
                                "p90": 14,
                                "confidence": "medium",
                            }
                        }
                    }
                }
            },
            "comparison": {
                "metrics": {
                    "cpu_percent": {
                        "status": "higher_than_usual",
                        "current": 50,
                        "difference": 42,
                    }
                }
            },
        }
        text = format_device_context_summary(analysis)
        self.assertIn("Низкая нагрузка", text)
        self.assertIn("обычно 8.0%", text)
        self.assertIn("P90 14.0%", text)
        self.assertIn("выше привычного", text)
        self.assertIn("не диагноз", text)

    def test_unknown_context_does_not_show_personalized_comparison(self):
        text = format_device_context_summary({
            "source": {"samples": 5, "classified_samples": 0},
            "load_context": {"context": "unknown", "confidence": "none"},
            "baselines": {"contexts": {}},
            "comparison": {"metrics": {}},
        })
        self.assertIn("Текущий контекст нагрузки: Не определён", text)
        self.assertIn("пока недоступно", text)
        self.assertNotIn("выше привычного", text)

    def test_learning_baseline_explains_why_not_ready(self):
        text = format_device_context_summary({
            "source": {"samples": 12, "classified_samples": 12},
            "load_context": {"context": "moderate_load", "confidence": "low"},
            "baselines": {
                "contexts": {
                    "moderate_load": {
                        "metrics": {
                            "cpu_percent": {
                                "status": "insufficient_span",
                                "sample_count": 12,
                            }
                        }
                    }
                }
            },
            "comparison": {"metrics": {}},
        })
        self.assertIn("нужно больше времени наблюдения", text)
        self.assertIn("12 наблюдений", text)

    def test_handles_missing_analysis(self):
        self.assertIn("недоступна", format_device_context_summary(None))


if __name__ == "__main__":
    unittest.main()
