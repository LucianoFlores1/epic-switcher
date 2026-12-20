# Genera dist\EpicSwitcher.exe con el logo como icono.
# Uso: powershell -ExecutionPolicy Bypass -File build.ps1
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot

if (-not (Test-Path .venv)) { python -m venv .venv }
.\.venv\Scripts\python -m pip install -q pillow pyinstaller

.\.venv\Scripts\python tools\make_logo.py
.\.venv\Scripts\python -m PyInstaller --noconfirm --clean --onefile --windowed `
    --name EpicSwitcher `
    --icon assets\icon.ico `
    --add-data "assets\icon.ico;assets" `
    run.pyw

Write-Host "Listo: dist\EpicSwitcher.exe"
