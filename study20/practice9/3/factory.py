"""Discrete-event simulation of a production line.

Every machine, source and repair crew is a generator that yields what it is
waiting for; a small kernel resumes it when that has happened.  The input is an
INI-like description followed by a [script] section of commands.
"""

import heapq
import re
import sys
from collections import defaultdict, deque
from contextlib import contextmanager
from itertools import chain, count, repeat
from operator import attrgetter
from statistics import fmean, median


class ConfigError(Exception):
    pass


# --- kernel ------------------------------------------------------------------


class Delay:
    """Yielded by a process to sleep for some time."""

    __slots__ = ("time",)

    def __init__(self, time):
        self.time = time


class Get:
    """Yielded to take an item from a store; the item is the result."""

    __slots__ = ("store",)

    def __init__(self, store):
        self.store = store


class Put:
    """Yielded to add an item to a store, waiting while it is full."""

    __slots__ = ("store", "item")

    def __init__(self, store, item):
        self.store = store
        self.item = item


class Kernel:
    def __init__(self):
        self.now = 0
        self.agenda = []
        self.ticket = count()

    def start(self, process, delay=0):
        self.schedule(process, None, delay)

    def schedule(self, process, value=None, delay=0):
        heapq.heappush(self.agenda, (self.now + delay, next(self.ticket), process, value))

    def run_until(self, limit):
        while self.agenda and self.agenda[0][0] <= limit:
            self.now, _, process, value = heapq.heappop(self.agenda)
            try:
                request = process.send(value)
            except StopIteration:
                continue
            match request:
                case Delay(time=time):
                    self.schedule(process, None, time)
                case Get(store=store):
                    store.getters.append(process)
                    self.settle(store)
                case Put(store=store, item=item):
                    store.putters.append((process, item))
                    self.settle(store)
        self.now = limit

    def settle(self, store):
        """Match waiting producers and consumers until nothing more fits."""
        moved = True
        while moved:
            moved = False
            if store.putters and len(store.items) < store.capacity:
                process, item = store.putters.popleft()
                store.record(self.now)
                store.items.append(item)
                self.schedule(process)
                moved = True
            if store.getters and store.items:
                process = store.getters.popleft()
                store.record(self.now)
                self.schedule(process, store.items.popleft())
                moved = True


class Store:
    """A first-in first-out buffer that keeps its time-weighted level."""

    def __init__(self, name, capacity=float("inf")):
        self.name = name
        self.capacity = capacity
        self.items = deque()
        self.getters = deque()
        self.putters = deque()
        self.area = 0
        self.peak = 0
        self.changed = 0

    def record(self, now):
        self.area += len(self.items) * (now - self.changed)
        self.peak = max(self.peak, len(self.items))
        self.changed = now

    def average(self, now):
        self.record(now)
        return self.area / now if now else 0


# --- the plant ---------------------------------------------------------------


class Part:
    __slots__ = ("number", "kind", "born", "finished", "rework")

    def __init__(self, number, kind, born):
        self.number = number
        self.kind = kind
        self.born = born
        self.finished = None
        self.rework = 0

    def __str__(self):
        return f"{self.kind}#{self.number}"

    @property
    def lead_time(self):
        return self.finished - self.born


class Station:
    def __init__(self, name, times, buffer, workers, reject_every, setup):
        self.name = name
        self.times = times                  # kind (or '*') -> minutes
        self.queue = Store(name, buffer)
        self.workers = workers
        self.reject_every = reject_every
        self.setup = setup
        self.done = 0
        self.rejected = 0
        self.down_until = 0
        self.spent = defaultdict(int)       # state -> minutes

    def time_for(self, part):
        return self.times.get(part.kind, self.times.get("*"))


