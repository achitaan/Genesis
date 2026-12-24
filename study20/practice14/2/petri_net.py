"""Petri net workbench: build a place/transition net, play it and analyse it.

Input is one command per line; '#' starts a comment.

    place NAME [TOKENS] [cap N]     add a place
    trans NAME [prio N]             add a transition
    arc FROM -> TO [WEIGHT]         connect a place and a transition
    inhibit PLACE -o TRANS [N]      TRANS is blocked while PLACE holds >= N tokens
    marking | enabled | reset       inspect or restore the current marking
    fire TRANS [TRANS ...]          fire a sequence, stopping at the first failure
    run STEPS                       fire automatically (priority, then fairness)
    explore [LIMIT]                 build the reachability graph and report on it
    path PLACE=N [PLACE=N ...]      shortest firing sequence that covers a marking
    invariants                      semi-positive place and transition invariants
"""

import sys
from collections import deque
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from math import gcd

DEFAULT_STATE_LIMIT = 500

Marking = tuple[int, ...]


class NetError(Exception):
    """A command that cannot be carried out; the message is shown to the user."""


@dataclass(frozen=True)
class Place:
    name: str
    index: int
    initial: int
    capacity: int | None


@dataclass
class Transition:
    name: str
    index: int
    priority: int = 0
    inputs: dict[int, int] = field(default_factory=dict)
    outputs: dict[int, int] = field(default_factory=dict)
    inhibitors: dict[int, int] = field(default_factory=dict)

    def effect(self, place: int) -> int:
        """Net change in the token count of a place when this fires."""
        return self.outputs.get(place, 0) - self.inputs.get(place, 0)


class PetriNet:
    """The static structure of a net together with its firing rule."""

    def __init__(self) -> None:
        self.places: dict[str, Place] = {}
        self.transitions: dict[str, Transition] = {}

    def add_place(self, name: str, tokens: int, capacity: int | None) -> None:
        self._require_unused(name)
        if capacity is not None and tokens > capacity:
            raise NetError(f"place {name} starts with {tokens} tokens but holds only {capacity}")
        self.places[name] = Place(name, len(self.places), tokens, capacity)

    def add_transition(self, name: str, priority: int) -> None:
        self._require_unused(name)
        self.transitions[name] = Transition(name, len(self.transitions), priority)

    def add_arc(self, source: str, target: str, weight: int) -> None:
        if source in self.places and target in self.transitions:
            arcs, place = self.transitions[target].inputs, self.places[source]
        elif source in self.transitions and target in self.places:
            arcs, place = self.transitions[source].outputs, self.places[target]
        else:
            for name in (source, target):
                if name not in self.places and name not in self.transitions:
                    raise NetError(f"unknown node {name}")
            raise NetError(f"arc {source} -> {target} must join a place and a transition")
        arcs[place.index] = arcs.get(place.index, 0) + weight

    def add_inhibitor(self, place: str, transition: str, threshold: int) -> None:
        self.transition(transition).inhibitors[self.place(place).index] = threshold

    def place(self, name: str) -> Place:
        try:
            return self.places[name]
        except KeyError:
            raise NetError(f"unknown place {name}") from None

    def transition(self, name: str) -> Transition:
        try:
            return self.transitions[name]
        except KeyError:
            raise NetError(f"unknown transition {name}") from None

    def initial_marking(self) -> Marking:
        return tuple(place.initial for place in self.places.values())

    def obstacle(self, marking: Marking, transition: Transition) -> str | None:
        """Explain why a transition cannot fire, or return None when it can."""
        for place in self.places.values():
            held = marking[place.index]
            needed = transition.inputs.get(place.index, 0)
            if held < needed:
                return f"{place.name} has {held} of {needed} tokens"
            threshold = transition.inhibitors.get(place.index)
            if threshold is not None and held >= threshold:
                return f"inhibited by {place.name}"
            after = held + transition.effect(place.index)
            if place.capacity is not None and after > place.capacity:
                return f"{place.name} would exceed its capacity of {place.capacity}"
        return None

    def enabled(self, marking: Marking) -> list[Transition]:
        """Fireable transitions, restricted to the highest enabled priority."""
        ready = [t for t in self.transitions.values() if self.obstacle(marking, t) is None]
        top = max((t.priority for t in ready), default=0)
        return [t for t in ready if t.priority == top]

    def successor(self, marking: Marking, transition: Transition) -> Marking:
        return tuple(held + transition.effect(i) for i, held in enumerate(marking))

    def describe(self, marking: Marking) -> str:
        parts = [
            f"{place.name}={marking[place.index]}"
            for place in self.places.values()
            if marking[place.index]
        ]
        return " ".join(parts) or "(empty)"

    def incidence(self) -> list[list[int]]:
        """One row per place, one column per transition."""
        return [
            [t.effect(place.index) for t in self.transitions.values()]
            for place in self.places.values()
        ]

    def _require_unused(self, name: str) -> None:
        if name in self.places or name in self.transitions:
            raise NetError(f"name {name} is already used")


