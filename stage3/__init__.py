"""Stage 3: device-aware profiling and baseline analytics."""

from pc_assistant.stage3.device_profile import (
    build_hardware_profile,
    format_hardware_profile,
)
from pc_assistant.stage3.load_context import classify_load_context
from pc_assistant.stage3.baselines import (
    DEFAULT_BASELINE_METRICS,
    build_context_baselines,
    compare_to_baseline,
)
from pc_assistant.stage3.analysis import analyze_device_context
from pc_assistant.stage3.context_tracker import LoadContextTracker
from pc_assistant.stage3.history_integration import analyze_saved_device_context

__all__ = [
    "DEFAULT_BASELINE_METRICS",
    "build_hardware_profile",
    "format_hardware_profile",
    "classify_load_context",
    "build_context_baselines",
    "compare_to_baseline",
    "analyze_device_context",
    "LoadContextTracker",
    "analyze_saved_device_context",
]
