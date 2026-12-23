"""Harbor: simulates a tidal harbor hour by hour and prints reports.

Pipeline: parse_input -> Scenario -> Simulation -> reports.
"""

import re
import sys
from bisect import bisect_right, insort
from dataclasses import dataclass, field

# --- Scenario -------------------------------------------------------------


@dataclass
class Cranes:
    count: int
    rate: int
    max_per_ship: int


@dataclass
class Berth:
    name: str
    length: int
    depth: int
    # Simulation state
    ship: "Ship | None" = None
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
    order: int  # position among the declared ships
    # Simulation state
    docked_at: int | None = None
    departed_at: int | None = None
    crane_hours: int = 0
    aground_hours: int = 0

    @property
    def precedence(self):
        """Sort key deciding who docks and gets cranes first."""
        return (-self.priority, self.arrive, self.order)

    @property
    def wait(self):
        return None if self.docked_at is None else self.docked_at - self.arrive


@dataclass
class Scenario:
    limit: int | None = None
    cranes: Cranes | None = None
    tide_hours: list = field(default_factory=list)
    tide_levels: list = field(default_factory=list)
    berths: list = field(default_factory=list)
    ships: list = field(default_factory=list)
    reports: list = field(default_factory=list)

    def water_level(self, hour):
        index = bisect_right(self.tide_hours, hour)
        return self.tide_levels[index - 1] if index else 0


# --- Input ----------------------------------------------------------------


class LineError(Exception):
    """The first problem of an input line."""


NATURAL = re.compile(r"[0-9]+")
INTEGER = re.compile(r"-?[0-9]+")


@dataclass(frozen=True)
class NumberField:
    pattern: re.Pattern = NATURAL
    positive: bool = False


WORD = None  # a field that is not a number
COUNT = NumberField()
POSITIVE = NumberField(positive=True)
SIGNED = NumberField(pattern=INTEGER)

DIRECTIVE_FIELDS = {
    "limit": (POSITIVE,),
    "cranes": (POSITIVE, POSITIVE, POSITIVE),
    "tide": (COUNT, SIGNED),
    "berth": (WORD, POSITIVE, COUNT),
    "ship": (WORD, POSITIVE, COUNT, POSITIVE, COUNT, COUNT),
    "report": (WORD,),
}
REQUIRED_DIRECTIVES = ("limit", "cranes", "berth", "ship", "report")


def convert_fields(kinds, words):
    """Check `words` against field kinds; return them with numbers converted."""
    if len(words) != len(kinds):
        raise LineError(f"expected {len(kinds)} fields")
    numbers = [(kind, word) for kind, word in zip(kinds, words) if kind]
    for kind, word in numbers:
        if not kind.pattern.fullmatch(word):
            raise LineError(f"bad number {word}")
    for kind, word in numbers:
        if kind.positive and int(word) == 0:
            raise LineError(f"must be positive {word}")
    return [int(word) if kind else word for kind, word in zip(kinds, words)]


def require_new_name(name, declared):
    if any(item.name == name for item in declared):
        raise LineError(f"duplicate name {name}")


def add_limit(scenario, hours):
    if scenario.limit is not None:
        raise LineError("repeated limit")
    scenario.limit = hours


def add_cranes(scenario, count, rate, max_per_ship):
    if scenario.cranes is not None:
        raise LineError("repeated cranes")
    scenario.cranes = Cranes(count, rate, max_per_ship)


def add_tide(scenario, hour, level):
    if scenario.tide_hours and hour <= scenario.tide_hours[-1]:
        raise LineError("tide hours must increase")
    scenario.tide_hours.append(hour)
    scenario.tide_levels.append(level)


def add_berth(scenario, name, length, depth):
    require_new_name(name, scenario.berths)
    scenario.berths.append(Berth(name, length, depth))


def add_ship(scenario, name, length, draft, cargo, arrive, priority):
    require_new_name(name, scenario.ships)
    order = len(scenario.ships)
    scenario.ships.append(
        Ship(name, length, draft, cargo, arrive, priority, order)
    )


def add_report(scenario, kind):
    if kind not in REPORTS:
        raise LineError(f"unknown report {kind}")
    scenario.reports.append(kind)


DIRECTIVE_HANDLERS = {
    "limit": add_limit,
    "cranes": add_cranes,
    "tide": add_tide,
    "berth": add_berth,
    "ship": add_ship,
    "report": add_report,
}


