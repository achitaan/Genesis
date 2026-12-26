"""JOURNEY - connections for a travel club (see journey.txt)."""

import re
import sys
from bisect import bisect_left

DAY = 1440
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
INF = float("inf")

CODE = re.compile(r"[A-Z0-9]{1,5}")
MINUTES = re.compile(r"[0-9]{1,3}")
SERVICE_ID = re.compile(r"[A-Za-z0-9-]+")
KIND = re.compile(r"[a-z]+")
MONEY = re.compile(r"[0-9]+\.[0-9]{2}")
CLOCK = re.compile(r"([0-9]{2}):([0-5][0-9])")
PEOPLE = re.compile(r"[0-9]{1,2}")


class TimetableError(Exception):
    pass


def require(condition):
    if not condition:
        raise TimetableError


def parse_clock(word, hours):
    """Minutes since midnight, or None if word is not HH:MM with HH < hours."""
    match = CLOCK.fullmatch(word)
    if not match or int(match[1]) >= hours:
        return None
    return int(match[1]) * 60 + int(match[2])


def fields_of(line):
    """Fields of a line; empty for lines that are to be ignored."""
    fields = [f for f in re.split(r"[ \t]+", line.rstrip("\n")) if f]
    return [] if fields and fields[0].startswith("#") else fields


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident = ident
        self.kind = kind
        self.days = days
        self.base = base
        self.step = step
        self.calls = []  # (code, arrival or None, departure or None)

    def check(self):
        calls = self.calls
        require(len(calls) >= 2)
        require(len({code for code, _, _ in calls}) == len(calls))
        last = len(calls) - 1
        for i, (_, arrival, departure) in enumerate(calls):
            require((arrival is None) == (i == 0))
            require((departure is None) == (i == last))
            if 0 < i < last:
                require(departure >= arrival)
            if i:
                require(arrival > calls[i - 1][2])


class Timetable:
    def __init__(self):
        self.names = {}
        self.change = {}
        self.walks = {}  # code -> {code: minutes}
        self.services = {}

    def load(self, paths):
        for path in paths:
            try:
                with open(path, encoding="latin-1") as handle:
                    lines = handle.readlines()
            except (OSError, ValueError):
                raise TimetableError
            self.load_lines(lines)
        for service in self.services.values():
            service.check()
            require(all(code in self.names for code, _, _ in service.calls))
        require(all(code in self.names for code in self.walks))

    def load_lines(self, lines):
        service = None
        for line in lines:
            fields = fields_of(line)
            if not fields:
                continue
            word, args = fields[0], fields[1:]
            if word == "stop":
                self.add_stop(args)
            elif word == "walk":
                self.add_walk(args)
            elif word == "service":
                service = self.add_service(args)
            elif word == "call":
                require(service is not None and len(args) == 3)
                service.calls.append(self.parse_call(*args))
            else:
                raise TimetableError

    def add_stop(self, args):
        require(len(args) >= 3)
        code, change = args[:2]
        require(CODE.fullmatch(code) and MINUTES.fullmatch(change))
        require(code not in self.names)
        self.names[code] = " ".join(args[2:])
        self.change[code] = int(change)

    def add_walk(self, args):
        require(len(args) == 3)
        a, b, minutes = args
        require(CODE.fullmatch(a) and CODE.fullmatch(b) and a != b)
        require(MINUTES.fullmatch(minutes) and int(minutes) > 0)
        require(b not in self.walks.get(a, {}))
        self.walks.setdefault(a, {})[b] = int(minutes)
        self.walks.setdefault(b, {})[a] = int(minutes)

    def add_service(self, args):
        require(len(args) == 5)
        ident, kind, days, base, step = args
        require(SERVICE_ID.fullmatch(ident) and ident not in self.services)
        require(KIND.fullmatch(kind))
        require(re.fullmatch("[1-7]+", days) and list(days) == sorted(set(days)))
        require(MONEY.fullmatch(base) and MONEY.fullmatch(step))
        service = Service(ident, kind, {int(d) - 1 for d in days},
                          int(base.replace(".", "")), int(step.replace(".", "")))
        self.services[ident] = service
        return service

    @staticmethod
    def parse_call(code, arrival, departure):
        require(CODE.fullmatch(code))
        times = []
        for word in (arrival, departure):
            time = None if word == "-" else parse_clock(word, 48)
            require(word == "-" or time is not None)
            times.append(time)
        return code, times[0], times[1]


