"""Transit network analyser.

A network is described with 'line' and 'walk' statements and then queried:

    line RED: Alder -3- Birch -4- Cedar
    walk Birch Dock 6
    route Alder Dock            fastest journey, changes cost a penalty
    penalty 5                   minutes lost on every change of line
    close Birch / reopen Birch
    reach Alder 10 | hubs | critical | islands | mst | eccentric | tour A B C
"""

from __future__ import annotations

import heapq
import re
import sys
from collections import Counter, defaultdict, deque
from itertools import count, pairwise, permutations
from typing import Iterator, NamedTuple, Protocol

WALK = "walk"


class NetworkError(Exception):
    pass


class Link(NamedTuple):
    to: str
    minutes: int
    service: str


class Leg(NamedTuple):
    service: str
    stops: list[str]
    minutes: int


class Command(Protocol):
    def __call__(self, network: Network, argument: str) -> Iterator[str]: ...


class Network:
    def __init__(self) -> None:
        self.links: defaultdict[str, list[Link]] = defaultdict(list)
        self.lines: dict[str, list[str]] = {}
        self.closed: set[str] = set()
        self.penalty = 3

    def connect(self, a: str, b: str, minutes: int, service: str) -> None:
        if a == b:
            raise NetworkError(f"{a} cannot link to itself")
        if minutes <= 0:
            raise NetworkError("travel time must be positive")
        self.links[a].append(Link(b, minutes, service))
        self.links[b].append(Link(a, minutes, service))

    def station(self, name: str) -> str:
        if name not in self.links:
            raise NetworkError(f"unknown station {name}")
        return name

    def open_stations(self) -> list[str]:
        return sorted(s for s in self.links if s not in self.closed)

    def neighbours(self, station: str) -> set[str]:
        return {link.to for link in self.links[station] if link.to not in self.closed}

    def journey(self, start: str, goal: str) -> tuple[int, list[Leg]] | None:
        """Dijkstra over (station, service) states so changes can be charged."""
        for name in (start, goal):
            if self.station(name) in self.closed:
                raise NetworkError(f"{name} is closed")
        ticket = count()
        origin = (start, "")
        best = {origin: 0}
        previous: dict[tuple[str, str], tuple[tuple[str, str], int]] = {}
        frontier = [(0, next(ticket), origin)]
        while frontier:
            cost, _, state = heapq.heappop(frontier)
            here, service = state
            if cost > best[state]:
                continue
            if here == goal:
                return cost, self._legs(previous, state)
            for link in self.links[here]:
                if link.to in self.closed:
                    continue
                changing = service not in ("", WALK, link.service) and link.service != WALK
                step = link.minutes + (self.penalty if changing else 0)
                after = (link.to, link.service)
                if cost + step < best.get(after, sys.maxsize):
                    best[after] = cost + step
                    previous[after] = state, link.minutes
                    heapq.heappush(frontier, (cost + step, next(ticket), after))
        return None

    @staticmethod
    def _legs(previous: dict, state: tuple[str, str]) -> list[Leg]:
        hops = []
        while state in previous:
            parent, minutes = previous[state]
            hops.append((parent[0], state[0], state[1], minutes))
            state = parent
        legs: list[Leg] = []
        for origin, target, service, minutes in reversed(hops):
            if legs and legs[-1].service == service:
                last = legs.pop()
                legs.append(Leg(service, last.stops + [target], last.minutes + minutes))
            else:
                legs.append(Leg(service, [origin, target], minutes))
        return legs

    def components(self) -> list[list[str]]:
        unvisited = set(self.open_stations())
        groups = []
        while unvisited:
            queue = deque([min(unvisited)])
            unvisited.discard(queue[0])
            group = []
            while queue:
                here = queue.popleft()
                group.append(here)
                for other in sorted(self.neighbours(here) & unvisited):
                    unvisited.remove(other)
                    queue.append(other)
            groups.append(sorted(group))
        return sorted(groups, key=lambda g: (-len(g), g))

    def cut_points(self) -> tuple[list[str], list[tuple[str, str]]]:
        """Tarjan's articulation points and bridges, iteratively."""
        order: dict[str, int] = {}
        low: dict[str, int] = {}
        points: set[str] = set()
        bridges: list[tuple[str, str]] = []
        for root in self.open_stations():
            if root in order:
                continue
            order[root] = low[root] = len(order)
            children = 0
            stack = [(root, "", iter(sorted(self.neighbours(root))))]
            while stack:
                node, parent, pending = stack[-1]
                child = next(pending, None)
                if child is None:
                    stack.pop()
                    if not parent:
                        continue
                    low[parent] = min(low[parent], low[node])
                    if low[node] > order[parent]:
                        parallel = sum(link.to == node for link in self.links[parent])
                        if parallel == 1:
                            bridges.append(tuple(sorted((parent, node))))
                    if parent != root and low[node] >= order[parent]:
                        points.add(parent)
                elif child not in order:
                    if node == root:
                        children += 1
                    order[child] = low[child] = len(order)
                    stack.append((child, node, iter(sorted(self.neighbours(child)))))
                elif child != parent:
                    low[node] = min(low[node], order[child])
            if children > 1:
                points.add(root)
        return sorted(points), sorted(bridges)

    def spanning_forest(self) -> tuple[int, list[tuple[int, str, str]]]:
        parent = {s: s for s in self.open_stations()}

        def find(x: str) -> str:
            while parent[x] != x:
                parent[x] = x = parent[parent[x]]
            return x

        edges = sorted(
            (link.minutes, a, link.to)
            for a in parent
            for link in self.links[a]
            if a < link.to and link.to in parent
        )
        chosen = []
        for minutes, a, b in edges:
            root_a, root_b = find(a), find(b)
            if root_a != root_b:
                parent[root_a] = root_b
                chosen.append((minutes, a, b))
        return sum(m for m, _, _ in chosen), chosen

    def times_from(self, start: str) -> dict[str, int]:
        result = {}
        for other in self.open_stations():
            if other == start:
                result[other] = 0
            elif (found := self.journey(start, other)) is not None:
                result[other] = found[0]
        return result


