"""Second pass: check a filtered output against a fresh transcript of it.

Re-transcribing the output catches two kinds of problems the first pass
can't see:

- **Leaks**: a rule still matches in the output, e.g. the original
  transcript misheard the word, or its timestamps were off enough that
  the edit missed it.
- **Fragments**: a short unexpected sound right at an edit boundary,
  e.g. a word's last sound left behind because WhisperX's alignment
  ended the word a little early.

Both are reported with source-timeline positions and written as fixes
that `run --fixes` adds to its ranges on a re-render. Kept words that
went missing next to an edit (the edit clipped a neighbour) are only
reported: the right fix there is less padding, which is a judgement call.
"""

from __future__ import annotations

import difflib
import json
from dataclasses import asdict, dataclass
from pathlib import Path

from .matcher import find_matches
from .report import format_timestamp
from .rules import Rule
from .timeline import Edit, out_to_src, src_to_out
from .transcript import Word

WINDOW = 3.0
"""Seconds of context either side of an edit compared between transcripts."""
FRAGMENT_MAX_GAP = 0.8
"""A fragment must start/end this close to the edit boundary..."""
FRAGMENT_MAX_DURATION = 0.8
"""...and be this short, so a real word WhisperX heard differently isn't cut."""
FRAGMENT_PADDING = 0.03


@dataclass(frozen=True)
class Fix:
    kind: str
    """"leak" or "fragment"."""
    start: float
    end: float
    """Source timeline, unpadded."""
    matched_text: str
    rule_name: str
    action: str | None = None
    """None lets the rule decide; fragments inherit their edit's action."""
    padding: float | None = None


@dataclass(frozen=True)
class Warning_:
    kind: str
    """"clipped" (expected word missing next to an edit) or "changed"."""
    src_time: float
    out_time: float
    text: str


@dataclass
class VerifyResult:
    fixes: list[Fix]
    warnings: list[Warning_]


def _mid(w: Word) -> float:
    return (w.start + w.end) / 2


def _inside(t: float, spans: list[tuple[float, float]]) -> bool:
    return any(start <= t < end for start, end in spans)


def analyze(src_words: list[Word], out_words: list[Word], rules: list[Rule], edits: list[Edit]) -> VerifyResult:
    """Both word lists must be timestamped-only (see `timestamped_words`)."""
    # Words heard inside a beep, replacement clip, or muted span are the
    # edit itself (or noise), not leaks.
    covered_out = [(e.out_start, e.out_end) for e in edits if e.action != "cut"]
    out_words = [w for w in out_words if not _inside(_mid(w), covered_out)]
    removed_src = [(e.src_start, e.src_end) for e in edits]
    kept_src = [w for w in src_words if not _inside(_mid(w), removed_src)]

    fixes: list[Fix] = []
    for m in find_matches(out_words, rules):
        fixes.append(
            Fix("leak", out_to_src(edits, m.start), out_to_src(edits, m.end), m.matched_text, m.rule_name)
        )

    warnings: list[Warning_] = []
    for edit in edits:
        f, w = _check_boundary(edit, kept_src, out_words, edits)
        fixes += f
        warnings += w
    return VerifyResult(fixes=fixes, warnings=warnings)


def _check_boundary(
    edit: Edit, kept_src: list[Word], out_words: list[Word], edits: list[Edit]
) -> tuple[list[Fix], list[Warning_]]:
    before = [w for w in kept_src if edit.src_start - WINDOW <= _mid(w) < edit.src_start]
    after = [w for w in kept_src if edit.src_end <= _mid(w) < edit.src_end + WINDOW]
    expected = before + after
    boundary = len(before)
    actual = [w for w in out_words if edit.out_start - WINDOW <= _mid(w) < edit.out_end + WINDOW]

    matcher = difflib.SequenceMatcher(
        None, [w.normalized for w in expected], [w.normalized for w in actual], autojunk=False
    )
    fixes: list[Fix] = []
    warnings: list[Warning_] = []
    rule_name = edit.rule_names[0] if edit.rule_names else "verify-fix"

    for tag, i1, i2, j1, j2 in matcher.get_opcodes():
        if tag == "equal" or not (i1 <= boundary <= i2):
            continue
        if tag == "insert":
            for w in actual[j1:j2]:
                fix = _fragment_fix(edit, w, rule_name)
                if fix is not None:
                    fixes.append(fix)
                else:
                    warnings.append(Warning_("changed", out_to_src(edits, w.start), w.start, w.raw))
        elif tag == "delete":
            for w in expected[i1:i2]:
                if min(abs(w.end - edit.src_start), abs(w.start - edit.src_end)) <= 1.0:
                    warnings.append(Warning_("clipped", w.start, src_to_out(edits, w.start), w.raw))
        else:  # replace: the words either side of the edit came out different
            heard = " ".join(w.raw for w in actual[j1:j2])
            wanted = " ".join(w.raw for w in expected[i1:i2])
            warnings.append(
                Warning_("changed", edit.src_start, edit.out_start, f"expected '{wanted}', heard '{heard}'")
            )
    return fixes, warnings


def _fragment_fix(edit: Edit, w: Word, rule_name: str) -> Fix | None:
    if w.end - w.start > FRAGMENT_MAX_DURATION:
        return None
    action = edit.action
    if _mid(w) >= edit.out_end:  # trailing leftover: extend the edit forward over it
        if w.start - edit.out_end > FRAGMENT_MAX_GAP:
            return None
        src_end = edit.src_end + (w.end - edit.out_end)
        return Fix("fragment", edit.src_end, src_end, w.raw, rule_name, action, FRAGMENT_PADDING)
    if edit.out_start - w.end > FRAGMENT_MAX_GAP:  # leading leftover: extend backward
        return None
    src_start = edit.src_start - (edit.out_start - w.start)
    return Fix("fragment", src_start, edit.src_start, w.raw, rule_name, action, FRAGMENT_PADDING)


def write_fixes(fixes: list[Fix], path: str | Path) -> None:
    Path(path).write_text(json.dumps({"fixes": [asdict(f) for f in fixes]}, indent=1))


def log_result(result: VerifyResult) -> None:
    leaks = [f for f in result.fixes if f.kind == "leak"]
    fragments = [f for f in result.fixes if f.kind == "fragment"]
    clipped = [w for w in result.warnings if w.kind == "clipped"]
    changed = [w for w in result.warnings if w.kind == "changed"]
    print(
        f"Verify: {len(leaks)} leak(s), {len(fragments)} leftover fragment(s), "
        f"{len(clipped)} possibly clipped word(s), {len(changed)} other difference(s) near edits"
    )
    for f in leaks:
        print(f"  LEAK      [{format_timestamp(f.start)}] '{f.matched_text}' (rule: {f.rule_name})")
    for f in fragments:
        print(f"  FRAGMENT  [{format_timestamp(f.start)}] '{f.matched_text}' next to a {f.action} edit")
    for w in clipped:
        print(f"  CLIPPED?  [{format_timestamp(w.src_time)}] '{w.text}' is missing from the output")
    for w in changed:
        print(f"  CHANGED?  [{format_timestamp(w.src_time)}] {w.text}")
    if not result.fixes and not clipped:
        print("  Output looks clean.")
