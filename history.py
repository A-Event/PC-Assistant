
import math
import shutil
import sqlite3

from contextlib import closing
from datetime import datetime
from pathlib import Path
from statistics import median

from pc_assistant.app_paths import get_database_path


DEFAULT_DATABASE_PATH = get_database_path()
DATABASE_PATH = DEFAULT_DATABASE_PATH
# The original path was one directory above the package. Also check the
# package directory because some older copies stored the database there.
LEGACY_DATABASE_PATH = (
    Path(__file__).resolve().parent.parent / "pc_assistant.db"
)
ALTERNATE_LEGACY_DATABASE_PATH = (
    Path(__file__).resolve().parent / "pc_assistant.db"
)

MIN_TREND_SAMPLES = 5
TREND_THRESHOLD = 2.0
PROCESS_TREND_THRESHOLD_MB = 10.0


def _connect():
    """Создаёт соединение с базой данных."""
    return sqlite3.connect(DATABASE_PATH)


def _validate_number(value, name, minimum=None, maximum=None):
    """Проверяет числовое значение перед сохранением."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ValueError(
            f"Некорректное значение {name}"
        )

    if not math.isfinite(number):
        raise ValueError(
            f"Некорректное значение {name}"
        )

    if minimum is not None and number < minimum:
        raise ValueError(
            f"Значение {name} меньше допустимого"
        )

    if maximum is not None and number > maximum:
        raise ValueError(
            f"Значение {name} больше допустимого"
        )

    return number


def _validate_info(info):
    """Проверяет системные показатели."""
    if not isinstance(info, dict):
        raise ValueError("Ожидался словарь системных показателей")

    return {
        "cpu_usage_percent": _validate_number(
            info.get("cpu_usage_percent"),
            "cpu_usage_percent",
            0,
            100,
        ),
        "ram_used_percent": _validate_number(
            info.get("ram_used_percent"),
            "ram_used_percent",
            0,
            100,
        ),
        "ram_available_gb": _validate_number(
            info.get("ram_available_gb"),
            "ram_available_gb",
            0,
        ),
        "disk_used_percent": _validate_number(
            info.get("disk_used_percent"),
            "disk_used_percent",
            0,
            100,
        ),
        "disk_free_gb": _validate_number(
            info.get("disk_free_gb"),
            "disk_free_gb",
            0,
        ),
    }


def _prepare_database_path():
    """Create the user-data directory and migrate the old project-local DB once."""
    path = Path(DATABASE_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)

    # Tests replace DATABASE_PATH; only production uses the legacy migration.
    if path == DEFAULT_DATABASE_PATH and not path.exists():
        legacy_candidates = (
            LEGACY_DATABASE_PATH,
            ALTERNATE_LEGACY_DATABASE_PATH,
        )
        for legacy_path in legacy_candidates:
            if not legacy_path.exists() or legacy_path == path:
                continue
            try:
                shutil.copy2(legacy_path, path)
                break
            except OSError:
                continue


def initialize_database():
    """Создаёт таблицы истории, если их ещё нет."""
    _prepare_database_path()
    with closing(_connect()) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS system_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    cpu_percent REAL,
                    ram_percent REAL,
                    ram_available_gb REAL,
                    disk_percent REAL,
                    disk_free_gb REAL
                )
            """)

            connection.execute("""
                CREATE TABLE IF NOT EXISTS process_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    process_name TEXT NOT NULL,
                    memory_mb REAL,
                    cpu_percent REAL
                )
            """)

            # New per-instance table is separate from the legacy aggregated
            # process_snapshots table, so existing history remains untouched.
            connection.execute("""
                CREATE TABLE IF NOT EXISTS process_instance_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    process_name TEXT NOT NULL,
                    process_pid INTEGER NOT NULL,
                    process_create_time REAL NOT NULL,
                    memory_mb REAL,
                    cpu_percent REAL
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_process_instance_identity_time
                ON process_instance_snapshots (
                    process_name, process_pid, process_create_time, timestamp
                )
            """)


