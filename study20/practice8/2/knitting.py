"""Check and chart knitting patterns.

A pattern file holds one or more patterns:

    pattern NAME
    cast on 12
    row 1: k2, *p2, k2; rep from *
    rows 2-4: k to end
    repeat 1-2 x3
    end

Terms are a stitch with an optional count (k2, p, yo, k2tog, ssk, m1), a group
with a count such as (k1, p1)x3, and 'STITCH to end' or 'STITCH to last N'.
Each row is expanded against the stitches left on the needle by the one before.
"""

from __future__ import annotations

import re
import sys
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from itertools import chain, groupby, islice
from typing import ClassVar, NamedTuple


class Stitch(NamedTuple):
    name: str
    uses: int
    makes: int
    right_side: str
    wrong_side: str

    @property
    def change(self) -> int:
        return self.makes - self.uses

    def symbol(self, row: int) -> str:
        """Charts show the right side, so even rows use the other symbol."""
        return self.right_side if row % 2 else self.wrong_side


STITCHES = {
    stitch.name: stitch
    for stitch in (
        Stitch("k", 1, 1, ".", "-"),
        Stitch("p", 1, 1, "-", "."),
        Stitch("sl", 1, 1, "v", "v"),
        Stitch("yo", 0, 1, "o", "o"),
        Stitch("m1", 0, 1, "+", "+"),
        Stitch("kfb", 1, 2, "Y", "Y"),
        Stitch("k2tog", 2, 1, "/", "/"),
        Stitch("ssk", 2, 1, "\\", "\\"),
        Stitch("s2kp", 3, 1, "^", "^"),
        Stitch("bo", 1, 0, "x", "x"),
    )
}


class PatternError(Exception):
    """The text of a pattern is not understood."""


class StitchCountError(PatternError):
    def __init__(self, row: int, needed: int, available: int) -> None:
        verb = "needs" if needed > available else "only uses"
        super().__init__(f"row {row} {verb} {needed} of {available} stitches")
        self.missing = needed - available


def consumed(stitches: Iterable[Stitch]) -> int:
    return sum(stitch.uses for stitch in stitches)


class Term(ABC):
    """Part of a row; expands to stitches given how many are left."""

    @abstractmethod
    def expand(self, left: int) -> list[Stitch]: ...


@dataclass(frozen=True)
class Plain(Term):
    stitch: Stitch
    count: int = 1

    def expand(self, left: int) -> list[Stitch]:
        return [self.stitch] * self.count


@dataclass(frozen=True)
class Group(Term):
    terms: tuple[Term, ...]
    count: int

    def expand(self, left: int) -> list[Stitch]:
        return expand_all(self.terms * self.count, left)


@dataclass(frozen=True)
class UntilLast(Term):
    stitch: Stitch
    keep: int = 0

    def expand(self, left: int) -> list[Stitch]:
        span = max(left - self.keep, 0)
        times, over = divmod(span, self.stitch.uses)
        if over:
            raise PatternError(f"{self.stitch.name} does not fit evenly in {span}")
        return [self.stitch] * times


@dataclass(frozen=True)
class RepeatFrom(Term):
    """'*...; rep from *', leaving room for whatever follows."""

    terms: tuple[Term, ...]
    keep: int = 0

    def expand(self, left: int) -> list[Stitch]:
        result: list[Stitch] = []
        while left > self.keep:
            section = expand_all(self.terms, left)
            if (used := consumed(section)) == 0:
                raise PatternError("the repeated section uses no stitches")
            if used > left - self.keep:
                raise PatternError(
                    f"repeat of {used} does not fit the last {left - self.keep}"
                )
            result += section
            left -= used
        return result


def expand_all(terms: Iterable[Term], left: int) -> list[Stitch]:
    result: list[Stitch] = []
    for term in terms:
        section = term.expand(left)
        left -= consumed(section)
        result += section
    return result


class RowParser:
    TOKEN: ClassVar[re.Pattern[str]] = re.compile(
        r"\s*(?:(?P<word>[a-z]\w*)|(?P<number>\d+)|(?P<mark>[*(),;]))"
    )

    def __init__(self, text: str) -> None:
        self.tokens = list(self._scan(text.strip()))
        self.index = 0

    def _scan(self, text: str) -> Iterator[str]:
        position = 0
        while position < len(text):
            if not (match := self.TOKEN.match(text, position)):
                raise PatternError(f"cannot read {text[position:]!r}")
            yield match.group().strip()
            position = match.end()

    @property
    def current(self) -> str | None:
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def accept(self, *expected: str) -> bool:
        """Consume the given tokens if they all come next."""
        if tuple(islice(self.tokens, self.index, self.index + len(expected))) != expected:
            return False
        self.index += len(expected)
        return True

    def expect(self, *expected: str) -> None:
        if not self.accept(*expected):
            found = self.current or "end of row"
            raise PatternError(f"expected {' '.join(expected)!r}, found {found!r}")

    def parse(self) -> tuple[Term, ...]:
        terms = self.sequence()
        if self.current is not None:
            raise PatternError(f"unexpected {self.current!r}")
        return terms

    def sequence(self) -> tuple[Term, ...]:
        terms = [self.term()]
        while self.accept(","):
            terms.append(self.term())
        return tuple(terms)

    def term(self) -> Term:
        if self.accept("*"):
            terms = self.sequence()
            self.expect(";")
            self.expect("rep", "from", "*")
            return RepeatFrom(terms, self.keep() if self.accept("to") else 0)
        if self.accept("("):
            terms = self.sequence()
            self.expect(")")
            return Group(terms, self.group_count())
        return self.stitch()

    def group_count(self) -> int:
        word = self.current or ""
        if not (match := re.fullmatch(r"x(\d+)", word)):
            raise PatternError("a group needs a count such as x3")
        self.index += 1
        return int(match[1])

    def keep(self) -> int:
        if self.accept("end"):
            return 0
        self.expect("last")
        if not (word := self.current or "").isdecimal():
            raise PatternError("'to last' needs a number")
        self.index += 1
        return int(word)

    def stitch(self) -> Term:
        word = self.current or "end of row"
        self.index += 1
        count = 1
        if (stitch := STITCHES.get(word)) is None:
            match = re.fullmatch(r"([a-z]+)(\d+)", word)
            if not match or (stitch := STITCHES.get(match[1])) is None:
                raise PatternError(f"unknown stitch {word!r}")
            count = int(match[2])
        elif self.accept("to"):
            if stitch.uses == 0:
                raise PatternError(f"{word} can never reach the end")
            return UntilLast(stitch, self.keep())
        return Plain(stitch, count)


