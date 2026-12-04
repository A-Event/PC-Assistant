"""Small composition layer for Stage 3's independent analytical building blocks."""

from pc_assistant.stage3.device_profile import build_hardware_profile
from pc_assistant.stage3.load_context import classify_load_context
from pc_assistant.stage3.baselines import (
    build_context_baselines,
    compare_to_baseline,
)


def analyze_device_context(
    hardware_facts,
    recent_samples,
    labelled_history=None,
    current_values=None,
    context_key="load_context",
    context_window_seconds=60,
    context_min_samples=5,
    context_min_coverage_ratio=0.5,
):
    """Build a device summary, classify present load, and compare baselines.

    Historical integration may use a wider window and fewer samples because
    persisted observations are intentionally less frequent than live samples.
    """
    hardware = build_hardware_profile(hardware_facts)
    load_context = classify_load_context(
        recent_samples,
        window_seconds=context_window_seconds,
        min_samples=context_min_samples,
        min_coverage_ratio=context_min_coverage_ratio,
    )
    baselines = build_context_baselines(
        labelled_history or [],
        context_key=context_key,
    )
    comparison = compare_to_baseline(
        current_values or {},
        baselines,
        load_context["context"],
    )
    return {
        "hardware": hardware,
        "load_context": load_context,
        "baselines": baselines,
        "comparison": comparison,
    }
