"""Orbital event tables for coplanar Keplerian orbits about one central body.

Distances are in AU, angles in degrees, times in days.  Commands, one per line
('#' starts a comment):

    central NAME MU                  gravitational parameter, AU^3/day^2
    epoch YYYY-MM-DD                 date at which mean anomalies are given
    body NAME a=A e=E peri=W M=M0 [radius=KM]
    elements NAME
    position NAME DATE
    table NAME DATE STEP COUNT
    events DATE DATE [NAME ...]      perihelia, aphelia (all bodies by default)
    align A B DATE DATE              conjunctions and oppositions (heliocentric)
    closest A B DATE DATE            local minima of the separation
    hohmann A B                      transfer between the semi-major axes
    window A B DATE                  next departure date for that transfer
"""

from __future__ import annotations

import heapq
import math
import sys
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from functools import cached_property
from itertools import islice, pairwise, takewhile
from typing import NamedTuple

SUN_MU = 0.01720209895 ** 2
AU_KM = 149_597_870.7
MAX_ROWS = 60
MAX_SPAN_DAYS = 36_525


class OrbitError(Exception):
    pass


class Vector(NamedTuple):
    x: float
    y: float

    def distance(self, other: Vector) -> float:
        return math.dist(self, other)

    @property
    def radius(self) -> float:
        return math.hypot(*self)

    @property
    def longitude(self) -> float:
        return math.degrees(math.atan2(self.y, self.x)) % 360


class Event(NamedTuple):
    time: datetime
    label: str


def solve_kepler(mean: float, ecc: float) -> float:
    """Eccentric anomaly E with E - e sin E = M, by Newton's method."""
    mean = math.remainder(mean, math.tau)
    guess = mean if ecc < 0.8 else math.copysign(math.pi, mean)
    for _ in range(60):
        step = (guess - ecc * math.sin(guess) - mean) / (1 - ecc * math.cos(guess))
        guess -= step
        if abs(step) < 1e-13:
            break
    return guess


@dataclass(frozen=True)
class Body:
    name: str
    a: float
    e: float
    peri: float
    mean0: float
    epoch: datetime
    mu: float
    radius_km: float | None = None

    @cached_property
    def period(self) -> float:
        return math.tau * math.sqrt(self.a ** 3 / self.mu)

    @cached_property
    def motion(self) -> float:
        """Mean motion in degrees per day."""
        return 360 / self.period

    def position(self, when: datetime) -> Vector:
        days = (when - self.epoch) / timedelta(days=1)
        anomaly = solve_kepler(math.radians(self.mean0 + self.motion * days), self.e)
        x = self.a * (math.cos(anomaly) - self.e)
        y = self.a * math.sqrt(1 - self.e ** 2) * math.sin(anomaly)
        turn = math.radians(self.peri)
        return Vector(x * math.cos(turn) - y * math.sin(turn),
                      x * math.sin(turn) + y * math.cos(turn))

    def speed_kms(self, r: float) -> float:
        return math.sqrt(self.mu * (2 / r - 1 / self.a)) * AU_KM / 86400

    def apsides(self, start: datetime) -> Iterator[Event]:
        """Endless stream of perihelion and aphelion passages from start on."""
        since = (start - self.epoch) / timedelta(days=1)
        half_turns = math.ceil((self.mean0 + self.motion * since) / 180 - 1e-9)
        while True:
            days = (half_turns * 180 - self.mean0) / self.motion
            far = half_turns % 2 == 1
            distance = self.a * (1 + self.e if far else 1 - self.e)
            kind = "aphelion" if far else "perihelion"
            yield Event(self.epoch + timedelta(days=days),
                        f"{self.name} {kind} at {distance:.4f} AU")
            half_turns += 1


def parse_date(text: str) -> datetime:
    try:
        date = datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise OrbitError(f"bad date '{text}', expected YYYY-MM-DD") from None
    if not 1800 <= date.year <= 2999:
        raise OrbitError(f"date '{text}' is outside the years 1800..2999")
    return date


