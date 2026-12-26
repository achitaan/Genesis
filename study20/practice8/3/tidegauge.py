#!/usr/bin/env python3
"""Clean and summarise tide-gauge readings with a pipeline of generators.

Input is a header of ``@key value`` settings followed by CSV readings:

    station,YYYY-MM-DDTHH:MM,level,unit

Levels may be given in ``m``, ``cm`` or ``ft``.  Each stage of the pipeline
takes an iterator of readings and returns another one; problems are recorded
in a shared log rather than stopping the run.
"""

from __future__ import annotations

import csv
import sys
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import partial, reduce
from itertools import groupby
from statistics import fmean, median
from typing import Callable, Iterable, Iterator

TO_METRES = {"m": 1.0, "cm": 0.01, "ft": 0.3048}
TIME_FORMAT = "%Y-%m-%dT%H:%M"
DEFAULTS = {
    "min": -5.0,        # plausible range, metres
    "max": 15.0,
    "spike": 2.5,       # largest believable jump from the recent median
    "window": 3.0,      # readings used for that median
    "gap": 60.0,        # minutes between readings before a gap is reported
    "flood": 4.0,       # level that counts as flooding
}


@dataclass(frozen=True)
class Reading:
    station: str
    time: datetime
    level: float
    line: int
    estimated: bool = False


@dataclass
class Log:
    entries: list[tuple[int, str]] = field(default_factory=list)

    def note(self, line: int, message: str) -> None:
        self.entries.append((line, message))


Stage = Callable[[Iterable[Reading]], Iterator[Reading]]


def read_settings(lines: list[str], log: Log) -> dict[str, float]:
    settings = dict(DEFAULTS)
    for number, line in enumerate(lines, 1):
        if not line.startswith("@"):
            continue
        key, _, value = line[1:].partition(" ")
        if key not in settings:
            log.note(number, f"unknown setting @{key}")
            continue
        try:
            settings[key] = float(value)
        except ValueError:
            log.note(number, f"@{key} needs a number, got {value.strip()!r}")
    if not 1 <= settings["window"] <= 100:
        log.note(0, "@window must be from 1 to 100; using the default")
        settings["window"] = DEFAULTS["window"]
    return settings


def parse(lines: list[str], log: Log) -> Iterator[Reading]:
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.startswith(("@", "#")):
            continue
        row = [cell.strip() for cell in next(csv.reader([line]))]
        if len(row) != 4:
            log.note(number, f"expected 4 fields, found {len(row)}")
            continue
        station, stamp, value, unit = row
        if not station:
            log.note(number, "station name is empty")
            continue
        try:
            time = datetime.strptime(stamp, TIME_FORMAT)
            level = float(value) * TO_METRES[unit]
        except KeyError:
            log.note(number, f"unknown unit {unit!r}")
        except ValueError:
            log.note(number, f"bad time or level: {stamp!r}, {value!r}")
        else:
            yield Reading(station, time, level, number)


def in_range(readings: Iterable[Reading], *, low: float, high: float,
             log: Log) -> Iterator[Reading]:
    for reading in readings:
        # NaN fails both comparisons and is therefore rejected too.
        if low <= reading.level <= high:
            yield reading
        else:
            log.note(reading.line, f"level {reading.level:.2f} m out of range")


def ordered(readings: Iterable[Reading], *, log: Log) -> Iterator[Reading]:
    """Sort by station and time, keeping the first of any duplicates."""
    previous = None
    for reading in sorted(readings, key=lambda r: (r.station, r.time, r.line)):
        key = (reading.station, reading.time)
        if key == previous:
            log.note(reading.line, f"duplicate reading for {reading.station}")
            continue
        previous = key
        yield reading


