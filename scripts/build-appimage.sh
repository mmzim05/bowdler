#!/usr/bin/env bash
set -euo pipefail

# Builds build/Bowdler-<version>-x86_64.AppImage (plus its .sha256) from
# the working tree: a bundled Python 3.12 with the app's dependencies and
# code. GTK, WebKitGTK and ffmpeg come from the host, as with install.sh.
# Needs uv, appimagetool (AUR: appimagetool-bin) and the host libraries
# that pygobject builds against. Set APPDIR_ONLY=1 to stop after
# assembling build/AppDir, which you can start with build/AppDir/AppRun.

cd "$(dirname "${BASH_SOURCE[0]}")/.."

readonly VERSION="$(sed -n 's/^__version__ = "\(.*\)"$/\1/p' src/bowdler/__init__.py)"
readonly BUILD_DIR="build"
readonly APP_DIR="$BUILD_DIR/AppDir"
readonly OUTPUT="Bowdler-$VERSION-x86_64.AppImage"

log() { printf '\033[1;34m[appimage]\033[0m %s\n' "$*"; }

bundle_python() {
  uv python install 3.12
  local python prefix
  python="$(uv python find --no-project --managed-python 3.12)"
  prefix="$(dirname "$(dirname "$(readlink -f "$python")")")"
  log "Bundling Python from $prefix"
  cp -a "$prefix" "$APP_DIR/usr/python"
  rm -f "$APP_DIR/usr/python/lib/python3.12/EXTERNALLY-MANAGED"
  rm -rf "$APP_DIR/usr/python/lib/python3.12/test" \
    "$APP_DIR/usr/python/lib/python3.12/idlelib"
}

bundle_dependencies() {
  log "Installing dependencies"
  local requirements="$BUILD_DIR/requirements.txt"
  uv export --frozen --no-dev --no-hashes --no-emit-project >"$requirements"
  uv pip install --python "$APP_DIR/usr/python/bin/python3" \
    --target "$APP_DIR/usr/lib/site-packages" -r "$requirements"
}

bundle_app() {
  log "Bundling the app"
  local share="$APP_DIR/usr/share/bowdler"
  mkdir -p "$share/rules" "$APP_DIR/usr/bin"
  tar --exclude=__pycache__ -cf - src scripts | tar -C "$share" -xf -
  cp rules/rules.example.yaml "$share/rules/"
  cp "$(command -v uv)" "$APP_DIR/usr/bin/uv"
  "$APP_DIR/usr/python/bin/python3" -m compileall -q \
    "$share/src" "$APP_DIR/usr/lib/site-packages"
}

write_metadata() {
  cp packaging/AppRun "$APP_DIR/AppRun"
  cp packaging/bowdler.svg "$APP_DIR/bowdler.svg"
  ln -sf bowdler.svg "$APP_DIR/.DirIcon"
  cat >"$APP_DIR/bowdler.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Bowdler
GenericName=Audiobook Word Filter
Comment=Cut, mute or beep chosen words in an audiobook
Exec=AppRun
Icon=bowdler
Terminal=false
Categories=AudioVideo;Audio;
Keywords=audiobook;audible;filter;clean;whisperx;
StartupWMClass=bowdler-gui
DESKTOP
}

pack() {
  if ! command -v appimagetool >/dev/null 2>&1; then
    echo "Error: appimagetool not found (AUR: appimagetool-bin)" >&2
    exit 1
  fi
  log "Packing $OUTPUT"
  ARCH=x86_64 appimagetool "$APP_DIR" "$BUILD_DIR/$OUTPUT"
  (cd "$BUILD_DIR" && sha256sum "$OUTPUT" >"$OUTPUT.sha256")
  log "Built $BUILD_DIR/$OUTPUT"
}

main() {
  rm -rf "$APP_DIR"
  mkdir -p "$APP_DIR/usr"
  bundle_python
  bundle_dependencies
  bundle_app
  write_metadata
  if [[ "${APPDIR_ONLY:-0}" == "1" ]]; then
    log "Assembled $APP_DIR"
    return
  fi
  pack
}

main "$@"
