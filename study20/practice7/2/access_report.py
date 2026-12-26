"""Summarise a web server access log.

Lines look like the common log format plus a response time in milliseconds:

    ADDR - USER [10/Mar/2025:13:55:36 +0100] "GET /path?q=1 HTTP/1.1" 200 512 35ms

Lines beginning with '!' are settings:
    !gap MINUTES          idle time that ends a visitor session (default 30)
    !zone NAME CIDR       name a network
    !exclude PREFIX       ignore paths starting with PREFIX
"""

import ipaddress
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from itertools import groupby, pairwise
from operator import attrgetter
from statistics import mean, median, quantiles
from typing import NamedTuple
from urllib.parse import parse_qs, urlsplit

LINE = re.compile(
    r"""
    (?P<addr>\S+)\s+ -\s+ (?P<user>\S+)\s+
    \[(?P<when>[^\]]+)\]\s+
    "(?P<method>[A-Z]+)\s+(?P<target>\S+)\s+HTTP/(?P<version>[\d.]+)"\s+
    (?P<status>\d{3})\s+ (?P<size>\d+|-)
    (?:\s+(?P<took>\d+)ms)?
    """,
    re.VERBOSE,
)
ID_SEGMENT = re.compile(r"^(\d+|[0-9a-f]{8,})$")


class Hit(NamedTuple):
    addr: ipaddress.IPv4Address | ipaddress.IPv6Address
    user: str | None
    when: datetime
    method: str
    path: str
    query: str
    status: int
    size: int
    took: int | None


class Settings:
    def __init__(self):
        self.gap = timedelta(minutes=30)
        self.zones = []
        self.excluded = []

    def apply(self, words):
        match words:
            case ["gap", minutes] if minutes.isdigit() and int(minutes) > 0:
                self.gap = timedelta(minutes=int(minutes))
            case ["zone", name, cidr]:
                self.zones.append((ipaddress.ip_network(cidr), name))
                # most specific network wins
                self.zones.sort(key=lambda z: -z[0].prefixlen)
            case ["exclude", prefix] if prefix.startswith("/"):
                self.excluded.append(prefix)
            case _:
                raise ValueError("bad setting: " + " ".join(words))

    def zone_of(self, addr):
        for network, name in self.zones:
            if addr.version == network.version and addr in network:
                return name
        return "private" if addr.is_private else "external"


def parse_hit(line):
    found = LINE.fullmatch(line)
    if found is None:
        raise ValueError("not a log line")
    try:
        when = datetime.strptime(found["when"], "%d/%b/%Y:%H:%M:%S %z")
    except ValueError:
        raise ValueError(f"bad timestamp {found['when']!r}") from None
    status = int(found["status"])
    if not 100 <= status <= 599:
        raise ValueError(f"impossible status {status}")
    url = urlsplit(found["target"])
    return Hit(
        addr=ipaddress.ip_address(found["addr"]),
        user=None if found["user"] == "-" else found["user"],
        when=when.astimezone(timezone.utc),
        method=found["method"],
        path=url.path or "/",
        query=url.query,
        status=status,
        size=0 if found["size"] == "-" else int(found["size"]),
        took=None if found["took"] is None else int(found["took"]),
    )