def despike(readings: Iterable[Reading], *, limit: float, window: int,
            log: Log) -> Iterator[Reading]:
    for _, series in groupby(readings, key=lambda r: r.station):
        recent: deque[float] = deque(maxlen=window)
        for reading in series:
            if len(recent) >= min(3, window):
                typical = median(recent)
                if abs(reading.level - typical) > limit:
                    log.note(reading.line,
                             f"spike: {reading.level:.2f} m against {typical:.2f} m")
                    continue
            recent.append(reading.level)
            yield reading


def fill_gaps(readings: Iterable[Reading], *, longest: timedelta,
              log: Log) -> Iterator[Reading]:
    """Interpolate the midpoint of short gaps and report long ones."""
    previous = None
    for reading in readings:
        if previous and previous.station == reading.station:
            gap = reading.time - previous.time
            if gap > 3 * longest:
                log.note(reading.line,
                         f"{reading.station}: no data for {gap}")
            elif gap > longest:
                yield replace(
                    reading,
                    time=previous.time + gap / 2,
                    level=(previous.level + reading.level) / 2,
                    estimated=True,
                )
        yield reading
        previous = reading


def compose(*stages: Stage) -> Stage:
    return lambda source: reduce(lambda data, stage: stage(data), stages, source)


def turning_points(series: list[Reading]) -> Iterator[tuple[str, Reading]]:
    """Yield local highs and lows, treating a flat top as a single point."""
    distinct = [next(group) for _, group in groupby(series, key=lambda r: r.level)]
    for before, here, after in zip(distinct, distinct[1:], distinct[2:]):
        if before.level < here.level > after.level:
            yield "high", here
        elif before.level > here.level < after.level:
            yield "low", here


def sparkline(levels: list[float]) -> str:
    shades = "_.-=*#"
    low, high = min(levels), max(levels)
    if high == low:
        return shades[0] * len(levels)
    scale = (len(shades) - 1) / (high - low)
    return "".join(shades[round((v - low) * scale)] for v in levels)


def summarise(station: str, series: list[Reading], flood: float) -> Iterator[str]:
    levels = [r.level for r in series]
    estimated = sum(r.estimated for r in series)
    yield f"== {station} =="
    yield f"  readings : {len(series)} ({estimated} estimated)"
    yield f"  period   : {series[0].time:%d %b %H:%M} to {series[-1].time:%d %b %H:%M}"
    yield (f"  level    : min {min(levels):.2f}  mean {fmean(levels):.2f}  "
           f"max {max(levels):.2f}")
    yield f"  shape    : {sparkline(levels)}"
    points = list(turning_points(series))
    for kind, reading in points:
        mark = "~" if reading.estimated else ""
        yield f"  {kind:<4} water {reading.time:%H:%M}  {mark}{reading.level:.2f} m"
    highs = [r.level for kind, r in points if kind == "high"]
    lows = [r.level for kind, r in points if kind == "low"]
    if highs and lows:
        yield f"  mean tidal range: {fmean(highs) - fmean(lows):.2f} m"
    for flooding, run in groupby(series, key=lambda r: r.level >= flood):
        if flooding:
            run = list(run)
            yield (f"  FLOOD from {run[0].time:%H:%M} to {run[-1].time:%H:%M}, "
                   f"peak {max(r.level for r in run):.2f} m")


def main() -> None:
    lines = sys.stdin.read().splitlines()
    log = Log()
    settings = read_settings(lines, log)
    pipeline = compose(
        partial(in_range, low=settings["min"], high=settings["max"], log=log),
        partial(ordered, log=log),
        partial(despike, limit=settings["spike"],
                window=int(settings["window"]), log=log),
        partial(fill_gaps, longest=timedelta(minutes=settings["gap"]), log=log),
    )
    cleaned = list(pipeline(parse(lines, log)))
    if not cleaned:
        print("no usable readings")
    for station, series in groupby(cleaned, key=lambda r: r.station):
        print("\n".join(summarise(station, list(series), settings["flood"])))
    print(f"problems: {len(log.entries)}")
    for line, message in sorted(log.entries):
        print(f"  line {line:>3}: {message}")


if __name__ == "__main__":
    main()