class Question:
    """A question in the right form; parse() returns None for any other."""

    def __init__(self):
        self.via = None
        self.changes = 3
        self.without = set()
        self.adults = 1
        self.children = 0

    @classmethod
    def parse(cls, fields):
        if len(fields) < 5:
            return None
        question = cls()
        question.start, question.end, question.mode, day, clock = fields[:5]
        minutes = parse_clock(clock, 24)
        if question.mode not in ("after", "by") or day not in WEEKDAYS or minutes is None:
            return None
        question.time = WEEKDAYS.index(day) * DAY + minutes
        options = fields[5:]
        if len(options) % 2:
            return None
        seen = set()
        for name, value in zip(options[::2], options[1::2]):
            if name in seen and name != "without":
                return None
            seen.add(name)
            if not question.set_option(name, value):
                return None
        if question.adults + question.children < 1:
            return None
        return question

    def set_option(self, name, value):
        if name == "via":
            self.via = value
        elif name == "changes" and re.fullmatch("[0-6]", value):
            self.changes = int(value)
        elif name == "without" and KIND.fullmatch(value):
            self.without.add(value)
        elif name in ("adults", "children") and PEOPLE.fullmatch(value):
            setattr(self, name, int(value))
        else:
            return False
        return True


class Run:
    """One service on one day, with absolute times."""

    def __init__(self, service, day):
        self.service = service
        self.codes = [call[0] for call in service.calls]
        offset = day * DAY
        self.arrivals = [None if c[1] is None else c[1] + offset for c in service.calls]
        self.departures = [None if c[2] is None else c[2] + offset for c in service.calls]


class Ride:
    def __init__(self, run, board, alight):
        self.service = run.service
        self.start = run.codes[board]
        self.end = run.codes[alight]
        self.departure = run.departures[board]
        self.arrival = run.arrivals[alight]
        self.stops = alight - board
        self.key = (self.departure, run.service.ident, self.start, self.end)


class Journey:
    def __init__(self, leave, arrive, rides):
        self.leave = leave
        self.arrive = arrive
        self.rides = rides


