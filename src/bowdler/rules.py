"""Load and validate the word/phrase removal rules config (YAML or JSON)."""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import yaml

from .transcript import normalize_word


WILDCARD = "*"
"""A bare '*' at a rule position matches any single word there."""

ACTIONS = ("cut", "mute", "beep", "replace")
"""What happens to a matched word: removed, silenced, bleeped, or swapped
for a custom audio clip (`replace_with`)."""


@dataclass(frozen=True)
class Rule:
    name: str
    positions: tuple[frozenset[str] | None, ...]
    """None at a position means "any word" (see WILDCARD)."""
    remove_index: int
    action: str | None = None
    """None means "use the defaults' mode"."""
    replace_with: Path | None = None
    padding: float | None = None
    """None means "use the defaults' padding for this rule's action"."""


WAVEFORMS = ("sine", "square", "triangle", "sawtooth")


@dataclass(frozen=True)
class Beep:
    waveform: str = "sine"
    frequency: float = 1000.0
    """Pitch in Hz."""
    volume: float = 1.0
    """1.0 is roughly speech level; 2.0 is twice as loud (+6 dB)."""


@dataclass(frozen=True)
class Defaults:
    mode: str
    padding_cut: float
    padding_mute: float
    """Used for every non-cut action (mute, beep, replace)."""
    replace_with: Path | None = None
    beep: Beep = Beep()


@dataclass(frozen=True)
class RulesConfig:
    defaults: Defaults
    rules: list[Rule]


def _position_variants(entry: str | list[str]) -> tuple[str, frozenset[str] | None]:
    if entry == WILDCARD:
        return WILDCARD, None
    raw_variants = [entry] if isinstance(entry, str) else list(entry)
    if not raw_variants:
        raise ValueError("a rule position must list at least one word")
    normalized = frozenset(normalize_word(v) for v in raw_variants)
    return raw_variants[0], normalized


def load_rules(path: str | Path) -> RulesConfig:
    path = Path(path)
    text = path.read_text()
    data = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
    data = data or {}

    raw_defaults = data.get("defaults") or {}
    raw_padding = raw_defaults.get("padding") or {}
    defaults = Defaults(
        mode=raw_defaults.get("mode", "cut"),
        padding_cut=float(raw_padding.get("cut", 0.03)),
        padding_mute=float(raw_padding.get("mute", 0.05)),
        replace_with=_resolve_clip(raw_defaults.get("replace_with"), path),
        beep=_load_beep(raw_defaults.get("beep") or {}),
    )
    _check_action(defaults.mode, defaults.replace_with, "defaults")

    rules: list[Rule] = []
    for index, entry in enumerate(data.get("rules") or []):
        words = entry.get("words")
        if not words:
            raise ValueError(f"rule #{index} has no 'words'")

        raw_names: list[str] = []
        positions: list[frozenset[str] | None] = []
        for word_entry in words:
            first_raw, normalized = _position_variants(word_entry)
            raw_names.append(first_raw)
            positions.append(normalized)

        remove_index = entry.get("remove_index")
        name = entry.get("name") or "/".join(raw_names)
        if remove_index is None:
            raise ValueError(f"rule '{name}' is missing 'remove_index'")
        if not (0 <= remove_index < len(positions)):
            raise ValueError(
                f"rule '{name}': remove_index {remove_index} out of range for a "
                f"{len(positions)}-word phrase"
            )
        if positions[remove_index] is None:
            raise ValueError(f"rule '{name}': remove_index can't point at a wildcard ('*') position")

        action = entry.get("action")
        replace_with = _resolve_clip(entry.get("replace_with"), path)
        if action is not None:
            _check_action(action, replace_with or defaults.replace_with, f"rule '{name}'")
        padding = entry.get("padding")

        rules.append(
            Rule(
                name=name,
                positions=tuple(positions),
                remove_index=remove_index,
                action=action,
                replace_with=replace_with,
                padding=float(padding) if padding is not None else None,
            )
        )

    return RulesConfig(defaults=defaults, rules=rules)


def _load_beep(raw: dict) -> Beep:
    beep = Beep(
        waveform=raw.get("waveform", Beep.waveform),
        frequency=float(raw.get("frequency", Beep.frequency)),
        volume=float(raw.get("volume", Beep.volume)),
    )
    if beep.waveform not in WAVEFORMS:
        raise ValueError(f"defaults.beep: unknown waveform {beep.waveform!r} (expected one of {', '.join(WAVEFORMS)})")
    if not 20 <= beep.frequency <= 20000:
        raise ValueError("defaults.beep: frequency must be between 20 and 20000 Hz")
    if beep.volume < 0:
        raise ValueError("defaults.beep: volume can't be negative")
    return beep


def _resolve_clip(value: str | None, rules_path: Path) -> Path | None:
    """Replacement clips may be given relative to the rules file."""
    if not value:
        return None
    clip = Path(value).expanduser()
    return clip if clip.is_absolute() else rules_path.parent / clip


def _check_action(action: str, replace_with: Path | None, where: str) -> None:
    if action not in ACTIONS:
        raise ValueError(f"{where}: unknown action {action!r} (expected one of {', '.join(ACTIONS)})")
    if action == "replace" and replace_with is None:
        raise ValueError(f"{where}: action 'replace' needs a 'replace_with' audio file")
