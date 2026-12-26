"""Score a sailing regatta with the low point system.

Input is divided into sections:

    [event]      key = value settings: name, discards (e.g. "4:1 8:2"), handicap
    [boats]      sail number, helm, club and rating, separated by commas
    [race NAME]  one finisher per line: SAIL H:MM:SS, or SAIL CODE (DNF, OCS, ...)

Boats missing from a race score DNC. Problems are reported and skipped.
"""

from __future__ import annotations

import sys
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum
from fractions import Fraction
from functools import total_ordering
from itertools import groupby, zip_longest
from operator import attrgetter
from typing import ClassVar, NamedTuple, Self


class RegattaError(Exception):
    def __init__(self, message: str, *, line: int | None = None) -> None:
        super().__init__(message)
        self.line = line

    def __str__(self) -> str:
        where = f"line {self.line}: " if self.line is not None else ""
        return where + super().__str__()


class Code(Enum):
    """Scoring codes: what is added to a base count, and discardability."""

    DNC = ("did not come to the start", 1, True)
    DNS = ("did not start", 1, True)
    OCS = ("over the line at the start", 1, True)
    DNF = ("did not finish", 1, True)
    DSQ = ("disqualified", 1, True)
    DNE = ("disqualified, not excludable", 1, False)

    def __init__(self, meaning: str, penalty: int, excludable: bool) -> None:
        self.meaning = meaning
        self.penalty = penalty
        self.excludable = excludable


@total_ordering
@dataclass(frozen=True)
class Elapsed:
    seconds: Fraction

    @classmethod
    def parse(cls, text: str) -> Self:
        parts = text.split(":")
        if len(parts) != 3 or not all(part.isdigit() for part in parts):
            raise RegattaError(f"bad time {text!r}")
        hours, minutes, seconds = map(int, parts)
        if minutes >= 60 or seconds >= 60:
            raise RegattaError(f"time out of range {text!r}")
        return cls(Fraction(hours * 3600 + minutes * 60 + seconds))

    def corrected(self, rating: int) -> Self:
        """Portsmouth yardstick: a higher rating means a slower boat."""
        return type(self)(self.seconds * 1000 / rating)

    def __lt__(self, other: object) -> bool:
        if not isinstance(other, Elapsed):
            return NotImplemented
        return self.seconds < other.seconds

    def __str__(self) -> str:
        minutes, seconds = divmod(round(self.seconds), 60)
        hours, minutes = divmod(minutes, 60)
        return f"{hours}:{minutes:02}:{seconds:02}"


class Boat(NamedTuple):
    sail: str
    helm: str
    club: str
    rating: int = 1000


class Score(NamedTuple):
    points: Fraction
    code: Code | None = None

    @property
    def excludable(self) -> bool:
        return self.code is None or self.code.excludable

    def __format__(self, spec: str) -> str:
        text = f"{float(self.points):.1f}"
        if self.code is not None:
            text += f" {self.code.name}"
        return format(text, spec)


@dataclass
class Race:
    name: str
    times: dict[str, Elapsed] = field(default_factory=dict)
    codes: dict[str, Code] = field(default_factory=dict)

    def record(self, sail: str, result: str) -> None:
        if sail in self.times or sail in self.codes:
            raise RegattaError(f"{sail} already has a result in race {self.name}")
        if result.upper() in Code.__members__:
            self.codes[sail] = Code[result.upper()]
        else:
            self.times[sail] = Elapsed.parse(result)

    def order(self, boats: dict[str, Boat]) -> list[tuple[Elapsed, list[str]]]:
        """Finishers grouped by corrected time, fastest first."""
        finishers = sorted(
            (time.corrected(boats[sail].rating), sail)
            for sail, time in self.times.items()
        )
        return [
            (time, [sail for _, sail in tied])
            for time, tied in groupby(finishers, key=lambda pair: pair[0])
        ]

    def scores(self, boats: dict[str, Boat]) -> dict[str, Score]:
        result: dict[str, Score] = {}
        place = 1
        for _, tied in self.order(boats):
            # Tied boats share the average of the places they occupy.
            shared = Fraction(sum(range(place, place + len(tied))), len(tied))
            result.update((sail, Score(shared)) for sail in tied)
            place += len(tied)
        for sail in boats.keys() - result.keys():
            code = self.codes.get(sail, Code.DNC)
            result[sail] = Score(Fraction(len(boats) + code.penalty), code)
        return result


@total_ordering
class Standing:
    """A boat's series result, ordered by the usual tie-break rules."""

    def __init__(self, boat: Boat, scores: list[Score], discards: int) -> None:
        self.boat = boat
        self.scores = scores
        candidates = sorted(
            (i for i, score in enumerate(scores) if score.excludable),
            key=lambda i: (-scores[i].points, i),
        )
        self.dropped = frozenset(candidates[:discards])

    @property
    def total(self) -> Fraction:
        return sum((score.points for score in self.scores), start=Fraction(0))

    @property
    def net(self) -> Fraction:
        return self.total - sum(self.scores[i].points for i in self.dropped)

    @property
    def key(self) -> tuple[Fraction, list[Fraction], list[Fraction]]:
        kept = sorted(
            s.points for i, s in enumerate(self.scores) if i not in self.dropped
        )
        latest_first = [score.points for score in reversed(self.scores)]
        return self.net, kept, latest_first

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Standing) and self.key == other.key

    def __lt__(self, other: Standing) -> bool:
        return self.key < other.key

    def cells(self) -> Iterator[str]:
        for i, score in enumerate(self.scores):
            yield f"({score})" if i in self.dropped else f"{score}"


