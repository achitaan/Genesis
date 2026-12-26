"""Log analyzer"""
import re
import sys
from collections import Counter, defaultdict
from datetime import datetime, timedelta
from typing import NamedTuple, Iterable
from statistics import mean, median
LINE = re.compile(r"^(?P<ts>\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s+\[(?P<level>[A-Z]+)\]\s+(?P<svc>[\w.-]+):\s+(?P<msg>.*)$")
TIMING = re.compile(r"took (\d+(?:\.\d+)?)(ms|s)\b")
class Entry(NamedTuple):
    ts: datetime
    level: str
    service: str
    message: str
    @property
    def millis(self):
        if m := TIMING.search(self.message):
            n = float(m[1])
            return n * 1000 if m[2] == "s" else n
        return None
def parse(lines: Iterable[str]):
    bad = []
    good = []
    for no, line in enumerate(lines, start=1):
        if not line.strip(): continue
        m = LINE.match(line)
        if m is None: bad.append((no, line[:20])); continue
        d = m.groupdict()
        good.append(Entry(datetime.strptime(d["ts"], "%Y-%m-%d %H:%M:%S"), d["level"], d["svc"], re.sub(r"\s+", " ", d["msg"])))
    return good, bad
LOG = """2024-03-01 10:00:00 [INFO] web.front: GET /a took 120ms
2024-03-01 10:00:05 [WARN] db: slow   query took 2.5s
2024-03-01 10:01:30 [ERROR] web.front: 500 at /b (user=42)
garbage here
2024-03-01 10:01:31 [ERROR] web.front: 500 at /c (user=7)

2024-03-01 10:07:00 [INFO] db: vacuum took 900ms
2024-03-01 10:07:01 [DEBUG] cache-1: hit ratio 97.5%"""
good, bad = parse(LOG.splitlines())
print(len(good), bad)
by = Counter(e.level for e in good)
for level, n in sorted(by.items(), key=lambda t: (-t[1], t[0])): print(f"{level:>6} {'#' * n} {n / len(good):6.1%}")
times = defaultdict(list)
for e in good:
    if (ms := e.millis) is not None: times[e.service].append(ms)
for s, ts in sorted(times.items()): print(s, f"n={len(ts)} mean={mean(ts):.1f} median={median(ts):.1f} max={max(ts):g}")
def sessions(es, gap=timedelta(minutes=2)):
    out = []
    for e in es:
        if out and e.ts - out[-1][-1].ts <= gap: out[-1].append(e)
        else: out.append([e])
    return out
for s in sessions(good): print(s[0].ts.time() if False else s[0].ts.strftime("%H:%M"), len(s), (s[-1].ts - s[0].ts).total_seconds(), {x.service for x in s} == {"db", "cache-1"})
users = sorted(int(u) for e in good for u in re.findall(r"user=(\d+)", e.message))
print(users, *[e._replace(level="X").level for e in good[:1]], good[0].ts.isoformat(), good[1]._asdict()["message"])
