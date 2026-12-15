"""Compatibility test for adding Stage 3 to an existing history database."""

import sqlite3
import tempfile
import unittest

from contextlib import closing
from pathlib import Path
from unittest.mock import patch

from pc_assistant import history


class Stage3HistoryMigrationTests(unittest.TestCase):
    def test_stage3_initialization_preserves_legacy_history_without_backfilling_labels(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            legacy = root / "legacy.db"
            target = root / "user-data" / "pc_assistant.db"

            timestamp = "2026-12-02T10:00:00+00:00"
            with closing(sqlite3.connect(legacy)) as connection:
                connection.executescript("""
                    CREATE TABLE system_snapshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        cpu_percent REAL,
                        ram_percent REAL,
                        ram_available_gb REAL,
                        disk_percent REAL,
                        disk_free_gb REAL
                    );
                    CREATE TABLE process_snapshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        process_name TEXT NOT NULL,
                        memory_mb REAL,
                        cpu_percent REAL
                    );
                    CREATE TABLE process_instance_snapshots (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        timestamp TEXT NOT NULL,
                        process_name TEXT NOT NULL,
                        process_pid INTEGER NOT NULL,
                        process_create_time REAL NOT NULL,
                        memory_mb REAL,
                        cpu_percent REAL
                    );
                """)
                connection.execute("""
                    INSERT INTO system_snapshots (
                        timestamp, cpu_percent, ram_percent, ram_available_gb,
                        disk_percent, disk_free_gb
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (timestamp, 35, 45, 8, 60, 200))
                connection.execute("""
                    INSERT INTO process_snapshots (
                        timestamp, process_name, memory_mb, cpu_percent
                    ) VALUES (?, ?, ?, ?)
                """, (timestamp, "legacy.exe", 320, 8))
                connection.execute("""
                    INSERT INTO process_instance_snapshots (
                        timestamp, process_name, process_pid, process_create_time,
                        memory_mb, cpu_percent
                    ) VALUES (?, ?, ?, ?, ?, ?)
                """, (timestamp, "worker.exe", 4242, 1764669600.5, 640, 22))
                connection.commit()

            with patch.object(history, "DATABASE_PATH", target), patch.object(
                history, "DEFAULT_DATABASE_PATH", target
            ), patch.object(history, "LEGACY_DATABASE_PATH", legacy), patch.object(
                history,
                "ALTERNATE_LEGACY_DATABASE_PATH",
                root / "missing-alternate.db",
            ):
                history.initialize_database()
                history.initialize_database()

                system_rows = history.get_history()
                legacy_processes = history.get_process_history()
                process_instances = history.get_process_instance_history()
                stage2 = history.get_stage2_history(
                    bucket_seconds=300,
                    lookback_seconds=3600,
                )
                stage3_rows = history.get_device_context_history()

            self.assertTrue(target.exists())
            self.assertEqual(len(system_rows), 1)
            self.assertEqual(system_rows[0]["cpu_percent"], 35)
            self.assertEqual(len(legacy_processes), 1)
            self.assertEqual(legacy_processes[0]["process_name"], "legacy.exe")
            self.assertEqual(len(process_instances), 1)
            self.assertEqual(process_instances[0]["process_pid"], 4242)
            self.assertEqual(
                {row["process_name"] for row in stage2["process_rows"]},
                {"legacy.exe", "worker.exe"},
            )
            self.assertEqual(stage3_rows, [])


if __name__ == "__main__":
    unittest.main()
