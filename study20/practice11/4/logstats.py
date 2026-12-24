"""Analyse web access logs read from stdin.

Record format:
    2026-03-01T12:00:05 USER METHOD /path STATUS MILLIS [BYTES]

Directives may appear anywhere and apply to the whole report:
    !gap MINUTES      session inactivity threshold (default 30)
    !top N            how many entries to list in rankings (default 5)
    !ignore PREFIX    drop requests whose path starts with PREFIX
"""
from __future__ import annotations

import math
import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from itertools import groupby, pairwise
from operator import attrgetter
from statistics import fmean, median, pstdev

RECORD = re.compile(
    r"(?P<when>\S+)\s+(?P<user>[\w.-]+)\s+(?P<method>GET|POST|PUT|DELETE|HEAD)\s+"
    r"(?P<path>/\S*)\s+(?P<status>\d{3})\s+(?P<millis>\d+)(?:\s+(?P<bytes>\d+|-))?")
NUMERIC_SEGMENT = re.compile(r"/\d+(?=/|$)")


@dataclass(frozen=True, order=True)
class Request:
    when: datetime
    user: str
    method: str
    path: str
    status: int
    millis: int
    size: int = 0

    @property
    def route(self) -> str:
        bare = self.path.split("?", 1)[0]
        return NUMERIC_SEGMENT.sub("/:id", bare)

    @property
    def failed(self) -> bool:
        return self.status >= 400


@dataclass
class Settings:
    gap: timedelta = timedelta(minutes=30)
    top: int = 5
    ignored: list[str] = field(default_factory=list)

    def apply(self, directive: str) -> None:
        match directive.split():
            case ["!gap", value] if value.isdecimal() and 0 < int(value) <= 1440:
                self.gap = timedelta(minutes=int(value))
            case ["!top", value] if value.isdecimal() and 0 < int(value) <= 100:
                self.top = int(value)
            case ["!ignore", prefix]:
                self.ignored.append(prefix)
            case _:
                raise ValueError(f"bad directive: {directive}")


@dataclass
class Session:
    user: str
    requests: list[Request]

    @property
    def start(self) -> datetime:
        return self.requests[0].when

    @property
    def duration(self) -> timedelta:
        return self.requests[-1].when - self.start

    @property
    def errors(self) -> int:
        return sum(r.failed for r in self.requests)


def parse_record(line: str) -> Request:
    found = RECORD.fullmatch(line)
    if not found:
        raise ValueError("malformed record")
    try:
        when = datetime.fromisoformat(found["when"])
    except ValueError:
        raise ValueError(f"bad timestamp {found['when']!r}") from None
    if when.tzinfo is not None:
        raise ValueError("timestamps must not carry a zone")
    status = int(found["status"])
    if not 100 <= status <= 599:
        raise ValueError(f"status out of range: {status}")
    size = found["bytes"]
    return Request(when, found["user"], found["method"], found["path"], status,
                   int(found["millis"]), int(size) if size and size != "-" else 0)


def read_log(lines: Iterable[str]) -> tuple[list[Request], Settings, list[str]]:
    requests: list[Request] = []
    settings = Settings()
    problems: list[str] = []
    for number, line in enumerate(map(str.strip, lines), 1):
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("!"):
                settings.apply(line)
            else:
                requests.append(parse_record(line))
        except ValueError as exc:
            problems.append(f"line {number}: {exc}")
    kept = [r for r in requests
            if not any(r.path.startswith(p) for p in settings.ignored)]
    return sorted(kept), settings, problems


def sessionise(requests: Sequence[Request], gap: timedelta) -> Iterator[Session]:
    for user, group in groupby(sorted(requests, key=attrgetter("user", "when")),
                               key=attrgetter("user")):
        current = [next(group)]
        for request in group:
            if request.when - current[-1].when > gap:
                yield Session(user, current)
                current = []
            current.append(request)
        yield Session(user, current)


