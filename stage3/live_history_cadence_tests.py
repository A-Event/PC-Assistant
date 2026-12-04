"""Stage 3 persistence cadence stays lighter than core history cadence."""

import unittest
from types import SimpleNamespace
from unittest.mock import patch

from pc_assistant.live_monitor import LiveMonitor


class Stage3HistoryCadenceTests(unittest.TestCase):
    def test_context_tracking_runs_each_core_tick_but_persistence_is_throttled(self):
        monitor = LiveMonitor.__new__(LiveMonitor)
        monitor.last_history_update = 0.0
        monitor.last_stage3_history_update = None
        monitor.disk = SimpleNamespace(
            percent=40,
            free=100 * 1024 ** 3,
        )
        monitor.raw_cpu = 12.0
        monitor.raw_ram = 45.0
        monitor.available_ram = 8.0
        monitor.last_process_update = 100.0
        monitor.process_snapshot = {"by_ram": [], "by_cpu": []}
        observation_times = []

        def observe(now=None):
            observation_times.append(now)
            return {
                "context": "low_load",
                "status": "classified",
                "confidence": "medium",
                "tracker_status": "stable",
                "samples": 120,
                "coverage_ratio": 0.9,
                "max_gap_seconds": 0.5,
            }

        monitor.build_load_context_observation = observe

        with patch(
            "pc_assistant.live_monitor.history.record_and_compare"
        ) as record_mock:
            monitor.save_history_if_due(now=100.0)
            monitor.save_history_if_due(now=105.0)
            monitor.save_history_if_due(now=115.0)

        self.assertEqual(observation_times, [100.0, 105.0, 115.0])
        self.assertEqual(record_mock.call_count, 3)
        self.assertEqual(
            record_mock.call_args_list[0].kwargs["load_context"]["context"],
            "low_load",
        )
        self.assertIsNone(record_mock.call_args_list[1].kwargs["load_context"])
        self.assertEqual(
            record_mock.call_args_list[2].kwargs["load_context"]["context"],
            "low_load",
        )
        self.assertEqual(monitor.last_stage3_history_update, 115.0)


if __name__ == "__main__":
    unittest.main()
