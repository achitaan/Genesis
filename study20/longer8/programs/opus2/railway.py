"""Simulate trains on a network of stations and single-track lines."""

import re
import sys

DEFAULT_GAP = 2
DEFAULT_LIMIT = 1000


class InputError(Exception):
    """An error to be reported for the current input line."""


# --- The network ----------------------------------------------------------


class Station:
    def __init__(self, name, platforms):
        self.name = name
        self.platforms = platforms
        self.in_use = 0
        self.most_in_use = 0

    def take_platform(self):
        """Occupy a platform; return False if none is free."""
        if self.in_use == self.platforms:
            return False
        self.in_use += 1
        self.most_in_use = max(self.most_in_use, self.in_use)
        return True

    def free_platform(self):
        self.in_use -= 1


class Line:
    def __init__(self, first, second, ticks):
        self.first = first
        self.second = second
        self.ticks = ticks
        self.closures = []  # (from, to), both included
        self.trains_towards = {first: 0, second: 0}
        self.last_entry = None
        self.trips = 0
        self.busy = 0

    def obstacle(self, origin, target, tick, gap):
        """Return why a train may not enter now, or None if it may."""
        if any(start <= tick <= end for start, end in self.closures):
            return "line closed"
        if self.trains_towards[origin]:
            return "oncoming train"
        if self.trains_towards[target] and tick - self.last_entry < gap:
            return "train ahead"
        return None

    def occupied(self):
        return any(self.trains_towards.values())

    def enter(self, target, tick):
        self.trains_towards[target] += 1
        self.last_entry = tick
        self.trips += 1

    def leave(self, target):
        self.trains_towards[target] -= 1


WAITING, STANDING, TRAVELLING, REMOVED = (
    "waiting", "standing", "travelling", "removed")


class Train:
    def __init__(self, name, start, priority, stops, lines):
        self.name = name
        self.start = start
        self.priority = priority
        self.stops = stops  # (station, dwell time)
        self.lines = lines  # lines[i] joins stops[i] and stops[i + 1]
        self.state = WAITING
        self.stop = 0  # index of the current stop, or the next if travelling
        # The tick when the current state is due to end: the start, the end of
        # the dwell time or the arrival.
        self.due = start
        self.obstacle_logged = False
        self.arrived = None  # tick of arrival at the last stop

    @property
    def station(self):
        return self.stops[self.stop][0]

    @property
    def next_station(self):
        return self.stops[self.stop + 1][0]

    @property
    def at_last_stop(self):
        return self.stop == len(self.stops) - 1

    def ideal_arrival(self):
        dwelling = sum(dwell for _, dwell in self.stops[:-1])
        return self.start + dwelling + sum(line.ticks for line in self.lines)

    def stand(self, tick):
        """Begin the dwell time at the current stop."""
        self.state = STANDING
        self.due = tick + self.stops[self.stop][1]
        self.obstacle_logged = False
        if self.at_last_stop:
            self.arrived = tick

    def depart(self, tick):
        self.state = TRAVELLING
        self.due = tick + self.lines[self.stop].ticks
        self.stop += 1
        self.obstacle_logged = False

    def status(self):
        if self.arrived is not None:
            late = self.arrived - self.ideal_arrival()
            return f"arrived {self.arrived}, {late} late"
        if self.state == WAITING:
            return "not started"
        if self.state == STANDING:
            return f"at {self.station.name}"
        origin = self.stops[self.stop - 1][0]
        return f"between {origin.name} and {self.station.name}"


class Network:
    def __init__(self):
        self.stations = {}
        self.lines = []
        self.lines_by_ends = {}  # both (A, B) and (B, A), by name
        self.trains = {}
        self.gap = DEFAULT_GAP
        self.limit = DEFAULT_LIMIT

    def add_station(self, name, platforms):
        if name in self.stations:
            raise InputError(f"station {name} already exists")
        self.stations[name] = Station(name, platforms)

    def add_line(self, first, second, ticks):
        ends = self.find_station(first), self.find_station(second)
        if first == second:
            raise InputError("stations must differ")
        if (first, second) in self.lines_by_ends:
            raise InputError(f"line from {first} to {second} already exists")
        line = Line(*ends, ticks)
        self.lines.append(line)
        self.lines_by_ends[first, second] = line
        self.lines_by_ends[second, first] = line

    def add_train(self, name, start, priority, *stops):
        if name in self.trains:
            raise InputError(f"train {name} already exists")
        route = [(self.find_station(stop), dwell) for stop, dwell in stops]
        names = [stop for stop, _ in stops]
        lines = [self.find_line(a, b) for a, b in zip(names, names[1:])]
        self.trains[name] = Train(name, start, priority, route, lines)

    def close_line(self, first, second, start, end):
        self.find_station(first)
        self.find_station(second)
        line = self.find_line(first, second)
        if end < start:
            raise InputError("closure ends before it starts")
        line.closures.append((start, end))

    def set_gap(self, gap):
        self.gap = gap

    def set_limit(self, limit):
        self.limit = limit

    def find_station(self, name):
        if name not in self.stations:
            raise InputError(f"unknown station {name}")
        return self.stations[name]

    def find_line(self, first, second):
        if (first, second) not in self.lines_by_ends:
            raise InputError(f"no line from {first} to {second}")
        return self.lines_by_ends[first, second]


# --- Reading the input ----------------------------------------------------
#
# A field reader turns a field into its value or raises ValueError.


def number(low, high):
    def read(field):
        if not re.fullmatch("[0-9]+", field):
            raise ValueError
        value = int(field)
        if not low <= value <= high:
            raise ValueError
        return value
    return read


