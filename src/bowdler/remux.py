"""Reattach cover art from the original source onto the already-filtered audio.

Kept as a separate, simple stream-copy pass rather than folded into the
cut/mute encode: combining cover-art mapping with a large filter_complex
graph in one ffmpeg invocation corrupts the mp4/ipod muxer's duration
tracking at scale (verified against a real 8+ hour audiobook with 406
removed ranges — fine for a handful of segments, but the muxer spams
"Application provided duration ... is invalid" for the video stream and
the encode terminates almost instantly with a near-empty output).

The cover art is extracted to a plain image file first, rather than
passing the full original source as ffmpeg's second input here: giving
ffmpeg two inputs that both carry a chapter list (the filtered audio
*and* the original, which has its own copy of the same chapters)
corrupts `-map_chapters 0` for the first several chapters — they come
out with a bogus tiny timebase and near-zero durations (verified: this
reproduces even though `-map_chapters 0` explicitly names the intended
source). Using a bare image as the second input removes the ambiguity.
"""

from __future__ import annotations

from pathlib import Path


def extract_cover_art_command(source_path: str | Path, output_path: str | Path) -> list[str]:
    return [
        "ffmpeg",
        "-y",
        "-i",
        str(source_path),
        "-an",
        "-map",
        "0:v",
        "-frames:v",
        "1",
        "-update",
        "1",
        "-c:v",
        "copy",
        str(output_path),
    ]


def build_command(
    filtered_audio_path: str | Path,
    cover_art_path: str | Path | None,
    output_path: str | Path,
    format_flag: str | None,
) -> list[str]:
    # All -i inputs must be declared before any -map/output option — mixing
    # them (e.g. -map 0:a before the second -i) confused ffmpeg's output
    # format auto-detection badly enough that it silently muxed as image2
    # (matching the cover art's .jpg extension) despite an explicit -f.
    command = ["ffmpeg", "-y", "-i", str(filtered_audio_path)]
    if cover_art_path is not None:
        command += ["-i", str(cover_art_path)]

    command += ["-map", "0:a"]
    if cover_art_path is not None:
        command += ["-map", "1:0", "-c:v", "copy", "-disposition:v", "attached_pic"]
    command += ["-c:a", "copy"]
    command += ["-map_metadata", "0", "-map_chapters", "0"]
    if format_flag:
        command += ["-f", format_flag]
    command += [str(output_path)]
    return command
