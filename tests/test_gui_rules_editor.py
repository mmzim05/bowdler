import pytest

from bowdler.gui.rules_editor import (
    format_position,
    load_rules_document,
    new_rules_document,
    parse_position,
    save_rules_document,
    validate_rule,
)


def test_new_rules_document_has_sane_defaults():
    doc = new_rules_document()
    assert doc["defaults"]["mode"] == "cut"
    assert doc["defaults"]["padding"] == {"cut": 0.03, "mute": 0.05}
    assert doc["rules"] == []
    assert doc["fused_words"] == {}


def test_load_rules_document_missing_file_returns_new_document(tmp_path):
    doc = load_rules_document(tmp_path / "does-not-exist.yaml")
    assert doc == new_rules_document()


def test_save_then_load_round_trips(tmp_path):
    path = tmp_path / "rules.yaml"
    doc = {
        "defaults": {"mode": "mute", "padding": {"cut": 0.1, "mute": 0.2}},
        "rules": [
            {"name": "gadzooks-oops", "words": ["gadzooks", ["oops", "crikey", "blimey"]], "remove_index": 0},
            {"words": ["oreo", "*", "cookie"], "remove_index": 0},
        ],
        "fused_words": {"phooey": "gadzooks oops"},
    }
    save_rules_document(doc, path)
    loaded = load_rules_document(path)
    assert loaded == doc


def test_load_rules_document_adds_missing_fused_words_key(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("defaults:\n  mode: cut\nrules: []\n")
    loaded = load_rules_document(path)
    assert loaded["fused_words"] == {}


def test_parse_position_single_word():
    assert parse_position("gadzooks") == "gadzooks"


def test_parse_position_variants():
    assert parse_position("oops, crikey, blimey") == ["oops", "crikey", "blimey"]


def test_parse_position_wildcard():
    assert parse_position("*") == "*"


def test_parse_position_rejects_empty():
    with pytest.raises(ValueError):
        parse_position("   ")


def test_format_position_inverts_parse_position():
    for text in ["gadzooks", "oops, crikey, blimey", "*"]:
        assert format_position(parse_position(text)) in (text, ", ".join(p.strip() for p in text.split(",")))


def test_validate_rule_requires_words():
    assert validate_rule({"words": [], "remove_index": 0}) is not None


def test_validate_rule_rejects_out_of_range_index():
    assert validate_rule({"words": ["a"], "remove_index": 5}) is not None


def test_validate_rule_rejects_wildcard_remove_index():
    assert validate_rule({"words": ["a", "*"], "remove_index": 1}) is not None


def test_validate_rule_accepts_good_rule():
    assert validate_rule({"words": ["a", "b"], "remove_index": 0}) is None


def test_validate_rule_checks_action_and_replace_clip():
    rule = {"words": ["a"], "remove_index": 0}
    assert validate_rule({**rule, "action": "bleep"}) is not None
    assert validate_rule({**rule, "action": "replace"}) is not None
    assert validate_rule({**rule, "action": "replace"}, default_clip="gosh.wav") is None
    assert validate_rule({**rule, "action": "replace", "replace_with": "gosh.wav"}) is None
    assert validate_rule({**rule, "action": "beep"}) is None
