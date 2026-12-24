"""Plan railway journeys from a printed-style timetable.

Input lines:

    station CODE Name [change MINUTES]
    train ID DAYS CODE hh:mm [CODE hh:mm/hh:mm ...] CODE hh:mm
    plan FROM TO DAY hh:mm [via CODE] [max N]
    board CODE DAY
    check

DAYS is a set of letters from MTWRFSU, or 'daily' or 'weekdays'. Times that go
backwards along a train's route mean that it runs past midnight.
"""

from __future__ import annotations

import heapq
import sys
from bisect import bisect_left
from collections import defaultdict
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass, field
from enum import IntFlag, auto
from functools import reduce, wraps
from itertools import count, pairwise
from operator import or_
from typing import Generic, NamedTuple, Self, TypeVar

MINUTES_PER_DAY = 24 * 60
DEFAULT_CHANGE = 5


class TimetableError(Exception):
    """Something in the input cannot be used."""


class RouteError(TimetableError):
    def __init__(self, train: str, station: str, reason: str) -> None:
        super().__init__(f"train {train} at {station}: {reason}")
        self.train = train
        self.station = station


class NoJourney(TimetableError):
    def __init__(self, origin: str, destination: str, limit: int) -> None:
        super().__init__(f"no journey {origin} to {destination} within {limit} trains")
        self.limit = limit


class Days(IntFlag):
    M = auto()
    T = auto()
    W = auto()
    R = auto()
    F = auto()
    S = auto()
    U = auto()
    WEEKDAYS = M | T | W | R | F
    DAILY = WEEKDAYS | S | U

    @classmethod
    def parse(cls, text: str) -> Self:
        if text in ("daily", "weekdays"):
            return cls[text.upper()]
        if unknown := sorted(set(text) - set("MTWRFSU")):
            raise TimetableError(f"unknown day {unknown[0]!r} in {text!r}")
        return reduce(or_, (cls[letter] for letter in text))

    def shifted(self, days: int) -> Days:
        """The same days, counted from a day the given number later."""
        value = int(self)
        for _ in range(days % 7):
            value = (value << 1 | value >> 6) & int(Days.DAILY)
        return Days(value)

    def __str__(self) -> str:
        if self in (Days.DAILY, Days.WEEKDAYS):
            return str(self.name).lower()
        return "".join(letter if Days[letter] in self else "." for letter in "MTWRFSU")


