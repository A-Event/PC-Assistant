"""Long-term summaries and rankings for saved process observations.

The existing history database stores only selected top-process observations.
This module therefore measures what was recorded and never interprets a
missing process row as zero usage or proof that the process was not running.
"""

from datetime import datetime, timezone
import math
from statistics import median

from pc_assistant.stage2.long_term_analytics import (
    DEFAULT_WINDOWS,
    analyze_metric_history,
)


DEFAULT_CPU_HIGH_THRESHOLD = 20.0
DEFAULT_MEMORY_HIGH_THRESHOLD_MB = 512.0

RECURRENCE_BUCKET_SECONDS = {
    "1h": 5 * 60,
    "24h": 60 * 60,
    "7d": 24 * 60 * 60,
}

MIN_SAMPLES = 6
MIN_COVERAGE_RATIO = 0.5


def _parse_timestamp(value):
    try:
        if isinstance(value, datetime):
            parsed = value
        elif isinstance(value, (int, float)) and math.isfinite(float(value)):
            parsed = datetime.fromtimestamp(float(value), tz=timezone.utc)
        elif isinstance(value, str):
            text = value.strip()
            if not text:
                return None
            if text.endswith("Z"):
                text = text[:-1] + "+00:00"
            parsed = datetime.fromisoformat(text)
        else:
            return None
    except (OverflowError, OSError, TypeError, ValueError):
        return None

    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _finite_number(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _validate_windows(windows):
    selected = DEFAULT_WINDOWS if windows is None else windows
    if not isinstance(selected, dict) or not selected:
        raise ValueError("windows must be a non-empty mapping")

    result = {}
    for name, duration in selected.items():
        try:
            duration = float(duration)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("window durations must be positive numbers")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("window durations must be positive numbers")
        result[str(name)] = duration
    return result


def _normalize_metric(rows, key):
    by_timestamp = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        timestamp = _parse_timestamp(row.get("timestamp"))
        value = _finite_number(row.get(key))
        if timestamp is not None and value is not None:
            by_timestamp[timestamp] = value
    return [
        {"timestamp": timestamp, "value": value}
        for timestamp, value in sorted(by_timestamp.items())
    ]


def _select(samples, cutoff, reference):
    if cutoff is None or reference is None:
        return []
    return [
        item for item in samples
        if cutoff <= item["timestamp"].timestamp() <= reference.timestamp()
    ]


def _bucket_seconds(window_name, duration):
    if window_name in RECURRENCE_BUCKET_SECONDS:
        return RECURRENCE_BUCKET_SECONDS[window_name]
    return max(60.0, min(24 * 60 * 60.0, duration / 12.0))


def _trend(samples, duration, threshold, min_samples, min_coverage):
    count = len(samples)
    if count < min_samples:
        return {
            "status": "insufficient_data",
            "confidence": "none",
            "samples": count,
            "coverage_ratio": 0.0,
            "change": None,
            "max_gap_seconds": 0.0,
        }

    first_time = samples[0]["timestamp"].timestamp()
    last_time = samples[-1]["timestamp"].timestamp()
    span = max(0.0, last_time - first_time)
    coverage = min(1.0, span / duration)
    gaps = [
        samples[index]["timestamp"].timestamp()
        - samples[index - 1]["timestamp"].timestamp()
        for index in range(1, count)
    ]
    max_gap = max(gaps, default=0.0)

    if coverage < min_coverage:
        status = "insufficient_coverage"
        confidence = "none"
        change = None
    else:
        midpoint = first_time + span / 2.0
        early = [
            item["value"] for item in samples
            if item["timestamp"].timestamp() <= midpoint
        ]
        late = [
            item["value"] for item in samples
            if item["timestamp"].timestamp() > midpoint
        ]
        if len(early) < 2 or len(late) < 2:
            status = "insufficient_data"
            confidence = "none"
            change = None
        else:
            change = median(late) - median(early)
            if change >= threshold:
                status = "rising"
            elif change <= -threshold:
                status = "falling"
            else:
                status = "stable"

            if count >= 24 and coverage >= 0.8 and max_gap <= duration * 0.15:
                confidence = "high"
            elif count >= 12 and coverage >= 0.6 and max_gap <= duration * 0.3:
                confidence = "medium"
            else:
                confidence = "low"

    return {
        "status": status,
        "confidence": confidence,
        "samples": count,
        "coverage_ratio": round(coverage, 3),
        "change": round(change, 3) if change is not None else None,
        "max_gap_seconds": round(max_gap, 1),
    }


def _metric_summary(
    samples,
    threshold,
    duration,
    bucket_seconds,
    min_samples,
    min_coverage,
    trend_threshold,
):
    count = len(samples)
    if not count:
        statistics = {
            "status": "insufficient_data",
            "samples": 0,
            "median": None,
            "p95": None,
            "peak": None,
            "coverage_ratio": 0.0,
            "max_gap_seconds": 0.0,
            "high_usage": {
                "threshold": threshold,
                "samples": 0,
                "sample_ratio": 0.0,
                "time_buckets": 0,
                "recurring": None,
            },
        }
        trend = _trend([], duration, trend_threshold, min_samples, min_coverage)
        return {"statistics": statistics, "trend": trend}

    values = [item["value"] for item in samples]
    ordered = sorted(values)
    p95_index = max(0, math.ceil(0.95 * count) - 1)
    first_time = samples[0]["timestamp"].timestamp()
    last_time = samples[-1]["timestamp"].timestamp()
    span = max(0.0, last_time - first_time)
    coverage = min(1.0, span / duration)
    gaps = [
        samples[index]["timestamp"].timestamp()
        - samples[index - 1]["timestamp"].timestamp()
        for index in range(1, count)
    ]
    max_gap = max(gaps, default=0.0)

    high = [item for item in samples if item["value"] >= threshold]
    high_buckets = {
        int(item["timestamp"].timestamp() // bucket_seconds)
        for item in high
    }

    if count < min_samples:
        status = "insufficient_data"
    elif coverage < min_coverage:
        status = "insufficient_coverage"
    else:
        status = "available"

    recurring = None
    if status == "available":
        recurring = len(high) >= 3 and len(high_buckets) >= 2

    statistics = {
        "status": status,
        "samples": count,
        "median": round(median(values), 3),
        "p95": round(ordered[p95_index], 3),
        "peak": round(max(values), 3),
        "coverage_ratio": round(coverage, 3),
        "max_gap_seconds": round(max_gap, 1),
        "high_usage": {
            "threshold": round(threshold, 3),
            "samples": len(high),
            "sample_ratio": round(len(high) / count, 3),
            "time_buckets": len(high_buckets),
            "recurring": recurring,
        },
    }

    return {
        "statistics": statistics,
        "trend": _trend(
            samples,
            duration,
            trend_threshold,
            min_samples,
            min_coverage,
        ),
    }


def _recorded_snapshot_ratio(process_timestamps, system_timestamps):
    if not system_timestamps:
        return None
    recorded = len(set(process_timestamps).intersection(system_timestamps))
    return round(recorded / len(system_timestamps), 3)


def _process_identity(row):
    """Return a stable identity only when both PID and create time are known."""
    raw_pid = row.get("process_pid", row.get("pid"))
    raw_create_time = row.get("process_create_time", row.get("create_time"))
    pid_value = _finite_number(raw_pid)
    create_time = _finite_number(raw_create_time)

    if (
        pid_value is not None
        and pid_value > 0
        and pid_value.is_integer()
        and create_time is not None
        and create_time >= 0
    ):
        return {
            "type": "pid_start_time",
            "pid": int(pid_value),
            "create_time": create_time,
        }

    return {
        "type": "name_only",
        "pid": None,
        "create_time": None,
    }


def summarize_process_history(
    system_rows,
    process_rows,
    windows=None,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
    cpu_high_threshold=DEFAULT_CPU_HIGH_THRESHOLD,
    memory_high_threshold_mb=DEFAULT_MEMORY_HIGH_THRESHOLD_MB,
    top_n=10,
):
    """Return per-window process summaries and CPU/memory rankings.

    Rows with both process_pid and process_create_time are tracked as separate
    process instances. Legacy rows lacking either field remain grouped by
    process name, but are never merged into a PID-identified process.
    """
    selected_windows = _validate_windows(windows)
    try:
        min_samples = max(4, int(min_samples))
        min_coverage = min(1.0, max(0.0, float(min_coverage_ratio)))
        top_n = max(1, int(top_n))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("invalid minimum sample, coverage, or ranking setting")
    if not math.isfinite(min_coverage):
        raise ValueError("min_coverage_ratio must be finite")

    cpu_threshold = _finite_number(cpu_high_threshold)
    memory_threshold = _finite_number(memory_high_threshold_mb)
    if cpu_threshold is None or cpu_threshold < 0:
        raise ValueError("cpu_high_threshold must be non-negative")
    if memory_threshold is None or memory_threshold < 0:
        raise ValueError("memory_high_threshold_mb must be non-negative")

    system_timestamps = set()
    if isinstance(system_rows, (list, tuple)):
        for row in system_rows:
            if isinstance(row, dict):
                timestamp = _parse_timestamp(row.get("timestamp"))
                if timestamp is not None:
                    system_timestamps.add(timestamp)

    grouped = {}
    if isinstance(process_rows, (list, tuple)):
        for row in process_rows:
            if not isinstance(row, dict):
                continue
            name = row.get("process_name")
            timestamp = _parse_timestamp(row.get("timestamp"))
            if not isinstance(name, str) or not name.strip() or timestamp is None:
                continue

            name = name.strip()
            identity = _process_identity(row)
            group_key = (
                name,
                identity["type"],
                identity["pid"],
                identity["create_time"],
            )
            if group_key not in grouped:
                grouped[group_key] = {
                    "process_name": name,
                    "identity": identity,
                    "rows": [],
                }
            grouped[group_key]["rows"].append(row)

    latest_candidates = list(system_timestamps)
    for group in grouped.values():
        for row in group["rows"]:
            timestamp = _parse_timestamp(row.get("timestamp"))
            if timestamp is not None:
                latest_candidates.append(timestamp)
    reference = max(latest_candidates) if latest_candidates else None

    window_results = {}
    for window_name, duration in selected_windows.items():
        cutoff = reference.timestamp() - duration if reference else None
        system_in_window = {
            timestamp for timestamp in system_timestamps
            if cutoff is not None
            and cutoff <= timestamp.timestamp() <= reference.timestamp()
        }
        bucket_seconds = _bucket_seconds(window_name, duration)
        process_results = []
        cpu_ranking = []
        memory_ranking = []

        for group in grouped.values():
            process_name = group["process_name"]
            identity = group["identity"]
            rows = group["rows"]

            memory_samples = _normalize_metric(rows, "memory_mb")
            cpu_samples = _normalize_metric(rows, "cpu_percent")
            memory_selected = _select(memory_samples, cutoff, reference)
            cpu_selected = _select(cpu_samples, cutoff, reference)

            recorded_timestamps = {
                item["timestamp"] for item in memory_selected + cpu_selected
            }
            recorded_ratio = _recorded_snapshot_ratio(
                recorded_timestamps,
                system_in_window,
            )

            memory = _metric_summary(
                memory_selected,
                memory_threshold,
                duration,
                bucket_seconds,
                min_samples,
                min_coverage,
                trend_threshold=25.0,
            )
            cpu = _metric_summary(
                cpu_selected,
                cpu_threshold,
                duration,
                bucket_seconds,
                min_samples,
                min_coverage,
                trend_threshold=5.0,
            )

            identity_key = (
                f"pid:{identity['pid']}:create:{identity['create_time']:.6f}"
                if identity["type"] == "pid_start_time"
                else f"name:{process_name.casefold()}"
            )
            process_result = {
                "process_name": process_name,
                "process_identity": identity["type"],
                "process_identity_key": identity_key,
                "process_pid": identity["pid"],
                "process_create_time": identity["create_time"],
                "observations": max(len(memory_selected), len(cpu_selected)),
                "recorded_snapshot_ratio": recorded_ratio,
                "memory": memory,
                "cpu": cpu,
            }
            process_results.append(process_result)

            ranking_identity = {
                "process_name": process_name,
                "process_identity": identity["type"],
                "process_identity_key": identity_key,
                "process_pid": identity["pid"],
                "process_create_time": identity["create_time"],
                "recorded_snapshot_ratio": recorded_ratio,
            }
            if cpu["statistics"]["status"] == "available":
                cpu_ranking.append({
                    **ranking_identity,
                    "median": cpu["statistics"]["median"],
                    "p95": cpu["statistics"]["p95"],
                    "peak": cpu["statistics"]["peak"],
                    "samples": cpu["statistics"]["samples"],
                    "high_usage": cpu["statistics"]["high_usage"],
                })

            if memory["statistics"]["status"] == "available":
                memory_ranking.append({
                    **ranking_identity,
                    "median": memory["statistics"]["median"],
                    "p95": memory["statistics"]["p95"],
                    "peak": memory["statistics"]["peak"],
                    "samples": memory["statistics"]["samples"],
                    "high_usage": memory["statistics"]["high_usage"],
                })

        process_results.sort(
            key=lambda item: (
                item["process_name"].casefold(),
                item["process_identity"],
                item["process_pid"] or 0,
                item["process_create_time"] or 0.0,
            )
        )
        cpu_ranking.sort(
            key=lambda item: (item["median"], item["p95"], item["peak"]),
            reverse=True,
        )
        memory_ranking.sort(
            key=lambda item: (item["median"], item["p95"], item["peak"]),
            reverse=True,
        )

        window_results[window_name] = {
            "status": "available" if reference else "insufficient_data",
            "system_snapshots": len(system_in_window),
            "processes_observed": sum(
                1 for item in process_results if item["observations"] > 0
            ),
            "processes": process_results,
            "rankings": {
                "cpu": cpu_ranking[:top_n],
                "memory": memory_ranking[:top_n],
            },
        }

    return {
        "reference_timestamp": reference.isoformat() if reference else None,
        "process_count": len(grouped),
        "windows": window_results,
    }
