"""Discrete event simulation of an airport.

Flights are generator-based processes.  A process yields a request (wait for
some minutes, acquire a resource) and the kernel resumes it when the request
has been satisfied.  Runways and gates hand themselves out by priority, so an
emergency overtakes ordinary arrivals, and arrivals overtake departures.

Input lines (times are HH:MM, durations are minutes):

    runway NAME landing=N takeoff=N
    gate NAME [heavy]
    set turnaround=N taxi=N deadline=HH:MM
    flight ID SIZE at HH:MM [passengers=N] [fuel=N] [emergency] [stay]
    departure ID SIZE at HH:MM
    close NAME from HH:MM to HH:MM
"""

import heapq
import shlex
import statistics
import sys
from collections import defaultdict
from collections.abc import Generator
from dataclasses import dataclass, field
from enum import IntEnum, StrEnum
from itertools import count
from typing import Any

DAY = 24 * 60


class ScheduleError(ValueError):
    pass


class Priority(IntEnum):
    CLOSURE = 0
    EMERGENCY = 1
    LOW_FUEL = 2
    ARRIVAL = 3
    DEPARTURE = 4


class Size(StrEnum):
    LIGHT = "light"
    MEDIUM = "medium"
    HEAVY = "heavy"

    @property
    def separation(self) -> int:
        """Extra minutes a runway stays blocked by wake turbulence."""
        return {Size.LIGHT: 0, Size.MEDIUM: 1, Size.HEAVY: 3}[self]


def clock(minutes: int) -> str:
    days, rest = divmod(minutes, DAY)
    return f"{rest // 60:02}:{rest % 60:02}" + (f"+{days}" if days else "")


def parse_time(text: str) -> int:
    hours, colon, minutes = text.partition(":")
    if colon and hours.isdecimal() and minutes.isdecimal():
        if int(hours) < 24 and int(minutes) < 60:
            return int(hours) * 60 + int(minutes)
    raise ScheduleError(f"bad time {text!r}")


# --- Kernel ----------------------------------------------------------------

@dataclass(frozen=True)
class Wait:
    minutes: int


@dataclass(frozen=True)
class Acquire:
    pool: "Pool"
    priority: Priority
    heavy: bool = False
    only: str | None = None       # insist on one particular unit
    patience: int | None = None   # give up after this many minutes


Process = Generator[Wait | Acquire, Any, None]


@dataclass(order=True)
class Ticket:
    """A queued request; ordering is by priority, then first come first served."""
    priority: Priority
    serial: int
    request: Acquire = field(compare=False)
    process: Process = field(compare=False)
    since: int = field(compare=False)
    settled: bool = field(default=False, compare=False)


@dataclass
class Unit:
    name: str
    heavy: bool = True
    landing: int = 0
    takeoff: int = 0
    busy_since: int | None = None
    busy_total: int = 0
    uses: int = 0

    def suits(self, request: Acquire) -> bool:
        return (self.busy_since is None
                and (self.heavy or not request.heavy)
                and request.only in (None, self.name))


class Simulation:
    def __init__(self) -> None:
        self.now = 0
        self._agenda: list[tuple[int, int, Process, Any]] = []
        self._serial = count()

    def schedule(self, delay: int, process: Process, value: Any = None) -> None:
        heapq.heappush(self._agenda, (self.now + delay, next(self._serial), process, value))

    def run(self, until: int) -> int:
        """Process events up to a time; return how many are left over."""
        while self._agenda and self._agenda[0][0] <= until:
            self.now, _, process, value = heapq.heappop(self._agenda)
            self._resume(process, value)
        return len(self._agenda)

    def _resume(self, process: Process, value: Any) -> None:
        try:
            request = process.send(value)
        except StopIteration:
            return
        match request:
            case Wait(minutes):
                self.schedule(minutes, process)
            case Acquire(pool=pool):
                pool.enqueue(Ticket(request.priority, next(self._serial), request, process, self.now))


