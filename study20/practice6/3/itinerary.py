"""Find connections through a small transport network spread over time zones.

    city  CODE  utc_offset  name
    leg   ID  FROM  TO  DEPART(local hh:mm)  ARRIVE(local hh:mm[+days])  PRICE  [days=1234567]
    trip  FROM  TO  yyyy-mm-dd  [after=hh:mm] [by=cheapest|fastest|fewest] [max=N] [avoid=A,B]
"""

from __future__ import annotations

import heapq
import shlex
import sys
from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from itertools import count, pairwise
from typing import Iterator

MIN_CONNECTION = timedelta(minutes=45)
MAX_LAYOVER = timedelta(hours=18)
SEARCH_DAYS = 3


class BadLine(Exception):
    pass


@dataclass(frozen=True, slots=True)
class City:
    code: str
    tz: timezone
    name: str


@dataclass(frozen=True, slots=True)
class Service:
    ident: str
    origin: City
    dest: City
    depart: time
    arrive: time
    day_shift: int
    cents: int
    weekdays: frozenset[int]  # ISO weekday numbers

    def on(self, day: date) -> Segment | None:
        if day.isoweekday() not in self.weekdays:
            return None
        start = datetime.combine(day, self.depart, self.origin.tz)
        end = datetime.combine(day + timedelta(days=self.day_shift), self.arrive, self.dest.tz)
        return Segment(self, start, end)


@dataclass(frozen=True, slots=True)
class Segment:
    """A service on one particular date."""

    service: Service
    start: datetime
    end: datetime


@dataclass(frozen=True, slots=True)
class Route:
    segments: tuple[Segment, ...]

    @property
    def cents(self) -> int:
        return sum(s.service.cents for s in self.segments)

    @property
    def elapsed(self) -> timedelta:
        return self.segments[-1].end - self.segments[0].start

    @property
    def changes(self) -> int:
        return len(self.segments) - 1

    def visits(self, code: str) -> bool:
        if not self.segments:
            return False
        first = self.segments[0].service.origin.code
        return code == first or any(s.service.dest.code == code for s in self.segments)


@dataclass
class Query:
    origin: str
    dest: str
    day: date
    after: time = time(0, 0)
    by: str = "fastest"
    max_changes: int = 3
    avoid: frozenset[str] = frozenset()


RANKINGS = {
    "cheapest": lambda r: (r.cents, r.segments[-1].end, r.changes),
    "fastest": lambda r: (r.segments[-1].end, -r.segments[0].start.timestamp(), r.cents),
    "fewest": lambda r: (r.changes, r.segments[-1].end, r.cents),
}


def parse_offset(text: str) -> timezone:
    sign = {"+": 1, "-": -1}.get(text[:1])
    hours, _, minutes = text[1:].partition(":")
    if sign is None or not hours.isdigit() or not (minutes or "0").isdigit():
        raise BadLine(f"bad UTC offset {text!r}")
    delta = timedelta(hours=int(hours), minutes=int(minutes or 0))
    if delta > timedelta(hours=14):
        raise BadLine(f"UTC offset out of range: {text}")
    return timezone(sign * delta)


def parse_clock(text: str) -> time:
    try:
        return datetime.strptime(text, "%H:%M").time()
    except ValueError:
        raise BadLine(f"bad time {text!r}") from None


def parse_price(text: str) -> int:
    whole, dot, frac = text.partition(".")
    if not whole.isdigit() or (dot and not (frac.isdigit() and len(frac) <= 2)):
        raise BadLine(f"bad price {text!r}")
    return int(whole) * 100 + int(frac.ljust(2, "0") or 0)


