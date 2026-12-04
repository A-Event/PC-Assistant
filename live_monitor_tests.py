
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pc_assistant.live_monitor import (
    LiveMonitor,
    METRICS_INTERVAL,
    CPU_SUSTAINED_SECONDS,
    PROCESS_DATA_MAX_AGE,
)


class LiveMonitorIntegrationTests(unittest.TestCase):

    def make_monitor(self):
        monitor = LiveMonitor.__new__(LiveMonitor)

        monitor.limits = {
            "cpu": 85,
            "ram": 90,
        }

        monitor.raw_cpu = 95
        monitor.raw_ram = 50
        monitor.available_ram = 8

        monitor.cpu_high_since = None
        monitor.cpu_high_streak = 0

        monitor.by_cpu = [{"name": "test.exe", "cpu": 50}]
        monitor.by_ram = [{"name": "test.exe", "memory": 500}]

        monitor.last_process_update = 100
        monitor.trend_diagnoses = []
        monitor.correlation_diagnoses = []

        monitor.diagnoses = []
        monitor.diagnostic_status = "collecting"
        monitor.trend_analyzer = SimpleNamespace(samples=[])

        return monitor

    def test_cpu_duration_starts_at_first_high_sample(self):
        monitor = self.make_monitor()

        monitor.update_cpu_duration(100)

        self.assertEqual(monitor.cpu_high_since, 100)
        self.assertEqual(monitor.cpu_high_streak, 1)

    def test_cpu_duration_uses_elapsed_time(self):
        monitor = self.make_monitor()

        monitor.update_cpu_duration(100)

        monitor.update_cpu_duration(
            100 + CPU_SUSTAINED_SECONDS
        )

        self.assertEqual(
            monitor.cpu_high_streak,
            int(
                CPU_SUSTAINED_SECONDS
                / (METRICS_INTERVAL / 1000)
            ) + 1,
        )

    def test_cpu_duration_resets_when_load_falls(self):
        monitor = self.make_monitor()

        monitor.update_cpu_duration(100)

        monitor.raw_cpu = 20
        monitor.update_cpu_duration(101)

        self.assertIsNone(monitor.cpu_high_since)
        self.assertEqual(monitor.cpu_high_streak, 0)

    def test_ram_pressure_starts_at_first_pressure_sample(self):
        monitor = self.make_monitor()
        monitor.raw_ram = 95
        monitor.available_ram = 0.8
        monitor.ram_pressure_since = None
        monitor.ram_pressure_streak = 0

        monitor.update_ram_pressure_duration(100)

        self.assertEqual(monitor.ram_pressure_since, 100)
        self.assertEqual(monitor.ram_pressure_streak, 1)

    def test_ram_pressure_uses_elapsed_time(self):
        monitor = self.make_monitor()
        monitor.raw_ram = 95
        monitor.available_ram = 0.8
        monitor.ram_pressure_since = None
        monitor.ram_pressure_streak = 0

        monitor.update_ram_pressure_duration(100)
        monitor.update_ram_pressure_duration(101.75)

        self.assertEqual(monitor.ram_pressure_streak, 8)

    def test_ram_pressure_resets_when_pressure_falls(self):
        monitor = self.make_monitor()
        monitor.raw_ram = 95
        monitor.available_ram = 0.8
        monitor.ram_pressure_since = None
        monitor.ram_pressure_streak = 0

        monitor.update_ram_pressure_duration(100)

        monitor.raw_ram = 40
        monitor.available_ram = 8
        monitor.update_ram_pressure_duration(101)

        self.assertIsNone(monitor.ram_pressure_since)
        self.assertEqual(monitor.ram_pressure_streak, 0)

    def test_fresh_process_data_is_returned(self):
        monitor = self.make_monitor()

        by_cpu, by_ram = monitor.get_fresh_process_data(
            now=100 + PROCESS_DATA_MAX_AGE
        )

        self.assertEqual(by_cpu, monitor.by_cpu)
        self.assertEqual(by_ram, monitor.by_ram)

    def test_stale_process_data_is_rejected(self):
        monitor = self.make_monitor()

        by_cpu, by_ram = monitor.get_fresh_process_data(
            now=100 + PROCESS_DATA_MAX_AGE + 1
        )

        self.assertEqual(by_cpu, [])
        self.assertEqual(by_ram, [])

    def test_warmup_handles_missing_or_malformed_history(self):
        monitor = self.make_monitor()
        monitor.trend_analyzer.samples = None
        self.assertFalse(monitor.has_sufficient_diagnostic_history())

        monitor.trend_analyzer.samples = [{"time": "invalid"}] * 24
        self.assertFalse(monitor.has_sufficient_diagnostic_history())

    def test_disk_warning_is_not_delayed_by_warmup(self):
        monitor = self.make_monitor()
        monitor.raw_cpu = 20
        monitor.raw_ram = 50
        monitor.available_ram = 8
        monitor.disk = SimpleNamespace(
            percent=96,
            free=12 * 1024 ** 3,
        )
        monitor.trend_diagnoses = []
        monitor.correlation_diagnoses = []

        signals = monitor.collect_diagnostic_signals(now=100)

        self.assertTrue(any(
            item.get("issue_id") == "disk_space_pressure"
            for item in signals
        ))

    def test_render_diagnostics_uses_selected_explanation_style(self):
        monitor = self.make_monitor()
        monitor.explanation_style = "gamer"
        monitor.device_profile = {"ram_total_gb": 16}
        monitor.diagnoses = [{
            "issue_id": "cpu_pressure",
            "category": "cpu",
            "level": "warning",
            "priority": 2,
            "confidence": "medium",
            "confidence_reason": "Нагрузка сохраняется.",
            "title": "Высокая нагрузка CPU",
            "explanation": "CPU долго выше порога.",
            "evidence": "CPU: 95.0%. Порог профиля: 85.0%.",
            "possible_cause": "Возможная нагрузка приложения.",
            "actions": ["Проверить процессы."],
            "sources": ["live_diagnostics"],
        }]

        gamer_output = monitor.render_diagnostics()
        self.assertIn("Влияние на игры и отзывчивость", gamer_output)
        self.assertIn("Как это может повлиять на игру", gamer_output)
        self.assertIn("Основание оценки", gamer_output)

        monitor.explanation_style = "professional"
        professional_output = monitor.render_diagnostics()
        self.assertIn("Технический контекст", professional_output)
        self.assertIn("Контроль результата", professional_output)
        self.assertNotIn("Влияние на игры и отзывчивость", professional_output)

    def test_render_diagnostics_handles_missing_device_profile(self):
        monitor = self.make_monitor()
        monitor.explanation_style = "casual"
        monitor.diagnoses = [{
            "issue_id": "unknown_problem",
            "category": "unknown",
            "level": "info",
            "priority": 3,
            "confidence": "low",
            "title": "Дополнительный сигнал",
            "actions": [],
        }]
        self.assertIn("Дополнительный сигнал", monitor.render_diagnostics())

    def test_normal_state_waits_for_minimum_history(self):
        monitor = self.make_monitor()
        monitor.trend_analyzer.samples = [
            {"time": index * 23.75 / 23}
            for index in range(24)
        ]

        self.assertFalse(monitor.has_sufficient_diagnostic_history())

        monitor.trend_analyzer.samples = [
            {"time": float(index)}
            for index in range(25)
        ]

        self.assertTrue(monitor.has_sufficient_diagnostic_history())

    @patch("pc_assistant.live_monitor.analyze_system")
    def test_normal_signal_is_suppressed_during_warmup(self, analyze_mock):
        monitor = self.make_monitor()
        analyze_mock.return_value = [
            {"issue_id": "system_normal_state", "level": "normal"}
        ]

        signals = monitor.collect_diagnostic_signals(now=100)

        self.assertEqual(signals, [])

    @patch("pc_assistant.live_monitor.analyze_system")
    def test_problem_signals_are_not_suppressed_during_warmup(self, analyze_mock):
        monitor = self.make_monitor()
        warning = {"issue_id": "cpu_pressure", "level": "warning"}
        normal = {"issue_id": "system_normal_state", "level": "normal"}
        analyze_mock.return_value = [normal, warning]

        signals = monitor.collect_diagnostic_signals(now=100)

        self.assertEqual(signals, [warning])

    def test_diagnostic_status_distinguishes_insufficient_data(self):
        monitor = self.make_monitor()

        class FakeEngine:
            def analyze(self, signals):
                return [{
                    "issue_id": "insufficient_system_metrics",
                    "level": "info",
                }]

        monitor.diagnostic_engine = FakeEngine()
        monitor.collect_diagnostic_signals = lambda now=None: []

        monitor.run_diagnostics(now=100)

        self.assertEqual(monitor.diagnostic_status, "insufficient_data")

    def test_diagnostic_status_marks_healthy_only_explicitly(self):
        monitor = self.make_monitor()

        class FakeEngine:
            def analyze(self, signals):
                return [{"issue_id": "system_normal_state", "level": "normal"}]

        monitor.diagnostic_engine = FakeEngine()
        monitor.collect_diagnostic_signals = lambda now=None: []

        monitor.run_diagnostics(now=100)

        self.assertEqual(monitor.diagnostic_status, "healthy")

    @patch("pc_assistant.live_monitor.analyze_system")
    def test_all_analyzer_signals_are_collected(self, analyze_mock):
        monitor = self.make_monitor()

        base_signal = {
            "issue_id": "cpu_pressure",
            "signal_id": "signal_cpu",
        }

        trend_signal = {
            "issue_id": "ram_growth",
            "signal_id": "signal_trend",
        }

        correlation_signal = {
            "issue_id": "joint_resource_growth",
            "signal_id": "signal_correlation",
        }

        analyze_mock.return_value = [base_signal]
        monitor.trend_diagnoses = [trend_signal]
        monitor.correlation_diagnoses = [correlation_signal]

        signals = monitor.collect_diagnostic_signals(now=100)

        self.assertEqual(len(signals), 3)
        self.assertEqual(
            [item["signal_id"] for item in signals],
            [
                "signal_cpu",
                "signal_trend",
                "signal_correlation",
            ],
        )

    def test_engine_receives_all_signal_sources(self):
        monitor = self.make_monitor()

        class FakeEngine:
            def __init__(self):
                self.received = None

            def analyze(self, signals):
                self.received = signals
                return [{"title": "Интеграция работает"}]

        engine = FakeEngine()
        monitor.diagnostic_engine = engine

        monitor.collect_diagnostic_signals = lambda now=None: [
            {"issue_id": "cpu_pressure", "signal_id": "cpu"},
            {"issue_id": "ram_growth", "signal_id": "ram"},
        ]

        monitor.run_diagnostics(now=100)

        self.assertEqual(len(engine.received), 2)
        self.assertEqual(
            monitor.diagnoses[0]["title"],
            "Интеграция работает",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
