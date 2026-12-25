#!/usr/bin/env python3
"""journey: connections for a travel club (see journey.txt)."""
import re
import sys

DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CODE_RE = re.compile(r"[A-Z0-9]{1,5}\Z")
MONEY_RE = re.compile(r"[0-9]+\.[0-9]{2}\Z")
INF = 10 ** 9


class TimetableError(Exception):
    pass


def require(condition):
    if not condition:
        raise TimetableError()


def fields_of(line):
    """Fields of a line, or an empty list for empty and comment lines."""
    line = line.strip(" \t")
    if not line or line.startswith("#"):
        return []
    return re.split(r"[ \t]+", line)


def parse_time(text, max_hour):
    require(re.match(r"[0-9]{2}:[0-9]{2}\Z", text))
    hours, minutes = int(text[:2]), int(text[3:])
    require(hours <= max_hour and minutes <= 59)
    return hours * 60 + minutes


def cents(text):
    require(MONEY_RE.match(text))
    whole, part = text.split(".")
    return int(whole) * 100 + int(part)


class Timetable:
    def __init__(self):
        self.stops = {}     # code -> (change minutes, name)
        self.walks = {}     # code -> {code: minutes}
        self.services = {}  # id -> service dict

    def read(self, path):
        try:
            with open(path, encoding="latin-1") as handle:
                text = handle.read()
        except (OSError, ValueError):
            raise TimetableError()
        service = None
        for line in text.split("\n"):
            f = fields_of(line)
            if not f:
                continue
            if f[0] == "stop":
                require(len(f) >= 4 and CODE_RE.match(f[1]))
                require(re.match(r"[0-9]{1,3}\Z", f[2]))
                require(f[1] not in self.stops)
                self.stops[f[1]] = (int(f[2]), " ".join(f[3:]))
            elif f[0] == "walk":
                require(len(f) == 4 and CODE_RE.match(f[1]) and CODE_RE.match(f[2]))
                require(f[1] != f[2] and re.match(r"[0-9]{1,3}\Z", f[3]))
                minutes = int(f[3])
                require(minutes > 0 and f[2] not in self.walks.get(f[1], {}))
                self.walks.setdefault(f[1], {})[f[2]] = minutes
                self.walks.setdefault(f[2], {})[f[1]] = minutes
            elif f[0] == "service":
                require(len(f) == 6)
                _, ident, kind, days, base, step = f
                require(re.match(r"[A-Za-z0-9-]+\Z", ident))
                require(re.match(r"[a-z]+\Z", kind))
                require(re.match(r"[1-7]+\Z", days))
                require(all(a < b for a, b in zip(days, days[1:])))
                require(ident not in self.services)
                service = {"id": ident, "kind": kind,
                           "days": {int(d) - 1 for d in days},
                           "base": cents(base), "step": cents(step),
                           "calls": []}
                self.services[ident] = service
            elif f[0] == "call":
                require(len(f) == 4 and service is not None and CODE_RE.match(f[1]))
                arrival = None if f[2] == "-" else parse_time(f[2], 47)
                departure = None if f[3] == "-" else parse_time(f[3], 47)
                service["calls"].append((f[1], arrival, departure))
            else:
                raise TimetableError()

    def check(self):
        for code in self.walks:
            require(code in self.stops)
        for service in self.services.values():
            calls = service["calls"]
            require(len(calls) >= 2)
            require(len({c[0] for c in calls}) == len(calls))
            last = len(calls) - 1
            for index, (code, arrival, departure) in enumerate(calls):
                require(code in self.stops)
                require((arrival is None) == (index == 0))
                require((departure is None) == (index == last))
                if arrival is not None and departure is not None:
                    require(departure >= arrival)
                if index:
                    require(arrival > calls[index - 1][2])


