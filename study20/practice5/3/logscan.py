"""Summarise web server access logs with a pipeline of generators.

Each log line:
  IP - USER [dd/Mon/yyyy:HH:MM:SS +0000] "METHOD PATH PROTO" STATUS BYTES MILLIS

Lines starting with '!' control the report and apply to everything after them:
  !ignore PATH_PREFIX
  !slow MILLIS
  !report                 print a report now and start over
A final report is printed at end of input.
"""

import ipaddress
import re
import sys
from collections import Counter, defaultdict, deque
from datetime import datetime, timedelta
from typing import Iterable, Iterator, NamedTuple

LINE = re.compile(
    r"(?P<ip>\S+) - (?P<user>\S+) \[(?P<when>[^\]]+)\] "
    r'"(?P<method>[A-Z]+) (?P<path>/\S*) HTTP/[\d.]+" '
    r"(?P<status>\d{3}) (?P<size>\d+|-) (?P<millis>\d+)"
)
METHODS = {"GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"}
SESSION_GAP = timedelta(minutes=30)
BURST_WINDOW = timedelta(seconds=60)
BURST_LIMIT = 5


class Hit(NamedTuple):
    ip: str
    user: str
    when: datetime
    method: str
    path: str
    status: int
    size: int
    millis: int


class Directive(NamedTuple):
    name: str
    value: str = ""


class Problem(NamedTuple):
    line: int
    reason: str


def parse_hit(text: str) -> Hit:
    found = LINE.fullmatch(text)
    if not found:
        raise ValueError("not in access log format")
    try:
        ipaddress.ip_address(found["ip"])
    except ValueError:
        raise ValueError(f"invalid address {found['ip']}") from None
    try:
        when = datetime.strptime(found["when"], "%d/%b/%Y:%H:%M:%S %z")
    except ValueError:
        raise ValueError(f"invalid timestamp {found['when']}") from None
    if found["method"] not in METHODS:
        raise ValueError(f"unknown method {found['method']}")
    status = int(found["status"])
    if not 100 <= status <= 599:
        raise ValueError(f"impossible status {status}")
    size = 0 if found["size"] == "-" else int(found["size"])
    return Hit(
        found["ip"], found["user"], when, found["method"], found["path"],
        status, size, int(found["millis"]),
    )


