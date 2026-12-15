"""Detect recurring system pressure patterns in saved snapshots.

This module is descriptive only. It reports repeated observations against
configurable thresholds; it does not diagnose hardware faults or infer causes.
"""

from datetime import datetime, timezone
import math
from statistics import median

from pc_assistant.stage2.long_term_analytics import DEFAULT_WINDOWS


DEFAULT_PRESSURE_THRESHOLDS = {
    "cpu_percent": {"operator": "gte", "value": 85.0},
    "ram_percent": {"operator": "gte", "value": 90.0},
    "ram_available_gb": {"operator": "lte", "value": 1.0},
    "disk_percent": {"operator": "gte", "value": 95.0},
    "disk_free_gb": {"operator": "lte", "value": 10.0},
}

PATTERN_LABELS = {
    "cpu_percent": "high_cpu_usage",
    "ram_percent": "high_ram_usage",
    "ram_available_gb": "low_available_ram",
    "disk_percent": "high_disk_usage",
    "disk_free_gb": "low_disk_space",
}

RECURRENCE_BUCKET_SECONDS = {
    "1h": 5 * 60,
    "24h": 60 * 60,
    "7d": 24 * 60 * 60,
}

MIN_SAMPLES = 6
MIN_COVERAGE_RATIO = 0.5
MIN_RECURRING_SAMPLES = 3
MIN_RECURRING_BUCKETS = 2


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


def _validate_windows(windows):
    selected = DEFAULT_WINDOWS if windows is None else windows
    if not isinstance(selected, dict) or not selected:
        raise ValueError("windows must be a non-empty mapping")

    validated = {}
    for name, duration in selected.items():
        try:
            duration = float(duration)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("window durations must be positive numbers")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("window durations must be positive numbers")
        validated[str(name)] = duration
    return validated


def _validate_thresholds(thresholds):
    selected = DEFAULT_PRESSURE_THRESHOLDS if thresholds is None else thresholds
    if not isinstance(selected, dict):
        raise ValueError("thresholds must be a mapping")

    validated = {
        key: dict(value)
        for key, value in DEFAULT_PRESSURE_THRESHOLDS.items()
    }

    for metric, config in selected.items():
        if metric not in DEFAULT_PRESSURE_THRESHOLDS:
            raise ValueError("unsupported system metric: " + str(metric))
        if not isinstance(config, dict):
            raise ValueError("each threshold must contain operator and value")
        operator = config.get("operator")
        value = _finite_number(config.get("value"))
        if operator not in ("gte", "lte") or value is None:
            raise ValueError("threshold operator must be gte or lte and value must be finite")
        validated[metric] = {"operator": operator, "value": value}

    return validated


def _normalize_metric(rows, metric):
    by_timestamp = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        timestamp = _parse_timestamp(row.get("timestamp"))
        value = _finite_number(row.get(metric))
        if timestamp is not None and value is not None:
            by_timestamp[timestamp] = value

    return [
        {"timestamp": timestamp, "value": value}
        for timestamp, value in sorted(by_timestamp.items())
    ]


def _recurrence_bucket_seconds(window_name, duration):
    if window_name in RECURRENCE_BUCKET_SECONDS:
        return RECURRENCE_BUCKET_SECONDS[window_name]
    return max(60.0, min(24 * 60 * 60.0, duration / 12.0))


def _empty_metric_result(metric, config, status, duration, bucket_seconds):
    return {
        "metric": metric,
        "pattern": PATTERN_LABELS[metric],
        "operator": config["operator"],
        "threshold": config["value"],
        "status": status,
        "confidence": "none",
        "samples": 0,
        "coverage_ratio": 0.0,
        "max_gap_seconds": 0.0,
        "median": None,
        "p95": None,
        "peak": None,
        "condition_samples": 0,
        "condition_sample_ratio": 0.0,
        "condition_buckets": 0,
        "recurrence_bucket_seconds": round(bucket_seconds, 1),
        "recurring": None,
    }


def _condition_matches(value, operator, threshold):
    if operator == "gte":
        return value >= threshold
    return value <= threshold