def read_log(stream):
    settings, hits, rejects = Settings(), [], []
    for number, raw in enumerate(stream, 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            if line.startswith("!"):
                settings.apply(line[1:].split())
            else:
                hits.append(parse_hit(line))
        except ValueError as exc:
            rejects.append((number, str(exc)))
    kept = [h for h in hits if not h.path.startswith(tuple(settings.excluded))]
    kept.sort(key=attrgetter("when"))
    return settings, kept, len(hits) - len(kept), rejects


def route(path):
    """Collapse identifiers so /users/17 and /users/99 count together."""
    parts = [":id" if ID_SEGMENT.match(p) else p for p in path.split("/")]
    return "/".join(parts).rstrip("/") or "/"


def sessions(hits, gap):
    """Yield (visitor, hits) for each burst of activity by one visitor."""
    by_visitor = sorted(hits, key=lambda h: (str(h.addr), h.when))
    for addr, group in groupby(by_visitor, key=lambda h: str(h.addr)):
        current = []
        for hit in group:
            if current and hit.when - current[-1].when > gap:
                yield addr, current
                current = []
            current.append(hit)
        yield addr, current


def percentile95(values):
    if len(values) < 2:
        return values[0]
    return quantiles(values, n=20, method="inclusive")[-1]


def human(size):
    for unit in ("B", "KiB", "MiB"):
        if size < 1024:
            return f"{size:.0f}{unit}" if unit == "B" else f"{size:.1f}{unit}"
        size /= 1024
    return f"{size:.1f}GiB"


def section(title):
    print(f"\n-- {title} " + "-" * max(0, 44 - len(title)))


def traffic_overview(hits):
    section("traffic")
    print(f"requests: {len(hits)}")
    print(f"from {hits[0].when:%Y-%m-%d %H:%M:%S} to {hits[-1].when:%Y-%m-%d %H:%M:%S} UTC")
    print(f"bytes sent: {human(sum(h.size for h in hits))}")
    classes = Counter(f"{h.status // 100}xx" for h in hits)
    print("status:", "  ".join(f"{k}={v}" for k, v in sorted(classes.items())))
    print("methods:", "  ".join(f"{k}={v}" for k, v in Counter(h.method for h in hits).most_common()))
    per_hour = Counter(h.when.replace(minute=0, second=0) for h in hits)
    peak = max(per_hour.values())
    for hour in sorted(per_hour):
        bar = "#" * round(30 * per_hour[hour] / peak)
        print(f"  {hour:%d %H:00} {per_hour[hour]:>3} {bar}")


def route_table(hits):
    section("routes")
    grouped = defaultdict(list)
    for hit in hits:
        grouped[route(hit.path)].append(hit)
    print(f"{'route':<22}{'n':>4}{'err':>6}{'median':>8}{'p95':>8}")
    ranked = sorted(grouped.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    for name, group in ranked[:10]:
        errors = sum(h.status >= 400 for h in group)
        times = sorted(h.took for h in group if h.took is not None)
        mid = f"{median(times):.0f}" if times else "-"
        tail = f"{percentile95(times):.0f}" if times else "-"
        print(f"{name:<22}{len(group):>4}{errors / len(group):>6.0%}{mid:>8}{tail:>8}")
    if len(ranked) > 10:
        print(f"  ({len(ranked) - 10} more routes)")


def visitor_report(hits, settings):
    section("visitors")
    spans = list(sessions(hits, settings.gap))
    lengths = [(s[-1].when - s[0].when).total_seconds() for _, s in spans]
    print(f"{len({h.addr for h in hits})} addresses, {len(spans)} sessions")
    print(f"mean session: {mean(lengths):.0f}s over {mean(len(s) for _, s in spans):.1f} requests")
    zones = Counter(settings.zone_of(h.addr) for h in hits)
    for name, n in sorted(zones.items(), key=lambda kv: (-kv[1], kv[0])):
        print(f"  zone {name:<10} {n}")
    entries = Counter(route(s[0].path) for _, s in spans)
    print("entry pages:", ", ".join(f"{p} ({n})" for p, n in entries.most_common(3)))
    steps = Counter(
        (route(a.path), route(b.path)) for _, s in spans for a, b in pairwise(s)
    )
    for (first, second), n in steps.most_common(3):
        print(f"  {first} -> {second}: {n}")


def suspicious(hits):
    section("alerts")
    found = []
    failures = defaultdict(list)
    for hit in hits:
        if hit.status in (401, 403):
            failures[hit.addr].append(hit.when)
        if ".." in hit.path or "%2e%2e" in hit.path.lower():
            found.append(f"{hit.addr} tried path traversal: {hit.path}")
    window = timedelta(minutes=2)
    for addr, times in failures.items():
        for i in range(len(times) - 2):
            if times[i + 2] - times[i] <= window:
                found.append(f"{addr} had 3+ auth failures within 2 minutes at {times[i]:%H:%M:%S}")
                break
    slow = [h for h in hits if h.took is not None and h.took >= 2000]
    for hit in slow:
        found.append(f"slow request {hit.method} {hit.path} took {hit.took}ms")
    for line in found or ["none"]:
        print(line)


def search_terms(hits):
    terms = Counter()
    for hit in hits:
        for value in parse_qs(hit.query).get("q", []):
            terms.update(value.lower().split())
    if terms:
        section("search terms")
        print(", ".join(f"{t}={n}" for t, n in sorted(terms.items(), key=lambda kv: (-kv[1], kv[0]))[:8]))


def main():
    settings, hits, excluded, rejects = read_log(sys.stdin)
    for number, reason in rejects:
        print(f"skipped line {number}: {reason}")
    if excluded:
        print(f"excluded {excluded} request(s)")
    if not hits:
        print("no requests to report")
        return
    traffic_overview(hits)
    route_table(hits)
    visitor_report(hits, settings)
    search_terms(hits)
    suspicious(hits)
    users = Counter(h.user for h in hits if h.user)
    if users:
        section("signed-in users")
        for user, n in sorted(users.items()):
            print(f"{user}: {n}")


if __name__ == "__main__":
    main()