class Regatta:
    _sections: ClassVar[dict[str, Callable[[Regatta, str], None]]] = {}

    def __init__(self) -> None:
        self.name = "Untitled regatta"
        self.boats: dict[str, Boat] = {}
        self.races: list[Race] = []
        self.discard_steps: list[tuple[int, int]] = []
        self.problems: list[RegattaError] = []

    @staticmethod
    def section(name: str):
        def register(method: Callable[[Regatta, str], None]):
            Regatta._sections[name] = method
            return method

        return register

    @contextmanager
    def reporting(self, line: int) -> Iterator[None]:
        """Collect errors raised in the body, tagged with the line number."""
        try:
            yield
        except RegattaError as error:
            error.line = line
            self.problems.append(error)

    def load(self, lines: Iterable[str]) -> None:
        handler: Callable[[Regatta, str], None] | None = None
        for number, raw in enumerate(lines, start=1):
            if not (line := raw.split("#", 1)[0].strip()):
                continue
            with self.reporting(number):
                if line.startswith("[") and line.endswith("]"):
                    handler = None  # skip the body if the header is bad
                    handler = self.open_section(line[1:-1])
                elif handler is not None:
                    handler(self, line)

    def open_section(self, header: str) -> Callable[[Regatta, str], None]:
        kind, _, title = header.partition(" ")
        if kind not in self._sections:
            raise RegattaError(f"unknown section {header!r}")
        if kind == "race":
            self.races.append(Race(title or str(len(self.races) + 1)))
        return self._sections[kind]

    @property
    def discards(self) -> int:
        """Number of scores each boat drops, given the races sailed."""
        steps = sorted(self.discard_steps)
        index = bisect_right(steps, len(self.races), key=lambda step: step[0])
        return steps[index - 1][1] if index else 0

    def standings(self) -> list[Standing]:
        by_race = [race.scores(self.boats) for race in self.races]
        return sorted(
            Standing(boat, [scores[sail] for scores in by_race], self.discards)
            for sail, boat in self.boats.items()
        )


@Regatta.section("event")
def read_setting(regatta: Regatta, line: str) -> None:
    key, _, value = (part.strip() for part in line.partition("="))
    match key:
        case "name":
            regatta.name = value
        case "discards":
            try:
                steps = [tuple(map(int, step.split(":"))) for step in value.split()]
                regatta.discard_steps = [(races, count) for races, count in steps]
            except ValueError:
                raise RegattaError(f"bad discard profile {value!r}") from None
        case _:
            raise RegattaError(f"unknown setting {key!r}")


@Regatta.section("boats")
def read_boat(regatta: Regatta, line: str) -> None:
    match [part.strip() for part in line.split(",")]:
        case [sail, helm, club]:
            boat = Boat(sail, helm, club)
        case [sail, helm, club, rating] if rating.isdigit() and int(rating) > 0:
            boat = Boat(sail, helm, club, int(rating))
        case _:
            raise RegattaError(f"bad boat entry {line!r}")
    if boat.sail in regatta.boats:
        raise RegattaError(f"duplicate sail number {boat.sail}")
    regatta.boats[boat.sail] = boat


@Regatta.section("race")
def read_result(regatta: Regatta, line: str) -> None:
    match line.split():
        case [sail, result] if sail in regatta.boats:
            regatta.races[-1].record(sail, result)
        case [sail, _]:
            raise RegattaError(f"unknown boat {sail}")
        case _:
            raise RegattaError(f"expected 'SAIL RESULT', got {line!r}")


def print_table(rows: list[list[str]]) -> None:
    widths = [max(map(len, column)) for column in zip_longest(*rows, fillvalue="")]
    for row in rows:
        print("  ".join(f"{c:<{w}}" for c, w in zip(row, widths)).rstrip())


def print_report(regatta: Regatta) -> None:
    print(f"{regatta.name}\n{'=' * len(regatta.name)}")
    for race in regatta.races:
        print(f"\nRace {race.name}")
        for time, sails in race.order(regatta.boats):
            print(f"  {time}  {', '.join(sails)}")
        for sail, code in sorted(race.codes.items()):
            print(f"  {code.name:<7}  {sail} ({code.meaning})")

    standings = regatta.standings()
    print(f"\nSeries: {len(regatta.races)} races, {regatta.discards} discard(s)")
    rows = [["Pos", "Sail", "Helm", *(r.name for r in regatta.races), "Total", "Net"]]
    for position, standing in enumerate(standings, start=1):
        boat = standing.boat
        numbers = (f"{float(n):.1f}" for n in (standing.total, standing.net))
        rows.append([str(position), boat.sail, boat.helm, *standing.cells(), *numbers])
    print_table(rows)

    clubs: defaultdict[str, list[Standing]] = defaultdict(list)
    for standing in standings:
        clubs[standing.boat.club].append(standing)
    print("\nClub team prize (best two boats)")
    teams = {
        club: sum(map(attrgetter("net"), members[:2]))
        for club, members in clubs.items()
        if len(members) >= 2
    }
    for club, points in sorted(teams.items(), key=lambda item: (item[1], item[0])):
        print(f"  {club:<12}{float(points):>6.1f}")


def main() -> None:
    regatta = Regatta()
    regatta.load(sys.stdin)
    if regatta.boats and regatta.races:
        print_report(regatta)
    else:
        print("Nothing to score.")
    if regatta.problems:
        print(f"\n{len(regatta.problems)} problem(s)")
        for problem in regatta.problems:
            print(f"  {problem}")


if __name__ == "__main__":
    main()
