from bowdler.matcher import Match, find_matches
from bowdler.rules import Rule
from bowdler.speech_tags import find_orphaned_tags
from bowdler.transcript import Word, normalize_word


def _words(text: str) -> list[Word]:
    return [
        Word(raw=raw, normalized=normalize_word(raw), start=float(i), end=i + 0.5)
        for i, raw in enumerate(text.split())
    ]


def _cut(words: list[Word], *indexes: int) -> list[Match]:
    return [
        Match(
            start=words[i].start,
            end=words[i].end,
            matched_text=words[i].raw,
            phrase_raw=words[i].raw,
            context="",
            rule_name="r",
        )
        for i in indexes
    ]


def test_tag_cut_when_whole_line_is_cut():
    words = _words("Fine. Darn, I said. Then we left.")
    tags = find_orphaned_tags(words, _cut(words, 1))
    assert [t.matched_text for t in tags] == ["I said."]
    assert (tags[0].start, tags[0].end) == (1.0, 3.5)


def test_multi_word_line_and_named_speaker():
    words = _words("Darn heck, Donut! Mordecai shouted.")
    tags = find_orphaned_tags(words, _cut(words, 0, 1))
    assert tags == []
    words = _words("Darn heck! Mordecai shouted.")
    tags = find_orphaned_tags(words, _cut(words, 0, 1))
    assert [t.matched_text for t in tags] == ["Mordecai shouted."]


def test_inverted_tag():
    words = _words("Darn, said the man.")
    tags = find_orphaned_tags(words, _cut(words, 0))
    assert [t.matched_text for t in tags] == ["said the man."]


def test_tag_kept_when_a_word_before_survives():
    words = _words("Stop, darn, she said.")
    assert find_orphaned_tags(words, _cut(words, 1)) == []


def test_tag_kept_when_a_word_after_survives():
    words = _words("Darn it, I said.")
    assert find_orphaned_tags(words, _cut(words, 0)) == []


def test_no_tag_after_cut_line():
    words = _words("Darn, I was lucky.")
    assert find_orphaned_tags(words, _cut(words, 0)) == []


def _rule(*positions: str, remove_index: int) -> Rule:
    return Rule(
        name="r",
        positions=tuple(frozenset({p}) for p in positions),
        remove_index=remove_index,
    )


def test_line_of_words_leading_up_to_the_cut_word_is_cut():
    words = _words("Fine. Oh, whoops heck, I thought, and left.")
    matches = find_matches(words, [_rule("whoops", "heck", remove_index=1)])
    tags = find_orphaned_tags(words, matches)
    assert [t.matched_text for t in tags] == ["I thought,"]
    assert (tags[0].start, tags[0].end) == (1.0, 5.5)


def test_words_after_a_first_word_cut_still_count_as_speech():
    words = _words("Heck darn, I said.")
    matches = find_matches(words, [_rule("heck", "darn", remove_index=0)])
    assert find_orphaned_tags(words, matches) == []