class Pool:
    """Interchangeable units handed out in priority order."""

    def __init__(self, sim: Simulation, label: str):
        self.sim = sim
        self.label = label
        self.units: dict[str, Unit] = {}
        self.queue: list[Ticket] = []
        self.waits: list[int] = []
        self.longest_queue = 0

    def enqueue(self, ticket: Ticket) -> None:
        heapq.heappush(self.queue, ticket)
        self._dispatch()
        if not ticket.settled:
            self.longest_queue = max(self.longest_queue, len(self.queue))
            if ticket.request.patience is not None:
                self.sim.schedule(ticket.request.patience, self._expire(ticket))

    def release(self, unit: Unit) -> None:
        unit.busy_total += self.sim.now - unit.busy_since
        unit.busy_since = None
        self._dispatch()

    def _expire(self, ticket: Ticket) -> Process:
        """A tiny process that withdraws a ticket nobody has served in time."""
        if not ticket.settled:
            self.queue.remove(ticket)
            heapq.heapify(self.queue)
            self._settle(ticket, None)
        return
        yield  # makes this function a generator

    def _settle(self, ticket: Ticket, unit: Unit | None) -> None:
        ticket.settled = True
        self.sim.schedule(0, ticket.process, unit)

    def _dispatch(self) -> None:
        blocked = []
        while self.queue:
            ticket = heapq.heappop(self.queue)
            suitable = [unit for unit in self.units.values() if unit.suits(ticket.request)]
            if not suitable:
                blocked.append(ticket)
                continue
            # Keep heavy gates free for those that need them.
            unit = min(suitable, key=lambda u: (u.heavy, u.uses))
            unit.busy_since = self.sim.now
            unit.uses += 1
            if ticket.priority is not Priority.CLOSURE:
                self.waits.append(self.sim.now - ticket.since)
            self._settle(ticket, unit)
        self.queue = blocked  # popped in order, so already a valid heap


# --- Airport model ---------------------------------------------------------

@dataclass
class Flight:
    ident: str
    size: Size
    time: int
    passengers: int = 0
    fuel: int | None = None
    emergency: bool = False
    stay: bool = False

    @property
    def landing_priority(self) -> Priority:
        if self.emergency:
            return Priority.EMERGENCY
        low = self.fuel is not None and self.fuel < 15
        return Priority.LOW_FUEL if low else Priority.ARRIVAL


class Airport:
    def __init__(self) -> None:
        self.sim = Simulation()
        self.runways = Pool(self.sim, "runway")
        self.gates = Pool(self.sim, "gate")
        self.settings = {"turnaround": 40, "taxi": 5, "deadline": DAY + 120}
        self.flights: dict[str, Flight] = {}
        self.outcomes: defaultdict[str, list[str]] = defaultdict(list)
        self.passengers = 0

    def log(self, who: str, message: str) -> None:
        print(f"{clock(self.sim.now):<8}{who:<8}{message}")

    def arrival(self, flight: Flight) -> Process:
        note = f" ({flight.landing_priority.name.lower().replace('_', ' ')})"
        self.log(flight.ident, f"enters airspace{note if flight.landing_priority < 3 else ''}")
        runway = yield Acquire(self.runways, flight.landing_priority, patience=flight.fuel)
        if runway is None:
            self.log(flight.ident, "diverts, out of holding fuel")
            self.outcomes["diverted"].append(flight.ident)
            return
        self.log(flight.ident, f"landing on {runway.name}")
        yield Wait(runway.landing)
        self.sim.schedule(flight.size.separation, self._vacate(runway))
        gate = yield Acquire(self.gates, flight.landing_priority, heavy=flight.size is Size.HEAVY)
        yield Wait(self.settings["taxi"])
        self.passengers += flight.passengers
        self.outcomes["arrived"].append(flight.ident)
        self.log(flight.ident, f"at gate {gate.name}, {flight.passengers} passengers")
        if flight.stay:
            return
        # Large aircraft take longer to clean, load and refuel.
        yield Wait(self.settings["turnaround"] + 10 * flight.size.separation)
        self.gates.release(gate)
        yield from self.departure(flight)

    def departure(self, flight: Flight) -> Process:
        self.log(flight.ident, "ready for departure")
        yield Wait(self.settings["taxi"])
        runway = yield Acquire(self.runways, Priority.DEPARTURE)
        self.log(flight.ident, f"take-off from {runway.name}")
        yield Wait(runway.takeoff)
        self.outcomes["departed"].append(flight.ident)
        yield from self._vacate(runway, flight.size.separation)

    def _vacate(self, runway: Unit, delay: int = 0) -> Process:
        yield Wait(delay)
        self.runways.release(runway)

    def closure(self, pool: Pool, name: str, minutes: int) -> Process:
        unit = yield Acquire(pool, Priority.CLOSURE, only=name)
        self.log(name, f"closed for {minutes} minutes")
        yield Wait(minutes)
        self.log(name, "open again")
        pool.release(unit)

    def report(self, unfinished: int) -> None:
        print("\nSummary")
        for outcome in ("arrived", "departed", "diverted"):
            idents = self.outcomes[outcome]
            print(f"  {outcome:<10}{len(idents):>3}  {' '.join(idents)}".rstrip())
        print(f"  passengers {self.passengers}, last event at {clock(self.sim.now)}")
        for pool in (self.runways, self.gates):
            waits = pool.waits or [0]
            print(f"  {pool.label} wait: mean {statistics.fmean(waits):.1f}, "
                  f"max {max(waits)}, longest queue {pool.longest_queue}")
            for unit in pool.units.values():
                busy = unit.busy_total
                if unit.busy_since is not None:
                    busy += self.sim.now - unit.busy_since
                print(f"    {unit.name:<6} used {unit.uses:>2} times, busy {busy:>4} min")
            for ticket in pool.queue:
                print(f"    still waiting since {clock(ticket.since)}: {ticket.priority.name}")
        if unfinished:
            print(f"  {unfinished} event(s) beyond the deadline were dropped")


