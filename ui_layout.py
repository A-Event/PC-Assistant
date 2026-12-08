"""Small, testable layout helpers for the desktop interface."""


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

    if width != width or width in (float("inf"), float("-inf")):
        return lower
    if padding < 0 or lower < 1 or upper < lower:
        return lower

    available = int(width - padding)
    return max(lower, min(upper, available))
