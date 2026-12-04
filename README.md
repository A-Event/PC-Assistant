# PC Assistant

PC Assistant is a Windows desktop helper for live system monitoring and explainable diagnostics.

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

## Automated checks

The GitHub Actions workflow runs the unittest suite, scenario tests, Python compile checks, package-import smoke checks, and a Windows PyInstaller build.
