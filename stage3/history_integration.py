"""Read-only Stage 3 analysis against persisted context-labelled history."""

from datetime import datetime, timezone

from pc_assistant import history
from pc_assistant.stage3.analysis import analyze_device_context


DEFAULT_LOOKBACK_SECONDS = 14 * 24 * 60 * 60
DEFAULT_HISTORY_LIMIT = 100000
MAX_CURRENT_SAMPLE_AGE_SECONDS = 45.0
HISTORICAL_CONTEXT_WINDOW_SECONDS = 75.0


def _parse_utc(value):
    try:
        text = str(value).strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
    except (TypeError, ValueError, OverflowError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def analyze_saved_device_context(
    hardware_facts,
    limit=DEFAULT_HISTORY_LIMIT,
    lookback_seconds=DEFAULT_LOOKBACK_SECONDS,
    now=None,
):
    """Build baselines and compare only a sufficiently recent saved sample."""
    current_time = _parse_utc(now) if now is not None else datetime.now(timezone.utc)
    if current_time is None:
        raise ValueError("now must be a valid timestamp")
    rows = history.get_device_context_history(
        limit=limit,
        lookback_seconds=lookback_seconds,
    )

    if not rows:
        result = analyze_device_context(
            hardware_facts,
            [],
            labelled_history=[],
            current_values={},
        )
        result["source"] = {
            "samples": 0,
            "classified_samples": 0,
            "lookback_seconds": lookback_seconds,
            "latest_timestamp": None,
            "latest_age_seconds": None,
            "history_status": "empty",
            "context_counts": {},
        }
        return result

    latest_timestamp = rows[-1].get("timestamp")
    latest = _parse_utc(latest_timestamp)
    latest_age = (
        (current_time - latest).total_seconds()
        if latest is not None
        else None
    )
    is_fresh = (
        latest_age is not None
        and -30.0 <= latest_age <= MAX_CURRENT_SAMPLE_AGE_SECONDS
    )

    recent_samples = []
    if is_fresh and latest is not None:
        for row in rows:
            stamp = _parse_utc(row.get("timestamp"))
            if stamp is None:
                continue
            age = (latest - stamp).total_seconds()
            if 0 <= age <= HISTORICAL_CONTEXT_WINDOW_SECONDS:
                recent_samples.append({
                    "timestamp": row.get("timestamp"),
                    "cpu_percent": row.get("cpu_percent"),
                    "ram_percent": row.get("ram_percent"),
                })

    current = rows[-1]
    current_values = {}
    if is_fresh:
        current_values = {
            "cpu_percent": current.get("cpu_percent"),
            "ram_percent": current.get("ram_percent"),
            "ram_available_gb": current.get("ram_available_gb"),
            "disk_used_percent": current.get("disk_used_percent"),
            "disk_free_gb": current.get("disk_free_gb"),
        }

    result = analyze_device_context(
        hardware_facts,
        recent_samples,
        labelled_history=rows,
        current_values=current_values,
        context_window_seconds=HISTORICAL_CONTEXT_WINDOW_SECONDS,
        context_min_samples=4,
        context_min_coverage_ratio=0.5,
    )

    counts = {}
    for row in rows:
        context = row.get("load_context", "unknown")
        counts[context] = counts.get(context, 0) + 1

    result["source"] = {
        "samples": len(rows),
        "classified_samples": sum(
            count for context, count in counts.items()
            if context in ("low_load", "moderate_load", "high_load")
        ),
        "lookback_seconds": lookback_seconds,
        "latest_timestamp": latest_timestamp,
        "latest_age_seconds": (
            round(latest_age, 1) if latest_age is not None else None
        ),
        "history_status": "fresh" if is_fresh else "stale",
        "context_counts": counts,
    }
    return result
