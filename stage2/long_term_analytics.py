"""Long-term, time-aware analysis of saved system and process history.

This module is intentionally pure: it accepts rows returned by the existing
history layer and does not read the database, mutate application state, or
make diagnostic claims. It can therefore be tested and integrated separately.
"""

from datetime import datetime, timezone
import math
from statistics import median


DEFAULT_WINDOWS = {
    "1h": 60 * 60,
    "24h": 24 * 60 * 60,
    "7d": 7 * 24 * 60 * 60,
}

DEFAULT_THRESHOLDS = {
    "cpu_percent": 5.0,
    "ram_percent": 3.0,
    "disk_percent": 1.0,
    "ram_available_gb": 0.5,
    "disk_free_gb": 2.0,
    "memory_mb": 25.0,
    "cpu_process_percent": 5.0,
}

MIN_SAMPLES = 6
MIN_COVERAGE_RATIO = 0.5


def _parse_timestamp(value):
    """Return a UTC datetime or None for an invalid timestamp."""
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


def _normalize_rows(rows, value_key):
    """Sort valid samples and collapse duplicate timestamps (last row wins)."""
    if not isinstance(rows, (list, tuple)):
        return []

    by_timestamp = {}

    for row in rows:
        if not isinstance(row, dict):
            continue

        timestamp = _parse_timestamp(row.get("timestamp"))
        value = _finite_number(row.get(value_key))

        if timestamp is None or value is None:
            continue

        by_timestamp[timestamp] = value

    return [
        {"timestamp": timestamp, "value": value}
        for timestamp, value in sorted(by_timestamp.items())
    ]


def _empty_window(status, samples=0, coverage_ratio=0.0, max_gap=0.0):
    return {
        "status": status,
        "confidence": "none",
        "samples": samples,
        "coverage_ratio": round(coverage_ratio, 3),
        "start_value": None,
        "end_value": None,
        "change": None,
        "median_absolute_deviation": None,
        "max_gap_seconds": round(max_gap, 1),
    }


def _analyze_window(
    samples,
    duration_seconds,
    threshold,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
):
    if not samples:
        return _empty_window("insufficient_data")

    latest = samples[-1]["timestamp"]
    cutoff = latest.timestamp() - duration_seconds
    selected = [
        item for item in samples
        if item["timestamp"].timestamp() >= cutoff
    ]

    count = len(selected)
    if count < min_samples:
        return _empty_window("insufficient_data", samples=count)

    first_time = selected[0]["timestamp"].timestamp()
    last_time = selected[-1]["timestamp"].timestamp()
    span = max(0.0, last_time - first_time)
    coverage = min(1.0, span / duration_seconds) if duration_seconds else 0.0

    gaps = [
        selected[index]["timestamp"].timestamp()
        - selected[index - 1]["timestamp"].timestamp()
        for index in range(1, count)
    ]
    max_gap = max(gaps, default=0.0)

    if coverage < min_coverage_ratio:
        result = _empty_window(
            "insufficient_coverage",
            samples=count,
            coverage_ratio=coverage,
            max_gap=max_gap,
        )
        result["window_span_seconds"] = round(span, 1)
        return result

    midpoint = first_time + span / 2.0
    first_values = [
        item["value"] for item in selected
        if item["timestamp"].timestamp() <= midpoint
    ]
    last_values = [
        item["value"] for item in selected
        if item["timestamp"].timestamp() > midpoint
    ]

    if len(first_values) < 2 or len(last_values) < 2:
        return _empty_window(
            "insufficient_data",
            samples=count,
            coverage_ratio=coverage,
            max_gap=max_gap,
        )

    start_value = median(first_values)
    end_value = median(last_values)
    change = end_value - start_value
    threshold = max(0.0, float(threshold))

    if change >= threshold:
        status = "rising"
    elif change <= -threshold:
        status = "falling"
    else:
        status = "stable"

    all_values = [item["value"] for item in selected]
    center = median(all_values)
    mad = median([abs(value - center) for value in all_values])

    if (
        count >= 24
        and coverage >= 0.8
        and max_gap <= duration_seconds * 0.15
    ):
        confidence = "high"
    elif (
        count >= 12
        and coverage >= 0.6
        and max_gap <= duration_seconds * 0.3
    ):
        confidence = "medium"
    else:
        confidence = "low"

    return {
        "status": status,
        "confidence": confidence,
        "samples": count,
        "coverage_ratio": round(coverage, 3),
        "window_span_seconds": round(span, 1),
        "start_value": round(start_value, 3),
        "end_value": round(end_value, 3),
        "change": round(change, 3),
        "median_absolute_deviation": round(mad, 3),
        "max_gap_seconds": round(max_gap, 1),
    }


