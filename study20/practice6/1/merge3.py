"""Compare two edited versions of a text with their common ancestor and merge them.

Standard input holds the files, each introduced by a line "<<< base",
"<<< ours" or "<<< theirs". Optional settings may come before the first file:

    context N           unchanged lines shown around a change in the diffs
    ignore blanks       lines differing only in white space count as equal
    favour ours|theirs|union    settle conflicts instead of marking them

The output shows both diffs, the merged text, and a word-level view of every
conflict.
"""
from __future__ import annotations

import re
import sys
from collections.abc import Callable, Hashable, Iterator, Sequence
from dataclasses import dataclass
from enum import Enum
from typing import Literal

FILES = ("base", "ours", "theirs")


class Favour(Enum):
    NOBODY = "nobody"
    OURS = "ours"
    THEIRS = "theirs"
    UNION = "union"


@dataclass
class Options:
    context: int = 2
    ignore_blanks: bool = False
    favour: Favour = Favour.NOBODY

    def key(self, line: str) -> str:
        return " ".join(line.split()) if self.ignore_blanks else line


@dataclass(frozen=True)
class Change:
    """Lines a_start:a_end of one text were replaced by b_start:b_end."""
    a_start: int
    a_end: int
    b_start: int
    b_end: int


@dataclass(frozen=True)
class Stable:
    lines: list[str]


@dataclass(frozen=True)
class Conflict:
    base: list[str]
    ours: list[str]
    theirs: list[str]
    line: int


class InputError(Exception):
    pass


def shortest_edit(a: Sequence[Hashable], b: Sequence[Hashable]) -> list[tuple[int, int]]:
    """Return the matching index pairs of a and b, by Myers' greedy algorithm."""
    furthest = {1: 0}
    history: list[dict[int, int]] = []
    for depth in range(len(a) + len(b) + 1):
        history.append(dict(furthest))
        for k in range(-depth, depth + 1, 2):
            down = k == -depth or (k != depth and furthest[k - 1] < furthest[k + 1])
            x = furthest[k + 1] if down else furthest[k - 1] + 1
            while x < len(a) and x - k < len(b) and a[x] == b[x - k]:
                x += 1
            furthest[k] = x
            if x >= len(a) and x - k >= len(b):
                return backtrack(history, len(a), len(b))
    raise AssertionError("an edit script always exists")


def backtrack(history: list[dict[int, int]], x: int, y: int) -> list[tuple[int, int]]:
    pairs = []
    for depth in range(len(history) - 1, -1, -1):
        furthest = history[depth]
        k = x - y
        down = k == -depth or (k != depth and furthest[k - 1] < furthest[k + 1])
        previous_k = k + 1 if down else k - 1
        previous_x = furthest[previous_k]
        previous_y = previous_x - previous_k
        while x > max(previous_x, 0) and y > max(previous_y, 0):
            x, y = x - 1, y - 1
            pairs.append((x, y))
        x, y = previous_x, previous_y
    return pairs[::-1]


def find_changes(a: Sequence[Hashable], b: Sequence[Hashable]) -> list[Change]:
    changes = []
    i = j = 0
    for x, y in [*shortest_edit(a, b), (len(a), len(b))]:
        if x > i or y > j:
            changes.append(Change(i, x, j, y))
        i, j = x + 1, y + 1
    return changes


# Unified diff

def hunks(changes: list[Change], context: int) -> Iterator[list[Change]]:
    group: list[Change] = []
    for change in changes:
        if group and change.a_start - group[-1].a_end > 2 * context:
            yield group
            group = []
        group.append(change)
    if group:
        yield group


def span(start: int, end: int) -> str:
    """Line numbers as diff writes them; an empty range names the line before."""
    if end - start == 1:
        return str(start + 1)
    return f"{start + 1 if end > start else start},{end - start}"


def unified(a: list[str], b: list[str], changes: list[Change], context: int) -> Iterator[str]:
    for group in hunks(changes, context):
        first, last = group[0], group[-1]
        lead = min(context, first.a_start)
        tail = min(context, len(a) - last.a_end)
        yield (f"@@ -{span(first.a_start - lead, last.a_end + tail)} "
               f"+{span(first.b_start - lead, last.b_end + tail)} @@")
        position = first.a_start - lead
        for change in group:
            yield from (" " + line for line in a[position:change.a_start])
            yield from ("-" + line for line in a[change.a_start:change.a_end])
            yield from ("+" + line for line in b[change.b_start:change.b_end])
            position = change.a_end
        yield from (" " + line for line in a[position:position + tail])


# Three-way merge

def merge(base: list[str], ours: list[str], theirs: list[str],
          options: Options) -> Iterator[Stable | Conflict]:
    """Walk the base text, grouping changes of both sides that touch."""
    keys = [[options.key(line) for line in text] for text in (base, ours, theirs)]
    pending = {
        "ours": find_changes(keys[0], keys[1])[::-1],
        "theirs": find_changes(keys[0], keys[2])[::-1],
    }
    texts = {"ours": ours, "theirs": theirs}
    position = 0

    while pending["ours"] or pending["theirs"]:
        start = min(queue[-1].a_start for queue in pending.values() if queue)
        end = start
        taken: dict[str, list[Change]] = {"ours": [], "theirs": []}
        growing = True
        while growing:
            growing = False
            for side, queue in pending.items():
                while queue and queue[-1].a_start <= end:
                    change = queue.pop()
                    taken[side].append(change)
                    end = max(end, change.a_end)
                    growing = True
        yield Stable(base[position:start])
        old = base[start:end]
        new = {side: rebuild(base, texts[side], start, end, taken[side]) for side in texts}
        compared = {side: [options.key(line) for line in lines] for side, lines in new.items()}
        if not taken["theirs"] or compared["ours"] == compared["theirs"]:
            yield Stable(new["ours"])
        elif not taken["ours"]:
            yield Stable(new["theirs"])
        else:
            yield Conflict(old, new["ours"], new["theirs"], start + 1)
        position = end
    yield Stable(base[position:])


