"""Weaving draft analyser for shaft looms.

Reads one or more drafts from standard input and prints, for each one, the
drawdown (the picture of the cloth), a colour-and-weave preview, yarn counts,
the longest floats, the smallest repeat and whether the cloth holds together.

Input format, '#' starting a comment:

    draft Plain twill
    shafts 4
    threading 1-4 x4            a sequence: numbers, runs (4-1) and repeats
    tieup 1 = 1 2               treadle 1 raises shafts 1 and 2
    treadling (1-4) x2 1        parentheses group what a repeat applies to
    warp blue x8 white x8       colours, repeated to fill the width
    weft white
    maxfloat 3
    end
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

MAX_SHAFTS = 32
MAX_THREADS = 400
TOKEN = re.compile(r"\s*(?:(?P<run>\d+-\d+)|(?P<times>x\d+)|(?P<item>\w+)|(?P<paren>[()]))")


class DraftError(Exception):
    """A mistake in the text of a draft."""


@dataclass
class Draft:
    name: str
    shafts: int = 4
    threading: list[int] = field(default_factory=list)
    treadling: list[int] = field(default_factory=list)
    tieup: dict[int, frozenset[int]] = field(default_factory=dict)
    warp: list[str] = field(default_factory=lambda: ["dark"])
    weft: list[str] = field(default_factory=lambda: ["light"])
    max_float: int = 5


@dataclass(frozen=True)
class Float:
    """A thread passing over several others without being caught."""

    length: int
    kind: str
    thread: int
    start: int

    def __str__(self) -> str:
        across = "pick" if self.kind == "warp" else "end"
        last = self.start + self.length - 1
        return (f"{self.length} on {self.kind} thread {self.thread}, "
                f"{across}s {self.start}-{last}")


# ---------------------------------------------------------------- sequences

def tokenize(text: str) -> list[tuple[str, str]]:
    tokens = []
    position = 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise DraftError(f"cannot read {text[position:].strip()!r}")
        tokens.append((match.lastgroup, match.group(match.lastgroup)))
        position = match.end()
    return tokens


def expand_run(text: str) -> list[str]:
    first, last = map(int, text.split("-"))
    step = 1 if last >= first else -1
    return [str(number) for number in range(first, last + step, step)]


def expand_sequence(text: str) -> list[str]:
    """Expand runs, groups and repeats: '(1-3 5) x2' gives 1 2 3 5 1 2 3 5."""
    # Each stack level holds its finished items and where the last one began,
    # which is what a following 'xN' repeats.
    stack: list[tuple[list[str], int | None]] = [([], None)]
    for kind, value in tokenize(text):
        items, last_start = stack[-1]
        if value == "(":
            stack.append(([], None))
            continue
        if value == ")":
            if len(stack) == 1:
                raise DraftError("')' without '('")
            stack.pop()
            outer, _ = stack[-1]
            stack[-1] = (outer, len(outer))
            outer.extend(items)
        elif kind == "times":
            if last_start is None:
                raise DraftError(f"nothing for {value} to repeat")
            count = int(value[1:])
            if not 1 <= count <= MAX_THREADS:
                raise DraftError(f"a repeat must be from x1 to x{MAX_THREADS}")
            items.extend(items[last_start:] * (count - 1))
            stack[-1] = (items, None)
        else:
            stack[-1] = (items, len(items))
            items.extend(expand_run(value) if kind == "run" else [value])
        if len(stack[-1][0]) > MAX_THREADS:
            raise DraftError(f"more than {MAX_THREADS} threads")
    if len(stack) > 1:
        raise DraftError("'(' is never closed")
    if not stack[0][0]:
        raise DraftError("the sequence is empty")
    return stack[0][0]


def expand_numbers(text: str) -> list[int]:
    items = expand_sequence(text)
    for item in items:
        if not item.isdigit():
            raise DraftError(f"expected a number, found {item!r}")
    return [int(item) for item in items]


# ------------------------------------------------------------------ parsing

def apply_setting(draft: Draft, keyword: str, rest: str) -> None:
    match keyword:
        case "shafts":
            if not rest.isdigit() or not 2 <= int(rest) <= MAX_SHAFTS:
                raise DraftError(f"shafts must be from 2 to {MAX_SHAFTS}")
            draft.shafts = int(rest)
        case "threading":
            draft.threading = expand_numbers(rest)
        case "treadling":
            draft.treadling = expand_numbers(rest)
        case "tieup":
            treadle, equals, raised = rest.partition("=")
            if not equals or not treadle.strip().isdigit():
                raise DraftError("write a tie-up as 'tieup TREADLE = SHAFTS'")
            number = int(treadle)
            if number in draft.tieup:
                raise DraftError(f"treadle {number} is tied up twice")
            draft.tieup[number] = frozenset(expand_numbers(raised))
        case "warp":
            draft.warp = expand_sequence(rest)
        case "weft":
            draft.weft = expand_sequence(rest)
        case "maxfloat":
            if not rest.isdigit() or int(rest) < 1:
                raise DraftError("maxfloat must be a positive number")
            draft.max_float = int(rest)
        case _:
            raise DraftError(f"unknown setting {keyword!r}")


def check_draft(draft: Draft) -> list[str]:
    """Return everything that stops the draft from being woven."""
    problems = []
    if not draft.threading:
        problems.append("there is no threading")
    if not draft.treadling:
        problems.append("there is no treadling")
    for shaft in sorted(set(draft.threading)):
        if not 1 <= shaft <= draft.shafts:
            problems.append(f"threading uses shaft {shaft}, the loom has {draft.shafts}")
    for treadle, raised in sorted(draft.tieup.items()):
        missing = sorted(shaft for shaft in raised if not 1 <= shaft <= draft.shafts)
        if missing:
            listed = ", ".join(map(str, missing))
            problems.append(f"treadle {treadle} raises missing shaft {listed}")
    for treadle in sorted(set(draft.treadling) - draft.tieup.keys()):
        problems.append(f"treadle {treadle} is used but not tied up")
    return problems


def read_drafts(lines: list[str]) -> list[tuple[Draft, list[str]]]:
    """Return every draft along with the problems found in it."""
    drafts = []
    current: Draft | None = None
    problems: list[str] = []

    def finish() -> None:
        if current is not None:
            # Faulty lines leave gaps, so further checks would only mislead.
            drafts.append((current, problems or check_draft(current)))

    for number, raw in enumerate(lines, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        keyword, _, rest = line.partition(" ")
        rest = rest.strip()
        if keyword == "draft":
            finish()
            current, problems = Draft(rest or "untitled"), []
        elif current is None:
            print(f"line {number}: ignored, not inside a draft: {line}")
        elif keyword == "end":
            finish()
            current = None
        else:
            try:
                apply_setting(current, keyword, rest)
            except DraftError as error:
                problems.append(f"line {number}: {error}")
    finish()
    return drafts


# ----------------------------------------------------------------- analysis

def weave(draft: Draft) -> list[list[bool]]:
    """Return the drawdown: cloth[pick][end] is True where the warp is on top."""
    return [
        [shaft in draft.tieup[treadle] for shaft in draft.threading]
        for treadle in draft.treadling
    ]


def runs(values: list[bool], wanted: bool) -> list[tuple[int, int]]:
    """Return (start, length) for each unbroken run of the wanted value."""
    found = []
    start = None
    for index, value in enumerate([*values, not wanted]):
        if value == wanted and start is None:
            start = index
        elif value != wanted and start is not None:
            found.append((start, index - start))
            start = None
    return found


def find_floats(cloth: list[list[bool]]) -> list[Float]:
    """List floats on the face of the cloth, longest first."""
    floats = []
    for end, column in enumerate(zip(*cloth), 1):
        for start, length in runs(list(column), True):
            floats.append(Float(length, "warp", end, start + 1))
    for pick, row in enumerate(cloth, 1):
        for start, length in runs(row, False):
            floats.append(Float(length, "weft", pick, start + 1))
    floats.sort(key=lambda f: (-f.length, f.kind, f.thread, f.start))
    return floats


def period(sequence: list) -> int:
    """Return the length of the shortest unit which the sequence repeats."""
    for size in range(1, len(sequence)):
        if all(a == b for a, b in zip(sequence, sequence[size:])):
            return size
    return len(sequence)


def separable_layer(cloth: list[list[bool]]) -> tuple[set[int], set[int]] | None:
    """Find ends and picks lying wholly on top of all the others, if any.

    Draw an arrow from the lower to the upper thread at every crossing.  The
    threads reachable from any one thread form a layer with nothing above it,
    so the cloth holds together only when every thread reaches every other.
    """
    ends, picks = len(cloth[0]), len(cloth)
    for origin in range(ends + picks):
        seen = {origin}
        frontier = [origin]
        while frontier:
            thread = frontier.pop()
            if thread < ends:
                above = [ends + p for p in range(picks) if not cloth[p][thread]]
            else:
                above = [e for e in range(ends) if cloth[thread - ends][e]]
            fresh = [other for other in above if other not in seen]
            seen.update(fresh)
            frontier.extend(fresh)
        if len(seen) < ends + picks:
            return ({t + 1 for t in seen if t < ends},
                    {t - ends + 1 for t in seen if t >= ends})
    return None


# ---------------------------------------------------------------- reporting

def cycle_to(colours: list[str], length: int) -> list[str]:
    return [colours[index % len(colours)] for index in range(length)]


def colour_letters(colours: list[str]) -> dict[str, str]:
    """Give each colour a letter of its own, from its name where possible."""
    letters: dict[str, str] = {}
    for colour in dict.fromkeys(colours):
        choices = colour.upper() + "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        letters[colour] = next(
            (c for c in choices if c not in letters.values()), "?")
    return letters


def describe_threads(numbers: set[int], singular: str) -> str:
    if not numbers:
        return f"no {singular}s"
    label = singular if len(numbers) == 1 else singular + "s"
    return f"{label} {' '.join(map(str, sorted(numbers)))}"


def report(draft: Draft) -> None:
    cloth = weave(draft)
    ends, picks = len(draft.threading), len(draft.treadling)
    warp, weft = cycle_to(draft.warp, ends), cycle_to(draft.weft, picks)
    letters = colour_letters(warp + weft)

    print(f"{ends} ends x {picks} picks on {draft.shafts} shafts")
    idle = set(range(1, draft.shafts + 1)) - set(draft.threading)
    if idle:
        print(f"unused: {describe_threads(idle, 'shaft')}")

    print("drawdown" + " " * max(4, ends - 2) + "colours")
    for row, weft_colour in zip(cloth, weft):
        structure = "".join("#" if up else "." for up in row)
        face = "".join(
            letters[warp_colour if up else weft_colour]
            for up, warp_colour in zip(row, warp))
        print(f"  {structure:<{max(ends, 6)}}    {face}")

    print("key: " + ", ".join(f"{letter}={name}" for name, letter in letters.items()))
    for label, threads in (("warp", warp), ("weft", weft)):
        counts = Counter(threads).most_common()
        print(f"{label} yarn: " + ", ".join(f"{name} {n}" for name, n in counts))

    raised = sum(map(sum, cloth))
    print(f"warp on the face: {100 * raised / (ends * picks):.1f}%")
    columns = list(zip(*cloth))
    print(f"structure repeat: {period(columns)} ends x {period(cloth)} picks")

    floats = find_floats(cloth)
    print(f"longest float: {floats[0]}")
    too_long = [f for f in floats if f.length > draft.max_float]
    if too_long:
        print(f"warning: {len(too_long)} floats longer than {draft.max_float}")

    layer = separable_layer(cloth)
    if layer is None:
        print("the cloth holds together")
    else:
        top = " and ".join(
            describe_threads(threads, name)
            for threads, name in zip(layer, ("end", "pick")) if threads)
        print(f"warning: the cloth falls apart, {top} can be lifted off")


def main() -> None:
    drafts = read_drafts(sys.stdin.read().splitlines())
    for draft, problems in drafts:
        print(f"== {draft.name} ==")
        if problems:
            print("cannot be woven:")
            for problem in problems:
                print(f"  - {problem}")
        else:
            report(draft)
        print()
    good = sum(not problems for _, problems in drafts)
    print(f"{len(drafts)} drafts read, {good} woven, {len(drafts) - good} rejected")


if __name__ == "__main__":
    main()
