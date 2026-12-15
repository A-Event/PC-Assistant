# Stage 2 — Long-term history analytics

Stage 2 adds descriptive analysis of PC Assistant's saved system and process
history. It remains separate from the live diagnostic engine: long-term
patterns do not independently change diagnostic severity or claim a hardware
fault.

## Input data and time windows

The existing SQLite history remains the source of truth. Stage 2 reads it and
supports rolling windows of 1 hour, 24 hours, and 7 days by default.

Raw history is collected more frequently than long-term analysis needs.
history.get_stage2_history() first seeks only the requested lookback range
(default: seven days relative to the newest saved sample) using SQLite
expression indexes over UTC Unix timestamps. It then compacts the selected
rows into five-minute buckets by default. This avoids re-reading the entire
database on every one-minute dashboard refresh. The indexes work with
existing databases and require no column migration or historical data rewrite:

- System snapshots retain the worst observed CPU, RAM, disk utilization, and
  minimum available RAM / free disk space in each bucket.
- Process observations retain peak CPU and memory for each process instance
  in each bucket.
- Buckets use UTC timestamps so timezone offsets and daylight-saving changes
  do not split the same real-time interval.
- Old aggregated process rows are retained when no matching new per-instance
  row exists at that timestamp. Duplicate old rows for the same process and
  timestamp are excluded when a modern instance record is available.
- The read path does not modify or delete existing history.

## Implemented analytics

long_term_analytics.py:

- Rolling trend analysis for CPU, RAM, available RAM, and disk metrics.
- Sample coverage, maximum-gap checks, median-based comparisons, variability,
  and conservative confidence labels.
- Separate CPU and memory trend analysis for one process identity.

process_summaries.py:

- Per-window process summaries and separate CPU / memory rankings.
- Median, 95th percentile, peak, observation count, coverage, and trend data.
- Configurable high-usage thresholds and recurring-usage flags.
- Recurrence counted across independent time buckets, not only repeated
  samples inside one short burst.
- Process identity based on PID plus process creation time when available.
  This distinguishes two processes with the same name and detects PID reuse.
- Old name-only records remain separate from PID-identified process instances.

system_patterns.py:

- Recurring system-pressure summaries for CPU, RAM, available RAM, and disk.
- Configurable greater-than-or-equal and less-than-or-equal thresholds.
- Recurrence requires enough samples, temporal coverage, at least three
  threshold crossings, and crossings in at least two independent time buckets.
- Separate metrics for high utilization and critically low free resources.

history_integration.py reads compacted saved history and runs both long-term
analytics modules. presentation.py creates conservative Russian summaries for
the application interface. Repeated pattern records with the same metric ID are
deduplicated in each displayed time window; when statuses conflict, the
strongest available result is retained.

## Application interface

The main application has a separate "Долгосрочная аналитика" panel. It shows
repeated system-pressure patterns and process rankings for the 24-hour and
7-day windows.

Database reads and analysis run in a daemon worker thread. Only the Tkinter
main thread updates widgets. The panel refreshes once per minute, so expensive
long-term analysis does not run inside the regular high-frequency monitor loop.

## Safety and interpretation limits

- These are descriptive statistics, not diagnoses or proof of a memory leak,
  faulty component, or malicious process.
- Default pressure thresholds are general starting points and are not yet
  calibrated to an individual device or workload.
- The existing process collector records selected top processes only. A
  missing process row means "not recorded", not zero usage or proof that the
  process was absent.
- The recorded-snapshot ratio is not an uptime estimate.
- Old rows without PID and process creation time can only be grouped by name.
- If sampling coverage is insufficient, the result says so rather than
  presenting the system as healthy.

## Remaining work

1. Validate week-scale summaries against realistic data collected on a real
   Windows device, including sparse sampling and long interruptions.
2. Review the compacted process history and tune time-bucket / sample limits
   using actual collection behavior.
3. Manually verify the long-term panel on Windows after it has accumulated
   enough real history.
4. Tune thresholds and presentation using device-specific context without
   changing diagnostic severity based on explanation style.
