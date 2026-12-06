"""Log the match summary so results can be spot-checked without listening to the whole book."""

from __future__ import annotations

import logging

from .ranges import Range

logger = logging.getLogger("bowdler")


def format_timestamp(t: float) -> str:
    hours, remainder = divmod(t, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{int(hours):02d}:{int(minutes):02d}:{seconds:06.3f}"


def log_summary(ranges: list[Range]) -> None:
    total_matches = sum(len(r.sources) for r in ranges)
    counts = {}
    for r in ranges:
        counts[r.action] = counts.get(r.action, 0) + 1
    breakdown = ", ".join(f"{n} {action}" for action, n in sorted(counts.items())) or "nothing to do"
    logger.info("%d match(es) across %d range(s) (%s)", total_matches, len(ranges), breakdown)
    for r in ranges:
        for m in r.sources:
            logger.info(
                "  [%s - %s] %s '%s' (rule: %s) - %s",
                format_timestamp(m.start),
                format_timestamp(m.end),
                r.action,
                m.matched_text,
                m.rule_name,
                m.context,
            )
