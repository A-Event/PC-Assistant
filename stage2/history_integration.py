"""Read-only entry point for running Stage 2 against saved application history."""

import math

from pc_assistant import history
from pc_assistant.stage2.process_summaries import summarize_process_history
from pc_assistant.stage2.system_patterns import summarize_system_history


DEFAULT_LOOKBACK_SECONDS = 7 * 24 * 60 * 60


def _lookback_for_windows(windows):
    """Return enough source history to cover the longest requested window."""
    if windows is None:
        return DEFAULT_LOOKBACK_SECONDS
    if not isinstance(windows, dict) or not windows:
        raise ValueError("windows must be a non-empty mapping")

    durations = []
    for value in windows.values():
        try:
            duration = float(value)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("window durations must be positive numbers")
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError("window durations must be positive numbers")
        durations.append(duration)

    return max(durations)


def analyze_saved_history(
    bucket_seconds=300,
    system_limit=5000,
    process_limit=100000,
    windows=None,
    system_thresholds=None,
    cpu_high_threshold=20.0,
    memory_high_threshold_mb=512.0,
    top_n=10,
):
    """Analyze compacted saved history without writing to the database.

    SQLite first seeks only the requested rolling history range through
    indexed UTC timestamp expressions, then reduces high-frequency snapshots
    to fixed time buckets. The default range is seven days; custom analysis
    windows automatically request enough history for the longest window.
    """
    history_data = history.get_stage2_history(
        bucket_seconds=bucket_seconds,
        system_limit=system_limit,
        process_limit=process_limit,
        lookback_seconds=_lookback_for_windows(windows),
    )
    system_rows = history_data["system_rows"]
    process_rows = history_data["process_rows"]
    source = history_data["source"]
    system_patterns = summarize_system_history(
        system_rows,
        windows=windows,
        thresholds=system_thresholds,
    )
    process_summaries = summarize_process_history(
        system_rows,
        process_rows,
        windows=windows,
        cpu_high_threshold=cpu_high_threshold,
        memory_high_threshold_mb=memory_high_threshold_mb,
        top_n=top_n,
    )

    return {
        "source": {
            "system_samples": len(system_rows),
            "process_samples": len(process_rows),
            "process_identity_mode": source["process_identity_mode"],
            "bucket_seconds": source["bucket_seconds"],
            "lookback_seconds": source.get(
                "lookback_seconds",
                _lookback_for_windows(windows),
            ),
            "reference_timestamp": system_patterns.get("reference_timestamp"),
        },
        "system_patterns": system_patterns,
        "process_summaries": process_summaries,
    }
