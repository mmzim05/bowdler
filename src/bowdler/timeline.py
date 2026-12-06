"""Map times between the source audio and the filtered output.

Cuts shorten the timeline and replacement clips can lengthen or shorten
it, so every later step that talks about "the same moment" in both files
(chapter shifting, verifying the output against the source transcript)
goes through the `Edit` list built here.
"""

from __future__ import annotations

import bisect
import json
from dataclasses import dataclass
from pathlib import Path

from .ranges import Range


@dataclass(frozen=True)
class Edit:
    src_start: float
    src_end: float
    out_start: float
    out_end: float
    action: str
    replace_with: Path | None = None
    rule_names: tuple[str, ...] = ()
    text: str = ""


def build_edits(ranges: list[Range], clip_durations: dict[Path, float] | None = None) -> list[Edit]:
    """`ranges` must already be merged (non-overlapping)."""
    clip_durations = clip_durations or {}
    edits: list[Edit] = []
    shift = 0.0
    for r in sorted(ranges, key=lambda r: r.start):
        src_len = r.end - r.start
        if r.action == "cut":
            out_len = 0.0
        elif r.action == "replace":
            out_len = clip_durations[r.replace_with]
        else:
            out_len = src_len
        out_start = r.start + shift
        edits.append(
            Edit(
                src_start=r.start,
                src_end=r.end,
                out_start=out_start,
                out_end=out_start + out_len,
                action=r.action,
                replace_with=r.replace_with,
                rule_names=tuple(dict.fromkeys(m.rule_name for m in r.sources)),
                text=" ".join(m.matched_text for m in r.sources),
            )
        )
        shift += out_len - src_len
    return edits


def _map(edits: list[Edit], t: float, *, forward: bool) -> float:
    starts = [e.src_start if forward else e.out_start for e in edits]
    i = bisect.bisect_right(starts, t) - 1
    if i < 0:
        return t
    e = edits[i]
    from_start, from_end, to_start, to_end = (
        (e.src_start, e.src_end, e.out_start, e.out_end)
        if forward
        else (e.out_start, e.out_end, e.src_start, e.src_end)
    )
    if t < from_end:
        # Inside an edit: there's no exact counterpart, so clamp into it.
        return to_start + min(t - from_start, to_end - to_start)
    return t + (to_end - from_end)


def src_to_out(edits: list[Edit], t: float) -> float:
    return _map(edits, t, forward=True)


def out_to_src(edits: list[Edit], t: float) -> float:
    return _map(edits, t, forward=False)


def write_edits(edits: list[Edit], path: str | Path, **info: object) -> None:
    """Sidecar consumed by `verify`. `info` records what produced the output
    (audio/transcript/rules paths, mode override) so verify can redo it."""
    data = {
        **{k: (str(v) if isinstance(v, Path) else v) for k, v in info.items()},
        "edits": [
            {
                "src_start": e.src_start,
                "src_end": e.src_end,
                "out_start": e.out_start,
                "out_end": e.out_end,
                "action": e.action,
                "replace_with": str(e.replace_with) if e.replace_with else None,
                "rule_names": list(e.rule_names),
                "text": e.text,
            }
            for e in edits
        ],
    }
    Path(path).write_text(json.dumps(data, indent=1))


def read_edits(path: str | Path) -> tuple[list[Edit], dict]:
    data = json.loads(Path(path).read_text())
    edits = [
        Edit(
            src_start=e["src_start"],
            src_end=e["src_end"],
            out_start=e["out_start"],
            out_end=e["out_end"],
            action=e["action"],
            replace_with=Path(e["replace_with"]) if e.get("replace_with") else None,
            rule_names=tuple(e.get("rule_names") or ()),
            text=e.get("text", ""),
        )
        for e in data.pop("edits")
    ]
    return edits, data