class ReachabilityGraph:
    """Breadth-first exploration of the markings reachable from a start marking."""

    def __init__(self, net: PetriNet, start: Marking, limit: int) -> None:
        self.net = net
        self.start = start
        self.edges: dict[Marking, list[tuple[Transition, Marking]]] = {}
        self.parent: dict[Marking, tuple[Marking, Transition] | None] = {start: None}
        self.complete = True
        self._explore(limit)

    def _explore(self, limit: int) -> None:
        queue = deque([self.start])
        while queue:
            marking = queue.popleft()
            self.edges[marking] = []
            for transition in self.net.enabled(marking):
                following = self.net.successor(marking, transition)
                if following not in self.parent:
                    if len(self.parent) >= limit:
                        self.complete = False
                        continue
                    self.parent[following] = (marking, transition)
                    queue.append(following)
                self.edges[marking].append((transition, following))

    def firing_sequence(self, target: Marking) -> list[str]:
        names = []
        step = self.parent[target]
        while step is not None:
            previous, transition = step
            names.append(transition.name)
            step = self.parent[previous]
        return names[::-1]

    def deadlocks(self) -> list[Marking]:
        return [m for m in self.edges if not self.net.enabled(m)]

    def bound(self, place: Place) -> int:
        return max(marking[place.index] for marking in self.edges)

    def fired(self) -> set[str]:
        return {t.name for edges in self.edges.values() for t, _ in edges}

    def is_reversible(self) -> bool:
        """True when the start marking can be reached again from every marking."""
        backwards: dict[Marking, list[Marking]] = {marking: [] for marking in self.edges}
        for source, edges in self.edges.items():
            for _, target in edges:
                backwards[target].append(source)
        seen = {self.start}
        stack = [self.start]
        while stack:
            for source in backwards[stack.pop()]:
                if source not in seen:
                    seen.add(source)
                    stack.append(source)
        return len(seen) == len(self.edges)

    def find_cover(self, wanted: dict[int, int]) -> Marking | None:
        for marking in self.edges:  # insertion order is breadth-first order
            if all(marking[index] >= count for index, count in wanted.items()):
                return marking
        return None


def semi_positive_invariants(matrix: list[list[int]]) -> list[list[int]]:
    """Minimal non-negative integer vectors y with y * matrix = 0 (Farkas)."""
    size = len(matrix)
    rows = [
        (list(row), [int(i == j) for j in range(size)]) for i, row in enumerate(matrix)
    ]
    for column in range(len(matrix[0]) if matrix else 0):
        kept = [row for row in rows if row[0][column] == 0]
        positive = [row for row in rows if row[0][column] > 0]
        negative = [row for row in rows if row[0][column] < 0]
        for up in positive:
            for down in negative:
                a, b = -down[0][column], up[0][column]
                kept.append(_combine(up, down, a, b))
        rows = _minimal_support(kept)
    return sorted((solution for _, solution in rows), reverse=True)


