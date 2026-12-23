#!/usr/bin/env python3
"""harbor: simulate a tidal harbor hour by hour and print reports.

Pipeline: parse the directives into a Scenario, simulate it, render reports.
"""
import bisect
import re
import sys
from dataclasses import dataclass, field

FIELD_COUNTS = {"limit": 1, "cranes": 3, "tide": 2,
                "berth": 3, "ship": 6, "report": 1}
REQUIRED_DIRECTIVES = ("limit", "cranes", "berth", "ship", "report")
# Positions (after the directive word) of numeric and must-be-positive fields.
NUMBER_FIELDS = {"limit": (0,), "cranes": (0, 1, 2), "tide": (0, 1),
                 "berth": (1, 2), "ship": (1, 2, 3, 4, 5)}
POSITIVE_FIELDS = {"limit": (0,), "cranes": (0, 1, 2),
                   "berth": (1,), "ship": (1, 3)}
SIGNED_FIELDS = {("tide", 1)}
REPORT_KINDS = ("log", "ships", "berths", "summary")


# ---------------------------------------------------------------- model

@dataclass
class Berth:
    name: str
    length: int
    depth: int
    index: int = 0
    ship: "Ship" = None
    dockings: int = 0
    occupied_hours: int = 0


@dataclass
class Ship:
    name: str
    length: int
    draft: int
    cargo: int
    arrive: int
    priority: int
    index: int = 0
    docked_at: int = None
    departed_at: int = None
    cranes: int = 0
    aground_hours: int = 0

    @property
    def queue_key(self):
        return (-self.priority, self.arrive, self.index)


@dataclass
class Scenario:
    limit: int = None
    cranes: tuple = None  # (count, rate, max per ship)
    tides: list = field(default_factory=list)  # (hour, level), increasing
    berths: list = field(default_factory=list)
    ships: list = field(default_factory=list)
    reports: list = field(default_factory=list)


@dataclass
class Result:
    hours: int
    events: list
    cranes_used: int


# ---------------------------------------------------------------- parsing

class LineError(Exception):
    pass


def check_fields(kind, args):
    """Validate everything about a line that does not depend on other lines."""
    if kind not in FIELD_COUNTS:
        raise LineError(f"unknown directive {kind}")
    if len(args) != FIELD_COUNTS[kind]:
        raise LineError(f"expected {FIELD_COUNTS[kind]} fields")
    for position in NUMBER_FIELDS.get(kind, ()):
        pattern = "-?[0-9]+" if (kind, position) in SIGNED_FIELDS else "[0-9]+"
        if not re.fullmatch(pattern, args[position]):
            raise LineError(f"bad number {args[position]}")
    for position in POSITIVE_FIELDS.get(kind, ()):
        if int(args[position]) == 0:
            raise LineError(f"must be positive {args[position]}")
    if kind == "report" and args[0] not in REPORT_KINDS:
        raise LineError(f"unknown report {args[0]}")


def add_named(items, item):
    if any(other.name == item.name for other in items):
        raise LineError(f"duplicate name {item.name}")
    item.index = len(items)
    items.append(item)


def add_directive(scenario, kind, args):
    if kind == "limit":
        if scenario.limit is not None:
            raise LineError("repeated limit")
        scenario.limit = int(args[0])
    elif kind == "cranes":
        if scenario.cranes is not None:
            raise LineError("repeated cranes")
        scenario.cranes = tuple(map(int, args))
    elif kind == "tide":
        hour, level = map(int, args)
        if scenario.tides and hour <= scenario.tides[-1][0]:
            raise LineError("tide hours must increase")
        scenario.tides.append((hour, level))
    elif kind == "berth":
        add_named(scenario.berths, Berth(args[0], *map(int, args[1:])))
    elif kind == "ship":
        add_named(scenario.ships, Ship(args[0], *map(int, args[1:])))
    else:
        scenario.reports.append(args[0])


def parse(text):
    """Return (scenario, error messages)."""
    scenario, errors, seen = Scenario(), [], set()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        kind, args = words[0], words[1:]
        seen.add(kind)
        try:
            check_fields(kind, args)
            add_directive(scenario, kind, args)
        except LineError as error:
            errors.append(f"line {number}: {error}")
    errors += [f"missing {kind}"
               for kind in REQUIRED_DIRECTIVES if kind not in seen]
    return scenario, errors


# ---------------------------------------------------------------- simulation

