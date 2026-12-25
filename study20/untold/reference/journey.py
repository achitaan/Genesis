"""Answer connection questions from text timetables."""
import re
import sys

DAY = 24 * 60
DAY_NAMES = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
CODE = re.compile(r"[A-Z0-9]{1,5}")
MONEY = re.compile(r"([0-9]+)\.([0-9]{2})")
TIME = re.compile(r"([0-9]{2}):([0-5][0-9])")


class TimetableError(Exception):
    pass


class QuestionError(Exception):
    pass


# ---------------------------------------------------------------- timetable

class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident = ident
        self.kind = kind
        self.days = days
        self.base = base
        self.step = step
        self.calls = []          # (stop code, arrival or None, departure or None)

    def price(self, steps):
        return self.base + self.step * steps


class Timetable:
    def __init__(self):
        self.names = {}
        self.change = {}
        self.walks = {}          # code -> {code: minutes}
        self.services = {}

    def walk(self, start, end):
        return self.walks.get(start, {}).get(end)


def need(condition, message):
    if not condition:
        raise TimetableError(message)


def parse_time(text, last_hour):
    match = TIME.fullmatch(text)
    if not match or int(match[1]) > last_hour:
        return None
    return int(match[1]) * 60 + int(match[2])


def parse_money(text):
    match = MONEY.fullmatch(text)
    need(match, "bad amount " + text)
    return int(match[1]) * 100 + int(match[2])


def fields_of(text):
    """Yield the fields of every line that is neither empty nor a comment."""
    for line in text.split("\n"):
        fields = line.split()
        if fields and not fields[0].startswith("#"):
            yield fields


def read_stop(table, args):
    need(len(args) >= 3, "stop: too few fields")
    code, change = args[:2]
    need(CODE.fullmatch(code), "bad stop code " + code)
    need(re.fullmatch(r"[0-9]{1,3}", change), "bad change time")
    need(code not in table.names, "stop defined twice: " + code)
    table.names[code] = " ".join(args[2:])
    table.change[code] = int(change)


def read_walk(table, args):
    need(len(args) == 3, "walk: three fields expected")
    start, end, minutes = args
    need(re.fullmatch(r"[0-9]{1,3}", minutes) and int(minutes) > 0, "bad minutes")
    need(start != end, "walk to the same stop")
    need(table.walk(start, end) is None, "walk defined twice")
    table.walks.setdefault(start, {})[end] = int(minutes)
    table.walks.setdefault(end, {})[start] = int(minutes)


def read_service(table, args):
    need(len(args) == 5, "service: five fields expected")
    ident, kind, days, base, step = args
    need(re.fullmatch(r"[A-Za-z0-9-]+", ident), "bad service id")
    need(re.fullmatch(r"[a-z]+", kind), "bad kind")
    need(re.fullmatch(r"1?2?3?4?5?6?7?", days), "bad days")
    need(ident not in table.services, "service defined twice: " + ident)
    service = Service(ident, kind, {int(day) - 1 for day in days},
                      parse_money(base), parse_money(step))
    table.services[ident] = service
    return service


def read_call(service, args):
    need(service is not None, "call without service")
    need(len(args) == 3, "call: three fields expected")
    times = []
    for text in args[1:]:
        time = None if text == "-" else parse_time(text, 47)
        need(text == "-" or time is not None, "bad time " + text)
        times.append(time)
    service.calls.append((args[0], times[0], times[1]))


def read_file(table, text):
    service = None
    for word, *args in fields_of(text):
        if word == "stop":
            read_stop(table, args)
        elif word == "walk":
            read_walk(table, args)
        elif word == "service":
            service = read_service(table, args)
        elif word == "call":
            read_call(service, args)
        else:
            raise TimetableError("unknown entry " + word)


def check_service(table, service):
    calls = service.calls
    need(len(calls) >= 2, "fewer than two calls: " + service.ident)
    need(len({call[0] for call in calls}) == len(calls), "stop called at twice")
    last = len(calls) - 1
    before = -1
    for index, (code, arrival, departure) in enumerate(calls):
        need(code in table.names, "unknown stop " + code)
        need((arrival is None) == (index == 0), "arrival missing or too many")
        need((departure is None) == (index == last), "departure missing or too many")
        if arrival is not None:
            need(arrival > before, "arrival too early")
            before = arrival
        if departure is not None:
            need(departure >= before, "departure before arrival")
            before = departure


