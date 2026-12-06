"""Build the mute-mode ffmpeg filter graph and command."""

from __future__ import annotations

from pathlib import Path

from .ranges import Range


def build_filter_script(ranges: list[Range]) -> str:
    if not ranges:
        raise ValueError("build_filter_script called with no ranges")
    stages = ",".join(
        f"volume=enable='between(t,{r.start:.6f},{r.end:.6f})':volume=0"
        for r in sorted(ranges, key=lambda r: r.start)
    )
    return f"[0:a]{stages}[outa]"


def build_command(
    audio_path: str | Path,
    filter_script_path: str | Path | None,
    output_path: str | Path,
    codec: str,
    bitrate: str,
    format_flag: str | None,
) -> list[str]:
    command = ["ffmpeg", "-y", "-i", str(audio_path)]

    if filter_script_path is not None:
        command += ["-/filter_complex", str(filter_script_path)]
        audio_map = "[outa]"
    else:
        audio_map = "0:a"

    # No video/cover-art mapping here: see render.build_command for why. Cover
    # art is reattached separately in `remux.build_command`.
    command += ["-map", audio_map]
    command += ["-map_metadata", "0", "-map_chapters", "0"]
    command += ["-c:a", codec, "-b:a", bitrate]
    if format_flag:
        command += ["-f", format_flag]
    command += [str(output_path)]
    return command
