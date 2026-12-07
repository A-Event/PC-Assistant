import unittest

from pc_assistant.stage2.presentation import format_long_term_summary


class LongTermPresentationTests(unittest.TestCase):

    def make_result(self):
        return {
            "source": {
                "system_samples": 288,
                "process_samples": 1200,
                "bucket_seconds": 300,
                "process_identity_mode": "pid_start_time",
            },
            "system_patterns": {
                "windows": {
                    "24h": {
                        "status": "available",
                        "patterns": [
                            {
                                "id": "high_cpu_usage",
                                "status": "recurring",
                                "confidence": "medium",
                                "observations": 8,
                                "time_buckets": 4,
                            },
                            {
                                "id": "low_available_ram",
                                "status": "not_recurring",
                                "confidence": "low",
                                "observations": 1,
                                "time_buckets": 1,
                            },
                        ],
                    },
                    "7d": {
                        "status": "insufficient_data",
                        "patterns": [],
                    },
                },
            },
            "process_summaries": {
                "windows": {
                    "24h": {
                        "rankings": {
                            "cpu": [{
                                "process_name": "game.exe",
                                "process_pid": 1234,
                                "median": 32.5,
                                "p95": 65.0,
                                "peak": 70.0,
                                "high_usage": {"recurring": True},
                            }],
                            "memory": [{
                                "process_name": "browser.exe",
                                "process_pid": 4321,
                                "median": 800.0,
                                "p95": 1100.0,
                                "peak": 1200.0,
                                "high_usage": {"recurring": False},
                            }],
                        },
                    },
                },
            },
        }

    def test_formats_source_and_pid_identity(self):
        text = format_long_term_summary(self.make_result())
        self.assertIn("288 системных интервалов", text)
        self.assertIn("1200 наблюдений процессов", text)
        self.assertIn("PID + время запуска", text)
        self.assertIn("PID 1234", text)

    def test_reports_recurring_patterns_and_confidence(self):
        text = format_long_term_summary(self.make_result())
        self.assertIn("Высокая загрузка CPU", text)
        self.assertIn("8 наблюдений в 4 временных интервалах", text)
        self.assertIn("средняя уверенность", text)

    def test_does_not_claim_weekly_health_without_enough_data(self):
        text = format_long_term_summary(self.make_result())
        self.assertIn("за 7 дней", text)
        self.assertIn("пока недостаточно истории", text)

    def test_duplicate_stage2_patterns_are_rendered_once(self):
        result = self.make_result()
        repeated = {
            "id": "high_cpu_usage",
            "status": "recurring",
            "confidence": "low",
            "observations": 63,
            "time_buckets": 4,
        }
        result["system_patterns"]["windows"]["7d"] = {
            "status": "available",
            "patterns": [
                dict(repeated),
                dict(repeated),
                dict(repeated),
                {
                    "id": "high_cpu_usage",
                    "status": "insufficient_data",
                    "confidence": "none",
                    "observations": 0,
                    "time_buckets": 0,
                },
            ],
        }

        text = format_long_term_summary(result)
        weekly_section = text.split("Повторяющиеся системные события за 7 дней:", 1)[1]
        weekly_section = weekly_section.split("Процессы за 24 часа:", 1)[0]
        self.assertEqual(weekly_section.count("Высокая загрузка CPU"), 1)
        self.assertIn("63 наблюдений в 4 временных интервалах", weekly_section)

    def test_displays_process_cpu_and_memory_rankings(self):
        text = format_long_term_summary(self.make_result())
        self.assertIn("game.exe", text)
        self.assertIn("медиана 32.5%", text)
        self.assertIn("browser.exe", text)
        self.assertIn("медиана 800 МБ", text)
        self.assertIn("высокая нагрузка повторялась", text)

    def test_mixed_history_identifies_legacy_and_new_records(self):
        result = self.make_result()
        result["source"]["process_identity_mode"] = "mixed"
        text = format_long_term_summary(result)
        self.assertIn("PID + время запуска для новых записей", text)
        self.assertIn("имя для старой истории", text)

    def test_legacy_processes_are_clearly_marked(self):
        result = self.make_result()
        result["source"]["process_identity_mode"] = "legacy_name_only"
        text = format_long_term_summary(result)
        self.assertIn("по имени для старых записей", text)

    def test_shows_reference_time_and_converts_offsets_to_utc(self):
        result = self.make_result()
        result["source"]["reference_timestamp"] = "2026-12-04T12:15:00+02:00"
        text = format_long_term_summary(result)
        self.assertIn("Опорное время последнего интервала:", text)
        self.assertIn("04.12.2026 10:15 UTC", text)
        self.assertIn("интервал 5 мин.", text)

    def test_empty_or_invalid_results_remain_conservative(self):
        text = format_long_term_summary({
            "source": {
                "system_samples": 0,
                "process_samples": 0,
                "bucket_seconds": 300,
                "process_identity_mode": "no_process_data",
            },
            "system_patterns": {"windows": {}},
            "process_summaries": {"windows": {}},
        })
        self.assertIn("недостаточно истории", text)
        self.assertIn("недостаточно данных для рейтинга", text)
        self.assertIn("не означает нулевое потребление", text)
        self.assertEqual(
            format_long_term_summary(None),
            "Долгосрочная аналитика пока недоступна.",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
