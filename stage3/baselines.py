"""Robust context-specific baselines and personal-deviation comparisons."""

from datetime import datetime, timezone
import math
from statistics import median


DEFAULT_BASELINE_METRICS = {
    "cpu_percent": {"minimum": 0.0, "maximum": 100.0, "minimum_delta": 5.0},
    "ram_percent": {"minimum": 0.0, "maximum": 100.0, "minimum_delta": 5.0},
    "ram_available_gb": {"minimum": 0.0, "maximum": None, "minimum_delta": 0.5},
    "disk_used_percent": {"minimum": 0.0, "maximum": 100.0, "minimum_delta": 1.0},
    "disk_free_gb": {"minimum": 0.0, "maximum": None, "minimum_delta": 2.0},
}

KNOWN_CONTEXTS = ("low_load", "moderate_load", "high_load")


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


def _number(value, minimum=0.0, maximum=None):
    try:
        result = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    if not math.isfinite(result) or result < minimum:
        return None
    if maximum is not None and result > maximum:
        return None
    return result


def _p90(values):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.90 * len(ordered)) - 1)]


def _normalize_metric(rows, metric, context_key, context):
    by_timestamp = {}
    config = DEFAULT_BASELINE_METRICS[metric]
    for row in rows:
        if not isinstance(row, dict) or row.get(context_key) != context:
            continue
        stamp = _timestamp(row.get("timestamp"))
        value = _number(
            row.get(metric),
            minimum=config["minimum"],
            maximum=config["maximum"],
        )
        if stamp is not None and value is not None:
            by_timestamp[stamp] = value
    return [
        {"timestamp": stamp, "value": value}
        for stamp, value in sorted(by_timestamp.items())
    ]


def _empty_summary(
    status,
    sample_count=0,
    span=0.0,
    max_gap=0.0,
    wall_span=0.0,
    session_count=0,
):
    return {
        "status": status,
        "confidence": "none",
        "sample_count": sample_count,
        # span_seconds counts monitored time within sessions; machine-off
        # periods are reported separately and do not invalidate the baseline.
        "span_seconds": round(span, 1),
        "wall_span_seconds": round(wall_span, 1),
        "session_count": session_count,
        "max_gap_seconds": round(max_gap, 1),
        "median": None,
        "p90": None,
        "mad": None,
        "minimum": None,
        "maximum": None,
        "minimum_delta": None,
    }


def _summarize_metric(
    rows,
    metric,
    context_key,
    context,
    min_samples,
    min_span_seconds,
    max_gap_seconds,
):
    samples = _normalize_metric(rows, metric, context_key, context)
    count = len(samples)
    if not samples:
        return _empty_summary("insufficient_samples")

    times = [item["timestamp"].timestamp() for item in samples]
    wall_span = max(0.0, times[-1] - times[0])
    gaps = [times[index] - times[index - 1] for index in range(1, count)]
    # Large gaps mark separate monitoring sessions. Count only the time
    # actually covered within sessions; overnight shutdowns are not missing
    # measurements inside an active monitoring session.
    active_gaps = [gap for gap in gaps if gap <= max_gap_seconds]
    span = sum(active_gaps)
    max_gap = max(active_gaps, default=0.0)
    session_count = 1 + sum(1 for gap in gaps if gap > max_gap_seconds)
    values = [item["value"] for item in samples]
    center = median(values)
    deviations = [abs(value - center) for value in values]
    mad = median(deviations)

    config = DEFAULT_BASELINE_METRICS[metric]
    result = _empty_summary(
        "ready",
        count,
        span,
        max_gap,
        wall_span=wall_span,
        session_count=session_count,
    )
    result.update({
        "median": round(center, 3),
        "p90": round(_p90(values), 3),
        "mad": round(mad, 3),
        "minimum": round(min(values), 3),
        "maximum": round(max(values), 3),
        "minimum_delta": config["minimum_delta"],
    })

    if count < min_samples:
        result["status"] = "insufficient_samples"
        return result
    if span < min_span_seconds:
        result["status"] = "insufficient_span"
        return result
    if max_gap > max_gap_seconds:
        result["status"] = "insufficient_coverage"
        return result

    if count >= 100 and span >= 1800 and max_gap <= 30:
        confidence = "high"
    elif count >= 40 and span >= 600 and max_gap <= 60:
        confidence = "medium"
    else:
        confidence = "low"
    result["confidence"] = confidence
    return result


