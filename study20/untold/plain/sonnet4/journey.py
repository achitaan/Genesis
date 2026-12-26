import re
import sys

DAYS = ['mon', 'tue', 'wed', 'thu', 'fri', 'sat', 'sun']
CODE = r'[A-Z0-9]{1,5}'
TIME = r'(?:[0-3][0-9]|4[0-7]):[0-5][0-9]'


class Bad(Exception):
    pass


def check(cond):
    if not cond:
        raise Bad()


def full(rx, s):
    return re.fullmatch(rx, s) is not None


def minutes(s):
    return int(s[:2]) * 60 + int(s[3:])


def cents(s):
    check(full(r'[0-9]+\.[0-9]{2}', s))
    return int(s.replace('.', ''))


def lines_of(text):
    for line in text.split('\n'):
        line = line.strip(' \t')
        if line and not line.startswith('#'):
            yield re.split(r'[ \t]+', line)


class Service:
    def __init__(self, sid, kind, days, base, step):
        self.id, self.kind, self.days = sid, kind, days
        self.base, self.step = base, step
        self.calls = []  # (stop, arrival or None, departure or None)


def load(paths):
    check(paths)
    stops, walks, services = {}, {}, {}
    for path in paths:
        try:
            with open(path, 'rb') as f:
                text = f.read().decode('latin-1')
        except OSError:
            raise Bad()
        current = None
        for p in lines_of(text):
            if p[0] == 'stop':
                check(len(p) >= 4 and full(CODE, p[1]) and full(r'[0-9]{1,3}', p[2]))
                check(p[1] not in stops)
                stops[p[1]] = (int(p[2]), ' '.join(p[3:]))
            elif p[0] == 'walk':
                check(len(p) == 4 and full(CODE, p[1]) and full(CODE, p[2]))
                check(p[1] != p[2] and full(r'[0-9]{1,3}', p[3]) and int(p[3]) > 0)
                check(p[2] not in walks.get(p[1], {}))
                walks.setdefault(p[1], {})[p[2]] = int(p[3])
                walks.setdefault(p[2], {})[p[1]] = int(p[3])
            elif p[0] == 'service':
                check(len(p) == 6 and full(r'[A-Za-z0-9-]+', p[1]) and full(r'[a-z]+', p[2]))
                check(full(r'[1-7]+', p[3]) and list(p[3]) == sorted(set(p[3])))
                check(p[1] not in services)
                current = Service(p[1], p[2], {int(c) - 1 for c in p[3]},
                                  cents(p[4]), cents(p[5]))
                services[p[1]] = current
            elif p[0] == 'call':
                check(len(p) == 4 and full(CODE, p[1]) and current is not None)
                for t in p[2:]:
                    check(t == '-' or full(TIME, t))
                arr, dep = (None if t == '-' else minutes(t) for t in p[2:])
                current.calls.append((p[1], arr, dep))
            else:
                raise Bad()
    for a, others in walks.items():
        check(a in stops and all(b in stops for b in others))
    for s in services.values():
        calls = s.calls
        check(len(calls) >= 2 and len({c[0] for c in calls}) == len(calls))
        for i, (stop, arr, dep) in enumerate(calls):
            check(stop in stops)
            check((arr is None) == (i == 0))
            check((dep is None) == (i == len(calls) - 1))
            if arr is not None and dep is not None:
                check(dep >= arr)
            if i:
                check(arr > calls[i - 1][2])
    return stops, walks, services


class Question:
    pass


def parse_question(p):
    check(len(p) >= 5 and p[2] in ('after', 'by') and p[3] in DAYS)
    check(full(r'(?:[01][0-9]|2[0-3]):[0-5][0-9]', p[4]))
    q = Question()
    q.src, q.dst, q.mode, q.day, q.time = p[0], p[1], p[2], DAYS.index(p[3]), minutes(p[4])
    opts = {}
    q.without = set()
    rest = p[5:]
    check(len(rest) % 2 == 0)
    for name, value in zip(rest[::2], rest[1::2]):
        if name == 'without':
            check(full(r'[a-z]+', value))
            q.without.add(value)
            continue
        check(name in ('via', 'changes', 'adults', 'children') and name not in opts)
        if name == 'changes':
            check(full(r'[0-6]', value))
        elif name != 'via':
            check(full(r'[0-9]{1,2}', value))
        opts[name] = value
    q.via = opts.get('via')
    q.changes = int(opts.get('changes', 3))
    q.adults = int(opts.get('adults', 1))
    q.children = int(opts.get('children', 0))
    check(q.adults + q.children >= 1)
    return q


