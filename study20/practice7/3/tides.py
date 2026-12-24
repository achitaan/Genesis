#!/usr/bin/env python3
"""Tide tables from harmonic constants.

The height of the tide is a mean level plus a sum of cosines, one for each
constituent, whose speeds are fixed by the motion of the moon and the sun.

Input sections:

    [port NAME]
    mean = 3.21
    epoch = 2024-01-01T00:00
    M2 = 1.95 142            amplitude in metres, phase lag in degrees
    [observations NAME]      heights to compare with the prediction
    2024-01-01T03:00 4.5
    [requests]
    table PORT DATE DAYS
    graph PORT DATE
    above PORT LEVEL DATE    when is there at least LEVEL of water
    compare PORT
"""
import sys
from datetime import date, datetime, timedelta
from functools import lru_cache, partial
from math import cos, fsum, isfinite, pi, radians, sin, sqrt

# Degrees per hour.
SPEEDS = {
    "M2": 28.9841042, "S2": 30.0, "N2": 28.4397295, "K2": 30.0821373,
    "K1": 15.0410686, "O1": 13.9430356, "P1": 14.9589314,
    "M4": 57.9682084, "MS4": 58.9841042,
}
HOUR = timedelta(hours=1)


def fail(message):
    raise ValueError(message)


def to_number(text):
    value = float(text)
    return value if isfinite(value) else fail(f"{text} is not a usable number")


# ----------------------------------------------------------- the model

def make_port(name):
    return {"name": name, "mean": None, "epoch": datetime(2000, 1, 1), "waves": {}}


def finished(port):
    """Freeze a port into functions of the hours since its epoch."""
    if port["mean"] is None:
        fail(f"port {port['name']} has no mean level")
    if not port["waves"]:
        fail(f"port {port['name']} has no constituents")
    terms = tuple((amplitude, radians(SPEEDS[key]), radians(phase))
                  for key, (amplitude, phase) in port["waves"].items())

    def height(t):
        return port["mean"] + fsum(a * cos(w * t - g) for a, w, g in terms)

    def slope(t):
        return -fsum(a * w * sin(w * t - g) for a, w, g in terms)

    return height, slope


def bisect_root(f, low, high):
    """The zero of f between low and high, where f has opposite signs."""
    rising = f(low) < 0
    while high - low > 1e-5:
        middle = (low + high) / 2
        if (f(middle) < 0) == rising:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def roots(f, begin, end, step=0.25):
    """All sign changes of f, found on a grid and refined by bisection."""
    count = round((end - begin) / step)
    before = f(begin)
    for i in range(1, count + 1):
        after = f(begin + i * step)
        if (before < 0) != (after < 0):
            yield bisect_root(f, begin + (i - 1) * step, begin + i * step)
        before = after


def turning_points(port, begin, end):
    """Yield (hours, height, 'high' or 'low')."""
    height, slope = finished(port)
    for t in roots(slope, begin, end):
        kind = "high" if slope(t - 0.01) > 0 else "low"
        yield t, height(t), kind


def hours_at(port, day):
    midnight = datetime(day.year, day.month, day.day)
    return (midnight - port["epoch"]) / HOUR


def clock(port, t):
    moment = port["epoch"] + t * HOUR + timedelta(seconds=30)
    return moment.strftime("%H:%M")


# ----------------------------------------------------------- the requests

def show_table(port, day, days):
    if not 1 <= days <= 31:
        fail("a table covers 1 to 31 days")
    finished(port)                      # complain before anything is printed
    print(f"Tides at {port['name']}")
    ranges = []
    for n in range(days):
        today = day + timedelta(days=n)
        start = hours_at(port, today)
        points = list(turning_points(port, start, start + 24))
        cells = [f"{clock(port, t)} {h:5.2f}{'H' if kind == 'high' else 'L'}"
                 for t, h, kind in points]
        print(f"  {today:%a %d %b}  " + "  ".join(cells))
        ranges += [abs(b[1] - a[1]) for a, b in zip(points, points[1:])]
    if ranges:
        print(f"  range {min(ranges):.2f} to {max(ranges):.2f} m, {spring_or_neap(port)}")


@lru_cache(maxsize=None)
def tide_type(k1, o1, m2, s2):
    """Classify by the usual form number (K1 + O1) / (M2 + S2)."""
    if m2 + s2 == 0:
        return "diurnal"
    form = (k1 + o1) / (m2 + s2)
    limits = [(0.25, "semidiurnal"), (1.5, "mixed, mainly semidiurnal"),
              (3.0, "mixed, mainly diurnal")]
    return next((name for limit, name in limits if form < limit), "diurnal")


def spring_or_neap(port):
    size = [port["waves"].get(key, (0, 0))[0] for key in ("K1", "O1", "M2", "S2")]
    return tide_type(*size) + " tide"


