"""Connections for a travel club: answers questions about timetables."""
import re
import sys
from bisect import bisect_left
from collections import namedtuple

DAY = 24 * 60
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
NEVER = float("inf")
MAX_MINUTES = 47 * 60 + 59

Stop = namedtuple("Stop", "change name")
Ride = namedtuple("Ride", "run board alight")
Option = namedtuple("Option", "leave arrive rides")


class InputError(Exception):
    pass


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident = ident
        self.kind = kind
        self.days = days
        self.base = base
        self.step = step
        self.calls = []  # (code, arrival or None, departure or None)


class Run:
    """A service on one particular day; times are minutes from monday 00:00."""

    def __init__(self, service, day):
        offset = day * DAY
        self.service = service
        self.codes = [call[0] for call in service.calls]
        self.arrivals = [None if a is None else a + offset for _, a, _ in service.calls]
        self.departures = [None if d is None else d + offset for _, _, d in service.calls]


# ---------------------------------------------------------------- timetable

def fields_of(line):
    """The fields of a line; none for empty lines and comments."""
    line = line.strip(" \t")
    if not line or line.startswith("#"):
        return []
    return re.split(r"[ \t]+", line)


def check(condition):
    if not condition:
        raise InputError()


def matches(pattern, text):
    return re.fullmatch(pattern, text) is not None


def parse_clock(text, limit):
    if not matches(r"[0-9]{2}:[0-5][0-9]", text):
        return None
    minutes = int(text[:2]) * 60 + int(text[3:])
    return minutes if minutes <= limit else None


def parse_cents(text):
    check(matches(r"[0-9]+\.[0-9]{2}", text))
    return int(text.replace(".", ""))


class Timetable:
    def __init__(self):
        self.stops = {}
        self.walks = {}  # code -> {code: minutes}
        self.services = {}
        self.runs = []

    def read(self, path):
        try:
            with open(path, encoding="latin-1", newline="\n") as handle:
                lines = handle.read().split("\n")
        except (OSError, ValueError):
            raise InputError()
        service = None
        for line in lines:
            fields = fields_of(line)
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
                check(service is not None)
                self._add_call(service, args)
            else:
                raise InputError()

    def _add_stop(self, args):
        check(len(args) >= 3)
        code, change = args[:2]
        check(matches(r"[A-Z0-9]{1,5}", code) and matches(r"[0-9]{1,3}", change))
        check(code not in self.stops)
        self.stops[code] = Stop(int(change), " ".join(args[2:]))

    def _add_walk(self, args):
        check(len(args) == 3)
        one, two, minutes = args
        check(matches(r"[0-9]{1,3}", minutes) and int(minutes) > 0)
        check(one != two and two not in self.walks.get(one, {}))
        self.walks.setdefault(one, {})[two] = int(minutes)
        self.walks.setdefault(two, {})[one] = int(minutes)

    def _add_service(self, args):
        check(len(args) == 5)
        ident, kind, days, base, step = args
        check(matches(r"[A-Za-z0-9-]+", ident) and ident not in self.services)
        check(matches(r"[a-z]+", kind))
        check(matches(r"[1-7]+", days) and list(days) == sorted(set(days)))
        service = Service(ident, kind, [int(day) - 1 for day in days],
                          parse_cents(base), parse_cents(step))
        self.services[ident] = service
        return service

    def _add_call(self, service, args):
        check(len(args) == 3)
        times = []
        for text in args[1:]:
            minutes = None if text == "-" else parse_clock(text, MAX_MINUTES)
            check(text == "-" or minutes is not None)
            times.append(minutes)
        service.calls.append((args[0], times[0], times[1]))

    def finish(self):
        """Check what can only be checked at the end, and list the runs."""
        for code in self.walks:
            check(code in self.stops)
        for service in self.services.values():
            self._check_calls(service.calls)
            for day in range(-2, 9):  # all that can matter for a question of this week
                if day % 7 in service.days:
                    self.runs.append(Run(service, day))

    def _check_calls(self, calls):
        check(len(calls) >= 2)
        codes = [call[0] for call in calls]
        check(len(set(codes)) == len(codes))
        check(all(code in self.stops for code in codes))
        last = len(calls) - 1
        for index, (_, arrival, departure) in enumerate(calls):
            check((arrival is None) == (index == 0))
            check((departure is None) == (index == last))
            if 0 < index:
                check(arrival > calls[index - 1][2])
                check(departure is None or departure >= arrival)


# ---------------------------------------------------------------- questions

class Question:
    def __init__(self, start, end, mode, time):
        self.start = start
        self.end = end
        self.mode = mode
        self.time = time
        self.via = None
        self.changes = 3
        self.without = set()
        self.adults = 1
        self.children = 0


OPTION_FORMS = {"via": r".*", "changes": r"[0-6]", "without": r"[a-z]+",
                "adults": r"[0-9]{1,2}", "children": r"[0-9]{1,2}"}


