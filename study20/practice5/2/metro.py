"""Journey planner for a small metro network.

    line NAME: Station MIN Station MIN Station ...
    change STATION MIN             minutes needed to change lines there
    close STATION | reopen STATION
    route FROM -> TO [fewest changes]
    reach STATION within MIN
    lines | stations
"""

import heapq
import sys
from collections import defaultdict
from collections.abc import Iterator
from dataclasses import dataclass, field
from itertools import groupby

DEFAULT_CHANGE = 4


class MetroError(Exception):
    pass


@dataclass(frozen=True, order=True)
class Platform:
    station: str
    line: str


@dataclass(frozen=True)
class Hop:
    line: str
    start: str
    end: str
    minutes: int


@dataclass
class Journey:
    hops: list[Hop]
    minutes: int
    changes: int


@dataclass
class Network:
    lines: dict[str, list[str]] = field(default_factory=dict)
    hops: dict[Platform, list[Hop]] = field(default_factory=lambda: defaultdict(list))
    platforms: dict[str, list[Platform]] = field(default_factory=lambda: defaultdict(list))
    change_minutes: dict[str, int] = field(default_factory=dict)
    closed: set[str] = field(default_factory=set)

    def add_line(self, name: str, stations: list[str], minutes: list[int]) -> None:
        if name in self.lines:
            raise MetroError(f"line {name} already exists")
        if len(set(stations)) != len(stations):
            raise MetroError("a line may not visit a station twice")
        self.lines[name] = stations
        for station in stations:
            self.platforms[station].append(Platform(station, name))
        for start, end, time in zip(stations, stations[1:], minutes):
            self.hops[Platform(start, name)].append(Hop(name, start, end, time))
            self.hops[Platform(end, name)].append(Hop(name, end, start, time))

    def require(self, station: str) -> str:
        if station not in self.platforms:
            raise MetroError(f"unknown station '{station}'")
        return station

    def require_open(self, station: str) -> str:
        if self.require(station) in self.closed:
            raise MetroError(f"{station} is closed")
        return station

    def change_time(self, station: str) -> int:
        return self.change_minutes.get(station, DEFAULT_CHANGE)

    def moves(self, here: Platform) -> Iterator[tuple[Platform, int, int, Hop | None]]:
        """Yield (platform, minutes, changes, hop) for every single move.

        Trains run through closed stations but nobody can change there.
        """
        for hop in self.hops[here]:
            yield Platform(hop.end, here.line), hop.minutes, 0, hop
        if here.station not in self.closed:
            for other in self.platforms[here.station]:
                if other != here:
                    yield other, self.change_time(here.station), 1, None


def search(network: Network, origin: str, fewest_changes: bool = False):
    """Dijkstra over platforms; return the best cost and arrival move of each."""

    def rank(minutes: int, changes: int) -> tuple[int, int]:
        return (changes, minutes) if fewest_changes else (minutes, changes)

    best: dict[Platform, tuple[int, int]] = {}
    came_from: dict[Platform, tuple[Platform, Hop | None]] = {}
    queue = []
    for platform in network.platforms[origin]:
        best[platform] = (0, 0)
        queue.append(((0, 0), platform))
    heapq.heapify(queue)
    settled = set()
    while queue:
        cost, here = heapq.heappop(queue)
        if here in settled:
            continue
        settled.add(here)
        for there, minutes, changes, hop in network.moves(here):
            step = rank(minutes, changes)
            total = (cost[0] + step[0], cost[1] + step[1])
            if there not in best or total < best[there]:
                best[there] = total
                came_from[there] = (here, hop)
                heapq.heappush(queue, (total, there))
    costs = {platform: rank(*cost) for platform, cost in best.items()}
    return costs, came_from


def plan(network: Network, origin: str, target: str, fewest_changes: bool) -> Journey:
    costs, came_from = search(network, origin, fewest_changes)
    arrivals = [p for p in network.platforms[target] if p in costs]
    if not arrivals:
        raise MetroError(f"no way to get from {origin} to {target}")

    def preference(platform: Platform):
        minutes, changes = costs[platform]
        cost = (changes, minutes) if fewest_changes else (minutes, changes)
        return cost, platform

    here = min(arrivals, key=preference)
    minutes, changes = costs[here]
    hops = []
    while here in came_from:
        here, hop = came_from[here]
        if hop:
            hops.append(hop)
    return Journey(hops[::-1], minutes, changes)