class Plant:
    def __init__(self, stations, sources):
        self.kernel = Kernel()
        self.stations = stations
        self.sources = sources
        self.shipped = []
        self.scrapped = []
        self.numbers = count(1)
        self.tracing = False
        self.downtimes = []
        for source in sources:
            self.kernel.start(self.release(**source))
        following = [s.queue for s in stations[1:]] + [None]
        for station, target in zip(stations, following):
            for _ in repeat(None, station.workers):
                self.kernel.start(self.operate(station, target))

    def trace(self, text):
        if self.tracing:
            print(f"{self.kernel.now:>6} {text}")

    @contextmanager
    def timed(self, station, state):
        """Charge the time spent in the block to a state of the station."""
        begin = self.kernel.now
        yield
        station.spent[state] += self.kernel.now - begin

    def release(self, kind, every, first, limit):
        """Source process: a new part at regular intervals."""
        yield Delay(first)
        for _ in range(limit) if limit else count():
            part = Part(next(self.numbers), kind, self.kernel.now)
            self.trace(f"{part} released")
            yield Put(self.stations[0].queue, part)
            yield Delay(every)

    def operate(self, station, target):
        """Machine process: fetch, set up, work, inspect, pass on."""
        last_kind = None
        while True:
            with self.timed(station, "starved"):
                part = yield Get(station.queue)
            if station.setup and last_kind not in (None, part.kind):
                with self.timed(station, "setup"):
                    yield Delay(station.setup)
            last_kind = part.kind
            left = station.time_for(part)
            self.trace(f"{station.name} starts {part}")
            while left:
                if station.down_until > self.kernel.now:
                    with self.timed(station, "down"):
                        yield Delay(station.down_until - self.kernel.now)
                    continue
                with self.timed(station, "busy"):
                    yield Delay(1)
                left -= 1
            station.done += 1
            if station.reject_every and station.done % station.reject_every == 0:
                station.rejected += 1
                if part.rework:
                    self.trace(f"{station.name} scraps {part}")
                    self.scrapped.append(part)
                    continue
                part.rework += 1
                self.trace(f"{station.name} sends {part} back")
                # a helper process carries it, so the machine cannot deadlock
                self.kernel.start(self.carry(part, station.queue))
                continue
            if target is None:
                part.finished = self.kernel.now
                self.shipped.append(part)
                self.trace(f"{part} shipped after {part.lead_time}")
                continue
            with self.timed(station, "blocked"):
                yield Put(target, part)

    def carry(self, part, store):
        yield Put(store, part)

    def breakdown(self, station, duration):
        station.down_until = max(station.down_until, self.kernel.now + duration)
        self.downtimes.append((self.kernel.now, station.name, duration))
        self.trace(f"{station.name} breaks down for {duration}")
        yield Delay(duration)
        if station.down_until <= self.kernel.now:
            self.trace(f"{station.name} is repaired")


# --- reports -----------------------------------------------------------------


STATES = ("busy", "setup", "blocked", "starved", "down")


def report_stations(plant):
    now = plant.kernel.now
    print(f"{'station':<10}{'done':>5}{'rej':>5}" + "".join(f"{s:>9}" for s in STATES)
          + f"{'queue':>7}{'peak':>6}")
    for station in plant.stations:
        total = now * station.workers
        shares = [station.spent[s] / total if total else 0 for s in STATES]
        print(f"{station.name:<10}{station.done:>5}{station.rejected:>5}"
              + "".join(f"{share:>9.1%}" for share in shares)
              + f"{station.queue.average(now):>7.2f}{station.queue.peak:>6}")
    print("(shares count finished activities only)")


def report_output(plant):
    now = plant.kernel.now
    waiting = sum(len(s.queue.items) for s in plant.stations)
    print(f"time {now}: {len(plant.shipped)} shipped, {len(plant.scrapped)} scrapped, "
          f"{waiting} waiting in buffers")
    by_kind = defaultdict(list)
    for part in plant.shipped:
        by_kind[part.kind].append(part.lead_time)
    for kind, times in sorted(by_kind.items()):
        print(f"  {kind}: {len(times)} parts, lead time mean {fmean(times):.1f}, "
              f"median {median(times):g}, worst {max(times)}, "
              f"{len(times) * 60 / now:.2f} per hour")
    reworked = sum(1 for p in plant.shipped if p.rework)
    if reworked:
        print(f"  {reworked} shipped after rework")


def report_bottleneck(plant):
    def load(station):
        return (station.spent["busy"] + station.spent["setup"]) / station.workers

    worst = max(plant.stations, key=load)
    if not load(worst):
        print("no work done yet")
        return
    print(f"bottleneck: {worst.name}, working {load(worst) / plant.kernel.now:.1%} of the time")


def report_slowest(plant):
    for part in sorted(plant.shipped, key=attrgetter("lead_time"), reverse=True)[:3]:
        print(f"  {part}: {part.born} to {part.finished}, {part.lead_time} min"
              + (" (reworked)" if part.rework else ""))


def report_downtime(plant):
    if not plant.downtimes:
        print("no breakdowns")
    for begin, name, duration in plant.downtimes:
        print(f"  {name}: {begin} to {begin + duration}")


REPORTS = {
    "stations": report_stations,
    "output": report_output,
    "bottleneck": report_bottleneck,
    "slowest": report_slowest,
    "downtime": report_downtime,
}