def parse_question(fields):
    """The Question, or None if it does not have the right form."""
    if len(fields) < 5 or len(fields) % 2 == 0:
        return None
    start, end, mode, day, clock = fields[:5]
    minutes = parse_clock(clock, DAY - 1)
    if mode not in ("after", "by") or day not in DAY_NAMES or minutes is None:
        return None
    question = Question(start, end, mode, DAY_NAMES.index(day) * DAY + minutes)
    seen = set()
    for name, value in zip(fields[5::2], fields[6::2]):
        if name not in OPTION_FORMS or not matches(OPTION_FORMS[name], value):
            return None
        if name == "without":
            question.without.add(value)
            continue
        if name in seen:
            return None
        seen.add(name)
        setattr(question, name, value if name == "via" else int(value))
    if question.adults + question.children < 1:
        return None
    return question


# ---------------------------------------------------------------- search

class Search:
    """Finds the best journeys for one question.

    layers[n] holds, for every possible boarding, the earliest arrival at the
    destination with exactly n more rides, as a pair: index 0 if the via stop
    has been touched already, index 1 if it is still needed.
    """

    def __init__(self, timetable, question):
        self.timetable = timetable
        self.question = question
        if question.mode == "after":
            self.earliest, self.latest = question.time, question.time + DAY
        else:
            self.earliest, self.latest = question.time - DAY, question.time
        self.via = question.via
        self.need = int(self.via not in (None, question.start, question.end))
        self.to_end = dict(timetable.walks.get(question.end, {}))
        self.to_end[question.end] = 0
        self.from_start = dict(timetable.walks.get(question.start, {}))
        self.from_start[question.start] = 0
        self.runs = [run for run in timetable.runs
                     if run.service.kind not in question.without
                     and run.arrivals[-1] >= self.earliest
                     and run.departures[0] <= self.latest]
        self._list_boardings()
        self._list_links()
        self.layers = [None]
        self.after_alighting = []
        self._first_alightings()

    def _list_boardings(self):
        """boardings[code]: (departure, run number, call), by departure."""
        self.boardings = {}
        for number, run in enumerate(self.runs):
            for call, departure in enumerate(run.departures[:-1]):
                if self.earliest <= departure <= self.latest:
                    self.boardings.setdefault(run.codes[call], []).append(
                        (departure, number, call))
        for entries in self.boardings.values():
            entries.sort()

    def _list_links(self):
        """links[run][call]: (code, first index in boardings) for a next ride."""
        starts = {code: [entry[0] for entry in entries]
                  for code, entries in self.boardings.items()}
        self.links = []
        for run in self.runs:
            run_links = [[]]
            for code, arrival in zip(run.codes[1:], run.arrivals[1:]):
                found = []
                if self.earliest <= arrival <= self.latest:
                    ways = list(self.timetable.walks.get(code, {}).items())
                    ways.append((code, self.timetable.stops[code].change))
                    for other, minutes in ways:
                        times = starts.get(other, [])
                        index = bisect_left(times, arrival + minutes)
                        if index < len(times):
                            found.append((other, index))
                run_links.append(found)
            self.links.append(run_links)

    def _first_alightings(self):
        """after_alighting[0]: the arrival if no further ride follows."""
        table = []
        for run in self.runs:
            row = [(NEVER, NEVER)]
            for code, arrival in zip(run.codes[1:], run.arrivals[1:]):
                final = arrival + self.to_end.get(code, NEVER)
                row.append((final if final <= self.latest else NEVER, NEVER))
            table.append(row)
        self.after_alighting.append(table)

    def _add_layer(self):
        """Compute layers[n] from after_alighting[n - 1]."""
        layer = []
        for run, alighting in zip(self.runs, self.after_alighting[-1]):
            row = [None] * len(run.codes)
            done = need = NEVER
            for call in range(len(run.codes) - 2, -1, -1):
                next_done, next_need = alighting[call + 1]
                done = min(done, next_done)
                if self.via in (run.codes[call], run.codes[call + 1]):
                    need = done
                else:
                    need = min(need, next_need)
                row[call] = (done, need)
            layer.append(row)
        self.layers.append(layer)

    def _add_alightings(self):
        """Compute after_alighting[n] from layers[n]."""
        layer = self.layers[-1]
        best = {}
        for code, entries in self.boardings.items():
            values = [None] * len(entries)
            done = need = NEVER
            for index in range(len(entries) - 1, -1, -1):
                _, number, call = entries[index]
                value = layer[number][call]
                done = min(done, value[0])
                need = min(need, value[1])
                values[index] = (done, need)
            best[code] = values
        table = []
        for run_links in self.links:
            row = []
            for found in run_links:
                done = need = NEVER
                for code, index in found:
                    value = best[code][index]
                    done = min(done, value[0])
                    need = min(need, value[1])
                row.append((done, need))
            table.append(row)
        self.after_alighting.append(table)

    def options(self):
        """All options for the answer, fewest rides first."""
        result = []
        walk = self._walk_alone()
        if walk:
            result.append(walk)
        for rides in range(1, self.question.changes + 2):
            if rides > 1:
                self._add_alightings()
            self._add_layer()
            option = self._best(rides)
            if option and all(self._better(option, other) for other in result):
                result.append(option)
        return result

    def _better(self, option, other):
        if self.question.mode == "after":
            return option.arrive < other.arrive
        return option.leave > other.leave

    def _walk_alone(self):
        minutes = self.from_start.get(self.question.end)
        if minutes is None or self.need:
            return None
        time = self.question.time
        if self.question.mode == "after":
            return Option(time, time + minutes, [])
        return Option(time - minutes, time, [])

    def _best(self, rides):
        """The best journey with exactly this number of rides, or None."""
        starts = []
        for code, minutes in self.from_start.items():
            for entry in self.boardings.get(code, []):
                departure, number, call = entry
                arrive = self.layers[rides][number][call][self.need]
                if departure - minutes >= self.earliest and arrive < NEVER:
                    starts.append((departure - minutes, arrive, entry))
        if not starts:
            return None
        if self.question.mode == "after":
            arrive = min(start[1] for start in starts)
            leave = max(start[0] for start in starts if start[1] == arrive)
        else:
            leave = max(start[0] for start in starts)
            arrive = min(start[1] for start in starts if start[0] == leave)
        entries = [entry for left, _, entry in starts if left == leave]
        return Option(leave, arrive, self._trace(entries, rides, arrive))

    def _trace(self, entries, rides, arrive):
        """The first journey in the order of rides that arrives at this time."""
        need = self.need
        result = []
        for left in range(rides, 0, -1):
            _, number, board = min(
                (entry for entry in entries
                 if self.layers[left][entry[1]][entry[2]][need] == arrive),
                key=self._boarding_order)
            run = self.runs[number]
            touched = need and run.codes[board] != self.via
            alightings = []
            for call in range(board + 1, len(run.codes)):
                touched = touched and run.codes[call] != self.via
                if self.after_alighting[left - 1][number][call][int(touched)] == arrive:
                    alightings.append((run.codes[call], call, int(touched)))
            _, alight, need = min(alightings)
            result.append(Ride(run, board, alight))
            entries = [entry for code, index in self.links[number][alight]
                       for entry in self.boardings[code][index:]]
        return result

    def _boarding_order(self, entry):
        departure, number, call = entry
        run = self.runs[number]
        return departure, run.service.ident, run.codes[call]


