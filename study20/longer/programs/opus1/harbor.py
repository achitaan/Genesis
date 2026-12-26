"""harbor: simulate a tidal harbor hour by hour and print reports.

The input is parsed and validated into a Plan, Simulation runs it into a
Result, and the report functions turn the Result into lines of text.
"""

import re
import sys
from dataclasses import dataclass, field

# --------------------------------------------------------------------------
# Model


@dataclass(eq=False)
class Berth:
    name: str
    length: int
    depth: int
    ship: "Ship | None" = None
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
    berth: Berth | None = None
    docked_at: int | None = None
    departed_at: int | None = None
    cranes_received: int = 0
    aground_hours: int = 0

    @property
    def wait(self):
        return None if self.docked_at is None else self.docked_at - self.arrive

    def has_water(self, berth, level):
        return berth.depth + level >= self.draft


@dataclass
class Plan:
    """Everything the input asks for."""

    hour_limit: int | None = None
    crane_count: int | None = None
    crane_rate: int | None = None
    cranes_per_ship: int | None = None
    tides: list = field(default_factory=list)  # (hour, level), hours increasing
    berths: list = field(default_factory=list)
    ships: list = field(default_factory=list)
    reports: list = field(default_factory=list)


@dataclass
class Result:
    plan: Plan
    hours: int
    events: list
    cranes_used: int


# --------------------------------------------------------------------------
# Input


class InputError(Exception):
    """The first problem found on an input line."""


@dataclass(frozen=True)
class Field:
    """How to check one field of a directive."""

    numeric: bool = True
    positive: bool = False
    signed: bool = False

    def is_well_formed(self, text):
        pattern = r"-?[0-9]+" if self.signed else r"[0-9]+"
        return not self.numeric or re.fullmatch(pattern, text) is not None


WORD = Field(numeric=False)
NUMBER = Field()
POSITIVE = Field(positive=True)
SIGNED = Field(signed=True)


