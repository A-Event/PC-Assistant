
import tempfile
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from pc_assistant import history


class HistoryTests(unittest.TestCase):

    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()

        self.database = (
            Path(self.temp_dir.name) / "test.db"
        )

        self.path_patcher = patch.object(
            history,
            "DATABASE_PATH",
            self.database,
        )

        self.path_patcher.start()

        history.initialize_database()

    def tearDown(self):
        self.path_patcher.stop()
        self.temp_dir.cleanup()

    def make_info(self, cpu=30, ram=60):
        return {
            "cpu_usage_percent": cpu,
            "ram_used_percent": ram,
            "ram_available_gb": 5.0,
            "disk_used_percent": 50.0,
            "disk_free_gb": 200.0,
        }

    def test_existing_database_is_migrated_to_user_data_location(self):
        with tempfile.TemporaryDirectory() as folder:
            legacy = Path(folder) / "legacy.db"
            target = Path(folder) / "user-data" / "pc_assistant.db"

            with closing(history.sqlite3.connect(legacy)) as connection:
                connection.execute(
                    "CREATE TABLE migration_marker (value TEXT)"
                )
                connection.execute(
                    "INSERT INTO migration_marker (value) VALUES ('preserved')"
                )
                connection.commit()

            with patch.object(history, "DATABASE_PATH", target), patch.object(
                history, "DEFAULT_DATABASE_PATH", target
            ), patch.object(history, "LEGACY_DATABASE_PATH", legacy):
                history.initialize_database()

                self.assertTrue(target.exists())
                with closing(history.sqlite3.connect(target)) as connection:
                    row = connection.execute(
                        "SELECT value FROM migration_marker"
                    ).fetchone()

            self.assertEqual(row[0], "preserved")

    def test_database_initialization(self):
        self.assertTrue(self.database.exists())

        with closing(
            history.sqlite3.connect(self.database)
        ) as connection:

            tables = {
                row[0]
                for row in connection.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'table'
                """)
            }

        self.assertIn("system_snapshots", tables)
        self.assertIn("process_snapshots", tables)
        self.assertIn("process_instance_snapshots", tables)

    def test_record_and_read_system_history(self):
        result = history.record_and_compare(
            self.make_info()
        )

        self.assertFalse(result["has_previous"])
        self.assertEqual(len(history.get_history()), 1)

    def test_previous_snapshot_comparison(self):
        history.record_and_compare(
            self.make_info(cpu=30, ram=60)
        )

        result = history.record_and_compare(
            self.make_info(cpu=40, ram=65)
        )

        self.assertTrue(result["has_previous"])
        self.assertEqual(result["cpu_difference"], 10)
        self.assertEqual(result["ram_difference"], 5)

    def test_process_history_is_saved(self):
        processes = {
            "by_ram": [
                {
                    "name": "chrome.exe",
                    "memory": 1200,
                    "cpu": 5,
                }
            ],
            "by_cpu": [
                {
                    "name": "chrome.exe",
                    "memory": 1200,
                    "cpu": 5,
                }
            ],
        }

        result = history.record_and_compare(
            self.make_info(),
            processes,
        )

        process_history = history.get_process_history()

        self.assertEqual(result["processes_saved"], 1)
        self.assertEqual(len(process_history), 1)
        self.assertEqual(
            process_history[0]["process_name"],
            "chrome.exe",
        )

    def test_process_instance_history_saves_pid_and_start_time(self):
        instances = [
            {
                "pid": 101,
                "create_time": 1000.25,
                "memory_mb": 450.0,
                "cpu_percent": 12.5,
            },
            {
                "pid": 202,
                "create_time": 2000.5,
                "memory_mb": 800.0,
                "cpu_percent": 35.0,
            },
        ]
        processes = {
            "by_ram": [{
                "name": "same.exe",
                "memory_mb": 1250,
                "cpu_percent": 47.5,
                "instances": instances,
            }],
            "by_cpu": [{
                "name": "same.exe",
                "memory_mb": 1250,
                "cpu_percent": 47.5,
                "instances": instances,
            }],
        }

        result = history.record_and_compare(self.make_info(), processes)
        rows = history.get_process_instance_history(process_name="same.exe")

        self.assertEqual(result["process_instances_saved"], 2)
        self.assertEqual(len(rows), 2)
        self.assertEqual(
            {(row["process_pid"], row["process_create_time"]) for row in rows},
            {(101, 1000.25), (202, 2000.5)},
        )
        self.assertEqual(
            len(history.get_process_instance_history(process_pid=202)),
            1,
        )
        self.assertEqual(
            len(history.get_process_instance_history(
                process_pid=202,
                process_create_time=2000.5,
            )),
            1,
        )

    def test_legacy_process_rows_remain_readable_after_new_schema_init(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.execute("""
                INSERT INTO process_snapshots (
                    timestamp, process_name, memory_mb, cpu_percent
                )
                VALUES (?, ?, ?, ?)
            """, ("2026-01-01T00:00:00+00:00", "legacy.exe", 300, 5))
            connection.commit()

        history.initialize_database()

        rows = history.get_process_history(process_name="legacy.exe")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["memory_mb"], 300)
        self.assertEqual(history.get_process_instance_history(), [])

    def test_old_call_without_processes_still_works(self):
        result = history.record_and_compare(
            self.make_info()
        )

        self.assertEqual(result["processes_saved"], 0)

    def test_trend_needs_enough_samples(self):
        result = history.record_and_compare(
            self.make_info()
        )

        self.assertEqual(
            result["trend"]["ram"]["status"],
            "insufficient_data",
        )

    def test_stable_trend(self):
        for _ in range(8):
            history.record_and_compare(
                self.make_info(cpu=30, ram=60)
            )

        result = history.record_and_compare(
            self.make_info(cpu=31, ram=60.5)
        )

        self.assertEqual(
            result["trend"]["ram"]["status"],
            "stable",
        )

    def test_gradual_ram_growth(self):
        values = [50, 50.5, 51, 52, 53, 54, 55, 56]

        for value in values:
            history.record_and_compare(
                self.make_info(ram=value)
            )

        result = history.record_and_compare(
            self.make_info(ram=57)
        )

        self.assertEqual(
            result["trend"]["ram"]["status"],
            "rising",
        )

    def test_invalid_measurements_are_rejected(self):
        info = self.make_info()
        info["cpu_usage_percent"] = float("nan")

        with self.assertRaises(ValueError):
            history.record_and_compare(info)

    def test_process_trend(self):
        for memory in [100, 110, 120, 140, 160, 180, 200, 220]:
            processes = {
                "by_ram": [{
                    "name": "chrome.exe",
                    "memory": memory,
                    "cpu": 5,
                }]
            }

            history.record_and_compare(
                self.make_info(),
                processes,
            )

        result = history.analyze_process_history(
            "chrome.exe"
        )

        self.assertEqual(result["samples"], 8)
        self.assertEqual(
            result["memory"]["status"],
            "rising",
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
