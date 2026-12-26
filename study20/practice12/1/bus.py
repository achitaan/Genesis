"""Bus timetable planner.

The input declares stops and lines, then asks questions about them:

    stop CODE Full name [| change MINUTES]
    line ID [weekday|weekend|daily]: CODE +MIN CODE +MIN CODE ...
    run ID HH:MM [every MIN until HH:MM]
    cancel ID HH:MM
    table ID
    board CODE DAY HH:MM [COUNT]
    plan FROM TO DAY HH:MM            earliest arrival
    plan FROM TO DAY by HH:MM         latest departure that still arrives in time
    stats

Times may run past midnight (up to 29:59) and belong to the starting day.
"""

import re
import sys
from bisect import insort
from collections import defaultdict
from dataclasses import dataclass, field
from itertools import accumulate, groupby
from typing import Callable, Iterable, NamedTuple, Optional

DEFAULT_CHANGE_MINUTES = 3
LAST_MINUTE = 30 * 60 - 1
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri")
WEEKEND = ("sat", "sun")
SERVICE_DAYS = {
    "weekday": frozenset(WEEKDAYS),
    "weekend": frozenset(WEEKEND),
    "daily": frozenset(WEEKDAYS + WEEKEND),
}


class PlannerError(Exception):
    """Raised for invalid input; the offending line is skipped."""


def parse_time(text: str) -> int:
    match = re.fullmatch(r"(\d{1,2}):([0-5]\d)", text)
    if match is None:
        raise PlannerError(f"bad time {text!r}")
    minutes = int(match[1]) * 60 + int(match[2])
    if minutes > LAST_MINUTE:
        raise PlannerError(f"time {text} is later than 29:59")
    return minutes


def format_time(minutes: int) -> str:
    return f"{minutes // 60:02d}:{minutes % 60:02d}"


