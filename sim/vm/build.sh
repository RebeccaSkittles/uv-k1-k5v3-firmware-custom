#!/usr/bin/env bash
#
# Build a non-LTO firmware image for the VM.
#
#   ./sim/vm/build.sh            # Custom edition -> build/VM
#   ./sim/vm/build.sh fusion     # Fusion edition -> build/FusionVM
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$ROOT"

case "$(uname -m)" in
    arm64)  HOST=darwin-arm64 ;;
    x86_64) HOST=darwin-x86_64 ;;
    *)      HOST="" ;;
esac

CANDIDATE="${XRADIO_TOOLCHAIN_DIR:-$HOME/.local/xradio-toolchain}/arm-gnu-toolchain-13.3.rel1-${HOST}-arm-none-eabi/bin"
if [[ -n "$HOST" && -x "$CANDIDATE/arm-none-eabi-gcc" ]]; then
    export PATH="$CANDIDATE:$PATH"
elif ! command -v arm-none-eabi-gcc >/dev/null 2>&1; then
    echo "arm-none-eabi-gcc not found." >&2
    echo "Run ./sim/vm/install-toolchain.sh first, or put the ARM toolchain in PATH." >&2
    exit 1
fi

case "${1:-custom}" in
    custom) PRESET=VM;        BIN="build/VM/f4hwn.custom.bin" ;;
    fusion) PRESET=FusionVM;  BIN="build/FusionVM/f4hwn.fusion.bin" ;;
    *) echo "usage: $0 [custom|fusion]" >&2; exit 2 ;;
esac

cmake --preset "$PRESET"
cmake --build --preset "$PRESET" -j

echo
echo "Built: $BIN"
echo "Run:   ./sim/vm/run.sh $BIN"
