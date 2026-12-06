"""One-off: re-align specific fused word tokens (e.g. "heckdarn") into
their separate parts (e.g. "heck" + "darn") using WhisperX's forced
alignment model against short audio clips around each occurrence.

This does NOT re-run ASR/transcription — it takes words WhisperX already
recognized as a single fused token, splits the token's TEXT into the
parts it's made of, and asks the alignment model (a wav2vec2 phoneme
model) to find real per-word timestamps for that split text against the
actual audio. This is genuine acoustic alignment, not a guess.

Pass a JSON file mapping each exact fused token (lowercase) to how it
should be split, space-separated, e.g. {"heckdarn": "heck darn"}, as the
4th argument. The GUI's "Fused Words" editor and "Split Fused Words..."
button do this, sourcing it from a rules file's `fused_words:` section.

Usage:
    whisperx-env/bin/python scripts/split_fused_words.py <audio> <transcript.json> <output.json> <fused_words.json>
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

import torch
import whisperx


def load_fused_words(path: str) -> dict[str, str]:
    data = json.loads(Path(path).read_text())
    return {str(k).lower(): str(v) for k, v in data.items()}


_OUTER_PUNCTUATION = re.compile(r"^\W+|\W+$")


def normalize(raw: str) -> str:
    return _OUTER_PUNCTUATION.sub("", raw.lower())


def split_word_preserving_punctuation(raw: str, replacement: str) -> tuple[str, str]:
    match = re.match(r"^(\W*)(.*?)(\W*)$", raw, re.DOTALL)
    lead, core, trail = match.groups()
    first, second = replacement.split(" ", 1)
    if core[:1].isupper():
        first = first[0].upper() + first[1:]
    return lead + first, second + trail


def extract_clip(audio_path: Path, start: float, duration: float, out_path: Path) -> None:
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-v",
            "error",
            "-ss",
            f"{start:.6f}",
            "-i",
            str(audio_path),
            "-t",
            f"{duration:.6f}",
            "-ar",
            "16000",
            "-ac",
            "1",
            "-f",
            "wav",
            str(out_path),
        ],
        check=True,
    )


def main() -> int:
    audio_path = Path(sys.argv[1])
    transcript_path = Path(sys.argv[2])
    output_path = Path(sys.argv[3])
    fused_words = load_fused_words(sys.argv[4])

    data = json.loads(transcript_path.read_text())

    device = "cuda" if torch.cuda.is_available() else "cpu"
    align_model, align_metadata = whisperx.load_align_model(language_code="en", device=device)

    clip_path = Path("/tmp/split_fused_words_clip.wav")
    pad = 0.4
    modified_segments = 0
    modified_words = 0

    for segment in data.get("segments", []):
        words = segment.get("words", [])
        fused_indices = [i for i, w in enumerate(words) if normalize(w.get("word", "")) in fused_words]
        if not fused_indices:
            continue

        timed = [w for w in words if w.get("start") is not None and w.get("end") is not None]
        if not timed:
            continue
        seg_start = timed[0]["start"]
        seg_end = timed[-1]["end"]
        clip_start = max(0.0, seg_start - pad)
        clip_duration = (seg_end - seg_start) + 2 * pad

        raw_tokens: list[str] = []
        for w in words:
            raw = w.get("word", "")
            key = normalize(raw)
            if key in fused_words:
                first, second = split_word_preserving_punctuation(raw, fused_words[key])
                raw_tokens.append(first)
                raw_tokens.append(second)
            else:
                raw_tokens.append(raw)
        text = " ".join(raw_tokens)

        extract_clip(audio_path, clip_start, clip_duration, clip_path)
        audio = whisperx.load_audio(str(clip_path))
        result = whisperx.align(
            [{"start": 0.0, "end": clip_duration, "text": text}],
            align_model,
            align_metadata,
            audio,
            device,
        )
        new_words = result["segments"][0]["words"]
        for w in new_words:
            if "start" in w:
                w["start"] = round(w["start"] + clip_start, 3)
            if "end" in w:
                w["end"] = round(w["end"] + clip_start, 3)

        segment["words"] = new_words
        segment["text"] = text
        modified_segments += 1
        modified_words += len(fused_indices)
        print(f"[{seg_start:.2f}] {text!r}")

    clip_path.unlink(missing_ok=True)
    output_path.write_text(json.dumps(data))
    print(f"\n{modified_words} fused word(s) split across {modified_segments} segment(s) -> {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