class Search:
    """Journeys for one question; times are minutes from 00:00 of its day."""

    def __init__(self, data, q):
        self.stops, self.walks, services = data
        self.q = q
        self.trips = []  # (service, [(stop, arr, dep)])
        for s in services.values():
            if s.kind in q.without:
                continue
            for d in range(-4, 4):
                if (q.day + d) % 7 in s.days:
                    base = d * 1440
                    self.trips.append((s, [
                        (c, None if a is None else a + base,
                         None if b is None else b + base) for c, a, b in s.calls]))
        self.departures = {}
        for service, calls in self.trips:
            for i in range(len(calls) - 1):
                self.departures.setdefault(calls[i][0], []).append(
                    (calls[i][2], service.id, i, service, calls))
        self.start = dict(self.walks.get(q.src, {}))
        self.start[q.src] = 0
        self.via0 = q.via is None or q.via in (q.src, q.dst)

    def final_walk(self, stop):
        if stop == self.q.dst:
            return 0
        return self.walks.get(stop, {}).get(self.q.dst)

    def transfers(self, stop, arrival):
        yield stop, arrival + self.stops[stop][0]
        for other, m in self.walks.get(stop, {}).items():
            yield other, arrival + m

    def earliest(self, leave, rides):
        """Earliest arrival with exactly `rides` rides, leaving at `leave` or later."""
        via = self.q.via
        ready = {(s, self.via0): leave + w for s, w in self.start.items()}
        best = None
        for n in range(1, rides + 1):
            arrived = {}
            for _, calls in self.trips:
                aboard = [False, False]
                for stop, arr, dep in calls:
                    hit = stop == via
                    if hit and aboard[0]:
                        aboard = [False, True]
                    if arr is not None:
                        for v in (False, True):
                            if aboard[v] and arr < arrived.get((stop, v), 10 ** 9):
                                arrived[stop, v] = arr
                    if dep is not None:
                        for v in (False, True):
                            r = ready.get((stop, v))
                            if r is not None and r <= dep:
                                aboard[v or hit] = True
            if n == rides:
                for (stop, v), t in arrived.items():
                    w = self.final_walk(stop)
                    if v and w is not None and (best is None or t + w < best):
                        best = t + w
                break
            ready = {}
            for (stop, v), t in arrived.items():
                for other, r in self.transfers(stop, t):
                    if r < ready.get((other, v), 10 ** 9):
                        ready[other, v] = r
        return best

    def good(self, stop, arr, v, latest, end):
        """Can the journey be finished after alighting here?"""
        if latest is None:
            w = self.final_walk(stop)
            return v and w is not None and arr + w <= end
        return any(r <= latest.get((other, v), -10 ** 9)
                   for other, r in self.transfers(stop, arr))

    def latest_tables(self, rides, end):
        """tables[r][stop, v]: latest departure from stop that completes r rides."""
        via = self.q.via
        tables = [None]
        for _ in range(1, rides):
            prev = tables[-1]
            table = {}
            for _, calls in self.trips:
                ahead = [False, False]  # good alighting at this call or later
                for stop, arr, dep in reversed(calls):
                    hit = stop == via
                    if dep is not None:
                        for v in (False, True):
                            if ahead[v or hit] and dep > table.get((stop, v), -10 ** 9):
                                table[stop, v] = dep
                    if arr is not None:
                        ahead = [ahead[v or hit] or self.good(stop, arr, v or hit, prev, end)
                                 for v in (False, True)]
            tables.append(table)
        return tables

    def path(self, leave, end, rides):
        via = self.q.via
        tables = self.latest_tables(rides, end)
        boardings = [(s, leave + w, True) for s, w in self.start.items()]
        v = self.via0
        legs = []
        for left in range(rides - 1, -1, -1):
            best = None
            for board, ready, exact in boardings:
                for dep, sid, i, service, calls in self.departures.get(board, []):
                    if dep < ready or (exact and dep != ready):
                        continue
                    if best is not None and (dep, sid, board) > best[0][:3]:
                        continue
                    nv = v or board == via
                    for j in range(i + 1, len(calls)):
                        stop, arr, _ = calls[j]
                        nv = nv or stop == via
                        key = (dep, sid, board, stop)
                        if best is not None and key >= best[0]:
                            continue
                        if self.good(stop, arr, nv, tables[left], end):
                            best = (key, service, calls, i, j, nv)
            _, service, calls, i, j, v = best
            legs.append((service, calls, i, j))
            stop, arr = calls[j][0], calls[j][1]
            boardings = [(s, r, False) for s, r in self.transfers(stop, arr)]
        return legs

    def options(self):
        q = self.q
        after = q.mode == 'after'
        found = []
        walk = self.walks.get(q.src, {}).get(q.dst)
        if walk is not None and self.via0:
            leave = q.time if after else q.time - walk
            found.append((leave, leave + walk, []))
        bound = None
        if found:
            bound = found[0][1] if after else found[0][0]
        for rides in range(1, q.changes + 2):
            lowest = q.time if after else q.time - 1440
            highest = q.time + 1440 if after else q.time
            arrival = self.earliest(lowest, rides)
            if arrival is None or arrival > highest:
                continue
            if after and bound is not None and arrival >= bound:
                continue
            limit = arrival if after else q.time
            leaves = sorted({d[0] - w for s, w in self.start.items()
                             for d in self.departures.get(s, []) if d[0] - w >= lowest})
            lo, hi = 0, len(leaves) - 1
            while lo < hi:
                mid = (lo + hi + 1) // 2
                t = self.earliest(leaves[mid], rides)
                if t is not None and t <= limit:
                    lo = mid
                else:
                    hi = mid - 1
            leave = leaves[lo]
            if not after:
                if bound is not None and leave <= bound:
                    continue
                arrival = self.earliest(leave, rides)
            bound = arrival if after else leave
            found.append((leave, arrival, self.path(leave, arrival, rides)))
        return found


