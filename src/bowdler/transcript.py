"""Load WhisperX JSON transcripts into a flat, normalized word sequence."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

_CURLY_QUOTES = str.maketrans({"‘": "'", "’": "'", "“": '"', "”": '"'})
_OUTER_PUNCTUATION = re.compile(r"^\W+|\W+$")


def normalize_word(raw: str) -> str:
    """Lowercase, strip outer punctuation, and drop a trailing possessive 's.

    Only outer punctuation is stripped so internal apostrophes/hyphens
    (e.g. "don't", "bad-word") survive. Possessive-stripping is for
    matching only — callers must keep the original `raw` text for logging.
    """
    text = raw.translate(_CURLY_QUOTES).lower()
    text = _OUTER_PUNCTUATION.sub("", text)
    if text.endswith("'s"):
        text = text[:-2]
    return text


@dataclass(frozen=True)
class Word:
    raw: str
    normalized: str
    start: float | None
    end: float | None


def load_transcript(path: str | Path) -> list[Word]:
    """Flatten every segment's words into one ordered list.

    Segment boundaries are transcription-chunking artifacts, not phrase
    boundaries, so callers must match phrases against this flattened
    sequence rather than per-segment.
    """
    data = json.loads(Path(path).read_text())
    words: list[Word] = []
    for segment in data.get("segments", []):
        for entry in segment.get("words", []):
            raw = (entry.get("word") or "").strip()
            if not raw:
                continue
            words.append(
                Word(
                    raw=raw,
                    normalized=normalize_word(raw),
                    start=entry.get("start"),
                    end=entry.get("end"),
                )
            )
    return words


def timestamped_words(words: list[Word]) -> list[Word]:
    """Drop words WhisperX left without start/end (e.g. some numerals).

    Two words separated only by a dropped word become adjacent for
    phrase matching purposes — this is an accepted side effect.
    """
    return [w for w in words if w.start is not None and w.end is not None]
