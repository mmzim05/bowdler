"""Search a transcript for a word/phrase so you know exactly what to target with a rule."""

from __future__ import annotations

import logging
from pathlib import Path

from .report import format_timestamp
from .transcript import load_transcript

logger = logging.getLogger("bowdler")


def search(transcript_path: str | Path, needle: str, context_words: int = 6) -> int:
    words = load_transcript(transcript_path)
    needle_lower = needle.lower()
    hits = 0
    for i, word in enumerate(words):
        if needle_lower not in word.raw.lower():
            continue
        hits += 1
        before = " ".join(w.raw for w in words[max(0, i - context_words) : i])
        after = " ".join(w.raw for w in words[i + 1 : i + 1 + context_words])
        timestamp = format_timestamp(word.start) if word.start is not None else "??:??:??.???"
        logger.info("[%s] %s [%s] %s", timestamp, before, word.raw, after)
    logger.info("%d occurrence(s) of %r", hits, needle)
    return hits
