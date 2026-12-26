#!/usr/bin/env python3
"""Compare, patch and three-way merge small documents.

A document is entered as

    doc NAME
    ...lines...
    end

and then used by the commands

    diff A B [CONTEXT]     unified diff (Myers shortest edit script)
    stat A B               added / removed / similarity
    words A B              word level changes between two documents
    apply A B TARGET NEW   replay the A->B changes onto TARGET
    merge BASE OURS THEIRS NEW
    print NAME
"""

import sys
from collections.abc import Iterable, Iterator, Sequence
from itertools import groupby
from typing import NamedTuple


class Edit(NamedTuple):
    tag: str          # " ", "-" or "+"
    text: str
    old: int          # position in the old sequence before this edit
    new: int


class Hunk(NamedTuple):
    start: int        # first old line replaced
    stop: int         # one past the last
    lines: tuple[str, ...]


class DiffError(Exception):
    pass


def shortest_trace(a: Sequence[str], b: Sequence[str]) -> list[dict[int, int]]:
    """Run Myers' greedy search, keeping the frontier for every depth."""
    frontier = {1: 0}
    trace = []
    for depth in range(len(a) + len(b) + 1):
        trace.append(dict(frontier))
        for k in range(-depth, depth + 1, 2):
            down = k == -depth or (k != depth and frontier[k - 1] < frontier[k + 1])
            x = frontier[k + 1] if down else frontier[k - 1] + 1
            y = x - k
            while x < len(a) and y < len(b) and a[x] == b[y]:
                x, y = x + 1, y + 1
            frontier[k] = x
            if x >= len(a) and y >= len(b):
                return trace
    return trace


def backtrack(a: Sequence[str], b: Sequence[str]) -> Iterator[Edit]:
    """Yield the edit script from last edit to first."""
    x, y = len(a), len(b)
    for depth, frontier in reversed(list(enumerate(shortest_trace(a, b)))):
        k = x - y
        down = k == -depth or (k != depth and frontier[k - 1] < frontier[k + 1])
        prev_k = k + 1 if down else k - 1
        prev_x = frontier[prev_k]
        prev_y = prev_x - prev_k
        while x > prev_x and y > prev_y:
            x, y = x - 1, y - 1
            yield Edit(" ", a[x], x, y)
        if depth > 0:
            if down:
                yield Edit("+", b[prev_y], prev_x, prev_y)
            else:
                yield Edit("-", a[prev_x], prev_x, prev_y)
        x, y = prev_x, prev_y


def edit_script(a: Sequence[str], b: Sequence[str]) -> list[Edit]:
    return list(backtrack(a, b))[::-1]


def hunks(a: Sequence[str], b: Sequence[str]) -> list[Hunk]:
    """Collapse an edit script into replaced ranges of the old sequence."""
    result = []
    for changed, group in groupby(edit_script(a, b), key=lambda e: e.tag != " "):
        if changed:
            edits = list(group)
            start = edits[0].old
            removed = sum(e.tag == "-" for e in edits)
            added = tuple(e.text for e in edits if e.tag == "+")
            result.append(Hunk(start, start + removed, added))
    return result


def context_groups(script: list[Edit], context: int) -> Iterator[list[Edit]]:
    changed = [i for i, e in enumerate(script) if e.tag != " "]
    if not changed:
        return
    first = last = changed[0]
    for index in changed[1:]:
        if index - last > 2 * context + 1:
            yield script[max(0, first - context):last + context + 1]
            first = index
        last = index
    yield script[max(0, first - context):last + context + 1]


def unified(a_name: str, a: list[str], b_name: str, b: list[str], context: int) -> Iterator[str]:
    groups = list(context_groups(edit_script(a, b), context))
    if not groups:
        yield f"{a_name} and {b_name} are identical"
        return
    yield f"--- {a_name}"
    yield f"+++ {b_name}"
    for group in groups:
        old_len = sum(e.tag != "+" for e in group)
        new_len = sum(e.tag != "-" for e in group)
        old_at = group[0].old + (1 if old_len else 0)
        new_at = group[0].new + (1 if new_len else 0)
        yield f"@@ -{old_at},{old_len} +{new_at},{new_len} @@"
        yield from (e.tag + e.text for e in group)


def word_changes(a: list[str], b: list[str]) -> str:
    old = " ".join(a).split()
    new = " ".join(b).split()
    pieces = []
    for tag, group in groupby(edit_script(old, new), key=lambda e: e.tag):
        text = " ".join(e.text for e in group)
        match tag:
            case "-":
                pieces.append(f"[-{text}-]")
            case "+":
                pieces.append(f"{{+{text}+}}")
            case _:
                pieces.append(text)
    return " ".join(pieces)


def find_block(lines: list[str], block: list[str], guess: int) -> int | None:
    """Return the position of block closest to guess, or None."""
    spots = range(len(lines) - len(block) + 1)
    matches = (i for i in spots if lines[i:i + len(block)] == block)
    return min(matches, key=lambda i: abs(i - guess), default=None)


