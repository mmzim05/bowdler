from pathlib import Path

import pytest

from bowdler.matcher import Match
from bowdler.ranges import Range
from bowdler.render import (
    Segment,
    beep_expression,
    build_command,
    build_filter_script,
    clip_inputs,
    plan_segments,
)
from bowdler.rules import Beep
from bowdler.timeline import build_edits


def _r(start, end, action="cut", replace_with=None):
    m = Match(start=start, end=end, matched_text="x", phrase_raw="x", context="x", rule_name="r")
    return Range(start=start, end=end, sources=(m,), action=action, replace_with=replace_with)


def _segments(ranges, duration, clips=None):
    return plan_segments(build_edits(ranges, clips), duration)


def test_cuts_keep_the_complement_of_ranges():
    segments = _segments([_r(2.0, 3.0), _r(7.0, 8.0)], duration=10.0)
    assert [(s.kind, s.start, s.end) for s in segments] == [
        ("source", 0.0, 2.0),
        ("source", 3.0, 7.0),
        ("source", 8.0, 10.0),
    ]


def test_cuts_drop_zero_length_at_start_and_end():
    segments = _segments([_r(0.0, 1.0), _r(9.0, 10.0)], duration=10.0)
    assert [(s.start, s.end) for s in segments] == [(1.0, 9.0)]


def test_raises_helpful_error_when_nothing_remains():
    segments = _segments([_r(0.0, 10.0)], duration=10.0)
    assert segments == []
    with pytest.raises(ValueError):
        build_filter_script(segments)


def test_single_segment_skips_concat():
    script = build_filter_script([Segment("source", 1.0, 9.0)])
    assert script == "[0:a]atrim=start=1.000000:end=9.000000,asetpts=PTS-STARTPTS[outa]"


def test_cut_only_graph_is_atrim_chain_and_concat():
    script = build_filter_script([Segment("source", 0.0, 2.0), Segment("source", 3.0, 7.0)])
    assert "[0:a]atrim=start=0.000000:end=2.000000,asetpts=PTS-STARTPTS[a0];" in script
    assert "[0:a]atrim=start=3.000000:end=7.000000,asetpts=PTS-STARTPTS[a1];" in script
    assert script.strip().endswith("[a0][a1]concat=n=2:v=0:a=1[outa]")
    assert "aformat" not in script


def test_mixed_actions_become_silence_beep_and_clip_segments():
    clip = Path("gosh.wav")
    ranges = [_r(1.0, 2.0, "mute"), _r(3.0, 4.0, "beep"), _r(5.0, 6.0, "replace", clip), _r(7.0, 8.0)]
    segments = _segments(ranges, duration=10.0, clips={clip: 0.5})
    assert [s.kind for s in segments] == [
        "source", "silence", "source", "beep", "source", "clip", "source", "source",
    ]
    assert segments[5].clip_input == 1

    script = build_filter_script(segments, sample_rate=22050, channel_layout="mono")
    assert "atrim=start=1.000000:end=2.000000,asetpts=PTS-STARTPTS,volume=0" in script
    assert "aevalsrc=exprs=0.125*sin(2*PI*(1000*t)):sample_rate=22050:duration=1.000000" in script
    assert "[1:a]asetpts=PTS-STARTPTS" in script
    assert script.count("aformat=sample_fmts=fltp:sample_rates=22050:channel_layouts=mono") == len(segments)


def test_clip_inputs_dedupes_and_numbers_from_one():
    a, b = Path("a.wav"), Path("b.wav")
    edits = build_edits(
        [_r(1, 2, "replace", a), _r(3, 4, "replace", b), _r(5, 6, "replace", a)], {a: 1.0, b: 1.0}
    )
    assert clip_inputs(edits) == {a: 1, b: 2}


def test_build_command_puts_clips_before_chapters():
    command = build_command(
        "in.m4b", [Path("a.wav"), Path("b.wav")], "filter.txt", "chapters.txt", "out.m4b", "aac", "128k", "ipod"
    )
    assert command.count("-i") == 4
    assert command[command.index("-map_chapters") + 1] == "3"


def test_build_command_without_filter_or_chapters_is_plain_passthrough():
    command = build_command("in.m4b", [], None, None, "out.m4b", "aac", "128k", "ipod")
    assert "-/filter_complex" not in command
    assert "0:a" in command
    assert command[command.index("-map_chapters") + 1] == "0"


def test_build_command_never_maps_video():
    # Cover art is reattached separately by remux.build_command — mixing
    # video mapping into this filter_complex pass corrupts the muxer's
    # duration tracking once the filter graph is large (hundreds of
    # segments), even though it looks harmless with only a few.
    command = build_command("in.m4b", [], "filter.txt", "chapters.txt", "out.m4b", "aac", "128k", "ipod")
    assert "0:v?" not in command
    assert "-c:v" not in command


def test_beep_expression_follows_waveform_pitch_and_volume():
    assert beep_expression(Beep("square", 440, 2.0)) == "0.25*sgn(sin(2*PI*(440*t)))"
    assert beep_expression(Beep("sawtooth", 800, 1.0)) == "0.125*2*((800*t)-floor(0.5+(800*t)))"
