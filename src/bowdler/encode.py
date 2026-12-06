"""Choose output codec, container format flag, and bitrate."""

from __future__ import annotations

from pathlib import Path

from .ffprobe import ProbeResult

MIN_BITRATE_BPS = 128_000

_CODEC_BY_EXT = {".mp3": "libmp3lame", ".m4b": "aac", ".m4a": "aac"}
_FORMAT_FLAG_BY_EXT = {".m4b": "ipod", ".m4a": "ipod"}


def choose_codec(output_path: str | Path) -> str:
    ext = Path(output_path).suffix.lower()
    try:
        return _CODEC_BY_EXT[ext]
    except KeyError:
        raise ValueError(f"unsupported output extension: {ext!r}") from None


def choose_output_format_flag(output_path: str | Path) -> str | None:
    return _FORMAT_FLAG_BY_EXT.get(Path(output_path).suffix.lower())


def choose_bitrate_bps(probe: ProbeResult) -> int:
    return max(probe.audio_bit_rate or 0, MIN_BITRATE_BPS)


def format_bitrate(bitrate_bps: int) -> str:
    return f"{bitrate_bps // 1000}k"