def apply_patch(old: list[str], new: list[str], target: list[str]) -> list[str]:
    # Locate every hunk in the untouched target first, then edit from the bottom up.
    places = []
    drift = used = 0
    for number, hunk in enumerate(hunks(old, new), 1):
        lead = old[max(0, hunk.start - 2):hunk.start]
        removed = old[hunk.start:hunk.stop]
        trail = old[hunk.stop:hunk.stop + 2]
        nominal = hunk.start - len(lead)
        at = find_block(target, lead + removed + trail, nominal + drift)
        if at is None or at + len(lead) < used:
            raise DiffError(f"hunk {number} does not apply")
        begin = at + len(lead)
        used = begin + len(removed)
        drift = at - nominal
        places.append((begin, used, hunk.lines))
    result = list(target)
    for begin, end, lines in reversed(places):
        result[begin:end] = lines
    return result


def overlaps(x: Hunk, y: Hunk) -> bool:
    return x.start <= y.stop and y.start <= x.stop


def rebuild(base: list[str], changes: Iterable[Hunk], start: int, stop: int) -> list[str]:
    """The text of base[start:stop] after one side's changes."""
    out, at = [], start
    for h in changes:
        out += base[at:h.start]
        out += h.lines
        at = h.stop
    return out + base[at:stop]


def merge3(base: list[str], ours: list[str], theirs: list[str]) -> tuple[list[str], int]:
    pending = sorted(
        [(h, "ours") for h in hunks(base, ours)] + [(h, "theirs") for h in hunks(base, theirs)],
        key=lambda item: (item[0].start, item[0].stop),
    )
    merged, position, conflicts = [], 0, 0
    while pending:
        cluster = [pending.pop(0)]
        start, stop = cluster[0][0].start, cluster[0][0].stop
        while pending and overlaps(Hunk(start, stop, ()), pending[0][0]):
            cluster.append(pending.pop(0))
            stop = max(stop, cluster[-1][0].stop)
        sides = {
            side: rebuild(base, [h for h, s in cluster if s == side], start, stop)
            for side in ("ours", "theirs")
        }
        touched = {side for _, side in cluster}
        merged += base[position:start]
        if len(touched) == 1:
            merged += sides[touched.pop()]
        elif sides["ours"] == sides["theirs"]:
            merged += sides["ours"]
        else:
            conflicts += 1
            merged += ["<<<<<<< ours", *sides["ours"], "=======", *sides["theirs"], ">>>>>>> theirs"]
        position = stop
    return merged + base[position:], conflicts


def lookup(docs: dict[str, list[str]], name: str) -> list[str]:
    try:
        return docs[name]
    except KeyError:
        raise DiffError(f"unknown document {name!r}") from None


def run_command(words: list[str], docs: dict[str, list[str]]) -> Iterator[str]:
    match words:
        case ["diff", a, b, *rest] if len(rest) <= 1:
            if rest and not rest[0].isdigit():
                raise DiffError(f"context must be a number, not {rest[0]!r}")
            context = int(rest[0]) if rest else 3
            yield from unified(a, lookup(docs, a), b, lookup(docs, b), context)
        case ["stat", a, b]:
            script = edit_script(lookup(docs, a), lookup(docs, b))
            added = sum(e.tag == "+" for e in script)
            removed = sum(e.tag == "-" for e in script)
            total = len(docs[a]) + len(docs[b])
            same = 2 * (len(script) - added - removed)
            similarity = same / total if total else 1.0
            yield f"{a} -> {b}: +{added} -{removed}, {similarity:.0%} similar"
        case ["words", a, b]:
            yield word_changes(lookup(docs, a), lookup(docs, b))
        case ["apply", a, b, target, new]:
            docs[new] = apply_patch(lookup(docs, a), lookup(docs, b), lookup(docs, target))
            yield f"patched {target} into {new} ({len(docs[new])} lines)"
        case ["merge", base, ours, theirs, new]:
            docs[new], conflicts = merge3(*(lookup(docs, n) for n in (base, ours, theirs)))
            yield f"merged into {new}: {conflicts} conflict{'' if conflicts == 1 else 's'}"
        case ["print", name]:
            for number, line in enumerate(lookup(docs, name), 1):
                yield f"{number:3}| {line}"
        case [("diff" | "stat" | "words" | "apply" | "merge" | "print" | "doc") as verb, *_]:
            raise DiffError(f"wrong arguments for {verb}")
        case _:
            raise DiffError(f"unknown command {words[0]!r}")


def main() -> None:
    docs: dict[str, list[str]] = {}
    numbered = enumerate((line.rstrip("\n") for line in sys.stdin), 1)
    for number, line in numbered:
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        if words[0] == "doc" and len(words) == 2:
            body = []
            for _, text in numbered:
                if text == "end":
                    docs[words[1]] = body
                    break
                body.append(text)
            else:
                print(f"line {number}: document {words[1]} is missing 'end'")
            continue
        try:
            for output in run_command(words, docs):
                print(output)
        except DiffError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