class PlanReader:
    """Builds a Plan from input lines, collecting error messages."""

    REQUIRED = ("limit", "cranes", "berth", "ship", "report")

    def __init__(self):
        self.plan = Plan()
        self.errors = []
        self.seen = set()
        # directive -> (fields, handler taking the converted field values)
        self.directives = {
            "limit": ((POSITIVE,), self.limit),
            "cranes": ((POSITIVE, POSITIVE, POSITIVE), self.cranes),
            "tide": ((NUMBER, SIGNED), self.tide),
            "berth": ((WORD, POSITIVE, NUMBER), self.berth),
            "ship": (
                (WORD, POSITIVE, NUMBER, POSITIVE, NUMBER, NUMBER),
                self.ship,
            ),
            "report": ((WORD,), self.report),
        }

    def read(self, lines):
        for number, line in enumerate(lines, 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.read_directive(words[0], words[1:])
            except InputError as error:
                self.errors.append(f"line {number}: {error}")
        for directive in self.REQUIRED:
            if directive not in self.seen:
                self.errors.append(f"missing {directive}")

    def read_directive(self, directive, texts):
        if directive not in self.directives:
            raise InputError(f"unknown directive {directive}")
        self.seen.add(directive)
        fields, handler = self.directives[directive]
        if len(texts) != len(fields):
            raise InputError(f"expected {len(fields)} fields")
        handler(*self.convert(fields, texts))

    @staticmethod
    def convert(fields, texts):
        for spec, text in zip(fields, texts):
            if not spec.is_well_formed(text):
                raise InputError(f"bad number {text}")
        values = [
            int(text) if spec.numeric else text for spec, text in zip(fields, texts)
        ]
        for spec, text, value in zip(fields, texts, values):
            if spec.positive and value == 0:
                raise InputError(f"must be positive {text}")
        return values

    # Directive handlers: check against earlier valid lines, then record.

    def limit(self, hours):
        if self.plan.hour_limit is not None:
            raise InputError("repeated limit")
        self.plan.hour_limit = hours

    def cranes(self, count, rate, per_ship):
        if self.plan.crane_count is not None:
            raise InputError("repeated cranes")
        self.plan.crane_count = count
        self.plan.crane_rate = rate
        self.plan.cranes_per_ship = per_ship

    def tide(self, hour, level):
        if self.plan.tides and hour <= self.plan.tides[-1][0]:
            raise InputError("tide hours must increase")
        self.plan.tides.append((hour, level))

    def berth(self, name, length, depth):
        self.add_named(self.plan.berths, Berth(name, length, depth))

    def ship(self, name, length, draft, cargo, arrive, priority):
        ship = Ship(name, length, draft, cargo, arrive, priority)
        self.add_named(self.plan.ships, ship)

    @staticmethod
    def add_named(existing, new):
        if any(item.name == new.name for item in existing):
            raise InputError(f"duplicate name {new.name}")
        existing.append(new)

    def report(self, kind):
        if kind not in REPORTS:
            raise InputError(f"unknown report {kind}")
        self.plan.reports.append(kind)


# --------------------------------------------------------------------------
# Simulation


def service_order(ship):
    """Sort key for docking and cranes; sorting is stable by declaration."""
    return (-ship.priority, ship.arrive)


def share_cranes(count, per_ship, ship_count):
    """Cranes for each ship when handed out one at a time in rounds."""
    if ship_count == 0:
        return []
    if count >= per_ship * ship_count:
        return [per_ship] * ship_count
    rounds, left_over = divmod(count, ship_count)
    return [rounds + (place < left_over) for place in range(ship_count)]


class Simulation:
    def __init__(self, plan):
        self.plan = plan
        self.level = 0
        self.pending_tides = list(reversed(plan.tides))
        self.events = []
        self.cranes_used = 0
        self.departed = 0

    def run(self):
        hour = 0
        while hour < self.plan.hour_limit and self.departed < len(self.plan.ships):
            self.run_hour(hour)
            hour += 1
        return Result(self.plan, hour, self.events, self.cranes_used)

    def run_hour(self, hour):
        self.update_level(hour)
        self.depart(hour)
        self.arrive(hour)
        self.dock(hour)
        self.count_aground()
        self.unload(hour)
        for berth in self.plan.berths:
            if berth.ship:
                berth.occupied_hours += 1

    def log(self, hour, ship, what):
        self.events.append(f"{hour} {ship.name} {what}")

    def update_level(self, hour):
        while self.pending_tides and self.pending_tides[-1][0] <= hour:
            _, self.level = self.pending_tides.pop()

    def depart(self, hour):
        for berth in self.plan.berths:
            ship = berth.ship
            if ship and ship.cargo == 0 and ship.has_water(berth, self.level):
                berth.ship = None
                ship.berth = None
                ship.departed_at = hour
                self.departed += 1
                self.log(hour, ship, "departs")

    def arrive(self, hour):
        for ship in self.plan.ships:
            if ship.arrive == hour:
                self.log(hour, ship, "arrives")

    def dock(self, hour):
        waiting = [
            ship
            for ship in self.plan.ships
            if ship.arrive <= hour and ship.docked_at is None
        ]
        for ship in sorted(waiting, key=service_order):
            berth = self.find_berth(ship)
            if berth is None:
                continue
            berth.ship = ship
            berth.dockings += 1
            ship.berth = berth
            ship.docked_at = hour
            self.log(hour, ship, f"docks {berth.name}")

    def find_berth(self, ship):
        suitable = (
            berth
            for berth in self.plan.berths
            if berth.ship is None
            and berth.length >= ship.length
            and ship.has_water(berth, self.level)
        )
        return min(suitable, key=lambda berth: berth.length, default=None)

    def count_aground(self):
        for berth in self.plan.berths:
            if berth.ship and not berth.ship.has_water(berth, self.level):
                berth.ship.aground_hours += 1

    def unload(self, hour):
        working = [
            ship
            for ship in self.plan.ships
            if ship.berth and ship.cargo and ship.has_water(ship.berth, self.level)
        ]
        working.sort(key=service_order)
        shares = share_cranes(
            self.plan.crane_count, self.plan.cranes_per_ship, len(working)
        )
        for ship, cranes in zip(working, shares):
            ship.cranes_received += cranes
            self.cranes_used += cranes
            ship.cargo = max(0, ship.cargo - cranes * self.plan.crane_rate)
            if ship.cargo == 0:
                self.log(hour, ship, "unloaded")


# --------------------------------------------------------------------------
# Reports


def round_half_up(numerator, denominator):
    """Round a non-negative fraction to the nearest integer, exactly."""
    return (2 * numerator + denominator) // (2 * denominator)


def percent(part, whole):
    return f"{round_half_up(100 * part, whole)}%"


def or_dash(value):
    return "-" if value is None else value


def report_log(result):
    return result.events


def report_ships(result):
    return [
        f"{ship.name} arrive {ship.arrive} dock {or_dash(ship.docked_at)}"
        f" depart {or_dash(ship.departed_at)} wait {or_dash(ship.wait)}"
        f" cranes {ship.cranes_received} aground {ship.aground_hours}"
        for ship in result.plan.ships
    ]


def report_berths(result):
    return [
        f"{berth.name} ships {berth.dockings}"
        f" occupied {berth.occupied_hours} of {result.hours}"
        f" ({percent(berth.occupied_hours, result.hours)})"
        for berth in result.plan.berths
    ]


def report_summary(result):
    ships = result.plan.ships
    served = sum(ship.departed_at is not None for ship in ships)
    waits = [ship.wait for ship in ships if ship.wait is not None]
    average = "-"
    if waits:
        whole, tenth = divmod(round_half_up(10 * sum(waits), len(waits)), 10)
        average = f"{whole}.{tenth}"
    cranes_available = result.plan.crane_count * result.hours
    return [
        f"hours {result.hours}",
        f"served {served} of {len(ships)}",
        f"average wait {average}",
        f"crane use {percent(result.cranes_used, cranes_available)}",
    ]


REPORTS = {
    "log": report_log,
    "ships": report_ships,
    "berths": report_berths,
    "summary": report_summary,
}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)
    reader = PlanReader()
    reader.read(sys.stdin)
    if reader.errors:
        print("\n".join(reader.errors))
        return
    result = Simulation(reader.plan).run()
    for kind in reader.plan.reports:
        print(f"== {kind} ==")
        for line in REPORTS[kind](result):
            print(line)


if __name__ == "__main__":
    main()
