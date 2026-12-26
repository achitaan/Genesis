"""Connections for a travel club: answers questions about a weekly timetable."""

import re
import sys

DAY = 1440
DAY_NAMES = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
NEVER = float("inf")

CODE = re.compile(r"[A-Z0-9]{1,5}\Z")
MINUTES = re.compile(r"[0-9]{1,3}\Z")
SERVICE_ID = re.compile(r"[A-Za-z0-9-]+\Z")
KIND = re.compile(r"[a-z]+\Z")
DAYS = re.compile(r"1?2?3?4?5?6?7?\Z")
MONEY = re.compile(r"[0-9]+\.[0-9]{2}\Z")
LONG_TIME = re.compile(r"([0-3][0-9]|4[0-7]):([0-5][0-9])\Z")
CLOCK_TIME = re.compile(r"([01][0-9]|2[0-3]):([0-5][0-9])\Z")
PERSONS = re.compile(r"[0-9]{1,2}\Z")


class InputError(Exception):
    """The timetable cannot be used."""


def require(condition):
    if not condition:
        raise InputError


def content_lines(text):
    """Yield the fields of every line that is neither empty nor a comment."""
    for line in text.split("\n"):
        fields = [field for field in re.split(r"[ \t]+", line) if field]
        if fields and not fields[0].startswith("#"):
            yield fields


def parse_time(word, pattern):
    match = pattern.match(word)
    return int(match[1]) * 60 + int(match[2]) if match else None


def cents(word):
    return int(word.replace(".", ""))


# ---------------------------------------------------------------- timetable


class Stop:
    def __init__(self, change, name):
        self.change = change
        self.name = name


class Service:
    def __init__(self, ident, kind, days, base, step):
        self.ident = ident
        self.kind = kind
        self.days = days    # set of 0 (Monday) to 6
        self.base = base
        self.step = step
        self.calls = []     # (stop code, arrival or None, departure or None)

    def add_call(self, code, arrival, departure):
        if self.calls:
            require(arrival is not None)
            previous = self.calls[-1][2]
            require(previous is not None and arrival > previous)
            require(departure is None or departure >= arrival)
            require(all(call[0] != code for call in self.calls))
        else:
            require(arrival is None and departure is not None)
        self.calls.append((code, arrival, departure))

    def require_complete(self):
        require(len(self.calls) >= 2 and self.calls[-1][2] is None)


class Timetable:
    def __init__(self):
        self.stops = {}
        self.walks = {}     # code -> {code: minutes}, in both directions
        self.services = {}

    def read(self, path):
        try:
            with open(path, encoding="latin-1", newline="") as file:
                text = file.read()
        except (OSError, ValueError):
            raise InputError from None
        service = None
        for word, *fields in content_lines(text):
            if word == "stop":
                self.add_stop(fields)
            elif word == "walk":
                self.add_walk(fields)
            elif word == "service":
                if service:
                    service.require_complete()
                service = self.add_service(fields)
            elif word == "call":
                require(service is not None and len(fields) == 3)
                code, *times = fields
                require(CODE.match(code))
                minutes = [parse_time(time, LONG_TIME) for time in times]
                require(all(value is not None or time == "-"
                            for value, time in zip(minutes, times)))
                service.add_call(code, *minutes)
            else:
                raise InputError
        if service:
            service.require_complete()

    def add_stop(self, fields):
        require(len(fields) >= 3)
        code, change, *name = fields
        require(CODE.match(code) and MINUTES.match(change) and code not in self.stops)
        self.stops[code] = Stop(int(change), " ".join(name))

    def add_walk(self, fields):
        require(len(fields) == 3)
        one, other, minutes = fields
        require(CODE.match(one) and CODE.match(other) and one != other)
        require(MINUTES.match(minutes) and int(minutes) > 0)
        require(other not in self.walks.get(one, {}))
        self.walks.setdefault(one, {})[other] = int(minutes)
        self.walks.setdefault(other, {})[one] = int(minutes)

    def add_service(self, fields):
        require(len(fields) == 5)
        ident, kind, days, base, step = fields
        require(SERVICE_ID.match(ident) and KIND.match(kind) and DAYS.match(days))
        require(MONEY.match(base) and MONEY.match(step) and ident not in self.services)
        service = Service(ident, kind, {int(day) - 1 for day in days}, cents(base), cents(step))
        self.services[ident] = service
        return service

    def require_defined_stops(self):
        require(all(code in self.stops for code in self.walks))
        for service in self.services.values():
            require(all(call[0] in self.stops for call in service.calls))


