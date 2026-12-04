"""Read-only entry point for running Stage 2 against saved application history."""

from pc_assistant import history
from pc_assistant.stage2.process_summaries import summarize_process_history
from pc_assistant.stage2.system_patterns import summarize_system_history


def analyze_saved_history(
    system_limit=5000,
    process_limit=20000,
    windows=None,
    system_thresholds=None,
    cpu_high_threshold=20.0,
    memory_high_threshold_mb=512.0,
    top_n=10,
):
    """Read existing history and return Stage 2 summaries without writing data.

    New per-instance rows are preferred. If none exist (for example, on an
    installation that has not yet collected data after the schema upgrade),
    the function falls back to the legacy name-aggregated process history.
    """
    system_rows = history.get_history(limit=system_limit)
    process_rows = history.get_process_instance_history(limit=process_limit)

    if process_rows:
        process_identity_mode = "pid_start_time"
    else:
        process_rows = history.get_process_history(limit=process_limit)
        process_identity_mode = (
            "legacy_name_only" if process_rows else "no_process_data"
        )

    return {
        "source": {
            "system_samples": len(system_rows),
            "process_samples": len(process_rows),
            "process_identity_mode": process_identity_mode,
        },
        "system_patterns": summarize_system_history(
            system_rows,
            windows=windows,
            thresholds=system_thresholds,
        ),
        "process_summaries": summarize_process_history(
            system_rows,
            process_rows,
            windows=windows,
            cpu_high_threshold=cpu_high_threshold,
            memory_high_threshold_mb=memory_high_threshold_mb,
            top_n=top_n,
        ),
    }
