"""Scan a flattened, timestamped word sequence for rule matches."""

from __future__ import annotations

from dataclasses import dataclass, field

from .rules import Rule
from .transcript import Word


@dataclass(frozen=True)
class Match:
    start: float
    end: float
    matched_text: str
    phrase_raw: str
    context: str
    rule_name: str
    rule: Rule | None = field(default=None, compare=False, repr=False)
    phrase_start: float | None = field(default=None, compare=False, repr=False)
    phrase_end: float | None = field(default=None, compare=False, repr=False)
    """Span of the whole matched phrase, not just the removed word."""


def _context(words: list[Word], start_idx: int, end_idx: int, context_words: int) -> str:
    before = words[max(0, start_idx - context_words) : start_idx]
    after = words[end_idx + 1 : end_idx + 1 + context_words]
    matched = words[start_idx : end_idx + 1]
    parts = []
    if before:
        parts.append(" ".join(w.raw for w in before))
    parts.append("[" + " ".join(w.raw for w in matched) + "]")
    if after:
        parts.append(" ".join(w.raw for w in after))
    return " ".join(parts)


def find_matches(words: list[Word], rules: list[Rule], context_words: int = 4) -> list[Match]:
    """Find every occurrence of every rule's phrase in `words`.

    `words` must already be filtered to timestamped words only (see
    `transcript.timestamped_words`) and flattened across segments, so
    phrases spanning a WhisperX segment boundary are still found.

    The scan advances one word at a time regardless of a hit, so
    overlapping matches (from the same or different rules) are all
    captured rather than skipped past.
    """
    matches: list[Match] = []
    n = len(words)
    for rule in rules:
        width = len(rule.positions)
        for i in range(0, n - width + 1):
            window = words[i : i + width]
            if all(
                rule.positions[j] is None or window[j].normalized in rule.positions[j] for j in range(width)
            ):
                target = window[rule.remove_index]
                matches.append(
                    Match(
                        start=target.start,
                        end=target.end,
                        matched_text=target.raw,
                        phrase_raw=" ".join(w.raw for w in window),
                        context=_context(words, i, i + width - 1, context_words),
                        rule_name=rule.name,
                        rule=rule,
                        phrase_start=window[0].start,
                        phrase_end=window[-1].end,
                    )
                )
    matches.sort(key=lambda m: m.start)
    return matches
