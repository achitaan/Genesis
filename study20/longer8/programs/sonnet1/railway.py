"""Simulate trains on a network of stations and single-track lines.

The input is first loaded into a Network (reporting errors), then run by a
Simulation, and finally summarised.
"""
import re
import sys
from dataclasses import dataclass, field

DEFAULT_GAP = 2
DEFAULT_LIMIT = 1000


class CommandError(Exception):
    """An input line is invalid; it changes nothing."""


# --- model -----------------------------------------------------------------

@dataclass
class Station:
    name: str
    platforms: int
    occupied: int = 0
    peak: int = 0

    def has_free_platform(self):
        return self.occupied < self.platforms

    def occupy(self):
        self.occupied += 1
        self.peak = max(self.peak, self.occupied)


@dataclass
class Line:
    first: str
    second: str
    ticks: int
    closures: list = field(default_factory=list)  # (from, to), inclusive
    trains: list = field(default_factory=list)    # trains now on the line
    last_entry: int = 0
    trips: int = 0
    busy: int = 0

    def is_closed(self, tick):
        return any(start <= tick <= end for start, end in self.closures)


@dataclass
class Train:
    name: str
    start: int
    priority: int
    stops: list  # (station name, dwell)
    state: str = "waiting"  # waiting -> (at <-> running) -> removed
    index: int = 0          # current stop, or the stop last left
    since: int = 0          # tick at which the platform was taken
    due: int = 0            # tick at which the line has been run
    reported: bool = False  # "cannot go on" already logged
    arrived: int = None     # arrival tick at the last stop

    @property
    def station(self):
        return self.stops[self.index][0]

    @property
    def next_station(self):
        return self.stops[self.index + 1][0]

    @property
    def dwell_end(self):
        return self.since + self.stops[self.index][1]

    @property
    def at_last_stop(self):
        return self.index == len(self.stops) - 1


class Network:
    def __init__(self):
        self.stations = {}
        self.lines = {}   # frozenset of the two names -> Line
        self.trains = {}
        self.gap = DEFAULT_GAP
        self.limit = DEFAULT_LIMIT

    def line_between(self, a, b):
        return self.lines.get(frozenset((a, b)))


# --- loading ---------------------------------------------------------------

def name_field(text):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", text):
        raise ValueError
    return text


