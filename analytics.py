"""Small presentation helpers for saved system history."""
from pc_assistant.history import _calculate_trend


def summarize_system_history(rows):
    """Summarize already-fetched chronological snapshots."""
    rows = rows if isinstance(rows, (list, tuple)) else []

    def values(field):
        result = []
        for row in rows:
            if not isinstance(row, dict):
                continue
            value = row.get(field)
            try:
                result.append(float(value))
            except (TypeError, ValueError, OverflowError):
                continue
        return result

    return {
        "sample_count": len(rows),
        "cpu": _calculate_trend(values("cpu_percent")),
        "ram": _calculate_trend(values("ram_percent")),
        "disk": _calculate_trend(values("disk_percent")),
        "latest": rows[-1] if rows else None,
    }


def format_trend(label, trend, suffix="п.п."):
    if not isinstance(trend, dict) or trend.get("status") == "insufficient_data":
        return f"{label}: пока недостаточно истории"

    status = trend.get("status")
    change = trend.get("change", 0.0)
    if status == "rising":
        description = "растёт"
    elif status == "falling":
        description = "снижается"
    else:
        description = "стабильно"

    return f"{label}: {description} ({change:+.1f} {suffix})"
