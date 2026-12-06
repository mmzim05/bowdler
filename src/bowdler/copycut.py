"""Cut-only runs without re-encoding: copy the source's AAC packets and
splice the kept spans together.

Every AAC packet is independently decodable, so a cut only has to land
on a packet boundary. `snap_ranges` widens each cut outward to that grid
(a packet is 1024 samples, about 46 ms at 22.05 kHz), so no part of a
filtered word is left behind. The kept audio is then stream-copied
through ffmpeg's concat demuxer, which leaves it bit-for-bit identical
to the source; only the packets right at each splice decode differently.

Anything that needs new audio (mute, beep, replace) still re-encodes.
"""

from __future__ import annotations

import json
import math
import subprocess
from dataclasses import dataclass, replace
from pathlib import Path

from .ranges import Range, merge_ranges

# The concat demuxer parses times to microseconds, so inpoints/outpoints
# sit this far inside the packet they name to survive the rounding.
_EDGE_SECONDS = 1e-5
_PACKETS_TO_READ = 3


@dataclass(frozen=True)
class Grid:
    """Where packet boundaries fall, in stream time-base ticks."""

    start: int
    """Timestamp of the first packet."""
    frame: int
    """Ticks per packet."""
    rate: int
    """Ticks per second."""

    def seconds(self, index: int) -> float:
        return (self.start + index * self.frame) / self.rate

    def floor(self, seconds: float) -> float:
        return self.seconds(math.floor((seconds * self.rate - self.start) / self.frame))

    def ceil(self, seconds: float) -> float:
        return self.seconds(math.ceil((seconds * self.rate - self.start) / self.frame))


def parse_grid(probe_json: dict) -> Grid | None:
    """The packet grid of the first audio stream, or None when its
    packets can't be copied and spliced on a fixed grid (not AAC, or not
    evenly spaced)."""
    streams = [s for s in probe_json.get("streams", []) if s.get("codec_type") == "audio"]
    if not streams or streams[0].get("codec_name") != "aac":
        return None
    stream = streams[0]
    try:
        numerator, denominator = (int(part) for part in stream["time_base"].split("/"))
    except (KeyError, ValueError):
        return None
    if numerator != 1:
        return None
    packets = [p for p in probe_json.get("packets", []) if p.get("stream_index", stream["index"]) == stream["index"]]
    if len(packets) < 2:
        return None
    pts = [int(p["pts"]) for p in packets]
    frame = pts[1] - pts[0]
    if frame <= 0 or any(b - a != frame for a, b in zip(pts, pts[1:])):
        return None
    if any(int(p.get("duration", frame)) != frame for p in packets[:-1]):
        return None
    return Grid(start=pts[0], frame=frame, rate=denominator)


def probe_grid(audio: str | Path) -> Grid | None:
    command = [
        "ffprobe", "-v", "error",
        "-select_streams", "a:0",
        "-show_entries", "stream=index,codec_type,codec_name,time_base",
        "-show_packets",
        "-read_intervals", f"%+#{_PACKETS_TO_READ}",
        "-print_format", "json",
        str(audio),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=False)
    if result.returncode != 0:
        return None
    return parse_grid(json.loads(result.stdout))


def snap_ranges(ranges: list[Range], grid: Grid, duration: float) -> list[Range]:
    """Widen each range outward to the packet grid; merge any that now touch."""
    snapped = [
        replace(r, start=max(0.0, grid.floor(r.start)), end=min(duration, grid.ceil(r.end)))
        for r in ranges
    ]
    return merge_ranges(snapped)


def keep_spans(ranges: list[Range], duration: float) -> list[tuple[float, float]]:
    """The spans between the cuts."""
    spans = []
    cursor = 0.0
    for r in sorted(ranges, key=lambda r: r.start):
        if r.start > cursor:
            spans.append((cursor, r.start))
        cursor = max(cursor, r.end)
    if cursor < duration:
        spans.append((cursor, duration))
    return spans


def _quote(path: str | Path) -> str:
    return "'" + str(path).replace("'", "'\\''") + "'"


def build_concat_script(audio: str | Path, spans: list[tuple[float, float]], duration: float) -> str:
    lines = []
    for start, end in spans:
        lines.append(f"file {_quote(audio)}")
        if start > 0.0:
            lines.append(f"inpoint {start + _EDGE_SECONDS:.6f}")
        if end < duration:
            lines.append(f"outpoint {end - _EDGE_SECONDS:.6f}")
    return "\n".join(lines) + "\n"


def build_command(
    concat_script_path: str | Path,
    audio_path: str | Path,
    chapters_path: str | Path | None,
    output_path: str | Path,
    grid: Grid,
    format_flag: str | None,
) -> list[str]:
    """Copy the spans listed in the concat script into output_path.

    The source is a second input only so its tags carry over; its audio
    is not used. The packet timestamps are rewritten to the exact grid,
    because the concat demuxer rounds them to microseconds.
    """
    command = [
        "ffmpeg", "-y",
        "-f", "concat", "-safe", "0", "-i", str(concat_script_path),
        "-i", str(audio_path),
    ]
    if chapters_path is not None:
        command += ["-i", str(chapters_path)]
    command += ["-map", "0:a", "-map_metadata", "1"]
    command += ["-map_chapters", "2" if chapters_path is not None else "-1"]
    command += [
        "-c:a", "copy",
        "-bsf:a", f"setts=pts=N*{grid.frame}+{grid.start}:dts=N*{grid.frame}+{grid.start}:duration={grid.frame}",
    ]
    if format_flag:
        command += ["-f", format_flag]
    command += [str(output_path)]
    return command