class Search:
    """Finds the best journey for each number of rides.

    self.after[r][v][n][i] is the earliest possible arrival at the end for
    somebody who alights from run n at its call i and then takes exactly r more
    rides; v tells whether the via stop was touched by then.
    self.board[r][v][n][i] is the same for boarding run n at call i with r
    rides to go, that one included.
    """

    def __init__(self, timetable, question):
        self.timetable = timetable
        self.question = question
        if question.mode == "after":
            self.low, self.high = question.time, question.time + DAY
        else:
            self.low, self.high = question.time - DAY, question.time
        self.via_done = question.via in (None, question.start, question.end)
        self.collect_runs()
        self.after = [[self.final_arrivals(False), self.final_arrivals(True)]]
        self.board = [None]

    def collect_runs(self):
        self.runs = []
        self.departures = {}  # code -> sorted [(time, run number, call)]
        for service in self.timetable.services.values():
            if service.kind in self.question.without:
                continue
            for day in range(self.low // DAY - 1, self.high // DAY + 1):
                if day % 7 in service.days:
                    run = Run(service, day)
                    if run.arrivals[-1] >= self.low and run.departures[0] <= self.high:
                        self.runs.append(run)
        for n, run in enumerate(self.runs):
            for i, time in enumerate(run.departures[:-1]):
                if self.low <= time <= self.high:
                    self.departures.setdefault(run.codes[i], []).append((time, n, i))
        for events in self.departures.values():
            events.sort()
        self.times = {code: [e[0] for e in events] for code, events in self.departures.items()}

    def final_arrivals(self, via_done):
        end = self.question.end
        walks = self.timetable.walks.get(end, {})
        table = []
        for run in self.runs:
            row = [INF] * len(run.codes)
            if via_done:
                for i in range(1, len(row)):
                    code = run.codes[i]
                    minutes = 0 if code == end else walks.get(code, INF)
                    if run.arrivals[i] + minutes <= self.high:
                        row[i] = run.arrivals[i] + minutes
            table.append(row)
        return table

    def boarding_places(self, code, time):
        """(stop, earliest departure) for the ride after alighting at code."""
        yield code, time + self.timetable.change[code]
        for other, minutes in self.timetable.walks.get(code, {}).items():
            yield other, time + minutes

    def extend(self):
        """Adds the tables for one more ride."""
        unseen, seen = self.after[-1]
        via = self.question.via
        board = [[], []]
        for n, run in enumerate(self.runs):
            size = len(run.codes)
            rows = [INF] * size, [INF] * size
            waiting = INF  # best for rides from i on, via not touched up to i
            for i in range(size - 2, -1, -1):
                rows[1][i] = min(seen[n][i + 1], rows[1][i + 1])
                if run.codes[i + 1] == via:
                    waiting = rows[1][i]
                else:
                    waiting = min(unseen[n][i + 1], waiting)
                rows[0][i] = rows[1][i] if run.codes[i] == via else waiting
            board[0].append(rows[0])
            board[1].append(rows[1])
        self.board.append(board)
        self.after.append([self.arrivals_after_change(board[v]) for v in (0, 1)])

    def arrivals_after_change(self, board):
        best = {}  # code -> best arrival with departure number k or a later one
        for code, events in self.departures.items():
            row = [INF] * (len(events) + 1)
            for k in range(len(events) - 1, -1, -1):
                _, n, i = events[k]
                row[k] = min(row[k + 1], board[n][i])
            best[code] = row
        table = []
        for run in self.runs:
            row = [INF] * len(run.codes)
            for i in range(1, len(row)):
                if self.low <= run.arrivals[i] <= self.high:
                    for code, ready in self.boarding_places(run.codes[i], run.arrivals[i]):
                        if code in best:
                            k = bisect_left(self.times[code], ready)
                            row[i] = min(row[i], best[code][k])
            table.append(row)
        return table

    def walk_alone(self):
        question = self.question
        minutes = self.timetable.walks.get(question.start, {}).get(question.end)
        if minutes is None or not self.via_done:
            return None
        if question.mode == "after":
            return Journey(question.time, question.time + minutes, [])
        return Journey(question.time - minutes, question.time, [])

    def best(self, count):
        """The best journey with exactly count rides (at least 1), or None."""
        while len(self.board) <= count:
            self.extend()
        start = self.question.start
        places = {start: 0, **self.timetable.walks.get(start, {})}
        board = self.board[count][self.via_done]
        first = []
        for code, minutes in places.items():
            for time, n, i in self.departures.get(code, []):
                if time - minutes >= self.low and board[n][i] < INF:
                    first.append((time - minutes, board[n][i], n, i))
        if not first:
            return None
        if self.question.mode == "after":
            arrive = min(entry[1] for entry in first)
            leave = max(entry[0] for entry in first if entry[1] == arrive)
        else:
            leave = max(entry[0] for entry in first)
            arrive = min(entry[1] for entry in first if entry[0] == leave)
        events = [(n, i) for l, a, n, i in first if (l, a) == (leave, arrive)]
        return Journey(leave, arrive, self.trace(events, count, arrive))

    def trace(self, events, count, arrive):
        """Rides of the journey that comes first among those arriving at arrive."""
        rides = []
        via_done = self.via_done
        for left in range(count - 1, -1, -1):
            choice = None
            for n, i in events:
                run = self.runs[n]
                done = via_done or run.codes[i] == self.question.via
                for j in range(i + 1, len(run.codes)):
                    done = done or run.codes[j] == self.question.via
                    if self.after[left][done][n][j] == arrive:
                        ride = Ride(run, i, j)
                        if choice is None or ride.key < choice[0].key:
                            choice = ride, done
            ride, via_done = choice
            rides.append(ride)
            events = []
            for code, ready in self.boarding_places(ride.end, ride.arrival):
                k = bisect_left(self.times.get(code, []), ready)
                events += [(n, i) for _, n, i in self.departures.get(code, [])[k:]]
        return rides

    def options(self):
        found = []
        for count in range(self.question.changes + 2):
            journey = self.best(count) if count else self.walk_alone()
            if journey is None:
                continue
            if found:
                last = found[-1]
                if self.question.mode == "after":
                    better = journey.arrive < last.arrive
                else:
                    better = journey.leave > last.leave
                if not better:
                    continue
            found.append(journey)
        return found


def cost(journey, question):
    total = 0
    for ride in journey.rides:
        adult = ride.service.base + ride.service.step * ride.stops
        total += question.adults * adult + question.children * ((adult + 1) // 2)
    if question.adults + question.children >= 10:
        total = (total * 8 + 9) // 10
    return total


def when(time):
    return "%s %02d:%02d" % (WEEKDAYS[time // DAY % 7], time % DAY // 60, time % 60)


def counted(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def journey_lines(journey, question, timetable):
    names = timetable.names

    def leg(start, start_code, end, end_code, text):
        return "  %s %s - %s %s: %s" % (when(start), names[start_code], when(end),
                                        names[end_code], text)

    place, time = question.start, journey.leave
    for ride in journey.rides:
        if ride.start != place:
            if ride is journey.rides[0]:
                arrival = ride.departure
            else:
                arrival = time + timetable.walks[place][ride.start]
            yield leg(time, place, arrival, ride.start, "walk")
        text = "%s %s, %s" % (ride.service.kind, ride.service.ident, counted(ride.stops, "stop"))
        yield leg(ride.departure, ride.start, ride.arrival, ride.end, text)
        place, time = ride.end, ride.arrival
    if place != question.end:
        yield leg(time, place, journey.arrive, question.end, "walk")


def answer(number, question, timetable):
    """Output lines for a question, and whether the question was right."""
    if question is None:
        return ["Question %d: cannot be read" % number], False
    for code in (question.start, question.end, question.via):
        if code is not None and code not in timetable.names:
            return ["Question %d: unknown stop %s" % (number, code)], False
    if question.start == question.end:
        return ["Question %d: start and end are the same" % number], False
    lines = ["Question %d: %s to %s, %s %s" % (number, question.start, question.end,
                                               question.mode, when(question.time))]
    options = Search(timetable, question).options()
    for k, journey in enumerate(options, 1):
        duration = journey.arrive - journey.leave
        cents = cost(journey, question)
        lines.append("Option %d: leave %s, arrive %s, %d:%02d h, %s, %d.%02d" % (
            k, when(journey.leave), when(journey.arrive), duration // 60, duration % 60,
            counted(max(len(journey.rides) - 1, 0), "change"), cents // 100, cents % 100))
        lines.extend(journey_lines(journey, question, timetable))
    if not options:
        lines.append("No connection.")
    return lines, True


def main(paths):
    timetable = Timetable()
    try:
        require(paths)
        timetable.load(paths)
    except TimetableError:
        return 2
    sys.stdin.reconfigure(encoding="latin-1")
    sys.stdout.reconfigure(encoding="latin-1")
    status = 0
    blocks = []
    for line in sys.stdin:
        fields = fields_of(line)
        if fields:
            lines, right = answer(len(blocks) + 1, Question.parse(fields), timetable)
            blocks.append("\n".join(lines) + "\n")
            if not right:
                status = 1
    sys.stdout.write("\n".join(blocks))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
