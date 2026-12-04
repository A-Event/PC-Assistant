"""Read-only Stage 3 analysis against persisted context-labelled history."""

from datetime import datetime, timezone

from pc_assistant import history
from pc_assistant.stage3.analysis import analyze_device_context


DEFAULT_LOOKBACK_SECONDS = 14 * 24 * 60 * 60
DEFAULT_HISTORY_LIMIT = 100000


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
):
    """Build context-specific baselines and compare the latest saved sample."""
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
            "context_counts": {},
        }
        return result

    latest_timestamp = rows[-1].get("timestamp")
    latest = _parse_utc(latest_timestamp)
    recent_samples = []
    if latest is not None:
        for row in rows:
            stamp = _parse_utc(row.get("timestamp"))
            if stamp is None:
                continue
            age = (latest - stamp).total_seconds()
            if 0 <= age <= 60:
                recent_samples.append({
                    "timestamp": row.get("timestamp"),
                    "cpu_percent": row.get("cpu_percent"),
                    "ram_percent": row.get("ram_percent"),
                })

    current = rows[-1]
    result = analyze_device_context(
        hardware_facts,
        recent_samples,
        labelled_history=rows,
        current_values={
            "cpu_percent": current.get("cpu_percent"),
            "ram_percent": current.get("ram_percent"),
            "ram_available_gb": current.get("ram_available_gb"),
            "disk_used_percent": current.get("disk_used_percent"),
            "disk_free_gb": current.get("disk_free_gb"),
        },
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
        "context_counts": counts,
    }
    return result
