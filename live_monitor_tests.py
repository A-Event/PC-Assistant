
import queue
import tkinter as tk
import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pc_assistant.live_monitor import (
    LiveMonitor,
    METRICS_INTERVAL,
    CPU_SUSTAINED_SECONDS,
    PROCESS_DATA_MAX_AGE,
    MAX_METRICS_SAMPLE_GAP_SECONDS,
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

    def test_stop_monitoring_keeps_window_open_and_marks_button_stopped(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None
        monitor._scroll_update_job = None
        monitor._pending_scroll_delta = -144.0
        monitor._wheel_delta_remainder = 60.0

        class FakeRoot:
            def __init__(self):
                self.destroy_calls = 0
                self.cancelled = []

            def after_cancel(self, job):
                self.cancelled.append(job)

            def destroy(self):
                self.destroy_calls += 1

        class FakeButton:
            def __init__(self):
                self.config_values = None
                self.pack_forget_calls = 0
                self.pack_calls = 0

            def config(self, **kwargs):
                self.config_values = kwargs

            def pack_forget(self):
                self.pack_forget_calls += 1

            def pack(self, **kwargs):
                self.pack_calls += 1

        class Resettable:
            def __init__(self):
                self.reset_calls = 0

            def reset(self):
                self.reset_calls += 1

        monitor.root = FakeRoot()
        monitor.stop_monitoring_button = FakeButton()
        monitor.resume_monitoring_button = FakeButton()
        monitor.process_monitor = Resettable()
        monitor.diagnostic_engine = Resettable()

        monitor.stop_monitoring()

        self.assertFalse(monitor.running)
        self.assertEqual(monitor.root.destroy_calls, 0)
        self.assertEqual(monitor.process_monitor.reset_calls, 1)
        self.assertEqual(monitor.diagnostic_engine.reset_calls, 1)
        self.assertEqual(monitor.stop_monitoring_button.pack_forget_calls, 1)
        self.assertEqual(monitor.resume_monitoring_button.pack_calls, 1)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertEqual(monitor._wheel_delta_remainder, 0.0)

    def test_resume_monitoring_restarts_loops_and_swaps_buttons(self):
        monitor = self.make_monitor()
        monitor.running = False
        monitor._monitoring_generation = 1
        monitor._monitoring_after_jobs = {}
        monitor.last_metrics_update = 0.0
        monitor.last_process_update = 0.0
        monitor.last_disk_update = 0.0
        monitor.cpu_high_since = 10.0
        monitor.cpu_high_streak = 5
        monitor.ram_pressure_since = 10.0
        monitor.ram_pressure_streak = 5

        class FakeButton:
            def __init__(self):
                self.pack_forget_calls = 0
                self.pack_calls = 0
                self.config_values = None

            def pack_forget(self):
                self.pack_forget_calls += 1

            def pack(self, **kwargs):
                self.pack_calls += 1

            def config(self, **kwargs):
                self.config_values = kwargs

        class FakeAnalyzer:
            def __init__(self):
                self.reset_calls = 0

            def reset(self):
                self.reset_calls += 1

        monitor.resume_monitoring_button = FakeButton()
        monitor.stop_monitoring_button = FakeButton()
        monitor.trend_analyzer = FakeAnalyzer()
        monitor.correlation_analyzer = FakeAnalyzer()
        calls = []
        monitor.update_metrics = lambda: calls.append("metrics")
        monitor.update_processes = lambda: calls.append("processes")
        monitor.update_disk = lambda: calls.append("disk")
        monitor.update_interface = lambda: calls.append("interface")

        with patch("pc_assistant.live_monitor.time.monotonic", return_value=123.0):
            monitor.resume_monitoring()

        self.assertTrue(monitor.running)
        self.assertEqual(monitor._monitoring_generation, 2)
        self.assertEqual(calls, ["metrics", "processes", "disk", "interface"])
        self.assertEqual(monitor.resume_monitoring_button.pack_forget_calls, 1)
        self.assertEqual(monitor.stop_monitoring_button.pack_calls, 1)
        self.assertEqual(
            monitor.stop_monitoring_button.config_values,
            {"text": "Остановить мониторинг", "state": "normal"},
        )
        self.assertEqual(monitor.trend_analyzer.reset_calls, 1)
        self.assertEqual(monitor.correlation_analyzer.reset_calls, 1)
        self.assertIsNone(monitor.cpu_high_since)
        self.assertEqual(monitor.cpu_high_streak, 0)
        self.assertIsNone(monitor.ram_pressure_since)
        self.assertEqual(monitor.ram_pressure_streak, 0)

    def test_close_stops_active_monitoring_before_destroying_window(self):
        monitor = self.make_monitor()
        monitor.running = True

        class FakeRoot:
            def __init__(self):
                self.destroy_calls = 0

            def destroy(self):
                self.destroy_calls += 1

        root = FakeRoot()
        monitor.root = root
        stop_calls = []

        def fake_stop_monitoring():
            stop_calls.append(True)
            monitor.running = False

        monitor.stop_monitoring = fake_stop_monitoring

        monitor.close()

        self.assertEqual(stop_calls, [True])
        self.assertFalse(monitor.running)
        self.assertEqual(root.destroy_calls, 1)

    def test_sampling_gap_resets_continuity_and_stale_diagnoses(self):
        monitor = self.make_monitor()
        monitor.last_metrics_update = 100.0
        monitor.cpu_high_since = 90.0
        monitor.cpu_high_streak = 41
        monitor.ram_pressure_since = 90.0
        monitor.ram_pressure_streak = 41
        monitor.diagnoses = [{"issue_id": "old_warning"}]
        monitor.diagnostic_status = "healthy"
        monitor.events = []
        monitor.event_times = {}
        monitor.stage3_recent_samples = [ {"cpu_percent": 20} ]
        monitor.previous_ram = 42

        class Resettable:
            def __init__(self):
                self.reset_calls = 0

            def reset(self):
                self.reset_calls += 1

        trend = Resettable()
        correlation = Resettable()
        engine = Resettable()
        monitor.trend_analyzer = trend
        monitor.correlation_analyzer = correlation
        monitor.diagnostic_engine = engine

        detected = monitor.handle_metric_sampling_gap(
            100.0 + MAX_METRICS_SAMPLE_GAP_SECONDS + 0.1
        )

        self.assertTrue(detected)
        self.assertIsNone(monitor.cpu_high_since)
        self.assertEqual(monitor.cpu_high_streak, 0)
        self.assertIsNone(monitor.ram_pressure_since)
        self.assertEqual(monitor.ram_pressure_streak, 0)
        self.assertEqual(trend.reset_calls, 1)
        self.assertEqual(correlation.reset_calls, 1)
        self.assertEqual(engine.reset_calls, 1)
        self.assertEqual(monitor.stage3_recent_samples, [])
        self.assertIsNone(monitor.previous_ram)
        self.assertEqual(monitor.current_load_context["context"], "unknown")
        self.assertEqual(monitor.diagnoses, [])
        self.assertEqual(monitor.diagnostic_status, "collecting")
        self.assertTrue(any("перерыв в сборе" in item for item in monitor.events))

    def test_small_sampling_jitter_does_not_reset_diagnostics(self):
        monitor = self.make_monitor()
        monitor.last_metrics_update = 100.0
        monitor.cpu_high_since = 99.0
        monitor.cpu_high_streak = 5
        monitor.events = []
        monitor.event_times = {}

        self.assertFalse(monitor.handle_metric_sampling_gap(101.0))
        self.assertEqual(monitor.cpu_high_since, 99.0)
        self.assertEqual(monitor.cpu_high_streak, 5)
        self.assertEqual(monitor.events, [])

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
        self.assertIn("Как это может сказаться на игре", gamer_output)
        self.assertIn("Как это может повлиять на игру", gamer_output)
        self.assertIn("Почему мы так считаем", gamer_output)
        self.assertIn("Показатели ПК", gamer_output)

        monitor.explanation_style = "professional"
        professional_output = monitor.render_diagnostics()
        self.assertIn("Технический контекст", professional_output)
        self.assertIn("Контроль результата", professional_output)
        self.assertIn("Технические показатели", professional_output)
        self.assertNotIn("Как это может сказаться на игре", professional_output)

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

    def test_stage2_analytics_runs_in_worker_and_updates_ui_on_poll(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.last_stage2_analytics_update = 0.0
        monitor.stage2_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage2_analytics_running = False
        monitor.stage2_analytics_thread = None

        class FakeLabel:
            def __init__(self):
                self.text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        class ImmediateThread:
            def __init__(self, target, name=None, daemon=None):
                self.target = target
                self.name = name
                self.daemon = daemon

            def start(self):
                self.target()

        label = FakeLabel()
        monitor.stage2_analytics_label = label

        with patch(
            "pc_assistant.live_monitor.threading.Thread",
            ImmediateThread,
        ), patch(
            "pc_assistant.live_monitor.analyze_saved_history",
            return_value={"sample": "result"},
        ) as analyze_mock, patch(
            "pc_assistant.live_monitor.format_long_term_summary",
            return_value="Stage 2 analytics ready",
        ) as format_mock:
            monitor.refresh_stage2_analytics(now=100)
            self.assertTrue(monitor.stage2_analytics_running)
            self.assertIn("выполняется", label.text)

            monitor.poll_stage2_analytics_result()

        analyze_mock.assert_called_once_with()
        format_mock.assert_called_once_with({"sample": "result"})
        self.assertEqual(label.text, "Stage 2 analytics ready")
        self.assertEqual(monitor.stage2_analytics_data, {"sample": "result"})
        self.assertFalse(monitor.stage2_analytics_running)
        self.assertIsNone(monitor.stage2_analytics_thread)

    def test_stage2_worker_failure_is_reported_without_crashing_ui(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.last_stage2_analytics_update = 0.0
        monitor.stage2_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage2_analytics_running = False

        class FakeLabel:
            text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        class ImmediateThread:
            def __init__(self, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        label = FakeLabel()
        monitor.stage2_analytics_label = label

        with patch(
            "pc_assistant.live_monitor.threading.Thread",
            ImmediateThread,
        ), patch(
            "pc_assistant.live_monitor.analyze_saved_history",
            side_effect=RuntimeError("database unavailable"),
        ):
            monitor.refresh_stage2_analytics(now=100)
            monitor.poll_stage2_analytics_result()

        self.assertIn("database unavailable", label.text)
        self.assertFalse(monitor.stage2_analytics_running)

    def test_stage2_refresh_is_throttled_while_worker_is_active(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.last_stage2_analytics_update = 0.0
        monitor.stage2_analytics_running = True
        monitor.stage2_analytics_queue = queue.Queue(maxsize=1)

        with patch(
            "pc_assistant.live_monitor.threading.Thread"
        ) as thread_mock:
            monitor.refresh_stage2_analytics(now=100)
        thread_mock.assert_not_called()

    def test_stage2_results_are_ignored_after_monitor_stops(self):
        monitor = self.make_monitor()
        monitor.running = False
        monitor.stage2_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage2_analytics_queue.put((True, {"result": True}))
        monitor.stage2_analytics_running = True

        class FakeLabel:
            text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        monitor.stage2_analytics_label = FakeLabel()
        monitor.poll_stage2_analytics_result()

        self.assertEqual(monitor.stage2_analytics_label.text, "")
        self.assertFalse(monitor.stage2_analytics_running)


    def test_build_load_context_observation_uses_confirmed_tracker_state(self):
        monitor = self.make_monitor()
        monitor.stage3_recent_samples = []
        from pc_assistant.stage3.context_tracker import LoadContextTracker
        monitor.stage3_context_tracker = LoadContextTracker(
            confirmations=1,
            minimum_dwell_seconds=0,
        )
        with patch(
            "pc_assistant.live_monitor.classify_load_context",
            return_value={
                "context": "low_load",
                "status": "classified",
                "confidence": "medium",
                "samples": 120,
                "coverage_ratio": 0.95,
                "max_gap_seconds": 0.5,
                "cpu_median": 5,
                "cpu_p90": 7,
                "ram_median": 40,
            },
        ):
            observation = monitor.build_load_context_observation(now=100)

        self.assertEqual(observation["context"], "low_load")
        self.assertEqual(observation["confidence"], "medium")
        self.assertEqual(observation["tracker_status"], "stable")

    def test_build_load_context_observation_handles_classifier_errors(self):
        monitor = self.make_monitor()
        monitor.stage3_recent_samples = []
        with patch(
            "pc_assistant.live_monitor.classify_load_context",
            side_effect=ValueError("invalid sample window"),
        ):
            observation = monitor.build_load_context_observation(now=100)

        self.assertEqual(observation["context"], "unknown")
        self.assertEqual(observation["tracker_status"], "unclassified")

    @patch("pc_assistant.live_monitor.history.record_and_compare")
    def test_save_history_continues_when_disk_is_unavailable(self, record_mock):
        monitor = self.make_monitor()
        monitor.last_history_update = 0
        monitor.disk = None
        monitor.events = []
        monitor.event_times = {}
        monitor.process_snapshot = {"by_ram": [], "by_cpu": []}
        monitor.last_process_update = 100
        monitor.build_load_context_observation = lambda now=None: {
            "context": "unknown",
            "status": "insufficient_data",
            "confidence": "none",
            "tracker_status": "unclassified",
            "samples": 0,
            "coverage_ratio": 0.0,
            "max_gap_seconds": 0.0,
        }

        monitor.save_history_if_due(now=100)

        record_mock.assert_called_once()
        info = record_mock.call_args.args[0]
        self.assertEqual(info["cpu_usage_percent"], monitor.raw_cpu)
        self.assertEqual(info["ram_used_percent"], monitor.raw_ram)
        self.assertIsNone(info["disk_used_percent"])
        self.assertIsNone(info["disk_free_gb"])
        self.assertEqual(monitor.last_history_update, 100)
        self.assertTrue(any("без дисковых показателей" in item for item in monitor.events))

    @patch("pc_assistant.live_monitor.history.record_and_compare")
    def test_save_history_persists_stage3_context(self, record_mock):
        monitor = self.make_monitor()
        monitor.last_history_update = 0
        monitor.disk = SimpleNamespace(
            percent=40,
            free=100 * 1024 ** 3,
        )
        monitor.process_snapshot = {"by_ram": [], "by_cpu": []}
        monitor.last_process_update = 100
        monitor.build_load_context_observation = lambda now=None: {
            "context": "moderate_load",
            "status": "classified",
            "confidence": "medium",
            "tracker_status": "stable",
            "samples": 100,
            "coverage_ratio": 0.9,
            "max_gap_seconds": 0.5,
        }

        monitor.save_history_if_due(now=100)

        record_mock.assert_called_once()
        self.assertEqual(
            record_mock.call_args.kwargs["load_context"]["context"],
            "moderate_load",
        )
        self.assertEqual(
            record_mock.call_args.kwargs["load_context"]["tracker_status"],
            "stable",
        )

    def test_stage3_analytics_runs_in_worker_and_updates_ui_on_poll(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.device_facts = {"processor": "Test CPU"}
        monitor.last_stage3_analytics_update = 0.0
        monitor.stage3_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage3_analytics_running = False
        monitor.stage3_analytics_thread = None

        class FakeLabel:
            text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        class ImmediateThread:
            def __init__(self, target, name=None, daemon=None):
                self.target = target

            def start(self):
                self.target()

        label = FakeLabel()
        monitor.stage3_analytics_label = label

        with patch(
            "pc_assistant.live_monitor.threading.Thread",
            ImmediateThread,
        ), patch(
            "pc_assistant.live_monitor.analyze_saved_device_context",
            return_value={"sample": "result"},
        ) as analyze_mock, patch(
            "pc_assistant.live_monitor.format_device_context_summary",
            return_value="Stage 3 personal profile ready",
        ) as format_mock:
            monitor.refresh_stage3_analytics(now=100)
            self.assertTrue(monitor.stage3_analytics_running)
            self.assertIn("выполняется", label.text)
            monitor.poll_stage3_analytics_result()

        analyze_mock.assert_called_once_with(monitor.device_facts)
        format_mock.assert_called_once_with({"sample": "result"})
        self.assertEqual(label.text, "Stage 3 personal profile ready")
        self.assertEqual(monitor.stage3_analytics_data, {"sample": "result"})
        self.assertFalse(monitor.stage3_analytics_running)
        self.assertIsNone(monitor.stage3_analytics_thread)

    def test_stage3_worker_failure_is_reported_without_crashing_ui(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.device_facts = {}
        monitor.last_stage3_analytics_update = 0.0
        monitor.stage3_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage3_analytics_running = False

        class FakeLabel:
            text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        class ImmediateThread:
            def __init__(self, target, **kwargs):
                self.target = target

            def start(self):
                self.target()

        monitor.stage3_analytics_label = FakeLabel()
        with patch(
            "pc_assistant.live_monitor.threading.Thread",
            ImmediateThread,
        ), patch(
            "pc_assistant.live_monitor.analyze_saved_device_context",
            side_effect=RuntimeError("context history unavailable"),
        ):
            monitor.refresh_stage3_analytics(now=100)
            monitor.poll_stage3_analytics_result()

        self.assertIn(
            "context history unavailable",
            monitor.stage3_analytics_label.text,
        )
        self.assertFalse(monitor.stage3_analytics_running)

    def test_stage3_refresh_is_throttled_while_worker_is_active(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor.last_stage3_analytics_update = 0.0
        monitor.stage3_analytics_running = True
        monitor.stage3_analytics_queue = queue.Queue(maxsize=1)

        with patch("pc_assistant.live_monitor.threading.Thread") as thread_mock:
            monitor.refresh_stage3_analytics(now=100)

        thread_mock.assert_not_called()

    def test_stage3_results_are_ignored_after_monitor_stops(self):
        monitor = self.make_monitor()
        monitor.running = False
        monitor.stage3_analytics_queue = queue.Queue(maxsize=1)
        monitor.stage3_analytics_queue.put((True, "late result"))
        monitor.stage3_analytics_running = True

        class FakeLabel:
            text = ""

            def config(self, **kwargs):
                self.text = kwargs.get("text", self.text)

        monitor.stage3_analytics_label = FakeLabel()
        monitor.poll_stage3_analytics_result()

        self.assertEqual(monitor.stage3_analytics_label.text, "")
        self.assertFalse(monitor.stage3_analytics_running)


    @patch("pc_assistant.live_monitor.history.record_and_compare")
    def test_stage3_classifier_failure_does_not_block_core_history(self, record_mock):
        monitor = self.make_monitor()
        monitor.last_history_update = 0
        monitor.disk = SimpleNamespace(
            percent=40,
            free=100 * 1024 ** 3,
        )
        monitor.process_snapshot = {"by_ram": [], "by_cpu": []}
        monitor.last_process_update = 100

        def fail_context(now=None):
            raise RuntimeError("Stage 3 classifier failed")

        monitor.build_load_context_observation = fail_context
        monitor.save_history_if_due(now=100)

        record_mock.assert_called_once()
        self.assertIsNone(record_mock.call_args.kwargs["load_context"])
        self.assertEqual(monitor.last_history_update, 100)

    def test_scroll_metrics_are_deferred_and_clamp_content_position(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None
        monitor._scroll_offset = 0.0
        monitor._content_height = 0
        monitor._viewport_height = 0
        monitor._last_content_size = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append((delay, callback))
                return "idle-job"

            def after_cancel(self, job_id):
                pass

        class FakeFrame:
            def __init__(self, requested_height, actual_height):
                self.requested_height = requested_height
                self.actual_height = actual_height
                self.positions = []

            def winfo_reqheight(self):
                return self.requested_height

            def winfo_height(self):
                return self.actual_height

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeViewport:
            def winfo_height(self):
                return 900

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame(2400, 2400)
        monitor.viewport = FakeViewport()
        monitor.scrollbar = FakeScrollbar()

        monitor.update_scroll_region()
        monitor.update_scroll_region()
        self.assertEqual(len(monitor.root.callbacks), 1)

        monitor.root.callbacks[0][1]()

        self.assertEqual(monitor._content_height, 2400)
        self.assertEqual(monitor._viewport_height, 900)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": 0})
        self.assertAlmostEqual(monitor.scrollbar.positions[-1][0], 0.0)
        self.assertAlmostEqual(monitor.scrollbar.positions[-1][1], 0.375)

        monitor._apply_scroll_offset(5000)
        self.assertEqual(monitor._scroll_offset, 1500)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": -1500})

    def test_scrollbar_commands_move_content_in_pixels(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 0.0

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}

            def after(self, delay, callback):
                self.callbacks["drag"] = callback
                return "drag-job"

            def after_cancel(self, job):
                self.callbacks.pop("drag", None)

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        monitor.scroll_content("scroll", 2, "units")
        self.assertEqual(monitor._scroll_offset, 96)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": -96})

        monitor.scroll_content("moveto", "0.5")
        self.assertEqual(monitor._scroll_offset, 96)
        monitor.root.callbacks["drag"]()
        self.assertEqual(monitor._scroll_offset, 750)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": -750})

    def test_mousewheel_partial_deltas_accumulate_in_clipped_frame_viewport(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 300.0
        monitor._wheel_delta_remainder = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append(callback)
                return "scroll-job"

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        monitor.on_mousewheel(SimpleNamespace(delta=60))
        self.assertEqual(monitor._scroll_offset, 300.0)
        monitor.on_mousewheel(SimpleNamespace(delta=60))

        self.assertEqual(monitor._scroll_offset, 300.0)
        self.assertEqual(monitor._pending_scroll_delta, -48.0)
        self.assertEqual(monitor._wheel_delta_remainder, 0.0)
        self.assertEqual(len(monitor.root.callbacks), 1)
        self.assertEqual(monitor.main_frame.positions, [])

        monitor.root.callbacks[0]()
        self.assertEqual(monitor._scroll_offset, 252.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": -252})


    def test_fast_mousewheel_burst_is_coalesced_into_one_frame_move(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 900.0
        monitor._wheel_delta_remainder = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []
                self.delays = []

            def after(self, delay, callback):
                self.delays.append(delay)
                self.callbacks.append(callback)
                return "scroll-job"

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def __init__(self):
                self.updates = []

            def set(self, first, last):
                self.updates.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        for _ in range(10):
            monitor.on_mousewheel(SimpleNamespace(delta=120))

        self.assertEqual(monitor._scroll_offset, 900.0)
        self.assertEqual(monitor._pending_scroll_delta, -480.0)
        self.assertEqual(len(monitor.root.callbacks), 1)
        self.assertEqual(monitor.root.delays, [16])
        self.assertEqual(monitor.main_frame.positions, [])

        monitor.root.callbacks[0]()

        self.assertEqual(monitor._scroll_offset, 420.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertEqual(monitor.main_frame.positions, [{"y": -420}])
        self.assertEqual(len(monitor.scrollbar.updates), 1)

    def test_scrollbar_command_commits_pending_wheel_movement_first(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 900.0
        monitor._pending_scroll_delta = -48.0
        monitor._scroll_update_job = "scroll-job"

        class FakeRoot:
            def __init__(self):
                self.cancelled = []
                self.callbacks = {}

            def after_cancel(self, job):
                self.cancelled.append(job)

            def after(self, delay, callback):
                self.callbacks["drag"] = callback
                return "drag-job"

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        monitor.scroll_content("moveto", "0.5")

        self.assertEqual(monitor.root.cancelled, ["scroll-job"])
        self.assertEqual(monitor._scroll_offset, 852.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertIsNone(monitor._scroll_update_job)
        monitor.root.callbacks["drag"]()
        self.assertEqual(monitor._scroll_offset, 750.0)
        self.assertEqual(monitor.main_frame.positions[-1], {"y": -750})

    def test_geometry_refresh_does_not_consume_pending_wheel_delta(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None
        monitor._scroll_offset = 900.0
        monitor._pending_scroll_delta = -96.0
        monitor._scroll_update_job = None
        monitor._last_content_size = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append((delay, callback))
                return "idle-job"

            def after_cancel(self, job_id):
                pass

        class FakeFrame:
            def winfo_reqheight(self):
                return 2400

            def winfo_height(self):
                return 2400

            def place_configure(self, **kwargs):
                pass

        class FakeViewport:
            def winfo_height(self):
                return 900

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.viewport = FakeViewport()
        monitor.scrollbar = FakeScrollbar()

        monitor.update_scroll_region()
        monitor.root.callbacks[0][1]()

        self.assertEqual(monitor._scroll_offset, 900.0)
        self.assertEqual(monitor._pending_scroll_delta, -96.0)

        monitor._flush_pending_scroll()

        self.assertEqual(monitor._scroll_offset, 804.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)

    def test_normal_wheel_input_works_after_a_fast_burst(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 900.0
        monitor._wheel_delta_remainder = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append(callback)
                return f"job-{len(self.callbacks)}"

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        for _ in range(10):
            monitor.on_mousewheel(SimpleNamespace(delta=120))

        monitor.root.callbacks[0]()
        self.assertEqual(monitor._scroll_offset, 420.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertIsNone(monitor._scroll_update_job)

        monitor.on_mousewheel(SimpleNamespace(delta=120))
        self.assertEqual(len(monitor.root.callbacks), 2)
        monitor.root.callbacks[1]()

        self.assertEqual(monitor._scroll_offset, 372.0)
        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertIsNone(monitor._scroll_update_job)

    def test_reversed_wheel_input_cancels_within_one_queued_frame(self):
        monitor = self.make_monitor()
        monitor._content_height = 2400
        monitor._viewport_height = 900
        monitor._scroll_offset = 300.0
        monitor._wheel_delta_remainder = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append(callback)
                return "scroll-job"

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        monitor.on_mousewheel(SimpleNamespace(delta=120))
        monitor.on_mousewheel(SimpleNamespace(delta=-120))

        self.assertEqual(monitor._pending_scroll_delta, 0.0)
        self.assertEqual(len(monitor.root.callbacks), 1)

        monitor.root.callbacks[0]()

        self.assertEqual(monitor._scroll_offset, 300.0)
        self.assertEqual(monitor.main_frame.positions, [])

    def test_scroll_region_expands_placed_frame_to_dynamic_content_height(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None
        monitor._scroll_offset = 0.0

        class FakeRoot:
            def after(self, delay, callback):
                self.callback = callback
                self.delay = delay
                return "idle-job"

            def after_cancel(self, job_id):
                pass

            def update_idletasks(self):
                pass

        class FakeFrame:
            def __init__(self):
                self.place_calls = []

            def winfo_reqheight(self):
                return 2600

            def winfo_height(self):
                return 900

            def place_configure(self, **kwargs):
                self.place_calls.append(kwargs)

        class FakeViewport:
            def winfo_height(self):
                return 900

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.viewport = FakeViewport()
        monitor.scrollbar = FakeScrollbar()

        monitor._apply_scroll_region()

        self.assertEqual(monitor._content_height, 2600)
        self.assertIn({"height": 2600}, monitor.main_frame.place_calls)
        self.assertIn({"y": 0}, monitor.main_frame.place_calls)
        self.assertEqual(monitor._viewport_height, 900)

    def test_scroll_layout_remains_active_while_monitoring_is_paused(self):
        monitor = self.make_monitor()
        monitor.running = False
        monitor._window_alive = True
        monitor._scroll_region_job = None
        monitor._scroll_offset = 0.0

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}
                self.cancelled = []

            def after(self, delay, callback):
                self.callbacks["layout"] = (delay, callback)
                return "layout-job"

            def after_cancel(self, job_id):
                self.cancelled.append(job_id)
                self.callbacks.pop("layout", None)

            def update_idletasks(self):
                pass

        class FakeFrame:
            def __init__(self):
                self.place_calls = []

            def winfo_reqheight(self):
                return 2400

            def place_configure(self, **kwargs):
                self.place_calls.append(kwargs)

        class FakeViewport:
            def winfo_height(self):
                return 900

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.viewport = FakeViewport()
        monitor.scrollbar = FakeScrollbar()

        monitor.update_scroll_region(force=True)

        self.assertEqual(monitor._scroll_region_job, "layout-job")
        self.assertEqual(monitor.root.callbacks["layout"][0], 16)

        # A paused monitor still has a live window and must resize its content.
        monitor._apply_scroll_region()

        self.assertEqual(monitor._content_height, 2400)
        self.assertIn({"height": 2400}, monitor.main_frame.place_calls)
        self.assertTrue(monitor.scrollbar.positions)

    def test_close_cancels_pending_layout_jobs_even_if_monitoring_is_paused(self):
        monitor = self.make_monitor()
        monitor.running = False
        monitor._window_alive = True
        monitor._scroll_region_job = "layout-job"
        monitor._scroll_update_job = "wheel-job"
        monitor._scrollbar_update_job = "drag-job"

        class FakeRoot:
            def __init__(self):
                self.cancelled = []
                self.destroy_calls = 0

            def after_cancel(self, job):
                self.cancelled.append(job)

            def destroy(self):
                self.destroy_calls += 1

        monitor.root = FakeRoot()
        monitor.close()

        self.assertFalse(monitor._window_alive)
        self.assertEqual(
            monitor.root.cancelled,
            ["layout-job", "wheel-job", "drag-job"],
        )
        self.assertEqual(monitor.root.destroy_calls, 1)
        self.assertIsNone(monitor._scroll_region_job)
        self.assertIsNone(monitor._scroll_update_job)
        self.assertIsNone(monitor._scrollbar_update_job)

    def test_force_layout_refresh_restarts_the_pending_measurement_timer(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}
                self.cancelled = []
                self.next_id = 0

            def after(self, delay, callback):
                self.next_id += 1
                job_id = f"job-{self.next_id}"
                self.callbacks[job_id] = (delay, callback)
                return job_id

            def after_cancel(self, job_id):
                self.cancelled.append(job_id)
                self.callbacks.pop(job_id, None)

        monitor.root = FakeRoot()

        monitor.update_scroll_region()
        first_job = monitor._scroll_region_job
        monitor.update_scroll_region(force=True)

        self.assertEqual(monitor.root.cancelled, [first_job])
        self.assertNotEqual(monitor._scroll_region_job, first_job)
        self.assertEqual(
            monitor.root.callbacks[monitor._scroll_region_job][0],
            16,
        )
        self.assertEqual(len(monitor.root.callbacks), 1)

    def test_scroll_region_flushes_tk_geometry_before_reading_content_height(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None
        monitor._scroll_offset = 0.0

        class FakeRoot:
            def __init__(self):
                self.geometry_flushed = False

            def update_idletasks(self):
                self.geometry_flushed = True

        class FakeFrame:
            def __init__(self, root):
                self.root = root
                self.place_calls = []

            def winfo_reqheight(self):
                if not self.root.geometry_flushed:
                    return 1200
                return 2600

            def place_configure(self, **kwargs):
                self.place_calls.append(kwargs)

        class FakeViewport:
            def winfo_height(self):
                return 900

        class FakeScrollbar:
            def set(self, first, last):
                pass

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame(monitor.root)
        monitor.viewport = FakeViewport()
        monitor.scrollbar = FakeScrollbar()

        monitor._apply_scroll_region()

        self.assertTrue(monitor.root.geometry_flushed)
        self.assertEqual(monitor._content_height, 2600)
        self.assertIn({"height": 2600}, monitor.main_frame.place_calls)

    def test_responsive_reflow_forces_scroll_measurement_after_wrap_changes(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}
                self.cancelled = []
                self.next_id = 0

            def after(self, delay, callback):
                self.next_id += 1
                job_id = f"job-{self.next_id}"
                self.callbacks[job_id] = (delay, callback)
                return job_id

            def after_cancel(self, job_id):
                self.cancelled.append(job_id)
                self.callbacks.pop(job_id, None)

        class FakeLabel:
            def __init__(self):
                self.wraplength = 800
                self.configured = []

            def winfo_exists(self):
                return True

            def keys(self):
                return ("wraplength",)

            def cget(self, key):
                return self.wraplength

            def configure(self, **kwargs):
                self.configured.append(kwargs)
                self.wraplength = kwargs["wraplength"]

            def winfo_children(self):
                return []

        class FakeFrame:
            def __init__(self, children=()):
                self.children = list(children)

            def winfo_children(self):
                return self.children

        class FakeViewport:
            def winfo_width(self):
                return 600

        label = FakeLabel()
        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame([label])
        monitor.viewport = FakeViewport()
        monitor._responsive_wrap_labels = [label]

        # Simulate the viewport Configure handler scheduling an early
        # measurement before the responsive label handler runs.
        monitor.update_scroll_region()
        first_job = monitor._scroll_region_job
        monitor._update_responsive_wrap_lengths(SimpleNamespace(width=600))

        self.assertEqual(label.wraplength, 528)
        self.assertEqual(label.configured, [{"wraplength": 528}])
        self.assertEqual(monitor.root.cancelled, [first_job])
        self.assertNotEqual(monitor._scroll_region_job, first_job)
        self.assertEqual(
            monitor.root.callbacks[monitor._scroll_region_job][0],
            16,
        )

    def test_responsive_reflow_skips_geometry_refresh_when_wrap_is_unchanged(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None

        class FakeRoot:
            def __init__(self):
                self.calls = 0

            def after(self, delay, callback):
                self.calls += 1
                return "job"

        class FakeLabel:
            def winfo_exists(self):
                return True

            def keys(self):
                return ("wraplength",)

            def cget(self, key):
                return 528

            def configure(self, **kwargs):
                raise AssertionError("unchanged wraplength must not be reconfigured")

            def winfo_children(self):
                return []

        class FakeFrame:
            def winfo_children(self):
                return [label]

        class FakeViewport:
            def winfo_width(self):
                return 600

        label = FakeLabel()
        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.viewport = FakeViewport()
        monitor._responsive_wrap_labels = [label]

        monitor._update_responsive_wrap_lengths(SimpleNamespace(width=600))

        self.assertEqual(monitor.root.calls, 0)
        self.assertIsNone(monitor._scroll_region_job)

    def test_real_tk_layout_reflows_long_live_text_without_panel_overlap(self):
        monitor = LiveMonitor.__new__(LiveMonitor)

        try:
            root = tk.Tk()
        except tk.TclError as error:
            self.skipTest(f"Tk display is unavailable: {error}")

        self.addCleanup(root.destroy)
        root.geometry("900x900")
        root.minsize(750, 600)

        monitor.root = root
        monitor.running = True
        monitor.viewport = tk.Frame(root, bg="#171b24", highlightthickness=0)
        monitor.viewport.pack(side="left", fill="both", expand=True)
        monitor.scrollbar = tk.Scrollbar(root, orient="vertical")
        monitor.scrollbar.pack(side="right", fill="y")
        monitor.main_frame = tk.Frame(monitor.viewport, bg="#171b24")
        monitor.main_frame.place(x=0, y=0, relwidth=1)

        monitor._scroll_region_job = None
        monitor._scroll_offset = 0.0
        monitor._content_height = 0
        monitor._viewport_height = 0
        monitor._last_content_size = None
        monitor._wheel_delta_remainder = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None
        monitor._pending_scroll_offset = None
        monitor._scrollbar_update_job = None
        monitor._scrollbar_dragging = False
        monitor._responsive_wrap_labels = []

        monitor.device_profile = {
            "profile_name": "Обычный пользователь",
            "os": "Windows",
            "architecture": "x64",
            "processor": "Test CPU",
            "cpu_cores": 4,
            "cpu_threads": 8,
            "ram_total_gb": 16,
            "system_drive": "C:",
            "disk_free_gb": 100,
        }
        monitor.explanation_style = "casual"

        monitor.main_frame.bind("<Configure>", monitor.update_scroll_region)
        monitor.viewport.bind("<Configure>", monitor.resize_scroll_frame)
        monitor.viewport.bind(
            "<Configure>",
            monitor._update_responsive_wrap_lengths,
            add="+",
        )

        monitor.create_interface()

        # Exercise the same live text areas that grow during normal monitoring.
        long_text = (
            "Подробное диагностическое объяснение с дополнительными "
            "показателями и контекстом, которое должно переноситься "
            "по доступной ширине интерфейса. "
        ) * 18
        monitor.disk_label.config(text=long_text)
        monitor.device_label.config(text=long_text)
        monitor.analytics_label.config(text=long_text)
        monitor.stage2_analytics_label.config(text=long_text)
        monitor.stage3_analytics_label.config(text=long_text)
        monitor.diagnosis_label.config(text=long_text)
        monitor.stage4_recommendation_label.config(text=long_text)
        monitor.ram_processes.config(text=(long_text + "\n") * 8)
        monitor.cpu_processes.config(text=(long_text + "\n") * 8)
        monitor.events_label.config(text=(long_text + "\n") * 8)

        # Also rebuild the dynamic feedback subtree after geometry bindings
        # have been installed, as happens when recommendation results change.
        monitor._stage4_feedback_tokens = {}
        monitor._stage4_feedback_values = {}
        monitor._stage4_feedback_status = {}
        monitor._stage4_feedback_signature = None
        monitor._stage4_feedback_storage_ready = True
        monitor.stage4_feedback_summary = {
            "period_days": 90,
            "total_responses": 1,
            "helpfulness": {"helpful": 1},
            "outcomes": {"improved": 1},
        }
        monitor.render_stage4_feedback_controls({
            "status": "available",
            "items": [{
                "recommendation_id": "test-recommendation",
                "issue_id": "test-issue",
                "title": "Подробная рекомендация для проверки переноса текста " * 4,
                "evidence": long_text,
            }],
        })

        for width in (900, 750, 1100, 760, 900):
            root.geometry(f"{width}x900")
            root.update()
            monitor._update_responsive_wrap_lengths(
                SimpleNamespace(width=monitor.viewport.winfo_width())
            )
            root.update_idletasks()
            monitor._apply_scroll_region()
            root.update_idletasks()

            children = [
                child
                for child in monitor.main_frame.winfo_children()
                if child.winfo_manager() == "pack"
            ]
            children.sort(key=lambda child: child.winfo_y())

            for previous, current in zip(children, children[1:]):
                previous_bottom = (
                    previous.winfo_y() + previous.winfo_height()
                )
                self.assertLessEqual(
                    previous_bottom,
                    current.winfo_y() + 1,
                    msg=(
                        f"Packed panels overlap at width {width}: "
                        f"{previous.winfo_class()} ends at {previous_bottom}, "
                        f"{current.winfo_class()} starts at {current.winfo_y()}"
                    ),
                )

            last_bottom = max(
                (
                    child.winfo_y() + child.winfo_height()
                    for child in children
                ),
                default=0,
            )
            self.assertGreaterEqual(monitor._content_height, last_bottom)
            self.assertGreaterEqual(
                monitor.main_frame.winfo_height(),
                last_bottom,
            )

        # Exercise rapid thumb movement and wheel bursts against the real Tk widgets.
        monitor._on_scrollbar_press()
        for fraction in (0.05, 0.9, 0.2, 0.8, 0.4, 1.0, 0.0, 0.65):
            monitor.scroll_content("moveto", str(fraction))
        root.update()
        monitor._on_scrollbar_release()
        root.update_idletasks()
        self.assertGreaterEqual(monitor._scroll_offset, 0.0)
        self.assertLessEqual(
            monitor._scroll_offset,
            max(0, monitor._content_height - monitor._viewport_height),
        )

        for _ in range(24):
            monitor.on_mousewheel(SimpleNamespace(delta=-120))
        monitor._commit_pending_wheel_scroll()
        root.update_idletasks()

        # Pausing data collection must not disable responsive layout updates.
        monitor.running = False
        previous_event_height = monitor.events_label.winfo_reqheight()
        monitor.events_label.config(text=(long_text + "\\n") * 40)
        root.update_idletasks()
        self.assertGreater(
            monitor.events_label.winfo_reqheight(),
            previous_event_height,
        )
        monitor.update_scroll_region(force=True)
        pending_layout = monitor._scroll_region_job
        self.assertIsNotNone(pending_layout)
        root.after_cancel(pending_layout)
        monitor._scroll_region_job = None
        monitor._apply_scroll_region()
        last_bottom = max(
            child.winfo_y() + child.winfo_height()
            for child in monitor.main_frame.winfo_children()
            if child.winfo_manager() == "pack"
        )
        self.assertGreaterEqual(monitor._content_height, last_bottom)

    def test_content_geometry_binding_covers_nested_panels(self):
        monitor = self.make_monitor()

        class FakeWidget:
            def __init__(self, children=()):
                self.children = list(children)
                self.bindings = []

            def bind(self, sequence, callback, add=None):
                self.bindings.append((sequence, callback, add))

            def winfo_children(self):
                return self.children

        nested = FakeWidget()
        child = FakeWidget([nested])
        monitor.main_frame = FakeWidget([child])

        monitor._bind_content_geometry_notifications()

        self.assertEqual(len(monitor.main_frame.bindings), 1)
        self.assertEqual(len(child.bindings), 1)
        self.assertEqual(len(nested.bindings), 1)
        self.assertTrue(all(
            binding[0] == "<Configure>"
            for widget in (monitor.main_frame, child, nested)
            for binding in widget.bindings
        ))

    def test_resize_scroll_frame_schedules_metrics_refresh(self):
        monitor = self.make_monitor()
        monitor.running = True
        monitor._scroll_region_job = None

        class FakeRoot:
            def __init__(self):
                self.callbacks = []

            def after(self, delay, callback):
                self.callbacks.append((delay, callback))
                return "idle-job"

            def after_cancel(self, job_id):
                pass

        monitor.root = FakeRoot()
        monitor.resize_scroll_frame(SimpleNamespace(width=760, height=800))

        self.assertEqual(len(monitor.root.callbacks), 1)
        self.assertEqual(monitor._scroll_region_job, "idle-job")

    def test_repeated_scrollbar_drag_is_coalesced_and_keeps_latest_position(self):
        monitor = self.make_monitor()
        monitor._content_height = 3000
        monitor._viewport_height = 900
        monitor._scroll_offset = 0.0
        monitor._pending_scroll_delta = 0.0
        monitor._scroll_update_job = None
        monitor._pending_scroll_offset = None
        monitor._scrollbar_update_job = None
        monitor._scrollbar_dragging = False

        class FakeRoot:
            def __init__(self):
                self.callbacks = {}
                self.cancelled = []
                self.next_id = 0

            def after(self, delay, callback):
                self.next_id += 1
                job_id = f"job-{self.next_id}"
                self.callbacks[job_id] = callback
                return job_id

            def after_cancel(self, job_id):
                self.cancelled.append(job_id)

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()

        monitor._on_scrollbar_press()
        # Rapidly reverse direction several times before the next render.
        fractions = (0.10, 0.35, 0.72, 0.94, 0.48, 0.08, 0.63)
        for fraction in fractions:
            monitor.scroll_content("moveto", str(fraction))

        self.assertEqual(len(monitor.main_frame.positions), 0)
        self.assertEqual(len(monitor.root.callbacks), 1)
        self.assertAlmostEqual(monitor._pending_scroll_offset, 2100 * 0.63)
        # Do not feed thumb coordinates back while the pointer is dragging.
        self.assertEqual(monitor.scrollbar.positions, [])

        callback = next(iter(monitor.root.callbacks.values()))
        callback()

        expected_offset = 2100 * 0.63
        self.assertAlmostEqual(monitor._scroll_offset, expected_offset)
        self.assertEqual(
            monitor.main_frame.positions,
            [{"y": -int(round(expected_offset))}],
        )
        self.assertEqual(monitor.scrollbar.positions, [])

        monitor._on_scrollbar_release()
        self.assertFalse(monitor._scrollbar_dragging)
        self.assertEqual(len(monitor.scrollbar.positions), 1)

    def test_scrollbar_drag_release_flushes_final_pending_position(self):
        monitor = self.make_monitor()
        monitor._content_height = 2000
        monitor._viewport_height = 500
        monitor._scroll_offset = 0.0
        monitor._pending_scroll_offset = None
        monitor._scrollbar_update_job = None
        monitor._scrollbar_dragging = False

        class FakeRoot:
            def __init__(self):
                self.callback = None
                self.cancelled = []

            def after(self, delay, callback):
                self.callback = callback
                return "drag-job"

            def after_cancel(self, job_id):
                self.cancelled.append(job_id)

        class FakeFrame:
            def __init__(self):
                self.positions = []

            def place_configure(self, **kwargs):
                self.positions.append(kwargs)

        class FakeScrollbar:
            def __init__(self):
                self.positions = []

            def set(self, first, last):
                self.positions.append((first, last))

        monitor.root = FakeRoot()
        monitor.main_frame = FakeFrame()
        monitor.scrollbar = FakeScrollbar()
        monitor._on_scrollbar_press()
        monitor.scroll_content("moveto", "0.8")
        monitor._on_scrollbar_release()

        self.assertAlmostEqual(monitor._scroll_offset, 1200.0)
        self.assertIsNone(monitor._pending_scroll_offset)
        self.assertEqual(monitor.main_frame.positions, [{"y": -1200}])
        self.assertEqual(len(monitor.scrollbar.positions), 1)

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


    def test_stage4_renderer_uses_fresh_process_and_diagnostic_context(self):
        monitor = self.make_monitor()
        monitor.diagnoses = [{
            "issue_id": "cpu_pressure",
            "level": "warning",
            "priority": 2,
            "confidence": "medium",
            "title": "Высокая нагрузка CPU",
            "evidence": "CPU: 95%",
        }]
        monitor.process_snapshot = {
            "timestamp": 100.0,
            "by_cpu": [{"name": "browser.exe", "cpu_percent": 18.0}],
            "by_ram": [],
        }
        monitor.device_profile = {}
        monitor.current_load_context = {
            "context": "moderate_load",
            "tracker_status": "stable",
        }
        monitor.stage2_analytics_data = None
        monitor.stage3_analytics_data = None

        with patch("pc_assistant.live_monitor.time.monotonic", return_value=100.5):
            text = monitor.render_stage4_recommendations()

        self.assertIn("browser.exe", text)
        self.assertIn("ПОДХОДЯЩИЕ ДЕЙСТВИЯ", text)
        self.assertIn("ничего не меняет автоматически", text)

    def test_stage4_renderer_does_not_recommend_actions_when_healthy(self):
        monitor = self.make_monitor()
        monitor.diagnoses = []
        monitor.diagnostic_status = "healthy"
        monitor.stage2_analytics_data = None
        monitor.stage3_analytics_data = None

        text = monitor.render_stage4_recommendations()
        self.assertIn("нет активных диагностических предупреждений", text.lower())


    def test_stage4_feedback_saves_only_the_explicit_user_choice(self):
        class FakeStore:
            def __init__(self):
                self.calls = []

            def record_feedback(self, **kwargs):
                self.calls.append(kwargs)

            def get_feedback_summary(self):
                return {
                    "period_days": 90,
                    "total_responses": len(self.calls),
                    "helpfulness": {
                        "helpful": 1,
                        "not_helpful": 0,
                        "unsure": 0,
                        "unanswered": 0,
                    },
                    "outcomes": {
                        "improved": 0,
                        "unchanged": 0,
                        "worsened": 0,
                        "not_checked": 0,
                        "unanswered": 1,
                    },
                }

        monitor = self.make_monitor()
        store = FakeStore()
        monitor.stage4_feedback_store = store
        monitor._stage4_feedback_values = {}
        monitor._stage4_feedback_status = {}
        monitor._stage4_feedback_signature = "old"
        monitor.stage4_recommendation_result = {"status": "available"}
        monitor._stage4_feedback_storage_ready = False
        monitor.render_stage4_feedback_controls = lambda result: None

        monitor.save_stage4_feedback(
            "12345678-1234-4234-8234-123456789abc",
            "cpu_pressure:review_cpu_processes",
            "cpu_pressure",
            "helpfulness",
            "helpful",
        )

        self.assertEqual(len(store.calls), 1)
        self.assertEqual(store.calls[0]["helpfulness"], "helpful")
        self.assertNotIn("process_name", store.calls[0])
        self.assertEqual(
            monitor._stage4_feedback_values[
                "12345678-1234-4234-8234-123456789abc"
            ]["helpfulness"],
            "helpful",
        )
        self.assertEqual(monitor._stage4_feedback_status[
            "12345678-1234-4234-8234-123456789abc"
        ], "saved")

    def test_stage4_feedback_storage_failure_does_not_break_monitor(self):
        class FailingStore:
            def record_feedback(self, **kwargs):
                raise OSError("feedback database unavailable")

        monitor = self.make_monitor()
        monitor.stage4_feedback_store = FailingStore()
        monitor._stage4_feedback_values = {}
        monitor._stage4_feedback_status = {}
        monitor._stage4_feedback_signature = "old"
        monitor.stage4_recommendation_result = {"status": "available"}
        monitor.render_stage4_feedback_controls = lambda result: None

        monitor.save_stage4_feedback(
            "22345678-1234-4234-8234-123456789abc",
            "ram_pressure:review_ram_processes",
            "ram_pressure",
            "outcome",
            "unchanged",
        )

        self.assertEqual(
            monitor._stage4_feedback_status[
                "22345678-1234-4234-8234-123456789abc"
            ],
            "error",
        )
        self.assertNotIn(
            "22345678-1234-4234-8234-123456789abc",
            monitor._stage4_feedback_values,
        )

if __name__ == "__main__":
    unittest.main(verbosity=2)
