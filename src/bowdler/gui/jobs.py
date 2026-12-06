"""Run a subprocess in a background thread, invoking callbacks directly.

Unlike the old Tkinter GUI, pywebview's `window.evaluate_js` is safe to
call from any thread, so there's no need for a queue + main-loop polling
here — callbacks just fire from the reader thread.
"""

from __future__ import annotations

import os
import subprocess
import threading
from collections.abc import Callable


def stream_subprocess(
    command: list[str],
    on_line: Callable[[str], None],
    on_done: Callable[[int], None],
    *,
    cwd: str | None = None,
    env: dict | None = None,
) -> subprocess.Popen:
    """Starts `command`, returns its Popen immediately (for cancellation),
    and streams output to `on_line`/`on_done` from a background thread.

    Both \\r and \\n are treated as line separators, since our own CLI's
    progress bar uses \\r for in-place updates.
    """
    full_env = dict(os.environ)
    full_env["PYTHONUNBUFFERED"] = "1"
    if env:
        full_env.update(env)

    process = subprocess.Popen(
        command,
        cwd=cwd,
        env=full_env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        bufsize=1,
    )

    def _read() -> None:
        buffer = ""
        assert process.stdout is not None
        while True:
            char = process.stdout.read(1)
            if char == "" and process.poll() is not None:
                break
            if char in ("\r", "\n"):
                if buffer:
                    on_line(buffer)
                buffer = ""
            else:
                buffer += char
        if buffer:
            on_line(buffer)
        on_done(process.wait())

    threading.Thread(target=_read, daemon=True).start()
    return process