def parse_span(first: str, last: str) -> tuple[datetime, datetime]:
    start, end = parse_date(first), parse_date(last)
    if not timedelta(0) < end - start <= timedelta(days=MAX_SPAN_DAYS):
        raise OrbitError("end date must follow start date by at most 100 years")
    return start, end


def parse_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise OrbitError(f"bad number '{text}'") from None
    if not math.isfinite(value):
        raise OrbitError(f"bad number '{text}'")
    return value


def samples(start: datetime, end: datetime, step: timedelta) -> Iterator[datetime]:
    count = math.ceil((end - start) / step)
    return (min(start + i * step, end) for i in range(count + 1))


def bisect_time(f: Callable[[datetime], float], low: datetime, high: datetime) -> datetime:
    """Find a sign change of f between low and high to within a minute."""
    sign = f(low) > 0
    while high - low > timedelta(minutes=1):
        middle = low + (high - low) / 2
        if (f(middle) > 0) == sign:
            low = middle
        else:
            high = middle
    return low


def golden_minimum(f: Callable[[datetime], float], low: datetime, high: datetime) -> datetime:
    ratio = (math.sqrt(5) - 1) / 2
    while high - low > timedelta(minutes=10):
        left = high - (high - low) * ratio
        right = low + (high - low) * ratio
        if f(left) < f(right):
            high = right
        else:
            low = left
    return low + (high - low) / 2


def alignments(a: Body, b: Body, start: datetime, end: datetime) -> Iterator[Event]:
    step = timedelta(days=max(0.5, min(a.period, b.period) / 24))

    def phase(offset: float) -> Callable[[datetime], float]:
        def difference(when: datetime) -> float:
            angle = b.position(when).longitude - a.position(when).longitude - offset
            return math.remainder(angle, 360)
        return difference

    for low, high in pairwise(samples(start, end, step)):
        for offset, label in ((0, "conjunction"), (180, "opposition")):
            f = phase(offset)
            before, after = f(low), f(high)
            # A jump of nearly 360 degrees is the wrap-around, not a root.
            if (before > 0) != (after > 0) and abs(before - after) < 180:
                when = bisect_time(f, low, high)
                gap = a.position(when).distance(b.position(when))
                yield Event(when, f"{label} {a.name}/{b.name}, separation {gap:.4f} AU")


def close_approaches(a: Body, b: Body, start: datetime, end: datetime) -> Iterator[Event]:
    def gap(when: datetime) -> float:
        return a.position(when).distance(b.position(when))

    step = timedelta(days=max(0.5, min(a.period, b.period) / 36))
    times = list(samples(start, end, step))
    values = [gap(t) for t in times]
    for i in range(1, len(times) - 1):
        if values[i - 1] > values[i] <= values[i + 1]:
            when = golden_minimum(gap, times[i - 1], times[i + 1])
            yield Event(when, f"closest {a.name}/{b.name}: {gap(when):.4f} AU "
                              f"({gap(when) * AU_KM / 1e6:.2f} million km)")


def print_events(events: Iterable[Event]) -> None:
    shown = list(islice(events, MAX_ROWS + 1))
    for when, label in shown[:MAX_ROWS]:
        print(f"  {when:%Y-%m-%d %H:%M}  {label}")
    if not shown:
        print("  none in this interval")
    elif len(shown) > MAX_ROWS:
        print(f"  ... truncated after {MAX_ROWS} events")


@dataclass
class Transfer:
    inner: float
    outer: float
    mu: float

    @property
    def days(self) -> float:
        return math.pi * math.sqrt(((self.inner + self.outer) / 2) ** 3 / self.mu)

    def burns_kms(self) -> tuple[float, float]:
        total = self.inner + self.outer
        first = math.sqrt(self.mu / self.inner) * (math.sqrt(2 * self.outer / total) - 1)
        second = math.sqrt(self.mu / self.outer) * (1 - math.sqrt(2 * self.inner / total))
        scale = AU_KM / 86400
        return first * scale, second * scale


