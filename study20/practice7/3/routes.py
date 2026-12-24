"""Plan delivery rounds from one depot with vans of limited capacity.

Input is a sequence of lines (blank lines and '#' comments are ignored):

    depot X Y
    van NAME CAPACITY MAX_KM
    stop NAME X Y DEMAND [EARLIEST-LATEST]
    speed KM_PER_HOUR
    service MINUTES
    start HH:MM

Routes are built with the Clarke-Wright savings method, improved with 2-opt
and relocation moves, and then assigned to the smallest van that can run them.
A delivery window is never missed; a van that arrives early waits.
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass, field
from itertools import combinations
from typing import Iterable, Iterator, Optional

TIME_RE = re.compile(r"^(\d{1,2}):(\d{2})$")
EPSILON = 1e-9


class PlanError(ValueError):
    """A line of the input could not be understood."""


@dataclass(frozen=True)
class Point:
    x: float
    y: float

    def distance(self, other: Point) -> float:
        return math.hypot(self.x - other.x, self.y - other.y)


@dataclass(frozen=True, order=True)
class Van:
    capacity: int
    max_km: float
    name: str


@dataclass(frozen=True)
class Stop:
    name: str
    where: Point
    demand: int
    window: Optional[tuple[int, int]] = None


@dataclass
class Problem:
    depot: Optional[Point] = None
    vans: list[Van] = field(default_factory=list)
    stops: dict[str, Stop] = field(default_factory=dict)
    speed: float = 40.0
    service: int = 5
    start: int = 8 * 60
    warnings: list[str] = field(default_factory=list)


@dataclass
class Route:
    stops: list[Stop]

    @property
    def load(self) -> int:
        return sum(stop.demand for stop in self.stops)

    def length(self, depot: Point) -> float:
        total = 0.0
        here = depot
        for stop in self.stops:
            total += here.distance(stop.where)
            here = stop.where
        return total + here.distance(depot)

    def __str__(self) -> str:
        return " > ".join(stop.name for stop in self.stops)


def parse_time(text: str) -> int:
    match = TIME_RE.match(text)
    if match is None:
        raise PlanError(f"bad time {text!r}")
    hours, minutes = int(match[1]), int(match[2])
    if hours > 23 or minutes > 59:
        raise PlanError(f"time out of range {text!r}")
    return hours * 60 + minutes


def format_time(minutes: float) -> str:
    whole = int(minutes + 0.5)
    return f"{whole // 60:02d}:{whole % 60:02d}"


def number(text: str, what: str, *, positive: bool = False) -> float:
    try:
        value = float(text)
    except ValueError:
        raise PlanError(f"{what} is not a number: {text!r}") from None
    if not math.isfinite(value):
        raise PlanError(f"{what} must be finite")
    if positive and value <= 0:
        raise PlanError(f"{what} must be positive")
    return value


def whole(text: str, what: str) -> int:
    if not text.isdigit() or int(text) == 0:
        raise PlanError(f"{what} must be a positive whole number: {text!r}")
    return int(text)


def parse_window(text: str) -> tuple[int, int]:
    first, dash, last = text.partition("-")
    if not dash:
        raise PlanError(f"window needs the form HH:MM-HH:MM: {text!r}")
    window = parse_time(first), parse_time(last)
    if window[0] >= window[1]:
        raise PlanError(f"window ends before it begins: {text!r}")
    return window


def apply_line(problem: Problem, words: list[str]) -> None:
    keyword, args = words[0].lower(), words[1:]
    counts = {"depot": (2, 2), "van": (3, 3), "stop": (4, 5),
              "speed": (1, 1), "service": (1, 1), "start": (1, 1)}
    if keyword not in counts:
        raise PlanError(f"unknown keyword {keyword!r}")
    low, high = counts[keyword]
    if not low <= len(args) <= high:
        raise PlanError(f"{keyword} takes {low if low == high else f'{low} or {high}'} "
                        f"values, got {len(args)}")

    if keyword == "depot":
        if problem.depot is not None:
            raise PlanError("the depot is already set")
        problem.depot = Point(number(args[0], "x"), number(args[1], "y"))
    elif keyword == "van":
        if any(van.name == args[0] for van in problem.vans):
            raise PlanError(f"van {args[0]} is listed twice")
        problem.vans.append(Van(whole(args[1], "capacity"),
                                number(args[2], "range", positive=True), args[0]))
    elif keyword == "stop":
        name = args[0]
        if name in problem.stops:
            raise PlanError(f"stop {name} is listed twice")
        where = Point(number(args[1], "x"), number(args[2], "y"))
        window = parse_window(args[4]) if len(args) == 5 else None
        problem.stops[name] = Stop(name, where, whole(args[3], "demand"), window)
    elif keyword == "speed":
        problem.speed = number(args[0], "speed", positive=True)
    elif keyword == "service":
        problem.service = whole(args[0], "service time")
    else:
        problem.start = parse_time(args[0])


def read_problem(lines: Iterable[str]) -> Problem:
    problem = Problem()
    for line_number, line in enumerate(lines, start=1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            apply_line(problem, words)
        except PlanError as error:
            problem.warnings.append(f"line {line_number}: {error}")
    return problem


class Planner:
    def __init__(self, problem: Problem, depot: Point) -> None:
        self.problem = problem
        self.depot = depot
        self.capacity = max(van.capacity for van in problem.vans)
        self.max_km = max(van.max_km for van in problem.vans)

    def fits_some_van(self, route: Route) -> bool:
        load, length = route.load, route.length(self.depot)
        return any(load <= van.capacity and length <= van.max_km + EPSILON
                   for van in self.problem.vans)

    def lateness(self, route: Route) -> float:
        """Minutes by which the route misses its windows, all stops together."""
        return sum(max(0.0, clock - stop.window[1])
                   for stop, clock, _ in self.timetable(route) if stop.window)

    def workable(self, route: Route) -> bool:
        return self.fits_some_van(route) and self.lateness(route) <= EPSILON

    def split_reachable(self) -> tuple[list[Stop], list[Stop]]:
        good: list[Stop] = []
        bad: list[Stop] = []
        for stop in self.problem.stops.values():
            (good if self.workable(Route([stop])) else bad).append(stop)
        return good, bad

    def savings(self, stops: list[Stop]) -> Iterator[tuple[float, Stop, Stop]]:
        for a, b in combinations(stops, 2):
            gain = (a.where.distance(self.depot) + b.where.distance(self.depot)
                    - a.where.distance(b.where))
            if gain > EPSILON:
                yield gain, a, b

    def build(self, stops: list[Stop]) -> list[Route]:
        owner = {stop.name: Route([stop]) for stop in stops}
        ranked = sorted(self.savings(stops),
                        key=lambda item: (-item[0], item[1].name, item[2].name))
        for _, a, b in ranked:
            left, right = owner[a.name], owner[b.name]
            if left is right:
                continue
            merged = self.join(left.stops, a, right.stops, b)
            if merged is None:
                continue
            if not self.workable(merged):
                merged = Route(merged.stops[::-1])
                if not self.workable(merged):
                    continue
            for stop in merged.stops:
                owner[stop.name] = merged
        unique: list[Route] = []
        for route in owner.values():
            if not any(route is seen for seen in unique):
                unique.append(route)
        return unique

    @staticmethod
    def join(left: list[Stop], a: Stop, right: list[Stop], b: Stop) -> Optional[Route]:
        """Join two routes so that a and b become neighbours, if both are ends."""
        if a not in (left[0], left[-1]) or b not in (right[0], right[-1]):
            return None
        head = left if left[-1] is a else left[::-1]
        tail = right if right[0] is b else right[::-1]
        return Route(head + tail)

    def two_opt(self, route: Route) -> bool:
        changed = False
        best = route.length(self.depot)
        improved = True
        while improved:
            improved = False
            for i, j in combinations(range(len(route.stops) + 1), 2):
                if j - i < 2:
                    continue
                order = route.stops[:i] + route.stops[i:j][::-1] + route.stops[j:]
                length = Route(order).length(self.depot)
                if length < best - 1e-6 and self.workable(Route(order)):
                    route.stops, best = order, length
                    improved = changed = True
        return changed

    def relocate(self, routes: list[Route]) -> bool:
        """Move one stop to another route when that shortens the total."""
        for source in routes:
            for target in routes:
                if source is target:
                    continue
                before = source.length(self.depot) + target.length(self.depot)
                for i, stop in enumerate(source.stops):
                    rest = Route(source.stops[:i] + source.stops[i + 1:])
                    for j in range(len(target.stops) + 1):
                        grown = Route(target.stops[:j] + [stop] + target.stops[j:])
                        after = rest.length(self.depot) + grown.length(self.depot)
                        if after < before - 1e-6 and self.workable(grown):
                            source.stops, target.stops = rest.stops, grown.stops
                            return True
        return False

    def plan(self, stops: list[Stop]) -> list[Route]:
        routes = self.build(stops)
        moving = True
        while moving:
            for route in routes:
                self.two_opt(route)
            moving = self.relocate(routes)
            routes = [route for route in routes if route.stops]
        return sorted(routes, key=lambda r: (-r.length(self.depot), str(r)))

    def assign(self, routes: list[Route]) -> list[tuple[Route, Optional[Van]]]:
        """Give the heaviest routes first pick of the smallest van that will do."""
        free = sorted(self.problem.vans)
        chosen: dict[int, Van] = {}
        for index in sorted(range(len(routes)), key=lambda k: (-routes[k].load, k)):
            route = routes[index]
            for van in free:
                if route.load <= van.capacity and \
                        route.length(self.depot) <= van.max_km + EPSILON:
                    chosen[index] = van
                    free.remove(van)
                    break
        return [(route, chosen.get(i)) for i, route in enumerate(routes)]

    def timetable(self, route: Route) -> Iterator[tuple[Stop, float, str]]:
        clock = float(self.problem.start)
        here = self.depot
        for stop in route.stops:
            clock += here.distance(stop.where) / self.problem.speed * 60
            note = ""
            if stop.window is not None:
                opens, closes = stop.window
                if clock < opens:
                    note = f"waits {opens - clock:.0f} min"
                    clock = float(opens)
                elif closes - clock < 10:
                    note = "tight"
            yield stop, clock, note
            clock += self.problem.service
            here = stop.where


def report(planner: Planner, routes: list[Route]) -> None:
    total = 0.0
    waiting = 0
    unserved = 0
    for index, (route, van) in enumerate(planner.assign(routes), start=1):
        length = route.length(planner.depot)
        total += length
        if van is None:
            print(f"Route {index}: NO VAN LEFT, {length:.1f} km, load {route.load}")
            unserved += len(route.stops)
        else:
            print(f"Route {index}: van {van.name}, {length:.1f} km, "
                  f"load {route.load}/{van.capacity} ({route.load / van.capacity:.0%})")
        for stop, clock, note in planner.timetable(route):
            waiting += note.startswith("waits")
            line = f"  {format_time(clock)}  {stop.name:<10} {stop.demand:>4}  {note}"
            print(line.rstrip())
    direct = sum(2 * planner.depot.distance(stop.where)
                 for route in routes for stop in route.stops)
    print(f"Total {total:.1f} km in {len(routes)} routes; "
          f"separate trips would take {direct:.1f} km")
    print(f"Stops with a wait: {waiting}; stops without a van: {unserved}")


def main() -> int:
    problem = read_problem(sys.stdin)
    for warning in problem.warnings:
        print(f"ignored {warning}")
    if problem.depot is None:
        print("error: no depot given")
        return 1
    if not problem.vans:
        print("error: no vans given")
        return 1
    planner = Planner(problem, problem.depot)
    good, bad = planner.split_reachable()
    for stop in bad:
        if stop.demand > planner.capacity:
            reason = "too heavy"
        elif planner.fits_some_van(Route([stop])):
            reason = "window closes before a van can arrive"
        else:
            reason = "out of range"
        print(f"cannot serve {stop.name}: {reason}")
    if not good:
        print("nothing to deliver")
        return 0
    report(planner, planner.plan(good))
    return 0


if __name__ == "__main__":
    sys.exit(main())
