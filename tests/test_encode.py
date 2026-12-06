import pytest

from bowdler.encode import (
    MIN_BITRATE_BPS,
    choose_bitrate_bps,
    choose_codec,
    choose_output_format_flag,
    format_bitrate,
)
from bowdler.ffprobe import ProbeResult


def _probe(bit_rate):
    return ProbeResult(duration=100.0, audio_bit_rate=bit_rate, has_cover_art=False, chapters=[])


def test_bitrate_floor_applies_when_source_is_low():
    assert choose_bitrate_bps(_probe(64_000)) == MIN_BITRATE_BPS


def test_bitrate_uses_source_when_above_floor():
    assert choose_bitrate_bps(_probe(192_000)) == 192_000


def test_bitrate_floor_applies_when_source_bitrate_unknown():
    assert choose_bitrate_bps(_probe(None)) == MIN_BITRATE_BPS


def test_format_bitrate():
    assert format_bitrate(192_000) == "192k"


@pytest.mark.parametrize("ext,codec", [(".mp3", "libmp3lame"), (".m4b", "aac"), (".m4a", "aac")])
def test_choose_codec_by_extension(ext, codec):
    assert choose_codec(f"out{ext}") == codec


def test_choose_codec_unsupported_extension_raises():
    with pytest.raises(ValueError):
        choose_codec("out.wav")


@pytest.mark.parametrize("ext,flag", [(".m4b", "ipod"), (".m4a", "ipod"), (".mp3", None)])
def test_choose_output_format_flag(ext, flag):
    assert choose_output_format_flag(f"out{ext}") == flag