# --- input -------------------------------------------------------------------


def whole(text, what, least=0):
    if not re.fullmatch(r"\d{1,6}", text) or int(text) < least:
        raise ConfigError(f"{what} should be a whole number of at least {least}, not {text!r}")
    return int(text)


def parse_times(text):
    """'5' for every kind, or 'gear 4, axle 6'."""
    if text.strip().isdigit():
        return {"*": whole(text.strip(), "time", 1)}
    times = {}
    for item in text.split(","):
        match item.split():
            case [kind, minutes]:
                times[kind] = whole(minutes, "time", 1)
            case _:
                raise ConfigError(f"cannot read time {item.strip()!r}")
    return times


SECTION = re.compile(r"\[(?P<type>\w+)(?:\s+(?P<name>\w+))?\]")


def split_sections(lines):
    """Yield (type, name, [(line number, text), ...]) for each section."""
    current = None
    for number, raw in enumerate(lines, 1):
        text = raw.split("#", 1)[0].strip()
        if not text:
            continue
        if header := SECTION.fullmatch(text):
            if current:
                yield current
            current = (header["type"], header["name"], [])
        elif current is None:
            print(f"line {number}: ignored, outside any section")
        else:
            current[2].append((number, text))
    if current:
        yield current


def read_options(body, allowed):
    options = {}
    for number, text in body:
        key, equals, value = (piece.strip() for piece in text.partition("="))
        if not equals or key not in allowed:
            print(f"line {number}: ignored {text!r}")
            continue
        options[key] = value
    return options


def build_station(name, body):
    options = read_options(body, {"time", "buffer", "workers", "reject", "setup"})
    if "time" not in options:
        raise ConfigError("needs a time")
    return Station(
        name,
        parse_times(options["time"]),
        whole(options.get("buffer", "5"), "buffer", 1),
        whole(options.get("workers", "1"), "workers", 1),
        whole(options.get("reject", "0"), "reject"),
        whole(options.get("setup", "0"), "setup"),
    )


def build_source(name, body):
    options = read_options(body, {"every", "first", "limit"})
    return {
        "kind": name,
        "every": whole(options.get("every", ""), "every", 1),
        "first": whole(options.get("first", "0"), "first"),
        "limit": whole(options.get("limit", "0"), "limit"),
    }


def check(stations, sources):
    if not stations or not sources:
        raise ConfigError("a plant needs at least one station and one source")
    for station in stations:
        for source in sources:
            if not station.times.keys() & {source["kind"], "*"}:
                raise ConfigError(f"{station.name} cannot process {source['kind']}")


def run_command(plant, text):
    kernel = plant.kernel
    match text.split():
        case ["run", minutes]:
            kernel.run_until(kernel.now + whole(minutes, "minutes", 1))
        case ["trace", ("on" | "off") as switch]:
            plant.tracing = switch == "on"
        case ["break", name, "for", minutes, *rest]:
            station = next((s for s in plant.stations if s.name == name), None)
            if station is None:
                raise ConfigError(f"no station {name!r}")
            delay = 0
            if rest:
                if len(rest) != 2 or rest[0] != "in":
                    raise ConfigError("expected: break STATION for N [in N]")
                delay = whole(rest[1], "delay")
            kernel.start(plant.breakdown(station, whole(minutes, "minutes", 1)), delay)
        case ["report"]:
            for show in chain([report_output], [report_stations, report_bottleneck]):
                show(plant)
        case ["report", name] if name in REPORTS:
            REPORTS[name](plant)
        case _:
            raise ConfigError(f"cannot understand {text!r}")


def main():
    stations, sources, script = {}, {}, []
    builders = {"station": (stations, build_station), "source": (sources, build_source)}
    for kind, name, body in split_sections(sys.stdin):
        if kind == "script":
            script += body
        elif kind not in builders or name is None:
            print(f"unknown section {kind!r}")
        else:
            known, build = builders[kind]
            try:
                if name in known:
                    raise ConfigError("defined twice, keeping the first")
                known[name] = build(name, body)
            except ConfigError as error:
                print(f"{kind} {name}: {error}")
    try:
        check(stations.values(), sources.values())
    except ConfigError as error:
        print(f"error: {error}")
        return
    plant = Plant(list(stations.values()), list(sources.values()))
    print(f"line: {' -> '.join(stations)}; parts: {', '.join(sources)}")
    for number, text in script:
        print(f"$ {text}")
        try:
            run_command(plant, text)
        except ConfigError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