# ---------------------------------------------------------------- questions


class Question:
    def __init__(self, fields):
        """Raise ValueError if the question does not have the right form."""
        if len(fields) < 5:
            raise ValueError
        self.start, self.end, self.mode, self.day, self.clock, *options = fields
        minutes = parse_time(self.clock, CLOCK_TIME)
        if self.mode not in ("after", "by") or self.day not in DAY_NAMES or minutes is None:
            raise ValueError
        # One week later than necessary, so that all times stay positive.
        self.time = (7 + DAY_NAMES.index(self.day)) * DAY + minutes
        self.without = set()
        found = {}
        if len(options) % 2:
            raise ValueError
        for name, value in zip(options[::2], options[1::2]):
            if name == "without" and KIND.match(value):
                self.without.add(value)
            elif name in found:
                raise ValueError
            elif name == "via":
                found[name] = value
            elif (name == "changes" and re.match(r"[0-6]\Z", value)
                    or name in ("adults", "children") and PERSONS.match(value)):
                found[name] = int(value)
            else:
                raise ValueError
        self.via = found.get("via")
        self.changes = found.get("changes", 3)
        self.adults = found.get("adults", 1)
        self.children = found.get("children", 0)
        if self.adults + self.children < 1:
            raise ValueError

    def mistake(self, stops):
        """The reason why the question has no answer, or None."""
        for code in (self.start, self.end, self.via):
            if code is not None and code not in stops:
                return f"unknown stop {code}"
        if self.start == self.end:
            return "start and end are the same"
        return None


# ---------------------------------------------------------------- search


class Ride:
    def __init__(self, service, first, last, day_start):
        self.service = service
        self.board, _, departure = service.calls[first]
        self.alight, arrival, _ = service.calls[last]
        self.departure = day_start + departure
        self.arrival = day_start + arrival
        self.stops = last - first

    def key(self):
        return self.departure, self.service.ident, self.board, self.alight


class Journey:
    def __init__(self, leave, arrive, rides):
        self.leave = leave
        self.arrive = arrive
        self.rides = rides


