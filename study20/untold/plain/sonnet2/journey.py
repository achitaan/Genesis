#!/usr/bin/env python3
"""Connections for a travel club: journey.py TIMETABLE [TIMETABLE ...]"""
import re
import sys
from bisect import bisect_left

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CODE = re.compile(r"[A-Z0-9]{1,5}")
MINUTES = re.compile(r"[0-9]{1,3}")
CLOCK = re.compile(r"(?:[0-3][0-9]|4[0-7]):[0-5][0-9]")
MONEY = re.compile(r"([0-9]+)\.([0-9]{2})")


class BadInput(Exception):
    pass


def require(condition):
    if not condition:
        raise BadInput()


def fields_of(line):
    """Fields of a line; empty for blank and comment lines."""
    stripped = line.strip(" \t")
    if not stripped or stripped.startswith("#"):
        return []
    return re.split(r"[ \t]+", stripped)


def clock(text):
    hours, minutes = text.split(":")
    return int(hours) * 60 + int(minutes)


def money(text):
    match = MONEY.fullmatch(text)
    require(match)
    return int(match.group(1)) * 100 + int(match.group(2))


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident, self.kind, self.days = ident, kind, days
        self.base, self.step = base, step
        self.calls = []  # (code, arrival or None, departure or None)

    def validate(self):
        require(len(self.calls) >= 2)
        require(len({c[0] for c in self.calls}) == len(self.calls))
        last = len(self.calls) - 1
        previous = None
        for index, (_, arrival, departure) in enumerate(self.calls):
            require((arrival is None) == (index == 0))
            require((departure is None) == (index == last))
            if arrival is not None and departure is not None:
                require(departure >= arrival)
            if arrival is not None:
                require(arrival > previous)
            previous = departure


class Timetable:
    def __init__(self):
        self.stops = {}  # code -> (change, name)
        self.walks = {}  # code -> {code: minutes}
        self.services = {}

    def add_walk(self, a, b, minutes):
        require(a != b and b not in self.walks.get(a, {}))
        self.walks.setdefault(a, {})[b] = minutes
        self.walks.setdefault(b, {})[a] = minutes

    def load(self, paths):
        require(paths)
        for path in paths:
            try:
                with open(path, "rb") as handle:
                    text = handle.read().decode("latin-1")
            except OSError:
                raise BadInput()
            self.load_text(text)
        used = set(self.walks)
        for service in self.services.values():
            service.validate()
            used.update(c[0] for c in service.calls)
        require(used <= set(self.stops))

    def load_text(self, text):
        service = None
        for line in text.split("\n"):
            fields = fields_of(line)
            if not fields:
                continue
            keyword, args = fields[0], fields[1:]
            if keyword == "stop":
                require(len(args) >= 3)
                require(CODE.fullmatch(args[0]) and MINUTES.fullmatch(args[1]))
                require(args[0] not in self.stops)
                self.stops[args[0]] = (int(args[1]), " ".join(args[2:]))
            elif keyword == "walk":
                require(len(args) == 3 and MINUTES.fullmatch(args[2]) and int(args[2]) > 0)
                self.add_walk(args[0], args[1], int(args[2]))
            elif keyword == "service":
                require(len(args) == 5)
                ident, kind, days, base, step = args
                require(re.fullmatch(r"[A-Za-z0-9-]+", ident) and re.fullmatch(r"[a-z]+", kind))
                require(re.fullmatch(r"1?2?3?4?5?6?7?", days) and days)
                require(ident not in self.services)
                service = Service(ident, kind, {int(d) - 1 for d in days}, money(base), money(step))
                self.services[ident] = service
            elif keyword == "call":
                require(service is not None and len(args) == 3)
                times = []
                for word in args[1:]:
                    require(word == "-" or CLOCK.fullmatch(word))
                    times.append(None if word == "-" else clock(word))
                service.calls.append((args[0], times[0], times[1]))
            else:
                raise BadInput()


