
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
    except (TypeError, ValueError, OverflowError):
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


def _validate_optional_number(value, name, minimum=None, maximum=None):
    """Treat unavailable or invalid optional hardware data as unknown."""
    if value is None:
        return None
    try:
        return _validate_number(
            value,
            name,
            minimum=minimum,
            maximum=maximum,
        )
    except ValueError:
        return None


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
        # Disk data can be temporarily unavailable while CPU/RAM monitoring
        # and process history remain perfectly usable.
        "disk_used_percent": _validate_optional_number(
            info.get("disk_used_percent"),
            "disk_used_percent",
            0,
            100,
        ),
        "disk_free_gb": _validate_optional_number(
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
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_process_instance_name_time
                ON process_instance_snapshots (process_name, timestamp)
            """)
            # These expression indexes match the UTC-epoch conversion used by
            # Stage 2. They work with existing databases and automatically
            # include new rows without a schema migration or data backfill.
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_system_snapshots_epoch_expr
                ON system_snapshots (
                    CAST(strftime('%s', timestamp) AS INTEGER)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_process_snapshots_epoch_expr
                ON process_snapshots (
                    CAST(strftime('%s', timestamp) AS INTEGER)
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_process_instance_epoch_expr
                ON process_instance_snapshots (
                    CAST(strftime('%s', timestamp) AS INTEGER)
                )
            """)

    # Stage 3 is optional enrichment. Its schema has its own transaction so
    # a Stage 3 migration/index problem cannot roll back core history tables.
    try:
        _initialize_stage3_database()
    except sqlite3.Error:
        pass


