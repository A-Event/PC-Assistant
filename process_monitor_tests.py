
import unittest
from unittest.mock import patch

from pc_assistant.process_monitor import ProcessMonitor


class FakeProcess:

    def __init__(self, pid, name, memory, cpu_values, create_time=1.0):

        self.pid = pid
        self.info = {
            "pid": pid,
            "name": name,
            "memory_info": type(
                "MemoryInfo",
                (),
                {"rss": memory},
            )(),
            "create_time": create_time,
        }

        self.cpu_values = iter(cpu_values)

    def cpu_percent(self, interval=None):
        return next(self.cpu_values, 0.0)


class ProcessMonitorTests(unittest.TestCase):

    def test_update_returns_expected_structure(self):

        monitor = ProcessMonitor()

        fake = FakeProcess(
            123,
            "test.exe",
            100 * 1024 ** 2,
            [0, 20, 30],
        )

        with patch(
            "pc_assistant.process_monitor.psutil.process_iter",
            return_value=[fake],
        ), patch(
            "pc_assistant.process_monitor.psutil.cpu_count",
            return_value=2,
        ):

            first = monitor.update()
            second = monitor.update()

        self.assertIn("by_ram", first)
        self.assertIn("by_cpu", first)
        self.assertEqual(
            second["by_cpu"][0]["cpu_percent"],
            15.0,
        )

    def test_memory_is_grouped_correctly(self):

        monitor = ProcessMonitor()

        fake = FakeProcess(
            123,
            "test.exe",
            200 * 1024 ** 2,
            [0, 10],
        )

        with patch(
            "pc_assistant.process_monitor.psutil.process_iter",
            return_value=[fake],
        ):

            result = monitor.update()

        self.assertEqual(
            result["by_ram"][0]["memory_mb"],
            200.0,
        )

    def test_snapshot_preserves_per_pid_identity_for_same_name(self):
        monitor = ProcessMonitor()
        first = FakeProcess(
            111,
            "worker.exe",
            100 * 1024 ** 2,
            [0, 20],
            create_time=1000.0,
        )
        second = FakeProcess(
            222,
            "worker.exe",
            200 * 1024 ** 2,
            [0, 40],
            create_time=2000.0,
        )

        with patch(
            "pc_assistant.process_monitor.psutil.process_iter",
            return_value=[first, second],
        ), patch(
            "pc_assistant.process_monitor.psutil.cpu_count",
            return_value=2,
        ):
            snapshot = monitor.update()

        grouped = snapshot["by_ram"][0]
        self.assertEqual(grouped["process_count"], 2)
        self.assertEqual(
            {
                (item["pid"], item["create_time"])
                for item in grouped["instances"]
            },
            {(111, 1000.0), (222, 2000.0)},
        )
        grouped["instances"][0]["pid"] = -1
        self.assertNotEqual(
            monitor.by_ram[0]["instances"][0]["pid"],
            -1,
        )

    def test_reused_pid_replaces_cached_process_object(self):
        monitor = ProcessMonitor()
        first = FakeProcess(
            123,
            "old.exe",
            100 * 1024 ** 2,
            [0, 20, 20],
            create_time=100.0,
        )
        with patch(
            "pc_assistant.process_monitor.psutil.process_iter",
            return_value=[first],
        ):
            monitor.update()
            monitor.update()

        replacement = FakeProcess(
            123,
            "new.exe",
            200 * 1024 ** 2,
            [0, 30, 30],
            create_time=200.0,
        )
        with patch(
            "pc_assistant.process_monitor.psutil.process_iter",
            return_value=[replacement],
        ):
            result = monitor.update()

        self.assertIs(monitor.process_objects[123], replacement)
        self.assertEqual(monitor.process_start_times[123], 200.0)
        self.assertEqual(result["by_ram"][0]["name"], "new.exe")

    def test_reset_clears_state(self):

        monitor = ProcessMonitor()

        monitor.process_objects[123] = object()
        monitor.by_ram = [{"name": "test.exe"}]
        monitor.by_cpu = [{"name": "test.exe"}]

        monitor.reset()

        self.assertEqual(monitor.process_objects, {})
        self.assertEqual(monitor.process_start_times, {})
        self.assertEqual(monitor.by_ram, [])
        self.assertEqual(monitor.by_cpu, [])
        self.assertIsNone(monitor.last_update)


if __name__ == "__main__":
    unittest.main(verbosity=2)
