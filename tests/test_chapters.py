from bowdler.chapters import shift_chapters, write_ffmetadata
from bowdler.ffprobe import Chapter
from bowdler.matcher import Match
from bowdler.ranges import Range


def _range(start, end):
    m = Match(start=start, end=end, matched_text="x", phrase_raw="x", context="x", rule_name="r")
    return Range(start=start, end=end, sources=(m,))


def test_range_fully_before_chapter_shifts_by_full_length():
    chapters = [Chapter(start=10.0, end=20.0, title="Ch2")]
    ranges = [_range(1.0, 3.0)]  # 2s removed, entirely before the chapter
    shifted = shift_chapters(chapters, ranges)
    assert shifted[0].start == 8.0
    assert shifted[0].end == 18.0


def test_range_partially_overlapping_chapter_counts_only_pre_boundary_portion():
    chapters = [Chapter(start=10.0, end=20.0, title="Ch2")]
    ranges = [_range(9.0, 12.0)]  # only [9,10) = 1s counts toward the start boundary
    shifted = shift_chapters(chapters, ranges)
    assert shifted[0].start == 9.0
    # end boundary (20.0) has the full 3s removed before it
    assert shifted[0].end == 17.0


def test_monotonic_clamp_when_boundary_falls_inside_removed_range():
    chapters = [Chapter(start=5.0, end=6.0, title="Ch1"), Chapter(start=6.0, end=20.0, title="Ch2")]
    ranges = [_range(5.5, 15.0)]
    shifted = shift_chapters(chapters, ranges)
    assert shifted[1].start >= shifted[0].end


def test_write_ffmetadata_escapes_and_uses_ms_timebase(tmp_path):
    path = tmp_path / "chapters.txt"
    write_ffmetadata([Chapter(start=1.5, end=2.5, title="A=B;C")], path)
    text = path.read_text()
    assert text.startswith(";FFMETADATA1")
    assert "TIMEBASE=1/1000" in text
    assert "START=1500" in text
    assert "END=2500" in text
    assert "title=A\\=B\\;C" in text
