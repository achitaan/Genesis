"""Plan journeys on a metro network.

    line CODE MINUTES_BETWEEN_TRAINS Stop -t- Stop -t- Stop ...
    walk Stop, Stop, MINUTES
    close Stop            open Stop
    suspend CODE          resume CODE
    zone NUMBER Stop, Stop, ...
    route FROM -> TO [at HH:MM] [fewest]
    reach FROM MINUTES
    weak                  stations whose closure would split the network
Stop names may contain spaces. Trains leave each terminus from 06:00 on
the given headway until midnight, and take 1 minute to dwell at each stop.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from heapq import heappop, heappush
from itertools import groupby, pairwise
from typing import Iterator, Protocol

FIRST_TRAIN = 6 * 60
END_OF_SERVICE = 24 * 60
DWELL = 1
FARES = {1: 180, 2: 260, 3: 350}


class TransitError(Exception):
    pass


def clock(minutes: int) -> str:
    return f"{minutes // 60 % 24:02}:{minutes % 60:02}"


class Link(Protocol):
    target: str
    label: str

    def arrival(self, now: int) -> tuple[int, int] | None:
        """(departure, arrival) for someone ready at `now`."""


@dataclass(frozen=True)
class Ride:
    target: str
    label: str
    offset: int      # minutes from terminus departure to this stop
    duration: int
    headway: int

    def arrival(self, now: int) -> tuple[int, int] | None:
        first = FIRST_TRAIN + self.offset
        waiting = max(0, now - first)
        departure = first + -(-waiting // self.headway) * self.headway
        if departure - self.offset >= END_OF_SERVICE:
            return None
        return departure, departure + self.duration


@dataclass(frozen=True)
class Walk:
    target: str
    duration: int
    label: str = "walk"

    def arrival(self, now: int) -> tuple[int, int] | None:
        return now, now + self.duration


@dataclass
class Leg:
    label: str
    start: str
    end: str
    departs: int
    arrives: int


@dataclass
class Network:
    lines: dict[str, tuple[int, list[str], list[int]]] = field(default_factory=dict)
    walks: list[tuple[str, str, int]] = field(default_factory=list)
    zones: dict[str, int] = field(default_factory=dict)
    closed: set[str] = field(default_factory=set)
    suspended: set[str] = field(default_factory=set)

    @property
    def stations(self) -> set[str]:
        found = {s for _, stops, _ in self.lines.values() for s in stops}
        return found | {s for a, b, _ in self.walks for s in (a, b)}

    def station(self, text: str) -> str:
        wanted = " ".join(text.split()).casefold()
        matches = sorted(s for s in self.stations if s.casefold().startswith(wanted))
        for match in matches:
            if match.casefold() == wanted:
                return match
        if len(matches) == 1 and wanted:
            return matches[0]
        if matches and wanted:
            raise TransitError(f"'{text}' could be {' or '.join(matches)}")
        raise TransitError(f"no station '{text.strip()}'")

    def links(self, here: str) -> Iterator[Link]:
        for code, (headway, stops, times) in self.lines.items():
            if code in self.suspended:
                continue
            for direction in (1, -1):
                path = stops[::direction]
                gaps = times[::direction]
                offset = 0
                for (a, b), gap in zip(pairwise(path), gaps):
                    if a == here:
                        yield Ride(b, code, offset, gap, headway)
                    offset += gap + DWELL
        for a, b, minutes in self.walks:
            if here == a:
                yield Walk(b, minutes)
            elif here == b:
                yield Walk(a, minutes)

    def search(self, origin: str, start: int, fewest: bool = False) -> dict:
        """Dijkstra over (station, line we arrived on)."""
        initial = (origin, "")
        best = {initial: ((0, start), None, None)}
        queue = [((0, start), origin, "")]
        while queue:
            cost, here, line = heappop(queue)
            if cost > best[here, line][0]:
                continue
            changes, now = cost
            for link in self.links(here):
                # trains pass through a closed station; nobody may change there
                if link.target in self.closed and isinstance(link, Walk):
                    continue
                if here in self.closed and link.label != line:
                    continue
                times = link.arrival(now)
                if times is None:
                    continue
                departs, arrives = times
                changed = link.label != line and line != ""
                new_cost = (changes + changed if fewest else 0, arrives)
                key = (link.target, link.label)
                if key not in best or new_cost < best[key][0]:
                    leg = Leg(link.label, here, link.target, departs, arrives)
                    best[key] = (new_cost, (here, line), leg)
                    heappush(queue, (new_cost, link.target, link.label))
        return best

    def journey(self, origin: str, goal: str, start: int, fewest: bool) -> list[Leg]:
        for end in (origin, goal):
            if end in self.closed:
                raise TransitError(f"{end} is closed")
        best = self.search(origin, start, fewest)
        ends = [(value[0], key) for key, value in best.items() if key[0] == goal]
        if not ends:
            raise TransitError(f"no way from {origin} to {goal} at {clock(start)}")
        _, key = min(ends)
        legs: list[Leg] = []
        while best[key][1] is not None:
            _, previous, leg = best[key]
            legs.append(leg)
            key = previous
        return legs[::-1]

    def fare(self, legs: list[Leg]) -> int | None:
        visited = [legs[0].start] + [leg.end for leg in legs if leg.label != "walk"]
        zones = [self.zones[s] for s in visited if s in self.zones]
        if not zones:
            return None
        span = max(zones) - min(zones) + 1
        return FARES[min(span, max(FARES))]

    def articulation_points(self) -> list[str]:
        """Tarjan's low-link method on the open, running network."""
        graph = {s: {link.target for link in self.links(s)} for s in self.stations}
        order: dict[str, int] = {}
        low: dict[str, int] = {}
        cuts: set[str] = set()

        def visit(node: str, parent: str | None) -> None:
            order[node] = low[node] = len(order)
            children = 0
            for other in sorted(graph[node]):
                if other not in order:
                    children += 1
                    visit(other, node)
                    low[node] = min(low[node], low[other])
                    if parent is not None and low[other] >= order[node]:
                        cuts.add(node)
                elif other != parent:
                    low[node] = min(low[node], order[other])
            if parent is None and children > 1:
                cuts.add(node)

        for station in sorted(graph):
            if station not in order:
                visit(station, None)
        return sorted(cuts)


