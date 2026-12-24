"""Simulate trains on a network of stations and single-track lines."""
import re
import sys
from dataclasses import dataclass, field

DEFAULT_GAP = 2
DEFAULT_LIMIT = 1000
NAME = r"[A-Za-z][A-Za-z0-9]*"


class InputError(Exception):
    """An error in one input line; the text is the message to print."""


# ---------------------------------------------------------------- network

@dataclass
class Station:
    name: str
    platforms: int
    occupied: int = 0
    most_occupied: int = 0

    def has_free_platform(self):
        return self.occupied < self.platforms

    def take_platform(self):
        self.occupied += 1
        self.most_occupied = max(self.most_occupied, self.occupied)

    def free_platform(self):
        self.occupied -= 1


@dataclass
class Line:
    ends: tuple  # station names as typed
    ticks: int
    closures: list = field(default_factory=list)  # (first tick, last tick)
    trains: int = 0  # trains on the line, all in the same direction
    heading: str = ""  # station these trains go to
    last_entry: int = 0  # only meaningful while there are trains
    trips: int = 0
    busy: int = 0

    def obstacle(self, tick, destination, gap):
        """Return why no train may enter towards destination now, or None."""
        if any(first <= tick <= last for first, last in self.closures):
            return "line closed"
        if self.trains and self.heading != destination:
            return "oncoming train"
        if self.entered_recently(tick, gap):
            return "train ahead"
        return None

    def entered_recently(self, tick, gap):
        return self.trains > 0 and tick - self.last_entry < gap

    def enter(self, tick, destination):
        self.trains += 1
        self.heading = destination
        self.last_entry = tick
        self.trips += 1

    def leave(self):
        self.trains -= 1


@dataclass
class Stop:
    station: Station
    dwell: int


# States of a train
WAITING, STANDING, TRAVELLING, REMOVED = "waiting", "standing", "travelling", "removed"


@dataclass
class Train:
    name: str
    start: int
    priority: int
    stops: list
    lines: list  # lines[i] connects stops[i] and stops[i + 1]
    state: str = WAITING
    position: int = 0  # index of the current stop, or of the last one left
    # The tick the current state should end: the start, the end of the dwell
    # time or the arrival at the next station.
    due: int = 0
    arrival: int = 0  # tick of the latest arrival
    delay_logged: bool = False  # for the current arrival, start or departure

    def __post_init__(self):
        self.due = self.start

    @property
    def stop(self):
        return self.stops[self.position]

    @property
    def next_stop(self):
        return self.stops[self.position + 1]

    @property
    def line(self):
        return self.lines[self.position]

    def at_last_stop(self):
        return self.position == len(self.stops) - 1

    def change_state(self, state, due):
        self.state = state
        self.due = due
        self.delay_logged = False

    def stand(self, tick):
        """Take a platform at the current stop."""
        self.stop.station.take_platform()
        self.arrival = tick
        self.change_state(STANDING, tick + self.stop.dwell)

    def ideal_arrival(self):
        return (self.start + sum(line.ticks for line in self.lines)
                + sum(stop.dwell for stop in self.stops[:-1]))

    def status(self):
        if self.state == WAITING:
            return "not started"
        if self.state == TRAVELLING:
            return f"between {self.stop.station.name} and {self.next_stop.station.name}"
        if self.at_last_stop():
            return f"arrived {self.arrival}, {self.arrival - self.ideal_arrival()} late"
        return f"at {self.stop.station.name}"


class Network:
    def __init__(self):
        self.stations = {}
        self.lines = {}  # by the frozenset of both station names
        self.trains = {}
        self.gap = DEFAULT_GAP
        self.limit = DEFAULT_LIMIT

    def line_between(self, a, b):
        return self.lines.get(frozenset((a, b)))


# ---------------------------------------------------------------- input

def number_field(low, high):
    def parse(text):
        match = re.fullmatch(r"0*([0-9]{1,6})", text)
        if match and low <= int(match[1]) <= high:
            return int(match[1])
        raise ValueError(text)
    return parse


def name_field(text):
    if not re.fullmatch(NAME, text):
        raise ValueError(text)
    return text


def stop_field(text):
    """Parse NAME or NAME/D into a pair of name and dwell time."""
    name, slash, dwell = text.partition("/")
    return name_field(name), number_field(1, 99)(dwell) if slash else 1


TICK = number_field(0, 9999)


class NetworkReader:
    """Builds a network from command lines."""

    # Field parsers of each command; the last one of train may be repeated.
    FIELDS = {
        "station": [name_field, number_field(1, 9)],
        "line": [name_field, name_field, number_field(1, 99)],
        "train": [name_field, TICK, number_field(1, 9), stop_field, stop_field],
        "close": [name_field, name_field, TICK, TICK],
        "gap": [number_field(1, 99)],
        "limit": [number_field(1, 99999)],
    }

    def __init__(self):
        self.network = Network()

    def read_line(self, text):
        command, *words = text.split()
        if command not in self.FIELDS:
            raise InputError(f"unknown command {command}")
        parsers = self.FIELDS[command]
        if command == "train" and len(words) > len(parsers):
            parsers = parsers + [stop_field] * (len(words) - len(parsers))
        if len(words) != len(parsers):
            raise InputError("wrong number of fields")
        values = []
        for parse, word in zip(parsers, words):
            try:
                values.append(parse(word))
            except ValueError:
                raise InputError(f"bad field {word}") from None
        getattr(self, f"_add_{command}")(*values)

    def _require_stations(self, *names):
        for name in names:
            if name not in self.network.stations:
                raise InputError(f"unknown station {name}")

    def _require_line(self, a, b):
        line = self.network.line_between(a, b)
        if line is None:
            raise InputError(f"no line from {a} to {b}")
        return line

    def _add_station(self, name, platforms):
        if name in self.network.stations:
            raise InputError(f"station {name} already exists")
        self.network.stations[name] = Station(name, platforms)

    def _add_line(self, a, b, ticks):
        self._require_stations(a, b)
        if a == b:
            raise InputError("stations must differ")
        if self.network.line_between(a, b):
            raise InputError(f"line from {a} to {b} already exists")
        self.network.lines[frozenset((a, b))] = Line((a, b), ticks)

    def _add_train(self, name, start, priority, *stops):
        if name in self.network.trains:
            raise InputError(f"train {name} already exists")
        names = [station for station, _ in stops]
        self._require_stations(*names)
        lines = [self._require_line(a, b) for a, b in zip(names, names[1:])]
        stops = [Stop(self.network.stations[station], dwell) for station, dwell in stops]
        self.network.trains[name] = Train(name, start, priority, stops, lines)

    def _add_close(self, a, b, first, last):
        self._require_stations(a, b)
        line = self._require_line(a, b)
        if last < first:
            raise InputError("closure ends before it starts")
        line.closures.append((first, last))

    def _add_gap(self, ticks):
        self.network.gap = ticks

    def _add_limit(self, tick):
        self.network.limit = tick