def _combine(up, down, a: int, b: int) -> tuple[list[int], list[int]]:
    residue = [a * x + b * y for x, y in zip(up[0], down[0])]
    solution = [a * x + b * y for x, y in zip(up[1], down[1])]
    divisor = gcd(*residue, *solution)
    return [x // divisor for x in residue], [x // divisor for x in solution]


def _minimal_support(rows):
    """Drop every row whose support contains the support of another row."""
    supports = [{i for i, x in enumerate(solution) if x} for _, solution in rows]
    return [
        row
        for i, row in enumerate(rows)
        if not any(
            other < supports[i] or (other == supports[i] and j < i)
            for j, other in enumerate(supports)
        )
    ]


def weighted_sum(vector: list[int], names: list[str]) -> str:
    return " + ".join(
        name if count == 1 else f"{count}*{name}" for count, name in zip(vector, names) if count
    )


def parse_count(text: str, what: str, minimum: int = 0) -> int:
    if not text.isdecimal() or int(text) < minimum:
        raise NetError(f"{what} must be a whole number of at least {minimum}, not '{text}'")
    return int(text)


class Workbench:
    """Interprets commands against one net and its current marking."""

    def __init__(self) -> None:
        self.net = PetriNet()
        self.marking: Marking = ()
        self.last_fired: dict[str, int] = {}
        self.clock = 0
        self.commands: dict[str, Callable[[list[str]], Iterator[str]]] = {
            "place": self.do_place,
            "trans": self.do_trans,
            "arc": self.do_arc,
            "inhibit": self.do_inhibit,
            "marking": self.do_marking,
            "enabled": self.do_enabled,
            "reset": self.do_reset,
            "fire": self.do_fire,
            "run": self.do_run,
            "explore": self.do_explore,
            "path": self.do_path,
            "invariants": self.do_invariants,
        }

    def execute(self, line: str) -> Iterator[str]:
        name, *args = line.split()
        command = self.commands.get(name)
        if command is None:
            raise NetError(f"unknown command {name}")
        yield from command(args)

    def do_place(self, args: list[str]) -> Iterator[str]:
        match args:
            case [name]:
                tokens, capacity = "0", None
            case [name, tokens]:
                capacity = None
            case [name, "cap", capacity]:
                tokens = "0"
            case [name, tokens, "cap", capacity]:
                pass
            case _:
                raise NetError("usage: place NAME [TOKENS] [cap N]")
        count = parse_count(tokens, "token count")
        limit = None if capacity is None else parse_count(capacity, "capacity", 1)
        self.net.add_place(name, count, limit)
        self.marking += (count,)
        yield from ()

    def do_trans(self, args: list[str]) -> Iterator[str]:
        match args:
            case [name]:
                self.net.add_transition(name, 0)
            case [name, "prio", priority]:
                self.net.add_transition(name, parse_count(priority, "priority"))
            case _:
                raise NetError("usage: trans NAME [prio N]")
        yield from ()

    def do_arc(self, args: list[str]) -> Iterator[str]:
        match args:
            case [source, "->", target, *rest] if len(rest) <= 1:
                weight = parse_count(rest[0], "weight", 1) if rest else 1
                self.net.add_arc(source, target, weight)
            case _:
                raise NetError("usage: arc FROM -> TO [WEIGHT]")
        yield from ()

    def do_inhibit(self, args: list[str]) -> Iterator[str]:
        match args:
            case [place, "-o", transition, *rest] if len(rest) <= 1:
                threshold = parse_count(rest[0], "threshold", 1) if rest else 1
                self.net.add_inhibitor(place, transition, threshold)
            case _:
                raise NetError("usage: inhibit PLACE -o TRANS [N]")
        yield from ()

    def do_marking(self, args: list[str]) -> Iterator[str]:
        yield f"marking: {self.net.describe(self.marking)}"

    def do_enabled(self, args: list[str]) -> Iterator[str]:
        ready = {t.name for t in self.net.enabled(self.marking)}
        for transition in self.net.transitions.values():
            reason = self.net.obstacle(self.marking, transition)
            if transition.name in ready:
                yield f"  {transition.name}: enabled"
            else:
                yield f"  {transition.name}: {reason or 'waits for a higher priority'}"

    def do_reset(self, args: list[str]) -> Iterator[str]:
        self.marking = self.net.initial_marking()
        self.last_fired.clear()
        yield f"reset: {self.net.describe(self.marking)}"

    def do_fire(self, args: list[str]) -> Iterator[str]:
        if not args:
            raise NetError("usage: fire TRANS [TRANS ...]")
        for transition in [self.net.transition(name) for name in args]:
            reason = self.net.obstacle(self.marking, transition)
            if reason is None and transition not in self.net.enabled(self.marking):
                reason = "a higher priority transition is enabled"
            if reason is not None:
                raise NetError(f"cannot fire {transition.name}: {reason}")
            yield self._fire(transition)

    def do_run(self, args: list[str]) -> Iterator[str]:
        if len(args) != 1:
            raise NetError("usage: run STEPS")
        steps = parse_count(args[0], "step count", 1)
        for done in range(steps):
            ready = self.net.enabled(self.marking)
            if not ready:
                yield f"deadlock after {done} steps"
                return
            # Fairness: the transition that has waited longest goes first.
            yield self._fire(min(ready, key=lambda t: self.last_fired.get(t.name, 0)))

    def do_explore(self, args: list[str]) -> Iterator[str]:
        limit = parse_count(args[0], "limit", 1) if args else DEFAULT_STATE_LIMIT
        graph = ReachabilityGraph(self.net, self.marking, limit)
        edge_count = sum(len(edges) for edges in graph.edges.values())
        note = "" if graph.complete else f" (stopped at the limit of {limit})"
        yield f"states: {len(graph.edges)}, edges: {edge_count}{note}"
        relation = "" if graph.complete else ">="
        bounds = [f"{p.name}{relation or '<='}{graph.bound(p)}" for p in self.net.places.values()]
        yield f"  bounds: {' '.join(bounds)}"
        for marking in graph.deadlocks():
            route = " ".join(graph.firing_sequence(marking)) or "(already there)"
            yield f"  deadlock: {self.net.describe(marking)} via {route}"
        if graph.complete:
            dead = [name for name in self.net.transitions if name not in graph.fired()]
            yield f"  never fire: {' '.join(dead) or 'none'}"
            yield f"  reversible: {'yes' if graph.is_reversible() else 'no'}"

    def do_path(self, args: list[str]) -> Iterator[str]:
        if not args:
            raise NetError("usage: path PLACE=N [PLACE=N ...]")
        wanted = {}
        for arg in args:
            name, _, count = arg.partition("=")
            wanted[self.net.place(name).index] = parse_count(count, "token count")
        graph = ReachabilityGraph(self.net, self.marking, DEFAULT_STATE_LIMIT)
        found = graph.find_cover(wanted)
        if found is None:
            certainty = "unreachable" if graph.complete else "not found within the state limit"
            yield f"path: {certainty}"
        else:
            route = graph.firing_sequence(found)
            yield f"path: {' '.join(route) or '(already there)'} => {self.net.describe(found)}"

    def do_invariants(self, args: list[str]) -> Iterator[str]:
        matrix = self.net.incidence()
        places = semi_positive_invariants(matrix)
        yield f"place invariants: {len(places)}"
        for vector in places:
            total = sum(c * held for c, held in zip(vector, self.marking))
            yield f"  {weighted_sum(vector, list(self.net.places))} = {total}"
        cycles = semi_positive_invariants([list(column) for column in zip(*matrix)])
        yield f"transition invariants: {len(cycles)}"
        for vector in cycles:
            yield f"  {weighted_sum(vector, list(self.net.transitions))}"

    def _fire(self, transition: Transition) -> str:
        self.marking = self.net.successor(self.marking, transition)
        self.clock += 1
        self.last_fired[transition.name] = self.clock
        return f"  {transition.name} -> {self.net.describe(self.marking)}"


def main() -> None:
    bench = Workbench()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            for output in bench.execute(line):
                print(output)
        except NetError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
