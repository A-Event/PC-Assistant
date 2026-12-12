"""Small, testable layout helpers for the desktop interface."""

import math


def calculate_wraplength(
    viewport_width,
    horizontal_padding=72,
    minimum=320,
    maximum=1000,
):
    """Choose a readable text width without exceeding the available viewport."""
    try:
        width = float(viewport_width)
        padding = float(horizontal_padding)
        lower = int(minimum)
        upper = int(maximum)
    except (TypeError, ValueError, OverflowError):
        return 320

    if not math.isfinite(width) or not math.isfinite(padding):
        return lower
    if padding < 0 or lower < 1 or upper < lower:
        return lower

    available = int(width - padding)
    return max(lower, min(upper, available))


def calculate_section_offset(section_top, top_padding=8):
    """Return a safe non-negative scroll offset for a section anchor."""
    try:
        top = float(section_top)
        padding = float(top_padding)
    except (TypeError, ValueError, OverflowError):
        return 0

    if not math.isfinite(top) or not math.isfinite(padding):
        return 0
    return max(0, int(top - max(0, padding)))


def format_process_snapshot(
    items,
    value_key,
    unit,
    last_update,
    now,
    max_age=2.5,
):
    """Format process data while distinguishing waiting, stale, and empty states."""
    try:
        updated_at = float(last_update)
        current_time = float(now)
        maximum_age = float(max_age)
    except (TypeError, ValueError, OverflowError):
        return "Не удалось определить актуальность списка процессов."

    if not all(math.isfinite(value) for value in (updated_at, current_time, maximum_age)):
        return "Не удалось определить актуальность списка процессов."
    if updated_at <= 0:
        return "Ожидание первого списка процессов..."
    if maximum_age < 0 or current_time - updated_at > maximum_age:
        return "Список процессов обновляется: предыдущие данные устарели."
    if not items:
        return "Нет процессов для отображения."

    rows = []
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("name") or "Неизвестный процесс")
        try:
            value = float(item.get(value_key))
        except (TypeError, ValueError, OverflowError):
            continue
        if not math.isfinite(value):
            continue
        rows.append(f"{name[:22]:22} {value:8.1f} {unit}")

    return "\n".join(rows) if rows else "Нет корректных данных о процессах."