def records(lines: Iterable[str]) -> Iterator[Hit | Directive | Problem]:
    for number, raw in enumerate(lines, 1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        if text.startswith("!"):
            name, _, value = text[1:].partition(" ")
            value = value.strip()
            valid = (
                (name == "ignore" and value.startswith("/"))
                or (name == "slow" and value.isdecimal())
                or (name == "report" and not value)
            )
            yield Directive(name, value) if valid else Problem(number, f"bad directive {text}")
            continue
        try:
            yield parse_hit(text)
        except ValueError as error:
            yield Problem(number, str(error))


def route(path: str) -> str:
    """Collapse query strings and numeric identifiers so routes group together."""
    bare = path.split("?", 1)[0]
    parts = [":id" if part.isdecimal() else part for part in bare.split("/")]
    return "/".join(parts) or "/"


class Window:
    """Counts failed logins per address inside a sliding time window."""

    def __init__(self) -> None:
        self.recent: defaultdict[str, deque] = defaultdict(deque)
        self.flagged: dict[str, int] = {}

    def see(self, hit: Hit) -> None:
        if not (hit.status in (401, 403) and hit.path.startswith("/login")):
            return
        queue = self.recent[hit.ip]
        queue.append(hit.when)
        while queue and hit.when - queue[0] > BURST_WINDOW:
            queue.popleft()
        if len(queue) >= BURST_LIMIT:
            self.flagged[hit.ip] = max(self.flagged.get(hit.ip, 0), len(queue))


class Stats:
    def __init__(self) -> None:
        self.hits = 0
        self.bytes = 0
        self.classes: Counter[str] = Counter()
        self.routes: defaultdict[str, list[int]] = defaultdict(list)
        self.errors: Counter[tuple[int, str]] = Counter()
        self.visits: defaultdict[str, list[datetime]] = defaultdict(list)
        self.users: Counter[str] = Counter()
        self.slow: list[Hit] = []
        self.window = Window()

    def add(self, hit: Hit, slow_over: int) -> None:
        self.hits += 1
        self.bytes += hit.size
        self.classes[f"{hit.status // 100}xx"] += 1
        self.routes[route(hit.path)].append(hit.millis)
        if hit.status >= 400:
            self.errors[hit.status, route(hit.path)] += 1
        self.visits[hit.ip].append(hit.when)
        if hit.user != "-":
            self.users[hit.user] += 1
        if hit.millis > slow_over:
            self.slow.append(hit)
        self.window.see(hit)


def percentile(values: list[int], fraction: int) -> int:
    """Nearest-rank percentile."""
    ordered = sorted(values)
    rank = -(-len(ordered) * fraction // 100)
    return ordered[max(rank, 1) - 1]


def sessions(times: list[datetime]) -> int:
    ordered = sorted(times)
    return 1 + sum(later - earlier > SESSION_GAP for earlier, later in zip(ordered, ordered[1:]))


def human(size: int) -> str:
    amount = float(size)
    for unit in ("B", "KB", "MB"):
        if amount < 1024:
            return f"{amount:.1f} {unit}" if unit != "B" else f"{size} B"
        amount /= 1024
    return f"{amount:.1f} GB"


def report(stats: Stats, ignored: int, title: str) -> Iterator[str]:
    yield f"===== {title} ====="
    if not stats.hits:
        yield f"no requests ({ignored} ignored)"
        return
    yield f"requests {stats.hits}, ignored {ignored}, sent {human(stats.bytes)}"
    yield "status: " + "  ".join(f"{k}={v}" for k, v in sorted(stats.classes.items()))
    yield "routes (hits, median ms, p95 ms):"
    busiest = sorted(stats.routes.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for name, timings in busiest[:6]:
        yield f"  {name:<24}{len(timings):>4}{percentile(timings, 50):>7}{percentile(timings, 95):>7}"
    if stats.errors:
        yield "errors:"
        for (status, name), count in sorted(stats.errors.items(), key=lambda kv: (-kv[1], kv[0]))[:5]:
            yield f"  {count} x {status} {name}"
    yield "visitors:"
    for ip, times in sorted(stats.visits.items(), key=lambda kv: (-len(kv[1]), kv[0]))[:5]:
        yield f"  {ip:<16}{len(times):>3} request(s) in {sessions(times)} session(s)"
    if stats.users:
        yield "signed in: " + ", ".join(f"{u} ({n})" for u, n in sorted(stats.users.items()))
    for hit in sorted(stats.slow, key=lambda h: (-h.millis, h.when))[:3]:
        yield f"slow: {hit.millis} ms {hit.method} {hit.path} at {hit.when:%H:%M:%S}"
    for ip, attempts in sorted(stats.window.flagged.items()):
        yield f"ALERT: {ip} had {attempts} failed logins within a minute"


def process(lines: Iterable[str]) -> Iterator[str]:
    stats, ignored, prefixes = Stats(), 0, []
    slow_over, reports = 1000, 0
    for record in records(lines):
        match record:
            case Problem(line, reason):
                yield f"line {line}: skipped: {reason}"
            case Directive("ignore", prefix):
                prefixes.append(prefix)
            case Directive("slow", value):
                slow_over = int(value)
            case Directive("report"):
                reports += 1
                yield from report(stats, ignored, f"report {reports}")
                stats, ignored = Stats(), 0
            case Hit(path=path) if path.startswith(tuple(prefixes)):
                ignored += 1
            case Hit():
                stats.add(record, slow_over)
    yield from report(stats, ignored, "final report")


def main() -> None:
    sys.stdout.writelines(line + "\n" for line in process(sys.stdin))


if __name__ == "__main__":
    main()