class Question:
    def __init__(self, fields):
        """Raises BadInput if the line does not have the form of a question."""
        require(len(fields) >= 5)
        self.origin, self.target, self.mode, day, time = fields[:5]
        require(self.mode in ("after", "by") and day in DAYS)
        require(re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", time))
        self.time = DAYS.index(day) * 1440 + clock(time)
        self.via, self.max_changes, self.adults, self.children = None, 3, 1, 0
        self.without = set()
        rest = fields[5:]
        require(len(rest) % 2 == 0)
        seen = set()
        for name, value in zip(rest[::2], rest[1::2]):
            if name == "without":
                require(re.fullmatch(r"[a-z]+", value))
                self.without.add(value)
                continue
            require(name not in seen)
            seen.add(name)
            if name == "via":
                self.via = value
            elif name == "changes":
                require(re.fullmatch(r"[0-6]", value))
                self.max_changes = int(value)
            elif name in ("adults", "children"):
                require(re.fullmatch(r"[0-9]{1,2}", value))
                setattr(self, name, int(value))
            else:
                raise BadInput()
        require(self.adults + self.children >= 1)


class Search:
    """Best journey for each number of rides, found from the last ride backwards.

    A ride is (departure, service id, boarding, alighting, arrival, stops); tuples
    of rides therefore compare in the order the tie rule asks for.
    """

    def __init__(self, table, question):
        self.table, self.q = table, question
        self.after = question.mode == "after"
        self.low = question.time if self.after else question.time - 1440
        self.high = self.low + 1440
        self.trips = []  # (service, offset)
        for service in table.services.values():
            if service.kind in question.without:
                continue
            for day in range(self.low // 1440 - 2, self.high // 1440 + 1):
                if day % 7 in service.days:
                    self.trips.append((service, day * 1440))
        self.departures = {}  # stop -> [(time, trip, call index)]
        for number, (service, offset) in enumerate(self.trips):
            for index, (code, _, departure) in enumerate(service.calls[:-1]):
                time = departure + offset
                if self.low <= time <= self.high:
                    self.departures.setdefault(code, []).append((time, number, index))
        for entries in self.departures.values():
            entries.sort()
        self.need_via = question.via not in (None, question.origin, question.target)

    def onward(self, stop, arrival, layer):
        """Best (arrival, rides) after alighting at stop, given the next layer."""
        best = None
        options = [(stop, arrival + self.table.stops[stop][0])]
        options += [(other, arrival + m) for other, m in self.table.walks.get(stop, {}).items()]
        for place, ready in options:
            if place not in layer:
                continue
            times, suffix = layer[place]
            found = suffix[bisect_left(times, ready)]
            if found is not None and (best is None or found < best):
                best = found
        return best

    def from_departure(self, number, index, need, previous):
        """Best (arrival, rides) when boarding this trip here."""
        service, offset = self.trips[number]
        code, _, departure = service.calls[index]
        best = None
        still = need and code != self.q.via
        for later in range(index + 1, len(service.calls)):
            stop, arrival, _ = service.calls[later]
            arrival += offset
            if arrival > self.high:
                break
            still = still and stop != self.q.via
            if previous is None:
                if still:
                    continue
                if stop == self.q.target:
                    end = arrival
                elif self.q.target in self.table.walks.get(stop, {}):
                    end = arrival + self.table.walks[stop][self.q.target]
                else:
                    continue
                rest = (end, ())
            else:
                rest = self.onward(stop, arrival, previous[still])
                if rest is None:
                    continue
            ride = (departure + offset, service.ident, code, stop, arrival, later - index)
            found = (rest[0], (ride,) + rest[1])
            if best is None or found < best:
                best = found
        return best

    def layer(self, previous):
        """For each need flag and stop: departure times and suffix minima."""
        result = {}
        for need in ({False, True} if self.need_via else {False}):
            result[need] = {}
            for stop, entries in self.departures.items():
                suffix = [None] * (len(entries) + 1)
                for i in range(len(entries) - 1, -1, -1):
                    found = self.from_departure(entries[i][1], entries[i][2], need, previous)
                    best = suffix[i + 1]
                    if found is not None and (best is None or found < best):
                        best = found
                    suffix[i] = best
                result[need][stop] = ([e[0] for e in entries], suffix)
        result.setdefault(True, result[False])
        return result

    def best_start(self, layer):
        """Best (leave, arrive, rides) over all first departures."""
        q = self.q
        starts = [(q.origin, 0)] + list(self.table.walks.get(q.origin, {}).items())
        best_key, best = None, None
        for stop, walk in starts:
            entries = self.departures.get(stop, [])
            for time, number, index in entries:
                leave = time - walk
                if leave < self.low:
                    continue
                suffix_need = self.need_via
                found = self.from_departure(number, index, suffix_need, layer)
                if found is None:
                    continue
                arrive, rides = found
                if arrive > self.high:
                    continue
                key = (arrive, -leave, rides) if self.after else (-leave, arrive, rides)
                if best_key is None or key < best_key:
                    best_key, best = key, (leave, arrive, rides)
        return best

    def options(self):
        q = self.q
        found = []
        walk = self.table.walks.get(q.origin, {}).get(q.target)
        if walk is not None and not self.need_via:
            leave = q.time if self.after else q.time - walk
            found.append((leave, leave + walk, ()))
        previous = None
        for _ in range(q.max_changes + 1):
            best = self.best_start(previous)
            if best is not None:
                better = all(
                    (best[1] < o[1]) if self.after else (best[0] > o[0]) for o in found)
                if better:
                    found.append(best)
            previous = self.layer(previous)
        return found


def stamp(time):
    day, minute = divmod(time, 1440)
    return "%s %02d:%02d" % (DAYS[day % 7], minute // 60, minute % 60)


def price(table, question, rides):
    adult = child = 0
    for ride in rides:
        service = table.services[ride[1]]
        fare = service.base + service.step * ride[5]
        adult += fare
        child += (fare + 1) // 2
    total = adult * question.adults + child * question.children
    if question.adults + question.children >= 10:
        total = (total * 4 + 4) // 5
    return "%d.%02d" % divmod(total, 100)


def describe(table, question, number, option):
    leave, arrive, rides = option
    changes = max(len(rides) - 1, 0)
    hours, minutes = divmod(arrive - leave, 60)
    lines = ["Option %d: leave %s, arrive %s, %d:%02d h, %d change%s, %s" % (
        number, stamp(leave), stamp(arrive), hours, minutes, changes,
        "" if changes == 1 else "s", price(table, question, rides))]

    def name(code):
        return table.stops[code][1]

    def walk_line(start, a, b):
        end = start + table.walks[a][b]
        lines.append("  %s %s - %s %s: walk" % (stamp(start), name(a), stamp(end), name(b)))

    place, time = question.origin, None
    for departure, ident, board, alight, arrival, stops in rides:
        if board != place:
            walk_line(departure - table.walks[place][board] if time is None else time, place, board)
        lines.append("  %s %s - %s %s: %s %s, %d stop%s" % (
            stamp(departure), name(board), stamp(arrival), name(alight),
            table.services[ident].kind, ident, stops, "" if stops == 1 else "s"))
        place, time = alight, arrival
    if place != question.target:
        walk_line(leave if time is None else time, place, question.target)
    return lines


def answer(table, number, fields):
    """Returns (lines, is_wrong)."""
    try:
        q = Question(fields)
    except BadInput:
        return ["Question %d: cannot be read" % number], True
    for code in (q.origin, q.target, q.via):
        if code is not None and code not in table.stops:
            return ["Question %d: unknown stop %s" % (number, code)], True
    if q.origin == q.target:
        return ["Question %d: start and end are the same" % number], True
    lines = ["Question %d: %s to %s, %s %s" % (number, q.origin, q.target, q.mode, stamp(q.time))]
    options = Search(table, q).options()
    for k, option in enumerate(options, 1):
        lines += describe(table, q, k, option)
    if not options:
        lines.append("No connection.")
    return lines, False


def main(argv):
    table = Timetable()
    try:
        table.load(argv)
    except BadInput:
        return 2
    status, number = 0, 0
    for line in sys.stdin.buffer.read().decode("latin-1").split("\n"):
        fields = fields_of(line)
        if not fields:
            continue
        number += 1
        lines, wrong = answer(table, number, fields)
        if number > 1:
            print()
        print("\n".join(lines))
        if wrong:
            status = 1
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
