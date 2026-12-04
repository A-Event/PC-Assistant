# Stage 3 — Individual device profile

Stage 3 develops a device-specific description of the machine and its usual
resource behavior. The intended result is to compare current measurements
with a sufficiently learned baseline for a similar load level.

The first implementation is deliberately isolated from the running
application. It is a pure analysis layer: it reads no files, writes no
database records, does not alter diagnostic thresholds, and does not change
warning severity.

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
  sample count, temporal span, and largest sampling gap.
- Does not treat unknown or unclassified observations as a valid context.
- Marks each metric as learning until the sample and coverage requirements
  are met.
- Compares current values against a robust per-context range and reports
  higher-than-usual, lower-than-usual, or within-usual-range observations.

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
- Existing history currently does not persist load-context labels. A later
  integration step must add explicit context history (with migration-safe
  storage) before the application can continuously learn context-specific
  baselines.
- The first version uses configurable minimum sample, time-span, and
  max-gap requirements. These require validation with real Windows history.

## Next development steps

1. Add migration-safe persistence for load-context observations without
   rewriting or discarding Stage 1/2 history.
2. Connect a conservative context tracker to the monitor's measured data and
   avoid rapid context switching.
3. Validate baselines against irregular sampling, missing metrics, stale
   history, and long periods without the computer running.
4. Add UI presentation showing personal deviations alongside, not instead of,
   existing diagnostic findings.
5. Investigate reliable optional GPU and storage metadata collection.
6. Re-run the Windows build and perform manual usability and performance
   checks on the target PC.
