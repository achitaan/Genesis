"""Journey - connections for a travel club (see journey.txt)."""
import re
import sys
from bisect import bisect_left

DAY = 1440
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CODE = re.compile(r"[A-Z0-9]{1,5}")
SERVICE_ID = re.compile(r"[A-Za-z0-9-]+")
KIND = re.compile(r"[a-z]+")
MONEY = re.compile(r"[0-9]+\.[0-9]{2}")
MINUTES = re.compile(r"[0-9]{1,3}")
CLOCK = re.compile(r"([0-9]{2}):([0-5][0-9])")


class InputError(Exception):
    """The timetable cannot be used."""


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident = ident
        self.kind = kind
        self.days = days        # set of 0 (Monday) .. 6
        self.base = base        # cents
        self.step = step
        self.calls = []         # (code, arrival or None, departure or None)

    def position(self, code):
        return next(i for i, call in enumerate(self.calls) if call[0] == code)


def split_fields(line):
    """The fields of a line; empty for lines that are to be ignored."""
    fields = [field for field in re.split(r"[ \t]+", line) if field]
    return [] if fields and fields[0].startswith("#") else fields


def parse_clock(text, hours):
    """Minutes since midnight, or None if the text is no time below `hours`."""
    match = CLOCK.fullmatch(text)
    if not match or int(match[1]) >= hours:
        return None
    return int(match[1]) * 60 + int(match[2])


def require(condition):
    if not condition:
        raise InputError


# ---------------------------------------------------------------- timetable

class Timetable:
    def __init__(self, paths):
        self.change = {}
        self.names = {}
        self.walks = {}         # code -> {code: minutes}
        self.services = {}
        for path in paths:
            self._read(path)
        self._check()

    def _read(self, path):
        try:
            with open(path, encoding="latin-1") as file:
                lines = file.read().split("\n")
        except (OSError, ValueError):
            raise InputError from None
        service = None
        for line in lines:
            fields = split_fields(line)
            if not fields:
                continue
            word, args = fields[0], fields[1:]
            if word == "stop":
                self._add_stop(args)
            elif word == "walk":
                self._add_walk(args)
            elif word == "service":
                service = self._add_service(args)
            elif word == "call":
                require(service is not None)
                self._add_call(service, args)
            else:
                raise InputError

    def _add_stop(self, args):
        require(len(args) >= 3 and CODE.fullmatch(args[0]) and MINUTES.fullmatch(args[1]))
        require(args[0] not in self.names)
        self.names[args[0]] = " ".join(args[2:])
        self.change[args[0]] = int(args[1])

    def _add_walk(self, args):
        require(len(args) == 3 and MINUTES.fullmatch(args[2]) and int(args[2]) > 0)
        one, two = args[:2]
        require(CODE.fullmatch(one) and CODE.fullmatch(two) and one != two)
        require(two not in self.walks.get(one, {}))
        self.walks.setdefault(one, {})[two] = int(args[2])
        self.walks.setdefault(two, {})[one] = int(args[2])

    def _add_service(self, args):
        require(len(args) == 5)
        ident, kind, days, base, step = args
        require(SERVICE_ID.fullmatch(ident) and KIND.fullmatch(kind))
        require(re.fullmatch(r"[1-7]+", days) and all(a < b for a, b in zip(days, days[1:])))
        require(MONEY.fullmatch(base) and MONEY.fullmatch(step))
        require(ident not in self.services)
        service = Service(ident, kind, {int(day) - 1 for day in days},
                          int(base.replace(".", "")), int(step.replace(".", "")))
        self.services[ident] = service
        return service

    def _add_call(self, service, args):
        require(len(args) == 3 and CODE.fullmatch(args[0]))
        times = []
        for text in args[1:]:
            time = None if text == "-" else parse_clock(text, 48)
            require(text == "-" or time is not None)
            times.append(time)
        service.calls.append((args[0], times[0], times[1]))

    def _check(self):
        for code in self.walks:
            require(code in self.names)
        for service in self.services.values():
            calls = service.calls
            require(len(calls) >= 2)
            require(len({call[0] for call in calls}) == len(calls))
            last = len(calls) - 1
            previous = None
            for i, (code, arrival, departure) in enumerate(calls):
                require(code in self.names)
                require((arrival is None) == (i == 0))
                require((departure is None) == (i == last))
                if arrival is not None:
                    require(arrival > previous)
                    require(departure is None or departure >= arrival)
                previous = departure


# ---------------------------------------------------------------- questions