COMMANDS: dict[str, Command] = {}


def command(func: Command) -> Command:
    COMMANDS[func.__name__.removeprefix("do_")] = func
    return func


@command
def do_line(net: Network, argument: str) -> Iterator[str]:
    match = re.fullmatch(r"(\w+):\s*(\w+(?:\s*-\d+-\s*\w+)+)", argument)
    if not match:
        raise NetworkError("expected NAME: Stop -min- Stop ...")
    name, path = match.groups()
    if name in net.lines or name == WALK:
        raise NetworkError(f"line name {name} already used")
    tokens = re.split(r"\s*-(\d+)-\s*", path)
    stops, times = tokens[::2], [int(t) for t in tokens[1::2]]
    if 0 in times or any(a == b for a, b in pairwise(stops)):
        raise NetworkError("zero time or repeated stop")
    for (a, b), minutes in zip(pairwise(stops), times):
        net.connect(a, b, minutes, name)
    net.lines[name] = stops
    loop = " (loop)" if stops[0] == stops[-1] else ""
    yield f"line {name}: {len(set(stops))} stops, {sum(times)} min{loop}"


@command
def do_walk(net: Network, argument: str) -> Iterator[str]:
    match argument.split():
        case [a, b, minutes] if minutes.isdigit():
            net.connect(a, b, int(minutes), WALK)
            yield f"walkway {a} - {b}: {minutes} min"
        case _:
            raise NetworkError("expected: walk A B MINUTES")


@command
def do_penalty(net: Network, argument: str) -> Iterator[str]:
    if not argument.isdigit():
        raise NetworkError("penalty must be a whole number")
    net.penalty = int(argument)
    yield f"change penalty is now {net.penalty} min"


@command
def do_route(net: Network, argument: str) -> Iterator[str]:
    try:
        start, goal = argument.split()
    except ValueError:
        raise NetworkError("expected: route FROM TO") from None
    found = net.journey(start, goal)
    if found is None:
        yield f"route {start} to {goal}: no connection"
        return
    total, legs = found
    yield f"route {start} to {goal}: {total} min"
    for leg in legs:
        how = "on foot" if leg.service == WALK else f"line {leg.service}"
        yield f"  {how:<12} {' > '.join(leg.stops)} ({leg.minutes})"


