"""Conservative classification of observed resource-load levels.

The classifier deliberately does not infer activities such as gaming, office
work, or video editing. CPU/RAM measurements alone cannot identify intent.
"""

from datetime import datetime, timezone
import math
from statistics import median


DEFAULT_THRESHOLDS = {
    "low_cpu_median_max": 12.0,
    "low_ram_median_max": 80.0,
    "high_cpu_median_min": 65.0,
    "high_ram_median_min": 90.0,
}

ALLOWED_CONTEXTS = ("low_load", "moderate_load", "high_load", "unknown")


def _timestamp(value):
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


def _number(value, maximum=100.0):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(result) or result < 0 or result > maximum:
        return None
    return result


def _p90(values):
    ordered = sorted(values)
    index = max(0, math.ceil(0.90 * len(ordered)) - 1)
    return ordered[index]


def _validate_thresholds(thresholds):
    selected = dict(DEFAULT_THRESHOLDS)
    if thresholds is not None:
        if not isinstance(thresholds, dict):
            raise ValueError("thresholds must be a mapping")
        for key, raw_value in thresholds.items():
            if key not in selected:
                raise ValueError("unsupported load-context threshold: " + str(key))
            try:
                value = float(raw_value)
            except (TypeError, ValueError, OverflowError):
                raise ValueError("thresholds must be finite values")
            if not math.isfinite(value) or not 0 <= value <= 100:
                raise ValueError("thresholds must be between 0 and 100")
            selected[key] = value

    if selected["low_cpu_median_max"] >= selected["high_cpu_median_min"]:
        raise ValueError("low CPU threshold must be below high CPU threshold")
    if selected["low_ram_median_max"] >= selected["high_ram_median_min"]:
        raise ValueError("low RAM threshold must be below high RAM threshold")
    return selected


def classify_load_context(
    samples,
    window_seconds=60,
    min_samples=5,
    min_coverage_ratio=0.5,
    thresholds=None,
):
    """Classify a recent window as low, moderate, high, or unknown load.

    Expected rows contain timestamp, cpu_percent, and ram_percent. Both
    metrics must be valid in a row. The result is a descriptive load category,
    not an activity label and not a diagnostic severity.
    """
    if not isinstance(samples, (list, tuple)):
        samples = []

    try:
        duration = float(window_seconds)
        minimum_samples = max(3, int(min_samples))
        coverage_required = float(min_coverage_ratio)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("invalid load-context window configuration")

    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("window_seconds must be positive and finite")
    if not math.isfinite(coverage_required) or not 0 <= coverage_required <= 1:
        raise ValueError("min_coverage_ratio must be between 0 and 1")

    selected_thresholds = _validate_thresholds(thresholds)

    by_timestamp = {}
    for row in samples:
        if not isinstance(row, dict):
            continue
        stamp = _timestamp(row.get("timestamp"))
        cpu = _number(row.get("cpu_percent"))
        ram = _number(row.get("ram_percent"))
        if stamp is None or cpu is None or ram is None:
            continue
        by_timestamp[stamp] = {"timestamp": stamp, "cpu": cpu, "ram": ram}

    ordered = [by_timestamp[key] for key in sorted(by_timestamp)]
    empty = {
        "context": "unknown",
        "status": "insufficient_data",
        "confidence": "none",
        "samples": 0,
        "coverage_ratio": 0.0,
        "max_gap_seconds": 0.0,
        "cpu_median": None,
        "cpu_p90": None,
        "ram_median": None,
        "reason": "not_enough_valid_measurements",
    }
    if not ordered:
        return empty

    latest = ordered[-1]["timestamp"]
    cutoff = latest.timestamp() - duration
    selected = [
        item for item in ordered
        if item["timestamp"].timestamp() >= cutoff
    ]
    if not selected:
        return empty

    count = len(selected)
    times = [item["timestamp"].timestamp() for item in selected]
    span = max(0.0, times[-1] - times[0])
    coverage = min(1.0, span / duration)
    gaps = [times[index] - times[index - 1] for index in range(1, count)]
    max_gap = max(gaps, default=0.0)
    cpu_values = [item["cpu"] for item in selected]
    ram_values = [item["ram"] for item in selected]

    result = {
        "context": "unknown",
        "status": "insufficient_data",
        "confidence": "none",
        "samples": count,
        "coverage_ratio": round(coverage, 3),
        "max_gap_seconds": round(max_gap, 1),
        "cpu_median": round(median(cpu_values), 2),
        "cpu_p90": round(_p90(cpu_values), 2),
        "ram_median": round(median(ram_values), 2),
        "reason": "not_enough_valid_measurements",
    }

    if count < minimum_samples:
        return result
    if coverage < coverage_required:
        result["status"] = "insufficient_coverage"
        result["reason"] = "window_coverage_too_low"
        return result

    cpu_mid = median(cpu_values)
    ram_mid = median(ram_values)

    if (
        cpu_mid <= selected_thresholds["low_cpu_median_max"]
        and ram_mid <= selected_thresholds["low_ram_median_max"]
    ):
        context = "low_load"
        reason = "sustained_low_cpu_and_ram"
    elif (
        cpu_mid >= selected_thresholds["high_cpu_median_min"]
        or ram_mid >= selected_thresholds["high_ram_median_min"]
    ):
        context = "high_load"
        reason = "sustained_high_cpu_or_ram"
    else:
        context = "moderate_load"
        reason = "resource_load_between_low_and_high_ranges"

    if count >= 12 and coverage >= 0.8 and max_gap <= duration * 0.15:
        confidence = "high"
    elif count >= 7 and coverage >= 0.6 and max_gap <= duration * 0.3:
        confidence = "medium"
    else:
        confidence = "low"

    result.update({
        "context": context,
        "status": "classified",
        "confidence": confidence,
        "reason": reason,
    })
    return result
