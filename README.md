# PC Assistant

PC Assistant is a Windows desktop helper for live system monitoring, explainable
diagnostics, long-term history analysis, and device-specific context.

## Main stages

- **Stage 1 — live diagnostics:** monitors CPU, RAM, the system drive, and selected
  processes; combines related signals, explains their evidence, and suggests
  non-destructive checks. A gap longer than two seconds in the high-frequency
  metrics loop resets time-series continuity rather than treating a pause as
  sustained load. Diagnostic severity is independent of explanation style.
- **Stage 2 — long-term history:** analyzes saved system and selected-process
  observations over rolling 1-hour, 24-hour, and 7-day windows. It reports trends
  and recurring patterns without treating missing process observations as zero.
- **Stage 3 — individual device context:** learns separate resource-load baselines
  for low, moderate, and high load. It describes differences from the device's
  history but does not diagnose hardware faults or change Stage 1 warnings.
- **Stage 4 — contextual recommendations:** ranks non-destructive, user-controlled next steps using active Stage 1 findings, fresh process observations, Stage 2 recurring patterns, and Stage 3 personal context. It never executes actions or changes diagnostic severity.
- **Stage 5 — interface and usability polish:** improves responsive layout, readability, navigation, and interaction without changing diagnostic behavior.

## Design boundaries

- T.H.I.N.K. means True, Helpful, Informative, Neutral, and Kind.
- The diagnostic profile controls diagnostic thresholds and default wording;
  users can change explanation style without changing those thresholds.
- Stage 2 and Stage 3 are descriptive analytics, not independent diagnostic engines.
- Stage 4 recommends possible next steps but does not create or escalate diagnoses, suppress warnings, or execute system actions.
- CPU/RAM load categories do not identify activities such as gaming or browsing.
- The current release uses deterministic rules and statistics; it does not include
  a built-in generative AI model or a trained machine-learning model.

## Requirements

- Windows 10 or Windows 11
- Python 3.11 or newer
- Tkinter (included with the standard Windows Python installer)
- The dependencies listed in `requirements.txt`

## Run from source

Clone the repository into a folder named `pc_assistant`, then open a terminal in the folder that contains that directory:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r .\pc_assistant\requirements.txt
python -m pc_assistant
```

If PowerShell blocks activation, run the virtual environment's interpreter directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r .\pc_assistant\requirements.txt
.\.venv\Scripts\python.exe -m pc_assistant
```

## User data

Settings and monitoring history are stored in the current user's application-data directory, not beside the executable:

