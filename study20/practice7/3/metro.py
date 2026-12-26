"""Journey planner for a small metro network.

The network is written as lines of stations with minutes between them:

    line Red every 6: Airport 5 Mill 3 Centre 2 Harbour
    line Loop every 8 ring: A 2 B 3 C 4       (the 4 leads back to A)
    line Shuttle every 10 oneway: P 3 Q
    walk Centre Museum 4
    change Centre 3                           (default is 2 minutes)

followed by questions:

    route A B [avoiding X Y ...]
    fewest A B                                (fewest changes, then time)
    within A 15
    close X [Y]                               (a station, or the track X-Y)
    reopen
    weak                                      (stations and tracks that would split it)
    centre                                    (the best place to meet)
    lines
"""

import heapq
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

WALK = "walk"


@dataclass
class Line:
    name: str
    every: int
    stations: list[str]
    minutes: list[int]
    ring: bool = False
    oneway: bool = False

    def hops(self):
        """Yield (from, to, minutes) for every ride between neighbours."""
        onward = self.stations[1:] + (self.stations[:1] if self.ring else [])
        for a, b, minutes in zip(self.stations, onward, self.minutes):
            yield a, b, minutes
            if not self.oneway:
                yield b, a, minutes


class Hop(NamedTuple):
    target: str
    line: str
    minutes: int


class Leg(NamedTuple):
    line: str
    stations: list[str]
    minutes: int


@dataclass
class Network:
    lines: dict[str, Line] = field(default_factory=dict)
    hops: dict[str, list[Hop]] = field(default_factory=lambda: defaultdict(list))
    change_time: dict[str, int] = field(default_factory=dict)
    closed_stations: set[str] = field(default_factory=set)
    closed_tracks: set[frozenset[str]] = field(default_factory=set)

    def add_line(self, line):
        self.lines[line.name] = line
        for a, b, minutes in line.hops():
            self.hops[a].append(Hop(b, line.name, minutes))
            self.hops[b]                        # make sure that b is known

    def add_walk(self, a, b, minutes):
        self.hops[a].append(Hop(b, WALK, minutes))
        self.hops[b].append(Hop(a, WALK, minutes))

    def open_hops(self, station, avoid=frozenset()):
        for hop in self.hops[station]:
            if hop.target in self.closed_stations or hop.target in avoid:
                continue
            if hop.line != WALK and frozenset((station, hop.target)) in self.closed_tracks:
                continue
            yield hop

    def boarding(self, station, line, first):
        """Minutes lost when boarding: half the interval, plus the change."""
        if line == WALK:
            return 0
        wait = self.lines[line].every / 2
        return wait if first else wait + self.change_time.get(station, 2)

    def search(self, start, goal=None, avoid=frozenset(), fewest=False):
        """Dijkstra over (station, line used to get there).

        With a goal, return (cost, legs) or None. Without one, return the
        fastest time to each station. A cost is (minutes, rides), or
        (rides, minutes) if the fewest rides are wanted.
        """
        origin = (start, None)
        costs = {origin: (0, 0)}
        previous = {}
        settled = set()
        arrival = {}
        heap = [((0, 0), start, "")]
        while heap:
            cost, station, line = heapq.heappop(heap)
            state = (station, line or None)
            if state in settled:
                continue
            settled.add(state)
            arrival.setdefault(station, cost)
            if station == goal:
                return cost, self.trace(previous, state)
            for hop in self.open_hops(station, avoid):
                minutes, rides = hop.minutes, 0
                if hop.line != state[1]:
                    minutes += self.boarding(station, hop.line, first=state[1] is None)
                    rides = hop.line != WALK
                step = (rides, minutes) if fewest else (minutes, rides)
                total = (cost[0] + step[0], cost[1] + step[1])
                target = (hop.target, hop.line)
                if target not in costs or total < costs[target]:
                    costs[target] = total
                    previous[target] = state, hop.minutes
                    heapq.heappush(heap, (total, *target))
        return arrival if goal is None else None

    @staticmethod
    def trace(previous, state):
        legs = []
        while state in previous:
            before, minutes = previous[state]
            station, line = state
            if legs and legs[-1].line == line:
                last = legs[-1]
                legs[-1] = Leg(line, [before[0]] + last.stations, last.minutes + minutes)
            else:
                legs.append(Leg(line, [before[0], station], minutes))
            state = before
        return legs[::-1]

    def weak_points(self):
        """Articulation stations and bridge tracks, by Tarjan's low-links.

        One-way tracks count as if they ran both ways.
        """
        near = defaultdict(set)
        for station in self.hops:
            if station not in self.closed_stations:
                near[station]
                for hop in self.open_hops(station):
                    near[station].add(hop.target)
                    near[hop.target].add(station)
        order, low = {}, {}
        stations, tracks = set(), []

        def visit(here, parent):
            order[here] = low[here] = len(order)
            branches = 0
            for there in sorted(near[here]):
                if there == parent:
                    continue
                if there in order:
                    low[here] = min(low[here], order[there])
                    continue
                branches += 1
                visit(there, here)
                low[here] = min(low[here], low[there])
                if parent is not None and low[there] >= order[here]:
                    stations.add(here)
                if low[there] > order[here]:
                    tracks.append(tuple(sorted((here, there))))
            if parent is None and branches > 1:
                stations.add(here)

        parts = 0
        for station in sorted(near):
            if station not in order:
                parts += 1
                visit(station, None)
        return sorted(stations), sorted(tracks), parts


