from bowdler.gui.progress import extract_percent, extract_progress_label, extract_whisperx_progress


def test_extract_percent_from_progress_bar_line():
    line = "Step 2/3: Filtering & encoding audio: [####------]  42.3%  00:01:00/00:02:00  elapsed 00:00:05  eta 00:00:07"
    assert extract_percent(line) == 42.3


def test_extract_percent_returns_none_when_absent():
    assert extract_percent("12 match(es) across 12 range(s) (cut mode)") is None


def test_extract_progress_label_strips_bar_and_trailing_colon():
    line = "Step 2/3: Filtering & encoding audio: [####------]  42.3%  00:01:00/00:02:00"
    assert extract_progress_label(line) == "Step 2/3: Filtering & encoding audio"


def test_extract_whisperx_progress_computes_fraction_of_total_duration():
    line = "Transcript: [30.0 --> 60.0]  some transcribed text here"
    assert extract_whisperx_progress(line, total_duration=120.0) == 50.0


def test_extract_whisperx_progress_clamps_to_100():
    line = "Transcript: [100.0 --> 200.0]  trailing text"
    assert extract_whisperx_progress(line, total_duration=120.0) == 100.0


def test_extract_whisperx_progress_none_without_match():
    assert extract_whisperx_progress("Performing alignment...", total_duration=120.0) is None


def test_extract_whisperx_progress_none_with_zero_duration():
    line = "Transcript: [30.0 --> 60.0]  text"
    assert extract_whisperx_progress(line, total_duration=0.0) is None
