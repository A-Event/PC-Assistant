# Stage 4 — Contextual recommendations

Stage 4 turns existing diagnostic findings into a short, ranked list of useful,
user-controlled next steps. It is a recommendation layer, not another
diagnostic engine.

## First implementation

- Only active Stage 1 warning and critical findings trigger recommendations.
- Fresh process snapshots can add specific observations about current CPU and
  RAM contributors, including exploratory checks for a process during RAM
  growth. RAM process relevance uses a bounded threshold scaled to installed
  memory; observations do not claim that a process caused the trend.
- Stage 2 system and process history are freshness-checked independently.
  Only observations from the last ten minutes can be used as current context;
  older history remains available to the Stage 2 panel.
- System patterns from 1-hour, 24-hour, and 7-day windows may add context when
  their analysis has sufficient coverage and confidence.
- Stage 2 process recurrence from 1-hour, 24-hour, and 7-day windows is used
  only when historical process identity matches the current process by name,
  PID, and start time, with enough samples and recorded-snapshot coverage.
- Stage 3 personal-baseline comparisons add context only when the source
  explicitly marks history as fresh and the metric comparison has medium or
  high confidence.
- Ranking considers the original diagnostic level, priority, and confidence.
  Fresh context can improve ordering modestly, but cannot override severity.
- Each item explains what to do, why it is relevant, the possible outcome, and
  how to verify it. When available, the original diagnostic evidence is shown
  alongside the source level, priority, and confidence so users can understand
  both the basis of the advice and why recommendations are ordered.
- Catalog contract tests check that each supported issue has a complete,
  non-empty template and that templates do not contain direct system commands.
- Unknown findings receive a conservative generic recommendation.
- The UI displays a bounded list to avoid overwhelming users.

## Local feedback loop

- The live monitor provides optional per-recommendation controls to rate
  helpfulness and separately record the observed result: improved, unchanged,
  worsened, or not checked. Either answer can be changed later while the same
  recommendation remains visible.
- Feedback is written only after an explicit user action to the existing local
  SQLite database in the PC Assistant user-data directory.
- Feedback records contain recommendation identifiers and selected choices
  only. They do not store process names, system measurements, free-form text,
  or send telemetry.
- A single feedback token identifies one displayed recommendation instance, so
  changing an answer updates that record rather than creating duplicate votes.
- A compact 90-day summary shows the number of ratings and reported outcomes.
  Feedback summaries are descriptive only. User ratings and reported outcomes
  do not change diagnostic severity, confidence, recommendation ranking, or
  establish that an action caused a system change.
- Stored feedback is bounded to the most recent 2,000 records. Summary
  aggregation excludes future-dated records, and feedback tokens are validated
  as UUIDs before they can update an existing entry.

## Safety and trust boundaries

- No process is terminated, no setting is changed, and no cleanup is performed.
- Process observations are contributions among recorded processes, not proof
  of a sole cause or faulty application.
- Stale process snapshots and stale Stage 3 history are not used for specific
  process or personal-baseline advice.
- Stage 2/3 data may add context but cannot create or escalate a diagnosis,
  change its severity, or suppress a Stage 1 warning.
- A recommendation is a possible next step, not a guarantee of improvement.
- This version uses deterministic rules and templates, not a generative AI model.

## Remaining work

1. Validate usefulness and clarity on real Windows sessions.
2. Connect additional historical process patterns only where coverage and
   confidence are sufficient.
3. Validate the local feedback loop and its interface on real Windows sessions.
4. Tune ranking without changing diagnostic severity or confidence.
