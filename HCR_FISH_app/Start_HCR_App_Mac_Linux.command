#!/bin/sh
# Starts the HCR FISH app on a Mac or Linux computer (Start_HCR_App_Windows.bat does the same on Windows).
# Mac: double-click this file. Linux: run  sh Start_HCR_App_Mac_Linux.command  in a terminal.
# On a new computer it first installs Python and the libraries, for this user only, in one folder:
#   Mac:   ~/Library/Application Support/HCR_FISH_app_env
#   Linux: ~/.local/share/HCR_FISH_app_env
cd "$(dirname "$0")" || exit 1

stop() {
    echo
    echo "  $1"
    printf "  Press Enter to close this window. "
    read -r _
    exit 1
}

if [ "$(uname -s)" = "Darwin" ]; then
    ENVDIR="$HOME/Library/Application Support/HCR_FISH_app_env"
    OS=apple-darwin
else
    ENVDIR="${XDG_DATA_HOME:-$HOME/.local/share}/HCR_FISH_app_env"
    OS=unknown-linux-gnu
fi
PY="$ENVDIR/venv/bin/python"
IMPORTS="import numpy, scipy, skimage, pandas, matplotlib, PIL, tornado, nd2, dask, tifffile, imagecodecs, openpyxl"

# installed.txt is a copy of the library list. It is written only after a successful setup.
if [ ! -x "$PY" ] || ! cmp -s requirements.txt "$ENVDIR/installed.txt"; then
    echo
    echo "  First start on this computer: installing Python and the libraries."
    echo "  This needs the internet and can take several minutes. Please keep this window open."
    echo
    mkdir -p "$ENVDIR" || stop "The folder $ENVDIR cannot be made."
    rm -f "$ENVDIR/installed.txt"
    UV="$ENVDIR/uv"
    export UV_PYTHON_INSTALL_DIR="$ENVDIR/python" UV_CACHE_DIR="$ENVDIR/cache" UV_PYTHON_PREFERENCE=only-managed
    if [ ! -x "$UV" ]; then
        case "$(uname -m)" in
            arm64|aarch64) ARCH=aarch64 ;;
            x86_64|amd64)  ARCH=x86_64 ;;
            *) stop "This computer type ($(uname -m)) is not supported by the installer. Install the libraries in requirements.txt yourself, then run: python3 server.py" ;;
        esac
        URL="https://github.com/astral-sh/uv/releases/latest/download/uv-$ARCH-$OS.tar.gz"
        echo "  Step 1 of 3: downloading the installer (uv, from github.com/astral-sh)"
        if command -v curl >/dev/null 2>&1; then
            curl -fsSL "$URL" -o "$ENVDIR/uv.tar.gz"
        else
            wget -q "$URL" -O "$ENVDIR/uv.tar.gz"
        fi || stop "The download did not work. Check your internet connection and start this file again."
        tar -xzf "$ENVDIR/uv.tar.gz" -C "$ENVDIR" --strip-components=1 && rm -f "$ENVDIR/uv.tar.gz"
        [ -x "$UV" ] || stop "The installer could not be unpacked."
    fi
    echo "  Step 2 of 3: installing Python"
    "$UV" venv --clear --no-project --python 3.12 "$ENVDIR/venv" || stop "Python could not be installed. Start this file again."
    echo "  Step 3 of 3: installing the libraries"
    "$UV" pip install --python "$PY" -r requirements.txt || stop "The libraries could not be installed. Check your internet connection and start this file again."
    "$PY" -c "$IMPORTS" || stop "The libraries were installed but do not load. Show the text above to your IT support."
    cp requirements.txt "$ENVDIR/installed.txt"
    rm -rf "$ENVDIR/cache"
    echo
    echo "  Setup is finished. Next time the app starts right away."
fi

"$PY" server.py "$@" || stop "The app stopped because of a problem. See \"If something goes wrong\" in README.md."