# ---------------------------------------------------------------- output

def moment(time):
    day, minutes = divmod(time, DAY)
    return "%s %02d:%02d" % (DAY_NAMES[day % 7], minutes // 60, minutes % 60)


def plural(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def cost_of(option, question):
    total = 0
    for run, board, alight in option.rides:
        fare = run.service.base + run.service.step * (alight - board)
        total += question.adults * fare + question.children * ((fare + 1) // 2)
    if question.adults + question.children >= 10:
        total = (total * 4 + 4) // 5
    return "%d.%02d" % divmod(total, 100)


def journey_lines(option, question, timetable):
    lines = []
    stops = timetable.stops

    def add(start, code, end, other, text):
        lines.append("    %s %s - %s %s: %s" % (
            moment(start), stops[code].name, moment(end), stops[other].name, text))

    place, time = question.start, option.leave
    for index, (run, board, alight) in enumerate(option.rides):
        departure = run.departures[board]
        code = run.codes[board]
        if code != place:
            end = departure if index == 0 else time + timetable.walks[place][code]
            add(time, place, end, code, "walk")
        place, time = run.codes[alight], run.arrivals[alight]
        add(departure, code, time, place, "%s %s, %s" % (
            run.service.kind, run.service.ident, plural(alight - board, "stop")))
    if place != question.end:
        add(time, place, option.arrive, question.end, "walk")
    return lines


def answer(question, timetable):
    lines = []
    for number, option in enumerate(Search(timetable, question).options(), 1):
        duration = option.arrive - option.leave
        lines.append("  Option %d: leave %s, arrive %s, %d:%02d h, %s, %s" % (
            number, moment(option.leave), moment(option.arrive),
            duration // 60, duration % 60,
            plural(max(len(option.rides) - 1, 0), "change"), cost_of(option, question)))
        lines.extend(journey_lines(option, question, timetable))
    return lines or ["  No connection."]


def block_for(number, fields, timetable):
    """The lines for one question, and whether it was a good one."""
    title = "Question %d: " % number
    question = parse_question(fields)
    if question is None:
        return [title + "cannot be read"], False
    for code in (question.start, question.end, question.via):
        if code is not None and code not in timetable.stops:
            return [title + "unknown stop " + code], False
    if question.start == question.end:
        return [title + "start and end are the same"], False
    title += "%s to %s, %s %s" % (question.start, question.end, question.mode,
                                  moment(question.time))
    return [title] + answer(question, timetable), True


def main(paths):
    timetable = Timetable()
    try:
        check(paths)
        for path in paths:
            timetable.read(path)
        timetable.finish()
    except InputError:
        return 2
    status = 0
    blocks = []
    text = sys.stdin.buffer.read().decode("latin-1")
    questions = [fields for fields in map(fields_of, text.split("\n")) if fields]
    for number, fields in enumerate(questions, 1):
        lines, good = block_for(number, fields, timetable)
        blocks.append("\n".join(lines) + "\n")
        if not good:
            status = 1
    sys.stdout.write("\n".join(blocks))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
