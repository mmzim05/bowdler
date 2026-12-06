from bowdler.matcher import Match
from bowdler.ranges import merge_ranges, pad_and_clamp


def _match(start, end):
    return Match(start=start, end=end, matched_text="x", phrase_raw="x", context="x", rule_name="r")


def test_pad_and_clamp_clamps_at_zero():
    r = pad_and_clamp(_match(0.01, 0.2), padding=0.05, duration=100.0)
    assert r.start == 0.0


def test_pad_and_clamp_clamps_at_duration():
    r = pad_and_clamp(_match(9.9, 9.99), padding=0.05, duration=10.0)
    assert r.end == 10.0


def test_merge_touching_ranges_combines_sources():
    m1, m2 = _match(1.0, 2.0), _match(2.05, 3.0)
    r1 = pad_and_clamp(m1, padding=0.05, duration=100.0)  # -> [0.95, 2.05]
    r2 = pad_and_clamp(m2, padding=0.05, duration=100.0)  # -> [2.0, 3.05]
    merged = merge_ranges([r1, r2])
    assert len(merged) == 1
    assert merged[0].start == 0.95
    assert merged[0].end == 3.05
    assert merged[0].sources == (m1, m2)


def test_non_touching_ranges_stay_separate():
    r1 = pad_and_clamp(_match(1.0, 2.0), padding=0.01, duration=100.0)
    r2 = pad_and_clamp(_match(5.0, 6.0), padding=0.01, duration=100.0)
    merged = merge_ranges([r1, r2])
    assert len(merged) == 2


def test_merge_ranges_empty_input():
    assert merge_ranges([]) == []


def test_merging_different_actions_keeps_the_stronger_one():
    r1 = pad_and_clamp(_match(1.0, 2.0), padding=0.0, duration=100.0, action="mute")
    r2 = pad_and_clamp(_match(2.0, 3.0), padding=0.0, duration=100.0, action="beep")
    r3 = pad_and_clamp(_match(2.5, 3.5), padding=0.0, duration=100.0, action="mute")
    [merged] = merge_ranges([r1, r2, r3])
    assert merged.action == "beep"
    assert (merged.start, merged.end) == (1.0, 3.5)