class Mistake(Exception):
    pass


LINE = re.compile(r"line (?P<name>\S+) every (?P<every>\d+)(?P<flags>( ring| oneway)*)\s*:"
                  r"\s*(?P<rest>.+)")


class Planner:
    def __init__(self):
        self.net = Network()

    def station(self, name):
        if name not in self.net.hops:
            close = [s for s in self.net.hops if s.lower().startswith(name[:3].lower())]
            hint = f" (perhaps {' or '.join(sorted(close))}?)" if close else ""
            raise Mistake(f"no station {name}{hint}")
        return name

    def open_station(self, name):
        if self.station(name) in self.net.closed_stations:
            raise Mistake(f"{name} is closed")
        return name

    def read_line(self, text):
        match = LINE.fullmatch(text)
        if not match:
            raise Mistake("a line looks like: line Red every 6: A 5 B 3 C")
        if match["name"] in self.net.lines:
            raise Mistake(f"line {match['name']} is there already")
        words = match["rest"].split()
        stations, times = words[::2], words[1::2]
        ring = "ring" in match["flags"]
        if len(times) != len(stations) - (not ring) or len(stations) < 2:
            raise Mistake("stations and minutes must alternate")
        if not all(t.isdigit() and int(t) for t in times):
            raise Mistake("the minutes must be positive whole numbers")
        if len(set(stations)) < len(stations):
            raise Mistake("a line cannot visit a station twice")
        if int(match["every"]) == 0:
            raise Mistake("trains cannot run every 0 minutes")
        self.net.add_line(Line(match["name"], int(match["every"]), stations,
                               [int(t) for t in times], ring, "oneway" in match["flags"]))

    def ask(self, text):
        verb, *words = text.split()
        if verb == "line":
            self.read_line(text)
            return
        method = getattr(self, "on_" + verb, None)
        if method is None:
            raise Mistake(f"unknown word {verb}")
        try:
            method(*words)
        except TypeError:
            raise Mistake(f"{verb} does not take {len(words)} value(s)") from None

    def on_walk(self, a, b, minutes):
        if not minutes.isdigit():
            raise Mistake(f"bad minutes {minutes}")
        self.net.add_walk(self.station(a), self.station(b), int(minutes))

    def on_change(self, name, minutes):
        if not minutes.isdigit():
            raise Mistake(f"bad minutes {minutes}")
        self.net.change_time[self.station(name)] = int(minutes)

    def on_route(self, a, b, *rest):
        if rest and rest[0] != "avoiding":
            raise Mistake(f"expected avoiding, not {rest[0]}")
        avoid = frozenset(map(self.station, rest[1:]))
        if avoid & {a, b}:
            raise Mistake("a journey cannot avoid its own ends")
        self.show_route(a, b, avoid=avoid)

    def on_fewest(self, a, b):
        self.show_route(a, b, fewest=True)

    def show_route(self, a, b, avoid=frozenset(), fewest=False):
        self.open_station(a)
        self.open_station(b)
        found = self.net.search(a, b, avoid, fewest)
        if found is None:
            print(f"{a} to {b}: no way through")
            return
        cost, legs = found
        rides, minutes = cost if fewest else cost[::-1]
        if not legs:
            print(f"{a} to {b}: you are there")
            return
        print(f"{a} to {b}: {minutes:g} min, {rides} train{'s' if rides != 1 else ''}")
        for leg in legs:
            stops = len(leg.stations) - 1
            if leg.line == WALK:
                print(f"  walk {' - '.join(leg.stations)} ({leg.minutes} min)")
            else:
                via = f" via {', '.join(leg.stations[1:-1])}" if stops > 1 else ""
                print(f"  {leg.line}: {leg.stations[0]} - {leg.stations[-1]}{via}"
                      f" ({leg.minutes} min)")

    def on_within(self, name, minutes):
        if not minutes.isdigit():
            raise Mistake(f"bad minutes {minutes}")
        times = self.net.search(self.open_station(name))
        reached = [(cost[0], s) for s, cost in times.items()
                   if s != name and cost[0] <= int(minutes)]
        text = ", ".join(f"{s} {t:g}" for t, s in sorted(reached))
        print(f"within {minutes} min of {name}: {text or 'nothing'}")

    def on_close(self, a, b=None):
        if b is None:
            self.net.closed_stations.add(self.station(a))
            print(f"{a} is closed")
            return
        if not any(hop.target == b and hop.line != WALK
                   for hop in self.net.hops[self.station(a)]):
            raise Mistake(f"no track from {a} to {b}")
        self.net.closed_tracks.add(frozenset((a, b)))
        print(f"the track {a} - {b} is closed")

    def on_reopen(self):
        self.net.closed_stations.clear()
        self.net.closed_tracks.clear()
        print("everything is open")

    def on_weak(self):
        stations, tracks, parts = self.net.weak_points()
        if parts != 1:
            print(f"the network is in {parts} parts")
        print("key stations:", ", ".join(stations) or "none")
        print("key tracks:", ", ".join(" - ".join(t) for t in tracks) or "none")

    def on_centre(self):
        stations = sorted(set(self.net.hops) - self.net.closed_stations)
        worst = {}
        for s in stations:
            times = self.net.search(s)
            if len(times) == len(stations):
                far = max(times, key=lambda t: (times[t][0], t))
                mean = sum(cost[0] for cost in times.values()) / (len(times) - 1)
                worst[s] = times[far][0], mean, far
        if not worst:
            raise Mistake("no station reaches all the others")
        best = min(worst, key=lambda s: (worst[s][:2], s))
        limit, mean, far = worst[best]
        print(f"best centre: {best}, {limit:g} min to {far} at most, {mean:.1f} on average")

    def on_lines(self):
        for line in self.net.lines.values():
            kind = "ring" if line.ring else "one way" if line.oneway else "both ways"
            print(f"  {line.name:<8} {len(line.stations):>2} stations, "
                  f"{sum(line.minutes):>2} min, every {line.every}, {kind}")


def main():
    planner = Planner()
    for number, raw in enumerate(sys.stdin, 1):
        text = " ".join(raw.partition("#")[0].split())
        if not text:
            continue
        try:
            planner.ask(text)
        except Mistake as problem:
            print(f"line {number}: {problem}")


if __name__ == "__main__":
    main()
