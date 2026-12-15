"""Stage 2: isolated long-term history analytics."""

from pc_assistant.stage2.long_term_analytics import (
    DEFAULT_WINDOWS,
    analyze_metric_history,
    analyze_process_history,
    analyze_system_history,
)
from pc_assistant.stage2.process_summaries import summarize_process_history
from pc_assistant.stage2.system_patterns import summarize_system_history
from pc_assistant.stage2.history_integration import analyze_saved_history
from pc_assistant.stage2.presentation import format_long_term_summary

__all__ = [
    "DEFAULT_WINDOWS",
    "analyze_metric_history",
    "analyze_process_history",
    "analyze_system_history",
    "summarize_process_history",
    "summarize_system_history",
    "analyze_saved_history",
    "format_long_term_summary",
]