class Search:
    """Searches for one question. Times are minutes from Monday 00:00."""

    def __init__(self, table, question, window_start, window_end):
        self.table = table
        self.origin = question["from"]
        self.target = question["to"]
        via = question["via"]
        self.via = None if via in (None, self.origin, self.target) else via
        self.need = 1 if self.via else 0
        # A run is (service, offset, via index or -1).
        self.runs = []
        for service in table.services.values():
            if service["kind"] in question["without"]:
                continue
            codes = [c[0] for c in service["calls"]]
            via_at = codes.index(self.via) if self.via in codes else -1
            for day in range(window_start // 1440 - 2, window_end // 1440 + 1):
                if day % 7 in service["days"]:
                    self.runs.append((service, day * 1440, via_at))

    def walks_from(self, code):
        return self.table.walks.get(code, {})

    def first_walks(self):
        """Stops where the first ride may start, with minutes of walking."""
        stops = {self.origin: 0}
        stops.update(self.walks_from(self.origin))
        return stops

    def final_minutes(self, code):
        if code == self.target:
            return 0
        return self.walks_from(code).get(self.target)

    def earliest_arrivals(self, start, rides):
        """Earliest arrival for each number of rides 1..rides, leaving >= start."""
        # ready[(stop, need)] = earliest departure possible there
        ready = {(s, self.need): start + w for s, w in self.first_walks().items()}
        result = {}
        for count in range(1, rides + 1):
            arrived = {}
            for service, offset, via_at in self.runs:
                calls = service["calls"]
                # aboard[need]: can be on this run, with the via still needed or not
                aboard = [False, False]
                for i, (code, arrival, departure) in enumerate(calls):
                    if i == via_at and aboard[1]:
                        aboard = [True, False]
                    if i:
                        for need in (0, 1):
                            if not aboard[need]:
                                continue
                            key = (code, need)
                            if offset + arrival < arrived.get(key, INF):
                                arrived[key] = offset + arrival
                    if departure is not None:
                        for need in (0, 1):
                            if offset + departure >= ready.get((code, need), INF):
                                aboard[0 if i == via_at else need] = True
            best = INF
            ready = {}
            for (code, need), time in arrived.items():
                walk = self.final_minutes(code)
                if walk is not None and not need:
                    best = min(best, time + walk)
                changes = [(code, self.table.stops[code][0])]
                changes.extend(self.walks_from(code).items())
                for stop, minutes in changes:
                    key = (stop, need)
                    if time + minutes < ready.get(key, INF):
                        ready[key] = time + minutes
            if best < INF:
                result[count] = best
            if not ready:
                break
        return result

    def alight_ok(self, code, time, need, remaining, latest, deadline):
        """May the journey go on after alighting, with `remaining` more rides?"""
        if remaining == 0:
            walk = self.final_minutes(code)
            return not need and walk is not None and time + walk <= deadline
        table = latest[remaining]
        if table.get((code, need), -INF) >= time + self.table.stops[code][0]:
            return True
        return any(table.get((stop, need), -INF) >= time + minutes
                   for stop, minutes in self.walks_from(code).items())

    def latest_departures(self, deadline, rides):
        """latest[r][(stop, need)]: last departure that completes r rides."""
        latest = [None]
        for count in range(1, rides + 1):
            table = {}
            for service, offset, via_at in self.runs:
                calls = service["calls"]
                beyond = [False, False]  # [need 0 after via, need 1 before via]
                any_done = False         # need 0, any later call
                any_open = False         # need 1, any later call
                for i in range(len(calls) - 2, -1, -1):
                    j = i + 1
                    code, arrival, _ = calls[j]
                    time = offset + arrival
                    done = self.alight_ok(code, time, 0, count - 1, latest, deadline)
                    open_ = self.alight_ok(code, time, 1, count - 1, latest, deadline) \
                        if self.via else False
                    any_done = any_done or done
                    any_open = any_open or open_
                    if via_at >= 0:
                        if j >= via_at:
                            beyond[0] = beyond[0] or done
                        else:
                            beyond[1] = beyond[1] or open_
                    stop, _, departure = calls[i]
                    departure += offset
                    for need, ok in ((0, any_done),
                                     (1, (beyond[0] or beyond[1])
                                      if 0 <= i <= via_at else any_open)):
                        if ok and departure > table.get((stop, need), -INF):
                            table[(stop, need)] = departure
            latest.append(table)
        return latest

    def latest_leave(self, latest, rides):
        best = -INF
        for stop, walk in self.first_walks().items():
            departure = latest[rides].get((stop, self.need), -INF)
            best = max(best, departure - walk)
        return best

    def pick_rides(self, latest, rides, leave, deadline):
        """The smallest ride sequence leaving at `leave`, arriving by deadline."""
        chosen = []
        need = self.need
        # stop -> (earliest departure, latest departure)
        places = {s: (leave + w, leave + w) for s, w in self.first_walks().items()}
        for remaining in range(rides - 1, -1, -1):
            best = None
            for service, offset, via_at in self.runs:
                calls = service["calls"]
                for i in range(len(calls) - 1):
                    board = calls[i][0]
                    if board not in places:
                        continue
                    departure = offset + calls[i][2]
                    low, high = places[board]
                    if not low <= departure <= high:
                        continue
                    for j in range(i + 1, len(calls)):
                        alight = calls[j][0]
                        key = (departure, service["id"], board, alight)
                        if best is not None and key >= best[0]:
                            continue
                        left = 0 if i <= via_at <= j else need
                        time = offset + calls[j][1]
                        if self.alight_ok(alight, time, left, remaining, latest, deadline):
                            best = (key, service, j - i, time, left)
            (departure, _, board, alight), service, stops, arrival, need = best
            chosen.append((departure, arrival, board, alight, service, stops))
            places = {alight: (arrival + self.table.stops[alight][0], INF)}
            for stop, minutes in self.walks_from(alight).items():
                places[stop] = (arrival + minutes, INF)
        return chosen


def answer(table, question):
    """List of options (leave, arrive, rides), fewest rides first."""
    after = question["mode"] == "after"
    time = question["day"] * 1440 + question["time"]
    start, end = (time, time + 1440) if after else (time - 1440, time)
    search = Search(table, question, start, end)
    origin, target = question["from"], question["to"]
    options = []
    best = None
    walk = table.walks.get(origin, {}).get(target)
    if walk is not None and question["via"] in (None, origin, target):
        leave = time if after else time - walk
        options.append((leave, leave + walk, []))
        best = leave + walk if after else leave
    rides = question["changes"] + 1
    if after:
        arrivals = search.earliest_arrivals(time, rides)
    else:
        backward = search.latest_departures(time, rides)
    for count in range(1, rides + 1):
        if after:
            arrive = arrivals.get(count, INF)
            if arrive > end or (best is not None and arrive >= best):
                continue
            latest = search.latest_departures(arrive, count)
            leave = search.latest_leave(latest, count)
            best = arrive
        else:
            leave = search.latest_leave(backward, count)
            if leave < start or (best is not None and leave <= best):
                continue
            arrive = search.earliest_arrivals(leave, count)[count]
            latest = search.latest_departures(arrive, count)
            best = leave
        options.append((leave, arrive, search.pick_rides(latest, count, leave, arrive)))
    return options


def parse_question(fields):
    """The question as a dict, or None if it cannot be read."""
    if len(fields) < 5 or fields[2] not in ("after", "by") or fields[3] not in DAYS:
        return None
    try:
        time = parse_time(fields[4], 23)
    except TimetableError:
        return None
    question = {"from": fields[0], "to": fields[1], "mode": fields[2],
                "day": DAYS.index(fields[3]), "time": time, "via": None,
                "changes": 3, "without": set(), "adults": 1, "children": 0}
    patterns = {"via": r".+", "changes": r"[0-6]\Z", "without": r"[a-z]+\Z",
                "adults": r"[0-9]{1,2}\Z", "children": r"[0-9]{1,2}\Z"}
    seen = set()
    rest = fields[5:]
    if len(rest) % 2:
        return None
    for name, value in zip(rest[::2], rest[1::2]):
        if name not in patterns or not re.match(patterns[name], value):
            return None
        if name == "without":
            question["without"].add(value)
            continue
        if name in seen:
            return None
        seen.add(name)
        question[name] = value if name == "via" else int(value)
    if question["adults"] + question["children"] < 1:
        return None
    return question


def day_time(minutes):
    day, rest = divmod(minutes, 1440)
    return "%s %02d:%02d" % (DAYS[day % 7], rest // 60, rest % 60)


def cost(question, rides):
    adult = child = 0
    for ride in rides:
        price = ride[4]["base"] + ride[4]["step"] * ride[5]
        adult += price
        child += (price + 1) // 2
    total = question["adults"] * adult + question["children"] * child
    if question["adults"] + question["children"] >= 10:
        total = (total * 4 + 4) // 5
    return "%d.%02d" % divmod(total, 100)


def format_option(table, question, number, option):
    leave, arrive, rides = option
    duration = arrive - leave
    changes = max(len(rides) - 1, 0)
    lines = ["Option %d: leave %s, arrive %s, %d:%02d h, %d change%s, %s" % (
        number, day_time(leave), day_time(arrive), duration // 60, duration % 60,
        changes, "" if changes == 1 else "s", cost(question, rides))]

    def walk_line(begin, finish, a, b):
        lines.append("  %s %s - %s %s: walk" % (
            day_time(begin), table.stops[a][1], day_time(finish), table.stops[b][1]))

    position, time = question["from"], None
    for departure, arrival, board, alight, service, stops in rides:
        if board != position:
            minutes = table.walks[position][board]
            begin = departure - minutes if time is None else time
            walk_line(begin, begin + minutes, position, board)
        lines.append("  %s %s - %s %s: %s %s, %d stop%s" % (
            day_time(departure), table.stops[board][1], day_time(arrival),
            table.stops[alight][1], service["kind"], service["id"], stops,
            "" if stops == 1 else "s"))
        position, time = alight, arrival
    if position != question["to"]:
        begin = leave if time is None else time
        walk_line(begin, arrive, position, question["to"])
    return lines


def main(argv):
    table = Timetable()
    try:
        require(argv)
        for path in argv:
            table.read(path)
        table.check()
    except TimetableError:
        print("journey: bad or missing timetable", file=sys.stderr)
        return 2
    text = sys.stdin.buffer.read().decode("latin-1")
    status = 0
    number = 0
    blocks = []
    for line in re.split(r"\r?\n", text):
        fields = fields_of(line)
        if not fields:
            continue
        number += 1
        question = parse_question(fields)
        error = None
        if question is None:
            error = "cannot be read"
        else:
            codes = [question["from"], question["to"], question["via"]]
            unknown = [c for c in codes if c is not None and c not in table.stops]
            if unknown:
                error = "unknown stop %s" % unknown[0]
            elif codes[0] == codes[1]:
                error = "start and end are the same"
        if error:
            status = 1
            blocks.append(["Question %d: %s" % (number, error)])
            continue
        block = ["Question %d: %s to %s, %s %s %s" % (
            number, question["from"], question["to"], question["mode"],
            DAYS[question["day"]], "%02d:%02d" % divmod(question["time"], 60))]
        options = answer(table, question)
        for index, option in enumerate(options, 1):
            block.extend(format_option(table, question, index, option))
        if not options:
            block.append("No connection.")
        blocks.append(block)
    if blocks:
        sys.stdout.write("\n\n".join("\n".join(b) for b in blocks) + "\n")
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
