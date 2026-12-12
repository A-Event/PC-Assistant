# Stage 3 — Individual device profile

Stage 3 develops a device-specific description of the machine and its usual
resource behavior. The intended result is to compare current measurements
with a sufficiently learned baseline for a similar load level.

Stage 3 has a pure analysis core plus a separate application integration.
The analysis modules can be tested independently; the live monitor stores
new context-labelled observations in a dedicated SQLite table and reads them
back for personal-baseline analysis. This integration does not rewrite
Stage 1/2 history, alter diagnostic thresholds, or change warning severity.

## Implemented foundation

### device_profile.py

- Normalizes CPU, RAM, GPU, OS, and system-disk facts.
- Reports which hardware facts are actually available.
- Rejects impossible or non-finite numeric values rather than guessing.
- Keeps GPU model and video-memory fields optional until the system collector
  can obtain them reliably.
- Formats a compact Russian description for future UI use.

### load_context.py

- Classifies a recent measurement window as low, moderate, or high resource
  load, or unknown when the evidence is insufficient.
- Uses sustained median CPU and RAM values instead of one measurement.
- Reports sample count, time coverage, largest gap, and confidence.
- Does not infer activities such as gaming, browsing, or office work from
  resource counters alone.

### baselines.py

- Builds separate distributions for low, moderate, and high load contexts.
- Tracks median, P90, median absolute deviation (MAD), minimum, maximum,
  sample count, monitored-time span, wall-clock span, and session count.
- A gap above the configured maximum starts a new monitoring session and is
  excluded from monitored-time span. The application cannot determine whether
  such a gap means shutdown, a closed app, or interrupted monitoring.
- Does not treat unknown or unclassified observations as a valid context.
- Marks each metric as learning until sample and coverage requirements are met.
- Compares current values against a robust per-context range and reports
  higher-than-usual, lower-than-usual, or within-usual-range observations.

### context_tracker.py

- Requires repeated classification before changing the active context.
- Applies a minimum dwell time to avoid rapid switching.
- Emits unknown during a pending transition so measurements are not assigned
  to the previous context by mistake.
- Stops emitting a context after a long period without valid observations.

### history_integration.py

Reads context-labelled observations from the migration-safe Stage 3 history
table and builds learned baselines. Saved observations are spaced 15 seconds
apart, so the historical classifier uses a 75-second window and four samples.
A saved sample is treated as current only when it is no more than 45 seconds
old; stale history remains available for learning but is not presented as the
current load. The history query is bounded by lookback and row limits.

### presentation.py

Formats current load context, baseline learning progress, and personal
deviations for the application. It distinguishes missing data from a
not-yet-ready baseline and reminds users that these comparisons are not
diagnoses.

### analysis.py

Combines the hardware profile, recent load classification, context-labelled
history, and current measurements. If context-labelled history is not supplied,
the baseline remains in a learning state rather than inventing a comparison.

## Important boundaries

- Personal baselines are descriptive context, not a new diagnostic engine.
- They must not suppress or downgrade existing critical warnings.
- Current comparisons do not prove a component fault or explain the cause.
- CPU/RAM counters alone cannot identify the user's activity.
- GPU metrics are optional; no missing GPU facts are inferred.
- Stage 3 context observations are stored in a separate SQLite table. Existing
  Stage 1/2 tables and historical rows remain unchanged; old rows are not
  assigned retrospective context labels.
- The live monitor updates context tracking on each 5-second history pass.
  It persists a separate Stage 3 observation every 15 seconds; this keeps the
  14-day history window within the default 100,000-row read limit.
  Only confirmed low/moderate/high labels are used for personal baselines.
- The first version uses configurable minimum sample, time-span, and
  max-gap requirements. The default 14-day window at a 15-second persistence
  cadence contains about 80,640 observations, below the 100,000-row limit.
  These thresholds still require validation with real Windows history.

## Next development steps

1. Validate context transitions and baseline behavior against real sessions,
   including periods when the PC is shut down or the application is closed.
2. Investigate reliable optional GPU and storage metadata collection.
3. Tune context and baseline minimums from real collection behavior without
   weakening existing diagnostics.
4. Manually verify the new individual-baseline panel and measure its effect
   on startup, memory use, and UI responsiveness.
5. Re-run the Windows build and complete manual usability checks on the target PC.
