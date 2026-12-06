# bowdler

Remove or mute specific words in an audiobook, using a WhisperX word-level
transcript to find them and ffmpeg to cut or mute them. See `plan.md` for the
full pipeline (Steps 1-3: system setup and transcription; Step 6: Jellyfin).
This package implements Step 4 (the processing script) plus a project-local
setup for Step 2-3's transcription. A desktop GUI (see below) wraps the same
CLI — everything in this README works from the command line regardless.

## Install

On Arch Linux (installs its packages with pacman, so it asks for sudo):

```bash
git clone https://github.com/mmzim05/bowdler.git
cd bowdler
./install.sh
```

This puts the app in `~/.local/share/bowdler`, adds `bowdler` and
`bowdler-gui` to `~/.local/bin`, and adds a desktop entry, so bowdler
starts from your app launcher. Set `SKIP_WHISPERX=1` to skip the large
WhisperX/torch install if you only filter with existing transcripts.

**AppImage:** each release also carries `Bowdler-<version>-x86_64.AppImage`.
Download it, `chmod +x` it and run it. It bundles Python and the app, and
uses the host's GTK, WebKitGTK (`webkit2gtk-4.1`) and `ffmpeg`. Your rules
file and the WhisperX environment live in `~/.local/share/bowdler` (set
`BOWDLER_HOME` to move them). Create the WhisperX environment once with
`Bowdler.AppImage --setup-whisperx`; run the command line with
`Bowdler.AppImage --cli ...`. The in-app updater replaces the AppImage
file itself. Build one with `scripts/build-appimage.sh` (needs
`appimagetool`).

**Rules:** the app starts with `rules/blasphemy-filter.yaml` in its install
folder (or in `BOWDLER_HOME`) if it exists. That file is your own word list and is not part of the
repository: copy `rules/rules.example.yaml` to that name and edit it, or
build one in the Rules tab.

**Updates:** the app checks GitHub releases on start. When there is a newer
one, the button in the top right reads "Update to vX.Y.Z"; click it, then
"Restart to finish". Updates need the `gh` CLI signed in (`gh auth login`),
replace only the program files, and never touch your rules. A copy run from
a git checkout updates with `git pull` instead. Maintainers publish a
release with `scripts/release.sh`.

## GUI

```bash
uv run bowdler-gui        # or: ./run_gui.sh
```

