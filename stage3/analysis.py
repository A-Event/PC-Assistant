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
):
    """Build a device summary, classify present load, and compare baselines.

    labelled_history is optional because the existing application history
    does not yet persist workload-context labels. Until that integration is
    built, comparison results correctly remain in a learning state.
    """
    hardware = build_hardware_profile(hardware_facts)
    load_context = classify_load_context(recent_samples)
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
