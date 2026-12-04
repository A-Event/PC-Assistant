# Stage 2 — Long-term history analytics

This directory is an isolated development area for the second development
stage of PC Assistant. The existing application remains the source of truth
for collecting and storing snapshots. Stage 2 consumes those saved rows and
adds deeper time-based analysis without modifying the live monitor or GUI.

## Existing input contracts

The module accepts rows already returned by the current history layer:

- System snapshots: `timestamp`, `cpu_percent`, `ram_percent`,
  `ram_available_gb`, `disk_percent`, `disk_free_gb`.
- Process snapshots: `timestamp`, `process_name`, `memory_mb`,
  `cpu_percent`.

Timestamps may be ISO-8601 strings, timezone-aware or naive datetimes, or
Unix timestamps. Naive timestamps are treated as UTC.

## First implementation

`long_term_analytics.py` provides:

- Rolling analysis windows (1 hour, 24 hours, 7 days by default).
- Time-ordered samples, duplicate-timestamp handling, and invalid-value
  filtering.
- Coverage checks, so a handful of closely spaced samples cannot masquerade
  as a full-day or full-week trend.
- Robust comparison of the first and second halves of a window using medians.
- A variability estimate (median absolute deviation) and a conservative
  confidence label.
- Separate CPU and memory history for an individual process.

A window reports `insufficient_data` or `insufficient_coverage` instead of
inventing a trend when the evidence is too sparse.

## Important limits

- This layer is descriptive analytics, not a diagnosis and not proof of a
  memory leak or a faulty component.
- Process history currently includes top-process observations only. A missing
  process row is not interpreted as zero usage or proof that the process was
  absent.
- The module is not connected to the UI or the main monitoring loop yet.
  Integration will happen after the API and tests are stable.

## Next steps

1. Validate window aggregation against realistic saved-history fixtures.
2. Add process ranking and recurring-usage summaries across time windows.
3. Add tests for irregular sampling, long collection gaps, and database
   migration compatibility.
4. Integrate the read-only analysis into the existing analytics presentation.
