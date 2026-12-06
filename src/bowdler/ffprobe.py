"""Probe an audio file's duration, bitrate, cover art, and chapters via ffprobe."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Chapter:
    start: float
    end: float
    title: str


@dataclass(frozen=True)
class ProbeResult:
    duration: float
    audio_bit_rate: int | None
    has_cover_art: bool
    chapters: list[Chapter]
    sample_rate: int = 44100
    channel_layout: str = "stereo"


def probe(path: str | Path) -> ProbeResult:
    command = [
        "ffprobe",
        "-v",
        "error",
        "-print_format",
        "json",
        "-show_format",
        "-show_streams",
        "-show_chapters",
        str(path),
    ]
    result = subprocess.run(command, capture_output=True, text=True, check=True)
    data = json.loads(result.stdout)

    fmt = data.get("format", {})
    duration = float(fmt.get("duration", 0.0))

    audio_bit_rate: int | None = None
    has_cover_art = False
    audio_stream: dict | None = None
    for stream in data.get("streams", []):
        codec_type = stream.get("codec_type")
        if codec_type == "audio" and audio_stream is None:
            audio_stream = stream
            bit_rate = stream.get("bit_rate")
            if bit_rate is not None:
                audio_bit_rate = int(bit_rate)
        elif codec_type == "video" and stream.get("disposition", {}).get("attached_pic") == 1:
            has_cover_art = True

    if audio_bit_rate is None:
        bit_rate = fmt.get("bit_rate")
        if bit_rate is not None:
            audio_bit_rate = int(bit_rate)

    chapters = [
        Chapter(
            start=float(chapter.get("start_time", 0.0)),
            end=float(chapter.get("end_time", 0.0)),
            title=(chapter.get("tags") or {}).get("title", ""),
        )
        for chapter in data.get("chapters", [])
    ]

    audio_stream = audio_stream or {}
    channels = int(audio_stream.get("channels") or 2)
    channel_layout = audio_stream.get("channel_layout") or ("mono" if channels == 1 else "stereo")

    return ProbeResult(
        duration=duration,
        audio_bit_rate=audio_bit_rate,
        has_cover_art=has_cover_art,
        chapters=chapters,
        sample_rate=int(audio_stream.get("sample_rate") or 44100),
        channel_layout=channel_layout,
    )
