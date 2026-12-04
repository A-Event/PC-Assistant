"""Stage 2: isolated long-term history analytics for PC Assistant."""

from pc_assistant.stage2.long_term_analytics import (
    DEFAULT_WINDOWS,
    analyze_metric_history,
    analyze_process_history,
    analyze_system_history,
)

__all__ = [
    "DEFAULT_WINDOWS",
    "analyze_metric_history",
    "analyze_process_history",
    "analyze_system_history",
]