def show_graph(port, day):
    height, _ = finished(port)
    start = hours_at(port, day)
    samples = [height(start + i / 2) for i in range(49)]
    low, high = min(samples), max(samples)
    rows = 10
    unit = (high - low) / (rows - 1) or 1.0
    levels = [round((h - low) / unit) for h in samples]
    print(f"{port['name']} on {day.isoformat()}")
    for row in reversed(range(rows)):
        line = "".join("*" if level == row else ":" if level > row else " "
                       for level in levels)
        print(f"  {low + row * unit:6.2f} |{line.rstrip()}")
    print(" " * 9 + "+" + "-----+" * 8)
    print(" " * 9 + "".join(f"{h:<6}" for h in range(0, 25, 3)).rstrip())


def show_above(port, level, day):
    height, _ = finished(port)
    start = hours_at(port, day)

    def spare(t):
        return height(t) - level

    marks = [start, *roots(spare, start, start + 24), start + 24]
    open_spans = [(a, b) for a, b in zip(marks, marks[1:]) if spare((a + b) / 2) >= 0]
    print(f"At least {level:g} m at {port['name']} on {day}:")
    if not open_spans:
        print("  never")
        return
    for a, b in open_spans:
        end = "24:00" if b == start + 24 else clock(port, b)
        print(f"  {clock(port, a)} to {end}  ({b - a:.1f} h)")
    print(f"  {fsum(b - a for a, b in open_spans) / 24:.0%} of the day")


def show_compare(port, observations):
    """Root-mean-square error, and the shift of time that would reduce it most."""
    if not observations:
        fail(f"there are no observations for {port['name']}")
    height, _ = finished(port)
    points = [((when - port["epoch"]) / HOUR, seen) for when, seen in observations]

    def rms(shift):
        errors = [seen - height(t - shift / 60) for t, seen in points]
        offset = fsum(errors) / len(errors)
        return sqrt(fsum((e - offset) ** 2 for e in errors) / len(errors)), offset

    print(f"Observations at {port['name']}")
    for (when, seen), (t, _) in zip(observations, points):
        expected = height(t)
        print(f"  {when:%d %b %H:%M}  seen {seen:5.2f}  predicted {expected:5.2f}"
              f"  {seen - expected:+.2f}")
    spread, offset = rms(0)
    best = min(range(-90, 91, 5), key=lambda s: (round(rms(s)[0], 9), abs(s)))
    print(f"  mean difference {offset:+.2f} m, spread {spread:.3f} m")
    if best:
        word = "later" if best > 0 else "earlier"
        print(f"  best fit when the tide runs {abs(best)} min {word}: "
              f"spread {rms(best)[0]:.3f} m")


# ----------------------------------------------------------- reading

def read_port_line(port, line):
    key, equals, value = (part.strip() for part in line.partition("="))
    if not equals:
        fail("expected KEY = VALUE")
    if key == "mean":
        port["mean"] = to_number(value)
    elif key == "epoch":
        port["epoch"] = datetime.fromisoformat(value)
    elif key in SPEEDS:
        numbers = [to_number(text) for text in value.split()]
        if len(numbers) != 2:
            fail(f"{key} needs an amplitude and a phase")
        amplitude, phase = numbers
        if amplitude < 0:
            fail("an amplitude cannot be negative")
        port["waves"][key] = amplitude, phase % 360
    else:
        fail(f"unknown constituent {key}")


def read_observation(store, line):
    when, _, height = line.partition(" ")
    store.append((datetime.fromisoformat(when), to_number(height)))


def run_request(ports, observations, line):
    verb, *rest = line.split()
    usage = {"table": 3, "graph": 2, "above": 3, "compare": 1}
    if verb not in usage:
        fail(f"unknown request {verb}")
    if len(rest) != usage[verb]:
        fail(f"{verb} takes {usage[verb]} value(s)")
    port = ports.get(rest[0]) or fail(f"unknown port {rest[0]}")
    if verb == "table":
        show_table(port, date.fromisoformat(rest[1]), int(rest[2]))
    elif verb == "graph":
        show_graph(port, date.fromisoformat(rest[1]))
    elif verb == "above":
        show_above(port, to_number(rest[1]), date.fromisoformat(rest[2]))
    else:
        show_compare(port, sorted(observations.get(rest[0], [])))


def main():
    ports, observations = {}, {}

    def nowhere(line):
        fail("this line is not in a section")

    handler = nowhere
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        try:
            if line.startswith("[") and line.endswith("]"):
                match line[1:-1].split():
                    case ["port", name] if name not in ports:
                        ports[name] = make_port(name)
                        handler = partial(read_port_line, ports[name])
                    case ["port", name]:
                        handler = nowhere
                        fail(f"port {name} is described twice")
                    case ["observations", name]:
                        handler = partial(read_observation, observations.setdefault(name, []))
                    case ["requests"]:
                        handler = partial(run_request, ports, observations)
                    case _:
                        handler = nowhere
                        fail(f"unknown section {line}")
            else:
                handler(line)
        except ValueError as error:
            print(f"? line {number}: {error}")


if __name__ == "__main__":
    main()
