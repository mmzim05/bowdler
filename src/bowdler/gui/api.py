"""The JS-callable API object exposed to the web UI via pywebview's
`js_api`. Every method here runs synchronously except the job starters,
which kick off a background subprocess and return immediately; progress
is pushed to the page via `window.evaluate_js` calls to global JS
functions (onProgress/onLog/onDone) defined in web/app.js.

Wraps the existing CLI (`python -m bowdler.cli ...`) and the
project-local WhisperX venv as subprocesses. Nothing here imports
pipeline internals directly, so `bowdler` on the command line
keeps working exactly as before.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import webview

from .. import __version__, update
from . import jobs
from .progress import extract_percent, extract_progress_label, extract_whisperx_progress
from .rules_editor import load_rules_document, new_rules_document, save_rules_document, validate_rule

PROJECT_ROOT = Path(__file__).resolve().parents[3]
# Code lives in PROJECT_ROOT; the rules and the WhisperX env belong to the
# user. They sit next to the code unless BOWDLER_HOME says otherwise (the
# AppImage's code is read-only).
DATA_ROOT = Path(os.environ.get("BOWDLER_HOME", PROJECT_ROOT))
WHISPERX_PYTHON = DATA_ROOT / "whisperx-env" / "bin" / "python"
SPLIT_FUSED_WORDS_SCRIPT = PROJECT_ROOT / "scripts" / "split_fused_words.py"
DEFAULT_RULES = DATA_ROOT / "rules" / "blasphemy-filter.yaml"

AUDIO_FILETYPES = ("Audio (*.m4b;*.m4a;*.mp3)", "All files (*.*)")
JSON_FILETYPES = ("JSON (*.json)", "All files (*.*)")
YAML_FILETYPES = ("YAML (*.yaml;*.yml)", "All files (*.*)")
CLIP_FILETYPES = ("Audio (*.wav;*.mp3;*.m4a;*.ogg;*.flac)", "All files (*.*)")


def whisperx_device() -> str:
    """"cuda" if the WhisperX venv's torch can use a GPU, else "cpu"."""
    try:
        out = subprocess.run(
            [str(WHISPERX_PYTHON), "-c", "import torch; print(torch.cuda.is_available())"],
            capture_output=True,
            text=True,
            timeout=60,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return "cpu"
    return "cuda" if out == "True" else "cpu"


def default_output_path(audio_path: Path) -> Path:
    return audio_path.with_stem(audio_path.stem + "-clean")


def probe_duration(audio_path: Path) -> float:
    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        return float(result.stdout.strip())
    except Exception:
        return 0.0


class Api:
    def __init__(self) -> None:
        self.window: webview.Window | None = None
        self._process: subprocess.Popen | None = None
        self._current_job: str | None = None
        self._audio_duration = 0.0

    def bind(self, window: webview.Window) -> None:
        self.window = window

    def _emit(self, fn: str, *args: object) -> None:
        if self.window is None:
            return
        payload = ", ".join(json.dumps(a) for a in args)
        self.window.evaluate_js(f"{fn}({payload})")

    # --- startup info ---

    def get_default_rules_path(self) -> str:
        return str(DEFAULT_RULES) if DEFAULT_RULES.exists() else ""

    def whisperx_available(self) -> bool:
        return WHISPERX_PYTHON.exists()

    # --- updates ---

    def get_version(self) -> dict:
        return {
            "version": __version__,
            "kind": update.kind(PROJECT_ROOT),
        }

    def check_update(self) -> dict:
        try:
            latest = update.latest()
        except update.UpdateError as error:
            return {"ok": False, "error": str(error)}
        return {
            "ok": True,
            "latest": latest,
            "newer": update.is_newer(latest, __version__),
        }

    def install_update(self, version: str) -> dict:
        if self._process is not None and self._process.poll() is None:
            return {"ok": False, "error": "Wait for the running job first."}
        try:
            update.install(version, PROJECT_ROOT)
        except update.UpdateError as error:
            return {"ok": False, "error": str(error)}
        return {"ok": True}

    def restart_app(self) -> dict:
        if self._process is not None and self._process.poll() is None:
            return {"ok": False, "error": "Wait for the running job first."}
        appimage = update.appimage_path()
        command = [str(appimage)] if appimage else [sys.executable, "-m", "bowdler.gui.app"]
        subprocess.Popen(
            command,
            cwd=PROJECT_ROOT,
            start_new_session=True,
        )
        self.window.destroy()
        return {"ok": True}

    # --- file pickers (native OS dialogs) ---

    def pick_audio(self) -> dict | None:
        result = self.window.create_file_dialog(webview.OPEN_DIALOG, file_types=AUDIO_FILETYPES)
        if not result:
            return None
        audio_path = Path(result[0])
        transcript_guess = audio_path.parent / "transcripts" / (audio_path.stem + ".json")
        return {
            "audio": str(audio_path),
            "output": str(default_output_path(audio_path)),
            "transcript": str(transcript_guess) if transcript_guess.exists() else "",
        }

    def pick_transcript(self) -> str | None:
        result = self.window.create_file_dialog(webview.OPEN_DIALOG, file_types=JSON_FILETYPES)
        return result[0] if result else None

    def pick_rules(self) -> str | None:
        result = self.window.create_file_dialog(webview.OPEN_DIALOG, file_types=YAML_FILETYPES)
        return result[0] if result else None

    def pick_clip(self) -> str | None:
        result = self.window.create_file_dialog(webview.OPEN_DIALOG, file_types=CLIP_FILETYPES)
        return result[0] if result else None

    def pick_output(self) -> str | None:
        result = self.window.create_file_dialog(webview.SAVE_DIALOG)
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    def pick_save_rules_path(self) -> str | None:
        result = self.window.create_file_dialog(webview.SAVE_DIALOG, file_types=("YAML (*.yaml)",))
        if not result:
            return None
        return result if isinstance(result, str) else result[0]

    # --- rules document CRUD ---

    def load_rules(self, path: str) -> dict:
        try:
            document = load_rules_document(path) if path else new_rules_document()
            return {"ok": True, "document": document}
        except Exception as exc:  # noqa: BLE001 - surfaced to the UI, not swallowed
            return {"ok": False, "error": str(exc)}

    def save_rules(self, path: str, document: dict) -> dict:
        try:
            default_clip = (document.get("defaults") or {}).get("replace_with")
            if (document.get("defaults") or {}).get("mode") == "replace" and not default_clip:
                return {"ok": False, "error": "Default mode 'replace' needs a default replace clip."}
            for rule in document.get("rules", []):
                error = validate_rule(rule, default_clip)
                if error:
                    label = rule.get("name") or "(unnamed rule)"
                    return {"ok": False, "error": f"{label}: {error}"}
            save_rules_document(document, path)
            return {"ok": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": str(exc)}

    # --- jobs ---

    def _start(self, job_name: str, command: list[str]) -> dict:
        if self._process is not None and self._process.poll() is None:
            return {"ok": False, "error": "A job is already running."}
        self._current_job = job_name

        def on_line(line: str) -> None:
            if job_name == "transcribe":
                percent = extract_whisperx_progress(line, self._audio_duration)
                if percent is not None:
                    self._emit("onProgress", percent, "Transcribing")
                    return
            else:
                percent = extract_percent(line)
                if percent is not None:
                    self._emit("onProgress", percent, extract_progress_label(line))
                    return
            self._emit("onLog", line)

        def on_done(returncode: int) -> None:
            self._emit("onDone", returncode, job_name)
            self._current_job = None

        self._process = jobs.stream_subprocess(command, on_line, on_done)
        return {"ok": True}

    def start_transcribe(self, audio_path: str) -> dict:
        if not WHISPERX_PYTHON.exists():
            return {
                "ok": False,
                "error": f"WhisperX not found at {WHISPERX_PYTHON}. Set up the project-local WhisperX "
                "venv first (see README.md's WhisperX setup section).",
            }
        audio = Path(audio_path)
        transcripts_dir = audio.parent / "transcripts"
        transcripts_dir.mkdir(parents=True, exist_ok=True)
        self._audio_duration = probe_duration(audio)
        transcript_path = transcripts_dir / (audio.stem + ".json")
        device = whisperx_device()
        command = [
            str(WHISPERX_PYTHON),
            "-m",
            "whisperx",
            str(audio),
            "--model",
            "large-v3",
            "--device",
            device,
            "--compute_type",
            "float16" if device == "cuda" else "int8",
            "--batch_size",
            "16",
            *([] if device == "cuda" else ["--threads", str(os.cpu_count() or 4)]),
            "--language",
            "en",
            "--output_format",
            "json",
            "--output_dir",
            str(transcripts_dir),
        ]
        result = self._start("transcribe", command)
        if result["ok"]:
            result["transcript_path"] = str(transcript_path)
        return result

    def split_fused_words_available(self) -> bool:
        return WHISPERX_PYTHON.exists() and SPLIT_FUSED_WORDS_SCRIPT.exists()

    def start_split_fused_words(self, audio_path: str, transcript_path: str, fused_words: dict) -> dict:
        if not self.split_fused_words_available():
            return {
                "ok": False,
                "error": f"WhisperX not found at {WHISPERX_PYTHON}. Set up the project-local WhisperX "
                "venv first (see README.md's WhisperX setup section).",
            }
        if not fused_words:
            return {"ok": False, "error": "No fused words configured. Add some in the Rules tab first."}

        transcript = Path(transcript_path)
        # Already-split transcripts are updated in place rather than gaining another suffix.
        output_path = transcript if transcript.name.endswith(".split.json") else transcript.with_suffix(".split.json")

        fused_words_file = tempfile.NamedTemporaryFile(
            mode="w", suffix=".json", prefix="fused_words_", delete=False
        )
        json.dump(fused_words, fused_words_file)
        fused_words_file.close()

        command = [
            str(WHISPERX_PYTHON),
            str(SPLIT_FUSED_WORDS_SCRIPT),
            audio_path,
            str(transcript),
            str(output_path),
            fused_words_file.name,
        ]
        result = self._start("split-fused-words", command)
        if result["ok"]:
            result["output_path"] = str(output_path)
        return result

    def start_inspect(self, transcript_path: str, search: str) -> dict:
        command = [sys.executable, "-m", "bowdler.cli", "inspect", transcript_path, "--search", search]
        return self._start("inspect", command)

    def verify_paths(self, audio: str, output: str) -> dict:
        """Sidecar files for the verify pass, kept in a `transcripts/` folder
        next to the output (alongside its re-transcription) rather than
        cluttering the output folder itself."""
        out = Path(output) if output else default_output_path(Path(audio))
        folder = out.parent / "transcripts"
        return {
            "output": str(out),
            "edits": str(folder / (out.stem + ".edits.json")),
            "fixes": str(folder / (out.stem + ".fixes.json")),
            "output_transcript": str(folder / (out.stem + ".json")),
        }

    def count_fixes(self, fixes_path: str) -> int:
        try:
            return len(json.loads(Path(fixes_path).read_text()).get("fixes", []))
        except (OSError, ValueError):
            return 0

    def start_verify(self, edits_path: str, output_transcript: str, fixes_out: str) -> dict:
        command = [
            sys.executable,
            "-m",
            "bowdler.cli",
            "verify",
            "--edits",
            edits_path,
            "--output-transcript",
            output_transcript,
        ]
        if fixes_out:
            command += ["--fixes-out", fixes_out]
        return self._start("verify", command)

    def start_pipeline(
        self,
        audio: str,
        transcript: str,
        rules: str,
        mode: str,
        output: str,
        dry_run: bool,
        fixes: str = "",
        edits_out: str = "",
    ) -> dict:
        command = [
            sys.executable,
            "-m",
            "bowdler.cli",
            "run",
            "--audio",
            audio,
            "--transcript",
            transcript,
            "--rules",
            rules,
        ]
        if mode:
            command += ["--mode", mode]
        if fixes:
            command += ["--fixes", fixes]
        if edits_out:
            command += ["--edits-out", edits_out]
        if output:
            command += ["--output", output]
        if dry_run:
            command += ["--dry-run"]
        return self._start("dry-run" if dry_run else "run", command)

    def cancel(self) -> dict:
        if self._process is not None and self._process.poll() is None:
            self._process.terminate()
        return {"ok": True}