def name(field):
    if not re.fullmatch("[A-Za-z][A-Za-z0-9]*", field):
        raise ValueError
    return field


def stop(field):
    station, slash, dwell = field.partition("/")
    return name(station), number(1, 99)(dwell) if slash else 1


tick_number = number(0, 9999)

# command: (field readers, whether the last may be repeated, action)
COMMANDS = {
    "station": ([name, number(1, 9)], False, Network.add_station),
    "line": ([name, name, number(1, 99)], False, Network.add_line),
    "train": ([name, tick_number, number(1, 9), stop, stop], True,
              Network.add_train),
    "close": ([name, name, tick_number, tick_number], False,
              Network.close_line),
    "gap": ([number(1, 99)], False, Network.set_gap),
    "limit": ([number(1, 99999)], False, Network.set_limit),
}


def execute(network, words):
    command, *fields = words
    if command not in COMMANDS:
        raise InputError(f"unknown command {command}")
    readers, repeat_last, action = COMMANDS[command]
    extra = len(fields) - len(readers)
    if extra < 0 or (extra > 0 and not repeat_last):
        raise InputError("wrong number of fields")
    values = []
    for reader, field in zip(readers + readers[-1:] * extra, fields):
        try:
            values.append(reader(field))
        except ValueError:
            raise InputError(f"bad field {field}") from None
    action(network, *values)


def read_network(text):
    """Return the network described by text and the error messages."""
    network = Network()
    errors = []
    for line_number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            execute(network, words)
        except InputError as error:
            errors.append(f"line {line_number}: {error}")
    return network, errors


# --- Simulation -----------------------------------------------------------


def by_due_time(train):
    return train.due, -train.priority, train.name


def by_priority(train):
    return -train.priority, train.due, train.name


class Simulation:
    def __init__(self, network):
        self.network = network
        self.trains = list(network.trains.values())  # not yet removed
        self.tick = 0
        self.progress = False  # whether any train moved in this tick
        self.log = []

    def run(self):
        """Simulate to the end and return the log lines."""
        if not self.trains:
            return ["  no trains"]
        while True:
            self.run_tick()
            ending = self.ending()
            if ending:
                self.log.append(f"  {self.tick} {ending}")
                return self.log
            self.tick += 1

    def run_tick(self):
        self.progress = False
        self.remove_finished()
        for train in self.due_trains(TRAVELLING, by_due_time):
            self.try_arrive(train)
        for train in self.due_trains(WAITING, by_due_time):
            self.try_start(train)
        for train in self.due_trains(STANDING, by_priority):
            if not train.at_last_stop:
                self.try_leave(train)
        for line in self.network.lines:
            if line.occupied():
                line.busy += 1

    def due_trains(self, state, order):
        return sorted((train for train in self.trains
                       if train.state == state and train.due <= self.tick),
                      key=order)

    def remove_finished(self):
        for train in self.due_trains(STANDING, by_due_time):
            if train.at_last_stop:
                train.station.free_platform()
                train.state = REMOVED
                self.trains.remove(train)
                self.progress = True

    def try_arrive(self, train):
        station = train.station
        if not station.take_platform():
            self.report_obstacle(train, f"waits outside {station.name}")
            return
        train.lines[train.stop - 1].leave(station)
        train.stand(self.tick)
        self.report_move(train, f"arrives at {station.name}")

    def try_start(self, train):
        station = train.station
        if not station.take_platform():
            self.report_obstacle(train, f"cannot start at {station.name}")
            return
        train.stand(self.tick)
        self.report_move(train, f"starts at {station.name}")

    def try_leave(self, train):
        origin, target = train.station, train.next_station
        line = train.lines[train.stop]
        reason = line.obstacle(origin, target, self.tick, self.network.gap)
        if reason:
            self.report_obstacle(train, f"held at {origin.name}: {reason}")
            return
        origin.free_platform()
        line.enter(target, self.tick)
        train.depart(self.tick)
        self.report_move(train, f"leaves {origin.name} for {target.name}")

    def report_move(self, train, message):
        self.progress = True
        self.write(train, message)

    def report_obstacle(self, train, message):
        """Log the message unless this step of the train was logged before."""
        if not train.obstacle_logged:
            train.obstacle_logged = True
            self.write(train, message)

    def write(self, train, message):
        self.log.append(f"  {self.tick} {train.name} {message}")

    def ending(self):
        if not self.trains:
            return "all trains done"
        if not self.progress and not self.change_ahead():
            return "gridlock"
        if self.tick == self.network.limit:
            return "time limit"
        return None

    def change_ahead(self):
        """Tell whether time alone may still allow a train to move."""
        if any(train.due > self.tick for train in self.trains):
            return True
        for line in self.network.lines:
            if any(end >= self.tick for _, end in line.closures):
                return True
            if (line.occupied()
                    and self.tick - line.last_entry < self.network.gap):
                return True
        return False


def report(network, log):
    yield "log"
    yield from log
    yield "trains"
    for train in network.trains.values():
        yield f"  {train.name}: {train.status()}"
    yield "stations"
    for station in network.stations.values():
        yield f"  {station.name}: {station.most_in_use} of {station.platforms}"
    yield "lines"
    for line in network.lines:
        yield (f"  {line.first.name}-{line.second.name}: "
               f"{line.trips} trips, busy {line.busy}")


def main():
    sys.set_int_max_str_digits(0)
    network, errors = read_network(sys.stdin.read())
    for error in errors:
        print(error)
    log = Simulation(network).run()
    for line in report(network, log):
        print(line)


if __name__ == "__main__":
    main()