def build_context_baselines(
    samples,
    context_key="load_context",
    contexts=None,
    min_samples=20,
    min_span_seconds=300,
    max_gap_seconds=120,
):
    """Build per-context distributions from explicitly labelled observations.

    Rows must carry one of the known load-context labels in context_key.
    Unclassified observations are deliberately excluded instead of being
    mixed into an apparently meaningful personal baseline.
    """
    if not isinstance(samples, (list, tuple)):
        samples = []
    if not isinstance(context_key, str) or not context_key.strip():
        raise ValueError("context_key must be a non-empty string")

    try:
        minimum_samples = max(2, int(min_samples))
        minimum_span = float(min_span_seconds)
        maximum_gap = float(max_gap_seconds)
    except (TypeError, ValueError, OverflowError):
        raise ValueError("invalid baseline coverage configuration")

    if (
        not math.isfinite(minimum_span)
        or minimum_span < 0
        or not math.isfinite(maximum_gap)
        or maximum_gap <= 0
    ):
        raise ValueError("baseline span and maximum gap must be finite and valid")

    selected_contexts = KNOWN_CONTEXTS if contexts is None else contexts
    if not isinstance(selected_contexts, (list, tuple, set)):
        raise ValueError("contexts must be a sequence")
    normalized_contexts = []
    for context in selected_contexts:
        if context not in KNOWN_CONTEXTS:
            raise ValueError("unsupported baseline context: " + str(context))
        if context not in normalized_contexts:
            normalized_contexts.append(context)

    result = {
        "schema_version": 1,
        "context_key": context_key,
        "contexts": {},
        "excluded_unclassified_samples": sum(
            1 for row in samples
            if isinstance(row, dict) and row.get(context_key) not in KNOWN_CONTEXTS
        ),
    }

    for context in normalized_contexts:
        metrics = {}
        for metric in DEFAULT_BASELINE_METRICS:
            metrics[metric] = _summarize_metric(
                samples,
                metric,
                context_key,
                context,
                minimum_samples,
                minimum_span,
                maximum_gap,
            )
        ready_count = sum(
            1 for item in metrics.values() if item["status"] == "ready"
        )
        result["contexts"][context] = {
            "status": "ready" if ready_count else "learning",
            "ready_metrics": ready_count,
            "metrics": metrics,
        }

    return result


def compare_to_baseline(
    current_values,
    baselines,
    context,
    minimum_deltas=None,
):
    """Compare current metrics with a learned context baseline.

    This is descriptive only. It reports deviations and never changes
    diagnostic severity, thresholds, or recommendations by itself.
    """
    current_values = current_values if isinstance(current_values, dict) else {}
    if not isinstance(baselines, dict):
        baselines = {}

    context_data = baselines.get("contexts", {}).get(context, {})
    metric_baselines = context_data.get("metrics", {})
    deltas = {}
    if minimum_deltas is not None:
        if not isinstance(minimum_deltas, dict):
            raise ValueError("minimum_deltas must be a mapping")
        deltas = minimum_deltas

    results = {}
    for metric, config in DEFAULT_BASELINE_METRICS.items():
        raw_current = current_values.get(metric)
        current = _number(
            raw_current,
            minimum=config["minimum"],
            maximum=config["maximum"],
        )
        baseline = metric_baselines.get(metric, {})
        if current is None:
            results[metric] = {
                "status": "unavailable",
                "confidence": "none",
                "current": None,
                "baseline_median": baseline.get("median"),
                "difference": None,
                "threshold": None,
            }
            continue

        if baseline.get("status") != "ready":
            results[metric] = {
                "status": "baseline_not_ready",
                "confidence": baseline.get("confidence", "none"),
                "current": round(current, 3),
                "baseline_median": baseline.get("median"),
                "difference": None,
                "threshold": None,
            }
            continue

        center = _number(baseline.get("median"))
        mad = _number(baseline.get("mad"))
        default_delta = config["minimum_delta"]
        selected_delta = deltas.get(metric, default_delta)
        try:
            selected_delta = float(selected_delta)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("minimum deviation thresholds must be finite")
        if not math.isfinite(selected_delta) or selected_delta < 0:
            raise ValueError("minimum deviation thresholds must be finite and non-negative")
        if center is None or mad is None:
            results[metric] = {
                "status": "baseline_not_ready",
                "confidence": "none",
                "current": round(current, 3),
                "baseline_median": None,
                "difference": None,
                "threshold": None,
            }
            continue

        difference = current - center
        threshold = max(selected_delta, 2.5 * 1.4826 * mad)
        if difference > threshold:
            status = "higher_than_usual"
        elif difference < -threshold:
            status = "lower_than_usual"
        else:
            status = "within_usual_range"

        results[metric] = {
            "status": status,
            "confidence": baseline.get("confidence", "low"),
            "current": round(current, 3),
            "baseline_median": round(center, 3),
            "difference": round(difference, 3),
            "threshold": round(threshold, 3),
        }

    return {
        "context": context if context in KNOWN_CONTEXTS else "unknown",
        "baseline_status": context_data.get("status", "unavailable"),
        "metrics": results,
        "interpretation": (
            "Сравнение с привычными значениями описывает отклонение и "
            "не заменяет системную диагностику."
        ),
    }
