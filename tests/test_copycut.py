"""Tests for cutting AAC without re-encoding."""

import pytest

from bowdler.copycut import Grid, build_command, build_concat_script, keep_spans, parse_grid, snap_ranges
from bowdler.ranges import Range

GRID = Grid(start=0, frame=1024, rate=22050)
FRAME = 1024 / 22050


def cut(start, end):
    return Range(start=start, end=end, sources=())


def stream_json(codec="aac", pts=(0, 1024, 2048), time_base="1/22050"):
    return {
        "streams": [{"index": 1, "codec_type": "audio", "codec_name": codec, "time_base": time_base}],
        "packets": [{"stream_index": 1, "pts": p, "duration": 1024} for p in pts],
    }


def test_grid_rounds_outward():
    assert GRID.floor(FRAME * 3.5) == pytest.approx(FRAME * 3)
    assert GRID.ceil(FRAME * 3.5) == pytest.approx(FRAME * 4)
    assert GRID.floor(FRAME * 3) == pytest.approx(FRAME * 3)
    assert GRID.ceil(FRAME * 3) == pytest.approx(FRAME * 3)


def test_grid_honours_a_start_offset():
    grid = Grid(start=1105, frame=1024, rate=22050)
    assert grid.seconds(2) == pytest.approx((1105 + 2048) / 22050)
    assert grid.floor(grid.seconds(5) + 0.01) == pytest.approx(grid.seconds(5))
    assert grid.ceil(grid.seconds(5) + 0.01) == pytest.approx(grid.seconds(6))


def test_snap_ranges_widens_and_merges():
    ranges = [cut(FRAME * 3.2, FRAME * 3.4), cut(FRAME * 3.9, FRAME * 5.1)]
    snapped = snap_ranges(ranges, GRID, duration=100.0)
    assert len(snapped) == 1
    assert snapped[0].start == pytest.approx(FRAME * 3)
    assert snapped[0].end == pytest.approx(FRAME * 6)


def test_snap_ranges_stays_inside_the_file():
    snapped = snap_ranges([cut(0.0, 0.01), cut(9.99, 10.0)], GRID, duration=10.0)
    assert snapped[0].start == 0.0
    assert snapped[-1].end == 10.0


def test_keep_spans_are_the_gaps():
    ranges = [cut(2.0, 3.0), cut(5.0, 6.0)]
    assert keep_spans(ranges, 10.0) == [(0.0, 2.0), (3.0, 5.0), (6.0, 10.0)]
    assert keep_spans([cut(0.0, 1.0), cut(9.0, 10.0)], 10.0) == [(1.0, 9.0)]


def test_concat_script_nudges_points_inside_their_packets():
    script = build_concat_script("/books/it's.m4b", [(0.0, 2.0), (3.0, 10.0)], 10.0)
    lines = script.splitlines()
    assert lines[0] == "file '/books/it'\\''s.m4b'"
    assert lines[1] == "outpoint 1.999990"
    assert lines[3] == "inpoint 3.000010"
    assert len(lines) == 4


def test_parse_grid_reads_an_even_aac_stream():
    assert parse_grid(stream_json()) == GRID


@pytest.mark.parametrize(
    "probe_json",
    [
        stream_json(codec="mp3"),
        stream_json(pts=(0, 1024, 2047)),
        stream_json(pts=(0,)),
        stream_json(time_base="2/44100"),
        {"streams": [], "packets": []},
    ],
)
def test_parse_grid_refuses_what_cannot_be_copied(probe_json):
    assert parse_grid(probe_json) is None


def test_command_copies_and_pins_timestamps():
    command = build_command("c.txt", "src.m4b", "ch.txt", "out.m4b", GRID, "ipod")
    assert command[command.index("-c:a") + 1] == "copy"
    assert "setts=pts=N*1024+0:dts=N*1024+0:duration=1024" in command
    assert command[command.index("-map_chapters") + 1] == "2"
    assert command[-3:] == ["-f", "ipod", "out.m4b"]
    no_chapters = build_command("c.txt", "src.m4b", None, "out.m4b", GRID, None)
    assert no_chapters[no_chapters.index("-map_chapters") + 1] == "-1"
