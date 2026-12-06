import pytest

from bowdler.matcher import Match
from bowdler.mute import build_command, build_filter_script
from bowdler.ranges import Range


def _range(start, end):
    m = Match(start=start, end=end, matched_text="x", phrase_raw="x", context="x", rule_name="r")
    return Range(start=start, end=end, sources=(m,))


def test_build_filter_script_chains_volume_stages_sorted_by_start():
    script = build_filter_script([_range(5.0, 5.1), _range(1.2, 1.35)])
    assert script == (
        "[0:a]volume=enable='between(t,1.200000,1.350000)':volume=0,"
        "volume=enable='between(t,5.000000,5.100000)':volume=0[outa]"
    )


def test_build_filter_script_raises_on_empty_ranges():
    with pytest.raises(ValueError):
        build_filter_script([])


def test_build_command_no_filter_maps_source_audio_directly():
    command = build_command("in.m4b", None, "out.m4b", "aac", "128k", "ipod")
    assert "-/filter_complex" not in command
    assert "0:a" in command
    assert command[command.index("-map_chapters") + 1] == "0"


def test_build_command_with_filter_maps_outa():
    command = build_command("in.m4b", "filter.txt", "out.m4b", "aac", "128k", "ipod")
    assert "-/filter_complex" in command
    assert "[outa]" in command


def test_build_command_never_maps_video():
    # Cover art is reattached separately by remux.build_command — see
    # cut.build_command's equivalent test for why this pass never should.
    command = build_command("in.m4b", "filter.txt", "out.m4b", "aac", "128k", "ipod")
    assert "0:v?" not in command
    assert "-c:v" not in command
