#!/usr/bin/env python3
"""Earliest-arrival journey planner over a small railway timetable.

Commands on stdin:
    station CODE MINCHANGE Name
    service ID KIND CODE@HH:MM[-HH:MM] ...
    cancel ID
    delay ID MINUTES [from CODE]
    plan FROM TO HH:MM [maxchanges=N]
    board CODE HH:MM [limit]
"""
from __future__ import annotations

import heapq
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum
from functools import total_ordering, wraps
from itertools import count, groupby, islice, pairwise
from typing import NamedTuple


class TimetableError(Exception):
    pass


class UnknownCode(TimetableError):
    def __init__(self, kind: str, code: str) -> None:
        super().__init__(f"unknown {kind} '{code}'")
        self.kind, self.code = kind, code


class NoRoute(TimetableError):
    def __init__(self, origin: str, target: str, after: Clock) -> None:
        super().__init__(f"no route {origin} -> {target} after {after}")
        self.origin, self.target, self.after = origin, target, after


@total_ordering
class Clock:
    """Minutes since midnight of day zero; may run past 24 hours."""

    __slots__ = ("minutes",)

    def __init__(self, minutes: int) -> None:
        self.minutes = minutes

    @classmethod
    def parse(cls, text: str) -> Clock:
        hours, sep, mins = text.partition(":")
        if not sep or not (hours + mins).isdigit() or int(mins) > 59:
            raise TimetableError(f"bad time '{text}'")
        return cls(int(hours) * 60 + int(mins))

    def __add__(self, minutes: int) -> Clock:
        return Clock(self.minutes + minutes)

    def __sub__(self, other: Clock) -> int:
        return self.minutes - other.minutes

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Clock) and self.minutes == other.minutes

    def __lt__(self, other: Clock) -> bool:
        return self.minutes < other.minutes

    def __str__(self) -> str:
        days, rest = divmod(self.minutes, 1440)
        stamp = "{:02d}:{:02d}".format(*divmod(rest, 60))
        return f"{stamp}+{days}" if days else stamp


class Kind(Enum):
    LOCAL = ("L", Decimal("0.11"))
    INTERCITY = ("IC", Decimal("0.19"))
    SLEEPER = ("N", Decimal("0.27"))

    def __init__(self, tag: str, rate: Decimal) -> None:
        self.tag = tag
        self.rate = rate


class Station(NamedTuple):
    code: str
    change: int
    name: str


class Call(NamedTuple):
    station: str
    arrive: Clock
    depart: Clock

    def shifted(self, minutes: int) -> Call:
        return Call(self.station, self.arrive + minutes,
                    self.depart + minutes)


class Leg(NamedTuple):
    service: Service
    start: int
    stop: int

    @property
    def departure(self) -> Clock:
        return self.service.calls[self.start].depart

    @property
    def arrival(self) -> Clock:
        return self.service.calls[self.stop].arrive

    @property
    def minutes(self) -> int:
        return self.arrival - self.departure


@dataclass(eq=False)
class Service:
    ident: str
    kind: Kind
    calls: list[Call]
    cancelled: bool = False
    late: int = 0

    def __iter__(self) -> Iterator[Call]:
        return iter(self.calls)

    def index_of(self, station: str) -> int | None:
        return next((i for i, c in enumerate(self) if c.station == station),
                    None)

    def delay(self, minutes: int, start: int = 0) -> None:
        self.calls[start:] = [c.shifted(minutes) for c in self.calls[start:]]
        self.late += minutes


@dataclass
class Network:
    stations: dict[str, Station] = field(default_factory=dict)
    services: dict[str, Service] = field(default_factory=dict)

    def station(self, code: str) -> Station:
        try:
            return self.stations[code]
        except KeyError:
            raise UnknownCode("station", code) from None

    def service(self, ident: str) -> Service:
        if (found := self.services.get(ident)) is None:
            raise UnknownCode("service", ident)
        return found

    def departures(self) -> dict[str, list[tuple[Service, int]]]:
        table: defaultdict[str, list[tuple[Service, int]]] = defaultdict(list)
        for service in self.services.values():
            if not service.cancelled:
                for index, call in enumerate(service.calls[:-1]):
                    table[call.station].append((service, index))
        return table

    def search(self, origin: str, target: str, after: Clock,
               max_changes: int) -> list[Leg]:
        """Dijkstra on (arrival, changes) over boarding opportunities."""
        board = self.departures()
        serial = count()
        queue = [(after.minutes, 0, next(serial), origin, [])]
        seen: dict[str, int] = {}
        while queue:
            now, changes, _, here, path = heapq.heappop(queue)
            if here == target:
                return path
            if seen.get(here, max_changes + 9) <= changes:
                continue
            seen[here] = changes
            ready = now + (self.stations[here].change if path else 0)
            for service, index in board.get(here, ()):
                if service.calls[index].depart.minutes < ready:
                    continue
                if path and service is path[-1].service:
                    continue
                used = changes + bool(path)
                if used > max_changes:
                    continue
                for stop in range(index + 1, len(service.calls)):
                    call = service.calls[stop]
                    heapq.heappush(queue, (
                        call.arrive.minutes, used, next(serial), call.station,
                        [*path, Leg(service, index, stop)]))
        raise NoRoute(origin, target, after)


