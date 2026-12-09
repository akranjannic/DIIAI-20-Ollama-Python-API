#!/usr/bin/env bash
set -euo pipefail

printf '\n=== DIIAI-20 Ollama Python API setup ===\n'
if ! command -v python3 >/dev/null 2>&1; then
  echo "Python 3.10+ was not found. Install it, then run this script again." >&2
  exit 1
fi

python3 --version
if [[ ! -d .venv ]]; then
  python3 -m venv .venv
fi
. .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

if command -v ollama >/dev/null 2>&1; then
  echo "Pulling the default lightweight model llama3.2:1b..."
  ollama pull llama3.2:1b
else
  echo "Ollama is not installed. Install it from https://ollama.com/download, then run: ollama pull llama3.2:1b"
fi

echo "Setup complete. Start the API using: source .venv/bin/activate && uvicorn main:app --reload"