class Search:
    """Finds the best journeys for one question.

    Tables are dictionaries from (stop code, seen) to a time; `seen` tells whether the
    `via` stop has been touched (always true if nothing is left to be touched).
    """

    def __init__(self, timetable, question):
        self.stops = timetable.stops
        self.walks = timetable.walks
        self.question = question
        self.start = question.start
        self.end = question.end
        self.via = question.via
        self.seen_at_start = question.via in (None, question.start, question.end)
        if question.mode == "after":
            self.low, self.high = question.time, question.time + DAY
        else:
            self.low, self.high = question.time - DAY, question.time
        self.trips = self.trips_in_window(timetable)

    def trips_in_window(self, timetable):
        """(service, start of its day, calls with absolute times) of every useful trip."""
        trips = []
        for service in timetable.services.values():
            if service.kind in self.question.without:
                continue
            for day in range(self.low // DAY - 1, self.high // DAY + 1):
                begin = day * DAY
                if (day % 7 not in service.days
                        or begin + service.calls[-2][2] < self.low
                        or begin + service.calls[1][1] > self.high):
                    continue
                calls = [(code,
                          None if arrival is None else begin + arrival,
                          None if departure is None else begin + departure)
                         for code, arrival, departure in service.calls]
                trips.append((service, begin, calls))
        return trips

    def options(self):
        """The journeys for the answer, fewest rides first."""
        after = self.question.mode == "after"
        found = []
        minutes = self.walks.get(self.start, {}).get(self.end)
        if minutes is not None and self.seen_at_start:
            leave = self.low if after else self.high - minutes
            found.append(Journey(leave, leave + minutes, []))
        most = self.question.changes + 1
        best = self.earliest_arrivals(most) if after else self.latest_leavings(most)
        for count, value in enumerate(best, 1):
            if after:
                if value > self.high or found and value >= found[-1].arrive:
                    continue
                arrive = value
                limits = self.latest_alightings(arrive, count)
                leave = self.latest_leaving(limits[-1])
            else:
                if value < self.low or found and value <= found[-1].leave:
                    continue
                leave = value
                arrive = list(self.arrivals_from(leave, count))[-1]
                limits = self.latest_alightings(arrive, count)
            found.append(Journey(leave, arrive, self.first_rides(leave, limits)))
        return found

    # Forwards in time: `ready` is the earliest time at which one can board.

    def ready_at_start(self, leave):
        ready = {(self.start, self.seen_at_start): leave}
        for code, minutes in self.walks.get(self.start, {}).items():
            ready[code, self.seen_at_start] = leave + minutes
        return ready

    def ready_after(self, arrivals):
        ready = {}
        for (code, seen), time in arrivals.items():
            steps = [(code, self.stops[code].change), *self.walks.get(code, {}).items()]
            for other, minutes in steps:
                if time + minutes < ready.get((other, seen), NEVER):
                    ready[other, seen] = time + minutes
        return ready

    def earliest_arrivals(self, most):
        return self.arrivals_from(self.low, most)

    def arrivals_from(self, leave, most):
        """Yield the earliest arrival at the end with exactly 1, 2, ... rides."""
        ready = self.ready_at_start(leave)
        for _ in range(most):
            arrivals = self.ride_forwards(ready)
            yield min((time + self.minutes_to_end(code)
                       for (code, seen), time in arrivals.items() if seen), default=NEVER)
            ready = self.ready_after(arrivals)

    def ride_forwards(self, ready):
        arrivals = {}
        for _, _, calls in self.trips:
            aboard = [False, False]
            for code, arrival, departure in calls:
                if code == self.via and aboard[False]:
                    aboard = [False, True]
                for seen in (False, True):
                    if aboard[seen] and arrival < arrivals.get((code, seen), NEVER):
                        arrivals[code, seen] = arrival
                if departure is None:
                    break
                for seen in (False, True):
                    if departure >= ready.get((code, seen), NEVER):
                        aboard[seen or code == self.via] = True
        return arrivals

    def minutes_to_end(self, code):
        return 0 if code == self.end else self.walks.get(code, {}).get(self.end, NEVER)

    # Backwards in time: `limits` is the latest time at which one can alight.

    def limits_at_end(self, arrive):
        limits = {(self.end, True): arrive}
        for code, minutes in self.walks.get(self.end, {}).items():
            limits[code, True] = arrive - minutes
        return limits

    def limits_before(self, departures):
        limits = {}
        for (code, seen), time in departures.items():
            steps = [(code, self.stops[code].change), *self.walks.get(code, {}).items()]
            for other, minutes in steps:
                if time - minutes > limits.get((other, seen), -NEVER):
                    limits[other, seen] = time - minutes
        return limits

    def latest_alightings(self, arrive, count):
        """Tables of limits for the last ride, the last but one, ..., the first of `count`."""
        tables = [self.limits_at_end(arrive)]
        while len(tables) < count:
            tables.append(self.limits_before(self.ride_backwards(tables[-1])))
        return tables

    def latest_leavings(self, most):
        """Yield the latest leaving with exactly 1, 2, ... rides."""
        limits = self.limits_at_end(self.high)
        for _ in range(most):
            departures = self.ride_backwards(limits)
            yield self.leaving(departures)
            limits = self.limits_before(departures)

    def latest_leaving(self, limits):
        return self.leaving(self.ride_backwards(limits))

    def leaving(self, departures):
        steps = [(self.start, 0), *self.walks.get(self.start, {}).items()]
        return max(departures.get((code, self.seen_at_start), -NEVER) - minutes
                   for code, minutes in steps)

    def ride_backwards(self, limits):
        """The latest departures of rides that end within the limits."""
        departures = {}
        for _, _, calls in self.trips:
            useful = [False, False]     # to be aboard after this call, by `seen`
            for code, arrival, departure in reversed(calls):
                if departure is not None:
                    for seen in (False, True):
                        if (useful[seen or code == self.via]
                                and departure > departures.get((code, seen), -NEVER)):
                            departures[code, seen] = departure
                if arrival is None:
                    break
                for seen in (False, True):
                    if arrival <= limits.get((code, seen), -NEVER):
                        useful[seen] = True
                if code == self.via:
                    useful[False] = useful[True]
        return departures

    # Reconstruction

    def first_rides(self, leave, limits):
        """The rides that come first in order of their keys, one after another."""
        ready = self.ready_at_start(leave)
        seen = self.seen_at_start
        rides = []
        for table in reversed(limits):
            ride, seen = min(self.possible_rides(ready, table, seen),
                             key=lambda item: item[0].key())
            rides.append(ride)
            ready = self.ready_after({(ride.alight, seen): ride.arrival})
        return rides

    def possible_rides(self, ready, limits, seen):
        for service, begin, calls in self.trips:
            for first, (board, _, departure) in enumerate(calls[:-1]):
                if departure < ready.get((board, seen), NEVER):
                    continue
                seen_now = seen or board == self.via
                for last in range(first + 1, len(calls)):
                    code, arrival, _ = calls[last]
                    seen_now = seen_now or code == self.via
                    if arrival <= limits.get((code, seen_now), -NEVER):
                        yield Ride(service, first, last, begin), seen_now


# ---------------------------------------------------------------- output


def moment(time):
    minutes = time % DAY
    return f"{DAY_NAMES[time // DAY % 7]} {minutes // 60:02}:{minutes % 60:02}"


def cost(question, rides):
    total = 0
    for ride in rides:
        price = ride.service.base + ride.service.step * ride.stops
        total += question.adults * price + question.children * ((price + 1) // 2)
    if question.adults + question.children >= 10:
        total = (total * 8 + 9) // 10
    return f"{total // 100}.{total % 100:02}"


def journey_legs(question, journey):
    """(start time, stop code, end time, stop code, description) of each ride and walk."""
    if not journey.rides:
        return [(journey.leave, question.start, journey.arrive, question.end, "walk")]
    legs = []
    time, place = journey.leave, question.start
    for ride in journey.rides:
        if ride.board != place:
            legs.append((time, place, None, ride.board, "walk"))
        service = ride.service
        stops = "1 stop" if ride.stops == 1 else f"{ride.stops} stops"
        legs.append((ride.departure, ride.board, ride.arrival, ride.alight,
                     f"{service.kind} {service.ident}, {stops}"))
        time, place = ride.arrival, ride.alight
    if place != question.end:
        legs.append((time, place, journey.arrive, question.end, "walk"))
    return legs


def answer(timetable, question):
    lines = []
    for number, journey in enumerate(Search(timetable, question).options(), 1):
        changes = max(len(journey.rides) - 1, 0)
        length = journey.arrive - journey.leave
        lines.append(
            f"Option {number}: leave {moment(journey.leave)}, arrive {moment(journey.arrive)}, "
            f"{length // 60}:{length % 60:02} h, "
            f"{changes} change{'' if changes == 1 else 's'}, {cost(question, journey.rides)}")
        for begin, origin, end, target, text in journey_legs(question, journey):
            if end is None:     # a walk to the next ride
                end = begin + timetable.walks[origin][target]
            lines.append(f"  {moment(begin)} {timetable.stops[origin].name} - "
                         f"{moment(end)} {timetable.stops[target].name}: {text}")
    return lines or ["No connection."]


def main(paths):
    timetable = Timetable()
    try:
        require(paths)
        for path in paths:
            timetable.read(path)
        timetable.require_defined_stops()
    except InputError:
        return 2

    status = 0
    blocks = []
    text = sys.stdin.buffer.read().decode("latin-1")
    for number, fields in enumerate(content_lines(text), 1):
        try:
            question = Question(fields)
            mistake = question.mistake(timetable.stops)
        except ValueError:
            mistake = "cannot be read"
        if mistake:
            status = 1
            blocks.append(f"Question {number}: {mistake}\n")
            continue
        heading = (f"Question {number}: {question.start} to {question.end}, "
                   f"{question.mode} {question.day} {question.clock}")
        blocks.append("\n".join([heading, *answer(timetable, question)]) + "\n")
    sys.stdout.write("\n".join(blocks))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