# --- Schedule reader -------------------------------------------------------

class ScheduleReader:
    """Each directive has a method taking positional words and options."""

    def __init__(self, airport: Airport):
        self.airport = airport

    def read(self, line: str) -> None:
        directive, *words = shlex.split(line, comments=True) or [""]
        if not directive:
            return
        handler = getattr(self, f"on_{directive}", None)
        if handler is None:
            raise ScheduleError(f"unknown directive {directive!r}")
        options = dict(word.split("=", 1) for word in words if "=" in word)
        try:
            handler(*(word for word in words if "=" not in word), **options)
        except TypeError:
            raise ScheduleError(f"wrong arguments for {directive!r}") from None

    @staticmethod
    def _minutes(text: str, minimum: int = 0) -> int:
        if not text.isdecimal() or int(text) < minimum:
            raise ScheduleError(f"bad number {text!r}")
        return int(text)

    def _add_unit(self, pool: Pool, unit: Unit) -> None:
        if unit.name in self.airport.runways.units | self.airport.gates.units:
            raise ScheduleError(f"duplicate name {unit.name!r}")
        pool.units[unit.name] = unit

    def on_runway(self, name, *, landing="3", takeoff="2"):
        self._add_unit(self.airport.runways, Unit(
            name, landing=self._minutes(landing, 1), takeoff=self._minutes(takeoff, 1)))

    def on_gate(self, name, kind="normal"):
        if kind not in ("normal", "heavy"):
            raise ScheduleError(f"unknown gate kind {kind!r}")
        self._add_unit(self.airport.gates, Unit(name, heavy=kind == "heavy"))

    def on_set(self, **settings):
        for key, value in settings.items():
            if key not in self.airport.settings:
                raise ScheduleError(f"unknown setting {key!r}")
            parse = parse_time if key == "deadline" else self._minutes
            self.airport.settings[key] = parse(value)

    def _register(self, ident, size, at, time, **details) -> Flight:
        if at != "at" or size not in list(Size):
            raise ScheduleError("expected ID light|medium|heavy at HH:MM")
        if ident in self.airport.flights:
            raise ScheduleError(f"duplicate flight {ident!r}")
        flight = Flight(ident, Size(size), parse_time(time), **details)
        self.airport.flights[ident] = flight
        return flight

    def on_flight(self, ident, size, at, time, *marks, passengers="0", fuel=None):
        if unknown := [mark for mark in marks if mark not in ("emergency", "stay")]:
            raise ScheduleError(f"unknown flight mark {unknown[0]!r}")
        flight = self._register(
            ident, size, at, time, passengers=self._minutes(passengers),
            fuel=None if fuel is None else self._minutes(fuel),
            **dict.fromkeys(marks, True))
        self.airport.sim.schedule(flight.time, self.airport.arrival(flight))

    def on_departure(self, ident, size, at, time):
        flight = self._register(ident, size, at, time)
        self.airport.sim.schedule(flight.time, self.airport.departure(flight))

    def on_close(self, name, word_from, start, word_to, end):
        if (word_from, word_to) != ("from", "to"):
            raise ScheduleError("expected close NAME from HH:MM to HH:MM")
        begin, finish = parse_time(start), parse_time(end)
        if finish <= begin:
            raise ScheduleError("closure ends before it starts")
        for pool in (self.airport.runways, self.airport.gates):
            if name in pool.units:
                process = self.airport.closure(pool, name, finish - begin)
                self.airport.sim.schedule(begin, process)
                return
        raise ScheduleError(f"nothing called {name!r} to close")


def main() -> None:
    airport = Airport()
    reader = ScheduleReader(airport)
    for number, line in enumerate(sys.stdin, 1):
        try:
            reader.read(line)
        except ValueError as error:  # shlex reports bad quoting this way too
            print(f"line {number} skipped: {error}")
    if not airport.runways.units or not airport.gates.units:
        print("The airport needs at least one runway and one gate.")
        return
    print(f"{'time':<8}{'who':<8}event")
    unfinished = airport.sim.run(until=airport.settings["deadline"])
    airport.report(unfinished)


if __name__ == "__main__":
    main()