@command
def do_close(net: Network, argument: str) -> Iterator[str]:
    net.closed.add(net.station(argument))
    yield f"closed {argument}"


@command
def do_reopen(net: Network, argument: str) -> Iterator[str]:
    if argument not in net.closed:
        raise NetworkError(f"{argument} is not closed")
    net.closed.remove(argument)
    yield f"reopened {argument}"


@command
def do_reach(net: Network, argument: str) -> Iterator[str]:
    match argument.split():
        case [start, limit] if limit.isdigit():
            times = net.times_from(net.station(start))
        case _:
            raise NetworkError("expected: reach STATION MINUTES")
    near = sorted((t, s) for s, t in times.items() if s != start and t <= int(limit))
    listing = ", ".join(f"{s} {t}" for t, s in near) or "nothing"
    yield f"within {limit} of {start}: {listing}"


@command
def do_hubs(net: Network, argument: str) -> Iterator[str]:
    served = Counter({
        s: len({link.service for link in net.links[s] if link.service != WALK})
        for s in net.open_stations()
    })
    ranked = sorted(served, key=lambda s: (-served[s], -len(net.neighbours(s)), s))
    for station in ranked[: int(argument) if argument.isdigit() else 3]:
        yield (f"hub {station}: {served[station]} line(s), "
               f"{len(net.neighbours(station))} neighbours")


@command
def do_critical(net: Network, argument: str) -> Iterator[str]:
    points, bridges = net.cut_points()
    yield f"critical stations: {', '.join(points) or 'none'}"
    yield f"critical links: {', '.join(f'{a}-{b}' for a, b in bridges) or 'none'}"


@command
def do_islands(net: Network, argument: str) -> Iterator[str]:
    groups = net.components()
    yield f"{len(groups)} connected part(s)"
    for group in groups:
        yield f"  [{len(group)}] {' '.join(group)}"


@command
def do_mst(net: Network, argument: str) -> Iterator[str]:
    total, chosen = net.spanning_forest()
    yield f"minimum track set: {len(chosen)} links, {total} min"
    for minutes, a, b in chosen:
        yield f"  {a}-{b} {minutes}"


@command
def do_eccentric(net: Network, argument: str) -> Iterator[str]:
    """Longest fastest journey from each station of the largest part."""
    groups = net.components()
    if not groups or len(groups[0]) < 2:
        raise NetworkError("network too small")
    worst = {}
    for station in groups[0]:
        times = net.times_from(station)
        worst[station] = max(times.values())
    centre = min(worst, key=lambda s: (worst[s], s))
    edge = max(worst, key=lambda s: (worst[s], s))
    yield f"centre {centre} (radius {worst[centre]}), diameter {worst[edge]} from {edge}"


@command
def do_tour(net: Network, argument: str) -> Iterator[str]:
    start, *rest = argument.split() or [""]
    if not 1 <= len(rest) <= 6 or len({start, *rest}) != len(rest) + 1:
        raise NetworkError("tour needs a start and 1 to 6 other distinct stations")
    table = {s: net.times_from(net.station(s)) for s in (start, *rest)}

    def total(order: tuple[str, ...]) -> int:
        return sum(table[a].get(b, 10**9) for a, b in pairwise((start, *order, start)))

    order = min(permutations(sorted(rest)), key=total)
    if total(order) >= 10**9:
        yield "tour impossible"
    else:
        yield f"tour {' > '.join((start, *order, start))}: {total(order)} min"


def main() -> None:
    network = Network()
    for number, raw in enumerate(sys.stdin, start=1):
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        verb, _, argument = text.partition(" ")
        try:
            handler = COMMANDS.get(verb)
            if handler is None:
                raise NetworkError(f"unknown command '{verb}'")
            for output in handler(network, argument.strip()):
                print(output)
        except NetworkError as problem:
            print(f"error on line {number}: {problem}")


if __name__ == "__main__":
    main()
