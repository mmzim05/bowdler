#!/usr/bin/env bash
set -euo pipefail

# Installs bowdler for the current user, like mkvauto and Ommata:
# the app in ~/.local/share/bowdler (it updates itself from GitHub
# releases), launchers in ~/.local/bin and a desktop entry. Run it again
# to reinstall; your rules file is kept. Set SKIP_WHISPERX=1 to skip the
# large WhisperX/torch install.

readonly SOURCE_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
readonly APP_DIR="${BOWDLER_HOME:-$HOME/.local/share/bowdler}"
readonly BIN_DIR="$HOME/.local/bin"
readonly APPLICATIONS_DIR="$HOME/.local/share/applications"
readonly ICON_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
readonly PAYLOAD=(src scripts pyproject.toml uv.lock README.md)

log() { printf '\033[1;34m[install]\033[0m %s\n' "$*"; }

install_packages() {
  local wanted=(uv ffmpeg github-cli webkit2gtk-4.1 gtk3 cairo
    gobject-introspection pkgconf gcc)
  local missing=() package
  for package in "${wanted[@]}"; do
    pacman -Q "$package" >/dev/null 2>&1 || missing+=("$package")
  done
  if ((${#missing[@]})); then
    log "Installing packages: ${missing[*]} (sudo required)"
    sudo pacman -S --needed --noconfirm "${missing[@]}"
  fi
}

copy_app() {
  mkdir -p "$APP_DIR/rules"
  if [[ "$SOURCE_DIR" == "$APP_DIR" ]]; then
    return
  fi
  log "Copying the app to $APP_DIR"
  rm -rf "$APP_DIR/src" "$APP_DIR/scripts"
  tar -C "$SOURCE_DIR" --exclude=__pycache__ -cf - "${PAYLOAD[@]}" |
    tar -C "$APP_DIR" -xf -
  cp "$SOURCE_DIR/rules/rules.example.yaml" "$APP_DIR/rules/"
  # The word list is yours: seed it once, never overwrite it.
  if [[ -f "$SOURCE_DIR/rules/blasphemy-filter.yaml" &&
    ! -f "$APP_DIR/rules/blasphemy-filter.yaml" ]]; then
    cp "$SOURCE_DIR/rules/blasphemy-filter.yaml" "$APP_DIR/rules/"
  fi
}

sync_environments() {
  log "Syncing the app environment"
  (cd "$APP_DIR" && uv sync --frozen --no-dev)
  if [[ "${SKIP_WHISPERX:-0}" == "1" ]]; then
    return
  fi
  if [[ ! -x "$APP_DIR/whisperx-env/bin/python" ]]; then
    log "Creating the WhisperX environment (several GB, one time)"
    uv python install 3.12
    uv venv --python 3.12 "$APP_DIR/whisperx-env"
    uv pip install --python "$APP_DIR/whisperx-env/bin/python" whisperx
  fi
}

install_launchers() {
  mkdir -p "$BIN_DIR"
  ln -sf "$APP_DIR/.venv/bin/bowdler-gui" "$BIN_DIR/bowdler-gui"
  ln -sf "$APP_DIR/.venv/bin/bowdler" "$BIN_DIR/bowdler"
}

install_desktop_entry() {
  mkdir -p "$APPLICATIONS_DIR" "$ICON_DIR"
  cp "$SOURCE_DIR/packaging/bowdler.svg" "$ICON_DIR/"
  cat >"$APPLICATIONS_DIR/bowdler.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=bowdler
GenericName=Audiobook Word Filter
Comment=Cut, mute or beep chosen words in an audiobook
Exec=$BIN_DIR/bowdler-gui
Icon=bowdler
Terminal=false
Categories=AudioVideo;Audio;
Keywords=audiobook;audible;filter;clean;whisperx;
StartupWMClass=bowdler-gui
DESKTOP
  update-desktop-database "$APPLICATIONS_DIR" 2>/dev/null || true
}

main() {
  if command -v pacman >/dev/null 2>&1; then
    install_packages
  fi
  copy_app
  sync_environments
  install_launchers
  install_desktop_entry
  log "Installed. Start bowdler from the app launcher."
  if ! gh auth status >/dev/null 2>&1; then
    log "Run 'gh auth login' so the in-app updater can reach GitHub."
  fi
}

main "$@"
