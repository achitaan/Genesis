"""Dive planner: gas use, no-stop limits and surface intervals.

A deliberately simplified model for illustration, not for real diving.
Input is one directive per line.
"""

import math
import sys
from dataclasses import dataclass

ASCENT_RATE = 9  # metres per minute
SAFETY_STOP = (5, 3)  # depth, minutes
MAX_PPO2 = 1.4
RESERVE_BAR = 50
# No-stop limits in minutes, by equivalent air depth.
NO_STOP = [(12, 147), (15, 72), (18, 56), (21, 37), (25, 29),
           (30, 20), (35, 14), (40, 9)]
# Surface minutes needed to drop one pressure group.
MINUTES_PER_GROUP = 30
GROUPS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"


class PlanError(Exception):
    pass


@dataclass(frozen=True)
class Gas:
    name: str
    oxygen: float  # fraction

    @property
    def max_depth(self):
        return (MAX_PPO2 / self.oxygen - 1) * 10

    def equivalent_air_depth(self, depth):
        return max(0.0, (depth + 10) * (1 - self.oxygen) / 0.79 - 10)


@dataclass
class Cylinder:
    litres: float
    bar: float

    @property
    def free_gas(self):
        return self.litres * self.bar

    def breathe(self, litres):
        self.bar -= litres / self.litres


@dataclass
class Segment:
    label: str
    depth: float  # average depth over the segment
    minutes: float

    def consumption(self, sac):
        return sac * self.minutes * (self.depth / 10 + 1)


def no_stop_limit(air_depth):
    for depth, minutes in NO_STOP:
        if air_depth <= depth:
            return minutes
    raise PlanError(f"equivalent depth {air_depth:.0f} m is beyond the tables")


@dataclass
class Diver:
    name: str
    sac: float  # surface air consumption, litres per minute
    certified_depth: int
    load: float = 0.0  # residual nitrogen as a fraction of the limit
    dives: int = 0

    @property
    def group(self):
        if self.load <= 0:
            return "-"
        return GROUPS[min(25, int(self.load * 25))]

    def rest(self, minutes):
        self.load = max(0.0, self.load - minutes / MINUTES_PER_GROUP / 25)


class Dive:
    def __init__(self, depth, bottom_time, gas):
        if not 3 <= depth <= 60:
            raise PlanError("depth must be 3..60 m")
        if not 1 <= bottom_time <= 200:
            raise PlanError("bottom time must be 1..200 min")
        self.depth = depth
        self.bottom_time = bottom_time
        self.gas = gas

    def segments(self):
        ascent_to = SAFETY_STOP[0] if self.depth > 10 else 0
        parts = [Segment("bottom", self.depth, self.bottom_time)]
        parts.append(Segment("ascent", (self.depth + ascent_to) / 2,
                             (self.depth - ascent_to) / ASCENT_RATE))
        if ascent_to:
            parts.append(Segment("stop", *SAFETY_STOP))
            parts.append(Segment("surfacing", SAFETY_STOP[0] / 2,
                                 SAFETY_STOP[0] / ASCENT_RATE))
        return parts

    @property
    def runtime(self):
        return sum(s.minutes for s in self.segments())


class Plan:
    """The outcome of checking one dive for one diver."""

    def __init__(self, diver, cylinder, dive):
        self.diver = diver
        self.cylinder = cylinder
        self.dive = dive
        self.problems = []
        air_depth = dive.gas.equivalent_air_depth(dive.depth)
        self.limit = no_stop_limit(air_depth)
        self.load = diver.load + dive.bottom_time / self.limit
        self.gas_needed = sum(s.consumption(diver.sac) for s in dive.segments())
        self._check()

    def _check(self):
        dive, diver = self.dive, self.diver
        if dive.depth > diver.certified_depth:
            self.problems.append(
                f"{diver.name} is certified to {diver.certified_depth} m")
        if dive.depth > dive.gas.max_depth:
            self.problems.append(
                f"{dive.gas.name} is limited to {dive.gas.max_depth:.1f} m")
        if self.load > 1:
            allowed = math.floor((1 - diver.load) * self.limit)
            self.problems.append(f"exceeds no-stop time, at most {allowed} min")
        usable = self.cylinder.free_gas - RESERVE_BAR * self.cylinder.litres
        if self.gas_needed > usable:
            self.problems.append(
                f"needs {self.gas_needed:.0f} L, only {max(0, usable):.0f} L usable")

    def commit(self):
        self.cylinder.breathe(self.gas_needed)
        self.diver.load = self.load
        self.diver.dives += 1


