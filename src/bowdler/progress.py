"""Run an ffmpeg command while rendering a live progress bar to the terminal."""

from __future__ import annotations

import re
import subprocess
import sys
import time

_TIME_RE = re.compile(r"time=(\d+):(\d+):(\d+\.\d+)")
_SPEED_RE = re.compile(r"speed=\s*([\d.]+)x")
_BAR_WIDTH = 30


def _parse_time(chunk: str) -> float | None:
    match = _TIME_RE.search(chunk)
    if not match:
        return None
    hours, minutes, seconds = match.groups()
    return int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def _parse_speed(chunk: str) -> float | None:
    match = _SPEED_RE.search(chunk)
    return float(match.group(1)) if match else None


def format_hms(seconds: float) -> str:
    seconds = max(0, int(seconds))
    hours, remainder = divmod(seconds, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def run_with_progress(command: list[str], *, label: str, total_duration: float) -> None:
    """Run an ffmpeg command, rendering a live bar based on its `time=` output.

    Falls back to a plain start/done line when there's nothing to show a
    bar against (`total_duration <= 0`, e.g. a pass over zero-length audio).
    """
    if total_duration <= 0:
        print(f"{label} ...", flush=True)
        subprocess.run(command, check=True)
        print(f"{label}: done")
        return

    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    assert process.stdout is not None

    start = time.monotonic()
    buffer = ""
    last_percent = -1.0
    try:
        while True:
            char = process.stdout.read(1)
            if char == "" and process.poll() is not None:
                break
            if char in ("\r", "\n"):
                current = _parse_time(buffer)
                if current is not None:
                    speed = _parse_speed(buffer)
                    percent = min(100.0, current / total_duration * 100)
                    if percent != last_percent:
                        elapsed = time.monotonic() - start
                        eta = (total_duration - current) / speed if speed else None
                        filled = int(_BAR_WIDTH * percent / 100)
                        bar = "#" * filled + "-" * (_BAR_WIDTH - filled)
                        eta_text = format_hms(eta) if eta is not None else "?"
                        sys.stdout.write(
                            f"\r{label}: [{bar}] {percent:5.1f}%  "
                            f"{format_hms(current)}/{format_hms(total_duration)}  "
                            f"elapsed {format_hms(elapsed)}  eta {eta_text}   "
                        )
                        sys.stdout.flush()
                        last_percent = percent
                buffer = ""
            else:
                buffer += char
    finally:
        return_code = process.wait()
        sys.stdout.write("\n")
        sys.stdout.flush()

    if return_code != 0:
        raise subprocess.CalledProcessError(return_code, command)
