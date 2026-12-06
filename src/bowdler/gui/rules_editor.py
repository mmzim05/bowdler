"""Structured rule editor: reads/writes the exact same rules YAML format
`bowdler.rules.load_rules` expects, but as plain dicts (not the
normalized `Rule` dataclass, which lowercases everything and loses the
original casing/order) — so editing and re-saving round-trips cleanly.

Note: re-saving through this editor regenerates the YAML from scratch and
does not preserve comments in a hand-edited file.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

Position = str | list[str]  # a bare string, a variant list, or "*" (wildcard)

WILDCARD = "*"
ACTIONS = ("cut", "mute", "beep", "replace")


def new_rules_document() -> dict[str, Any]:
    return {
        "defaults": {"mode": "cut", "padding": {"cut": 0.03, "mute": 0.05}},
        "rules": [],
        "fused_words": {},
    }


def load_rules_document(path: str | Path) -> dict[str, Any]:
    path = Path(path)
    if not path.exists():
        return new_rules_document()
    text = path.read_text()
    data = yaml.safe_load(text) or {}
    data.setdefault("defaults", {})
    data["defaults"].setdefault("mode", "cut")
    data["defaults"].setdefault("padding", {})
    data["defaults"]["padding"].setdefault("cut", 0.03)
    data["defaults"]["padding"].setdefault("mute", 0.05)
    data.setdefault("rules", [])
    data.setdefault("fused_words", {})
    return data


def save_rules_document(data: dict[str, Any], path: str | Path) -> None:
    Path(path).write_text(yaml.safe_dump(data, sort_keys=False, allow_unicode=True))


def parse_position(text: str) -> Position:
    """Turn what a user typed into a position value: '*' -> wildcard,
    one bare word -> a string, 'a, b, c' -> a variant list.
    """
    text = text.strip()
    if not text:
        raise ValueError("a position can't be empty")
    if text == WILDCARD:
        return WILDCARD
    parts = [p.strip() for p in text.split(",") if p.strip()]
    if not parts:
        raise ValueError("a position can't be empty")
    return parts[0] if len(parts) == 1 else parts


def format_position(value: Position) -> str:
    """Inverse of parse_position, for populating the edit dialog."""
    if value == WILDCARD:
        return WILDCARD
    if isinstance(value, list):
        return ", ".join(value)
    return str(value)


def validate_rule(rule: dict[str, Any], default_clip: str | None = None) -> str | None:
    """Returns an error message, or None if the rule is valid.

    `default_clip` is the document's `defaults.replace_with`, which a
    'replace' rule without its own clip falls back to.
    """
    words = rule.get("words")
    if not words:
        return "a rule needs at least one word/position"
    remove_index = rule.get("remove_index")
    if remove_index is None or not (0 <= remove_index < len(words)):
        return "remove_index must point at one of the word positions"
    if words[remove_index] == WILDCARD:
        return "remove_index can't point at a wildcard ('*') position"
    action = rule.get("action")
    if action is not None and action not in ACTIONS:
        return f"unknown action {action!r}"
    if action == "replace" and not (rule.get("replace_with") or default_clip):
        return "'replace' needs an audio clip (on the rule, or a default replace clip)"
    return None