class Question:
    def __init__(self, fields):
        """Raises ValueError if the question does not have the right form."""
        if len(fields) < 5:
            raise ValueError
        self.start, self.end, self.mode, self.day, self.clock = fields[:5]
        time = parse_clock(self.clock, 24)
        if self.mode not in ("after", "by") or self.day not in WEEKDAYS or time is None:
            raise ValueError
        # One week later than necessary, so that no time gets negative.
        self.time = (7 + WEEKDAYS.index(self.day)) * DAY + time
        self.without = set()
        options = {"via": None, "changes": "3", "adults": "1", "children": "0"}
        forms = {"via": r".*", "changes": r"[0-6]", "adults": r"[0-9]{1,2}",
                 "children": r"[0-9]{1,2}"}
        seen = set()
        rest = fields[5:]
        if len(rest) % 2:
            raise ValueError
        for name, value in zip(rest[::2], rest[1::2]):
            if name == "without":
                if not KIND.fullmatch(value):
                    raise ValueError
                self.without.add(value)
                continue
            if name not in options or name in seen or not re.fullmatch(forms[name], value):
                raise ValueError
            seen.add(name)
            options[name] = value
        self.via = options["via"]
        self.changes = int(options["changes"])
        self.adults = int(options["adults"])
        self.children = int(options["children"])
        if self.adults + self.children < 1:
            raise ValueError


# ------------------------------------------------------------------- search
#
# Rides are nested tuples (departure, ID, boarding code, alighting code, rest), where rest holds the
# following rides in the same way, () at the end. For journeys with the same number of rides their
# order is the one in which the specification breaks ties. A "plan" is (arrival at the end, rides).

class Search:
    def __init__(self, timetable, question):
        self.table = timetable
        self.question = question
        if question.mode == "after":
            self.low, self.high = question.time, question.time + DAY
        else:
            self.low, self.high = question.time - DAY, question.time
        self.runs = self._runs()

    def _runs(self):
        """The runs of all services in the time window: (ID, calls with absolute times)."""
        runs = []
        first, last = self.low // DAY - 1, self.high // DAY
        for service in self.table.services.values():
            if service.kind in self.question.without:
                continue
            for day in range(first, last + 1):
                if day % 7 not in service.days:
                    continue
                zero = day * DAY
                calls = []
                for code, arrival, departure in service.calls:
                    arrival = None if arrival is None else arrival + zero
                    departure = None if departure is None else departure + zero
                    if arrival is not None and arrival > self.high:
                        break
                    if departure is not None and departure < self.low:
                        continue
                    calls.append((code, arrival, departure))
                if len(calls) >= 2:
                    runs.append((service.ident, calls))
        return runs

    def options(self):
        """The options of the answer: (leave, arrive, rides), fewest rides first."""
        question = self.question
        after = question.mode == "after"
        needs_via = question.via not in (None, question.start, question.end)
        found = []
        walk = self.table.walks.get(question.start, {}).get(question.end)
        if walk is not None and not needs_via:
            if after:
                found.append((question.time, question.time + walk, ()))
            else:
                found.append((question.time - walk, question.time, ()))
        # onward[need](stop, time): best plan after alighting there; need: via is still to be touched
        onward = [self._finish, lambda stop, time: None]
        for _ in range(question.changes + 1):
            plans = self._board(onward, needs_via)
            best = self._best_start(plans[needs_via], after)
            if best and all(best[1] < other[1] if after else best[0] > other[0]
                            for other in found):
                found.append(best)
            onward = [self._connector(plans[0]), self._connector(plans[1])]
        return found

    def _finish(self, stop, time):
        if stop != self.question.end:
            walk = self.table.walks.get(stop, {}).get(self.question.end)
            if walk is None:
                return None
            time += walk
        return (time, ()) if time <= self.high else None

    def _board(self, onward, needs_via):
        """For each stop the best plan for each departure, without and with the need to touch via."""
        via = self.question.via
        plans = ({}, {})
        known = ({}, {})
        for ident, calls in self.runs:
            best = [None, None]         # (arrival at the end, alighting code, rest)
            for i in range(len(calls) - 1, -1, -1):
                code, arrival, departure = calls[i]
                if departure is not None:
                    for need in (0, 1) if needs_via else (0,):
                        plan = best[0 if code == via else need]
                        if plan:
                            plans[need].setdefault(code, []).append(
                                (plan[0], (departure, ident, code, plan[1], plan[2])))
                if i == 0:
                    break
                for need in (0, 1) if needs_via else (0,):
                    place = (code, arrival)
                    if place not in known[need]:
                        known[need][place] = onward[need](code, arrival)
                    plan = known[need][place]
                    if plan:
                        plan = (plan[0], code, plan[1])
                        if best[need] is None or plan < best[need]:
                            best[need] = plan
                if code == via:
                    best[1] = best[0]
        return plans

    def _connector(self, plans):
        """The function that finds the best plan after alighting, given the plans at each stop."""
        tables = {}
        for stop, entries in plans.items():
            entries = sorted(entries, key=lambda plan: plan[1][0])
            times = [plan[1][0] for plan in entries]
            for i in range(len(entries) - 2, -1, -1):
                if entries[i + 1] < entries[i]:
                    entries[i] = entries[i + 1]
            tables[stop] = (times, entries)

        def onward(stop, time):
            best = None
            places = [(stop, self.table.change[stop])]
            places.extend(self.table.walks.get(stop, {}).items())
            for place, minutes in places:
                if place not in tables:
                    continue
                times, entries = tables[place]
                i = bisect_left(times, time + minutes)
                if i < len(times) and (best is None or entries[i] < best):
                    best = entries[i]
            return best
        return onward

    def _best_start(self, plans, after):
        best = None
        places = [(self.question.start, 0)]
        places.extend(self.table.walks.get(self.question.start, {}).items())
        for place, minutes in places:
            for arrive, rides in plans.get(place, ()):
                leave = rides[0] - minutes
                if leave < self.low:
                    continue
                key = (arrive, -leave, rides) if after else (-leave, arrive, rides)
                if best is None or key < best:
                    best = key
        if best is None:
            return None
        return (-best[1], best[0], best[2]) if after else (-best[0], best[1], best[2])