def number_field(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError
        return int(text)
    return parse


def stop_field(text):
    name, slash, dwell = text.partition("/")
    return name_field(name), number_field(1, 99)(dwell) if slash else 1


def add_station(network, name, platforms):
    if name in network.stations:
        raise CommandError(f"station {name} already exists")
    network.stations[name] = Station(name, platforms)


def require_stations(network, *names):
    for name in names:
        if name not in network.stations:
            raise CommandError(f"unknown station {name}")


def add_line(network, a, b, ticks):
    require_stations(network, a, b)
    if a == b:
        raise CommandError("stations must differ")
    if network.line_between(a, b):
        raise CommandError(f"line from {a} to {b} already exists")
    network.lines[frozenset((a, b))] = Line(a, b, ticks)


def add_train(network, name, start, priority, *stops):
    if name in network.trains:
        raise CommandError(f"train {name} already exists")
    require_stations(network, *(station for station, _ in stops))
    for (a, _), (b, _) in zip(stops, stops[1:]):
        if not network.line_between(a, b):
            raise CommandError(f"no line from {a} to {b}")
    network.trains[name] = Train(name, start, priority, list(stops))


def add_closure(network, a, b, start, end):
    require_stations(network, a, b)
    line = network.line_between(a, b)
    if not line:
        raise CommandError(f"no line from {a} to {b}")
    if end < start:
        raise CommandError("closure ends before it starts")
    line.closures.append((start, end))


def set_gap(network, gap):
    network.gap = gap


def set_limit(network, limit):
    network.limit = limit


# command -> (field parsers, parser for any further fields, handler)
COMMANDS = {
    "station": ((name_field, number_field(1, 9)), None, add_station),
    "line": ((name_field, name_field, number_field(1, 99)), None, add_line),
    "train": ((name_field, number_field(0, 9999), number_field(1, 9),
               stop_field, stop_field), stop_field, add_train),
    "close": ((name_field, name_field, number_field(0, 9999),
               number_field(0, 9999)), None, add_closure),
    "gap": ((number_field(1, 99),), None, set_gap),
    "limit": ((number_field(1, 99999),), None, set_limit),
}


def execute(network, words):
    command, *fields = words
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    parsers, extra, handler = COMMANDS[command]
    if len(fields) < len(parsers) or (not extra and len(fields) > len(parsers)):
        raise CommandError("wrong number of fields")
    parsers = list(parsers) + [extra] * (len(fields) - len(parsers))
    values = []
    for text, parse in zip(fields, parsers):
        try:
            values.append(parse(text))
        except ValueError:
            raise CommandError(f"bad field {text}") from None
    handler(network, *values)


# --- simulation ------------------------------------------------------------

class Simulation:
    def __init__(self, network):
        self.network = network
        self.trains = list(network.trains.values())
        self.log = []
        self.tick = 0
        self.moved = False  # anything removed, arrived, started or left

    def run(self):
        if not self.trains:
            self.log.append("  no trains")
            return
        while True:
            self.moved = False
            self._remove_finished()
            self._arrive()
            self._start()
            self._depart()
            self._count_busy()
            ending = self._ending()
            if ending:
                self.log.append(f"  {self.tick} {ending}")
                return
            self.tick += 1

    def _report(self, train, message):
        self.log.append(f"  {self.tick} {train.name} {message}")

    def _report_once(self, train, message):
        if not train.reported:
            train.reported = True
            self._report(train, message)

    def _in_state(self, state):
        return [t for t in self.trains if t.state == state]

    def _take_platform(self, train):
        train.state = "at"
        train.since = self.tick
        train.reported = False
        self.network.stations[train.station].occupy()
        self.moved = True

    def _remove_finished(self):
        for train in self._in_state("at"):
            if train.at_last_stop and self.tick >= train.dwell_end:
                train.state = "removed"
                self.network.stations[train.station].occupied -= 1
                self.moved = True

    def _arrive(self):
        due = [t for t in self._in_state("running") if t.due <= self.tick]
        for train in sorted(due, key=lambda t: (t.due, -t.priority, t.name)):
            station = self.network.stations[train.next_station]
            if not station.has_free_platform():
                self._report_once(train, f"waits outside {station.name}")
                continue
            self.network.line_between(
                train.station, train.next_station).trains.remove(train)
            train.index += 1
            self._take_platform(train)
            if train.at_last_stop:
                train.arrived = self.tick
            self._report(train, f"arrives at {station.name}")

    def _start(self):
        ready = [t for t in self._in_state("waiting") if t.start <= self.tick]
        for train in sorted(ready,
                            key=lambda t: (t.start, -t.priority, t.name)):
            if self.network.stations[train.station].has_free_platform():
                self._take_platform(train)
                self._report(train, f"starts at {train.station}")
            else:
                self._report_once(train, f"cannot start at {train.station}")

    def _depart(self):
        ready = [t for t in self._in_state("at")
                 if not t.at_last_stop and self.tick >= t.dwell_end]
        for train in sorted(ready,
                            key=lambda t: (-t.priority, t.dwell_end, t.name)):
            origin, target = train.station, train.next_station
            line = self.network.line_between(origin, target)
            reason = self._hold_reason(line, origin)
            if reason:
                self._report_once(train, f"held at {origin}: {reason}")
                continue
            self.network.stations[origin].occupied -= 1
            train.state = "running"
            train.due = self.tick + line.ticks
            train.reported = False
            line.trains.append(train)
            line.last_entry = self.tick
            line.trips += 1
            self.moved = True
            self._report(train, f"leaves {origin} for {target}")

    def _hold_reason(self, line, origin):
        if line.is_closed(self.tick):
            return "line closed"
        if any(t.station != origin for t in line.trains):
            return "oncoming train"
        if line.trains and self.tick - line.last_entry < self.network.gap:
            return "train ahead"
        return None

    def _count_busy(self):
        for line in self.network.lines.values():
            if line.trains:
                line.busy += 1

    def _ending(self):
        if all(t.state == "removed" for t in self.trains):
            return "all trains done"
        if not self.moved and not self._something_ahead():
            return "gridlock"
        if self.tick == self.network.limit:
            return "time limit"
        return None

    def _something_ahead(self):
        tick = self.tick
        for train in self.trains:
            upcoming = {"waiting": train.start, "running": train.due}
            if train.state in upcoming and upcoming[train.state] > tick:
                return True
            if train.state == "at" and train.dwell_end > tick:
                return True
        return any(
            any(end >= tick for _, end in line.closures)
            or (line.trains and tick - line.last_entry < self.network.gap)
            for line in self.network.lines.values())


# --- summary ---------------------------------------------------------------

def unobstructed_arrival(network, train):
    running = sum(network.line_between(a, b).ticks
                  for (a, _), (b, _) in zip(train.stops, train.stops[1:]))
    return train.start + running + sum(d for _, d in train.stops[:-1])


def train_status(network, train):
    if train.arrived is not None:
        late = train.arrived - unobstructed_arrival(network, train)
        return f"arrived {train.arrived}, {late} late"
    if train.state == "waiting":
        return "not started"
    if train.state == "at":
        return f"at {train.station}"
    return f"between {train.station} and {train.next_station}"


def summary(network):
    yield "trains"
    for train in network.trains.values():
        yield f"  {train.name}: {train_status(network, train)}"
    yield "stations"
    for station in network.stations.values():
        yield f"  {station.name}: {station.peak} of {station.platforms}"
    yield "lines"
    for line in network.lines.values():
        yield (f"  {line.first}-{line.second}: "
               f"{line.trips} trips, busy {line.busy}")


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    network = Network()
    for number, text in enumerate(sys.stdin.read().split("\n"), 1):
        words = [w for w in text.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            execute(network, words)
        except CommandError as error:
            print(f"line {number}: {error}")
    simulation = Simulation(network)
    simulation.run()
    print("log", *simulation.log, *summary(network), sep="\n")


if __name__ == "__main__":
    main()
