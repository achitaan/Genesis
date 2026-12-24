#!/usr/bin/env python3
"""Tick-based simulation of a bank of lifts with pluggable dispatchers.

    building FLOORS
    lift NAME CAPACITY [start=F] [zone=LO-HI]
    call TICK FROM TO [count]
    run DISPATCHER [limit]
"""
from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from enum import IntEnum
from functools import total_ordering
from itertools import groupby
from statistics import fmean, median
from typing import Generic, NamedTuple, TypeVar

T = TypeVar("T")


class ConfigError(Exception):
    def __init__(self, line: int, detail: str) -> None:
        super().__init__(f"config line {line}: {detail}")
        self.line, self.detail = line, detail


class Stalled(Exception):
    """Raised when the tick limit is reached with riders outstanding."""

    def __init__(self, tick: int, waiting: int, riding: int) -> None:
        super().__init__(
            f"stopped at tick {tick}: {waiting} waiting, {riding} riding")
        self.tick = tick


class Heading(IntEnum):
    DOWN = -1
    IDLE = 0
    UP = 1

    @classmethod
    def towards(cls, here: int, there: int) -> Heading:
        return cls((there > here) - (there < here))

    @property
    def arrow(self) -> str:
        return "v-^"[self + 1]


class Call(NamedTuple):
    tick: int
    origin: int
    dest: int
    ident: int

    @property
    def heading(self) -> Heading:
        return Heading.towards(self.origin, self.dest)


class Trip(NamedTuple):
    call: Call
    boarded: int
    arrived: int
    lift: str

    @property
    def waited(self) -> int:
        return self.boarded - self.call.tick

    @property
    def rode(self) -> int:
        return self.arrived - self.boarded


class Queue(Generic[T]):
    """FIFO that can also remove every item matching a predicate."""

    def __init__(self, items: Iterable[T] = ()) -> None:
        self._items: deque[T] = deque(items)

    def push(self, item: T) -> None:
        self._items.append(item)

    def take(self, predicate: Callable[[T], bool], limit: int) -> list[T]:
        taken: list[T] = []
        kept: deque[T] = deque()
        for item in self._items:
            if len(taken) < limit and predicate(item):
                taken.append(item)
            else:
                kept.append(item)
        self._items = kept
        return taken

    def __iter__(self) -> Iterator[T]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)


@total_ordering
@dataclass(eq=False)
class Lift:
    name: str
    capacity: int
    floor: int
    low: int
    high: int
    heading: Heading = Heading.IDLE
    riders: list[tuple[Call, int]] = field(default_factory=list)
    door: int = 0
    travelled: int = 0
    stops: int = 0

    def __lt__(self, other: Lift) -> bool:
        return self.name < other.name

    def serves(self, call: Call) -> bool:
        return all(self.low <= f <= self.high for f in (call.origin, call.dest))

    @property
    def room(self) -> int:
        return self.capacity - len(self.riders)


class Dispatcher(ABC):
    registry: dict[str, type[Dispatcher]] = {}

    @staticmethod
    def register(name: str):
        def add(cls: type[Dispatcher]) -> type[Dispatcher]:
            Dispatcher.registry[name] = cls
            cls.name = name
            return cls
        return add

    @abstractmethod
    def choose(self, call: Call, lifts: list[Lift],
               load: dict[str, int]) -> Lift:
        """Pick a lift from those able to serve the call."""


@Dispatcher.register("nearest")
class Nearest(Dispatcher):
    def choose(self, call, lifts, load):
        return min(lifts, key=lambda c: (abs(c.floor - call.origin),
                                         load[c.name], c))


@Dispatcher.register("scored")
class Scored(Dispatcher):
    """Penalise distance, queued work and travelling the wrong way."""

    def choose(self, call, lifts, load):
        def cost(lift: Lift) -> tuple[int, Lift]:
            gap = call.origin - lift.floor
            wrong = lift.heading and gap * lift.heading < 0
            return abs(gap) + 3 * load[lift.name] + (8 if wrong else 0), lift

        return min(lifts, key=cost)