class Network:
    def __init__(self) -> None:
        self.cities: dict[str, City] = {}
        self.departures: defaultdict[str, list[Service]] = defaultdict(list)
        self.idents: set[str] = set()

    def city(self, code: str) -> City:
        if (found := self.cities.get(code.upper())) is None:
            raise BadLine(f"unknown city {code!r}")
        return found

    def add_city(self, args: list[str]) -> None:
        match args:
            case [code, offset, name] if len(code) == 3 and code.isalpha():
                code = code.upper()
                if code in self.cities:
                    raise BadLine(f"city {code} listed twice")
                self.cities[code] = City(code, parse_offset(offset), name)
            case _:
                raise BadLine('expected: city CODE +hh[:mm] "Name"')

    def add_leg(self, args: list[str]) -> None:
        match args:
            case [ident, src, dst, dep, arr, price, *rest] if len(rest) <= 1:
                pass
            case _:
                raise BadLine("leg needs ID FROM TO DEPART ARRIVE PRICE [days=...]")
        if ident in self.idents:
            raise BadLine(f"duplicate leg id {ident}")
        weekdays = frozenset(range(1, 8))
        if rest:
            key, _, digits = rest[0].partition("=")
            if key != "days" or not digits or set(digits) - set("1234567"):
                raise BadLine(f"bad option {rest[0]!r}")
            weekdays = frozenset(map(int, digits))
        arr_clock, plus, shift = arr.partition("+")
        if plus and not shift.isdigit():
            raise BadLine(f"bad day shift in {arr!r}")
        service = Service(
            ident, self.city(src), self.city(dst), parse_clock(dep),
            parse_clock(arr_clock), int(shift or 0), parse_price(price), weekdays,
        )
        if service.origin == service.dest:
            raise BadLine(f"{ident} goes nowhere")
        sample = service.on(date(2000, 1, 2 + min(weekdays)))  # 3 Jan 2000 was a Monday
        if sample and sample.end <= sample.start:
            raise BadLine(f"{ident} would arrive before it leaves")
        self.idents.add(ident)
        self.departures[service.origin.code].append(service)

    def onward(self, code: str, earliest: datetime, latest: datetime) -> Iterator[Segment]:
        """All departures from a city within a window of absolute time."""
        tz = self.cities[code].tz
        day = earliest.astimezone(tz).date()
        final = latest.astimezone(tz).date()
        while day <= final:
            for service in self.departures.get(code, ()):
                segment = service.on(day)
                if segment and earliest <= segment.start <= latest:
                    yield segment
            day += timedelta(days=1)

    def search(self, q: Query) -> Route | None:
        origin, dest = self.city(q.origin), self.city(q.dest)
        if origin == dest:
            raise BadLine("origin and destination are the same")
        rank = RANKINGS[q.by]
        start = datetime.combine(q.day, q.after, origin.tz)
        last_start = datetime.combine(q.day, time(23, 59), origin.tz)
        tie = count()
        frontier: list[tuple] = []

        def push(route: Route) -> None:
            heapq.heappush(frontier, (rank(route), next(tie), route))

        for segment in self.onward(origin.code, start, last_start):
            if segment.service.dest.code not in q.avoid:
                push(Route((segment,)))

        limit = start + timedelta(days=SEARCH_DAYS)
        while frontier:
            _, _, route = heapq.heappop(frontier)
            here = route.segments[-1]
            if here.service.dest == dest:
                return route
            if route.changes >= q.max_changes:
                continue
            earliest = here.end + MIN_CONNECTION
            latest = min(here.end + MAX_LAYOVER, limit)
            for segment in self.onward(here.service.dest.code, earliest, latest):
                target = segment.service.dest.code
                if target not in q.avoid and not route.visits(target):
                    push(Route(route.segments + (segment,)))
        return None


def parse_query(args: list[str]) -> Query:
    if len(args) < 3:
        raise BadLine("trip needs FROM TO DATE")
    try:
        day = date.fromisoformat(args[2])
    except ValueError:
        raise BadLine(f"bad date {args[2]!r}") from None
    query = Query(args[0].upper(), args[1].upper(), day)
    for option in args[3:]:
        key, sep, value = option.partition("=")
        match key, value:
            case "after", _ if sep:
                query.after = parse_clock(value)
            case "by", name if name in RANKINGS:
                query.by = name
            case "max", n if n.isdigit():
                query.max_changes = int(n)
            case "avoid", codes if codes:
                query.avoid = frozenset(codes.upper().split(","))
            case _:
                raise BadLine(f"bad option {option!r}")
    return query


def span(delta: timedelta) -> str:
    hours, minutes = divmod(int(delta.total_seconds()) // 60, 60)
    return f"{hours}h{minutes:02d}"


def stamp(moment: datetime) -> str:
    return moment.strftime("%a %d %b %H:%M")


def describe(route: Route, query: Query) -> Iterator[str]:
    changes = "direct" if not route.changes else f"{route.changes} change(s)"
    yield (f"{query.origin} -> {query.dest} ({query.by}): "
           f"{route.cents / 100:.2f}, {span(route.elapsed)}, {changes}")
    for seg in route.segments:
        s = seg.service
        yield (f"  {s.ident:<6} {s.origin.name:<12} {stamp(seg.start)}  ->  "
               f"{s.dest.name:<12} {stamp(seg.end)}  [{span(seg.end - seg.start)}]")
    for before, after in pairwise(route.segments):
        wait = after.start - before.end
        note = " (overnight)" if after.start.date() != before.end.date() else ""
        yield f"  wait at {before.service.dest.code}: {span(wait)}{note}"


def main() -> None:
    network = Network()
    handlers = {"city": network.add_city, "leg": network.add_leg}
    spent: list[int] = []
    for lineno, line in enumerate(sys.stdin, 1):
        try:
            try:
                words = shlex.split(line, comments=True)
            except ValueError as err:
                raise BadLine(str(err).lower()) from None
            if not words:
                continue
            keyword, *args = words
            if keyword in handlers:
                handlers[keyword](args)
            elif keyword == "trip":
                query = parse_query(args)
                route = network.search(query)
                if route is None:
                    print(f"{query.origin} -> {query.dest} on {query.day}: no connection")
                else:
                    print("\n".join(describe(route, query)))
                    spent.append(route.cents)
            else:
                raise BadLine(f"unknown keyword {keyword!r}")
        except BadLine as err:
            print(f"! line {lineno}: {err}")
    if spent:
        print(f"{len(spent)} trip(s) found, total fare {sum(spent) / 100:.2f}")


if __name__ == "__main__":
    main()