def load_timetable(paths):
    need(paths, "no timetable given")
    table = Timetable()
    for path in paths:
        try:
            with open(path, encoding="ascii") as handle:
                text = handle.read()
        except (OSError, ValueError) as error:
            raise TimetableError(str(error))
        read_file(table, text)
    for code in table.walks:
        need(code in table.names, "unknown stop " + code)
    for service in table.services.values():
        check_service(table, service)
    return table


# ---------------------------------------------------------------- questions

class Question:
    """Times are minutes from midnight at the start of the question's day."""

    def __init__(self, fields):
        if len(fields) < 5:
            raise QuestionError("cannot be read")
        self.start, self.end, self.mode, self.day_name, self.clock = fields[:5]
        self.time = parse_time(self.clock, 23)
        if (self.mode not in ("after", "by") or self.day_name not in DAY_NAMES
                or self.time is None):
            raise QuestionError("cannot be read")
        self.day = DAY_NAMES.index(self.day_name)
        self.via = None
        self.without = set()
        self.numbers = {}
        self.read_options(fields[5:])
        self.adults = self.numbers.get("adults", 1)
        self.children = self.numbers.get("children", 0)
        self.max_rides = self.numbers.get("changes", 3) + 1
        if self.adults + self.children < 1:
            raise QuestionError("cannot be read")
        if self.mode == "after":
            self.earliest, self.latest = self.time, self.time + DAY
        else:
            self.earliest, self.latest = self.time - DAY, self.time

    def read_options(self, fields):
        if len(fields) % 2:
            raise QuestionError("cannot be read")
        forms = {"changes": r"[0-6]", "adults": r"[0-9]{1,2}", "children": r"[0-9]{1,2}"}
        for name, value in zip(fields[::2], fields[1::2]):
            if name == "without" and re.fullmatch(r"[a-z]+", value):
                self.without.add(value)
            elif name == "via" and self.via is None:
                self.via = value
            elif (name in forms and name not in self.numbers
                  and re.fullmatch(forms[name], value)):
                self.numbers[name] = int(value)
            else:
                raise QuestionError("cannot be read")

    def check_stops(self, table):
        for code in (self.start, self.end, self.via):
            if code is not None and code not in table.names:
                raise QuestionError("unknown stop " + code)
        if self.start == self.end:
            raise QuestionError("start and end are the same")


# ---------------------------------------------------------------- search

class Ride:
    def __init__(self, service, offset, board, alight):
        self.service = service
        self.start = service.calls[board][0]
        self.end = service.calls[alight][0]
        self.departure = service.calls[board][2] + offset
        self.arrival = service.calls[alight][1] + offset
        self.steps = alight - board

    def key(self):
        return (self.departure, self.service.ident, self.start, self.end)


class Journey:
    def __init__(self, leave, arrive, rides):
        self.leave = leave
        self.arrive = arrive
        self.rides = rides


def better_start(new, old):
    """Of two ways to reach the same call, prefer late leaving, then the smaller rides."""
    return old is None or (-new[0], new[1]) < (-old[0], old[1])


def runs_near(table, question):
    """All service runs, as (service, offset in minutes), that may matter for the question."""
    return [(service, offset * DAY)
            for service in table.services.values()
            if service.kind not in question.without
            for offset in range(-3, 3)
            if (question.day + offset) % 7 in service.days]


def ways_to_board(table, question, reached, code, departure):
    """Yield (leave, ride keys, rides, via touched) for everybody who can board here now.

    `reached` holds the ends of the journeys with one ride less, or None for the first ride.
    """
    if reached is None:
        walk = 0 if code == question.start else table.walk(question.start, code)
        if walk is not None and departure - walk >= question.earliest:
            yield departure - walk, (), (), question.via in (None, question.start, question.end)
        return
    for stop, arrivals in reached.items():
        pause = table.change[code] if stop == code else table.walk(stop, code)
        if pause is None:
            continue
        for arrival, (leave, keys, rides), touched in arrivals:
            if arrival + pause <= departure:
                yield leave, keys, rides, touched


def ride_once(table, question, runs, reached):
    """Extend the journeys in `reached` by one ride; same form of result."""
    result = {}
    for service, offset in runs:
        on_board = {}            # via touched -> (leave, keys + boarding, rides, call index)
        for index, (code, arrival, departure) in enumerate(service.calls):
            if arrival is not None and arrival + offset <= question.latest:
                if code == question.via and False in on_board:
                    entry = on_board.pop(False)
                    if better_start(entry, on_board.get(True)):
                        on_board[True] = entry
                for touched, (leave, _, rides, board) in on_board.items():
                    all_rides = rides + (Ride(service, offset, board, index),)
                    keys = tuple(ride.key() for ride in all_rides)
                    result.setdefault(code, []).append(
                        (arrival + offset, (leave, keys, all_rides), touched))
            if departure is None or departure + offset > question.latest:
                continue
            for leave, keys, rides, touched in ways_to_board(
                    table, question, reached, code, departure + offset):
                touched = touched or code == question.via
                boarding = (departure + offset, service.ident, code)
                entry = (leave, keys + (boarding,), rides, index)
                if better_start(entry, on_board.get(touched)):
                    on_board[touched] = entry
    return result