class Logbook:
    def __init__(self):
        self.divers = {}
        self.gases = {"air": Gas("air", 0.21)}
        self.cylinders = {}
        self.history = []
        self.clock = 0.0

    def fetch(self, table, key, noun):
        try:
            return table[key]
        except KeyError:
            raise PlanError(f"unknown {noun} '{key}'") from None

    def diver(self, name, sac, depth):
        if name in self.divers:
            raise PlanError(f"{name} is already listed")
        sac = read_number(sac)
        if not 8 <= sac <= 40:
            raise PlanError("air consumption should be 8..40 L/min")
        self.divers[name] = Diver(name, sac, int(read_number(depth)))

    def gas(self, name, percent):
        value = read_number(percent)
        if not 21 <= value <= 40:
            raise PlanError("oxygen must be 21..40 percent")
        self.gases[name] = Gas(name, value / 100)
        print(f"{name}: maximum depth {self.gases[name].max_depth:.1f} m")

    def cylinder(self, name, litres, bar):
        litres, bar = read_number(litres), read_number(bar)
        if litres <= 0 or not 0 < bar <= 300:
            raise PlanError("implausible cylinder")
        self.cylinders[name] = Cylinder(litres, bar)

    def plan(self, diver, cylinder, gas, depth, minutes):
        return Plan(
            self.fetch(self.divers, diver, "diver"),
            self.fetch(self.cylinders, cylinder, "cylinder"),
            Dive(read_number(depth), read_number(minutes),
                 self.fetch(self.gases, gas, "gas")))

    def check(self, *args):
        plan = self.plan(*args)
        print(f"check {plan.diver.name}: limit {plan.limit} min, gas "
              f"{plan.gas_needed:.0f} L, run {plan.dive.runtime:.1f} min")
        for problem in plan.problems:
            print(f"  problem: {problem}")

    def dive(self, *args):
        plan = self.plan(*args)
        if plan.problems:
            print(f"dive refused for {plan.diver.name}: {'; '.join(plan.problems)}")
            return
        plan.commit()
        self.clock += plan.dive.runtime
        self.history.append(plan)
        print(f"{plan.diver.name} dived {plan.dive.depth:g} m for "
              f"{plan.dive.bottom_time:g} min on {plan.dive.gas.name}; group "
              f"{plan.diver.group}, {plan.cylinder.bar:.0f} bar left")

    def surface(self, minutes):
        minutes = read_number(minutes)
        if minutes < 0:
            raise PlanError("time cannot run backwards")
        self.clock += minutes
        for diver in self.divers.values():
            diver.rest(minutes)
        groups = ", ".join(f"{d.name}={d.group}" for d in self.divers.values())
        print(f"surface {minutes:g} min: {groups or 'nobody listed'}")

    def fill(self, name, bar):
        cylinder = self.fetch(self.cylinders, name, "cylinder")
        target = read_number(bar)
        if not cylinder.bar < target <= 300:
            raise PlanError(f"can only fill from {cylinder.bar:.0f} up to 300 bar")
        cylinder.bar = target

    def report(self):
        print("--- log ---")
        for number, plan in enumerate(self.history, 1):
            print(f"{number}. {plan.diver.name:<6}{plan.dive.depth:>4g} m "
                  f"{plan.dive.bottom_time:>4g} min  {plan.dive.gas.name}")
        for diver in self.divers.values():
            deepest = max((p.dive.depth for p in self.history if p.diver is diver),
                          default=0)
            print(f"{diver.name}: {diver.dives} dive(s), deepest {deepest:g} m, "
                  f"group {diver.group}")
        print(f"elapsed {self.clock:.0f} min")


def read_number(text):
    try:
        value = float(text)
    except ValueError:
        raise PlanError(f"'{text}' is not a number") from None
    if not math.isfinite(value):
        raise PlanError(f"'{text}' is not finite")
    return value


def main():
    book = Logbook()
    directives = {
        "diver": book.diver, "gas": book.gas, "cylinder": book.cylinder,
        "check": book.check, "dive": book.dive, "surface": book.surface,
        "fill": book.fill,
    }
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#")[0].split()
        if not words:
            continue
        action = directives.get(words[0])
        try:
            if action is None:
                raise PlanError(f"unknown directive '{words[0]}'")
            try:
                action(*words[1:])
            except TypeError:
                raise PlanError(f"wrong arguments for {words[0]}") from None
        except PlanError as error:
            print(f"line {number}: {error}")
    book.report()


if __name__ == "__main__":
    main()
