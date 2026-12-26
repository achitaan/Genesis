"""Results service for a handicap sailing series (low points scoring).

The input has sections, each introduced by a line in square brackets. Within a
section, lines are comma separated; ';' starts a comment.

    [series]                      optional settings, KEY, VALUE
    name, Autumn Series
    discards, 3, 6                drop one score after 3 races, two after 6
    minimum, 1                    races needed before standings are given

    [boats]                       SAIL, NAME, CLASS, HANDICAP
    K12, Curlew, Solo, 1140       corrected time = elapsed x 1000 / handicap

    [race 1 14:00:00]             SAIL, FINISH TIME or CODE [, PENALTY]
    K12, 14:52:10
    K7, 14:55:31, 20%             scoring penalty, percent of the entries
    K9, DNF                       DNC DNS OCS DNF RET DSQ DNE or RDG (redress)

    [report]                      one request a line
    race, N                       results of a race
    standings [, CLASS]           the series table, optionally for one class
    boat, SAIL                    one boat's scores and how they add up
    duel, SAIL, SAIL              who beat whom

A boat with no entry in a race scores as DNC. Coded boats score one more than
the number of boats in the series; DNE cannot be discarded; RDG scores the
average of the boat's other races. Ties are broken by the best scores in order,
then by the latest race.
"""

import csv
import re
import sys
from collections.abc import Callable, Iterable, Iterator, Sequence
from decimal import ROUND_HALF_UP, Decimal
from functools import cmp_to_key, partial
from itertools import groupby
from typing import NamedTuple, NoReturn

CODES = ("DNC", "DNS", "OCS", "DNF", "RET", "DSQ", "DNE", "RDG")
TENTH = Decimal("0.1")


class InputError(Exception):
    pass


class Boat(NamedTuple):
    sail: str
    name: str
    boat_class: str
    handicap: int


class Entry(NamedTuple):
    sail: str
    elapsed: int | None  # seconds; None when a code is given instead
    code: str
    penalty: int


class Race(NamedTuple):
    number: int
    start: int
    entries: dict[str, Entry]


class Score(NamedTuple):
    points: Decimal
    code: str = ""
    discarded: bool = False

    def __str__(self) -> str:
        text = format_points(self.points) + (f" {self.code}" if self.code else "")
        return f"({text})" if self.discarded else text


class Standing(NamedTuple):
    boat: Boat
    scores: tuple[Score, ...]

    @property
    def net(self) -> Decimal:
        return sum((s.points for s in self.scores if not s.discarded), Decimal(0))

    @property
    def gross(self) -> Decimal:
        return sum((s.points for s in self.scores), Decimal(0))


class Series:
    """Everything read so far; the scoring functions below never change it."""

    def __init__(self) -> None:
        self.name = "Series"
        self.discards: tuple[int, ...] = ()
        self.minimum = 1
        self.boats: dict[str, Boat] = {}
        self.races: dict[int, Race] = {}

    def boat(self, sail: str) -> Boat:
        if sail not in self.boats:
            fail(f"no boat with sail number '{sail}'")
        return self.boats[sail]

    def race_order(self) -> list[Race]:
        return [race for _, race in sorted(self.races.items())]


def fail(message: str) -> NoReturn:
    raise InputError(message)


# --- small conversions -------------------------------------------------------


def parse_clock(text: str) -> int:
    match = re.fullmatch(r"(\d\d?):([0-5]\d):([0-5]\d)", text)
    if not match or int(match[1]) > 23:
        fail(f"'{text}' is not a time of day")
    hours, minutes, seconds = map(int, match.groups())
    return hours * 3600 + minutes * 60 + seconds