def parse_input(lines):
    """Return (scenario, error messages); the scenario needs no errors."""
    scenario = Scenario()
    errors = []
    seen = set()
    for number, line in enumerate(lines, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        directive, *arguments = words
        seen.add(directive)
        try:
            if directive not in DIRECTIVE_FIELDS:
                raise LineError(f"unknown directive {directive}")
            values = convert_fields(DIRECTIVE_FIELDS[directive], arguments)
            DIRECTIVE_HANDLERS[directive](scenario, *values)
        except LineError as error:
            errors.append(f"line {number}: {error}")
    errors += [f"missing {name}" for name in REQUIRED_DIRECTIVES if name not in seen]
    return scenario, errors


# --- Simulation -----------------------------------------------------------


class Simulation:
    """Runs a scenario, recording results in its ships and berths."""

    def __init__(self, scenario):
        self.scenario = scenario
        self.events = []
        self.hour = 0
        self.level = 0
        self.waiting = []  # in order of precedence
        self.expected = sorted(  # next arrival last
            scenario.ships, key=lambda ship: (ship.arrive, ship.order), reverse=True
        )
        self.remaining = len(scenario.ships)  # ships that have not departed

    @property
    def hours_simulated(self):
        return self.hour

    def run(self):
        while self.remaining and self.hour < self.scenario.limit:
            self.level = self.scenario.water_level(self.hour)
            self.depart()
            self.arrive()
            self.dock()
            self.unload(self.ships_ready_to_unload())
            for berth in self.scenario.berths:
                if berth.ship:
                    berth.occupied_hours += 1
            self.hour += 1

    def record(self, ship, event):
        self.events.append(f"{self.hour} {ship.name} {event}")

    def has_water(self, ship, berth):
        return berth.depth + self.level >= ship.draft

    def depart(self):
        for berth in self.scenario.berths:
            ship = berth.ship
            if ship and ship.cargo == 0 and self.has_water(ship, berth):
                ship.departed_at = self.hour
                berth.ship = None
                self.remaining -= 1
                self.record(ship, "departs")

    def arrive(self):
        while self.expected and self.expected[-1].arrive == self.hour:
            ship = self.expected.pop()
            insort(self.waiting, ship, key=lambda waiting: waiting.precedence)
            self.record(ship, "arrives")

    def dock(self):
        still_waiting = []
        for ship in self.waiting:
            berth = self.best_berth(ship)
            if berth is None:
                still_waiting.append(ship)
                continue
            berth.ship = ship
            berth.dockings += 1
            ship.docked_at = self.hour
            self.record(ship, f"docks {berth.name}")
        self.waiting = still_waiting

    def best_berth(self, ship):
        """Return the shortest free berth that suits the ship, or None."""
        suitable = (
            berth
            for berth in self.scenario.berths
            if berth.ship is None
            and berth.length >= ship.length
            and self.has_water(ship, berth)
        )
        return min(suitable, key=lambda berth: berth.length, default=None)

    def ships_ready_to_unload(self):
        """Count aground ships; return the others with cargo by precedence."""
        ready = []
        for berth in self.scenario.berths:
            ship = berth.ship
            if ship is None:
                continue
            if not self.has_water(ship, berth):
                ship.aground_hours += 1
            elif ship.cargo:
                ready.append(ship)
        return sorted(ready, key=lambda ship: ship.precedence)

    def unload(self, ships):
        if not ships:
            return
        # Dealing cranes in rounds gives everyone an equal share, and one more
        # to the first ships if the cranes run out in the middle of a round.
        cranes = self.scenario.cranes
        handed_out = min(cranes.count, cranes.max_per_ship * len(ships))
        share, remainder = divmod(handed_out, len(ships))
        for position, ship in enumerate(ships):
            received = share + (position < remainder)
            ship.crane_hours += received
            ship.cargo = max(0, ship.cargo - received * cranes.rate)
            if ship.cargo == 0:
                self.record(ship, "unloaded")


# --- Reports --------------------------------------------------------------


def round_ratio(numerator, denominator):
    """Exact numerator / denominator to the nearest integer, halves up."""
    return (2 * numerator + denominator) // (2 * denominator)


def percentage(part, whole):
    return f"{round_ratio(100 * part, whole)}%"


def or_dash(value):
    return "-" if value is None else value


def log_report(simulation):
    return simulation.events


def ships_report(simulation):
    return [
        f"{ship.name} arrive {ship.arrive} dock {or_dash(ship.docked_at)}"
        f" depart {or_dash(ship.departed_at)} wait {or_dash(ship.wait)}"
        f" cranes {ship.crane_hours} aground {ship.aground_hours}"
        for ship in simulation.scenario.ships
    ]


def berths_report(simulation):
    hours = simulation.hours_simulated
    return [
        f"{berth.name} ships {berth.dockings}"
        f" occupied {berth.occupied_hours} of {hours}"
        f" ({percentage(berth.occupied_hours, hours)})"
        for berth in simulation.scenario.berths
    ]


def summary_report(simulation):
    ships = simulation.scenario.ships
    hours = simulation.hours_simulated
    served = sum(ship.departed_at is not None for ship in ships)
    waits = [ship.wait for ship in ships if ship.wait is not None]
    average_wait = "-"
    if waits:
        whole, tenths = divmod(round_ratio(10 * sum(waits), len(waits)), 10)
        average_wait = f"{whole}.{tenths}"
    cranes_used = sum(ship.crane_hours for ship in ships)
    cranes_available = simulation.scenario.cranes.count * hours
    return [
        f"hours {hours}",
        f"served {served} of {len(ships)}",
        f"average wait {average_wait}",
        f"crane use {percentage(cranes_used, cranes_available)}",
    ]


REPORTS = {
    "log": log_report,
    "ships": ships_report,
    "berths": berths_report,
    "summary": summary_report,
}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)  # numbers may have any length

    scenario, errors = parse_input(sys.stdin)
    if errors:
        print("\n".join(errors))
        return
    simulation = Simulation(scenario)
    simulation.run()
    for kind in scenario.reports:
        print(f"== {kind} ==")
        for line in REPORTS[kind](simulation):
            print(line)


if __name__ == "__main__":
    main()
