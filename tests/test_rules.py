from pathlib import Path

import pytest

from bowdler.rules import load_rules

FIXTURES = Path(__file__).parent / "fixtures"


def test_load_rules_reads_defaults_and_positions():
    config = load_rules(FIXTURES / "sample_rules.yaml")
    assert config.defaults.mode == "cut"
    assert config.defaults.padding_cut == 0.03
    assert config.defaults.padding_mute == 0.05
    assert len(config.rules) == 1
    rule = config.rules[0]
    assert rule.name == "oreo-cookie"
    assert rule.positions[0] == frozenset({"oreo"})
    assert rule.positions[1] == frozenset({"cookie", "cookies"})
    assert rule.remove_index == 0


def test_bare_string_position_becomes_single_variant(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - words: [badword]\n"
        "    remove_index: 0\n"
    )
    config = load_rules(path)
    assert config.rules[0].positions == (frozenset({"badword"}),)


def test_default_name_joins_first_variant_per_position(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - words:\n"
        "      - oreo\n"
        "      - [cookie, cookies]\n"
        "    remove_index: 0\n"
    )
    config = load_rules(path)
    assert config.rules[0].name == "oreo/cookie"


def test_out_of_range_remove_index_raises_with_rule_name(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - name: bad-rule\n"
        "    words: [one, two]\n"
        "    remove_index: 5\n"
    )
    with pytest.raises(ValueError, match="bad-rule"):
        load_rules(path)


def test_missing_remove_index_raises(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("rules:\n  - words: [one]\n")
    with pytest.raises(ValueError, match="remove_index"):
        load_rules(path)


def test_wildcard_position_becomes_none(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - words: [gadzooks, '*', [oops, crikey]]\n"
        "    remove_index: 0\n"
    )
    config = load_rules(path)
    assert config.rules[0].positions == (frozenset({"gadzooks"}), None, frozenset({"oops", "crikey"}))


def test_remove_index_on_wildcard_position_raises(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "rules:\n"
        "  - name: bad-wildcard\n"
        "    words: [gadzooks, '*']\n"
        "    remove_index: 1\n"
    )
    with pytest.raises(ValueError, match="wildcard"):
        load_rules(path)


def test_per_rule_action_padding_and_relative_clip(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "defaults:\n  mode: mute\n"
        "rules:\n"
        "  - words: [a]\n    remove_index: 0\n"
        "  - words: [b]\n    remove_index: 0\n    action: beep\n    padding: 0.1\n"
        "  - words: [c]\n    remove_index: 0\n    action: replace\n    replace_with: clips/gosh.wav\n"
    )
    a, b, c = load_rules(path).rules
    assert (a.action, a.padding) == (None, None)
    assert (b.action, b.padding) == ("beep", 0.1)
    assert c.replace_with == tmp_path / "clips" / "gosh.wav"


def test_unknown_action_raises(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("rules:\n  - words: [a]\n    remove_index: 0\n    action: bleep\n")
    with pytest.raises(ValueError, match="unknown action"):
        load_rules(path)


def test_replace_without_clip_raises(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("rules:\n  - words: [a]\n    remove_index: 0\n    action: replace\n")
    with pytest.raises(ValueError, match="replace_with"):
        load_rules(path)


def test_replace_can_use_default_clip(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text(
        "defaults:\n  replace_with: /clips/gosh.wav\n"
        "rules:\n  - words: [a]\n    remove_index: 0\n    action: replace\n"
    )
    assert load_rules(path).rules[0].replace_with is None


def test_beep_settings_load_and_validate(tmp_path):
    path = tmp_path / "rules.yaml"
    path.write_text("defaults:\n  beep: {waveform: triangle, frequency: 600, volume: 0.5}\nrules: []\n")
    beep = load_rules(path).defaults.beep
    assert (beep.waveform, beep.frequency, beep.volume) == ("triangle", 600.0, 0.5)
    path.write_text("defaults:\n  beep: {waveform: chirp}\nrules: []\n")
    with pytest.raises(ValueError, match="waveform"):
        load_rules(path)
