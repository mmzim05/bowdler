"""Build the ffmpeg filter graph and command for any mix of cut, mute,
beep, and replace edits.

The source is split into segments along the edited ranges and stitched
back together with `concat`: kept audio and muted audio are trimmed from
the source, beeps from a generated tone, and replacements from
extra `-i` inputs. A cut is simply a range that contributes no segment.

Mute-only runs don't go through here (see `mute.py`): they never change
the timeline, so a chain of volume filters over one continuous stream is
simpler and avoids splitting the book into hundreds of pieces.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .rules import Beep
from .timeline import Edit

BEEP_LEVEL = 0.125
"""Peak amplitude at volume 1.0: 1/8 full scale sits around speech level."""

# One period of each waveform as an ffmpeg expression in phase `p` (cycles,
# i.e. frequency * t), ranging -1..1. Kept comma-free so they can sit
# unescaped inside a filtergraph.
_WAVEFORM_EXPRS = {
    "sine": "sin(2*PI*{p})",
    "square": "sgn(sin(2*PI*{p}))",
    "triangle": "2/PI*asin(sin(2*PI*{p}))",
    "sawtooth": "2*({p}-floor(0.5+{p}))",
}


def beep_expression(beep: Beep) -> str:
    phase = f"({beep.frequency:g}*t)"
    return f"{BEEP_LEVEL * beep.volume:g}*" + _WAVEFORM_EXPRS[beep.waveform].format(p=phase)


@dataclass(frozen=True)
class Segment:
    kind: str
    """"source", "silence", "beep", or "clip"."""
    start: float = 0.0
    end: float = 0.0
    """Source-timeline span (for source/silence/beep)."""
    clip_input: int | None = None
    """ffmpeg input index of the replacement clip (for clip)."""


def clip_inputs(edits: list[Edit]) -> dict[Path, int]:
    """Replacement clip -> its ffmpeg input index (the source is input 0)."""
    clips = dict.fromkeys(e.replace_with for e in edits if e.action == "replace")
    return {clip: i + 1 for i, clip in enumerate(clips)}


def plan_segments(edits: list[Edit], duration: float) -> list[Segment]:
    inputs = clip_inputs(edits)
    segments: list[Segment] = []
    cursor = 0.0
    for e in sorted(edits, key=lambda e: e.src_start):
        if e.src_start > cursor:
            segments.append(Segment("source", cursor, e.src_start))
        if e.action == "mute":
            segments.append(Segment("silence", e.src_start, e.src_end))
        elif e.action == "beep":
            segments.append(Segment("beep", e.src_start, e.src_end))
        elif e.action == "replace":
            segments.append(Segment("clip", e.src_start, e.src_end, clip_input=inputs[e.replace_with]))
        cursor = max(cursor, e.src_end)
    if cursor < duration:
        segments.append(Segment("source", cursor, duration))
    # Drop degenerate trims (an edit touching the very start or end of the file).
    return [s for s in segments if s.kind == "clip" or s.end - s.start > 1e-6]


def _segment_filter(segment: Segment, sample_rate: int, beep: Beep) -> str:
    if segment.kind == "source":
        return f"[0:a]atrim=start={segment.start:.6f}:end={segment.end:.6f},asetpts=PTS-STARTPTS"
    if segment.kind == "silence":
        return f"[0:a]atrim=start={segment.start:.6f}:end={segment.end:.6f},asetpts=PTS-STARTPTS,volume=0"
    if segment.kind == "beep":
        duration = segment.end - segment.start
        return f"aevalsrc=exprs={beep_expression(beep)}:sample_rate={sample_rate}:duration={duration:.6f}"
    if segment.kind == "clip":
        return f"[{segment.clip_input}:a]asetpts=PTS-STARTPTS"
    raise ValueError(f"unknown segment kind: {segment.kind!r}")


def build_filter_script(
    segments: list[Segment], sample_rate: int = 44100, channel_layout: str = "stereo", beep: Beep = Beep()
) -> str:
    if not segments:
        raise ValueError("no audio remains after removing the matched ranges")

    # Generated tones and outside clips must match the source's format for
    # concat; only pay for the conversion when one of them is present.
    needs_format = any(s.kind in ("beep", "clip") for s in segments)
    suffix = (
        f",aformat=sample_fmts=fltp:sample_rates={sample_rate}:channel_layouts={channel_layout}"
        if needs_format
        else ""
    )

    if len(segments) == 1:
        return f"{_segment_filter(segments[0], sample_rate, beep)}{suffix}[outa]"

    lines = []
    labels = []
    for i, segment in enumerate(segments):
        label = f"a{i}"
        labels.append(label)
        lines.append(f"{_segment_filter(segment, sample_rate, beep)}{suffix}[{label}];")
    concat_inputs = "".join(f"[{label}]" for label in labels)
    lines.append(f"{concat_inputs}concat=n={len(labels)}:v=0:a=1[outa]")
    return "\n".join(lines)


def build_command(
    audio_path: str | Path,
    clip_paths: list[Path],
    filter_script_path: str | Path | None,
    chapters_path: str | Path | None,
    output_path: str | Path,
    codec: str,
    bitrate: str,
    format_flag: str | None,
) -> list[str]:
    """`clip_paths` must be in `clip_inputs` order (inputs 1..n)."""
    command = ["ffmpeg", "-y", "-i", str(audio_path)]
    for clip in clip_paths:
        command += ["-i", str(clip)]

    chapters_input_index: int | None = None
    if chapters_path is not None:
        command += ["-i", str(chapters_path)]
        chapters_input_index = 1 + len(clip_paths)

    if filter_script_path is not None:
        command += ["-/filter_complex", str(filter_script_path)]
        audio_map = "[outa]"
    else:
        audio_map = "0:a"

    # No video/cover-art mapping here: combining it with a large filter_complex
    # graph corrupts the mp4 muxer's duration tracking at scale (confirmed:
    # fine for a handful of segments, silently produces a near-empty file once
    # the graph has hundreds). Cover art is reattached in a separate pass by
    # `remux.build_command` after this audio-only encode finishes.
    command += ["-map", audio_map]
    command += ["-map_metadata", "0"]
    command += ["-map_chapters", str(chapters_input_index) if chapters_input_index is not None else "0"]
    command += ["-c:a", codec, "-b:a", bitrate]
    if format_flag:
        command += ["-f", format_flag]
    command += [str(output_path)]
    return command
