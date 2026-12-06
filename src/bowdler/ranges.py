"""Turn matches into padded, clamped, merged removal ranges."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .matcher import Match

# When ranges with different actions overlap and merge, the stronger one
# wins for the whole merged span (a cut can't be half-muted).
ACTION_PRIORITY = {"mute": 0, "beep": 1, "replace": 2, "cut": 3}


@dataclass(frozen=True)
class Range:
    start: float
    end: float
    sources: tuple[Match, ...]
    action: str = "cut"
    replace_with: Path | None = None


def pad_and_clamp(
    match: Match, padding: float, duration: float, action: str = "cut", replace_with: Path | None = None
) -> Range:
    start = max(0.0, match.start - padding)
    end = min(duration, match.end + padding)
    return Range(start=start, end=end, sources=(match,), action=action, replace_with=replace_with)


def merge_ranges(ranges: list[Range]) -> list[Range]:
    """Merge overlapping or touching ranges, in start order.

    Two ranges are merged when the next one starts at or before the
    current one ends — this covers both true overlap and padding-induced
    touching.
    """
    if not ranges:
        return []
    ordered = sorted(ranges, key=lambda r: r.start)
    merged = [ordered[0]]
    for r in ordered[1:]:
        last = merged[-1]
        if r.start <= last.end:
            winner = r if ACTION_PRIORITY[r.action] > ACTION_PRIORITY[last.action] else last
            merged[-1] = Range(
                start=last.start,
                end=max(last.end, r.end),
                sources=last.sources + r.sources,
                action=winner.action,
                replace_with=winner.replace_with,
            )
        else:
            merged.append(r)
    return merged