def percentile(ordered: Sequence[float], p: float) -> float:
    """Linear interpolation between closest ranks; input must be sorted."""
    if not ordered:
        raise ValueError("percentile of empty data")
    position = (len(ordered) - 1) * p / 100
    low, high = math.floor(position), math.ceil(position)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def human_size(count: float) -> str:
    for unit in ("B", "KiB", "MiB"):
        if count < 1024:
            return f"{count:.1f} {unit}" if unit != "B" else f"{count:.0f} B"
        count /= 1024
    return f"{count:.1f} GiB"


def section(title: str) -> None:
    print(f"\n{title}\n{'-' * len(title)}")


def report_overview(requests: Sequence[Request]) -> None:
    section("Overview")
    failures = sum(r.failed for r in requests)
    print(f"requests : {len(requests)}")
    print(f"users    : {len({r.user for r in requests})}")
    print(f"window   : {requests[0].when:%Y-%m-%d %H:%M} .. "
          f"{requests[-1].when:%Y-%m-%d %H:%M}")
    print(f"errors   : {failures} ({failures / len(requests):.1%})")
    print(f"traffic  : {human_size(sum(r.size for r in requests))}")
    classes = Counter(f"{r.status // 100}xx" for r in requests)
    print("statuses :", "  ".join(f"{k}:{v}" for k, v in sorted(classes.items())))


def report_latency(requests: Sequence[Request], top: int) -> None:
    section("Latency by route (ms)")
    routes: defaultdict[str, list[int]] = defaultdict(list)
    for r in requests:
        routes[f"{r.method} {r.route}"].append(r.millis)
    ranked = sorted(routes.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:top]
    width = max(len(name) for name, _ in ranked)
    print(f"{'route':<{width}} {'n':>4} {'p50':>7} {'p90':>7} {'p99':>7}")
    for name, values in ranked:
        values.sort()
        cells = " ".join(f"{percentile(values, p):7.1f}" for p in (50, 90, 99))
        print(f"{name:<{width}} {len(values):>4} {cells}")
    everything = sorted(r.millis for r in requests)
    print(f"all: mean {fmean(everything):.1f}, stdev {pstdev(everything):.1f}, "
          f"p95 {percentile(everything, 95):.1f}")


def report_sessions(sessions: list[Session], top: int) -> None:
    section("Sessions")
    seconds = [s.duration.total_seconds() for s in sessions]
    bounces = sum(len(s.requests) == 1 for s in sessions)
    print(f"count {len(sessions)}, single-request {bounces}, "
          f"median length {median(seconds):.0f}s, "
          f"longest {timedelta(seconds=int(max(seconds)))}")
    longest = sorted(sessions, key=lambda s: (-len(s.requests), s.start, s.user))
    for s in longest[:top]:
        entry, leave = s.requests[0].route, s.requests[-1].route
        print(f"  {s.user:<8} {s.start:%d %b %H:%M}  {len(s.requests):>2} req  "
              f"{str(s.duration):>8}  err={s.errors}  {entry} -> {leave}")


def report_transitions(sessions: list[Session], top: int) -> None:
    section("Common transitions")
    moves = Counter((a.route, b.route)
                    for s in sessions for a, b in pairwise(s.requests))
    if not moves:
        print("(none)")
    for (a, b), n in sorted(moves.items(), key=lambda kv: (-kv[1], kv[0]))[:top]:
        print(f"{n:>3}x  {a} -> {b}")


def report_hours(requests: Sequence[Request]) -> None:
    section("Traffic by hour")
    hours = Counter(r.when.hour for r in requests)
    peak = max(hours.values())
    for hour in range(min(hours), max(hours) + 1):
        bar = "#" * math.ceil(30 * hours[hour] / peak)
        print(f"{hour:02d}h {hours[hour]:>3} {bar}")


def main() -> None:
    requests, settings, problems = read_log(sys.stdin)
    if requests:
        sessions = list(sessionise(requests, settings.gap))
        report_overview(requests)
        report_latency(requests, settings.top)
        report_sessions(sessions, settings.top)
        report_transitions(sessions, settings.top)
        report_hours(requests)
    else:
        print("no usable requests")
    if problems:
        section(f"Rejected input ({len(problems)})")
        print("\n".join(problems))


if __name__ == "__main__":
    main()
