from pathlib import Path

from bowdler.matcher import find_matches
from bowdler.rules import Rule, load_rules
from bowdler.transcript import Word, load_transcript, timestamped_words

FIXTURES = Path(__file__).parent / "fixtures"


def _word(raw, start, end):
    from bowdler.transcript import normalize_word

    return Word(raw=raw, normalized=normalize_word(raw), start=start, end=end)


def test_single_word_rule_matches_everywhere():
    words = [_word("Oreo", 0.0, 0.3), _word("and", 0.31, 0.4), _word("oreo", 1.0, 1.3)]
    rule = Rule(name="oreo", positions=(frozenset({"oreo"}),), remove_index=0)
    matches = find_matches(words, [rule])
    assert [m.matched_text for m in matches] == ["Oreo", "oreo"]


def test_phrase_rule_only_fires_with_required_follower():
    words = [
        _word("Oreo", 0.0, 0.3),
        _word("cookie", 0.31, 0.6),
        _word("Oreo", 1.0, 1.3),
        _word("box", 1.31, 1.6),
    ]
    rule = Rule(name="oreo-cookie", positions=(frozenset({"oreo"}), frozenset({"cookie"})), remove_index=0)
    matches = find_matches(words, [rule])
    assert len(matches) == 1
    assert matches[0].start == 0.0
    assert matches[0].matched_text == "Oreo"


def test_per_position_variant_cross_product():
    words = [_word("Oreos", 0.0, 0.3), _word("cookie", 0.31, 0.6)]
    rule = Rule(
        name="oreo-cookie",
        positions=(frozenset({"oreo", "oreos"}), frozenset({"cookie", "cookies"})),
        remove_index=0,
    )
    matches = find_matches(words, [rule])
    assert len(matches) == 1
    assert matches[0].matched_text == "Oreos"


def test_phrase_match_spans_whisperx_segment_boundary():
    words = timestamped_words(load_transcript(FIXTURES / "sample_transcript.json"))
    rules = load_rules(FIXTURES / "sample_rules.yaml").rules
    matches = find_matches(words, rules)
    assert len(matches) == 1
    assert matches[0].matched_text == "Oreo"
    assert matches[0].phrase_raw == "Oreo cookie"


def test_untimed_word_bridges_adjacency():
    # "and" (before) ... untimed word dropped ... "apples." (after) becomes adjacent
    words = timestamped_words(load_transcript(FIXTURES / "sample_transcript.json"))
    rule = Rule(name="and-apples", positions=(frozenset({"and"}), frozenset({"apples"})), remove_index=0)
    matches = find_matches(words, [rule])
    assert len(matches) == 1


def test_overlapping_matches_from_different_rules_both_captured():
    words = [_word("Oreo", 0.0, 0.3), _word("cookie", 0.31, 0.6)]
    rule_a = Rule(name="a", positions=(frozenset({"oreo"}),), remove_index=0)
    rule_b = Rule(name="b", positions=(frozenset({"oreo"}), frozenset({"cookie"})), remove_index=0)
    matches = find_matches(words, [rule_a, rule_b])
    assert len(matches) == 2


def test_wildcard_position_matches_any_word():
    words = [
        _word("Gadzooks", 0.0, 0.3),
        _word("blessed", 0.31, 0.6),
        _word("oops", 0.61, 0.9),
        _word("it", 0.91, 1.0),
    ]
    rule = Rule(name="gadzooks-any-oops", positions=(frozenset({"gadzooks"}), None, frozenset({"oops"})), remove_index=0)
    matches = find_matches(words, [rule])
    assert len(matches) == 1
    assert matches[0].matched_text == "Gadzooks"
    assert matches[0].phrase_raw == "Gadzooks blessed oops"


def test_wildcard_does_not_match_when_fixed_positions_fail():
    words = [_word("Gadzooks", 0.0, 0.3), _word("blessed", 0.31, 0.6), _word("great", 0.61, 0.9)]
    rule = Rule(name="gadzooks-any-oops", positions=(frozenset({"gadzooks"}), None, frozenset({"oops"})), remove_index=0)
    assert find_matches(words, [rule]) == []
