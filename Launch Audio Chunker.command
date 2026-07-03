#!/bin/bash
set -euo pipefail

PROJECT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$PROJECT_DIR"

PYTHON_BIN="${PYTHON_BIN:-python3}"
VENV_PYTHON="$PROJECT_DIR/.venv/bin/python"

if [ "${1:-}" = "--check" ]; then
    echo "Launcher OK"
    echo "Project: $PROJECT_DIR"
    exit 0
fi

echo "Starting Audio Chunker from:"
echo "  $PROJECT_DIR"
echo

if [ ! -x "$VENV_PYTHON" ]; then
    echo "Creating local Python environment..."
    "$PYTHON_BIN" -m venv "$PROJECT_DIR/.venv"
fi

echo "Installing/updating dependencies..."
"$VENV_PYTHON" -m pip install -r requirements.txt

echo
echo "Launching Audio Chunker..."
exec "$VENV_PYTHON" desktop_app.py
