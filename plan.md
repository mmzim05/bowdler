# Audiobook Word Removal Plan (Arch Linux, RTX 4080 Super)

## Goal

Remove or mute specific words in an audiobook, leaving the rest of the audio as close to the original as possible.

Pipeline: **transcribe with word timestamps -> match target words/phrases -> remove or mute those ranges -> add to Jellyfin.**

## Requirements

1. **Word-level timestamps** from a self-hosted model (WhisperX, `large-v3`, fp16 on the GPU).
2. **Phrase-aware rules.** Each rule is a word sequence plus which word in it to remove.
   - Example: rule `oreo cookie`, remove word 1 -> "oreo" is removed only when followed by "cookie". A standalone "oreo" is left alone.
   - A single-word rule removes that word everywhere.
3. **Two modes, switchable by a setting:**
   - **Cut:** delete the word and close the gap so the audio flows as if the word was never there.
   - **Mute:** silence the word and keep the timing unchanged.
4. **Matching normalization:** case-insensitive, ignore punctuation, handle possessives (`word's`), and allow listing variants/plurals per rule.
5. **Padding** around each word, configurable (default about 0.03 s for cut, 0.05 s for mute). Lower it if neighbouring words get clipped, raise it if the target leaks through.
6. **Merge overlapping or adjacent ranges** before processing.
7. **Skip words with missing timestamps** (Whisper sometimes omits them for numerals).
8. **Quality:** single-pass re-encode. Match the original bitrate with a 128k minimum. MP3 uses `libmp3lame`; `.m4b`/`.m4a` uses `aac`. No audible loss is acceptable.
9. **Metadata:** carry over tags and cover art.
10. **Chapters:**
    - Mute mode: keep chapters as-is.
    - Cut mode: shift every chapter timestamp earlier by the total removed duration before it. Chapters must still land on the right spot.
11. **Output:** write a new file (e.g. `clean.mp3` / `clean.m4b`) and never overwrite the original.
12. **Log:** print the match count and each removed range (start/end, matched text with a little context) so results can be spot-checked.
13. **Large jobs:** a 10+ hour book with hundreds of matches must work. Use file-based filter scripts, not command-line arguments.

## Step 1: System packages (Arch)

- Install `nvidia`, `nvidia-utils`, `cuda`, `cudnn`, `ffmpeg`, `uv` with pacman.
- Reboot after a fresh NVIDIA driver install and confirm `nvidia-smi` works.

## Step 2: WhisperX environment

- Create a project folder and a `uv` venv pinned to **Python 3.12** (Arch's system Python is too new for some ML packages).
- Install `whisperx` into the venv.
- Confirm `torch.cuda.is_available()` returns `True`.
- If `libcudnn` / `libcublas` errors appear, add the pip-installed `nvidia` cudnn and cublas lib directories to `LD_LIBRARY_PATH`.
- Fallback: run everything in Docker with `nvidia-container-toolkit` and `--gpus all`.

## Step 3: Transcribe

- Run WhisperX with model `large-v3`, compute type `float16`, batch size 16 (drop to 8 on out-of-memory), language `en`, JSON output.
- Output is a JSON with segments -> words, each with `start` and `end` in seconds.
- Expect roughly 20-50x real-time (10-hour book takes about 15-30 minutes).
- Transcribe once and reuse the JSON. Only re-run the next step when the rules change.

## Step 4: Processing script (to be written by Claude Code)

Build a script that implements the Requirements above.

- **Inputs:** source audio, WhisperX JSON, rule list, mode, padding.
- **Cut mode:** build an FFmpeg filter graph that keeps everything except the target ranges (trim each kept segment, reset timestamps, concatenate) and drop or remap chapters as in requirement 10.
- **Mute mode:** build an FFmpeg volume filter that zeroes the audio inside each range.
- Write the filter to a file and pass it to FFmpeg.

## Step 5: Verify

1. Listen to 3-5 edits from the log in the output file.
2. Cut mode: check that the join sounds natural and neighbouring words aren't clipped.
3. Mute mode: check that no part of the word leaks through.
4. Check the final minutes against the original to confirm there is no drift.
5. Check chapter positions in a player.
6. Search the transcript for phonetic misspellings of the target words and add them as rule variants if any are missing.
7. Cutting mid-sentence can sound abrupt because surrounding pauses are kept. If that bothers you, trim a little of the adjacent silence at each cut.

## Step 6: Jellyfin

1. Keep the original as a backup outside the library.
2. Add the clean file to the audiobook library, replacing the original or as `Book Title (Clean)`.
3. Rescan the library.
4. Jellyfin has no built-in word skip/mute feature, so the edited file is the only route.

## Notes

- Ollama and LM Studio can't do this because they don't run speech-to-text models. WhisperX is the right tool.
- For multiple files or chapters, run Steps 3-4 per file.