def parse_clock(text: str) -> int:
    match = re.fullmatch(r"([01]?\d|2[0-3]):([0-5]\d)", text)
    if not match:
        raise TransitError(f"bad time '{text}'")
    return int(match[1]) * 60 + int(match[2])


def add_line(net: Network, rest: str) -> None:
    match = re.fullmatch(r"(\w+)\s+(\d+)\s+(.+)", rest)
    if not match or int(match[2]) == 0:
        raise TransitError("expected: line CODE HEADWAY stops")
    code, headway, path = match[1], int(match[2]), match[3]
    parts = re.split(r"\s+-(\d+)-\s+", path)
    stops = [" ".join(s.split()) for s in parts[::2]]
    times = [int(t) for t in parts[1::2]]
    if code in net.lines or code == "walk":
        raise TransitError(f"line code {code} is taken")
    if len(stops) < 2 or len(set(stops)) != len(stops) or 0 in times:
        raise TransitError(f"line {code} needs distinct stops and positive times")
    if any(re.search(r"-\d", s) for s in stops):
        raise TransitError(f"line {code} has a malformed link")
    net.lines[code] = (headway, stops, times)


def print_route(net: Network, rest: str) -> None:
    match = re.fullmatch(r"(.+?)\s*->\s*(.+?)(?:\s+at\s+(\S+))?(\s+fewest)?", rest)
    if not match:
        raise TransitError("expected: route FROM -> TO [at HH:MM] [fewest]")
    origin, goal = net.station(match[1]), net.station(match[2])
    start = parse_clock(match[3]) if match[3] else 9 * 60
    if origin == goal:
        print(f"you are already at {origin}")
        return
    legs = net.journey(origin, goal, start, bool(match[4]))
    changes = -1
    print(f"{origin} to {goal}, ready at {clock(start)}:")
    for label, group in groupby(legs, key=lambda leg: leg.label):
        ride = list(group)
        changes += 1
        stops = f"{len(ride)} stop(s)" if label != "walk" else "on foot"
        print(
            f"  {clock(ride[0].departs)} {label:<5} {ride[0].start} -> "
            f"{ride[-1].end} ({stops}), arrive {clock(ride[-1].arrives)}"
        )
    fare = net.fare(legs)
    price = f", fare {fare / 100:.2f}" if fare else ""
    print(f"  total {legs[-1].arrives - start} min, {changes} change(s){price}")


def handle(net: Network, command: str, rest: str) -> None:
    match command:
        case "line":
            add_line(net, rest)
        case "walk":
            try:
                a, b, minutes = (part.strip() for part in rest.split(","))
                if not minutes.isdigit() or int(minutes) == 0:
                    raise ValueError
                net.walks.append((net.station(a), net.station(b), int(minutes)))
            except ValueError:
                raise TransitError("expected: walk A, B, MINUTES") from None
        case "close":
            net.closed.add(net.station(rest))
        case "open":
            net.closed.discard(net.station(rest))
        case "suspend" | "resume":
            if rest not in net.lines:
                raise TransitError(f"no line '{rest}'")
            (net.suspended.add if command == "suspend" else net.suspended.discard)(rest)
        case "zone":
            number, _, names = rest.partition(" ")
            if not number.isdigit():
                raise TransitError("zone needs a number")
            for name in names.split(","):
                net.zones[net.station(name)] = int(number)
        case "route":
            print_route(net, rest)
        case "reach":
            name, _, limit = rest.rpartition(" ")
            if not limit.isdigit():
                raise TransitError("expected: reach STATION MINUTES")
            origin = net.station(name)
            times: dict[str, int] = {}
            for (stop, _), (cost, _, _) in net.search(origin, 9 * 60).items():
                took = cost[1] - 9 * 60
                if stop != origin and took <= int(limit) and stop not in net.closed:
                    times[stop] = min(took, times.get(stop, took))
            listing = ", ".join(
                f"{stop} {took}" for took, stop in sorted((t, s) for s, t in times.items()))
            print(f"within {limit} min of {origin}: {listing or 'nothing'}")
        case "weak":
            print(f"weak points: {', '.join(net.articulation_points()) or 'none'}")
        case _:
            raise TransitError(f"unknown command '{command}'")


def main() -> None:
    net = Network()
    for number, line in enumerate(sys.stdin, 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        command, _, rest = line.partition(" ")
        try:
            handle(net, command, rest.strip())
        except TransitError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
