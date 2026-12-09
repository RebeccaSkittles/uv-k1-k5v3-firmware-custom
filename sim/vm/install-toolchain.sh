#!/usr/bin/env bash
#
# Install the ARM GNU toolchain used by the VM presets on macOS.
# Downloads the official ARM build to ~/.local/xradio-toolchain (or
# XRADIO_TOOLCHAIN_DIR) and prints the PATH line to use.
#
set -euo pipefail

VERSION=13.3.rel1

if [[ "$(uname -s)" != "Darwin" ]]; then
    echo "This helper is for macOS. On Linux use your distro's arm-none-eabi-gcc." >&2
    exit 1
fi

case "$(uname -m)" in
    arm64)  HOST=darwin-arm64 ;;
    x86_64) HOST=darwin-x86_64 ;;
    *)      echo "Unsupported Mac architecture: $(uname -m)" >&2; exit 1 ;;
esac

DEST="${XRADIO_TOOLCHAIN_DIR:-$HOME/.local/xradio-toolchain}"
NAME="arm-gnu-toolchain-${VERSION}-${HOST}-arm-none-eabi"
BIN="$DEST/$NAME/bin"
TARBALL="$DEST/$NAME.tar.xz"
URL="https://armkeil.blob.core.windows.net/developer/Files/downloads/gnu/${VERSION}/binrel/${NAME}.tar.xz"

if [[ -x "$BIN/arm-none-eabi-gcc" ]]; then
    echo "Toolchain already installed: $BIN"
else
    mkdir -p "$DEST"
    echo "Downloading $URL"
    curl -L --retry 20 --retry-delay 3 -C - -o "$TARBALL" "$URL"
    echo "Extracting..."
    tar -xf "$TARBALL" -C "$DEST"
    rm -f "$TARBALL"
fi

echo
echo "Add this to your shell (or the build script will find it automatically):"
echo "  export PATH=\"$BIN:\$PATH\""
