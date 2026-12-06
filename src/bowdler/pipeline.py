"""Orchestrate matching, range-building, and the ffmpeg filtering pass."""

from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from tempfile import TemporaryDirectory

from . import copycut, encode, mute, remux, render
from .chapters import shift_chapters, write_ffmetadata
from .ffprobe import probe
from .matcher import Match, find_matches
from .progress import run_with_progress
from .ranges import Range, merge_ranges, pad_and_clamp
from .report import log_summary
from .rules import ACTIONS, RulesConfig, load_rules
from .speech_tags import find_orphaned_tags
from .timeline import build_edits, write_edits
from .transcript import load_transcript, timestamped_words


@dataclass
class PipelineConfig:
    audio: Path
    transcript: Path
    rules: Path
    output: Path | None = None
    mode: str | None = None
    """Forces every rule to this action; None lets each rule use its own."""
    padding_cut: float | None = None
    padding_mute: float | None = None
    context_words: int = 4
    keep_intermediate: bool = False
    dry_run: bool = False
    fixes: Path | None = None
    """Extra source-time ranges found by `verify` (see verify.write_fixes)."""
    edits_out: Path | None = None
    """Where to write the timeline sidecar `verify` needs."""
    reencode: bool = False
    """Re-encode even when a cut-only run could copy the audio untouched."""


def default_output_path(audio_path: str | Path) -> Path:
    """<dir>/<name>.<ext> -> <dir>/<name>-clean.<ext>, next to the source audio."""
    audio_path = Path(audio_path)
    return audio_path.with_stem(audio_path.stem + "-clean")


class _Resolver:
    """Decides the action, replacement clip, and padding for each match,
    from (most to least specific) the --mode override, the rule, and the
    rules file's defaults."""

    def __init__(self, rules_config: RulesConfig, config: PipelineConfig) -> None:
        self.defaults = rules_config.defaults
        self.config = config
        self.rules_by_name = {r.name: r for r in rules_config.rules}

    def action(self, match: Match, own_action: str | None = None) -> tuple[str, Path | None]:
        rule = match.rule or self.rules_by_name.get(match.rule_name)
        action = self.config.mode or own_action or (rule and rule.action) or self.defaults.mode
        if action not in ACTIONS:
            raise ValueError(f"unknown mode: {action!r}")
        replace_with = None
        if action == "replace":
            replace_with = (rule and rule.replace_with) or self.defaults.replace_with
            if replace_with is None:
                raise ValueError(f"rule '{match.rule_name}' uses 'replace' but no replace_with clip is set")
        return action, replace_with

    def padding(self, match: Match, action: str) -> float:
        rule = match.rule or self.rules_by_name.get(match.rule_name)
        if rule is not None and rule.padding is not None:
            return rule.padding
        if action == "cut":
            return self.config.padding_cut if self.config.padding_cut is not None else self.defaults.padding_cut
        return self.config.padding_mute if self.config.padding_mute is not None else self.defaults.padding_mute


def _fix_ranges(path: Path, resolver: _Resolver, duration: float) -> list[Range]:
    ranges = []
    for fix in json.loads(path.read_text()).get("fixes", []):
        match = Match(
            start=fix["start"],
            end=fix["end"],
            matched_text=fix.get("matched_text", ""),
            phrase_raw=fix.get("matched_text", ""),
            context=f"verify fix ({fix.get('kind', 'fix')})",
            rule_name=fix.get("rule_name", "verify-fix"),
        )
        action, replace_with = resolver.action(match, fix.get("action"))
        padding = fix["padding"] if fix.get("padding") is not None else resolver.padding(match, action)
        ranges.append(pad_and_clamp(match, padding, duration, action, replace_with))
    return ranges