def finished(table, question, reached):
    for stop, arrivals in reached.items():
        walk = 0 if stop == question.end else table.walk(stop, question.end)
        if walk is None:
            continue
        for arrival, (leave, _, rides), touched in arrivals:
            if touched and arrival + walk <= question.latest:
                yield Journey(leave, arrival + walk, rides)


def walk_only(table, question):
    minutes = table.walk(question.start, question.end)
    if minutes is None or question.via not in (None, question.start, question.end):
        return []
    if question.mode == "after":
        return [Journey(question.time, question.time + minutes, ())]
    return [Journey(question.time - minutes, question.time, ())]


def find_options(table, question):
    """The best journey for each number of rides, if it beats those with fewer rides."""
    def merit(journey):
        if question.mode == "after":
            return journey.arrive
        return -journey.leave

    def order(journey):
        keys = [ride.key() for ride in journey.rides]
        if question.mode == "after":
            return journey.arrive, -journey.leave, keys
        return -journey.leave, journey.arrive, keys

    options = walk_only(table, question)
    runs = runs_near(table, question)
    reached = None
    for _ in range(question.max_rides):
        reached = ride_once(table, question, runs, reached)
        best = min(finished(table, question, reached), key=order, default=None)
        if best and all(merit(best) < merit(option) for option in options):
            options.append(best)
    return options


# ---------------------------------------------------------------- output

def cost(question, journey):
    total = 0
    for ride in journey.rides:
        price = ride.service.price(ride.steps)
        total += question.adults * price + question.children * ((price + 1) // 2)
    if question.adults + question.children >= 10:
        total = (total * 80 + 99) // 100
    return "%d.%02d" % divmod(total, 100)


def plural(number, word):
    return "%d %s%s" % (number, word, "" if number == 1 else "s")


def moment(question, time):
    days, minutes = divmod(time, DAY)
    return "%s %02d:%02d" % (DAY_NAMES[(question.day + days) % 7], minutes // 60, minutes % 60)


def journey_lines(table, question, journey):
    def line(start_time, start, end_time, end, how):
        return "  %s %s - %s %s: %s" % (moment(question, start_time), table.names[start],
                                        moment(question, end_time), table.names[end], how)

    time, place = journey.leave, question.start
    for number, ride in enumerate(journey.rides):
        if ride.start != place:
            arrive = ride.departure if number == 0 else time + table.walk(place, ride.start)
            yield line(time, place, arrive, ride.start, "walk")
        yield line(ride.departure, ride.start, ride.arrival, ride.end, "%s %s, %s" % (
            ride.service.kind, ride.service.ident, plural(ride.steps, "stop")))
        time, place = ride.arrival, ride.end
    if place != question.end:
        yield line(time, place, journey.arrive, question.end, "walk")


def answer(table, number, fields):
    question = Question(fields)
    question.check_stops(table)
    lines = ["Question %d: %s to %s, %s %s %s" % (
        number, question.start, question.end, question.mode, question.day_name, question.clock)]
    options = find_options(table, question)
    for count, journey in enumerate(options, 1):
        lines.append("Option %d: leave %s, arrive %s, %d:%02d h, %s, %s" % (
            count, moment(question, journey.leave), moment(question, journey.arrive),
            *divmod(journey.arrive - journey.leave, 60),
            plural(max(0, len(journey.rides) - 1), "change"), cost(question, journey)))
        lines.extend(journey_lines(table, question, journey))
    if not options:
        lines.append("No connection.")
    return lines


def main():
    try:
        table = load_timetable(sys.argv[1:])
    except TimetableError as error:
        print("journey: %s" % error, file=sys.stderr)
        return 2
    status = 0
    blocks = []
    for number, fields in enumerate(fields_of(sys.stdin.read()), 1):
        try:
            blocks.append(answer(table, number, fields))
        except QuestionError as error:
            blocks.append(["Question %d: %s" % (number, error)])
            status = 1
    if blocks:
        print("\n\n".join("\n".join(block) for block in blocks))
    return status


if __name__ == "__main__":
    sys.exit(main())
