#!/usr/bin/env python3
"""harbor: simulate a tidal harbor hour by hour and print reports."""

import re
import sys
from dataclasses import dataclass, field

UNSIGNED = re.compile(r"[0-9]+")
SIGNED = re.compile(r"-?[0-9]+")


# ---------------------------------------------------------------- model

@dataclass(eq=False)
class Berth:
    name: str
    length: int
    depth: int
    index: int
    ship: "Ship" = None
    dockings: int = 0
    occupied_hours: int = 0


@dataclass(eq=False)
class Ship:
    name: str
    length: int
    draft: int
    cargo: int
    arrive: int
    priority: int
    index: int
    docked_at: int = None
    departed_at: int = None
    cranes_received: int = 0
    hours_aground: int = 0

    @property
    def service_order(self):
        return (-self.priority, self.arrive, self.index)


@dataclass
class Scenario:
    limit: int = None
    crane_count: int = None
    crane_rate: int = None
    crane_max: int = None
    tides: list = field(default_factory=list)  # (hour, level), increasing
    berths: list = field(default_factory=list)
    ships: list = field(default_factory=list)
    reports: list = field(default_factory=list)


# ---------------------------------------------------------------- input

class InputError(Exception):
    pass


@dataclass(frozen=True)
class Field:
    kind: str  # "word", "unsigned" or "signed"
    positive: bool = False


WORD = Field("word")
NUMBER = Field("unsigned")
POSITIVE = Field("unsigned", positive=True)
LEVEL = Field("signed")

DIRECTIVES = {
    "limit": (POSITIVE,),
    "cranes": (POSITIVE, POSITIVE, POSITIVE),
    "tide": (NUMBER, LEVEL),
    "berth": (WORD, POSITIVE, NUMBER),
    "ship": (WORD, POSITIVE, NUMBER, POSITIVE, NUMBER, NUMBER),
    "report": (WORD,),
}
REQUIRED = ("limit", "cranes", "berth", "ship", "report")


def convert_fields(specs, words):
    """Validate the field count and numbers, returning converted values."""
    if len(words) != len(specs):
        raise InputError(f"expected {len(specs)} fields")
    for spec, word in zip(specs, words):
        if spec.kind != "word":
            pattern = SIGNED if spec.kind == "signed" else UNSIGNED
            if not pattern.fullmatch(word):
                raise InputError(f"bad number {word}")
    values = [w if s.kind == "word" else int(w) for s, w in zip(specs, words)]
    for spec, word, value in zip(specs, words, values):
        if spec.positive and value == 0:
            raise InputError(f"must be positive {word}")
    return values


def add_named(items, names, cls, values):
    name = values[0]
    if name in names:
        raise InputError(f"duplicate name {name}")
    names.add(name)
    items.append(cls(*values, index=len(items)))


