"""Simulate trains on a network of stations and single-track lines.

The input is read completely into a Network; a Simulation then runs it tick by
tick; finally the report is printed.
"""

import re
import sys
from dataclasses import dataclass, field

NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9]*")
NUMBER_PATTERN = re.compile(r"[0-9]+")


class InputError(Exception):
    """A rejected input line."""


# ------------------------------------------------------------------- network

@dataclass
class Station:
    name: str
    platforms: int
    used: int = 0
    peak: int = 0

    @property
    def is_free(self):
        return self.used < self.platforms

    def occupy(self):
        self.used += 1
        self.peak = max(self.peak, self.used)

    def release(self):
        self.used -= 1


@dataclass(eq=False)
class Line:
    a: str
    b: str
    ticks: int
    closures: list = field(default_factory=list)    # (from, to), inclusive
    trains: list = field(default_factory=list)      # trains now on the line
    last_entry: int = 0
    trips: int = 0
    busy: int = 0

    def is_closed(self, tick):
        return any(start <= tick <= end for start, end in self.closures)


@dataclass(eq=False)
class Train:
    name: str
    start: int
    priority: int
    stops: list                 # station names
    dwells: list                # one per stop
    index: int = 0              # current stop, or stop last left
    state: str = "waiting"      # waiting, stopped, moving, removed
    since: int = 0              # tick at which the platform was taken
    due: int = 0                # arrival time while moving
    arrived: int = None         # tick of arrival at the last stop
    blocked_logged: bool = False

    @property
    def at_last_stop(self):
        return self.index == len(self.stops) - 1

    @property
    def dwell_end(self):
        return self.since + self.dwells[self.index]


class Network:
    def __init__(self):
        self.stations = {}
        self.lines = {}         # frozenset of two names -> Line
        self.trains = {}
        self.gap = 2
        self.limit = 1000

    def line_between(self, a, b):
        return self.lines.get(frozenset((a, b)))

    def require_station(self, name):
        if name not in self.stations:
            raise InputError(f"unknown station {name}")

    def add_station(self, name, platforms):
        if name in self.stations:
            raise InputError(f"station {name} already exists")
        self.stations[name] = Station(name, platforms)

    def add_line(self, a, b, ticks):
        self.require_station(a)
        self.require_station(b)
        if a == b:
            raise InputError("stations must differ")
        if self.line_between(a, b):
            raise InputError(f"line from {a} to {b} already exists")
        self.lines[frozenset((a, b))] = Line(a, b, ticks)

    def add_train(self, name, start, priority, *stops):
        if name in self.trains:
            raise InputError(f"train {name} already exists")
        names = [stop for stop, _ in stops]
        for stop in names:
            self.require_station(stop)
        for a, b in zip(names, names[1:]):
            if not self.line_between(a, b):
                raise InputError(f"no line from {a} to {b}")
        dwells = [dwell for _, dwell in stops]
        self.trains[name] = Train(name, start, priority, names, dwells)

    def add_closure(self, a, b, start, end):
        self.require_station(a)
        self.require_station(b)
        line = self.line_between(a, b)
        if line is None:
            raise InputError(f"no line from {a} to {b}")
        if end < start:
            raise InputError("closure ends before it starts")
        line.closures.append((start, end))

    def set_gap(self, value):
        self.gap = value

    def set_limit(self, value):
        self.limit = value


# ------------------------------------------------------------------- parsing

# A field parser returns the value, or None if the field is bad.

def name_field(text):
    return text if NAME_PATTERN.fullmatch(text) else None