- Windows: `%LOCALAPPDATA%\PC Assistant\`
- Other platforms: `~/.local/share/pc-assistant/` (or `$XDG_DATA_HOME/pc-assistant/`)

On first launch, the app attempts to copy an existing project-local `pc_assistant.db` into the user-data directory so that older history is preserved.

## Build a Windows executable

Install the optional build dependency:

```powershell
python -m pip install pyinstaller
```

From the folder containing `pc_assistant`, build with:

```powershell
python -m PyInstaller --noconfirm ".\pc_assistant\PC Assistant.spec"
```

The executable is written to `dist\PC Assistant.exe`.

## Interface scrolling

The monitoring window uses a clipped Frame viewport with a separately managed
vertical scrollbar. The content frame remains in its normal Tk geometry; scroll
input updates its viewport offset, while resize events recalculate the content
width and scroll bounds. This rendering path is retained from the earlier
Beta75 build after Canvas-based scrolling reproduced repaint artifacts on the
target Windows system. Automated tests cover rapid scrollbar-thumb movement,
direction changes, repeated wheel input, and viewport resizing.

## Automated checks

The GitHub Actions workflow runs the unittest suite, scenario tests, Python compile checks, package-import smoke checks, and a Windows PyInstaller build.

### Dynamic panel sizing fix

The monitoring content frame is explicitly resized to its latest requested height
when nested panels change geometry. Configure events are observed throughout the
content widget tree, so longer diagnostic and recommendation text cannot leave
packed sections compressed inside the frame's previous height. This also keeps
the scrollbar range synchronized with dynamically growing and shrinking panels.

### Rapid scrollbar drag handling

Scrollbar thumb movement is coalesced to the latest requested offset and applied
at a frame-friendly interval. Programmatic thumb synchronization is suspended
while dragging and restored on release. Pending wheel movement is committed
before translating a thumb fraction, keeping wheel and drag input consistent.


### Responsive layout and scroll-height synchronization

Scroll-height measurement is debounced briefly after geometry changes. Responsive
text reflow restarts that measurement so the final wrapped text height is used,
and pending Tk geometry calculations are flushed before the placed content frame
is resized. Regression tests cover the resize/reflow event order, including a
reflow that occurs after a scroll refresh was initially scheduled.


## Stage 5 progress

The first Stage 5 improvement makes long diagnostic explanations, historical summaries,
individual-device context, and recommendations adapt their text width to the actual
monitoring window. Resizing the window now recalculates those text widths, while the
existing clipped-frame scrolling implementation remains unchanged. The pure layout
calculation has dedicated unit tests.

The former Stage 4 scenario lab was a development-only verification tool. It has been
removed from the application and repository after the Stage 4 behavior was checked.

### Quick section navigation

The monitoring screen includes compact navigation shortcuts for system status,
diagnostics, recommendations, process lists, and event history. Selecting a shortcut
scrolls the existing clipped viewport to that section and first applies any queued
wheel or scrollbar movement, so navigation does not jump from a stale scroll position.
The offset calculation is isolated and covered by unit tests.

The footer also shows whether monitoring is currently active or paused. This status
changes together with the Stop/Resume controls, while the last collected values remain
visible during a pause.

### Visual hierarchy

The live CPU and RAM readings now use stronger typography, with a dedicated
resource heading and clearer spacing around their progress bars. Disk and
available-memory details sit in a compact secondary information panel. The
diagnostics and recommendation panels receive subtle borders so the primary
decision-making areas are easier to distinguish from historical and device
context. These are presentation-only changes: diagnostic rules, thresholds,
confidence, and recommendation selection are unchanged.

The memory and system-drive details use the same bordered information-card
style as the history and device-context panels, with a clear section heading.
The card shows a useful initial message before its first live refresh.

The diagnostics panel also displays a compact live status indicator for critical
findings, warnings, healthy results, and periods when more measurements are
needed. Its wording and color reflect the existing diagnostic result only; they
do not modify severity, confidence, or the underlying rules.

### Process-list empty states

The CPU and RAM process panels distinguish the initial wait for the first process
snapshot from a stale snapshot and from a successfully refreshed empty result.
Malformed or non-finite measurements are skipped rather than displayed as
misleading values. The formatter is isolated and covered by unit tests.

The process section labels each ranking as a top-10 list and notes its
approximately one-second refresh cadence, making the displayed snapshot easier
to interpret.

### Stage 5 final verification

Automated verification on Windows includes the complete unittest suite, Python
compile checks, package-import checks, trend and diagnostic scenarios, and a
PyInstaller executable build. The monitoring interface also has focused tests
for clipped scrolling, rapid scrollbar-thumb dragging, direction changes,
window resizing, and Stop/Resume behavior.

The remaining release check is visual and is best performed once on a real
Windows desktop:

1. Open the app and choose any profile; confirm CPU, RAM, disk, and process
   information appear.
2. Resize the window narrower and wider; confirm long explanations reflow and
   no panels overlap.
3. Scroll normally, drag the scrollbar thumb quickly in both directions, and
   use the section-navigation buttons while monitoring is active.
4. Stop monitoring, then resize the window narrower and wider and repeat
   scrolling; confirm text reflows and panels do not overlap while paused.
5. Confirm the Resume button appears, resume monitoring, and verify updates
   continue. Also close the application while paused and confirm it exits cleanly.
6. Check the diagnostics, history, device-context, and recommendations panels
   remain readable while their contents update.

No diagnostic thresholds or recommendation rules are changed by Stage 5.

## Future product roadmap

Stages 1–5 establish the current product foundation. The following stages are
planned improvements; they are not claims about features already included in
the current release. Each stage should preserve the existing design boundaries:
diagnostics remain explainable, recommendations remain user-controlled, and
the application does not make system changes automatically.

### Stage 6 — Extended hardware telemetry

Add optional, capability-detected hardware measurements where the device and
Windows expose reliable data:

- GPU utilization and video-memory usage.
- CPU/GPU temperatures and clock frequencies.
- Thermal or power-throttling indicators, only when a reliable source exists.

Use modular sensor providers so unsupported hardware does not block the rest of
the application. Distinguish unsupported, unavailable, permission-denied, and
temporarily failed readings. Never replace missing readings with zero, invent
sensor values, install drivers, or change system configuration automatically.

**Completion criteria:** supported and unsupported hardware paths are tested;
invalid and stale sensor values are rejected; the interface explains data
availability; the existing monitoring and diagnostic tests remain green.

### Stage 7 — Process intelligence

Go beyond showing which processes currently use the most CPU or RAM. Explain
resource impact using fresh measurements and available history:

- Highlight meaningful increases and recurring resource usage.
- Compare a process with its own recent behavior where enough observations exist.
- Explain whether the impact is CPU load, memory use, or a longer-running trend.
- Link process observations to relevant system findings without treating
  correlation as proof of cause.

Do not infer what the user is doing from process names, and do not terminate,
pause, or modify processes automatically.

**Completion criteria:** explanations include their evidence and time window;
insufficient data is stated clearly; missing observations are never treated as
zero; tests cover new, short-lived, and repeatedly observed processes.

### Stage 8 — Reliability and user data controls

Make long-running use safer and more predictable:

- Add database integrity checks, safe schema migrations, and recovery behavior.
- Provide local backup and restore for monitoring history and settings.
- Add configurable history retention and a clear way to delete stored history.
- Rotate diagnostic logs and avoid recording unnecessary sensitive process data.
- Make background work cancel safely when monitoring stops or the window closes.

**Completion criteria:** migration, backup, restore, corruption, retention, and
shutdown scenarios are tested; a failed background task cannot freeze the
interface or silently damage stored history.

### Stage 9 — Exportable diagnostic reports

Let users create a report they can inspect or share when asking for technical
help. Start with a readable local HTML report and a plain-text alternative.
Include the device summary, relevant measurements, active findings, selected
history trends, recommendations, and explicit notes about unavailable sensors.

Before saving, show a preview and allow users to remove or mask process names,
usernames, file paths, and other potentially identifying details. Reports must
be created locally; the application must not upload them automatically.

**Completion criteria:** exported reports are readable without PC Assistant,
show timestamps and measurement context, clearly separate facts from
recommendations, and pass tests for redaction and missing data.

### Stage 10 — Onboarding, accessibility, and release quality

Make the product easier to understand for first-time and returning users:

- Add a short first-launch explanation of profiles, diagnostics, and recommendations.
- Clarify technical terms with optional plain-language explanations.
- Improve keyboard navigation, focus visibility, text scaling, and contrast.
- Make settings and error messages discoverable and understandable.
- Strengthen packaging, upgrade notes, and release smoke tests on supported
  Windows versions.

**Completion criteria:** a new user can understand the main screen without
reading developer documentation; key tasks are keyboard-accessible; release
checks cover installation, launch, monitoring, pause/resume, data persistence,
and clean shutdown.

### Roadmap priorities

The intended order is Stage 6 through Stage 10. Hardware telemetry and process
intelligence should be implemented conservatively and only where measurements
are trustworthy. Reliability and privacy controls should be in place before
report sharing is expanded. Visual polish should follow functional verification,
not replace it.

## Latest Stage 5 verification

See [Stage 5 release notes](RELEASE_NOTES_STAGE5.md) for the latest manual verification status, included interface fixes, automated checks, and release scope.
