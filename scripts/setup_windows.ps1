$ErrorActionPreference = "Stop"

Write-Host "=== DIIAI-20 Ollama Python API setup ===" -ForegroundColor Cyan

if (-not (Get-Command python -ErrorAction SilentlyContinue)) {
    throw "Python was not found. Install Python 3.10+ from https://www.python.org/downloads/ and enable 'Add Python to PATH'."
}

python --version
if (-not (Test-Path ".venv")) {
    python -m venv .venv
}

& ".\.venv\Scripts\python.exe" -m pip install --upgrade pip
& ".\.venv\Scripts\python.exe" -m pip install -r requirements.txt

if (Get-Command ollama -ErrorAction SilentlyContinue) {
    Write-Host "Ollama is installed." -ForegroundColor Green
    Write-Host "Pulling the default lightweight model llama3.2:1b..." -ForegroundColor Cyan
    ollama pull llama3.2:1b
} else {
    Write-Warning "Ollama was not found. Install it from https://ollama.com/download/windows, reopen PowerShell, then run: ollama pull llama3.2:1b"
}

Write-Host ""
Write-Host "Setup complete. Start the API using .\run_windows.bat" -ForegroundColor Green