# ---------------------------------------------------------------- simulation

class Simulation:
    def __init__(self, network):
        self.gap = network.gap
        self.limit = network.limit
        self.trains = list(network.trains.values())
        self.lines = list(network.lines.values())
        self.last_closed_tick = max(
            (last for line in self.lines for _, last in line.closures), default=-1)
        self.tick = 0
        self.progress = False  # whether any train moved in this tick
        self.log = []

    def run(self):
        """Run to the end and return the log lines."""
        if not self.trains:
            return ["  no trains"]
        while True:
            self.progress = False
            self._remove_finished_trains()
            self._let_trains_arrive()
            self._let_trains_start()
            self._let_trains_leave()
            self._count_busy_lines()
            ending = self._ending()
            if ending:
                self.log.append(f"  {self.tick} {ending}")
                return self.log
            self.tick += 1

    def _due_trains(self, state, order):
        due = [train for train in self.trains
               if train.state == state and train.due <= self.tick]
        return sorted(due, key=order)

    def _report(self, train, message):
        self.log.append(f"  {self.tick} {train.name} {message}")

    def _report_move(self, train, message):
        self.progress = True
        self._report(train, message)

    def _report_delay(self, train, message):
        if not train.delay_logged:
            train.delay_logged = True
            self._report(train, message)

    def _remove_finished_trains(self):
        for train in self.trains:
            if (train.state == STANDING and train.at_last_stop()
                    and train.due <= self.tick):
                train.stop.station.free_platform()
                train.change_state(REMOVED, self.tick)
                self.progress = True

    def _let_trains_arrive(self):
        for train in self._due_trains(TRAVELLING, by_due_tick):
            station = train.next_stop.station
            if station.has_free_platform():
                train.line.leave()
                train.position += 1
                train.stand(self.tick)
                self._report_move(train, f"arrives at {station.name}")
            else:
                self._report_delay(train, f"waits outside {station.name}")

    def _let_trains_start(self):
        for train in self._due_trains(WAITING, by_due_tick):
            station = train.stop.station
            if station.has_free_platform():
                train.stand(self.tick)
                self._report_move(train, f"starts at {station.name}")
            else:
                self._report_delay(train, f"cannot start at {station.name}")

    def _let_trains_leave(self):
        for train in self._due_trains(STANDING, by_priority):
            if train.at_last_stop():
                continue
            station, line = train.stop.station, train.line
            destination = train.next_stop.station.name
            obstacle = line.obstacle(self.tick, destination, self.gap)
            if obstacle:
                self._report_delay(train, f"held at {station.name}: {obstacle}")
            else:
                station.free_platform()
                line.enter(self.tick, destination)
                train.change_state(TRAVELLING, self.tick + line.ticks)
                self._report_move(train, f"leaves {station.name} for {destination}")

    def _count_busy_lines(self):
        for line in self.lines:
            if line.trains:
                line.busy += 1

    def _ending(self):
        """Return how the simulation ends after this tick, or None."""
        if all(train.state == REMOVED for train in self.trains):
            return "all trains done"
        if not self.progress and not self._change_lies_ahead():
            return "gridlock"
        if self.tick == self.limit:
            return "time limit"
        return None

    def _change_lies_ahead(self):
        return (self.last_closed_tick >= self.tick
                or any(train.due > self.tick for train in self.trains)
                or any(line.entered_recently(self.tick, self.gap) for line in self.lines))


def by_due_tick(train):
    return train.due, -train.priority, train.name


def by_priority(train):
    return -train.priority, train.due, train.name


# ---------------------------------------------------------------- program

def read_network(text):
    """Return the network and the error lines."""
    reader = NetworkReader()
    errors = []
    for number, line in enumerate(text.split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            reader.read_line(line)
        except InputError as error:
            errors.append(f"line {number}: {error}")
    return reader.network, errors


def summary_lines(network):
    yield "trains"
    for train in network.trains.values():
        yield f"  {train.name}: {train.status()}"
    yield "stations"
    for station in network.stations.values():
        yield f"  {station.name}: {station.most_occupied} of {station.platforms}"
    yield "lines"
    for line in network.lines.values():
        yield f"  {'-'.join(line.ends)}: {line.trips} trips, busy {line.busy}"


def main():
    network, errors = read_network(sys.stdin.read())
    log = Simulation(network).run()
    print("\n".join([*errors, "log", *log, *summary_lines(network)]))


if __name__ == "__main__":
    main()
