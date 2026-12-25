"""journey - connections for a travel club (see journey.txt)."""
import re
import sys
from bisect import bisect_right

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY = 1440
BLANKS = re.compile(r"[ \t]+")


class BadTimetable(Exception):
    pass


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident, self.kind, self.days = ident, kind, days
        self.base, self.step = base, step
        self.calls = []  # (code, arrival or None, departure or None)


class Timetable:
    def __init__(self):
        self.stops = {}  # code -> (change, name)
        self.walks = {}  # code -> {code: minutes}
        self.services = {}


def lines_of(text):
    """Fields of every line that is not ignored."""
    for line in text.split("\n"):
        line = line.strip(" \t")
        if line and not line.startswith("#"):
            yield BLANKS.split(line)


def require(condition):
    if not condition:
        raise BadTimetable


def matches(pattern, text):
    return re.fullmatch(pattern, text) is not None


def clock(text, last_hour):
    m = re.fullmatch(r"([0-9]{2}):([0-9]{2})", text)
    if not m or int(m[1]) > last_hour or int(m[2]) > 59:
        return None
    return int(m[1]) * 60 + int(m[2])


def cents(text):
    require(matches(r"[0-9]+\.[0-9]{2}", text))
    return int(text.replace(".", ""))


def parse_line(table, fields, service):
    """Add one line to the table; returns the service that calls now belong to."""
    word = fields[0]
    if word == "stop":
        require(len(fields) >= 4)
        code, change = fields[1], fields[2]
        require(matches(r"[A-Z0-9]{1,5}", code) and matches(r"[0-9]{1,3}", change))
        require(code not in table.stops)
        table.stops[code] = (int(change), " ".join(fields[3:]))
    elif word == "walk":
        require(len(fields) == 4)
        a, b, minutes = fields[1:]
        require(a != b and matches(r"[0-9]{1,3}", minutes) and int(minutes) > 0)
        require(b not in table.walks.get(a, {}))
        table.walks.setdefault(a, {})[b] = int(minutes)
        table.walks.setdefault(b, {})[a] = int(minutes)
    elif word == "service":
        require(len(fields) == 6)
        ident, kind, days, base, step = fields[1:]
        require(matches(r"[A-Za-z0-9-]+", ident) and matches(r"[a-z]+", kind))
        require(matches(r"[1-7]+", days) and list(days) == sorted(set(days)))
        require(ident not in table.services)
        service = Service(ident, kind, {int(d) - 1 for d in days}, cents(base), cents(step))
        table.services[ident] = service
    elif word == "call":
        require(len(fields) == 4 and service is not None)
        code, arr, dep = fields[1:]
        times = []
        for text in (arr, dep):
            value = None if text == "-" else clock(text, 47)
            require(value is not None or text == "-")
            times.append(value)
        service.calls.append((code, times[0], times[1]))
    else:
        raise BadTimetable
    return service


def check_services(table):
    for code, neighbours in table.walks.items():
        require(code in table.stops and all(c in table.stops for c in neighbours))
    for service in table.services.values():
        calls = service.calls
        require(len(calls) >= 2)
        require(len({c[0] for c in calls}) == len(calls))
        for i, (code, arr, dep) in enumerate(calls):
            require(code in table.stops)
            require((arr is None) == (i == 0))
            require((dep is None) == (i == len(calls) - 1))
            if arr is not None and dep is not None:
                require(dep >= arr)
            if i:
                require(arr > calls[i - 1][2])


def load(paths):
    require(paths)
    table = Timetable()
    for path in paths:
        try:
            with open(path, encoding="latin-1", newline="") as handle:
                text = handle.read()
        except (OSError, ValueError):
            raise BadTimetable
        service = None
        for fields in lines_of(text):
            service = parse_line(table, fields, service)
    check_services(table)
    return table


class Question:
    pass


