"""Find speech tags ("I said", "she muttered") left dangling by a cut.

When a cut leaves a spoken line with nothing to say, the tag after it
would still say someone spoke. Cutting the whole line and the tag makes
it sound as if they never said anything. A line that keeps a word of
its own is left alone, because its speaker still said something.
"""

from __future__ import annotations

from .matcher import Match
from .transcript import Word

PRONOUNS = frozenset({"i", "he", "she", "they", "we", "you"})
SPEECH_VERBS = frozenset({
    "said", "says", "say", "asked", "asks", "cried", "cries",
    "shouted", "shouts", "screamed", "screams", "yelled", "yells",
    "muttered", "mutters", "whispered", "whispers", "growled", "growls",
    "murmured", "murmurs", "mumbled", "mumbles", "snapped", "snaps",
    "hissed", "hisses", "gasped", "gasps", "groaned", "groans",
    "sighed", "sighs", "exclaimed", "exclaims", "repeated", "repeats",
    "replied", "replies", "added", "adds", "called", "calls",
    "thought", "thinks", "breathed", "swore", "swears",
})
INTERJECTIONS = frozenset({"oh", "ohh", "o", "ah", "ahh", "aw"})
SENTENCE_END =(".", "!", "?")
LINE_BREAK = (",", "!", "?", "-", "—", "…")
"""A cut line must end with one of these for a tag to follow it."""


def _key(word: Word) -> tuple[float | None, float | None]:
    return (word.start, word.end)


def _ends_with(word: Word, endings: tuple[str, ...]) -> bool:
    return word.raw.rstrip("\"'”’").endswith(endings)


def _speaker_length(words: list[Word], index: int) -> int:
    """Number of words in a speaker name starting at `index`, or 0."""
    first = words[index]
    if first.normalized in PRONOUNS:
        return 1
    if first.normalized == "the" and index + 1 < len(words):
        return 2
    length = 0
    while (
        index + length < len(words)
        and length < 2
        and words[index + length].raw[:1].isupper()
    ):
        length += 1
    return length


def _tag_length(words: list[Word], index: int) -> int:
    """Words in a speech tag starting at `index` ("I said",
    "said the man"), or 0 when there is none."""
    speaker = _speaker_length(words, index)
    if speaker and index + speaker < len(words):
        if words[index + speaker].normalized in SPEECH_VERBS:
            return speaker + 1
    if words[index].normalized in SPEECH_VERBS and index + 1 < len(words):
        speaker = _speaker_length(words, index + 1)
        if speaker:
            return speaker + 1
    return 0


def _clean_inside(tag: list[Word]) -> bool:
    """Punctuation inside a tag means it is not one phrase."""
    return not any(_ends_with(word, LINE_BREAK + (".",)) for word in tag[:-1])


def _dependent_spans(cut_matches: list[Match]) -> list[tuple[float, float]]:
    """Phrases whose other words mean nothing without the cut word.

    A rule that cuts a later word of its phrase ("thank" + cut word)
    keeps words that only lead up to it, so the whole phrase depends
    on the cut word. A rule that cuts the first word leaves words that
    stand on their own, so only the cut word itself counts.
    """
    return [
        (m.phrase_start, m.phrase_end)
        for m in cut_matches
        if m.rule is not None
        and m.rule.remove_index > 0
        and m.phrase_start is not None
        and m.phrase_end is not None
    ]


def find_orphaned_tags(words: list[Word], cut_matches: list[Match]) -> list[Match]:
    """Return a cut match for each line, with its speech tag, that says
    nothing once its cut words are gone.

    A line says nothing when every word is cut, an interjection
    ("oh"), or part of a phrase that depends on a cut word (see
    `_dependent_spans`). `words` must be the same timestamped word list
    the matches came from. Each returned match spans from the start of
    the line to the end of the tag and keeps the rule of the line's
    last cut word.
    """
    cut_by_word = {(m.start, m.end): m for m in cut_matches}
    spans = _dependent_spans(cut_matches)

    def removable(word: Word) -> bool:
        return (
            _key(word) in cut_by_word
            or word.normalized in INTERJECTIONS
            or any(start <= word.start and word.end <= end for start, end in spans)
        )

    tags: list[Match] = []
    count = len(words)
    index = 0
    while index < count:
        line_start = index == 0 or _ends_with(words[index - 1], SENTENCE_END)
        if not line_start or not removable(words[index]):
            index += 1
            continue
        first = last = index
        while (
            last + 1 < count
            and not _ends_with(words[last], SENTENCE_END)
            and removable(words[last + 1])
        ):
            last += 1
        index = last + 1
        line = words[first:index]
        line_cuts = [word for word in line if _key(word) in cut_by_word]
        if not line_cuts or not _ends_with(words[last], LINE_BREAK):
            continue
        length = _tag_length(words, index) if index < count else 0
        tag = words[index:index + length]
        if not length or not _clean_inside(tag):
            continue
        origin = cut_by_word[_key(line_cuts[-1])]
        text = " ".join(word.raw for word in tag)
        tags.append(
            Match(
                start=words[first].start,
                end=tag[-1].end,
                matched_text=text,
                phrase_raw=text,
                context="speech tag after a line with nothing left",
                rule_name=origin.rule_name,
                rule=origin.rule,
            )
        )
        index += length
    return tags
