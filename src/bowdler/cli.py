"""bowdler: remove or mute specific words from an audiobook."""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from . import inspect as inspect_
from . import verify as verify_
from .pipeline import PipelineConfig, run
from .rules import ACTIONS, load_rules
from .timeline import read_edits
from .transcript import load_transcript, timestamped_words


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bowdler")
    subparsers = parser.add_subparsers(dest="command", required=True)

    inspect_parser = subparsers.add_parser(
        "inspect", help="search a transcript for a word/phrase to see exactly what to target"
    )
    inspect_parser.add_argument("transcript", type=Path)
    inspect_parser.add_argument("--search", required=True)
    inspect_parser.add_argument("--context-words", type=int, default=6)
    inspect_parser.add_argument("--log-level", default="INFO")

    run_parser = subparsers.add_parser("run", help="cut, mute, beep, or replace matched words in an audiobook")
    run_parser.add_argument("--audio", required=True, type=Path)
    run_parser.add_argument("--transcript", required=True, type=Path)
    run_parser.add_argument("--rules", required=True, type=Path, help="rules file listing words/phrases to remove")
    run_parser.add_argument(
        "--output",
        type=Path,
        help="default: <audio's directory>/<audio's name>-clean.<ext>",
    )
    run_parser.add_argument("--mode", choices=ACTIONS, help="force every rule to this action")
    run_parser.add_argument("--padding-cut", type=float)
    run_parser.add_argument("--padding-mute", type=float)
    run_parser.add_argument("--context-words", type=int, default=4)
    run_parser.add_argument("--keep-intermediate", action="store_true")
    run_parser.add_argument("--dry-run", action="store_true")
    run_parser.add_argument(
        "--reencode", action="store_true", help="re-encode even when a cut-only run could copy the audio untouched"
    )
    run_parser.add_argument("--fixes", type=Path, help="extra ranges found by 'verify' to also filter")
    run_parser.add_argument("--edits-out", type=Path, help="write the timeline sidecar 'verify' needs here")
    run_parser.add_argument("--log-level", default="INFO")

    verify_parser = subparsers.add_parser(
        "verify", help="check a filtered output against a fresh transcript of it"
    )
    verify_parser.add_argument("--edits", required=True, type=Path, help="sidecar written by 'run --edits-out'")
    verify_parser.add_argument("--output-transcript", required=True, type=Path)
    verify_parser.add_argument("--fixes-out", type=Path, help="write fixes for 'run --fixes' here")
    verify_parser.add_argument("--log-level", default="INFO")

    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    logging.basicConfig(level=getattr(logging, args.log_level.upper(), logging.INFO), format="%(message)s")

    if args.command == "inspect":
        inspect_.search(args.transcript, args.search, context_words=args.context_words)
        return 0

    if args.command == "verify":
        edits, info = read_edits(args.edits)
        result = verify_.analyze(
            timestamped_words(load_transcript(info["transcript"])),
            timestamped_words(load_transcript(args.output_transcript)),
            load_rules(info["rules"]).rules,
            edits,
        )
        verify_.log_result(result)
        if args.fixes_out:
            verify_.write_fixes(result.fixes, args.fixes_out)
            print(f"VERIFY_FIXES {len(result.fixes)} -> {args.fixes_out}")
        return 0

    config = PipelineConfig(
        audio=args.audio,
        transcript=args.transcript,
        rules=args.rules,
        output=args.output,
        mode=args.mode,
        padding_cut=args.padding_cut,
        padding_mute=args.padding_mute,
        context_words=args.context_words,
        keep_intermediate=args.keep_intermediate,
        dry_run=args.dry_run,
        fixes=args.fixes,
        edits_out=args.edits_out,
        reencode=args.reencode,
    )
    run(config)
    return 0


if __name__ == "__main__":
    sys.exit(main())