def run(config: PipelineConfig) -> None:
    rules_config = load_rules(config.rules)

    audio = config.audio
    transcript = config.transcript
    output = config.output or default_output_path(audio)

    if Path(audio).resolve() == Path(output).resolve():
        raise ValueError("output path must differ from the input audio path")

    if config.mode is not None and config.mode not in ACTIONS:
        raise ValueError(f"unknown mode: {config.mode!r}")

    resolver = _Resolver(rules_config, config)

    print("Step 1/3: Matching transcript against rules ...", flush=True)
    words = timestamped_words(load_transcript(transcript))
    matches = find_matches(words, rules_config.rules, context_words=config.context_words)

    probe_result = probe(audio)
    duration = probe_result.duration
    padded = []
    cut_matches = []
    for m in matches:
        action, replace_with = resolver.action(m)
        padded.append(pad_and_clamp(m, resolver.padding(m, action), duration, action, replace_with))
        if action == "cut":
            cut_matches.append(m)
    for tag in find_orphaned_tags(words, cut_matches):
        padded.append(pad_and_clamp(tag, resolver.padding(tag, "cut"), duration))
    if config.fixes is not None and config.fixes.exists():
        padded += _fix_ranges(config.fixes, resolver, duration)
    ranges = merge_ranges(padded)

    # Cut-only runs on AAC in an mp4 file copy the audio instead of
    # re-encoding it, which means cutting on packet boundaries.
    format_flag = encode.choose_output_format_flag(output)
    copy_grid = None
    if ranges and not config.reencode and format_flag == "ipod" and all(r.action == "cut" for r in ranges):
        copy_grid = copycut.probe_grid(audio)
    if copy_grid is not None:
        ranges = copycut.snap_ranges(ranges, copy_grid, duration)

    log_summary(ranges)

    clip_durations = {}
    for r in ranges:
        if r.action == "replace" and r.replace_with not in clip_durations:
            if not r.replace_with.exists():
                raise FileNotFoundError(f"replacement clip not found: {r.replace_with}")
            clip_durations[r.replace_with] = probe(r.replace_with).duration
    edits = build_edits(ranges, clip_durations)

    if config.dry_run:
        return

    codec = encode.choose_codec(output)
    bitrate = encode.format_bitrate(encode.choose_bitrate_bps(probe_result))
    # Mute-only runs keep every sample in place; anything else rebuilds the timeline.
    mute_only = all(r.action == "mute" for r in ranges)

    with TemporaryDirectory() as tmp:
        tmp_dir = Path(tmp)
        filter_path: Path | None = None
        chapters_path: Path | None = None
        clip_paths = list(render.clip_inputs(edits))

        if copy_grid is not None:
            concat_path = tmp_dir / "concat.txt"
            concat_path.write_text(
                copycut.build_concat_script(audio, copycut.keep_spans(ranges, duration), duration)
            )
            if probe_result.chapters:
                chapters_path = tmp_dir / "chapters.txt"
                write_ffmetadata(shift_chapters(probe_result.chapters, ranges, clip_durations), chapters_path)
        elif ranges:
            filter_path = tmp_dir / "filter.txt"
            if mute_only:
                filter_path.write_text(mute.build_filter_script(ranges))
            else:
                segments = render.plan_segments(edits, duration)
                filter_path.write_text(
                    render.build_filter_script(
                        segments, probe_result.sample_rate, probe_result.channel_layout, rules_config.defaults.beep
                    )
                )
                if probe_result.chapters:
                    shifted = shift_chapters(probe_result.chapters, ranges, clip_durations)
                    chapters_path = tmp_dir / "chapters.txt"
                    write_ffmetadata(shifted, chapters_path)

        if config.keep_intermediate:
            filter_path = _persist(filter_path, output, "filter.txt")
            chapters_path = _persist(chapters_path, output, "chapters.txt")

        # Encode audio first, with no video/cover-art mapping in this pass
        # (see render.build_command / mute.build_command for why), then
        # reattach cover art in a separate, simple stream-copy remux.
        filtered_audio_path = tmp_dir / ("filtered-audio" + Path(output).suffix)
        step_label = "Step 2/3: Filtering & encoding audio"
        if copy_grid is not None:
            audio_command = copycut.build_command(
                concat_path, audio, chapters_path, filtered_audio_path, copy_grid, format_flag
            )
            step_label = "Step 2/3: Cutting audio (no re-encode)"
        elif mute_only:
            audio_command = mute.build_command(audio, filter_path, filtered_audio_path, codec, bitrate, format_flag)
        else:
            audio_command = render.build_command(
                audio, clip_paths, filter_path, chapters_path, filtered_audio_path, codec, bitrate, format_flag
            )
        # ffmpeg's progress reports position in the *output*, which cuts and
        # replacement clips make a different length from the input.
        output_duration = edits[-1].out_end - edits[-1].src_end + duration if edits else duration

        run_with_progress(audio_command, label=step_label, total_duration=output_duration)

        if config.keep_intermediate:
            filtered_audio_path = _persist(filtered_audio_path, output, "audio-only" + Path(output).suffix)

        cover_art_path: Path | None = None
        if probe_result.has_cover_art:
            cover_art_path = tmp_dir / "cover.jpg"
            subprocess.run(remux.extract_cover_art_command(audio, cover_art_path), check=True)

        remux_command = remux.build_command(filtered_audio_path, cover_art_path, output, format_flag)
        run_with_progress(remux_command, label="Step 3/3: Reattaching cover art & metadata", total_duration=output_duration)

    if config.edits_out is not None:
        config.edits_out.parent.mkdir(parents=True, exist_ok=True)
        write_edits(
            edits,
            config.edits_out,
            audio=Path(audio),
            transcript=Path(transcript),
            rules=Path(config.rules),
            output=Path(output),
            mode=config.mode,
            padding_cut=config.padding_cut,
            padding_mute=config.padding_mute,
        )


def _persist(source: Path | None, output_path: Path, suffix: str) -> Path | None:
    if source is None:
        return None
    destination = Path(str(output_path) + "." + suffix)
    destination.write_bytes(source.read_bytes())
    return destination