def parse_whole(text: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        fail(f"'{text}' is not a whole number from {low} to {high}")
    return int(text)


def format_time(seconds: int | Decimal) -> str:
    whole = int(Decimal(seconds).quantize(Decimal(1), ROUND_HALF_UP))
    minutes, rest = divmod(whole, 60)
    return f"{minutes // 60}:{minutes % 60:02}:{rest:02}"


def format_points(points: Decimal) -> str:
    return f"{points.normalize():f}"


def ordinal(number: int) -> str:
    if number % 100 in (11, 12, 13):
        return f"{number}th"
    return f"{number}{ {1: 'st', 2: 'nd', 3: 'rd'}.get(number % 10, 'th') }"


# --- scoring -----------------------------------------------------------------


def corrected(boat: Boat, entry: Entry) -> Decimal:
    """Corrected time in seconds, to a tenth."""
    assert entry.elapsed is not None
    time = Decimal(entry.elapsed) * 1000 / boat.handicap
    return time.quantize(TENTH, ROUND_HALF_UP)


def finishers(series: Series, race: Race) -> list[tuple[Decimal, Boat]]:
    timed = [
        (corrected(series.boats[entry.sail], entry), series.boats[entry.sail])
        for entry in race.entries.values()
        if entry.elapsed is not None
    ]
    return sorted(timed)


def finishing_points(series: Series, race: Race) -> dict[str, Decimal]:
    """Points by place; boats with equal times share the places they fill."""
    points = {}
    place = 1
    for _, group in groupby(finishers(series, race), key=lambda pair: pair[0]):
        tied = [boat.sail for _, boat in group]
        shared = Decimal(2 * place + len(tied) - 1) / 2
        points.update(dict.fromkeys(tied, shared))
        place += len(tied)
    return points


def race_scores(series: Series, race: Race) -> dict[str, Score]:
    """Score for every boat in the series; redress is left at zero for now."""
    worst = Decimal(len(series.boats) + 1)
    by_place = finishing_points(series, race)
    scores = {}
    for sail in series.boats:
        entry = race.entries.get(sail)
        if entry is None:
            scores[sail] = Score(worst, "DNC")
        elif entry.code:
            scores[sail] = Score(Decimal(0) if entry.code == "RDG" else worst, entry.code)
        elif entry.penalty:
            extra = (len(series.boats) * Decimal(entry.penalty) / 100).quantize(
                Decimal(1), ROUND_HALF_UP
            )
            scores[sail] = Score(min(by_place[sail] + extra, worst), "SCP")
        else:
            scores[sail] = Score(by_place[sail])
    return scores


def with_redress(scores: Sequence[Score], worst: Decimal) -> list[Score]:
    others = [score.points for score in scores if score.code != "RDG"]
    average = (
        (sum(others, Decimal(0)) / len(others)).quantize(TENTH, ROUND_HALF_UP)
        if others
        else worst
    )
    return [score._replace(points=average) if score.code == "RDG" else score for score in scores]


def with_discards(scores: Sequence[Score], count: int) -> tuple[Score, ...]:
    """Mark the worst scores as discarded, the earliest first among equals."""
    allowed = [i for i, score in enumerate(scores) if score.code != "DNE"]
    dropped = sorted(allowed, key=lambda i: (-scores[i].points, i))[:count]
    return tuple(score._replace(discarded=i in dropped) for i, score in enumerate(scores))


def compare_standings(a: Standing, b: Standing) -> int:
    """Net points, then best scores in order, then the latest race backwards."""

    def keys(standing: Standing) -> Iterator[object]:
        yield standing.net
        yield sorted(score.points for score in standing.scores if not score.discarded)
        yield [score.points for score in reversed(standing.scores)]

    for left, right in zip(keys(a), keys(b)):
        if left != right:
            return -1 if left < right else 1  # type: ignore[operator]
    return 0


def standings(series: Series) -> list[Standing]:
    races = series.race_order()
    table = [race_scores(series, race) for race in races]
    discards = sum(len(races) >= needed for needed in series.discards)
    worst = Decimal(len(series.boats) + 1)
    result = [
        Standing(boat, with_discards(with_redress([row[sail] for row in table], worst), discards))
        for sail, boat in series.boats.items()
    ]
    result.sort(key=cmp_to_key(compare_standings))
    return result


def placed(table: Iterable[Standing]) -> Iterator[tuple[int, Standing]]:
    """Number the standings, giving equal boats the same place."""
    place, previous = 0, None
    for index, standing in enumerate(table, start=1):
        if previous is None or compare_standings(previous, standing):
            place = index
        previous = standing
        yield place, standing


# --- reports -----------------------------------------------------------------


def print_table(rows: list[list[str]], left: int) -> None:
    """Print rows in columns; the first 'left' columns are left-aligned."""
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        cells = (
            text.ljust(width) if index < left else text.rjust(width)
            for index, (text, width) in enumerate(zip(row, widths))
        )
        print("  " + "  ".join(cells).rstrip())


def report_race(series: Series, number: str) -> None:
    race = series.races.get(parse_whole(number, 1, 99))
    if race is None:
        fail(f"race {number} has not been sailed")
    scores = race_scores(series, race)
    print(f"Race {race.number}, start {format_time(race.start)}")
    rows = [["sail", "name", "elapsed", "corrected", "points"]]
    for time, boat in finishers(series, race):
        elapsed = race.entries[boat.sail].elapsed
        assert elapsed is not None
        shown = [format_time(elapsed), format_time(time), str(scores[boat.sail])]
        rows.append([boat.sail, boat.name, *shown])
    coded = [entry for entry in race.entries.values() if entry.code]
    for entry in sorted(coded, key=lambda entry: (CODES.index(entry.code), entry.sail)):
        rows.append([entry.sail, series.boats[entry.sail].name, "-", "-", entry.code])
    print_table(rows, left=2)


def report_standings(series: Series, boat_class: str = "") -> None:
    races = series.race_order()
    if len(races) < max(1, series.minimum):
        fail(f"standings need {max(1, series.minimum)} race(s), {len(races)} sailed")
    table = [s for s in standings(series) if boat_class in ("", s.boat.boat_class)]
    if not table:
        fail(f"no boats in class '{boat_class}'")
    print(f"{series.name}{f', {boat_class} class' if boat_class else ''}: {len(races)} race(s)")
    rows = [["", "sail", "name", *(f"R{race.number}" for race in races), "gross", "net"]]
    for place, standing in placed(table):
        cells = [str(score) for score in standing.scores]
        totals = [format_points(standing.gross), format_points(standing.net)]
        rows.append([str(place), standing.boat.sail, standing.boat.name, *cells, *totals])
    print_table(rows, left=3)


def report_boat(series: Series, sail: str) -> None:
    boat = series.boat(sail)
    print(f"{boat.name} ({sail}), {boat.boat_class}, handicap {boat.handicap}")
    if not series.races:
        print("  no races yet")
        return
    for place, standing in placed(standings(series)):
        if standing.boat == boat:
            kept = " + ".join(format_points(s.points) for s in standing.scores if not s.discarded)
            dropped = ", ".join(str(s) for s in standing.scores if s.discarded)
            print(f"  {ordinal(place)} with {kept or '0'} = {format_points(standing.net)}")
            print(f"  discarded: {dropped or 'nothing'}")


def report_duel(series: Series, first: str, second: str) -> None:
    a, b = series.boat(first), series.boat(second)
    if a == b:
        fail("a duel needs two different boats")
    wins = [0, 0]
    for race in series.race_order():
        points = finishing_points(series, race)
        if a.sail in points and b.sail in points:
            wins[0] += points[a.sail] < points[b.sail]
            wins[1] += points[b.sail] < points[a.sail]
    print(f"{a.name} {wins[0]}, {b.name} {wins[1]} when both finished")


REPORTS: dict[str, tuple[Callable[..., None], range]] = {
    "race": (report_race, range(1, 2)),
    "standings": (report_standings, range(0, 2)),
    "boat": (report_boat, range(1, 2)),
    "duel": (report_duel, range(2, 3)),
}


# --- section handlers: each takes the series and the cells of one line -------


def read_setting(series: Series, cells: list[str]) -> None:
    match cells:
        case ["name", name] if name:
            series.name = name
        case ["discards", *numbers] if numbers:
            limits = [parse_whole(number, 2, 99) for number in numbers]
            if limits != sorted(set(limits)):
                fail("discard limits must increase")
            series.discards = tuple(limits)
        case ["minimum", number]:
            series.minimum = parse_whole(number, 1, 99)
        case _:
            fail(f"unknown setting '{', '.join(cells)}'")


def read_boat(series: Series, cells: list[str]) -> None:
    if len(cells) != 4 or not all(cells):
        fail("a boat needs SAIL, NAME, CLASS, HANDICAP")
    sail, name, boat_class, handicap = cells
    if series.races:
        fail("boats must be entered before the first race")
    if sail in series.boats:
        fail(f"sail number {sail} is already entered")
    series.boats[sail] = Boat(sail, name, boat_class, parse_whole(handicap, 500, 2000))


def read_entry(race: Race, series: Series, cells: list[str]) -> None:
    if not 2 <= len(cells) <= 3:
        fail("an entry needs SAIL, TIME or CODE [, PENALTY]")
    sail = series.boat(cells[0]).sail
    if sail in race.entries:
        fail(f"{sail} already has a result in race {race.number}")
    if cells[1] in CODES:
        if len(cells) == 3:
            fail("a penalty needs a finishing time")
        race.entries[sail] = Entry(sail, None, cells[1], 0)
        return
    elapsed = parse_clock(cells[1]) - race.start
    if elapsed <= 0:
        fail(f"{sail} finished before the start")
    penalty = 0
    if len(cells) == 3:
        penalty = parse_whole(cells[2].removesuffix("%"), 1, 100)
    race.entries[sail] = Entry(sail, elapsed, "", penalty)


def run_report(series: Series, cells: list[str]) -> None:
    kind, *arguments = cells
    if kind not in REPORTS:
        fail(f"unknown report '{kind}'")
    function, allowed = REPORTS[kind]
    if len(arguments) not in allowed:
        fail(f"wrong number of values for report '{kind}'")
    function(series, *arguments)


def ignore(series: Series, cells: list[str]) -> None:
    """Used after a bad heading, whose lines cannot be understood."""


Handler = Callable[[Series, list[str]], None]


def open_section(series: Series, heading: str) -> Handler:
    fixed: dict[str, Handler] = {
        "series": read_setting,
        "boats": read_boat,
        "report": run_report,
    }
    match heading.split():
        case [word] if word in fixed:
            return fixed[word]
        case ["race", number, start]:
            race = Race(parse_whole(number, 1, 99), parse_clock(start), {})
            if race.number in series.races:
                fail(f"race {number} is already recorded")
            series.races[race.number] = race
            return partial(read_entry, race)
    fail(f"unknown section '{heading}'")


def main() -> None:
    series = Series()
    handler: Handler | None = None
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split(";")[0].strip()
        if not line:
            continue
        try:
            if line.startswith("[") and line.endswith("]"):
                handler = ignore
                handler = open_section(series, line[1:-1])
            elif handler is None:
                fail("expected a [section] first")
            else:
                handler(series, [cell.strip() for cell in next(csv.reader([line], skipinitialspace=True))])
        except InputError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