def _summarize_metric_window(
    metric,
    samples,
    config,
    reference,
    duration,
    bucket_seconds,
    min_samples,
    min_coverage_ratio,
):
    cutoff = reference.timestamp() - duration
    selected = [
        item for item in samples
        if cutoff <= item["timestamp"].timestamp() <= reference.timestamp()
    ]

    count = len(selected)
    if count == 0:
        return _empty_metric_result(
            metric, config, "insufficient_data", duration, bucket_seconds
        )

    first_time = selected[0]["timestamp"].timestamp()
    last_time = selected[-1]["timestamp"].timestamp()
    span = max(0.0, last_time - first_time)
    coverage = min(1.0, span / duration)
    gaps = [
        selected[index]["timestamp"].timestamp()
        - selected[index - 1]["timestamp"].timestamp()
        for index in range(1, count)
    ]
    max_gap = max(gaps, default=0.0)

    values = [item["value"] for item in selected]
    ordered = sorted(values)
    p95_index = max(0, math.ceil(0.95 * count) - 1)
    condition_items = [
        item for item in selected
        if _condition_matches(
            item["value"],
            config["operator"],
            config["value"],
        )
    ]
    condition_buckets = {
        int(item["timestamp"].timestamp() // bucket_seconds)
        for item in condition_items
    }

    if count < min_samples:
        status = "insufficient_data"
        confidence = "none"
        recurring = None
    elif coverage < min_coverage_ratio:
        status = "insufficient_coverage"
        confidence = "none"
        recurring = None
    else:
        status = "available"
        recurring = (
            len(condition_items) >= MIN_RECURRING_SAMPLES
            and len(condition_buckets) >= MIN_RECURRING_BUCKETS
        )
        if count >= 24 and coverage >= 0.8 and max_gap <= duration * 0.15:
            confidence = "high"
        elif count >= 12 and coverage >= 0.6 and max_gap <= duration * 0.3:
            confidence = "medium"
        else:
            confidence = "low"

    return {
        "metric": metric,
        "pattern": PATTERN_LABELS[metric],
        "operator": config["operator"],
        "threshold": round(config["value"], 3),
        "status": status,
        "confidence": confidence,
        "samples": count,
        "coverage_ratio": round(coverage, 3),
        "max_gap_seconds": round(max_gap, 1),
        "median": round(median(values), 3),
        "p95": round(ordered[p95_index], 3),
        "peak": round(max(values), 3),
        "condition_samples": len(condition_items),
        "condition_sample_ratio": round(len(condition_items) / count, 3),
        "condition_buckets": len(condition_buckets),
        "recurrence_bucket_seconds": round(bucket_seconds, 1),
        "recurring": recurring,
    }


def summarize_system_history(
    rows,
    windows=None,
    thresholds=None,
    min_samples=MIN_SAMPLES,
    min_coverage_ratio=MIN_COVERAGE_RATIO,
):
    """Summarize recurring system pressure patterns across rolling windows.

    A condition is called recurring only when it has enough valid samples,
    enough temporal coverage, at least three threshold crossings, and those
    crossings occur in at least two independent time buckets. Missing metric
    observations are ignored rather than treated as zero.
    """
    if not isinstance(rows, (list, tuple)):
        rows = []

    selected_windows = _validate_windows(windows)
    selected_thresholds = _validate_thresholds(thresholds)

    try:
        minimum_samples = max(4, int(min_samples))
        minimum_coverage = min(1.0, max(0.0, float(min_coverage_ratio)))
    except (TypeError, ValueError, OverflowError):
        raise ValueError("invalid minimum sample or coverage setting")

    if not math.isfinite(minimum_coverage):
        raise ValueError("minimum coverage must be finite")

    normalized = {
        metric: _normalize_metric(rows, metric)
        for metric in DEFAULT_PRESSURE_THRESHOLDS
    }

    timestamp_candidates = []
    for row in rows:
        if isinstance(row, dict):
            timestamp = _parse_timestamp(row.get("timestamp"))
            if timestamp is not None:
                timestamp_candidates.append(timestamp)
    reference = max(timestamp_candidates) if timestamp_candidates else None

    window_results = {}
    for window_name, duration in selected_windows.items():
        bucket_seconds = _recurrence_bucket_seconds(window_name, duration)
        metrics = {}
        patterns = []

        for metric, config in selected_thresholds.items():
            samples = normalized[metric]
            if reference is None:
                result = _empty_metric_result(
                    metric, config, "insufficient_data", duration, bucket_seconds
                )
            else:
                result = _summarize_metric_window(
                    metric,
                    samples,
                    config,
                    reference,
                    duration,
                    bucket_seconds,
                    minimum_samples,
                    minimum_coverage,
                )

            metrics[metric] = result
            patterns.append({
                "id": result["pattern"],
                "metric": metric,
                "status": (
                    result["status"]
                    if result["status"] != "available"
                    else ("recurring" if result["recurring"] else "not_recurring")
                ),
                "confidence": result["confidence"],
                "operator": result["operator"],
                "threshold": result["threshold"],
                "observations": result["condition_samples"],
                "sample_ratio": result["condition_sample_ratio"],
                "time_buckets": result["condition_buckets"],
                "coverage_ratio": result["coverage_ratio"],
                "max_gap_seconds": result["max_gap_seconds"],
            })

        window_results[window_name] = {
            "status": "available" if reference is not None else "insufficient_data",
            "reference_timestamp": reference.isoformat() if reference else None,
            "system_snapshots": len({
                _parse_timestamp(row.get("timestamp"))
                for row in rows
                if isinstance(row, dict) and _parse_timestamp(row.get("timestamp")) is not None
                and reference is not None
                and reference.timestamp() - duration
                    <= _parse_timestamp(row.get("timestamp")).timestamp()
                    <= reference.timestamp()
            }),
            "metrics": metrics,
            "patterns": patterns,
        }

    return {
        "reference_timestamp": reference.isoformat() if reference else None,
        "windows": window_results,
    }