A native desktop window (via [pywebview](https://pywebview.flowrl.com/),
backed by WebKitGTK on Linux) rendering a real HTML/CSS/JS interface — not
a browser tab, but modern-looking and fully custom-styled (dark theme,
rounded cards, smooth transitions), which a plain Tkinter UI can't do.
The Python side (`src/bowdler/gui/api.py`) is a thin `js_api`
wrapper that runs the exact same CLI commands documented below as
subprocesses (`python -m bowdler.cli ...` and the WhisperX venv's
`whisperx`), streaming their output live into the page — it never calls
pipeline internals directly, so the CLI itself is unaffected by anything
GUI-related. Frontend source: `src/bowdler/gui/web/`.

**Run tab:** audiobook/transcript/rules/output fields, an Action toggle
(Per rule, or force everything to Cut/Mute/Beep), Verify/Auto-fix checkboxes,
Transcribe/Inspect/Dry Run/Run buttons, a live progress bar, and a log.
Picking an audiobook auto-fills Output (`<name>-clean.<ext>` next to the
source, overwriting whatever was there before) and, if a
`transcripts/<name>.json` already exists next to it, Transcript too.
Transcribing writes to a `transcripts/` folder next to the audiobook and
auto-fills Transcript when done. Run and Dry Run are one click from
audiobook to output: if Transcript is empty they transcribe first, then
split fused words, then filter. The Transcribe button is still there for
transcribing on its own. With **Verify** on, Run then checks the output
(see "6. Verify" below), and with **Auto-fix** on it filters once more
with whatever the check found, then checks again and only reports.

**Rules tab:** a card-based editor for the same rules YAML described
above — no hand-written YAML needed. Rules file defaults to
`rules/blasphemy-filter.yaml` on startup if present. Each rule is its own
card: a name field, an Action toggle (Default/Cut/Mute/Beep/Replace, with
a clip picker for Replace) and optional padding override, one row per word position (a single word,
`comma, separated, variants`, or `*` for "any word"), a radio button
marking which position actually gets removed, "+ Add word" to extend the
phrase, and a Delete button — "+ Add Rule" adds a new blank card. **Save**
writes the file at the path shown at the top (prompts for a path if
empty); **Load**/**New** re-read a file or start a fresh one. The
**Rules file** path here is the same field as the Run tab's, so whatever
you save is immediately what Dry Run/Run will use. Note: saving
regenerates the YAML from scratch, so it won't preserve comments from a
hand-edited file (like the ones in `rules/rules.example.yaml`) — edit the
YAML directly instead if that matters.

### GUI dependencies (Linux)

pywebview's GTK backend needs PyGObject bound to WebKit2, which aren't
pulled in as ordinary pip wheels — they compile against system libraries:

```bash
sudo pacman -S webkit2gtk-4.1 gtk3 cairo   # if not already installed
uv sync                                     # builds pygobject/pycairo against them
```

## Dependencies

- **`ffmpeg` / `ffprobe`** — does the actual audio cutting/muting/re-encoding.
  `sudo pacman -S ffmpeg`.
- **`uv`** — manages both Python environments this project uses (the CLI's own,
  and a separate one for WhisperX). `sudo pacman -S uv`.
- **Python 3.10+** for the `bowdler` CLI itself. Dependencies: `pyyaml`
  (`pytest` for running the test suite). `uv` will fetch an interpreter for
  you if needed — no system Python version requirement.
- **Python 3.12 + WhisperX (+ torch)**, transcription only — kept in a
  project-local venv (`whisperx-env/`), *not* installed system-wide. Deleting
  this project directory removes it entirely (the only system-wide install is
  the `uv` binary above, which is just a package manager).
- **NVIDIA GPU + driver** (`nvidia-smi` working) — WhisperX runs on CPU
  without one, but far slower. No separate `cuda`/`cudnn` pacman packages are
  needed; the pip-installed `torch` wheel bundles the CUDA runtime it needs.

## Setup

### bowdler itself

```bash
uv sync                       # creates .venv/ and installs pyyaml + pytest
uv run pytest                 # run the test suite
```

(Equivalently: `python3 -m venv .venv && source .venv/bin/activate && pip install -e . pytest`.)

### WhisperX (transcription only, project-local)

```bash
uv python install 3.12
uv venv --python 3.12 whisperx-env
uv pip install --python whisperx-env/bin/python whisperx

# confirm GPU support:
whisperx-env/bin/python -c "import torch; print(torch.cuda.is_available())"
```

If you hit `libcudnn`/`libcublas` errors, add the pip-installed `nvidia` cudnn
and cublas lib directories to `LD_LIBRARY_PATH` (see `plan.md` Step 2).

## 1. Transcribe

```bash
whisperx-env/bin/whisperx book.m4b --model large-v3 --compute_type float16 \
  --batch_size 16 --language en --output_format json --output_dir transcripts
```

Produces `transcripts/book.json`. Transcribe once and reuse the JSON — only
re-run this when you don't already have a transcript for the file.

## 2. Find out what to target

```bash
uv run bowdler inspect transcripts/book.json --search oreo
```

Prints every occurrence of the word/substring in the transcript with
surrounding context and its timestamp, using the exact as-transcribed
spelling/casing WhisperX produced — this is how you find out what variants
to list in a rule before writing one.

## 3. Write rules

Copy `rules/rules.example.yaml` and edit it — it holds only the words/phrases to
remove and the cut/mute defaults, not any file paths, so one rules file
is reusable across every audiobook you run it against.

```yaml
defaults:
  mode: cut              # cut | mute | beep | replace — for rules with no action
  replace_with: clips/gosh.wav  # optional default clip for 'replace' rules
  beep:                   # optional; these are the defaults
    waveform: sine        # sine | square | triangle | sawtooth
    frequency: 1000       # pitch in Hz
    volume: 1.0           # 1.0 is about speech level
  padding:
    cut: 0.03             # seconds of extra audio trimmed around each cut
    mute: 0.05            # ...around each mute, beep, or replacement

rules:
  - name: oreo-cookie      # optional; used in match logs. Defaults to the
                           # first variant of each position, joined by "/"
    words:
      - oreo                       # position 0: bare string = one variant
      - [cookie, cookies]          # position 1: list = multiple variants
    remove_index: 0               # which position actually gets cut/muted
    action: beep                  # optional: cut | mute | beep | replace
    padding: 0.08                 # optional: overrides the default padding
  - words: [badword]
    remove_index: 0
    action: replace
    replace_with: clips/gosh.wav  # relative paths are from the rules file
```

**Actions:** `cut` removes the word (the book gets shorter), `mute`
silences it, `beep` plays a tone over it (shape, pitch, and volume set by
`defaults.beep`; the Rules tab has a Preview button), and `replace` plays a
clip of your own instead, at the clip's full length. Each rule can pick
its own; rules without one use `defaults.mode`. `--mode` on the CLI (the
Run tab's Cut/Mute/Beep toggle) forces every rule to one action. If
neighbouring words with different actions overlap after padding, the
stronger action wins for the whole span (cut > replace > beep > mute).
Chapters are shifted to match whenever cuts or replacements change the
book's length.

**How a rule works:** `words` is a sequence of positions that must appear
*in a row* for the rule to fire; `remove_index` says which one of those
positions is the one that actually gets removed — the rest are just
context needed to trigger the match, and are left untouched.

- **Single-word rule** (`words` has one entry): matches — and removes —
  that word everywhere it appears.
- **Phrase rule** (`words` has 2+ entries): only fires when the whole
  sequence appears in order, back-to-back. E.g. `words: [oreo, cookie]`,
  `remove_index: 0` removes "Oreo" only when immediately followed by
  "cookie"/"cookies" — a standalone "Oreo" elsewhere is untouched.
- **Variants per position**: give a list instead of a bare string
  (`[cookie, cookies]`, or `[darn, darned, darnit]`) to accept several
  spellings/forms at that position — useful for plurals, misspellings, or
  words WhisperX transcribes inconsistently. Variants at different
  positions combine as a cross-product, not paired whole-phrase variants.
- **Wildcard position** (`"*"`): matches any single word, useful for
  "word A ... word B with something unpredictable in between", e.g.
  `words: [heck, "*", darn]` catches "Heck blessed darn it" — only "Heck"
  is removed (via `remove_index: 0`); the word in between and "darn" both
  stay. `remove_index` can't point at a wildcard position.
- Matching is always case-insensitive and ignores outer punctuation and a
  trailing possessive `'s` (comparison-only — the original text/casing is
  always what's logged and what's cut/muted).

Use `uv run bowdler inspect ...` (step 2 above) to find the exact
spellings/variants you need before writing a rule, and the dry run (step
4 below) to see exactly what a rule set actually matches before running
it for real.

### Fused/compound words

WhisperX sometimes transcribes a spoken phrase as one merged token
instead of separate words — e.g. "heck darn it" as literally `heckdarn`.
Since editing only works at the word level, a rule can't remove just part
of a single token: cutting `heckdarn` as one word would remove "darn"
along with "heck".

If that matters (you want to keep the rest of a fused word while cutting
just part of it), `scripts/split_fused_words.py` can genuinely fix this
— it re-runs WhisperX's forced-alignment model (not full transcription)
against a short clip around each fused occurrence, using a manually
split version of the text, to get real per-word timestamps for the
pieces:

```bash
whisperx-env/bin/python scripts/split_fused_words.py \
  book.m4b transcripts/book.json transcripts/book.split.json fused.json
```

The fourth argument is a JSON file mapping each fused token to its split
form, e.g. `{"heckdarn": "heck darn"}`; the GUI builds it from the
`fused_words:` section of your rules file. Use the resulting
`book.split.json` as `--transcript` for `run`/`inspect` instead of the
original — ordinary phrase rules (e.g. `words: [heck, darn]`) then work on
what used to be fused words too. Note WhisperX's aligner will sometimes
further expand a word like "darnit" into "darn"+"it" on its own and
sometimes won't — include all the forms you care about as variants (e.g.
`[darn, darned, darnit]`) to cover both cases.

## 4. Dry run

```bash
uv run bowdler run --audio book.m4b --transcript transcripts/book.json \
  --rules rules.yaml --output /tmp/clean.m4b --dry-run
```

Runs matching and logs every match (timestamp, matched text, context)
without touching ffmpeg or the audio file — iterate on your rules against
this output before paying for a real encode.

## 5. Run for real

```bash
uv run bowdler run --audio book.m4b --transcript transcripts/book.json \
  --rules rules.yaml --mode cut
```

`--output` is optional — omit it and the cleaned file is written next to
the source as `<name>-clean.<ext>` (e.g. `book.m4b` → `book-clean.m4b`);
pass `--output` to pick a different path instead. Either way, the source
audio is never overwritten.

Add `--keep-intermediate` to keep the generated ffmpeg filter-script, the
shifted chapters file (cut mode), and the audio-only intermediate (before
cover art is reattached) next to the output for inspection.

While it runs you'll see a live progress bar per step:

```
Step 1/3: Matching transcript against rules ...
12 match(es) across 12 range(s) (cut mode)
  [00:03:01.294 - 00:03:01.554] 'Molly' (rule: molly) - Through her bedroom wall, [Molly] can hear her foster
  ...
Step 2/3: Filtering & encoding audio: [########----------------------]  26.4%  02:12:03/08:18:49  elapsed 00:09:52  eta 00:27:32
Step 3/3: Reattaching cover art & metadata: [##############################] 100.0%  ...
```

Step 2 is the slow one when it re-encodes; step 3 is a fast lossless
remux that reattaches cover art.

**Cut-only runs on `.m4b`/`.m4a` AAC audio are not re-encoded.** Step 2
reads "Cutting audio (no re-encode)": the source's AAC packets are copied
unchanged and the kept spans are spliced together, so the sound, bitrate
and sample rate stay exactly as in the original, and a whole book takes
under a minute. Each cut is widened outward to the next packet boundary
(1024 samples, about 46 ms at 22.05 kHz) so no part of a filtered word is
left behind. Only the packet at each splice decodes differently. Runs
with mute, beep or replace edits, mp3 files, and `--reencode` use the
slower re-encode, which also makes cut mode scale worse with match count.

## 6. Verify

The first pass can only remove what the transcript says is there, at the
times it says. Two things slip through: a word the transcript misheard
(so no rule matched it), and the tail end of a word whose timestamp ended
a little early (a short leftover sound right at an edit). Verify catches
both by transcribing the *output* and comparing it with the original:

```bash
uv run bowdler run ... --edits-out transcripts/book-clean.edits.json
whisperx-env/bin/whisperx book-clean.m4b ... --output_dir transcripts
uv run bowdler verify --edits transcripts/book-clean.edits.json \
  --output-transcript transcripts/book-clean.json --fixes-out transcripts/book-clean.fixes.json
uv run bowdler run ... --fixes transcripts/book-clean.fixes.json
```

It reports, with source-book timestamps:

- **LEAK**: a rule still matches in the output. Fixed by filtering that
  spot with the rule's action.
- **FRAGMENT**: a short (< 0.8s) unexpected sound right next to an edit.
  Fixed by extending that edit over it.
- **CLIPPED?**: a word next to an edit that's missing from the output,
  i.e. the edit probably took part of a neighbour. Report only; lower that
  rule's padding if it's real.
- **CHANGED?**: words near an edit that came out different. Usually just
  WhisperX hearing them differently the second time; report only.

`--fixes` adds the fixes as extra ranges on a fresh render from the
source. The GUI's Run does all of this when Verify/Auto-fix are on (the
sidecar files go in a `transcripts/` folder next to the output). A fragment
WhisperX doesn't transcribe at all can't be caught this way; raise that
rule's padding instead.

## License

MIT, see `LICENSE`.
