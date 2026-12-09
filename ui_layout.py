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
