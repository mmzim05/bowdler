from pathlib import Path

import pytest

from bowdler.matcher import Match
from bowdler.ranges import Range
from bowdler.timeline import build_edits, out_to_src, read_edits, src_to_out, write_edits


def _r(start, end, action="cut", replace_with=None):
    m = Match(start=start, end=end, matched_text="x", phrase_raw="x", context="x", rule_name="r")
    return Range(start=start, end=end, sources=(m,), action=action, replace_with=replace_with)


CLIP = Path("clip.wav")
EDITS = build_edits([_r(2.0, 3.0), _r(5.0, 6.0, "replace", CLIP), _r(8.0, 9.0, "beep")], {CLIP: 2.5})


def test_out_spans_follow_each_action():
    assert [(e.out_start, e.out_end) for e in EDITS] == [(2.0, 2.0), (4.0, 6.5), (8.5, 9.5)]


@pytest.mark.parametrize("src,out", [(1.0, 1.0), (4.0, 3.0), (7.0, 7.5), (10.0, 10.5)])
def test_kept_audio_maps_both_ways(src, out):
    assert src_to_out(EDITS, src) == pytest.approx(out)
    assert out_to_src(EDITS, out) == pytest.approx(src)


def test_times_inside_a_cut_clamp_to_its_position():
    assert src_to_out(EDITS, 2.5) == 2.0


def test_round_trips_through_sidecar(tmp_path):
    path = tmp_path / "edits.json"
    write_edits(EDITS, path, transcript=Path("t.json"), mode=None)
    edits, info = read_edits(path)
    assert edits == EDITS
    assert info == {"transcript": "t.json", "mode": None}