def parse_positive(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise PlannerError(f"expected a positive number, got {text!r}")
    return int(text)


@dataclass(frozen=True)
class Stop:
    code: str
    name: str
    change_minutes: int = DEFAULT_CHANGE_MINUTES


@dataclass
class Line:
    """A route with fixed running times and a sorted list of departures."""

    ident: str
    service: str
    stops: list[Stop]
    offsets: list[int]
    departures: list[int] = field(default_factory=list)

    @property
    def duration(self) -> int:
        return self.offsets[-1]

    def runs_on(self, day: str) -> bool:
        return day in SERVICE_DAYS[self.service]

    def add_departure(self, minute: int) -> bool:
        if minute in self.departures:
            return False
        if minute + self.duration > LAST_MINUTE:
            raise PlannerError(f"run at {format_time(minute)} would end after 29:59")
        insort(self.departures, minute)
        return True


class Hop(NamedTuple):
    """One bus travelling between two consecutive stops."""

    depart: int
    arrive: int
    origin: str
    target: str
    line: str
    trip: int


class Leg(NamedTuple):
    line: str
    board: Hop
    alight: Hop


@dataclass(frozen=True)
class Journey:
    hops: tuple[Hop, ...]

    @property
    def depart(self) -> int:
        return self.hops[0].depart

    @property
    def arrive(self) -> int:
        return self.hops[-1].arrive

    @property
    def legs(self) -> list[Leg]:
        legs = []
        for (line, _trip), group in groupby(self.hops, key=lambda hop: (hop.line, hop.trip)):
            ridden = list(group)
            legs.append(Leg(line, ridden[0], ridden[-1]))
        return legs


class Network:
    """All stops and lines plus the queries over them."""

    def __init__(self) -> None:
        self.stops: dict[str, Stop] = {}
        self.lines: dict[str, Line] = {}

    def stop(self, code: str) -> Stop:
        try:
            return self.stops[code]
        except KeyError:
            raise PlannerError(f"unknown stop {code}") from None

    def line(self, ident: str) -> Line:
        try:
            return self.lines[ident]
        except KeyError:
            raise PlannerError(f"unknown line {ident}") from None

    def hops(self, day: str) -> list[Hop]:
        """Every hop made on the given day, in order of departure."""
        hops = []
        for line in self.lines.values():
            if not line.runs_on(day):
                continue
            pairs = list(zip(line.stops, line.offsets))
            for start in line.departures:
                hops.extend(
                    Hop(start + out, start + back, here.code, there.code, line.ident, start)
                    for (here, out), (there, back) in zip(pairs, pairs[1:])
                )
        return sorted(hops)

    def earliest_arrival(
        self, origin: Stop, target: Stop, day: str, ready: int
    ) -> Optional[Journey]:
        """Connection scan: one pass over the hops in departure order."""
        ready_at = {origin.code: ready}
        reached_by: dict[str, tuple[Hop, ...]] = {origin.code: ()}
        riding: dict[tuple[str, int], tuple[Hop, ...]] = {}
        best: Optional[Journey] = None
        for hop in self.hops(day):
            if best is not None and hop.depart >= best.arrive:
                break
            trip = (hop.line, hop.trip)
            if trip in riding:
                path = riding[trip] + (hop,)
            elif ready_at.get(hop.origin, sys.maxsize) <= hop.depart:
                path = reached_by[hop.origin] + (hop,)
            else:
                continue
            riding[trip] = path
            if hop.target == target.code:
                if best is None or hop.arrive < best.arrive:
                    best = Journey(path)
                continue
            can_leave = hop.arrive + self.stop(hop.target).change_minutes
            if can_leave < ready_at.get(hop.target, sys.maxsize):
                ready_at[hop.target] = can_leave
                reached_by[hop.target] = path
        return best

    def latest_departure(
        self, origin: Stop, target: Stop, day: str, deadline: int
    ) -> Optional[Journey]:
        """Try the departures from the origin, latest first."""
        starts = {hop.depart for hop in self.hops(day) if hop.origin == origin.code}
        for start in sorted(starts, reverse=True):
            if start >= deadline:
                continue
            journey = self.earliest_arrival(origin, target, day, start)
            if journey is not None and journey.arrive <= deadline:
                return journey
        return None


class Planner:
    """Parses the command language and formats the answers."""

    def __init__(self) -> None:
        self.network = Network()
        self.commands: dict[str, Callable[[str], Iterable[str]]] = {
            "stop": self.add_stop,
            "line": self.add_line,
            "run": self.add_runs,
            "cancel": self.cancel,
            "table": self.table,
            "board": self.departure_board,
            "plan": self.plan,
            "stats": self.stats,
        }

    def execute(self, text: str) -> Iterable[str]:
        command, _, rest = text.partition(" ")
        if command not in self.commands:
            raise PlannerError(f"unknown command {command!r}")
        return self.commands[command](rest.strip())

    def add_stop(self, rest: str) -> list[str]:
        match = re.fullmatch(r"([A-Z]{2,4})\s+([^|]+?)(?:\s*\|\s*change\s+(\d+))?", rest)
        if match is None:
            raise PlannerError("usage: stop CODE Full name [| change MINUTES]")
        code, name, change = match.groups()
        if code in self.network.stops:
            raise PlannerError(f"stop {code} already exists")
        minutes = DEFAULT_CHANGE_MINUTES if change is None else int(change)
        self.network.stops[code] = Stop(code, name, minutes)
        return []

    def add_line(self, rest: str) -> list[str]:
        header, colon, route = rest.partition(":")
        ident, service = (header.split() + ["daily"])[:2] if header.strip() else ("", "")
        if not colon or not ident:
            raise PlannerError("usage: line ID [SERVICE]: CODE +MIN CODE ...")
        if service not in SERVICE_DAYS:
            raise PlannerError(f"unknown service {service!r}")
        if ident in self.network.lines:
            raise PlannerError(f"line {ident} already exists")
        tokens = route.split()
        codes, gaps = tokens[::2], tokens[1::2]
        if len(codes) < 2 or len(codes) != len(gaps) + 1:
            raise PlannerError("a route alternates stops and +MIN, starting and ending at a stop")
        if len(set(codes)) != len(codes):
            raise PlannerError("a route may visit each stop only once")
        if not all(gap.startswith("+") for gap in gaps):
            raise PlannerError("running times are written as +MIN")
        stops = [self.network.stop(code) for code in codes]
        offsets = list(accumulate((parse_positive(gap[1:]) for gap in gaps), initial=0))
        self.network.lines[ident] = Line(ident, service, stops, offsets)
        return [f"line {ident} ({service}): {len(stops)} stops, {offsets[-1]} min"]

    def add_runs(self, rest: str) -> list[str]:
        match rest.split():
            case [ident, first]:
                minutes = [parse_time(first)]
            case [ident, first, "every", step, "until", last]:
                minutes = list(range(parse_time(first), parse_time(last) + 1, parse_positive(step)))
            case _:
                raise PlannerError("usage: run ID HH:MM [every MIN until HH:MM]")
        line = self.network.line(ident)
        added = sum(line.add_departure(minute) for minute in minutes)
        skipped = len(minutes) - added
        note = f", {skipped} already there" if skipped else ""
        return [f"line {ident}: {added} runs added{note}"]

    def cancel(self, rest: str) -> list[str]:
        match rest.split():
            case [ident, when]:
                line, minute = self.network.line(ident), parse_time(when)
            case _:
                raise PlannerError("usage: cancel ID HH:MM")
        if minute not in line.departures:
            raise PlannerError(f"line {ident} has no run at {format_time(minute)}")
        line.departures.remove(minute)
        return [f"line {ident}: run at {format_time(minute)} cancelled"]

    def table(self, rest: str) -> Iterable[str]:
        line = self.network.line(rest)
        yield f"Line {line.ident} ({line.service})"
        if not line.departures:
            yield "  no runs"
            return
        width = max(len(stop.name) for stop in line.stops)
        for stop, offset in zip(line.stops, line.offsets):
            times = " ".join(format_time(start + offset) for start in line.departures)
            yield f"  {stop.name:<{width}}  {times}"

    def departure_board(self, rest: str) -> Iterable[str]:
        match rest.split():
            case [code, day, when]:
                limit = 5
            case [code, day, when, how_many]:
                limit = parse_positive(how_many)
            case _:
                raise PlannerError("usage: board CODE DAY HH:MM [COUNT]")
        stop, start = self.network.stop(code), parse_time(when)
        due = [
            hop
            for hop in self.network.hops(self.parse_day(day))
            if hop.origin == code and hop.depart >= start
        ]
        yield f"Departures from {stop.name}, {day} {format_time(start)}"
        for hop in due[:limit]:
            terminus = self.network.line(hop.line).stops[-1].name
            yield f"  {format_time(hop.depart)}  {hop.line:<4} {terminus}"
        if not due:
            yield "  no more departures"

    def plan(self, rest: str) -> Iterable[str]:
        match rest.split():
            case [start, end, day, "by", when]:
                search, wording = self.network.latest_departure, "arriving by"
            case [start, end, day, when]:
                search, wording = self.network.earliest_arrival, "leaving from"
            case _:
                raise PlannerError("usage: plan FROM TO DAY [by] HH:MM")
        origin, target = self.network.stop(start), self.network.stop(end)
        if origin == target:
            raise PlannerError("origin and destination are the same")
        minute = parse_time(when)
        journey = search(origin, target, self.parse_day(day), minute)
        yield f"{origin.name} to {target.name}, {day} {wording} {format_time(minute)}"
        yield from self.describe(journey) if journey else ["  no connection"]

    def describe(self, journey: Journey) -> Iterable[str]:
        previous: Optional[Leg] = None
        for leg in journey.legs:
            if previous is not None:
                wait = leg.board.depart - previous.alight.arrive
                yield f"  change at {self.network.stop(leg.board.origin).name}, {wait} min"
            yield (
                f"  {format_time(leg.board.depart)} {leg.board.origin} -> "
                f"{format_time(leg.alight.arrive)} {leg.alight.target}  line {leg.line}"
            )
            previous = leg
        yield f"  total {journey.arrive - journey.depart} min, {len(journey.legs) - 1} changes"

    def stats(self, _rest: str) -> Iterable[str]:
        calls: defaultdict[str, int] = defaultdict(int)
        for line in self.network.lines.values():
            for stop in line.stops:
                calls[stop.code] += len(line.departures)
            minutes = line.duration * len(line.departures)
            yield f"  line {line.ident:<4} {len(line.departures):>3} runs {minutes:>5} bus-minutes"
        ranking = sorted(self.network.stops.values(), key=lambda stop: (-calls[stop.code], stop.name))
        for stop in ranking:
            yield f"  {stop.name:<16} {calls[stop.code]:>3} calls"

    @staticmethod
    def parse_day(text: str) -> str:
        if text not in SERVICE_DAYS["daily"]:
            raise PlannerError(f"unknown day {text!r}")
        return text


def main() -> None:
    planner = Planner()
    for number, raw in enumerate(sys.stdin, start=1):
        text = raw.split("#")[0].strip()
        if not text:
            continue
        try:
            for output in planner.execute(text):
                print(output)
        except PlannerError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