def parse_question(fields):
    """The question, or None if it cannot be read."""
    if len(fields) < 5:
        return None
    q = Question()
    q.origin, q.target, q.mode, day, time = fields[:5]
    q.time = clock(time, 23)
    if q.mode not in ("after", "by") or day not in DAYS or q.time is None:
        return None
    q.day = DAYS.index(day)
    q.via, q.without = None, set()
    numbers = {}
    rest = fields[5:]
    if len(rest) % 2:
        return None
    for name, value in zip(rest[::2], rest[1::2]):
        if name == "without":
            if not matches(r"[a-z]+", value):
                return None
            q.without.add(value)
            continue
        if name == "via" and q.via is None:
            q.via = value
            continue
        pattern = {"changes": r"[0-6]", "adults": r"[0-9]{1,2}", "children": r"[0-9]{1,2}"}.get(name)
        if pattern is None or name in numbers or not matches(pattern, value):
            return None
        numbers[name] = int(value)
    q.changes = numbers.get("changes", 3)
    q.adults = numbers.get("adults", 1)
    q.children = numbers.get("children", 0)
    return q if q.adults + q.children else None


def trip_instances(table, without, low, high):
    """(service, start of its day) for every run that may lie inside [low, high]."""
    for service in table.services.values():
        if service.kind in without:
            continue
        for day in range((low - 2879) // DAY, high // DAY + 1):
            if day % 7 in service.days:
                yield service, day * DAY


def keep(store, key, value):
    if key not in store or value[0] < store[key][0]:
        store[key] = value


# A label is (order, legs): order = (-leave, ride keys), smaller is better; a ride
# key is (departure, ID, boarding code, alighting code), a leg adds what printing needs.

def ride(trips, boarders, via, high):
    """Extend labels by one ride.

    boarders(code, departure) yields (flag, label) pairs that may board there.
    The result maps (stop, arrival, flag) to the best label.
    """
    result = {}
    for service, offset in trips:
        aboard = {}  # flag -> (order so far, label, boarding index)
        calls = service.calls
        for j, (code, arr, dep) in enumerate(calls):
            if code == via and False in aboard:
                keep(aboard, True, aboard.pop(False))
            if arr is not None and offset + arr <= high:
                for flag, ((neg_leave, keys), (_, legs), i) in aboard.items():
                    board, departure = calls[i][0], offset + calls[i][2]
                    new_key = (departure, service.ident, board, code)
                    leg = (board, departure, code, offset + arr, service, j - i)
                    keep(result, (code, offset + arr, flag),
                         ((neg_leave, keys + (new_key,)), legs + (leg,)))
            if dep is not None:
                departure = offset + dep
                for flag, label in boarders(code, departure):
                    neg_leave, keys = label[0]
                    order = (neg_leave, keys + ((departure, service.ident, code),))
                    keep(aboard, flag or code == via, (order, label, j))
    return result


def first_boarders(starts, flag, low):
    def boarders(code, departure):
        minutes = starts.get(code)
        if minutes is not None and departure - minutes >= low:
            yield flag, ((minutes - departure, ()), ())
    return boarders


def later_boarders(table, states):
    waiting = {}  # (stop, flag) -> [(ready time, label)]
    for (code, arrival, flag), label in states.items():
        options = [(code, table.stops[code][0])]
        options += table.walks.get(code, {}).items()
        for stop, minutes in options:
            waiting.setdefault((stop, flag), []).append((arrival + minutes, label))
    index = {}
    for (stop, flag), entries in waiting.items():
        entries.sort(key=lambda e: e[0])
        times, best = [], []
        for ready, label in entries:
            if best and best[-1][0] <= label[0]:
                label = best[-1]
            times.append(ready)
            best.append(label)
        index.setdefault(stop, []).append((flag, times, best))

    def boarders(code, departure):
        for flag, times, best in index.get(code, ()):
            n = bisect_right(times, departure)
            if n:
                yield flag, best[n - 1]
    return boarders


def search(table, q):
    """The options, fewest rides first: (leave, arrive, rides, legs)."""
    after = q.mode == "after"
    when = q.day * DAY + q.time
    low, high = (when, when + DAY) if after else (when - DAY, when)
    options = []

    def better(leave, arrive):
        if after:
            return all(arrive < o[1] for o in options)
        return all(leave > o[0] for o in options)

    direct = table.walks.get(q.origin, {}).get(q.target)
    start_flag = q.via in (None, q.origin, q.target)
    if direct is not None and start_flag:
        leave = when if after else when - direct
        options.append((leave, leave + direct, 0, ()))

    starts = dict(table.walks.get(q.origin, {}))
    starts[q.origin] = 0
    finishes = dict(table.walks.get(q.target, {}))
    finishes[q.target] = 0
    trips = list(trip_instances(table, q.without, low, high))
    boarders = first_boarders(starts, start_flag, low)
    for count in range(1, q.changes + 2):
        states = ride(trips, boarders, q.via, high)
        if not states:
            break
        best = None
        for (code, arrival, flag), (order, legs) in states.items():
            if not flag or code not in finishes:
                continue
            arrive = arrival + finishes[code]
            if arrive > high:
                continue
            leave = -order[0]
            primary = (arrive, -leave) if after else (-leave, arrive)
            rank = (primary, order[1])
            if best is None or rank < best[0]:
                best = (rank, leave, arrive, legs)
        if best and better(best[1], best[2]):
            options.append((best[1], best[2], count, best[3]))
        boarders = later_boarders(table, states)
    return options


def stamp(minutes):
    day, rest = divmod(minutes, DAY)
    return "%s %02d:%02d" % (DAYS[day % 7], rest // 60, rest % 60)


def money(value):
    return "%d.%02d" % divmod(value, 100)


def price(q, legs):
    total = 0
    for leg in legs:
        service, stops = leg[4], leg[5]
        adult = service.base + service.step * stops
        total += q.adults * adult + q.children * ((adult + 1) // 2)
    if q.adults + q.children >= 10:
        total = (total * 4 + 4) // 5
    return total


def plural(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def leg_lines(table, q, leave, arrive, legs):
    def name(code):
        return table.stops[code][1]

    def line(start, a, end, b, what):
        return "  %s %s - %s %s: %s" % (stamp(start), name(a), stamp(end), name(b), what)

    if not legs:
        yield line(leave, q.origin, arrive, q.target, "walk")
        return
    here, now = q.origin, None
    for board, departure, alight, arrival, service, stops in legs:
        if board != here:
            minutes = table.walks[here][board]
            start = departure - minutes if now is None else now
            yield line(start, here, start + minutes, board, "walk")
        yield line(departure, board, arrival, alight,
                   "%s %s, %s" % (service.kind, service.ident, plural(stops, "stop")))
        here, now = alight, arrival
    if here != q.target:
        yield line(now, here, arrive, q.target, "walk")


def answer(table, number, q):
    """(lines of the block, whether the question was wrong)."""
    if q is None:
        return ["Question %d: cannot be read" % number], True
    for code in (q.origin, q.target, q.via):
        if code is not None and code not in table.stops:
            return ["Question %d: unknown stop %s" % (number, code)], True
    if q.origin == q.target:
        return ["Question %d: start and end are the same" % number], True
    lines = ["Question %d: %s to %s, %s %s" % (number, q.origin, q.target, q.mode,
                                               stamp(q.day * DAY + q.time))]
    options = search(table, q)
    for k, (leave, arrive, rides, legs) in enumerate(options, 1):
        length = arrive - leave
        lines.append("Option %d: leave %s, arrive %s, %d:%02d h, %s, %s" % (
            k, stamp(leave), stamp(arrive), length // 60, length % 60,
            plural(max(rides - 1, 0), "change"), money(price(q, legs))))
        lines.extend(leg_lines(table, q, leave, arrive, legs))
    if not options:
        lines.append("No connection.")
    return lines, False


def main(argv):
    try:
        table = load(argv)
    except BadTimetable:
        print("journey: bad timetable", file=sys.stderr)
        return 2
    text = sys.stdin.buffer.read().decode("latin-1")
    status = 0
    for number, fields in enumerate(lines_of(text), 1):
        lines, wrong = answer(table, number, parse_question(fields))
        if number > 1:
            print()
        print("\n".join(lines))
        if wrong:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
