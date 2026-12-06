"""pywebview desktop app entry point for bowdler."""

from __future__ import annotations

import os

# Must be set before WebKitGTK initializes (i.e. before webview.create_window()
# actually spins up its GTK backend). On NVIDIA + Wayland, WebKitGTK's DMA-BUF
# GPU compositing path can hit a driver/compositor explicit-sync bug —
# wp_linux_drm_syncobj_surface_v1 error 4, "Missing acquire timeline" — which
# kills the whole process with a Wayland protocol error. Disabling the
# DMA-BUF renderer falls back to a slower but stable rendering path.
os.environ.setdefault("WEBKIT_DISABLE_DMABUF_RENDERER", "1")

from pathlib import Path  # noqa: E402

import webview  # noqa: E402

from .api import Api  # noqa: E402

WEB_DIR = Path(__file__).resolve().parent / "web"
WINDOW_CLASS = "bowdler-gui"


def name_window_class() -> None:
    """Make the desktop entry's StartupWMClass match however we launch."""
    try:
        from gi.repository import GLib
    except ImportError:
        return
    GLib.set_prgname(WINDOW_CLASS)


def main() -> int:
    name_window_class()
    api = Api()
    window = webview.create_window(
        "bowdler",
        str(WEB_DIR / "index.html"),
        js_api=api,
        width=1100,
        height=780,
        min_size=(840, 580),
        background_color="#1e1e2e",
    )
    api.bind(window)
    webview.start(debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