def describe(journey: Journey, network: Network) -> Iterator[str]:
    plural = "" if journey.changes == 1 else "s"
    yield f"{journey.minutes} min, {journey.changes} change{plural}"
    legs = [(line, list(hops)) for line, hops in groupby(journey.hops, lambda hop: hop.line)]
    for position, (line, hops) in enumerate(legs):
        if position:
            station = hops[0].start
            yield f"  change at {station} ({network.change_time(station)} min)"
        ride = sum(hop.minutes for hop in hops)
        stops = "1 stop" if len(hops) == 1 else f"{len(hops)} stops"
        yield f"  {line}: {hops[0].start} to {hops[-1].end} ({stops}, {ride} min)"


# --- command handling -------------------------------------------------------


def parse_minutes(text: str) -> int:
    if not text.isdecimal():
        raise MetroError(f"'{text}' is not a number of minutes")
    return int(text)


def split_station_number(text: str, usage: str) -> tuple[str, int]:
    words = text.split()
    if len(words) != 2:
        raise MetroError(f"usage: {usage}")
    return words[0], parse_minutes(words[1])


def do_line(network: Network, text: str) -> Iterator[str]:
    name, colon, body = text.partition(":")
    name = name.strip()
    words = body.split()
    if not colon or not name:
        raise MetroError("usage: line NAME: STATION MIN STATION ...")
    if len(words) < 3 or len(words) % 2 == 0:
        raise MetroError("a line alternates stations and minutes, ending in a station")
    stations = words[::2]
    minutes = [parse_minutes(word) for word in words[1::2]]
    if 0 in minutes:
        raise MetroError("trains need at least 1 minute between stations")
    network.add_line(name, stations, minutes)
    yield f"line {name}: {len(stations)} stations, {sum(minutes)} min end to end"


def do_change(network: Network, text: str) -> Iterator[str]:
    station, minutes = split_station_number(text, "change STATION MIN")
    network.change_minutes[network.require(station)] = minutes
    yield f"changing at {station} takes {minutes} min"


def do_close(network: Network, text: str) -> Iterator[str]:
    station = network.require_open(text)
    network.closed.add(station)
    yield f"{station} closed"


def do_reopen(network: Network, text: str) -> Iterator[str]:
    station = network.require(text)
    if station not in network.closed:
        raise MetroError(f"{station} is not closed")
    network.closed.remove(station)
    yield f"{station} reopened"


def do_route(network: Network, text: str) -> Iterator[str]:
    trimmed = text.removesuffix("fewest changes")
    fewest_changes = trimmed != text
    ends = [part.strip() for part in trimmed.split("->")]
    if len(ends) != 2 or not all(ends):
        raise MetroError("usage: route FROM -> TO [fewest changes]")
    origin, target = map(network.require_open, ends)
    if origin == target:
        raise MetroError("you are already there")
    journey = plan(network, origin, target, fewest_changes)
    summary, *details = describe(journey, network)
    yield f"{origin} -> {target}: {summary}"
    yield from details


def do_reach(network: Network, text: str) -> Iterator[str]:
    station, minutes = split_station_number(
        text.replace(" within ", " "), "reach STATION within MIN"
    )
    costs, _ = search(network, network.require_open(station))
    nearest: dict[str, int] = {}
    for platform, (time, _) in costs.items():
        nearest[platform.station] = min(time, nearest.get(platform.station, time))
    found = sorted(
        (time, name)
        for name, time in nearest.items()
        if 0 < time <= minutes and name not in network.closed
    )
    yield f"within {minutes} min of {station}: {len(found)} stations"
    for time, name in found:
        yield f"  {time:>3}  {name}"


def do_lines(network: Network, _: str) -> Iterator[str]:
    if not network.lines:
        yield "no lines yet"
    for name, stations in network.lines.items():
        yield f"{name}: " + " - ".join(stations)


def do_stations(network: Network, _: str) -> Iterator[str]:
    for station in sorted(network.platforms):
        lines = ", ".join(platform.line for platform in network.platforms[station])
        note = " [closed]" if station in network.closed else ""
        yield f"{station} ({lines}){note}"


COMMANDS = {
    "line": do_line,
    "change": do_change,
    "close": do_close,
    "reopen": do_reopen,
    "route": do_route,
    "reach": do_reach,
    "lines": do_lines,
    "stations": do_stations,
}


def main() -> None:
    network = Network()
    for number, raw in enumerate(sys.stdin, 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        word, _, rest = text.partition(" ")
        try:
            if word not in COMMANDS:
                raise MetroError(f"unknown command '{word}'")
            for output in COMMANDS[word](network, rest.strip()):
                print(output)
        except MetroError as error:
            print(f"error on line {number}: {error}")


if __name__ == "__main__":
    main()