# ------------------------------------------------------------------- output

def moment(time):
    return f"{WEEKDAYS[time // DAY % 7]} {time % DAY // 60:02}:{time % 60:02}"


def plural(number, word):
    return f"{number} {word}" if number == 1 else f"{number} {word}s"


def option_lines(table, question, number, option):
    leave, arrive, rides = option
    legs = []

    def leg(start, origin, end, target, text):
        legs.append(f"  {moment(start)} {table.names[origin]} - "
                    f"{moment(end)} {table.names[target]}: {text}")

    place, time = question.start, leave
    count = cost = 0
    while rides:
        departure, ident, board, alight, rides = rides
        if place != board:
            leg(time, place, departure if count == 0 else time + table.walks[place][board],
                board, "walk")
        service = table.services[ident]
        i, j = service.position(board), service.position(alight)
        time = departure - service.calls[i][2] + service.calls[j][1]
        leg(departure, board, time, alight,
            f"{service.kind} {ident}, {plural(j - i, 'stop')}")
        fare = service.base + service.step * (j - i)
        cost += question.adults * fare + question.children * ((fare + 1) // 2)
        count += 1
        place = alight
    if place != question.end:
        leg(time, place, arrive, question.end, "walk")
    if question.adults + question.children >= 10:
        cost = (cost * 4 + 4) // 5
    length = arrive - leave
    head = (f"Option {number}: leave {moment(leave)}, arrive {moment(arrive)}, "
            f"{length // 60}:{length % 60:02} h, {plural(max(count - 1, 0), 'change')}, "
            f"{cost // 100}.{cost % 100:02}")
    return [head] + legs


def answer(table, number, fields):
    """The lines for one question and whether the question was right."""
    label = f"Question {number}: "
    try:
        question = Question(fields)
    except ValueError:
        return [label + "cannot be read"], False
    for code in (question.start, question.end, question.via):
        if code is not None and code not in table.names:
            return [f"{label}unknown stop {code}"], False
    if question.start == question.end:
        return [label + "start and end are the same"], False
    lines = [f"{label}{question.start} to {question.end}, "
             f"{question.mode} {question.day} {question.clock}"]
    options = Search(table, question).options()
    for i, option in enumerate(options, 1):
        lines.extend(option_lines(table, question, i, option))
    if not options:
        lines.append("No connection.")
    return lines, True


def main():
    try:
        require(len(sys.argv) > 1)
        table = Timetable(sys.argv[1:])
    except InputError:
        print("journey: the timetable cannot be used", file=sys.stderr)
        return 2
    sys.stdin.reconfigure(encoding="latin-1")
    sys.stdout.reconfigure(encoding="latin-1")
    questions = [fields for fields in map(split_fields, sys.stdin.read().split("\n")) if fields]
    blocks = []
    status = 0
    for number, fields in enumerate(questions, 1):
        lines, right = answer(table, number, fields)
        blocks.append("\n".join(lines) + "\n")
        if not right:
            status = 1
    sys.stdout.write("\n".join(blocks))
    return status


if __name__ == "__main__":
    sys.exit(main())