class ScenarioParser:
    def __init__(self):
        self.scenario = Scenario()
        self.berth_names = set()
        self.ship_names = set()
        self.seen = set()
        self.errors = []

    def parse(self, text):
        for number, line in enumerate(text.split("\n"), start=1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.parse_directive(words[0], words[1:])
            except InputError as error:
                self.errors.append(f"line {number}: {error}")
        self.errors += [f"missing {d}" for d in REQUIRED if d not in self.seen]
        return self.scenario

    def parse_directive(self, directive, words):
        if directive not in DIRECTIVES:
            raise InputError(f"unknown directive {directive}")
        self.seen.add(directive)
        values = convert_fields(DIRECTIVES[directive], words)
        getattr(self, f"add_{directive}")(values)

    def add_limit(self, values):
        if self.scenario.limit is not None:
            raise InputError("repeated limit")
        self.scenario.limit = values[0]

    def add_cranes(self, values):
        scenario = self.scenario
        if scenario.crane_count is not None:
            raise InputError("repeated cranes")
        scenario.crane_count, scenario.crane_rate, scenario.crane_max = values

    def add_tide(self, values):
        hour, level = values
        tides = self.scenario.tides
        if tides and hour <= tides[-1][0]:
            raise InputError("tide hours must increase")
        tides.append((hour, level))

    def add_berth(self, values):
        add_named(self.scenario.berths, self.berth_names, Berth, values)

    def add_ship(self, values):
        add_named(self.scenario.ships, self.ship_names, Ship, values)

    def add_report(self, values):
        kind = values[0]
        if kind not in REPORTS:
            raise InputError(f"unknown report {kind}")
        self.scenario.reports.append(kind)


# ---------------------------------------------------------------- simulation

class Simulation:
    def __init__(self, scenario):
        self.scenario = scenario
        self.events = []
        self.hours = 0
        self.level = 0
        self.waiting = []
        self.next_tide = 0

    def log(self, ship, what):
        self.events.append(f"{self.hours} {ship.name} {what}")

    def has_water(self, berth, ship):
        return berth.depth + self.level >= ship.draft

    def run(self):
        arrivals = {}
        for ship in self.scenario.ships:
            arrivals.setdefault(ship.arrive, []).append(ship)
        remaining = len(self.scenario.ships)

        while self.hours < self.scenario.limit and remaining:
            self.update_tide()
            remaining -= self.depart()
            self.arrive(arrivals.get(self.hours, []))
            self.dock()
            self.mark_aground()
            self.unload()
            for berth in self.scenario.berths:
                if berth.ship:
                    berth.occupied_hours += 1
            self.hours += 1
        return self

    def update_tide(self):
        tides = self.scenario.tides
        while self.next_tide < len(tides) and tides[self.next_tide][0] <= self.hours:
            self.level = tides[self.next_tide][1]
            self.next_tide += 1

    def depart(self):
        departed = 0
        for berth in self.scenario.berths:
            ship = berth.ship
            if ship and ship.cargo == 0 and self.has_water(berth, ship):
                ship.departed_at = self.hours
                berth.ship = None
                departed += 1
                self.log(ship, "departs")
        return departed

    def arrive(self, ships):
        for ship in ships:
            self.waiting.append(ship)
            self.log(ship, "arrives")

    def dock(self):
        still_waiting = []
        for ship in sorted(self.waiting, key=lambda s: s.service_order):
            candidates = [
                berth
                for berth in self.scenario.berths
                if berth.ship is None
                and berth.length >= ship.length
                and self.has_water(berth, ship)
            ]
            if not candidates:
                still_waiting.append(ship)
                continue
            berth = min(candidates, key=lambda b: (b.length, b.index))
            berth.ship = ship
            berth.dockings += 1
            ship.docked_at = self.hours
            self.log(ship, f"docks {berth.name}")
        self.waiting = still_waiting

    def mark_aground(self):
        for berth in self.scenario.berths:
            if berth.ship and not self.has_water(berth, berth.ship):
                berth.ship.hours_aground += 1

    def unload(self):
        working = sorted(
            (
                berth.ship
                for berth in self.scenario.berths
                if berth.ship
                and berth.ship.cargo > 0
                and self.has_water(berth, berth.ship)
            ),
            key=lambda s: s.service_order,
        )
        if not working:
            return
        scenario = self.scenario
        total = min(scenario.crane_count, scenario.crane_max * len(working))
        share, extra = divmod(total, len(working))
        for position, ship in enumerate(working):
            cranes = share + (position < extra)
            if cranes == 0:
                break
            ship.cranes_received += cranes
            ship.cargo = max(0, ship.cargo - cranes * scenario.crane_rate)
            if ship.cargo == 0:
                self.log(ship, "unloaded")


# ---------------------------------------------------------------- reports

def round_half_up(numerator, denominator):
    """Round a non-negative fraction to the nearest integer, exactly."""
    return (2 * numerator + denominator) // (2 * denominator)


def percent(part, whole):
    return f"{round_half_up(100 * part, whole)}%"


def or_dash(value):
    return "-" if value is None else value


def log_report(simulation):
    return simulation.events


def ships_report(simulation):
    lines = []
    for ship in simulation.scenario.ships:
        wait = None if ship.docked_at is None else ship.docked_at - ship.arrive
        lines.append(
            f"{ship.name} arrive {ship.arrive} dock {or_dash(ship.docked_at)} "
            f"depart {or_dash(ship.departed_at)} wait {or_dash(wait)} "
            f"cranes {ship.cranes_received} aground {ship.hours_aground}"
        )
    return lines


def berths_report(simulation):
    total = simulation.hours
    return [
        f"{b.name} ships {b.dockings} occupied {b.occupied_hours} of {total} "
        f"({percent(b.occupied_hours, total)})"
        for b in simulation.scenario.berths
    ]


def summary_report(simulation):
    scenario = simulation.scenario
    ships = scenario.ships
    served = sum(s.departed_at is not None for s in ships)
    waits = [s.docked_at - s.arrive for s in ships if s.docked_at is not None]
    average = "-"
    if waits:
        tenths = round_half_up(10 * sum(waits), len(waits))
        average = f"{tenths // 10}.{tenths % 10}"
    handed_out = sum(s.cranes_received for s in ships)
    capacity = scenario.crane_count * simulation.hours
    return [
        f"hours {simulation.hours}",
        f"served {served} of {len(ships)}",
        f"average wait {average}",
        f"crane use {percent(handed_out, capacity)}",
    ]


REPORTS = {
    "log": log_report,
    "ships": ships_report,
    "berths": berths_report,
    "summary": summary_report,
}


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    parser = ScenarioParser()
    scenario = parser.parse(sys.stdin.read())
    if parser.errors:
        print("\n".join(parser.errors))
        return
    simulation = Simulation(scenario).run()
    for kind in scenario.reports:
        print(f"== {kind} ==")
        for line in REPORTS[kind](simulation):
            print(line)


if __name__ == "__main__":
    main()
