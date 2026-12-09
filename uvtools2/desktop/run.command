#!/usr/bin/env bash
# Double-clickable macOS launcher (or run ./run.command in a terminal).
set -euo pipefail
cd "$(dirname "$0")"

# macOS's system Python ships an old Tk (8.5) that does not render child
# widgets correctly on recent macOS versions. Prefer a modern Python/Tk.
PYTHON=""
for candidate in /opt/homebrew/bin/python3.13 python3.13 python3.12 \
                 python3.11 /opt/homebrew/bin/python3.12 /opt/homebrew/bin/python3.11 python3; do
    if command -v "$candidate" >/dev/null 2>&1 && \
       "$candidate" -c 'import tkinter; raise SystemExit(0 if tkinter.TkVersion >= 8.6 else 1)' 2>/dev/null; then
        PYTHON="$candidate"
        break
    fi
done

if [[ -z "$PYTHON" ]]; then
    cat >&2 <<'EOF'
No Python with a usable Tk (>= 8.6) was found.
On macOS with Homebrew:
    brew install python-tk@3.13
Then run this launcher again.
EOF
    exit 1
fi

if [[ ! -d .venv ]] || ! .venv/bin/python -c 'import tkinter; raise SystemExit(0 if tkinter.TkVersion >= 8.6 else 1)' 2>/dev/null; then
    echo "Creating Python environment with $PYTHON..."
    rm -rf .venv
    "$PYTHON" -m venv .venv
    .venv/bin/pip install --upgrade pip >/dev/null
    .venv/bin/pip install -r requirements.txt
elif ! .venv/bin/python -c 'import serial, PIL' 2>/dev/null; then
    echo "Installing Python dependencies..."
    .venv/bin/pip install -r requirements.txt
fi

exec .venv/bin/python uvtools2.py