class Almanac:
    def __init__(self) -> None:
        self.central = "Sun"
        self.mu = SUN_MU
        self.epoch: datetime | None = None
        self.bodies: dict[str, Body] = {}
        self.commands: dict[str, tuple[int, Callable[..., None]]] = {
            "central": (2, self.set_central),
            "epoch": (1, self.set_epoch),
            "elements": (1, self.elements),
            "position": (2, self.position),
            "table": (4, self.table),
            "align": (4, self.align),
            "closest": (4, self.closest),
            "hohmann": (2, self.hohmann),
            "window": (3, self.window),
        }

    def dispatch(self, command: str, args: list[str]) -> None:
        if command == "body":
            self.add_body(args)
        elif command == "events":
            self.events(args)
        elif command in self.commands:
            arity, handler = self.commands[command]
            if len(args) != arity:
                raise OrbitError(f"{command} takes {arity} argument(s)")
            handler(*args)
        else:
            raise OrbitError(f"unknown command '{command}'")

    def body(self, name: str) -> Body:
        try:
            return self.bodies[name]
        except KeyError:
            raise OrbitError(f"unknown body '{name}'") from None

    def pair(self, first: str, second: str) -> tuple[Body, Body]:
        if first == second:
            raise OrbitError("need two different bodies")
        return self.body(first), self.body(second)

    def set_central(self, name: str, mu: str) -> None:
        value = parse_float(mu)
        if value <= 0:
            raise OrbitError("mu must be positive")
        if self.bodies:
            raise OrbitError("central must come before any body")
        self.central, self.mu = name, value

    def set_epoch(self, date: str) -> None:
        self.epoch = parse_date(date)

    def add_body(self, args: list[str]) -> None:
        if self.epoch is None:
            raise OrbitError("set an epoch before adding bodies")
        if not args:
            raise OrbitError("body needs a name")
        name, fields = args[0], {}
        if name in self.bodies:
            raise OrbitError(f"body '{name}' already defined")
        for item in args[1:]:
            key, equals, text = item.partition("=")
            if not equals or key not in ("a", "e", "peri", "M", "radius") or key in fields:
                raise OrbitError(f"bad field '{item}'")
            fields[key] = parse_float(text)
        missing = [k for k in ("a", "e", "peri", "M") if k not in fields]
        if missing:
            raise OrbitError(f"missing {', '.join(missing)}")
        if not (0.001 <= fields["a"] <= 1000 and 0 <= fields["e"] < 0.99):
            raise OrbitError("need 0.001 <= a <= 1000 and 0 <= e < 0.99")
        self.bodies[name] = Body(name, fields["a"], fields["e"], fields["peri"], fields["M"],
                                 self.epoch, self.mu, fields.get("radius"))

    def elements(self, name: str) -> None:
        b = self.body(name)
        near, far = b.a * (1 - b.e), b.a * (1 + b.e)
        print(f"{b.name} about {self.central}")
        print(f"  period      {b.period:12.3f} d ({b.period / 365.25:.4f} yr)")
        print(f"  perihelion  {near:12.5f} AU  at {b.speed_kms(near):7.3f} km/s")
        print(f"  aphelion    {far:12.5f} AU  at {b.speed_kms(far):7.3f} km/s")
        if b.radius_km:
            size = 2 * math.degrees(math.atan(b.radius_km / (near * AU_KM))) * 3600
            print(f"  diameter seen from {self.central} at perihelion: {size:.2f} arcsec")

    def position(self, name: str, date: str) -> None:
        p = self.body(name).position(parse_date(date))
        print(f"{name} on {date}: x={p.x:+.5f} y={p.y:+.5f} AU, "
              f"r={p.radius:.5f}, lon={p.longitude:.3f}")

    def table(self, name: str, date: str, step: str, count: str) -> None:
        body, when, days = self.body(name), parse_date(date), parse_float(step)
        if not count.isdecimal() or not 1 <= int(count) <= MAX_ROWS:
            raise OrbitError(f"count must be 1..{MAX_ROWS}")
        if not 0 < days <= 3652:
            raise OrbitError("step must be between 0 and 3652 days")
        print(f"ephemeris of {name}, every {days:g} d")
        print("  date          r (AU)   longitude  speed (km/s)")
        for i in range(int(count)):
            moment = when + timedelta(days=i * days)
            p = body.position(moment)
            print(f"  {moment:%Y-%m-%d}  {p.radius:8.4f}  {p.longitude:9.3f}  "
                  f"{body.speed_kms(p.radius):8.3f}")

    def events(self, args: list[str]) -> None:
        if len(args) < 2:
            raise OrbitError("events needs a start and an end date")
        start, end = parse_span(*args[:2])
        chosen = [self.body(n) for n in args[2:]] or list(self.bodies.values())
        if not chosen:
            raise OrbitError("no bodies defined")
        print(f"apsides {start:%Y-%m-%d} to {end:%Y-%m-%d}")
        merged = heapq.merge(*(b.apsides(start) for b in chosen))
        print_events(takewhile(lambda event: event.time <= end, merged))

    def align(self, first: str, second: str, begin: str, finish: str) -> None:
        a, b = self.pair(first, second)
        print(f"alignments of {first} and {second}")
        print_events(alignments(a, b, *parse_span(begin, finish)))

    def closest(self, first: str, second: str, begin: str, finish: str) -> None:
        a, b = self.pair(first, second)
        print(f"close approaches of {first} and {second}")
        print_events(close_approaches(a, b, *parse_span(begin, finish)))

    def transfer(self, origin: Body, target: Body) -> Transfer:
        low, high = sorted((origin.a, target.a))
        return Transfer(low, high, self.mu)

    def hohmann(self, first: str, second: str) -> None:
        origin, target = self.pair(first, second)
        transfer = self.transfer(origin, target)
        burns = transfer.burns_kms()
        if origin.a > target.a:
            burns = burns[::-1]
        print(f"Hohmann {first} -> {second} (circular approximation)")
        print(f"  flight time {transfer.days:.1f} d")
        print(f"  burns {burns[0]:.3f} + {burns[1]:.3f} = {sum(burns):.3f} km/s")
        if not math.isclose(origin.period, target.period):
            synodic = 1 / abs(1 / origin.period - 1 / target.period)
            print(f"  windows repeat every {synodic:.1f} d")

    def window(self, first: str, second: str, date: str) -> None:
        origin, target = self.pair(first, second)
        start = parse_date(date)
        rate = target.motion - origin.motion
        if abs(rate) < 1e-9:
            raise OrbitError("the two orbits keep a fixed phase angle")
        days = self.transfer(origin, target).days
        # The target must be 180 degrees minus its own travel ahead of us.
        wanted = 180 - target.motion * days
        current = target.position(start).longitude - origin.position(start).longitude
        wait = ((wanted - current) / rate) % (360 / abs(rate))
        leave = start + timedelta(days=wait)
        arrive = leave + timedelta(days=days)
        print(f"next {first} -> {second} window after {date}")
        print(f"  depart {leave:%Y-%m-%d}, arrive {arrive:%Y-%m-%d}, "
              f"phase angle {math.remainder(wanted, 360):.1f} deg")


def main() -> None:
    almanac = Almanac()
    for line_number, raw in enumerate(sys.stdin, start=1):
        fields = raw.partition("#")[0].split()
        if not fields:
            continue
        try:
            almanac.dispatch(fields[0], fields[1:])
        except OrbitError as problem:
            print(f"line {line_number}: {problem}")
        except OverflowError:
            print(f"line {line_number}: date out of range")


if __name__ == "__main__":
    main()