def rebuild(base: list[str], text: list[str], start: int, end: int,
            changes: list[Change]) -> list[str]:
    """Apply some changes to base[start:end]."""
    lines, position = [], start
    for change in changes:
        lines += base[position:change.a_start] + text[change.b_start:change.b_end]
        position = change.a_end
    return lines + base[position:end]


def trim(conflict: Conflict) -> tuple[list[str], Conflict, list[str]]:
    """Move lines that both sides begin or end with out of the conflict."""
    ours, theirs = conflict.ours, conflict.theirs
    shortest = min(len(ours), len(theirs))
    head = 0
    while head < shortest and ours[head] == theirs[head]:
        head += 1
    tail = 0
    while tail < shortest - head and ours[-1 - tail] == theirs[-1 - tail]:
        tail += 1
    inner = Conflict(conflict.base, ours[head:len(ours) - tail],
                     theirs[head:len(theirs) - tail], conflict.line)
    return ours[:head], inner, ours[len(ours) - tail:]


def settle(conflict: Conflict, favour: Favour) -> list[str]:
    match favour:
        case Favour.OURS:
            return conflict.ours
        case Favour.THEIRS:
            return conflict.theirs
        case Favour.UNION:
            return conflict.ours + [line for line in conflict.theirs if line not in conflict.ours]
        case Favour.NOBODY:
            return ["<<<<<<< ours", *conflict.ours, "||||||| base", *conflict.base,
                    "=======", *conflict.theirs, ">>>>>>> theirs"]


def word_diff(old: list[str], new: list[str]) -> str:
    """Show an edit inside the text as [-removed-] and {+added+} words."""
    split: Callable[[str], list[str]] = re.compile(r"\s+|\w+|[^\w\s]").findall
    a, b = split("\n".join(old)), split("\n".join(new))
    pieces, position = [], 0
    for change in find_changes(a, b):
        pieces += a[position:change.a_start]
        if removed := "".join(a[change.a_start:change.a_end]):
            pieces.append(f"[-{removed}-]")
        if added := "".join(b[change.b_start:change.b_end]):
            pieces.append(f"{{+{added}+}}")
        position = change.a_end
    return "".join(pieces + a[position:])


# Input and output

def read_setting(line: str, options: Options) -> None:
    match line.split():
        case ["context", count] if count.isdecimal():
            options.context = int(count)
        case ["ignore", "blanks"]:
            options.ignore_blanks = True
        case ["favour", side] if side in [f.value for f in Favour]:
            options.favour = Favour(side)
        case _:
            raise InputError(f"unknown setting '{line}'")


def read_input(source: str) -> tuple[dict[str, list[str]], Options, list[str]]:
    files: dict[str, list[str]] = {}
    options = Options()
    warnings = []
    current: list[str] | None = None
    for number, line in enumerate(source.splitlines(), 1):
        if line.startswith("<<< "):
            name = line[4:].strip()
            if name not in FILES:
                raise InputError(f"line {number}: unknown file '{name}'")
            if name in files:
                raise InputError(f"line {number}: file '{name}' given twice")
            current = files[name] = []
        elif current is not None:
            current.append(line)
        elif line.strip():
            try:
                read_setting(line, options)
            except InputError as error:
                warnings.append(f"line {number}: {error}")
    if missing := [name for name in FILES if name not in files]:
        raise InputError(f"missing input: {', '.join(missing)}")
    return files, options, warnings


def print_diff(files: dict[str, list[str]], side: Literal["ours", "theirs"],
               options: Options) -> None:
    base, other = files["base"], files[side]
    changes = find_changes([options.key(line) for line in base],
                           [options.key(line) for line in other])
    removed = sum(change.a_end - change.a_start for change in changes)
    added = sum(change.b_end - change.b_start for change in changes)
    print(f"== base -> {side}: {added} added, {removed} removed")
    for line in unified(base, other, changes, options.context):
        print(line)


def main() -> None:
    try:
        files, options, warnings = read_input(sys.stdin.read())
    except InputError as error:
        print(f"error: {error}")
        return
    for warning in warnings:
        print(f"warning: {warning}")
    print_diff(files, "ours", options)
    print_diff(files, "theirs", options)

    print("== merged")
    conflicts: list[Conflict] = []
    for part in merge(files["base"], files["ours"], files["theirs"], options):
        if isinstance(part, Stable):
            lines = part.lines
        else:
            before, conflict, after = trim(part)
            conflicts.append(conflict)
            lines = before + settle(conflict, options.favour) + after
        for line in lines:
            print(line)

    outcome = "marked" if options.favour is Favour.NOBODY else f"settled ({options.favour.value})"
    print(f"== {len(conflicts)} conflict(s) {outcome}")
    for number, conflict in enumerate(conflicts, 1):
        print(f"{number}. near base line {conflict.line}")
        for side, lines in (("ours", conflict.ours), ("theirs", conflict.theirs)):
            shown = word_diff(conflict.base, lines).replace("\n", "\n" + " " * 10)
            print(f"  {side:>6}: {shown}")


if __name__ == "__main__":
    main()