class Simulation:
    def __init__(self, lifts: list[Lift], calls: list[Call],
                 dispatcher: Dispatcher) -> None:
        self.lifts = lifts
        self.pending = deque(sorted(calls))
        self.dispatcher = dispatcher
        self.queues: dict[str, Queue[Call]] = {c.name: Queue() for c in lifts}
        self.trips: list[Trip] = []
        self.events: list[tuple[int, str]] = []
        self.refused = 0
        self.tick = 0

    def busy(self) -> bool:
        return bool(self.pending or any(self.queues.values())
                    or any(c.riders for c in self.lifts))

    def assign(self, call: Call) -> None:
        able = [c for c in self.lifts if c.serves(call)]
        if not able:
            self.refused += 1
            self.events.append(
                (self.tick, f"no lift serves {call.origin}->{call.dest}"))
            return
        load = {c.name: len(self.queues[c.name]) + len(c.riders)
                for c in self.lifts}
        chosen = self.dispatcher.choose(call, able, load)
        self.queues[chosen.name].push(call)

    def target(self, lift: Lift) -> int | None:
        """Collective control: finish the current direction first."""
        wanted = {call.dest for call, _ in lift.riders}
        if lift.room:
            wanted |= {call.origin for call in self.queues[lift.name]}
        if not wanted:
            return None
        ahead = [f for f in wanted if (f - lift.floor) * lift.heading > 0]
        return min(ahead or wanted, key=lambda f: (abs(f - lift.floor), f))

    def exchange(self, lift: Lift) -> bool:
        leaving = [r for r in lift.riders if r[0].dest == lift.floor]
        for call, boarded in leaving:
            lift.riders.remove((call, boarded))
            self.trips.append(Trip(call, boarded, self.tick, lift.name))
        queue = self.queues[lift.name]
        here = [c for c in queue if c.origin == lift.floor]
        direction = lift.heading
        if not lift.riders and here:
            if not any(c.heading == direction for c in here):
                direction = here[0].heading
        entering = queue.take(
            lambda c: c.origin == lift.floor
            and (not lift.riders or c.heading == direction), lift.room)
        lift.riders.extend((c, self.tick) for c in entering)
        if entering:
            lift.heading = direction
        return bool(leaving or entering)

    def advance(self, lift: Lift) -> None:
        if lift.door:
            lift.door -= 1
            return
        if self.exchange(lift):
            lift.door = 1
            lift.stops += 1
            return
        if (goal := self.target(lift)) is None:
            lift.heading = Heading.IDLE
            return
        lift.heading = Heading.towards(lift.floor, goal)
        lift.floor += lift.heading
        lift.travelled += abs(lift.heading)

    def run(self, limit: int) -> None:
        while self.busy():
            if self.tick >= limit:
                raise Stalled(self.tick,
                              sum(map(len, self.queues.values())),
                              sum(len(c.riders) for c in self.lifts))
            while self.pending and self.pending[0].tick <= self.tick:
                self.assign(self.pending.popleft())
            for lift in self.lifts:
                self.advance(lift)
            self.tick += 1


@dataclass
class Scenario:
    floors: int = 0
    specs: list[tuple[str, int, int, int, int]] = field(default_factory=list)
    calls: list[Call] = field(default_factory=list)

    def check_floor(self, floor: int) -> int:
        if not 0 <= floor < self.floors:
            raise ValueError(f"floor {floor} outside 0..{self.floors - 1}")
        return floor

    def add_lift(self, name: str, capacity: str, *options: str) -> None:
        if any(spec[0] == name for spec in self.specs):
            raise ValueError(f"lift {name} defined twice")
        opts = dict(o.split("=", 1) for o in options)
        low, high = map(int, opts.pop("zone", f"0-{self.floors - 1}").split("-"))
        start = self.check_floor(int(opts.pop("start", low)))
        if opts:
            raise ValueError(f"unknown option {min(opts)}")
        if int(capacity) < 1 or not low <= start <= high:
            raise ValueError("bad capacity or start outside zone")
        self.specs.append((name, int(capacity), start, low, high))

    def add_call(self, tick: str, origin: str, dest: str,
                 times: str = "1") -> None:
        a, b = self.check_floor(int(origin)), self.check_floor(int(dest))
        if a == b:
            raise ValueError("call goes nowhere")
        for _ in range(int(times)):
            self.calls.append(Call(int(tick), a, b, len(self.calls) + 1))


def report(sim: Simulation) -> None:
    print(f"\n== {sim.dispatcher.name} ==")
    for tick, text in sim.events:
        print(f"  t={tick:03d} {text}")
    print(f"  delivered {len(sim.trips)}, refused {sim.refused}, "
          f"finished at tick {sim.tick}")
    if not sim.trips:
        return
    waits = [t.waited for t in sim.trips]
    print(f"  wait mean {fmean(waits):.2f} median {median(waits):g} "
          f"max {max(waits)}")
    print(f"  ride mean {fmean(t.rode for t in sim.trips):.2f}")
    for lift in sim.lifts:
        mine = [t.call.ident for t in sim.trips if t.lift == lift.name]
        print(f"  {lift.name}{lift.heading.arrow} at {lift.floor:>2}: "
              f"{len(mine):>2} riders, {lift.travelled:>3} floors, "
              f"{lift.stops:>2} stops")
    for waited, group in groupby(sorted(waits), key=lambda w: w // 10):
        print(f"  wait {waited * 10:>3}+ {'*' * len(list(group))}")


def simulate(scene: Scenario, name: str, limit: str = "500") -> None:
    if name not in Dispatcher.registry:
        known = ", ".join(Dispatcher.registry)
        raise ValueError(f"unknown dispatcher {name} (try {known})")
    if not scene.specs:
        raise ValueError("no lifts defined")
    lifts = [Lift(n, cap, start, lo, hi)
             for n, cap, start, lo, hi in scene.specs]
    sim = Simulation(lifts, scene.calls, Dispatcher.registry[name]())
    try:
        sim.run(int(limit))
    except Stalled as exc:
        sim.events.append((exc.tick, str(exc)))
    report(sim)


def main() -> None:
    scene = Scenario()
    for number, raw in enumerate(sys.stdin, 1):
        if not (words := raw.split("#")[0].split()):
            continue
        try:
            match words:
                case ["building", floors]:
                    scene = Scenario(floors=int(floors))
                    print(f"building with {int(floors)} floors")
                case [("lift" | "call" | "run"), *_] \
                        if scene.floors < 2:
                    raise ValueError("declare a building first")
                case ["lift", name, capacity, *options]:
                    scene.add_lift(name, capacity, *options)
                case ["call", *args] if len(args) in (3, 4):
                    scene.add_call(*args)
                case ["run", name, *rest] if len(rest) <= 1:
                    simulate(scene, name, *rest)
                case [verb, *_]:
                    raise ValueError(f"cannot parse {verb!r}")
        except ValueError as exc:
            print(ConfigError(number, str(exc)))


if __name__ == "__main__":
    main()
