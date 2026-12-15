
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
        self.assertIn("load_context_snapshots", tables)

    def test_disk_unavailable_does_not_block_core_history(self):
        info = self.make_info()
        info["disk_used_percent"] = None
        info["disk_free_gb"] = None

        result = history.record_and_compare(info)
        rows = history.get_history()

        self.assertFalse(result["has_previous"])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cpu_percent"], 30)
        self.assertEqual(rows[0]["ram_percent"], 60)
        self.assertIsNone(rows[0]["disk_percent"])
        self.assertIsNone(rows[0]["disk_free_gb"])

    def test_invalid_optional_disk_values_are_recorded_as_unknown(self):
        info = self.make_info()
        info["disk_used_percent"] = float("nan")
        info["disk_free_gb"] = -1

        history.record_and_compare(info)
        row = history.get_history()[0]

        self.assertEqual(row["cpu_percent"], 30)
        self.assertIsNone(row["disk_percent"])
        self.assertIsNone(row["disk_free_gb"])

    def test_disk_free_difference_is_unknown_when_either_snapshot_lacks_disk_data(self):
        first = self.make_info()
        second = self.make_info(cpu=45, ram=65)
        second["disk_free_gb"] = None

        history.record_and_compare(first)
        result = history.record_and_compare(second)

        self.assertEqual(result["cpu_difference"], 15)
        self.assertIsNone(result["disk_free_difference"])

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

    def test_stage2_history_aggregates_worst_system_values_by_time_bucket(self):
        rows = [
            ("2026-01-01T00:01:00+00:00", 30, 50, 8, 40, 200),
            ("2026-01-01T00:04:59+00:00", 95, 92, 0.4, 97, 8),
            ("2026-01-01T00:06:00+00:00", 45, 60, 6, 55, 150),
        ]
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.executemany("""
                INSERT INTO system_snapshots (
                    timestamp, cpu_percent, ram_percent, ram_available_gb,
                    disk_percent, disk_free_gb
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, rows)
            connection.commit()

        result = history.get_stage2_history(bucket_seconds=300)
        system = result["system_rows"]

        self.assertEqual(len(system), 2)
        self.assertEqual(system[0]["timestamp"], "2026-01-01T00:00:00Z")
        self.assertEqual(system[0]["cpu_percent"], 95)
        self.assertEqual(system[0]["ram_percent"], 92)
        self.assertEqual(system[0]["ram_available_gb"], 0.4)
        self.assertEqual(system[0]["disk_percent"], 97)
        self.assertEqual(system[0]["disk_free_gb"], 8)
        self.assertEqual(system[0]["source_samples"], 2)
        self.assertEqual(system[1]["timestamp"], "2026-01-01T00:05:00Z")

    def test_stage2_history_keeps_process_instances_separate_per_bucket(self):
        system_time = "2026-01-01T00:04:00+00:00"
        process_rows = [
            (system_time, "worker.exe", 101, 1000.0, 100, 10),
            ("2026-01-01T00:02:00+00:00", "worker.exe", 101, 1000.0, 220, 25),
            (system_time, "worker.exe", 202, 2000.0, 600, 55),
            ("2026-01-01T00:06:00+00:00", "worker.exe", 101, 1000.0, 300, 30),
        ]
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.executemany("""
                INSERT INTO process_instance_snapshots (
                    timestamp, process_name, process_pid, process_create_time,
                    memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, process_rows)
            connection.commit()

        result = history.get_stage2_history(bucket_seconds=300)
        processes = result["process_rows"]

        self.assertEqual(result["source"]["process_identity_mode"], "pid_start_time")
        self.assertEqual(len(processes), 3)
        first_bucket = [
            row for row in processes
            if row["timestamp"] == "2026-01-01T00:00:00Z"
        ]
        self.assertEqual(len(first_bucket), 2)
        pid_101 = next(row for row in first_bucket if row["process_pid"] == 101)
        self.assertEqual(pid_101["memory_mb"], 220)
        self.assertEqual(pid_101["cpu_percent"], 25)
        self.assertEqual(pid_101["source_samples"], 2)

    def test_stage2_history_uses_legacy_name_only_rows_when_instance_table_empty(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.executemany("""
                INSERT INTO process_snapshots (
                    timestamp, process_name, memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?)
            """, [
                ("2026-01-01T00:01:00+00:00", "legacy.exe", 100, 5),
                ("2026-01-01T00:04:00+00:00", "legacy.exe", 250, 12),
            ])
            connection.commit()

        result = history.get_stage2_history(bucket_seconds=300)

        self.assertEqual(result["source"]["process_identity_mode"], "legacy_name_only")
        self.assertEqual(len(result["process_rows"]), 1)
        self.assertEqual(result["process_rows"][0]["process_name"], "legacy.exe")
        self.assertEqual(result["process_rows"][0]["memory_mb"], 250)
        self.assertNotIn("process_pid", result["process_rows"][0])

    def test_stage2_history_combines_non_duplicate_legacy_and_pid_records(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.executemany("""
                INSERT INTO process_snapshots (
                    timestamp, process_name, memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?)
            """, [
                ("2026-01-01T00:01:00+00:00", "worker.exe", 100, 5),
                ("2026-01-01T00:06:00+00:00", "worker.exe", 200, 8),
            ])
            connection.execute("""
                INSERT INTO process_instance_snapshots (
                    timestamp, process_name, process_pid, process_create_time,
                    memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, (
                "2026-01-01T00:06:00+00:00",
                "worker.exe",
                101,
                1000.0,
                200,
                8,
            ))
            connection.commit()

        result = history.get_stage2_history(bucket_seconds=300)
        self.assertEqual(result["source"]["process_identity_mode"], "mixed")
        self.assertEqual(len(result["process_rows"]), 2)
        legacy = next(
            row for row in result["process_rows"]
            if row["timestamp"] == "2026-01-01T00:00:00Z"
        )
        modern = next(
            row for row in result["process_rows"]
            if row["timestamp"] == "2026-01-01T00:05:00Z"
        )
        self.assertNotIn("process_pid", legacy)
        self.assertEqual(modern["process_pid"], 101)

    def test_stage2_history_rejects_unsafe_bucket_and_limit_values(self):
        with self.assertRaises(ValueError):
            history.get_stage2_history(bucket_seconds=0)
        with self.assertRaises(ValueError):
            history.get_stage2_history(bucket_seconds=2 * 24 * 60 * 60)
        with self.assertRaises(ValueError):
            history.get_stage2_history(system_limit=100001)


    def test_stage2_history_uses_indexed_lookback_range(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.executemany("""
                INSERT INTO system_snapshots (
                    timestamp, cpu_percent, ram_percent, ram_available_gb,
                    disk_percent, disk_free_gb
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, [
                ("2026-01-01T10:00:00+00:00", 20, 40, 8, 30, 200),
                ("2026-01-01T11:30:00+00:00", 80, 85, 1, 90, 20),
            ])
            connection.executemany("""
                INSERT INTO process_instance_snapshots (
                    timestamp, process_name, process_pid, process_create_time,
                    memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?, ?, ?)
            """, [
                ("2026-01-01T10:00:00+00:00", "old.exe", 10, 1000, 100, 5),
                ("2026-01-01T11:30:00+00:00", "current.exe", 20, 2000, 500, 35),
            ])
            connection.executemany("""
                INSERT INTO process_snapshots (
                    timestamp, process_name, memory_mb, cpu_percent
                ) VALUES (?, ?, ?, ?)
            """, [
                ("2026-01-01T10:00:00+00:00", "old-legacy.exe", 100, 5),
                ("2026-01-01T11:30:00+00:00", "current-legacy.exe", 300, 15),
            ])
            connection.commit()

        result = history.get_stage2_history(
            bucket_seconds=300,
            lookback_seconds=60 * 60,
        )

        self.assertEqual(result["source"]["lookback_seconds"], 3600)
        self.assertEqual(len(result["system_rows"]), 1)
        self.assertEqual(
            result["system_rows"][0]["timestamp"],
            "2026-01-01T11:30:00Z",
        )
        self.assertEqual(result["system_rows"][0]["cpu_percent"], 80)
        self.assertEqual(
            {row["process_name"] for row in result["process_rows"]},
            {"current.exe", "current-legacy.exe"},
        )
        self.assertEqual(result["source"]["process_identity_mode"], "mixed")

    def test_database_initialization_adds_epoch_expression_indexes(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            index_names = {
                row[0]
                for row in connection.execute("""
                    SELECT name
                    FROM sqlite_master
                    WHERE type = 'index'
                """)
            }

        self.assertIn("idx_system_snapshots_epoch_expr", index_names)
        self.assertIn("idx_process_snapshots_epoch_expr", index_names)
        self.assertIn("idx_process_instance_epoch_expr", index_names)

    def test_stage2_history_rejects_invalid_lookback(self):
        for value in (0, -1, float("nan"), float("inf"), "not-a-number"):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    history.get_stage2_history(lookback_seconds=value)

    def test_stage2_history_rejects_excessive_lookback(self):
        with self.assertRaises(ValueError):
            history.get_stage2_history(
                lookback_seconds=11 * 365 * 24 * 60 * 60
            )


    def test_load_context_is_saved_with_system_snapshot(self):
        observation = {
            "context": "low_load",
            "confidence": "medium",
            "tracker_status": "stable",
            "samples": 120,
            "coverage_ratio": 0.95,
            "max_gap_seconds": 0.5,
        }
        result = history.record_and_compare(
            self.make_info(cpu=12, ram=45),
            load_context=observation,
        )
        rows = history.get_device_context_history()
        self.assertEqual(result["load_context_saved"], 1)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["load_context"], "low_load")
        self.assertEqual(rows[0]["confidence"], "medium")
        self.assertEqual(rows[0]["cpu_percent"], 12)
        self.assertEqual(rows[0]["ram_percent"], 45)
        self.assertEqual(rows[0]["tracker_status"], "stable")

    def test_stage3_insert_failure_does_not_roll_back_core_history(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.execute("""
                CREATE TRIGGER reject_stage3_insert
                BEFORE INSERT ON load_context_snapshots
                BEGIN
                    SELECT RAISE(FAIL, 'Stage 3 storage unavailable');
                END
            """)
            connection.commit()

        result = history.record_and_compare(
            self.make_info(cpu=22, ram=48),
            load_context={
                "context": "low_load",
                "confidence": "medium",
                "tracker_status": "stable",
                "samples": 120,
                "coverage_ratio": 0.9,
                "max_gap_seconds": 0.5,
            },
        )

        self.assertEqual(result["load_context_saved"], 0)
        self.assertIn("Stage 3 storage unavailable", result["load_context_error"])
        self.assertEqual(len(history.get_history()), 1)
        self.assertEqual(history.get_history()[0]["cpu_percent"], 22)
        self.assertEqual(history.get_device_context_history(), [])

    def test_stage3_schema_failure_does_not_block_core_history(self):
        with closing(history.sqlite3.connect(self.database)) as connection:
            connection.execute("DROP TABLE load_context_snapshots")
            connection.execute("""
                CREATE VIEW load_context_snapshots AS
                SELECT
                    timestamp,
                    'unknown' AS load_context,
                    'none' AS confidence,
                    'unclassified' AS tracker_status,
                    0 AS sample_count,
                    0.0 AS coverage_ratio,
                    0.0 AS max_gap_seconds,
                    cpu_percent,
                    ram_percent,
                    ram_available_gb,
                    disk_percent AS disk_used_percent,
                    disk_free_gb
                FROM system_snapshots
                WHERE 0
            """)
            connection.commit()

        result = history.record_and_compare(
            self.make_info(cpu=24, ram=50),
            load_context={
                "context": "moderate_load",
                "confidence": "low",
                "tracker_status": "stable",
                "samples": 30,
                "coverage_ratio": 0.6,
                "max_gap_seconds": 1.0,
            },
        )

        self.assertEqual(result["load_context_saved"], 0)
        self.assertTrue(result["load_context_error"])
        self.assertEqual(len(history.get_history()), 1)
        self.assertEqual(history.get_history()[0]["cpu_percent"], 24)

    def test_unknown_context_is_stored_but_not_suitable_for_baseline(self):
        result = history.record_and_compare(
            self.make_info(),
            load_context={
                "context": "unknown",
                "confidence": "none",
                "tracker_status": "unclassified",
                "samples": 2,
                "coverage_ratio": 0.01,
                "max_gap_seconds": 0.25,
            },
        )
        rows = history.get_device_context_history()
        self.assertEqual(result["load_context_saved"], 1)
        self.assertEqual(rows[0]["load_context"], "unknown")

    def test_invalid_load_context_is_ignored_without_breaking_system_history(self):
        result = history.record_and_compare(
            self.make_info(),
            load_context={
                "context": "gaming",
                "confidence": "high",
                "samples": 100,
                "coverage_ratio": 1.0,
                "max_gap_seconds": 1.0,
            },
        )
        self.assertEqual(result["load_context_saved"], 0)
        self.assertEqual(len(history.get_history()), 1)
        self.assertEqual(history.get_device_context_history(), [])

    def test_context_history_reader_applies_limit(self):
        history.record_and_compare(
            self.make_info(),
            load_context={
                "context": "low_load",
                "confidence": "low",
                "tracker_status": "stable",
                "samples": 20,
                "coverage_ratio": 0.5,
                "max_gap_seconds": 1.0,
            },
        )
        rows = history.get_device_context_history(limit=1, lookback_seconds=86400)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["load_context"], "low_load")

    def test_context_history_reader_rejects_unsafe_arguments(self):
        for kwargs in (
            {"limit": 0},
            {"limit": 200001},
            {"lookback_seconds": 0},
            {"lookback_seconds": float("nan")},
            {"lookback_seconds": 366 * 24 * 60 * 60},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(ValueError):
                    history.get_device_context_history(**kwargs)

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
