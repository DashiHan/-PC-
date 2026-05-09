param(
    [string]$PythonPath = "C:\Users\han xiaoshi\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
)

$ErrorActionPreference = "Stop"

& $PythonPath -m PyInstaller `
    --noconfirm `
    --clean `
    --onefile `
    --windowed `
    --name VolcVoiceInput `
    --hidden-import pynput.keyboard._win32 `
    --hidden-import pynput.mouse._win32 `
    .\voice_input_app.py
