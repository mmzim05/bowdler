"""Pure text-parsing helpers for turning CLI/WhisperX output lines into
progress updates. No UI dependency, so testable without a display.
"""

from __future__ import annotations

import re

PERCENT_RE = re.compile(r"(\d+(?:\.\d+)?)\s*%")
WHISPERX_TIME_RANGE_RE = re.compile(r"\[\s*([\d.]+)\s*-->\s*([\d.]+)\s*\]")


def extract_percent(line: str) -> float | None:
    """Pull a percentage like '42.0%' out of a progress line, if present."""
    match = PERCENT_RE.search(line)
    return float(match.group(1)) if match else None


def extract_progress_label(line: str) -> str:
    """The step name from one of our own progress-bar lines, e.g.

    "Step 2/3: Filtering & encoding audio: [###---] 42.0% ..." -> "Step 2/3: Filtering & encoding audio"
    """
    return line.split("[", 1)[0].strip().rstrip(":")


def extract_whisperx_progress(line: str, total_duration: float) -> float | None:
    """Estimate percent-complete from a WhisperX 'Transcript: [start --> end] ...' line."""
    if total_duration <= 0:
        return None
    match = WHISPERX_TIME_RANGE_RE.search(line)
    if not match:
        return None
    end = float(match.group(2))
    return min(100.0, end / total_duration * 100)
