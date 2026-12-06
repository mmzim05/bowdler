"""End-to-end pipeline test against real ffmpeg, using a synthetic tone.

Skipped automatically if ffmpeg isn't on PATH.
"""

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from bowdler.ffprobe import probe
from bowdler.pipeline import PipelineConfig, run

pytestmark = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg not installed")


def _make_source(path: Path, duration: float = 6.0) -> None:
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", f"sine=frequency=440:duration={duration}",
            "-c:a", "aac", "-b:a", "128k", "-f", "ipod", str(path),
        ],
        check=True,
        capture_output=True,
    )


def _make_transcript(path: Path) -> None:
    data = {
        "segments": [
            {
                "start": 0.0,
                "end": 6.0,
                "words": [{"word": "badword", "start": 2.0, "end": 2.5}],
            }
        ]
    }
    path.write_text(json.dumps(data))


def _make_rules(path: Path) -> None:
    path.write_text(
        "defaults:\n"
        "  mode: mute\n"
        "  padding:\n"
        "    cut: 0.0\n"
        "    mute: 0.0\n"
        "rules:\n"
        "  - words: [badword]\n"
        "    remove_index: 0\n"
    )


def _setup(tmp_path):
    source = tmp_path / "source.m4b"
    _make_source(source)
    transcript = tmp_path / "transcript.json"
    _make_transcript(transcript)
    rules = tmp_path / "rules.yaml"
    _make_rules(rules)
    return source, transcript, rules


def test_mute_mode_preserves_duration(tmp_path):
    source, transcript, rules = _setup(tmp_path)
    output = tmp_path / "clean.m4b"

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, mode="mute"))

    assert probe(output).duration == pytest.approx(probe(source).duration, abs=0.1)


def test_cut_mode_shortens_duration_by_removed_amount(tmp_path):
    source, transcript, rules = _setup(tmp_path)
    output = tmp_path / "clean.m4b"

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, mode="cut"))

    original = probe(source).duration
    edited = probe(output).duration
    assert edited < original
    assert (original - edited) == pytest.approx(0.5, abs=0.1)


def _write_mixed_inputs(tmp_path):
    """Three words, each with its own action; the replacement clip is used twice."""
    clip = tmp_path / "gosh.wav"
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", "sine=frequency=220:duration=0.8:sample_rate=16000", str(clip)],
        check=True,
        capture_output=True,
    )
    transcript = tmp_path / "transcript.json"
    transcript.write_text(json.dumps({"segments": [{"words": [
        {"word": "alpha", "start": 1.0, "end": 1.5},
        {"word": "bravo", "start": 2.5, "end": 3.0},
        {"word": "charlie", "start": 4.0, "end": 4.5},
        {"word": "bravo", "start": 5.0, "end": 5.5},
    ]}]}))
    rules = tmp_path / "rules.yaml"
    rules.write_text(
        "defaults:\n  mode: cut\n  padding:\n    cut: 0.0\n    mute: 0.0\n"
        "rules:\n"
        "  - words: [alpha]\n    remove_index: 0\n    action: beep\n"
        "  - words: [bravo]\n    remove_index: 0\n    action: replace\n    replace_with: gosh.wav\n"
        "  - words: [charlie]\n    remove_index: 0\n"
    )
    return transcript, rules


def test_mixed_actions_render_with_expected_duration(tmp_path):
    source = tmp_path / "source.m4b"
    _make_source(source)
    transcript, rules = _write_mixed_inputs(tmp_path)
    output = tmp_path / "clean.m4b"
    edits = tmp_path / "edits.json"

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, edits_out=edits))

    # beep keeps length, each replace swaps 0.5s for 0.8s, the cut drops 0.5s
    expected = probe(source).duration + 2 * 0.3 - 0.5
    assert probe(output).duration == pytest.approx(expected, abs=0.1)
    assert json.loads(edits.read_text())["edits"][-1]["action"] == "replace"


def test_fixes_file_adds_ranges(tmp_path):
    source, transcript, rules = _setup(tmp_path)
    output = tmp_path / "clean.m4b"
    fixes = tmp_path / "fixes.json"
    fixes.write_text(json.dumps({"fixes": [
        {"kind": "fragment", "start": 4.0, "end": 4.5, "matched_text": "st", "rule_name": "x", "action": "cut", "padding": 0.0}
    ]}))

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, mode=None, fixes=fixes))

    # rules default is mute (keeps length); the fix is a 0.5s cut
    assert probe(source).duration - probe(output).duration == pytest.approx(0.5, abs=0.1)


@pytest.mark.parametrize("waveform", ["sine", "square", "triangle", "sawtooth"])
def test_every_beep_waveform_renders_at_its_pitch(tmp_path, waveform):
    from bowdler.render import beep_expression
    from bowdler.rules import Beep

    out = tmp_path / "beep.wav"
    expr = beep_expression(Beep(waveform, 500, 1.0))
    subprocess.run(
        ["ffmpeg", "-y", "-f", "lavfi", "-i", f"aevalsrc=exprs={expr}:sample_rate=44100:duration=1", str(out)],
        check=True,
        capture_output=True,
    )
    stats = subprocess.run(
        ["ffmpeg", "-i", str(out), "-af", "astats=measure_perchannel=Zero_crossings_rate+Peak_level", "-f", "null", "-"],
        capture_output=True,
        text=True,
    ).stderr
    # 500 Hz crosses zero ~1000 times a second: rate ~ 1000/44100
    rate = float(stats.split("Zero crossings rate:")[1].split()[0])
    assert rate == pytest.approx(1000 / 44100, rel=0.1)


def _packet_checksums(path: Path) -> list[str]:
    out = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a", "-c", "copy", "-f", "framecrc", "-"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return [line.split()[-1] for line in out.splitlines() if line and not line.startswith("#")]


def test_cut_mode_copies_audio_packets_without_reencoding(tmp_path):
    source, transcript, rules = _setup(tmp_path)
    output = tmp_path / "clean.m4b"

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, mode="cut"))

    kept = _packet_checksums(output)
    original = _packet_checksums(source)
    assert set(kept) <= set(original)
    assert len(kept) < len(original)


def test_reencode_flag_changes_the_audio_packets(tmp_path):
    source, transcript, rules = _setup(tmp_path)
    output = tmp_path / "clean.m4b"

    run(PipelineConfig(audio=source, transcript=transcript, rules=rules, output=output, mode="cut", reencode=True))

    assert not set(_packet_checksums(output)) <= set(_packet_checksums(source))