def number_field(low, high):
    def parse(text):
        if NUMBER_PATTERN.fullmatch(text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def stop_field(text):
    name, slash, dwell = text.partition("/")
    value = number_field(1, 99)(dwell) if slash else 1
    if name_field(name) is None or value is None:
        return None
    return name, value


# command -> (field parsers, whether the last one may repeat, Network method)
COMMANDS = {
    "station": ([name_field, number_field(1, 9)], False, Network.add_station),
    "line": ([name_field, name_field, number_field(1, 99)], False,
             Network.add_line),
    "train": ([name_field, number_field(0, 9999), number_field(1, 9),
               stop_field, stop_field], True, Network.add_train),
    "close": ([name_field, name_field, number_field(0, 9999),
               number_field(0, 9999)], False, Network.add_closure),
    "gap": ([number_field(1, 99)], False, Network.set_gap),
    "limit": ([number_field(1, 99999)], False, Network.set_limit),
}


def execute(network, words):
    command, args = words[0], words[1:]
    if command not in COMMANDS:
        raise InputError(f"unknown command {command}")
    parsers, repeats, action = COMMANDS[command]
    extra = len(args) - len(parsers)
    if extra < 0 or (extra > 0 and not repeats):
        raise InputError("wrong number of fields")
    values = []
    for text, parse in zip(args, parsers + [parsers[-1]] * extra):
        value = parse(text)
        if value is None:
            raise InputError(f"bad field {text}")
        values.append(value)
    action(network, *values)


def read_network(text):
    network, errors = Network(), []
    for number, line in enumerate(text.split("\n"), 1):
        content = line.strip()
        if not content or content.startswith("#"):
            continue
        words = [w for w in line.rstrip("\r").split(" ") if w]
        try:
            execute(network, words)
        except InputError as error:
            errors.append(f"line {number}: {error}")
    return network, errors


# ---------------------------------------------------------------- simulation

class Simulation:
    def __init__(self, network):
        self.network = network
        self.trains = list(network.trains.values())
        self.log = []
        self.tick = 0
        self.changed = False    # did any train move in this tick?

    def run(self):
        if not self.trains:
            self.log.append("  no trains")
            return
        while True:
            self.step()
            ending = self.ending()
            if ending:
                self.log.append(f"  {self.tick} {ending}")
                return
            self.tick += 1

    def step(self):
        self.changed = False
        self.remove_finished()
        self.arrive()
        self.start()
        self.depart()
        for line in self.network.lines.values():
            if line.trains:
                line.busy += 1

    def ending(self):
        if all(train.state == "removed" for train in self.trains):
            return "all trains done"
        if not self.changed and not self.something_ahead():
            return "gridlock"
        if self.tick == self.network.limit:
            return "time limit"
        return None

    def something_ahead(self):
        tick = self.tick
        for train in self.trains:
            upcoming = {"waiting": train.start, "moving": train.due,
                        "stopped": train.dwell_end}.get(train.state)
            if upcoming is not None and upcoming > tick:
                return True
        for line in self.network.lines.values():
            if any(end >= tick for _, end in line.closures):
                return True
            if line.trains and tick - line.last_entry < self.network.gap:
                return True
        return False

    # helpers

    def record(self, train, message):
        self.log.append(f"  {self.tick} {train.name} {message}")

    def record_blocked(self, train, message):
        """Log only the first failure of an arrival, start or departure."""
        if not train.blocked_logged:
            self.record(train, message)
            train.blocked_logged = True

    def progressed(self, train):
        train.blocked_logged = False
        self.changed = True

    def station_of(self, train, offset=0):
        return self.network.stations[train.stops[train.index + offset]]

    def line_of(self, train):
        """The line from the train's current stop to its next one."""
        return self.network.line_between(train.stops[train.index],
                                         train.stops[train.index + 1])

    def enter_station(self, train, verb):
        station = self.station_of(train)
        station.occupy()
        train.state = "stopped"
        train.since = self.tick
        if train.at_last_stop:
            train.arrived = self.tick
        self.progressed(train)
        self.record(train, f"{verb} {station.name}")

    # phases

    def remove_finished(self):
        for train in self.trains:
            if (train.state == "stopped" and train.at_last_stop
                    and self.tick >= train.dwell_end):
                self.station_of(train).release()
                train.state = "removed"
                self.changed = True

    def arrive(self):
        due = [t for t in self.trains
               if t.state == "moving" and t.due <= self.tick]
        for train in sorted(due, key=lambda t: (t.due, -t.priority, t.name)):
            station = self.station_of(train, 1)
            if station.is_free:
                self.line_of(train).trains.remove(train)
                train.index += 1
                self.enter_station(train, "arrives at")
            else:
                self.record_blocked(train, f"waits outside {station.name}")

    def start(self):
        ready = [t for t in self.trains
                 if t.state == "waiting" and t.start <= self.tick]
        for train in sorted(ready,
                            key=lambda t: (t.start, -t.priority, t.name)):
            station = self.station_of(train)
            if station.is_free:
                self.enter_station(train, "starts at")
            else:
                self.record_blocked(train, f"cannot start at {station.name}")

    def depart(self):
        ready = [t for t in self.trains
                 if t.state == "stopped" and not t.at_last_stop
                 and self.tick >= t.dwell_end]
        for train in sorted(ready,
                            key=lambda t: (-t.priority, t.dwell_end, t.name)):
            here = self.station_of(train)
            line = self.line_of(train)
            reason = self.hold_reason(train, line)
            if reason:
                self.record_blocked(train, f"held at {here.name}: {reason}")
                continue
            here.release()
            train.state = "moving"
            train.due = self.tick + line.ticks
            line.trains.append(train)
            line.last_entry = self.tick
            line.trips += 1
            self.progressed(train)
            self.record(train, f"leaves {here.name} for "
                               f"{train.stops[train.index + 1]}")

    def hold_reason(self, train, line):
        if line.is_closed(self.tick):
            return "line closed"
        origin = train.stops[train.index]
        directions = {other.stops[other.index] for other in line.trains}
        if directions - {origin}:
            return "oncoming train"
        if origin in directions and self.tick - line.last_entry < self.network.gap:
            return "train ahead"
        return None


# -------------------------------------------------------------------- report

def train_status(network, train):
    if train.arrived is not None:
        travel = sum(network.line_between(a, b).ticks
                     for a, b in zip(train.stops, train.stops[1:]))
        ideal = train.start + travel + sum(train.dwells[:-1])
        return f"arrived {train.arrived}, {train.arrived - ideal} late"
    if train.state == "waiting":
        return "not started"
    if train.state == "stopped":
        return f"at {train.stops[train.index]}"
    return f"between {train.stops[train.index]} and {train.stops[train.index + 1]}"


def report(network, log):
    out = ["log", *log, "trains"]
    out += [f"  {t.name}: {train_status(network, t)}"
            for t in network.trains.values()]
    out.append("stations")
    out += [f"  {s.name}: {s.peak} of {s.platforms}"
            for s in network.stations.values()]
    out.append("lines")
    out += [f"  {x.a}-{x.b}: {x.trips} trips, busy {x.busy}"
            for x in network.lines.values()]
    return out


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    network, errors = read_network(sys.stdin.read())
    simulation = Simulation(network)
    simulation.run()
    print("\n".join(errors + report(network, simulation.log)))


if __name__ == "__main__":
    main()