def when(q, t):
    day, m = divmod(t, 1440)
    return '%s %02d:%02d' % (DAYS[(q.day + day) % 7], m // 60, m % 60)


def money(c):
    return '%d.%02d' % divmod(c, 100)


def format_option(search, number, leave, arrival, legs):
    q, stops = search.q, search.stops
    adult = child = 0
    for service, _, i, j in legs:
        price = service.base + service.step * (j - i)
        adult += price
        child += (price + 1) // 2
    total = q.adults * adult + q.children * child
    if q.adults + q.children >= 10:
        total = (total * 4 + 4) // 5
    changes = max(len(legs) - 1, 0)
    out = ['Option %d: leave %s, arrive %s, %d:%02d h, %d change%s, %s' % (
        number, when(q, leave), when(q, arrival), *divmod(arrival - leave, 60),
        changes, '' if changes == 1 else 's', money(total))]

    def walk_line(t0, a, t1, b):
        out.append('  %s %s - %s %s: walk' % (when(q, t0), stops[a][1], when(q, t1), stops[b][1]))

    if not legs:
        walk_line(leave, q.src, arrival, q.dst)
        return out
    here, time = q.src, None
    for service, calls, i, j in legs:
        board, dep = calls[i][0], calls[i][2]
        if board != here:
            m = search.walks[here][board]
            if time is None:
                walk_line(dep - m, here, dep, board)
            else:
                walk_line(time, here, time + m, board)
        here, time = calls[j][0], calls[j][1]
        out.append('  %s %s - %s %s: %s %s, %d stop%s' % (
            when(q, dep), stops[board][1], when(q, time), stops[here][1],
            service.kind, service.id, j - i, '' if j - i == 1 else 's'))
    if here != q.dst:
        walk_line(time, here, arrival, q.dst)
    return out


def answer(data, number, fields):
    """Return (lines, was_wrong)."""
    stops = data[0]
    try:
        q = parse_question(fields)
    except Bad:
        return ['Question %d: cannot be read' % number], True
    for code in (q.src, q.dst, q.via):
        if code is not None and code not in stops:
            return ['Question %d: unknown stop %s' % (number, code)], True
    if q.src == q.dst:
        return ['Question %d: start and end are the same' % number], True
    out = ['Question %d: %s to %s, %s %s' % (number, q.src, q.dst, q.mode, when(q, q.time))]
    search = Search(data, q)
    options = search.options()
    for k, (leave, arrival, legs) in enumerate(options, 1):
        out += format_option(search, k, leave, arrival, legs)
    if not options:
        out.append('No connection.')
    return out, False


def main():
    try:
        data = load(sys.argv[1:])
    except Bad:
        return 2
    text = sys.stdin.buffer.read().decode('latin-1')
    status = 0
    for number, fields in enumerate(lines_of(text), 1):
        lines, wrong = answer(data, number, fields)
        if number > 1:
            print()
        print('\n'.join(lines))
        if wrong:
            status = 1
    return status


if __name__ == '__main__':
    sys.exit(main())