@dataclass(frozen=True)
class WorkedRow:
    number: int
    stitches: tuple[Stitch, ...]

    @property
    def total(self) -> int:
        return sum(stitch.makes for stitch in self.stitches)

    def chart(self) -> str:
        symbols = [stitch.symbol(self.number) for stitch in self.stitches]
        # Right side rows are worked, and so charted, from right to left.
        return "".join(reversed(symbols) if self.number % 2 else symbols)

    def written(self) -> str:
        runs = ((stitch.name, len(list(run))) for stitch, run in groupby(self.stitches))
        return ", ".join(name if n == 1 else f"{name}{n}" for name, n in runs)


@dataclass
class Pattern:
    name: str
    cast_on: int = 0
    rows: list[WorkedRow] = field(default_factory=list)

    @property
    def on_needle(self) -> int:
        return self.rows[-1].total if self.rows else self.cast_on

    def work(self, terms: Sequence[Term]) -> None:
        number = len(self.rows) + 1
        available = self.on_needle
        stitches = tuple(expand_all(terms, available))
        if (needed := consumed(stitches)) != available:
            raise StitchCountError(number, needed, available)
        self.rows.append(WorkedRow(number, stitches))


class PatternReader:
    """Feeds lines to the current pattern, tracking how rows were defined."""

    ROW = re.compile(r"rows? (\d+)(?:-(\d+))?: *(.*)")
    REPEAT = re.compile(r"repeat (\d+)-(\d+) x(\d+)")

    def __init__(self, name: str) -> None:
        self.pattern = Pattern(name)
        self.instructions: list[tuple[Term, ...]] = []

    def add(self, terms: tuple[Term, ...]) -> None:
        self.pattern.work(terms)
        self.instructions.append(terms)

    def read(self, line: str) -> None:
        if match := re.fullmatch(r"cast on (\d+)", line):
            if self.pattern.rows:
                raise PatternError("cast on must come before the first row")
            self.pattern.cast_on = int(match[1])
        elif match := self.ROW.fullmatch(line):
            first, last = int(match[1]), int(match[2] or match[1])
            if first != (due := len(self.instructions) + 1):
                raise PatternError(f"expected row {due}, found row {first}")
            terms = RowParser(match[3]).parse()
            for _ in range(first, last + 1):
                self.add(terms)
        elif match := self.REPEAT.fullmatch(line):
            first, last, times = map(int, match.groups())
            if not 1 <= first <= last <= len(self.instructions):
                raise PatternError(f"rows {first}-{last} are not all written yet")
            for terms in self.instructions[first - 1 : last] * times:
                self.add(terms)
        else:
            raise PatternError(f"cannot understand {line!r}")


def report(pattern: Pattern) -> Iterator[str]:
    yield f"== {pattern.name}: cast on {pattern.cast_on}, {len(pattern.rows)} rows"
    width = max((len(row.stitches) for row in pattern.rows), default=0)
    for row in reversed(pattern.rows):
        left, right = ("", row.number) if row.number % 2 else (row.number, "")
        yield f"{left:>3} {row.chart():^{width}} {right:<3}".rstrip()
    for row in pattern.rows:
        yield f"  {row.number:>2}: {row.written()} ({row.total})"
    counts = Counter(s.name for s in chain.from_iterable(r.stitches for r in pattern.rows))
    ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
    yield "  stitches: " + (", ".join(f"{name} {n}" for name, n in ranked) or "none")
    shaping = sum(STITCHES[name].change * n for name, n in counts.items())
    yield f"  shaping {shaping:+d}, {pattern.on_needle} left on the needle"


def main() -> None:
    reader: PatternReader | None = None
    skipping = False
    for number, raw in enumerate(sys.stdin, start=1):
        if not (line := raw.split("#", 1)[0].strip().lower()):
            continue
        if line.startswith("pattern "):
            reader = PatternReader(line.removeprefix("pattern ").title())
            skipping = False
        elif skipping:
            continue
        elif reader is None:
            print(f"line {number}: no pattern has been started")
        elif line == "end":
            print("\n".join(report(reader.pattern)))
            reader = None
        else:
            try:
                reader.read(line)
            except PatternError as error:
                print(f"!! {reader.pattern.name}, line {number}: {error}")
                skipping = True


if __name__ == "__main__":
    main()
