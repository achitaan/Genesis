#!/usr/bin/env python3
"""Discrete-time simulation of a bank of lifts.

Input lines::

    building FLOORS
    lift NAME CAPACITY START_FLOOR
    call TIME NAME FROM TO
    outage TIME LIFT DURATION
    policy nearest|roundrobin

Every tick a lift can move one floor or stop to exchange passengers.  All
policies given are simulated on the same traffic and compared.
"""

from __future__ import annotations

import copy
import heapq
import sys
from dataclasses import dataclass, field
from itertools import count
from statistics import fmean
from typing import Iterator

MAX_TICKS = 2000
DOOR_TICKS = 1


@dataclass
class Rider:
    name: str
    called: int
    origin: int
    target: int
    boarded: int | None = None
    arrived: int | None = None

    @property
    def direction(self) -> int:
        return 1 if self.target > self.origin else -1


@dataclass
class Lift:
    name: str
    capacity: int
    floor: int
    heading: int = 0
    doors: int = 0
    broken_until: int = 0
    travelled: int = 0
    assigned: list[Rider] = field(default_factory=list)
    aboard: list[Rider] = field(default_factory=list)

    def stops(self) -> set[int]:
        return ({r.target for r in self.aboard}
                | {r.origin for r in self.assigned})

    def choose_heading(self) -> int:
        """Keep going while there is work ahead, otherwise turn round (LOOK)."""
        stops = self.stops()
        if not stops:
            return 0
        above = any(s > self.floor for s in stops)
        below = any(s < self.floor for s in stops)
        if self.heading >= 0 and above:
            return 1
        if self.heading <= 0 and below:
            return -1
        return 1 if above else -1 if below else 0

    def exchange(self, now: int) -> Iterator[str]:
        leaving = [r for r in self.aboard if r.target == self.floor]
        for rider in leaving:
            rider.arrived = now
            self.aboard.remove(rider)
            yield f"{rider.name} leaves {self.name} at floor {self.floor}"
        for rider in [r for r in self.assigned if r.origin == self.floor]:
            if len(self.aboard) >= self.capacity:
                yield f"{self.name} is full, {rider.name} waits"
                break
            rider.boarded = now
            self.assigned.remove(rider)
            self.aboard.append(rider)
            yield f"{rider.name} boards {self.name} at floor {self.floor}"

    def step(self, now: int) -> Iterator[str]:
        if now < self.broken_until:
            return
        if self.doors:
            self.doors -= 1
            return
        wants_out = any(r.target == self.floor for r in self.aboard)
        wants_in = (len(self.aboard) < self.capacity
                    and any(r.origin == self.floor for r in self.assigned))
        if wants_out or wants_in:
            yield from self.exchange(now)
            self.doors = DOOR_TICKS
            return
        self.heading = self.choose_heading()
        self.floor += self.heading
        self.travelled += abs(self.heading)


class Dispatcher:
    def pick(self, lifts: list[Lift], rider: Rider) -> Lift:
        raise NotImplementedError


class Nearest(Dispatcher):
    """Prefer a short detour, penalising lifts that are moving away."""

    def pick(self, lifts, rider):
        def cost(lift: Lift) -> tuple[int, str]:
            distance = abs(lift.floor - rider.origin)
            away = lift.heading * (rider.origin - lift.floor) < 0
            load = len(lift.aboard) + len(lift.assigned)
            return distance + 8 * away + 2 * load, lift.name

        return min(lifts, key=cost)


class RoundRobin(Dispatcher):
    def __init__(self) -> None:
        self.turns = count()

    def pick(self, lifts, rider):
        return lifts[next(self.turns) % len(lifts)]


POLICIES = {"nearest": Nearest, "roundrobin": RoundRobin}


