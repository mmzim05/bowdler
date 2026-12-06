#!/usr/bin/env bash
# Launch the bowdler GUI, installing anything missing first.
# Every step is skipped when already satisfied, so this is cheap after the
# first run. Set SKIP_WHISPERX=1 to skip the (large) WhisperX/torch install
# if you only want to filter with existing transcripts.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

log() { printf '\033[1;34m[setup]\033[0m %s\n' "$*"; }

# --- 1. System packages (Arch/Omarchy) ---------------------------------------
if command -v pacman >/dev/null 2>&1; then
    wanted=(uv ffmpeg webkit2gtk-4.1 gtk3 cairo gobject-introspection pkgconf gcc)
    missing=()
    for pkg in "${wanted[@]}"; do
        pacman -Q "$pkg" >/dev/null 2>&1 || missing+=("$pkg")
    done
    if ((${#missing[@]})); then
        log "Installing system packages: ${missing[*]} (sudo required)"
        sudo pacman -S --needed --noconfirm "${missing[@]}"
    fi
else
    for cmd in uv ffmpeg; do
        command -v "$cmd" >/dev/null 2>&1 || {
            echo "Missing '$cmd'. Install it, plus WebKitGTK 4.1, GTK3, cairo and" >&2
            echo "GObject-introspection dev files (see README.md), then re-run." >&2
            exit 1
        }
    done
fi

# --- 2. App environment (.venv) ----------------------------------------------
log "Syncing app environment (.venv)"
uv sync --quiet

# --- 3. WhisperX environment (whisperx-env), transcription only --------------
if [[ "${SKIP_WHISPERX:-0}" != "1" && ! -x whisperx-env/bin/whisperx ]]; then
    log "Creating WhisperX environment (Python 3.12 + torch; several GB, one-time)"
    uv python install 3.12
    uv venv --python 3.12 whisperx-env
    uv pip install --python whisperx-env/bin/python whisperx
fi

# --- 4. Launch ---------------------------------------------------------------
exec uv run bowdler-gui "$@"