class Clock(NamedTuple):
    """Minutes since midnight at the start of the first day."""

    minutes: int

    @classmethod
    def parse(cls, text: str) -> Self:
        match text.split(":"):
            case [h, m] if h.isdigit() and m.isdigit() and int(h) < 24 and int(m) < 60:
                return cls(int(h) * 60 + int(m))
        raise TimetableError(f"bad time {text!r}")

    def after(self, earlier: Clock) -> Clock:
        """This time of day, moved to the first occurrence not before earlier."""
        days = -(-(earlier.minutes - self.minutes) // MINUTES_PER_DAY)
        return self.plus(max(days, 0) * MINUTES_PER_DAY)

    def plus(self, minutes: int) -> Clock:
        return Clock(self.minutes + minutes)

    def __format__(self, spec: str) -> str:
        day, rest = divmod(self.minutes, MINUTES_PER_DAY)
        text = f"{rest // 60:02}:{rest % 60:02}" + (f"+{day}" if day else "")
        return format(text, spec)


@dataclass(frozen=True)
class Station:
    code: str
    name: str
    change: int = DEFAULT_CHANGE


class Stop(NamedTuple):
    station: Station
    arrive: Clock
    depart: Clock


@dataclass(frozen=True)
class Train:
    id: str
    days: Days
    stops: tuple[Stop, ...]

    @property
    def terminus(self) -> Station:
        return self.stops[-1].station


class Leg(NamedTuple):
    train: Train
    board: Station
    depart: Clock
    alight: Station
    arrive: Clock

    def __str__(self) -> str:
        return (
            f"{self.depart:<7} {self.board.name:<12} -> "
            f"{self.arrive:<7} {self.alight.name:<12} train {self.train.id}"
        )


K = TypeVar("K")


class PriorityQueue(Generic[K]):
    """Pops the lowest priority; equal priorities come out in insertion order."""

    def __init__(self) -> None:
        self._heap: list[tuple[tuple[int, ...], int, K]] = []
        self._ticket = count()

    def push(self, priority: tuple[int, ...], item: K) -> None:
        heapq.heappush(self._heap, (priority, next(self._ticket), item))

    def __iter__(self) -> Iterator[K]:
        while self._heap:
            yield heapq.heappop(self._heap)[-1]


@dataclass
class Timetable:
    stations: dict[str, Station] = field(default_factory=dict)
    trains: dict[str, Train] = field(default_factory=dict)
    calls: defaultdict[str, list[tuple[Train, int]]] = field(
        default_factory=lambda: defaultdict(list)
    )

    def station(self, code: str) -> Station:
        if (found := self.stations.get(code)) is None:
            raise TimetableError(f"unknown station {code}")
        return found

    def add_train(self, train: Train) -> None:
        if train.id in self.trains:
            raise TimetableError(f"train {train.id} is already listed")
        self.trains[train.id] = train
        for index, stop in enumerate(train.stops[:-1]):
            self.calls[stop.station.code].append((train, index))

    def departures(self, station: Station, day: Days) -> Iterator[tuple[Clock, Train, int]]:
        """Departures for a day and the next, as clocks counted from that day."""
        for train, index in self.calls[station.code]:
            late, minutes = divmod(train.stops[index].depart.minutes, MINUTES_PER_DAY)
            for offset in range(2):
                # A train calling after midnight started its run a day earlier.
                if day.shifted(offset - late) in train.days:
                    yield Clock(offset * MINUTES_PER_DAY + minutes), train, index

    def legs(self, station: Station, day: Days, ready: Clock) -> Iterator[Leg]:
        options = sorted(self.departures(station, day), key=lambda o: (o[0], o[1].id))
        first = bisect_left(options, ready, key=lambda option: option[0])
        for depart, train, index in options[first:]:
            shift = depart.minutes - train.stops[index].depart.minutes
            for stop in train.stops[index + 1 :]:
                yield Leg(train, station, depart, stop.station, stop.arrive.plus(shift))

    def plan(
        self, origin: Station, target: Station, day: Days, ready: Clock, limit: int
    ) -> list[Leg]:
        """Earliest arrival, then fewest trains."""
        queue: PriorityQueue[tuple[Station, Clock, list[Leg]]] = PriorityQueue()
        queue.push((ready.minutes, 0), (origin, ready, []))
        fewest: dict[str, int] = {}
        for station, now, path in queue:
            if station == target:
                return path
            if len(path) >= min(fewest.get(station.code, limit), limit):
                continue
            fewest[station.code] = len(path)
            wait = station.change if path else 0
            for leg in self.legs(station, day, now.plus(wait)):
                queue.push(
                    (leg.arrive.minutes, len(path) + 1),
                    (leg.alight, leg.arrive, [*path, leg]),
                )
        raise NoJourney(origin.name, target.name, limit)


Handler = Callable[[Timetable, Sequence[str]], Iterator[str]]
COMMANDS: dict[str, Handler] = {}


def command(name: str, *, at_least: int = 0) -> Callable[[Handler], Handler]:
    """Register a command that needs a minimum number of words."""

    def decorate(handler: Handler) -> Handler:
        @wraps(handler)
        def checked(table: Timetable, words: Sequence[str]) -> Iterator[str]:
            if len(words) < at_least:
                raise TimetableError(f"{name} needs at least {at_least} words")
            return handler(table, words)

        COMMANDS[name] = checked
        return checked

    return decorate


def whole_number(text: str) -> int:
    if not text.isdigit():
        raise TimetableError(f"expected a whole number, found {text!r}")
    return int(text)


@command("station", at_least=2)
def add_station(table: Timetable, words: Sequence[str]) -> Iterator[str]:
    match words:
        case [code, *name, "change", minutes]:
            station = Station(code, " ".join(name), whole_number(minutes))
        case [code, *name]:
            station = Station(code, " ".join(name))
    if table.stations.setdefault(station.code, station) is not station:
        raise TimetableError(f"station {station.code} is already defined")
    yield from ()


@command("train", at_least=6)
def add_train(table: Timetable, words: Sequence[str]) -> Iterator[str]:
    name, days, *route = words
    if len(route) % 2:
        raise TimetableError(f"train {name}: stations and times do not pair up")
    stops: list[Stop] = []
    for code, times in zip(route[::2], route[1::2]):
        station = table.station(code)
        if any(stop.station == station for stop in stops):
            raise RouteError(name, station.name, "called at twice")
        arrival, _, departure = times.partition("/")
        previous = stops[-1].depart if stops else Clock(0)
        arrive = Clock.parse(arrival).after(previous)
        depart = Clock.parse(departure or arrival).after(arrive)
        stops.append(Stop(station, arrive, depart))
    if stops[-1].arrive.minutes - stops[0].depart.minutes >= MINUTES_PER_DAY:
        raise RouteError(name, stops[-1].station.name, "takes a day or more")
    table.add_train(Train(name, Days.parse(days), tuple(stops)))
    yield from ()


@command("plan", at_least=4)
def show_plan(table: Timetable, words: Sequence[str]) -> Iterator[str]:
    start, end, day, time, *extra = words
    points = [table.station(start), table.station(end)]
    limit = 4
    options = iter(extra)
    for option in options:
        match option, next(options, ""):
            case "via", code:
                points.insert(-1, table.station(code))
            case "max", number:
                limit = whole_number(number)
            case _:
                raise TimetableError(f"unknown option {option!r}")

    ready = asked = Clock.parse(time)
    legs: list[Leg] = []
    for a, b in pairwise(points):
        legs += table.plan(a, b, Days.parse(day), ready, limit)
        ready = legs[-1].arrive.plus(b.change) if legs else ready
    yield f"{points[0].name} to {points[-1].name}, {day} after {asked}"
    for leg in legs:
        yield f"  {leg}"
    if legs:
        hours, minutes = divmod(legs[-1].arrive.minutes - legs[0].depart.minutes, 60)
        yield f"  {hours}h{minutes:02} in {len(legs)} train(s)"
    else:
        yield "  already there"


@command("board", at_least=2)
def show_board(table: Timetable, words: Sequence[str]) -> Iterator[str]:
    station, day = table.station(words[0]), Days.parse(words[1])
    yield f"Departures from {station.name}, {day}"
    today = [d for d in table.departures(station, day) if d[0].minutes < MINUTES_PER_DAY]
    for depart, train, _ in sorted(today, key=lambda d: (d[0], d[1].id)):
        yield f"  {depart} {train.terminus.name:<12} {train.id:<5} {train.days}"
    if not today:
        yield "  no trains"


@command("check")
def show_check(table: Timetable, words: Sequence[str]) -> Iterator[str]:
    served = {stop.station.code for t in table.trains.values() for stop in t.stops}
    yield f"{len(table.stations)} stations, {len(table.trains)} trains"
    for code in sorted(table.stations.keys() - served):
        yield f"  {table.stations[code].name} has no trains"


def main() -> None:
    table = Timetable()
    for number, raw in enumerate(sys.stdin, start=1):
        words = raw.partition("#")[0].split()
        if not words:
            continue
        try:
            if (handler := COMMANDS.get(words[0])) is None:
                raise TimetableError(f"unknown command {words[0]!r}")
            for line in handler(table, words[1:]):
                print(line)
        except TimetableError as error:
            print(f"line {number}: {type(error).__name__}: {error}")


if __name__ == "__main__":
    main()
