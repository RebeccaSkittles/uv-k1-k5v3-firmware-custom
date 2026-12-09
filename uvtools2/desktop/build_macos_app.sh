#!/usr/bin/env bash
# Build a double-clickable UVTools2.app with PyInstaller (macOS).
set -euo pipefail
cd "$(dirname "$0")"

if [[ ! -x .venv/bin/python ]]; then
    echo "Run ./run.command once first (it creates the environment)." >&2
    exit 1
fi

.venv/bin/pip install --quiet pyinstaller
rm -rf build dist UVTools2.spec
.venv/bin/pyinstaller \
    --noconfirm --clean --windowed \
    --name UVTools2 \
    --add-data "locales:locales" \
    uvtools2.py

echo
echo "Built: $(pwd)/dist/UVTools2.app"
