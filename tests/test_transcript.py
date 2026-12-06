from pathlib import Path

from bowdler.transcript import load_transcript, normalize_word, timestamped_words

FIXTURES = Path(__file__).parent / "fixtures"


def test_normalize_word_lowercases_and_strips_outer_punctuation():
    assert normalize_word("Oreo,") == "oreo"
    assert normalize_word('"Cookie"') == "cookie"


def test_normalize_word_strips_possessive():
    assert normalize_word("word's") == "word"
    assert normalize_word("Oreo’s") == "oreo"


def test_normalize_word_keeps_internal_punctuation():
    assert normalize_word("don't") == "don't"
    assert normalize_word("bad-word") == "bad-word"


def test_load_transcript_flattens_segments_and_keeps_raw_text():
    words = load_transcript(FIXTURES / "sample_transcript.json")
    assert [w.raw for w in words] == ["He", "grabbed", "an", "Oreo", "cookie", "and", "23", "apples."]


def test_load_transcript_missing_timestamps_become_none():
    words = load_transcript(FIXTURES / "sample_transcript.json")
    numeral = next(w for w in words if w.raw == "23")
    assert numeral.start is None
    assert numeral.end is None


def test_timestamped_words_drops_untimed_entries():
    words = load_transcript(FIXTURES / "sample_transcript.json")
    filtered = timestamped_words(words)
    assert "23" not in [w.raw for w in filtered]
    assert all(w.start is not None and w.end is not None for w in filtered)