@dataclass
class Scenario:
    floors: int = 0
    lifts: list[Lift] = field(default_factory=list)
    riders: list[Rider] = field(default_factory=list)
    outages: list[tuple[int, str, int]] = field(default_factory=list)
    policies: list[str] = field(default_factory=list)

    def check_floor(self, text: str) -> int:
        floor = int(text)
        if not 0 <= floor < self.floors:
            raise ValueError(f"floor {floor} does not exist")
        return floor

    def add(self, keyword: str, args: list[str]) -> None:
        match keyword, args:
            case "building", [floors]:
                if int(floors) < 2:
                    raise ValueError("a building needs at least 2 floors")
                self.floors = int(floors)
            case "lift", [name, capacity, start]:
                if any(lift.name == name for lift in self.lifts):
                    raise ValueError(f"lift {name} defined twice")
                if int(capacity) < 1:
                    raise ValueError("capacity must be at least 1")
                self.lifts.append(Lift(name, int(capacity), self.check_floor(start)))
            case "call", [time, name, origin, target]:
                rider = Rider(name, int(time), self.check_floor(origin),
                              self.check_floor(target))
                if rider.called < 0 or rider.origin == rider.target:
                    raise ValueError(f"call by {name} goes nowhere or is too early")
                self.riders.append(rider)
            case "outage", [time, name, duration]:
                if all(lift.name != name for lift in self.lifts):
                    raise ValueError(f"no lift called {name}")
                self.outages.append((int(time), name, int(duration)))
            case "policy", [name]:
                if name not in POLICIES:
                    raise ValueError(f"unknown policy {name!r}")
                self.policies.append(name)
            case _:
                raise ValueError(f"cannot understand {keyword!r} with {len(args)} values")


def simulate(scenario: Scenario, policy: str, verbose: bool) -> Iterator[str]:
    lifts = copy.deepcopy(scenario.lifts)
    riders = copy.deepcopy(scenario.riders)
    dispatcher = POLICIES[policy]()
    order = count()
    # (time, priority, sequence, kind, payload): outages take effect first.
    events = [(t, 0, next(order), "outage", (name, d))
              for t, name, d in scenario.outages]
    events += [(r.called, 1, next(order), "call", r) for r in riders]
    heapq.heapify(events)

    for now in range(MAX_TICKS):
        messages = []
        while events and events[0][0] <= now:
            _, _, _, kind, payload = heapq.heappop(events)
            if kind == "outage":
                name, duration = payload
                lift = next(l for l in lifts if l.name == name)
                lift.broken_until = now + duration
                messages.append(f"{name} out of service for {duration}")
                # Waiting riders are handed back; those aboard stay inside.
                stranded, lift.assigned = lift.assigned, []
                for rider in stranded:
                    heapq.heappush(events, (now, 1, next(order), "call", rider))
                continue
            working = [l for l in lifts if now >= l.broken_until]
            if not working:
                wake = min(l.broken_until for l in lifts)
                heapq.heappush(events, (wake, 1, next(order), "call", payload))
                messages.append(f"no lift for {payload.name}, retry at {wake}")
                continue
            chosen = dispatcher.pick(working, payload)
            chosen.assigned.append(payload)
            arrow = "up" if payload.direction > 0 else "down"
            messages.append(f"{payload.name} calls {arrow} from "
                            f"{payload.origin}: {chosen.name}")
        for lift in lifts:
            messages.extend(lift.step(now))
        if verbose:
            for message in messages:
                yield f"t={now:<4}{message}"
        if not events and not any(l.aboard or l.assigned for l in lifts):
            break
    yield from summary(lifts, riders, now)


def summary(lifts: list[Lift], riders: list[Rider], end: int) -> Iterator[str]:
    done = [r for r in riders if r.arrived is not None]
    yield f"finished at t={end}: {len(done)}/{len(riders)} delivered"
    if done:
        waits = [r.boarded - r.called for r in done]
        journeys = [r.arrived - r.called for r in done]
        worst = max(done, key=lambda r: r.arrived - r.called)
        yield f"wait    mean {fmean(waits):.1f}  max {max(waits)}"
        yield f"journey mean {fmean(journeys):.1f}  max {max(journeys)} ({worst.name})"
    for lift in lifts:
        yield f"{lift.name}: travelled {lift.travelled}, now at floor {lift.floor}"


def main() -> None:
    scenario = Scenario()
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        try:
            scenario.add(words[0], words[1:])
        except ValueError as error:
            print(f"line {number} ignored: {error}")
    if not scenario.lifts:
        print("nothing to simulate: no lifts defined")
        return
    for index, policy in enumerate(scenario.policies or ["nearest"]):
        print(f"=== policy: {policy} ===")
        for line in simulate(scenario, policy, verbose=index == 0):
            print(line)


if __name__ == "__main__":
    main()
