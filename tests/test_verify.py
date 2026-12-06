from bowdler.matcher import Match
from bowdler.ranges import Range
from bowdler.rules import Rule
from bowdler.timeline import build_edits
from bowdler.transcript import Word, normalize_word
from bowdler.verify import analyze

RULES = [Rule(name="c", positions=(frozenset({"oreo"}),), remove_index=0)]


def _w(raw, start, end):
    return Word(raw=raw, normalized=normalize_word(raw), start=start, end=end)


def _cut(start, end):
    m = Match(start=start, end=end, matched_text="Oreo", phrase_raw="Oreo", context="", rule_name="c")
    return Range(start=start, end=end, sources=(m,))


SOURCE = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("Oreo,", 1.0, 1.4), _w("then", 1.6, 1.9), _w("left.", 2.0, 2.4)]
EDITS = build_edits([_cut(0.97, 1.43)])  # output is 0.46s shorter after the cut


def test_clean_output_has_nothing_to_fix():
    out = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("then", 1.14, 1.44), _w("left.", 1.54, 1.94)]
    result = analyze(SOURCE, out, RULES, EDITS)
    assert result.fixes == []
    assert result.warnings == []


def test_leftover_fragment_after_cut_extends_the_edit():
    out = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("st", 0.97, 1.05), _w("then", 1.14, 1.44), _w("left.", 1.54, 1.94)]
    result = analyze(SOURCE, out, RULES, EDITS)
    [fix] = result.fixes
    assert fix.kind == "fragment"
    assert fix.start == 1.43
    assert round(fix.end, 2) == 1.51
    assert fix.action == "cut"


def test_leaked_word_maps_back_to_source_time():
    source = SOURCE + [_w("Oreo", 5.0, 5.4)]  # the first transcript missed this one entirely
    out = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("then", 1.14, 1.44), _w("left.", 1.54, 1.94), _w("Oreo", 4.54, 4.94)]
    result = analyze(source, out, RULES, EDITS)
    [fix] = result.fixes
    assert fix.kind == "leak"
    assert round(fix.start, 2) == 5.0
    assert fix.action is None  # the rule decides


def test_missing_neighbour_is_reported_as_clipped_not_fixed():
    out = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("left.", 1.54, 1.94)]
    result = analyze(SOURCE, out, RULES, EDITS)
    assert result.fixes == []
    assert [(w.kind, w.text) for w in result.warnings] == [("clipped", "then")]


def test_long_unexpected_word_is_not_treated_as_fragment():
    out = [_w("He", 0.0, 0.2), _w("said", 0.3, 0.6), _w("indeed", 0.97, 1.9), _w("then", 2.0, 2.3), _w("left.", 2.4, 2.8)]
    result = analyze(SOURCE, out, RULES, EDITS)
    assert result.fixes == []
