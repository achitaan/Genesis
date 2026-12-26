"""Plain-text diff and three-way merge tool.

Texts are entered as named blocks and then compared, patched or merged:

    text NAME            followed by the lines of the text and a line "end"
    copy OLD NEW
    show NAME
    diff A B [CONTEXT]   unified diff (default context 2)
    words A B            word-level changes inside replaced lines
    stat A B             counts of added and removed lines, and similarity
    patch NAME AS NEW    followed by a unified diff and a line "end"
    merge BASE OURS THEIRS AS NEW [prefer ours|theirs]
    list

Inside a block, a line starting with "\\" is taken literally without it.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
from itertools import groupby

DEFAULT_CONTEXT = 2
HUNK_HEADER = re.compile(r"@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

Lines = tuple[str, ...]


class ToolError(Exception):
    """A command that cannot be carried out."""


class Tag(Enum):
    KEEP = " "
    DELETE = "-"
    INSERT = "+"


@dataclass(frozen=True)
class Edit:
    """One step of an edit script, with the positions it applies at."""

    tag: Tag
    text: str
    old_index: int
    new_index: int


def edit_script(old: Sequence[str], new: Sequence[str]) -> list[Edit]:
    """Compute a shortest edit script from a longest-common-subsequence table."""
    rows, cols = len(old), len(new)
    lengths = [[0] * (cols + 1) for _ in range(rows + 1)]
    for i in reversed(range(rows)):
        for j in reversed(range(cols)):
            if old[i] == new[j]:
                lengths[i][j] = lengths[i + 1][j + 1] + 1
            else:
                lengths[i][j] = max(lengths[i + 1][j], lengths[i][j + 1])

    script: list[Edit] = []
    i = j = 0
    while i < rows or j < cols:
        if i < rows and j < cols and old[i] == new[j]:
            script.append(Edit(Tag.KEEP, old[i], i, j))
            i, j = i + 1, j + 1
        elif i < rows and (j == cols or lengths[i + 1][j] >= lengths[i][j + 1]):
            script.append(Edit(Tag.DELETE, old[i], i, j))
            i += 1
        else:
            script.append(Edit(Tag.INSERT, new[j], i, j))
            j += 1
    return script


@dataclass(frozen=True)
class Hunk:
    """A run of changes with its surrounding context."""

    old_start: int
    new_start: int
    edits: tuple[tuple[Tag, str], ...]

    @property
    def old_lines(self) -> Lines:
        return tuple(text for tag, text in self.edits if tag is not Tag.INSERT)

    @property
    def new_lines(self) -> Lines:
        return tuple(text for tag, text in self.edits if tag is not Tag.DELETE)

    def render(self) -> Iterator[str]:
        old, new = len(self.old_lines), len(self.new_lines)
        # By convention an empty side is numbered by the line before it.
        old_start = self.old_start + (old > 0)
        new_start = self.new_start + (new > 0)
        yield f"@@ -{old_start},{old} +{new_start},{new} @@"
        for tag, text in self.edits:
            yield tag.value + text


def make_hunks(script: list[Edit], context: int) -> list[Hunk]:
    """Group changes whose contexts touch or overlap into hunks."""
    ranges: list[list[int]] = []
    for position, edit in enumerate(script):
        if edit.tag is Tag.KEEP:
            continue
        start = max(0, position - context)
        stop = min(len(script), position + context + 1)
        if ranges and start <= ranges[-1][1]:
            ranges[-1][1] = stop
        else:
            ranges.append([start, stop])
    return [
        Hunk(
            script[start].old_index,
            script[start].new_index,
            tuple((edit.tag, edit.text) for edit in script[start:stop]),
        )
        for start, stop in ranges
    ]


def parse_patch(lines: Lines) -> list[Hunk]:
    """Read the hunks of a unified diff, ignoring any file headers."""
    hunks: list[Hunk] = []
    position = 0
    while position < len(lines):
        line = lines[position]
        position += 1
        if not hunks and line.startswith(("---", "+++")):
            continue
        header = HUNK_HEADER.match(line)
        if header is None:
            raise ToolError(f"patch line {position}: expected a hunk header")
        old_count = int(header[2] or 1)
        new_count = int(header[4] or 1)
        edits: list[tuple[Tag, str]] = []
        while old_count > 0 or new_count > 0:
            if position == len(lines):
                raise ToolError("patch ends in the middle of a hunk")
            body = lines[position] or " "
            position += 1
            try:
                tag = Tag(body[0])
            except ValueError:
                raise ToolError(f"patch line {position}: bad marker {body[0]!r}") from None
            old_count -= tag is not Tag.INSERT
            new_count -= tag is not Tag.DELETE
            edits.append((tag, body[1:]))
        old_start = int(header[1]) - (int(header[2] or 1) > 0)
        new_start = int(header[3]) - (int(header[4] or 1) > 0)
        hunks.append(Hunk(old_start, new_start, tuple(edits)))
    if not hunks:
        raise ToolError("patch has no hunks")
    return hunks


def apply_patch(lines: Lines, hunks: list[Hunk]) -> tuple[Lines, list[str]]:
    """Apply hunks in order, searching nearby when a hunk has drifted."""
    result: list[str] = []
    notes: list[str] = []
    consumed = 0
    drift = 0
    for number, hunk in enumerate(hunks, start=1):
        expected = hunk.old_start + drift
        found = locate(lines, hunk.old_lines, expected, consumed)
        if found is None:
            raise ToolError(f"hunk {number} does not apply")
        if found != expected:
            notes.append(f"hunk {number} applied with offset {found - expected:+d}")
        drift = found - hunk.old_start
        result.extend(lines[consumed:found])
        result.extend(hunk.new_lines)
        consumed = found + len(hunk.old_lines)
    result.extend(lines[consumed:])
    return tuple(result), notes


def locate(lines: Lines, wanted: Lines, expected: int, minimum: int) -> int | None:
    """Find the match for the wanted lines closest to the expected position."""
    candidates = range(minimum, len(lines) - len(wanted) + 1)
    for start in sorted(candidates, key=lambda start: (abs(start - expected), start)):
        if lines[start:start + len(wanted)] == wanted:
            return start
    return None


@dataclass(frozen=True)
class Conflict:
    ours: Lines
    base: Lines
    theirs: Lines


def matches(base: Lines, other: Lines) -> dict[int, int]:
    return {
        edit.old_index: edit.new_index
        for edit in edit_script(base, other)
        if edit.tag is Tag.KEEP
    }


def three_way(base: Lines, ours: Lines, theirs: Lines) -> Iterator[Lines | Conflict]:
    """Yield merged stretches and conflicts, split at lines common to all three."""
    in_ours, in_theirs = matches(base, ours), matches(base, theirs)
    anchors = [
        (index, in_ours[index], in_theirs[index])
        for index in range(len(base))
        if index in in_ours and index in in_theirs
    ]
    b = o = t = 0
    for next_b, next_o, next_t in [*anchors, (len(base), len(ours), len(theirs))]:
        yield resolve(base[b:next_b], ours[o:next_o], theirs[t:next_t])
        yield base[next_b:next_b + 1]
        b, o, t = next_b + 1, next_o + 1, next_t + 1


def resolve(base: Lines, ours: Lines, theirs: Lines) -> Lines | Conflict:
    if ours == theirs or theirs == base:
        return ours
    if ours == base:
        return theirs
    return Conflict(ours, base, theirs)


class Workbench:
    """Holds the named texts and runs commands against them."""

    def __init__(self, source: Iterator[str]) -> None:
        self.source = source
        self.texts: dict[str, Lines] = {}

    def run(self) -> Iterator[str]:
        for line in self.source:
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            yield f"> {' '.join(words)}"
            try:
                yield from self.execute(words)
            except ToolError as error:
                yield f"error: {error}"

    def execute(self, words: list[str]) -> Iterator[str]:
        match words:
            case ["text", name]:
                self.texts[name] = self.read_block()
                yield f"{name}: {len(self.texts[name])} lines"
            case ["copy", old, new]:
                self.texts[new] = self.lookup(old)
                yield f"{new}: copied from {old}"
            case ["show", name]:
                lines = self.lookup(name)
                yield from (f"{number:>3} {line}" for number, line in enumerate(lines, start=1))
            case ["diff", old, new]:
                yield from self.diff(old, new, DEFAULT_CONTEXT)
            case ["diff", old, new, context] if context.isdecimal():
                yield from self.diff(old, new, int(context))
            case ["words", old, new]:
                yield from self.word_changes(old, new)
            case ["stat", old, new]:
                yield self.stat(old, new)
            case ["patch", name, "AS", new]:
                hunks_text = self.read_block()
                self.texts[new], notes = apply_patch(self.lookup(name), parse_patch(hunks_text))
                yield from notes
                yield f"{new}: {len(self.texts[new])} lines"
            case ["merge", base, ours, theirs, "AS", new]:
                yield from self.merge(base, ours, theirs, new)
            case ["merge", base, ours, theirs, "AS", new, "prefer", ("ours" | "theirs") as side]:
                yield from self.merge(base, ours, theirs, new, side)
            case ["list"]:
                for name, lines in sorted(self.texts.items()):
                    yield f"{name}: {len(lines)} lines"
            case _:
                raise ToolError(f"cannot understand {words[0]!r} command")

    def read_block(self) -> Lines:
        lines = []
        for line in self.source:
            if line.strip() == "end":
                return tuple(lines)
            lines.append(line.removeprefix("\\"))
        raise ToolError("input ended inside a block")

    def lookup(self, name: str) -> Lines:
        if name not in self.texts:
            raise ToolError(f"no text named {name}")
        return self.texts[name]

    def diff(self, old: str, new: str, context: int) -> Iterator[str]:
        hunks = make_hunks(edit_script(self.lookup(old), self.lookup(new)), context)
        if not hunks:
            yield "no differences"
            return
        yield f"--- {old}"
        yield f"+++ {new}"
        for hunk in hunks:
            yield from hunk.render()

    def word_changes(self, old: str, new: str) -> Iterator[str]:
        script = edit_script(self.lookup(old), self.lookup(new))
        for changed, group in groupby(script, key=lambda edit: edit.tag is not Tag.KEEP):
            if not changed:
                continue
            edits = list(group)
            removed = [edit for edit in edits if edit.tag is Tag.DELETE]
            added = [edit for edit in edits if edit.tag is Tag.INSERT]
            for before, after in zip(removed, added):
                yield f"line {before.old_index + 1}: {mark_words(before.text, after.text)}"
            for edit in removed[len(added):]:
                yield f"line {edit.old_index + 1}: [-{edit.text}-]"
            for edit in added[len(removed):]:
                yield f"after line {edit.old_index}: {{+{edit.text}+}}"

    def stat(self, old: str, new: str) -> str:
        before, after = self.lookup(old), self.lookup(new)
        tags = [edit.tag for edit in edit_script(before, after)]
        total = len(before) + len(after)
        similarity = 200 * tags.count(Tag.KEEP) / total if total else 100.0
        return (
            f"{old} -> {new}: +{tags.count(Tag.INSERT)} -{tags.count(Tag.DELETE)}, "
            f"{similarity:.1f}% similar"
        )

    def merge(
        self, base: str, ours: str, theirs: str, new: str, prefer: str | None = None
    ) -> Iterator[str]:
        merged: list[str] = []
        conflicts = 0
        for part in three_way(self.lookup(base), self.lookup(ours), self.lookup(theirs)):
            if not isinstance(part, Conflict):
                merged.extend(part)
                continue
            conflicts += 1
            if prefer is not None:
                merged.extend(getattr(part, prefer))
                continue
            merged.extend([f"<<<<<<< {ours}", *part.ours])
            merged.extend([f"||||||| {base}", *part.base])
            merged.extend(["=======", *part.theirs, f">>>>>>> {theirs}"])
        self.texts[new] = tuple(merged)
        outcome = f"resolved with {prefer}" if prefer else "left in the text"
        yield f"{new}: {len(merged)} lines, " + (
            f"{conflicts} conflicts {outcome}" if conflicts else "merged cleanly"
        )


def mark_words(before: str, after: str) -> str:
    """Render a changed line with removed and added words marked inline."""
    wrappers = {Tag.KEEP: ("", ""), Tag.DELETE: ("[-", "-]"), Tag.INSERT: ("{+", "+}")}
    pieces = []
    script = edit_script(before.split(), after.split())
    for tag, group in groupby(script, key=lambda edit: edit.tag):
        opening, closing = wrappers[tag]
        pieces.append(opening + " ".join(edit.text for edit in group) + closing)
    return " ".join(pieces)


def main() -> None:
    source = (line.rstrip("\n") for line in sys.stdin)
    for output in Workbench(source).run():
        print(output)


if __name__ == "__main__":
    main()