def _initialize_stage3_database():
    """Create the independent Stage 3 history table and its indexes."""
    with closing(_connect()) as connection:
        with connection:
            connection.execute("""
                CREATE TABLE IF NOT EXISTS load_context_snapshots (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    load_context TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    tracker_status TEXT NOT NULL,
                    sample_count INTEGER NOT NULL,
                    coverage_ratio REAL NOT NULL,
                    max_gap_seconds REAL NOT NULL,
                    cpu_percent REAL,
                    ram_percent REAL,
                    ram_available_gb REAL,
                    disk_used_percent REAL,
                    disk_free_gb REAL
                )
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_load_context_time
                ON load_context_snapshots (timestamp, id)
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_load_context_label_time
                ON load_context_snapshots (load_context, timestamp)
            """)
            connection.execute("""
                CREATE INDEX IF NOT EXISTS idx_load_context_epoch_expr
                ON load_context_snapshots (
                    CAST(strftime('%s', timestamp) AS INTEGER)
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


def _normalize_load_context(load_context):
    """Validate Stage 3 context metadata before it enters the history."""
    if not isinstance(load_context, dict):
        return None

    context = load_context.get("context")
    if context not in ("low_load", "moderate_load", "high_load", "unknown"):
        return None
    confidence = load_context.get("confidence", "none")
    if confidence not in ("none", "low", "medium", "high"):
        confidence = "none"

    tracker_status = load_context.get("tracker_status", "unclassified")
    if not isinstance(tracker_status, str):
        tracker_status = "unclassified"
    tracker_status = tracker_status.strip()[:40] or "unclassified"

    try:
        sample_count = int(load_context.get("samples", 0))
        coverage_ratio = float(load_context.get("coverage_ratio", 0.0))
        max_gap_seconds = float(load_context.get("max_gap_seconds", 0.0))
    except (TypeError, ValueError, OverflowError):
        return None

    if sample_count < 0:
        return None
    if (
        not math.isfinite(coverage_ratio)
        or coverage_ratio < 0
        or coverage_ratio > 1
        or not math.isfinite(max_gap_seconds)
        or max_gap_seconds < 0
    ):
        return None

    return {
        "context": context,
        "confidence": confidence,
        "tracker_status": tracker_status,
        "sample_count": sample_count,
        "coverage_ratio": coverage_ratio,
        "max_gap_seconds": max_gap_seconds,
    }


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


def record_and_compare(info, processes=None, load_context=None):
    """
    Сохраняет системный снимок и процессы.

    Возвращает сравнение с предыдущим снимком,
    историю последних измерений и результаты анализа трендов.
    """
    validated = _validate_info(info)
    process_items = _normalize_processes(processes)
    process_instances = _normalize_process_instances(processes)
    context_observation = _normalize_load_context(load_context)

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

    # Persist optional Stage 3 context in a separate transaction. A Stage 3
    # schema/insert failure must never roll back Stage 1/2 system and process
    # history that has already been committed successfully.
    context_saved = 0
    context_error = None
    if context_observation is not None:
        try:
            with closing(_connect()) as connection:
                with connection:
                    connection.execute("""
                        INSERT INTO load_context_snapshots (
                            timestamp,
                            load_context,
                            confidence,
                            tracker_status,
                            sample_count,
                            coverage_ratio,
                            max_gap_seconds,
                            cpu_percent,
                            ram_percent,
                            ram_available_gb,
                            disk_used_percent,
                            disk_free_gb
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """, (
                        timestamp,
                        context_observation["context"],
                        context_observation["confidence"],
                        context_observation["tracker_status"],
                        context_observation["sample_count"],
                        context_observation["coverage_ratio"],
                        context_observation["max_gap_seconds"],
                        validated["cpu_usage_percent"],
                        validated["ram_used_percent"],
                        validated["ram_available_gb"],
                        validated["disk_used_percent"],
                        validated["disk_free_gb"],
                    ))
            context_saved = 1
        except sqlite3.Error as error:
            context_error = f"{type(error).__name__}: {error}"

    result = {
        "has_previous": previous is not None,
        "recent": recent,
        "trend": _build_system_trend(recent),
        "processes_saved": process_count,
        "process_instances_saved": process_instance_count,
        "load_context_saved": context_saved,
    }
    if context_error is not None:
        result["load_context_error"] = context_error

    if previous is not None:
        previous_time = datetime.fromisoformat(
            previous["timestamp"]
        )

        elapsed = current_time - previous_time

        current_disk_free = validated["disk_free_gb"]
        previous_disk_free = previous["disk_free_gb"]
        disk_free_difference = (
            round(current_disk_free - previous_disk_free, 2)
            if current_disk_free is not None and previous_disk_free is not None
            else None
        )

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
            "disk_free_difference": disk_free_difference,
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


def get_device_context_history(
    limit=100000,
    lookback_seconds=14 * 24 * 60 * 60,
):
    """Return bounded Stage 3 observations, oldest first."""
    try:
        limit = int(limit)
        lookback_seconds = float(lookback_seconds)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("limit and lookback_seconds must be positive numbers")

    if limit <= 0 or limit > 200000:
        raise ValueError("limit must be between 1 and 200000")
    if (
        not math.isfinite(lookback_seconds)
        or lookback_seconds <= 0
        or lookback_seconds > 365 * 24 * 60 * 60
    ):
        raise ValueError("lookback_seconds must be finite and at most one year")

    lookback_seconds = max(1, int(math.ceil(lookback_seconds)))
    initialize_database()

    with closing(_connect()) as connection:
        connection.row_factory = sqlite3.Row
        latest = connection.execute("""
            SELECT CAST(strftime('%s', timestamp) AS INTEGER)
            FROM load_context_snapshots
            WHERE CAST(strftime('%s', timestamp) AS INTEGER) IS NOT NULL
            ORDER BY CAST(strftime('%s', timestamp) AS INTEGER) DESC, id DESC
            LIMIT 1
        """).fetchone()

        if latest is None or latest[0] is None:
            return []

        cutoff_epoch = int(latest[0]) - lookback_seconds
        rows = connection.execute("""
            SELECT *
            FROM (
                SELECT *
                FROM load_context_snapshots
                WHERE CAST(strftime('%s', timestamp) AS INTEGER) >= ?
                ORDER BY CAST(strftime('%s', timestamp) AS INTEGER) DESC, id DESC
                LIMIT ?
            )
            ORDER BY CAST(strftime('%s', timestamp) AS INTEGER) ASC, id ASC
        """, (cutoff_epoch, limit)).fetchall()

    return [dict(row) for row in rows]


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


def get_stage2_history(
    bucket_seconds=300,
    system_limit=5000,
    process_limit=100000,
    lookback_seconds=7 * 24 * 60 * 60,
):
    """Return compact UTC-bucketed rows for long-term analytics.

    Within each bucket, system metrics retain the worst observed pressure:
    maximum CPU/RAM/disk utilization and minimum available RAM/disk space.
    Process rows retain the maximum CPU and memory values per process
    instance. Non-duplicate legacy name-only observations are retained beside
    modern instance records, so history collected before the schema upgrade is
    not discarded. The scan is bounded to the requested lookback relative to
    the newest saved sample. Indexed timestamp expressions avoid a full-table
    scan on every refresh. This method is read-only and never rewrites history.
    """
    try:
        bucket_seconds = int(bucket_seconds)
        system_limit = int(system_limit)
        process_limit = int(process_limit)
        lookback_seconds = float(lookback_seconds)
    except (TypeError, ValueError, OverflowError):
        raise ValueError(
            "bucket_seconds and limits must be positive integers; "
            "lookback_seconds must be a positive number"
        )

    if bucket_seconds <= 0 or system_limit <= 0 or process_limit <= 0:
        raise ValueError("bucket_seconds and limits must be positive integers")
    if bucket_seconds > 24 * 60 * 60:
        raise ValueError("bucket_seconds must not exceed one day")
    if system_limit > 100000 or process_limit > 500000:
        raise ValueError("history limits exceed the safe maximum")
    if not math.isfinite(lookback_seconds) or lookback_seconds <= 0:
        raise ValueError("lookback_seconds must be a positive finite number")
    if lookback_seconds > 10 * 365 * 24 * 60 * 60:
        raise ValueError("lookback_seconds exceeds the ten-year safety limit")
    lookback_seconds = max(1, int(math.ceil(lookback_seconds)))

    initialize_database()
    with closing(_connect()) as connection:
        connection.row_factory = sqlite3.Row

        # Use the newest timestamp across all three history tables as the
        # analysis anchor. Stage 2 trends are relative to the newest saved
        # observation, not the current wall-clock time, so offline/stale
        # histories remain analyzable without being presented as current.
        latest_epochs = []
        for table_name in (
            "system_snapshots",
            "process_instance_snapshots",
            "process_snapshots",
        ):
            latest = connection.execute(f"""
                SELECT CAST(strftime('%s', timestamp) AS INTEGER)
                FROM {table_name}
                WHERE CAST(strftime('%s', timestamp) AS INTEGER) IS NOT NULL
                ORDER BY CAST(strftime('%s', timestamp) AS INTEGER) DESC
                LIMIT 1
            """).fetchone()
            if latest is not None and latest[0] is not None:
                latest_epochs.append(int(latest[0]))

        latest_epoch = max(latest_epochs) if latest_epochs else None
        cutoff_epoch = (
            latest_epoch - lookback_seconds
            if latest_epoch is not None
            else None
        )

        system_rows = connection.execute("""
            SELECT *
            FROM (
                SELECT
                    bucket_epoch,
                    strftime(
                        '%Y-%m-%dT%H:%M:%SZ',
                        bucket_epoch,
                        'unixepoch'
                    ) AS timestamp,
                    MAX(cpu_percent) AS cpu_percent,
                    MAX(ram_percent) AS ram_percent,
                    MIN(ram_available_gb) AS ram_available_gb,
                    MAX(disk_percent) AS disk_percent,
                    MIN(disk_free_gb) AS disk_free_gb,
                    COUNT(*) AS source_samples
                FROM (
                    SELECT
                        (
                            CAST(strftime('%s', timestamp) AS INTEGER)
                            / ?
                        ) * ? AS bucket_epoch,
                        cpu_percent,
                        ram_percent,
                        ram_available_gb,
                        disk_percent,
                        disk_free_gb
                    FROM system_snapshots
                    WHERE CAST(strftime('%s', timestamp) AS INTEGER) >= ?
                )
                GROUP BY bucket_epoch
                ORDER BY bucket_epoch DESC
                LIMIT ?
            )
            ORDER BY bucket_epoch ASC
        """, (
            bucket_seconds,
            bucket_seconds,
            cutoff_epoch,
            system_limit,
        )).fetchall()

        instance_rows = connection.execute("""
            SELECT *
            FROM (
                SELECT
                    bucket_epoch,
                    strftime(
                        '%Y-%m-%dT%H:%M:%SZ',
                        bucket_epoch,
                        'unixepoch'
                    ) AS timestamp,
                    process_name,
                    process_pid,
                    process_create_time,
                    MAX(memory_mb) AS memory_mb,
                    MAX(cpu_percent) AS cpu_percent,
                    COUNT(*) AS source_samples
                FROM (
                    SELECT
                        (
                            CAST(strftime('%s', timestamp) AS INTEGER)
                            / ?
                        ) * ? AS bucket_epoch,
                        process_name,
                        process_pid,
                        process_create_time,
                        memory_mb,
                        cpu_percent
                    FROM process_instance_snapshots
                    WHERE CAST(strftime('%s', timestamp) AS INTEGER) >= ?
                )
                GROUP BY
                    bucket_epoch,
                    process_name,
                    process_pid,
                    process_create_time
                ORDER BY
                    bucket_epoch DESC,
                    process_name ASC,
                    process_pid ASC,
                    process_create_time ASC
                LIMIT ?
            )
            ORDER BY
                bucket_epoch ASC,
                process_name ASC,
                process_pid ASC,
                process_create_time ASC
        """, (
            bucket_seconds,
            bucket_seconds,
            cutoff_epoch,
            process_limit,
        )).fetchall()

        legacy_rows = connection.execute("""
            SELECT *
            FROM (
                SELECT
                    bucket_epoch,
                    strftime(
                        '%Y-%m-%dT%H:%M:%SZ',
                        bucket_epoch,
                        'unixepoch'
                    ) AS timestamp,
                    process_name,
                    MAX(memory_mb) AS memory_mb,
                    MAX(cpu_percent) AS cpu_percent,
                    COUNT(*) AS source_samples
                FROM (
                    SELECT
                        (
                            CAST(strftime('%s', legacy.timestamp) AS INTEGER)
                            / ?
                        ) * ? AS bucket_epoch,
                        legacy.process_name,
                        legacy.memory_mb,
                        legacy.cpu_percent
                    FROM process_snapshots AS legacy
                    WHERE CAST(strftime('%s', legacy.timestamp) AS INTEGER) >= ?
                      AND NOT EXISTS (
                          SELECT 1
                          FROM process_instance_snapshots AS modern
                          WHERE modern.process_name = legacy.process_name
                            AND modern.timestamp = legacy.timestamp
                      )
                )
                GROUP BY bucket_epoch, process_name
                ORDER BY bucket_epoch DESC, process_name ASC
                LIMIT ?
            )
            ORDER BY bucket_epoch ASC, process_name ASC
        """, (
            bucket_seconds,
            bucket_seconds,
            cutoff_epoch,
            process_limit,
        )).fetchall()

        instance_process_rows = [dict(row) for row in instance_rows]
        legacy_process_rows = [dict(row) for row in legacy_rows]
        process_rows = instance_process_rows + legacy_process_rows

        if instance_process_rows and legacy_process_rows:
            process_identity_mode = "mixed"
        elif instance_process_rows:
            process_identity_mode = "pid_start_time"
        elif legacy_process_rows:
            process_identity_mode = "legacy_name_only"
        else:
            process_identity_mode = "no_process_data"

        process_rows.sort(
            key=lambda row: (
                row.get("timestamp", ""),
                row.get("process_name", "").casefold(),
                row.get("process_pid") or 0,
            )
        )
        process_rows = process_rows[-process_limit:]

    return {
        "system_rows": [dict(row) for row in system_rows],
        "process_rows": process_rows,
        "source": {
            "bucket_seconds": bucket_seconds,
            "lookback_seconds": lookback_seconds,
            "system_buckets": len(system_rows),
            "process_buckets": len(process_rows),
            "process_identity_mode": process_identity_mode,
        },
    }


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
