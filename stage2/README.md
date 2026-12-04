# Stage 2 — Long-term history analytics

This directory is an isolated development area for the second development
stage of PC Assistant. The existing application remains the source of truth
for collecting and storing snapshots. Stage 2 consumes those saved rows and
adds deeper time-based analysis without modifying the live monitor or GUI.

## Input contracts

The modules accept rows already returned by the current history layer:

- System snapshots: timestamp, cpu_percent, ram_percent,
  ram_available_gb, disk_percent, disk_free_gb.
- Process snapshots: timestamp, process_name, memory_mb, cpu_percent.

Timestamps may be ISO-8601 strings, timezone-aware or naive datetimes, or
Unix timestamps. Naive timestamps are treated as UTC.

## Implemented

long_term_analytics.py provides:

- Rolling analysis windows (1 hour, 24 hours, 7 days by default).
- Time-ordered samples, duplicate-timestamp handling, and invalid-value
  filtering.
- Coverage and maximum-gap checks, robust median-based trend comparisons,
  variability estimates, and conservative confidence labels.
- Separate CPU and memory history for an individual process.

process_summaries.py adds:

- Per-window process summaries and separate CPU and memory rankings.
- Median, 95th-percentile, peak, observation count, coverage, and trend data.
- Configurable high-usage thresholds and recurring-usage flags.
- Recurrence counted across independent time buckets, not just repeated
  samples inside one short burst.
- A common reference time across processes so stale process records do not
  shift the analysis window independently.
- A recorded-snapshot ratio for appearances in saved top-process rows.

system_patterns.py adds:

- Recurring system-pressure summaries for CPU, RAM, available RAM, and disk.
- Configurable greater-than-or-equal and less-than-or-equal thresholds.
- Recurrence requires enough samples, temporal coverage, at least three
  threshold crossings, and crossings in at least two independent time buckets.
- Separate metrics for high utilization and critically low free resources.
- Median, 95th-percentile, peak, coverage, and maximum-gap context.
- One shared reference timestamp across metrics and rolling windows.

A window reports insufficient_data or insufficient_coverage instead of
inventing a trend when the evidence is too sparse.

## Important limits

- This layer is descriptive analytics, not a diagnosis and not proof of a
  memory leak or a faulty component.
- Process history currently includes top-process observations only. A missing
  process row means "not recorded in this snapshot", not zero usage or proof
  that the process was absent.
- Process matching is currently by process name because the existing history
  schema does not persist a process ID or process start time. Different
  processes with the same name can therefore be combined.
- Default pressure thresholds are general starting points and should be
  configurable for the device and workload before user-facing diagnosis.
- The recorded-snapshot ratio is not a process uptime estimate.
- The modules are not connected to the UI or the main monitoring loop yet.

## Next steps

1. Validate the summaries against realistic saved-history fixtures and
   database migration scenarios.
2. Consider a backward-compatible history schema extension for PID and
   process start time to distinguish process instances.
3. Integrate read-only summaries into the existing analytics presentation.


## Process identity and saved-history adapter

The live process monitor now includes per-instance PID and process creation time
inside each grouped process snapshot. The existing aggregated process history
continues to be written unchanged for backward compatibility. A separate
process_instance_snapshots table stores per-instance observations.

The schema is created with CREATE TABLE IF NOT EXISTS, so an existing database
receives the new table without rewriting old rows. Older installations remain
readable through get_process_history.

process_summaries.py now separates rows by the pair (PID, process creation
time). Reused PIDs with a different process creation time are distinct
instances. Rows without both identity fields are grouped under a legacy
name-only identity and are not merged with identified instances.

history_integration.py provides analyze_saved_history(), a read-only adapter
that loads the saved database history, prefers per-instance process records,
falls back to legacy name-only process rows when no instance records exist,
and returns system-pattern plus process summaries. The adapter is ready for a
later UI integration; it does not change the main monitoring interface.
