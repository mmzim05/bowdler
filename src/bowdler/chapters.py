"""Shift chapter timestamps when the timeline changes (cuts, replacement
clips) and write an FFMETADATA1 file."""

from __future__ import annotations

from pathlib import Path

from .ffprobe import Chapter
from .ranges import Range
from .timeline import build_edits, src_to_out


def shift_chapters(
    chapters: list[Chapter], ranges: list[Range], clip_durations: dict[Path, float] | None = None
) -> list[Chapter]:
    """Move each chapter boundary to where that moment lands in the output.

    A monotonic clamp against the previous chapter's shifted end guards
    against a chapter boundary itself falling inside an edited range.
    """
    edits = build_edits(ranges, clip_durations)
    shifted: list[Chapter] = []
    prev_end = 0.0
    for chapter in chapters:
        new_start = max(src_to_out(edits, chapter.start), prev_end)
        new_end = max(src_to_out(edits, chapter.end), new_start)
        shifted.append(Chapter(start=new_start, end=new_end, title=chapter.title))
        prev_end = new_end
    return shifted


def _escape(text: str) -> str:
    return (
        text.replace("\\", "\\\\")
        .replace("=", "\\=")
        .replace(";", "\\;")
        .replace("#", "\\#")
        .replace("\n", "\\\n")
    )


def write_ffmetadata(chapters: list[Chapter], path: str | Path) -> None:
    lines = [";FFMETADATA1"]
    for chapter in chapters:
        lines.append("[CHAPTER]")
        lines.append("TIMEBASE=1/1000")
        lines.append(f"START={round(chapter.start * 1000)}")
        lines.append(f"END={round(chapter.end * 1000)}")
        lines.append(f"title={_escape(chapter.title)}")
    Path(path).write_text("\n".join(lines) + "\n")
