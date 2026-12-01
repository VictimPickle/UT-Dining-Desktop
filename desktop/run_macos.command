#!/bin/bash
set -euo pipefail

cd -- "$(dirname -- "$0")"

on_error() {
    local status=$?
    printf '\nStartup failed (exit %s). Check Python, internet access and the error above.\n' "$status"
    if [[ -t 0 ]]; then read -r -p "Press Return to close..." || true; fi
    exit "$status"
}
trap on_error ERR

if [[ "$(uname -s)" != Darwin ]]; then
    echo "This launcher is for macOS."
    exit 1
fi

PYTHON=""
for candidate in python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && "$candidate" -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,12)))' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [[ -z "$PYTHON" ]]; then
    echo "Install Python 3.11 or 3.12 from https://www.python.org/downloads/macos/ and run this file again."
    if [[ -t 0 ]]; then read -r -p "Press Return to close..." || true; fi
    exit 1
fi

if [[ ! -x .venv/bin/python ]]; then
    "$PYTHON" -m venv .venv
fi

if ! .venv/bin/python -c 'import sys; sys.exit(not ((3,11) <= sys.version_info[:2] <= (3,12)))'; then
    echo "The existing .venv uses an unsupported Python version. Rename it and try again."
    exit 1
fi

echo "Installing project dependencies..."
.venv/bin/python -m pip install -r requirements.txt
echo "Starting UT Dining Desktop..."
.venv/bin/python main.py