def _calculate_trend(values, threshold=TREND_THRESHOLD):
    """
    Анализирует последовательность значений.

    Сравниваются медианы начальной и конечной частей,
    поэтому одиночный скачок в последней точке не должен
    сам по себе определять направление тренда.
    """
    clean_values = []

    for value in values:
        try:
            number = float(value)
        except (TypeError, ValueError):
            continue

        if math.isfinite(number):
            clean_values.append(number)

    result = {
        "status": "insufficient_data",
        "change": 0.0,
        "start_value": None,
        "end_value": None,
        "samples": len(clean_values),
    }

    if len(clean_values) < MIN_TREND_SAMPLES:
        return result

    segment_size = max(2, len(clean_values) // 3)

    first_segment = clean_values[:segment_size]
    last_segment = clean_values[-segment_size:]

    start_value = median(first_segment)
    end_value = median(last_segment)

    change = end_value - start_value

    if change >= threshold:
        status = "rising"
    elif change <= -threshold:
        status = "falling"
    else:
        status = "stable"

    result.update({
        "status": status,
        "change": round(change, 2),
        "start_value": round(start_value, 2),
        "end_value": round(end_value, 2),
    })

    return result


def _normalize_processes(processes):
    """Объединяет данные процессов из by_ram и by_cpu."""
    if processes is None:
        return []

    if not isinstance(processes, dict):
        return []

    grouped = {}

    for source in ("by_ram", "by_cpu"):
        items = processes.get(source, [])

        if not isinstance(items, (list, tuple)):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue

            name = item.get("name")

            if not isinstance(name, str) or not name.strip():
                continue

            name = name.strip()

            if name not in grouped:
                grouped[name] = {
                    "name": name,
                    "memory_mb": 0.0,
                    "cpu_percent": 0.0,
                }

            memory = item.get(
                "memory_mb",
                item.get("memory", 0),
            )
            cpu = item.get(
                "cpu_percent",
                item.get("cpu", 0),
            )

            try:
                memory = float(memory or 0)
                cpu = float(cpu or 0)
            except (TypeError, ValueError):
                continue

            if not math.isfinite(memory) or not math.isfinite(cpu):
                continue

            grouped[name]["memory_mb"] = max(
                grouped[name]["memory_mb"],
                max(0.0, memory),
            )

            grouped[name]["cpu_percent"] = max(
                grouped[name]["cpu_percent"],
                max(0.0, cpu),
            )

    return list(grouped.values())


def _normalize_process_instances(processes):
    """Extract unique process instances from grouped live-monitor snapshots."""
    if not isinstance(processes, dict):
        return []

    instances_by_identity = {}
    for source in ("by_ram", "by_cpu"):
        items = processes.get(source, [])
        if not isinstance(items, (list, tuple)):
            continue

        for item in items:
            if not isinstance(item, dict):
                continue
            name = item.get("name")
            if not isinstance(name, str) or not name.strip():
                continue
            instances = item.get("instances", [])
            if not isinstance(instances, (list, tuple)):
                continue

            for instance in instances:
                if not isinstance(instance, dict):
                    continue
                try:
                    raw_pid = instance.get("pid")
                    if isinstance(raw_pid, bool):
                        continue
                    pid = int(raw_pid)
                    if pid <= 0 or float(raw_pid) != pid:
                        continue
                    create_time = float(instance.get("create_time"))
                    memory = float(instance.get("memory_mb", 0) or 0)
                    cpu = float(instance.get("cpu_percent", 0) or 0)
                except (TypeError, ValueError, OverflowError):
                    continue

                if (
                    not math.isfinite(create_time)
                    or create_time < 0
                    or not math.isfinite(memory)
                    or not math.isfinite(cpu)
                ):
                    continue

                identity = (name.strip(), pid, create_time)
                normalized = {
                    "name": name.strip(),
                    "pid": pid,
                    "create_time": create_time,
                    "memory_mb": max(0.0, memory),
                    "cpu_percent": max(0.0, cpu),
                }
                existing = instances_by_identity.get(identity)
                if existing is None:
                    instances_by_identity[identity] = normalized
                else:
                    existing["memory_mb"] = max(
                        existing["memory_mb"], normalized["memory_mb"]
                    )
                    existing["cpu_percent"] = max(
                        existing["cpu_percent"], normalized["cpu_percent"]
                    )

    return sorted(
        instances_by_identity.values(),
        key=lambda item: (
            item["name"].casefold(),
            item["pid"],
            item["create_time"],
        ),
    )


def _get_recent_system_rows(connection, limit=30):
    rows = connection.execute("""
        SELECT *
        FROM system_snapshots
        ORDER BY id DESC
        LIMIT ?
    """, (limit,)).fetchall()

    return [
        dict(row)
        for row in reversed(rows)
    ]


def _build_system_trend(recent):
    ram_values = [
        item["ram_percent"]
        for item in recent
    ]

    cpu_values = [
        item["cpu_percent"]
        for item in recent
    ]

    return {
        "ram": _calculate_trend(ram_values),
        "cpu": _calculate_trend(cpu_values),
    }


def record_and_compare(info, processes=None):
    """
    Сохраняет системный снимок и процессы.

    Возвращает сравнение с предыдущим снимком,
    историю последних измерений и результаты анализа трендов.
    """
    validated = _validate_info(info)
    process_items = _normalize_processes(processes)
    process_instances = _normalize_process_instances(processes)

    initialize_database()

    current_time = datetime.now().astimezone()
    timestamp = current_time.isoformat(timespec="seconds")

    with closing(_connect()) as connection:
        with connection:
            connection.row_factory = sqlite3.Row

            previous = connection.execute("""
                SELECT *
                FROM system_snapshots
                ORDER BY id DESC
                LIMIT 1
            """).fetchone()

            connection.execute("""
                INSERT INTO system_snapshots (
                    timestamp,
                    cpu_percent,
                    ram_percent,
                    ram_available_gb,
                    disk_percent,
                    disk_free_gb
                )
                VALUES (?, ?, ?, ?, ?, ?)
            """, (
                timestamp,
                validated["cpu_usage_percent"],
                validated["ram_used_percent"],
                validated["ram_available_gb"],
                validated["disk_used_percent"],
                validated["disk_free_gb"],
            ))

            for process in process_items:
                connection.execute("""
                    INSERT INTO process_snapshots (
                        timestamp,
                        process_name,
                        memory_mb,
                        cpu_percent
                    )
                    VALUES (?, ?, ?, ?)
                """, (
                    timestamp,
                    process["name"],
                    process["memory_mb"],
                    process["cpu_percent"],
                ))

            for instance in process_instances:
                connection.execute("""
                    INSERT INTO process_instance_snapshots (
                        timestamp,
                        process_name,
                        process_pid,
                        process_create_time,
                        memory_mb,
                        cpu_percent
                    )
                    VALUES (?, ?, ?, ?, ?, ?)
                """, (
                    timestamp,
                    instance["name"],
                    instance["pid"],
                    instance["create_time"],
                    instance["memory_mb"],
                    instance["cpu_percent"],
                ))

            recent = _get_recent_system_rows(connection)

            process_count = len(process_items)
            process_instance_count = len(process_instances)

    result = {
        "has_previous": previous is not None,
        "recent": recent,
        "trend": _build_system_trend(recent),
        "processes_saved": process_count,
        "process_instances_saved": process_instance_count,
    }

    if previous is not None:
        previous_time = datetime.fromisoformat(
            previous["timestamp"]
        )

        elapsed = current_time - previous_time

        result.update({
            "previous_timestamp": previous["timestamp"],
            "elapsed_seconds": int(elapsed.total_seconds()),
            "cpu_difference": round(
                validated["cpu_usage_percent"]
                - previous["cpu_percent"],
                1,
            ),
            "ram_difference": round(
                validated["ram_used_percent"]
                - previous["ram_percent"],
                1,
            ),
            "ram_available_difference": round(
                validated["ram_available_gb"]
                - previous["ram_available_gb"],
                2,
            ),
            "disk_free_difference": round(
                validated["disk_free_gb"]
                - previous["disk_free_gb"],
                2,
            ),
        })

    return result


def get_history(limit=100):
    """Возвращает историю системных измерений."""
    limit = max(1, int(limit))
    initialize_database()

    with closing(_connect()) as connection:
        connection.row_factory = sqlite3.Row

        rows = connection.execute("""
            SELECT *
            FROM system_snapshots
            ORDER BY id DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return [
        dict(row)
        for row in reversed(rows)
    ]


def get_process_history(process_name=None, limit=500):
    """Возвращает историю процессов."""
    limit = max(1, int(limit))
    initialize_database()

    with closing(_connect()) as connection:
        connection.row_factory = sqlite3.Row

        if process_name is None:
            rows = connection.execute("""
                SELECT *
                FROM process_snapshots
                ORDER BY id DESC
                LIMIT ?
            """, (limit,)).fetchall()
        else:
            rows = connection.execute("""
                SELECT *
                FROM process_snapshots
                WHERE process_name = ?
                ORDER BY id DESC
                LIMIT ?
            """, (process_name, limit)).fetchall()

    return [
        dict(row)
        for row in reversed(rows)
    ]


def get_process_instance_history(
    process_name=None,
    process_pid=None,
    process_create_time=None,
    limit=5000,
):
    """Return per-process-instance history using PID plus process start time."""
    limit = max(1, int(limit))
    initialize_database()

    clauses = []
    parameters = []
    if process_name is not None:
        clauses.append("process_name = ?")
        parameters.append(process_name)
    if process_pid is not None:
        clauses.append("process_pid = ?")
        parameters.append(int(process_pid))
    if process_create_time is not None:
        clauses.append("process_create_time = ?")
        parameters.append(float(process_create_time))

    query = """
        SELECT *
        FROM process_instance_snapshots
    """
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY id DESC LIMIT ?"
    parameters.append(limit)

    with closing(_connect()) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(query, tuple(parameters)).fetchall()

    return [dict(row) for row in reversed(rows)]


def analyze_process_history(process_name, limit=500):
    """Анализирует изменение потребления ресурсов процессом."""
    history = get_process_history(
        process_name=process_name,
        limit=limit,
    )

    memory_values = [
        item["memory_mb"]
        for item in history
    ]

    cpu_values = [
        item["cpu_percent"]
        for item in history
    ]

    return {
        "process_name": process_name,
        "samples": len(history),
        "memory": _calculate_trend(
            memory_values,
            threshold=PROCESS_TREND_THRESHOLD_MB,
        ),
        "cpu": _calculate_trend(cpu_values),
        "history": history,
    }