class Simulation:
    def __init__(self, scenario):
        self.scenario = scenario
        self.tide_hours = [hour for hour, _ in scenario.tides]
        self.cargo = {ship.index: ship.cargo for ship in scenario.ships}
        self.arrivals = {}
        for ship in scenario.ships:
            self.arrivals.setdefault(ship.arrive, []).append(ship)
        self.waiting = []
        self.events = []
        self.cranes_used = 0
        self.departed = 0
        # After this hour neither the tide nor the set of arrivals changes.
        self.last_change = max(
            [ship.arrive for ship in scenario.ships] + self.tide_hours)

    def level(self, hour):
        position = bisect.bisect_right(self.tide_hours, hour)
        return self.scenario.tides[position - 1][1] if position else 0

    def docked(self):
        return [b.ship for b in self.scenario.berths if b.ship]

    def log(self, hour, text):
        self.events.append(f"{hour} {text}")

    def run(self):
        limit = self.scenario.limit
        hour = 0
        while hour < limit:
            events_before = len(self.events)
            aground, handed_out = self.step(hour)
            hour += 1
            if self.departed == len(self.scenario.ships):
                break
            quiet = len(self.events) == events_before and not handed_out
            if quiet and hour > self.last_change:
                # Nothing can ever happen again: account for the rest at once.
                self.tally(aground, limit - hour)
                hour = limit
        return Result(hour, self.events, self.cranes_used)

    def step(self, hour):
        level = self.level(hour)
        self.depart(hour, level)
        for ship in self.arrivals.get(hour, []):
            self.waiting.append(ship)
            self.log(hour, f"{ship.name} arrives")
        self.dock(hour, level)
        aground = [s for s in self.docked()
                   if not self.has_water(s, self.berth_of(s), level)]
        handed_out = self.unload(hour, aground)
        self.tally(aground, 1)
        return aground, handed_out

    def tally(self, aground, hours):
        for ship in aground:
            ship.aground_hours += hours
        for berth in self.scenario.berths:
            if berth.ship:
                berth.occupied_hours += hours

    def berth_of(self, ship):
        return next(b for b in self.scenario.berths if b.ship is ship)

    @staticmethod
    def has_water(ship, berth, level):
        return berth.depth + level >= ship.draft

    def depart(self, hour, level):
        for berth in self.scenario.berths:
            ship = berth.ship
            if (ship and not self.cargo[ship.index]
                    and self.has_water(ship, berth, level)):
                ship.departed_at = hour
                berth.ship = None
                self.departed += 1
                self.log(hour, f"{ship.name} departs")

    def dock(self, hour, level):
        for ship in sorted(self.waiting, key=lambda s: s.queue_key):
            options = [b for b in self.scenario.berths
                       if not b.ship and b.length >= ship.length
                       and self.has_water(ship, b, level)]
            if not options:
                continue
            berth = min(options, key=lambda b: (b.length, b.index))
            berth.ship = ship
            berth.dockings += 1
            ship.docked_at = hour
            self.waiting.remove(ship)
            self.log(hour, f"{ship.name} docks {berth.name}")

    def unload(self, hour, aground):
        """Share out the cranes and unload; return how many were used."""
        count, rate, most = self.scenario.cranes
        stuck = {ship.index for ship in aground}
        ready = sorted(
            (s for s in self.docked()
             if self.cargo[s.index] and s.index not in stuck),
            key=lambda s: s.queue_key)
        if not ready:
            return 0
        total = min(count, most * len(ready))
        share, extra = divmod(total, len(ready))
        for position, ship in enumerate(ready):
            cranes = share + (position < extra)
            if not cranes:
                continue
            ship.cranes += cranes
            self.cargo[ship.index] = max(
                0, self.cargo[ship.index] - cranes * rate)
            if not self.cargo[ship.index]:
                self.log(hour, f"{ship.name} unloaded")
        self.cranes_used += total
        return total


# ---------------------------------------------------------------- reports

def rounded_ratio(numerator, denominator):
    """numerator / denominator to the nearest integer, halves up."""
    return (2 * numerator + denominator) // (2 * denominator)


def or_dash(value):
    return "-" if value is None else value


def report_log(scenario, result):
    return result.events


def report_ships(scenario, result):
    lines = []
    for ship in scenario.ships:
        wait = (None if ship.docked_at is None
                else ship.docked_at - ship.arrive)
        lines.append(
            f"{ship.name} arrive {ship.arrive} dock {or_dash(ship.docked_at)} "
            f"depart {or_dash(ship.departed_at)} wait {or_dash(wait)} "
            f"cranes {ship.cranes} aground {ship.aground_hours}")
    return lines


def report_berths(scenario, result):
    return [
        f"{b.name} ships {b.dockings} occupied {b.occupied_hours} "
        f"of {result.hours} "
        f"({rounded_ratio(100 * b.occupied_hours, result.hours)}%)"
        for b in scenario.berths]


def report_summary(scenario, result):
    ships = scenario.ships
    served = sum(s.departed_at is not None for s in ships)
    waits = [s.docked_at - s.arrive for s in ships if s.docked_at is not None]
    average = "-"
    if waits:
        tenths = rounded_ratio(10 * sum(waits), len(waits))
        average = f"{tenths // 10}.{tenths % 10}"
    capacity = scenario.cranes[0] * result.hours
    return [
        f"hours {result.hours}",
        f"served {served} of {len(ships)}",
        f"average wait {average}",
        f"crane use {rounded_ratio(100 * result.cranes_used, capacity)}%",
    ]


REPORTS = {"log": report_log, "ships": report_ships,
           "berths": report_berths, "summary": report_summary}


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    scenario, errors = parse(sys.stdin.read())
    if errors:
        print("\n".join(errors))
        return
    result = Simulation(scenario).run()
    for kind in scenario.reports:
        print(f"== {kind} ==")
        for line in REPORTS[kind](scenario, result):
            print(line)


if __name__ == "__main__":
    main()