def analyze_metric_history(
    rows,
    metric_key,
    windows=None,
    threshold=None,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
):
    """Analyze one numeric metric over multiple rolling time windows.

    Timestamps may be ISO-8601 strings, datetime objects, or Unix timestamps.
    Window coverage is measured against the requested duration, not merely the
    number of rows. The analysis is relative to the newest valid sample, so an
    old database does not produce apparently current results.
    """
    if not isinstance(metric_key, str) or not metric_key.strip():
        raise ValueError("metric_key must be a non-empty string")

    selected_windows = DEFAULT_WINDOWS if windows is None else windows
    if not isinstance(selected_windows, dict) or not selected_windows:
        raise ValueError("windows must be a non-empty mapping")

    normalized = _normalize_rows(rows, metric_key)
    effective_threshold = (
        DEFAULT_THRESHOLDS.get(metric_key, 1.0)
        if threshold is None
        else float(threshold)
    )

    results = {}
    for name, duration in selected_windows.items():
        try:
            duration = float(duration)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("window durations must be positive numbers")

        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("window durations must be positive numbers")

        results[str(name)] = _analyze_window(
            normalized,
            duration_seconds=duration,
            threshold=effective_threshold,
            min_samples=max(4, int(min_samples)),
            min_coverage_ratio=min(
                1.0,
                max(0.0, float(min_coverage_ratio)),
            ),
        )

    latest_timestamp = (
        normalized[-1]["timestamp"].isoformat()
        if normalized else None
    )

    return {
        "metric": metric_key,
        "valid_samples": len(normalized),
        "latest_timestamp": latest_timestamp,
        "windows": results,
    }


def analyze_system_history(
    rows,
    windows=None,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
):
    """Analyze the system metrics stored by the existing history module."""
    metrics = (
        "cpu_percent",
        "ram_percent",
        "ram_available_gb",
        "disk_percent",
        "disk_free_gb",
    )

    return {
        metric: analyze_metric_history(
            rows,
            metric,
            windows=windows,
            min_samples=min_samples,
            min_coverage_ratio=min_coverage_ratio,
        )
        for metric in metrics
    }


def analyze_process_history(
    rows,
    process_name,
    windows=None,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
):
    """Analyze saved observations for one process name.

    Process history currently records only processes selected by the existing
    top-process monitor. Missing rows therefore mean "not recorded in this
    snapshot", not zero usage or proof that the process was absent.
    """
    if not isinstance(process_name, str) or not process_name.strip():
        raise ValueError("process_name must be a non-empty string")

    matching = [
        row for row in rows
        if isinstance(row, dict)
        and row.get("process_name") == process_name
    ] if isinstance(rows, (list, tuple)) else []

    memory_rows = [
        {"timestamp": row.get("timestamp"), "memory_mb": row.get("memory_mb")}
        for row in matching
    ]
    cpu_rows = [
        {"timestamp": row.get("timestamp"), "cpu_percent": row.get("cpu_percent")}
        for row in matching
    ]

    return {
        "process_name": process_name,
        "observations": len(matching),
        "memory": analyze_metric_history(
            memory_rows,
            "memory_mb",
            windows=windows,
            min_samples=min_samples,
            min_coverage_ratio=min_coverage_ratio,
        ),
        "cpu": analyze_metric_history(
            cpu_rows,
            "cpu_percent",
            windows=windows,
            threshold=DEFAULT_THRESHOLDS["cpu_process_percent"],
            min_samples=min_samples,
            min_coverage_ratio=min_coverage_ratio,
        ),
    }