def fare(legs: Iterable[Leg]) -> Decimal:
    """Price by time on board, with a fee for each sleeper used."""
    total = Decimal("1.50")
    for kind, group in groupby(legs, key=lambda leg: leg.service.kind):
        total += kind.rate * sum(leg.minutes for leg in group)
        if kind is Kind.SLEEPER:
            total += Decimal(12)
    return total.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


Handler = Callable[[Network, list[str]], None]
COMMANDS: dict[str, Handler] = {}


def command(name: str, *, args: int) -> Callable[[Handler], Handler]:
    """Register a handler and check it gets at least `args` words."""
    def decorate(func: Handler) -> Handler:
        @wraps(func)
        def checked(net: Network, words: list[str]) -> None:
            if len(words) < args:
                raise TimetableError(f"{name} needs {args} argument(s)")
            func(net, words)

        COMMANDS[name] = checked
        return checked
    return decorate


@command("station", args=3)
def add_station(net: Network, words: list[str]) -> None:
    code, change, *name = words
    net.stations[code] = Station(code, int(change), " ".join(name))


@command("service", args=4)
def add_service(net: Network, words: list[str]) -> None:
    ident, kind_name, *stops = words
    if ident in net.services:
        raise TimetableError(f"service {ident} already exists")
    if (kind := Kind.__members__.get(kind_name.upper())) is None:
        raise UnknownCode("kind", kind_name)
    calls = []
    for stop in stops:
        code, _, times = stop.partition("@")
        net.station(code)
        first, _, second = times.partition("-")
        arrive = Clock.parse(first)
        calls.append(Call(code, arrive, Clock.parse(second or first)))
    for a, b in pairwise(calls):
        if b.arrive < a.depart:
            raise TimetableError(
                f"{ident} runs backwards between {a.station} and {b.station}")
    net.services[ident] = Service(ident, kind, calls)


@command("cancel", args=1)
def cancel(net: Network, words: list[str]) -> None:
    net.service(words[0]).cancelled = True
    print(f"cancelled {words[0]}")


@command("delay", args=2)
def delay(net: Network, words: list[str]) -> None:
    ident, minutes, *rest = words
    service = net.service(ident)
    start = 0
    if rest:
        if len(rest) != 2 or rest[0] != "from":
            raise TimetableError("expected 'from CODE'")
        if (start := service.index_of(rest[1])) is None:
            raise TimetableError(f"{ident} does not call at {rest[1]}")
    service.delay(int(minutes), start)
    print(f"{ident} now {service.late} min late")


@contextmanager
def boxed(title: str) -> Iterator[Callable[[str], None]]:
    rows: list[str] = []
    yield rows.append
    width = max(map(len, [title, *rows]))
    rule = f"+{'-' * (width + 2)}+"
    print(rule, f"| {title:^{width}} |", rule, sep="\n")
    for row in rows:
        print(f"| {row:<{width}} |")
    print(rule)


@command("plan", args=3)
def plan(net: Network, words: list[str]) -> None:
    origin, target, when, *options = words
    start, end = net.station(origin), net.station(target)
    after = Clock.parse(when)
    limit = 4
    for option in options:
        key, _, value = option.partition("=")
        if key != "maxchanges":
            raise TimetableError(f"unknown option {key}")
        limit = int(value)
    if origin == target:
        raise TimetableError("already there")
    legs = net.search(origin, target, after, limit)
    with boxed(f"{start.name} to {end.name}, from {after}") as row:
        for previous, leg in zip([None, *legs], legs):
            if previous:
                wait = leg.departure - previous.arrival
                row(f"  change at {net.stations[leg.service.calls[leg.start].station].name}"
                    f" ({wait} min)")
            here = leg.service.calls[leg.start].station
            there = leg.service.calls[leg.stop].station
            flag = f" (+{leg.service.late})" if leg.service.late else ""
            row(f"{leg.departure} {here:<4}-> {there:<4}{leg.arrival}  "
                f"{leg.service.kind.tag} {leg.service.ident}{flag}")
        hours, mins = divmod(legs[-1].arrival - legs[0].departure, 60)
        row(f"duration {hours}h{mins:02d}  changes {len(legs) - 1}  "
            f"fare {fare(legs):>7}")


@command("board", args=2)
def departures_board(net: Network, words: list[str]) -> None:
    code, when, *rest = words
    station = net.station(code)
    after = Clock.parse(when)
    limit = int(rest[0]) if rest else 5
    upcoming = sorted(
        ((service.calls[i].depart, service.ident, service)
         for service, i in net.departures().get(code, [])
         if service.calls[i].depart >= after),
        key=lambda item: item[:2])
    print(f"Departures from {station.name} after {after}")
    if not upcoming:
        print("  none")
    for depart, ident, service in islice(upcoming, limit):
        final = net.stations[service.calls[-1].station].name
        print(f"  {str(depart):<8}{ident:<6}{final:.<20}"
              f"{'on time' if not service.late else f'{service.late:+d}'}")


def main() -> None:
    net = Network()
    for number, line in enumerate(sys.stdin, 1):
        if not (words := line.split()) or words[0].startswith("#"):
            continue
        name, *rest = words
        try:
            if name not in COMMANDS:
                raise UnknownCode("command", name)
            COMMANDS[name](net, rest)
        except (TimetableError, ValueError) as exc:
            print(f"error on line {number}: {exc}")


if __name__ == "__main__":
    main()
