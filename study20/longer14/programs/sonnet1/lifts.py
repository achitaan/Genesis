#!/usr/bin/env python3
"""Second by second simulation of the lifts of a building.

Reads commands from stdin and prints the results. The simulation (Person,
Lift, Building) is separate from the statistics and the command interpreter.
"""
import copy
import re
import sys
from enum import Enum

MAX_LIFTS = 8


def sign(number):
    return (number > 0) - (number < 0)


class Person:
    def __init__(self, number, arrival, source, target):
        self.number = number
        self.arrival = arrival
        self.source = source
        self.target = target
        self.lift = None        # name of the lift chosen
        self.entered = None     # time of entering
        self.left = None        # time of leaving

    @property
    def direction(self):
        return sign(self.target - self.source)

    @property
    def queue_order(self):
        return (self.arrival, self.number)


class Action(Enum):
    REST = "rest"
    OPENING = "opening"
    TRANSFER = "transfer"
    CLOSING = "closing"
    MOVING = "moving"


DURATIONS = {Action.OPENING: 2, Action.TRANSFER: 1, Action.CLOSING: 2}


class Lift:
    def __init__(self, name, low, high, room, speed, added):
        self.name = name
        self.low = low
        self.high = high
        self.room = room
        self.speed = speed
        self.added = added
        self.floor = low
        self.action = Action.REST
        self.ends = added
        self.direction = 0      # +1 up, -1 down, 0 none
        self.step = 0           # direction of the present move
        self.in_service = True
        self.home = None
        self.riders = []
        self.waiting = []
        self.carried = 0
        self.moved = 0
        self.stops = 0
        self.busy = 0

    def serves(self, *floors):
        return all(self.low <= floor <= self.high for floor in floors)

    # --- What the lift knows about its goals ---

    def goals(self):
        yield from (person.target for person in self.riders)
        yield from (person.source for person in self.waiting)

    def has_goal_towards(self, direction):
        return any((goal - self.floor) * direction > 0 for goal in self.goals())

    def cost(self, person):
        if self.direction == 0 or (
                person.direction == self.direction
                and (person.source - self.floor) * self.direction >= 0):
            way = abs(person.source - self.floor)
        else:
            beyond = [goal for goal in self.goals()
                      if (goal - self.floor) * self.direction > 0]
            far = self.floor
            if beyond:
                far = max(beyond) if self.direction > 0 else min(beyond)
            way = abs(far - self.floor) + abs(person.source - far)
        return self.speed * way + 5 * (len(self.riders) + len(self.waiting))

    def waiting_here(self, direction=0):
        """Persons waiting at this floor, for one direction or for any."""
        return [person for person in self.waiting
                if person.source == self.floor
                and direction in (0, person.direction)]

    def has_room(self):
        return len(self.riders) < self.room

    # --- Actions ---

    def _start(self, action, time):
        self.action = action
        self.ends = time + (self.speed if action is Action.MOVING
                            else DURATIONS[action])

    def _open(self, building):
        self.stops += 1
        self._start(Action.OPENING, building.time)
        building.log_event(self, f"{self.name} opens at {self.floor}")

    def _close(self, building):
        self._start(Action.CLOSING, building.time)
        building.log_event(self, f"{self.name} closes at {self.floor}")

    def _move(self, step, building):
        self.step = step
        self._start(Action.MOVING, building.time)

    def advance(self, building):
        """Do the next thing: the lift rests or its action has ended."""
        if self.action is Action.MOVING:
            self.floor += self.step
            self.moved += 1
        if self.action in (Action.OPENING, Action.TRANSFER):
            self._doors_open(building)
        else:
            self._doors_closed(building)

    def _doors_open(self, building):
        leaving = [p for p in self.riders if p.target == self.floor]
        if leaving:
            person = min(leaving, key=lambda p: p.number)
            self.riders.remove(person)
            person.left = building.time
            self.carried += 1
            self._start(Action.TRANSFER, building.time)
            building.log_event(self, f"person {person.number} leaves "
                                     f"{self.name} at {self.floor}")
            return
        if (self.direction and not self.riders
                and not self.has_goal_towards(self.direction)):
            self.direction = 0
        queue = self.waiting_here(self.direction)
        if queue and self.has_room():
            person = min(queue, key=lambda p: p.queue_order)
            self.waiting.remove(person)
            self.riders.append(person)
            person.entered = building.time
            self.direction = person.direction
            self._start(Action.TRANSFER, building.time)
            building.log_event(self, f"person {person.number} enters "
                                     f"{self.name} at {self.floor}")
            return
        self._close(building)

    def _doors_closed(self, building):
        if self.direction:
            if (any(p.target == self.floor for p in self.riders)
                    or (self.has_room()
                        and self.waiting_here(self.direction))):
                self._open(building)
            elif self.has_goal_towards(self.direction):
                self._move(self.direction, building)
            elif self.waiting_here():
                self.direction = -self.direction
                self._open(building)
            elif self.has_goal_towards(-self.direction):
                self.direction = -self.direction
                self._move(self.direction, building)
            else:
                self.direction = 0
                self._no_direction(building)
        else:
            self._no_direction(building)

    def _no_direction(self, building):
        here = self.waiting_here()
        if here:
            self.direction = min(here, key=lambda p: p.queue_order).direction
            self._open(building)
        elif self.waiting:
            nearest = min((p.source for p in self.waiting),
                          key=lambda f: (abs(f - self.floor), f))
            self.direction = sign(nearest - self.floor)
            self._move(self.direction, building)
        elif self.home is not None and self.home != self.floor:
            self._move(sign(self.home - self.floor), building)
        elif self.action is not Action.REST:
            self.action = Action.REST
            building.log_event(self, f"{self.name} rests at {self.floor}")

    def is_idle(self):
        """Whether nothing will happen until something comes from outside."""
        return (self.action is Action.REST and not self.waiting
                and self.home in (None, self.floor))


class Building:
    def __init__(self, floors, output):
        self.floors = floors
        self.time = 0
        self.lifts = []             # in the order in which they were added
        self.persons = []           # person n is persons[n - 1]
        self.arrivals = {}          # time -> persons still to come
        self.unassigned = []        # waiting without a lift
        self.log = "none"
        self.output = output        # list that receives the log lines

    def log_event(self, lift, message):
        if self.log in ("all", lift.name):
            self.output.append(f"{self.time}: {message}")

    def lift(self, name):
        return next((lift for lift in self.lifts if lift.name == name), None)

    def announce(self, arrival, source, target):
        person = Person(len(self.persons) + 1, arrival, source, target)
        self.persons.append(person)
        self.arrivals.setdefault(arrival, []).append(person)
        return person

    def choose(self, person):
        candidates = [lift for lift in self.lifts
                      if lift.in_service
                      and lift.serves(person.source, person.target)]
        if not candidates:
            person.lift = None
            self.unassigned.append(person)
            return
        lift = min(candidates, key=lambda each: each.cost(person))
        person.lift = lift.name
        lift.waiting.append(person)
        self.log_event(lift, f"person {person.number} at {person.source} "
                             f"takes {lift.name} to {person.target}")

    def choose_anew(self, closed=None):
        """Let those without a lift (and those of a closed one) choose."""
        pool = self.unassigned
        self.unassigned = []
        if closed is not None:
            pool += closed.waiting
            closed.waiting = []
        for person in pool:
            person.lift = None
        for person in sorted(pool, key=lambda p: p.number):
            self.choose(person)

    def tick(self):
        self.time += 1
        for person in self.arrivals.pop(self.time, []):
            self.choose(person)
        for lift in self.lifts:
            if lift.action is Action.REST or lift.ends == self.time:
                lift.advance(self)
        for lift in self.lifts:
            if lift.action is not Action.REST:
                lift.busy += 1

    def skip_idle_time(self, limit=None):
        """Jump over seconds in which certainly nothing happens."""
        if all(lift.is_idle() for lift in self.lifts):
            until = [t - 1 for t in (min(self.arrivals, default=None),)
                     if t is not None]
            if limit is not None:
                until.append(limit)
            if until:
                self.time = max(self.time, min(until))

    def run_until(self, time):
        while self.time < time:
            self.skip_idle_time(time)
            if self.time < time:
                self.tick()

    def is_active(self):
        return bool(self.arrivals) or any(
            lift.riders or lift.waiting for lift in self.lifts)

    def finish(self):
        while self.is_active():
            self.skip_idle_time()
            self.tick()

    def silent_copy(self):
        """A copy for looking into the future, which writes no log."""
        output, self.output = self.output, []
        clone = copy.deepcopy(self)
        self.output = output
        clone.log = "none"
        return clone

    def came(self):
        return [p for p in self.persons if p.arrival <= self.time]


# --- Views and statistics ----------------------------------------------------

def average(total, count):
    """total / count with one digit after the point, rounded half up."""
    tenths = (total * 20 + count) // (2 * count)
    return f"{tenths // 10}.{tenths % 10}"


def waiting_time(person):
    return person.entered - person.arrival


def picture(building):
    queues = {}
    for person in sorted(building.came(), key=lambda p: p.queue_order):
        if person.entered is None:
            queues.setdefault(person.source, []).append(
                f" {person.number}>{person.target}")
    lines = [f"time {building.time}"]
    if building.lifts:
        lines.append("  " + "".join(f"  {lift.name}  "
                                    for lift in building.lifts))
    for floor in range(building.floors, 0, -1):
        cells = []
        for lift in building.lifts:
            if not lift.serves(floor):
                cells.append(" " * 5)
            elif lift.floor != floor:
                cells.append("  .  ")
            else:
                if lift.action is Action.REST:
                    left, right = "[", "]"
                elif lift.action is Action.MOVING:
                    left = right = "^" if lift.step > 0 else "v"
                else:
                    left, right = "<", ">"
                cells.append(f" {left}{len(lift.riders):2d}{right}")
        lines.append(f"{floor:2d}" + "".join(cells)
                     + "".join(queues.get(floor, [])))
    return [line.rstrip() for line in lines]


def report(building):
    came = building.came()
    entered = [p for p in came if p.entered is not None]
    done = [p for p in came if p.left is not None]
    lines = [f"time {building.time}: {len(came)} came, "
             f"{len(came) - len(entered)} waiting, "
             f"{len(entered) - len(done)} riding, {len(done)} done"]
    for title, group, duration in (
            ("wait", entered, waiting_time),
            ("ride", done, lambda p: p.left - p.entered)):
        if not group:
            lines.append(f"{title}: none")
            continue
        longest = max(group, key=lambda p: (duration(p), -p.number))
        mean = average(sum(map(duration, group)), len(group))
        lines.append(f"{title}: average {mean}, longest {duration(longest)} "
                     f"by person {longest.number}")
    for lift in building.lifts:
        seconds = building.time - lift.added
        busy = lift.busy * 100 // seconds if seconds else 0
        closed = "" if lift.in_service else ", closed"
        lines.append(f"{lift.name}: {lift.carried} carried, "
                     f"{lift.moved} floors, {lift.stops} stops, "
                     f"busy {busy}%{closed}")
    return lines


def floor_statistics(building):
    lines = []
    came = building.came()
    for floor in range(building.floors, 0, -1):
        here = [p for p in came if p.source == floor]
        arrived = sum(1 for p in came
                      if p.target == floor and p.left is not None)
        if not here and not arrived:
            continue
        up = sum(1 for p in here if p.direction > 0)
        waits = [waiting_time(p) for p in here if p.entered is not None]
        mean = average(sum(waits), len(waits)) if waits else "-"
        lines.append(f"floor {floor}: {up} up, {len(here) - up} down, "
                     f"{arrived} arrived, wait {mean}")
    return lines or ["nobody came"]


def slowest(building, count):
    done = [p for p in building.persons if p.left is not None]
    done.sort(key=lambda p: (p.arrival - p.left, p.number))
    return [f"person {p.number}: {p.left - p.arrival} seconds from "
            f"{p.source} to {p.target}, {waiting_time(p)} of them waiting"
            for p in done[:count]] or ["nobody is done"]


def wait_histogram(building, width):
    counts = {}
    for person in building.persons:
        if person.entered is not None:
            key = waiting_time(person) // width
            counts[key] = counts.get(key, 0) + 1
    if not counts:
        return ["nobody has entered"]
    most = max(counts.values())
    lines = []
    for key in range(max(counts) + 1):
        number = counts.get(key, 0)
        stars = "*" * ((number * 40 + most - 1) // most)
        lines.append(f"{key * width}-{(key + 1) * width - 1}: "
                     f"{number} {stars}".rstrip())
    return lines


def predict(building, number):
    future = building.silent_copy()
    person = future.persons[number - 1]
    while person.left is None:
        if (person.arrival <= future.time and person.lift is None
                and person.entered is None):
            return f"person {number} is left waiting"
        future.skip_idle_time()
        future.tick()
    return (f"person {number} enters {person.lift} at {person.entered} "
            f"and leaves it at {person.left}")


def best_home(building, lift):
    best = None
    for floor in range(lift.low, lift.high + 1):
        future = building.silent_copy()
        future.lift(lift.name).home = floor
        future.finish()
        waits = [waiting_time(p) for p in future.persons
                 if p.entered is not None]
        if best is None or sum(waits) < best[0]:
            best = (sum(waits), floor, len(waits))
    total, floor, count = best
    mean = average(total, count) if count else "-"
    return f"best home for {lift.name}: {floor}, wait {mean}"


# --- Commands ----------------------------------------------------------------

class CommandError(Exception):
    pass


def number_field(low, high):
    def parse(word):
        if re.fullmatch(r"[0-9]+", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def name_field(word):
    return word if re.fullmatch(r"[A-Z]", word) else None


def log_field(word):
    return word if word in ("all", "none") else name_field(word)


floor_field = number_field(1, 40)
time_field = number_field(1, 100000)
person_field = number_field(1, 99999)

FORMS = {
    "building": [number_field(2, 40)],
    "lift": [name_field, floor_field, floor_field, number_field(1, 20),
             number_field(1, 9)],
    "person": [time_field, floor_field, floor_field],
    "stream": [time_field, number_field(0, 1000), number_field(1, 500),
               floor_field, floor_field],
    "close": [name_field], "open": [name_field],
    "home": [name_field, floor_field], "log": [log_field],
    "run": [time_field], "finish": [], "show": [],
    "where": [person_field], "predict": [person_field],
    "besthome": [name_field], "report": [], "floors": [],
    "slowest": [number_field(1, 50)], "waits": [number_field(1, 1000)],
}


class Interpreter:
    def __init__(self):
        self.building = None
        self.out = []

    def execute(self, words):
        command, *fields = words
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        parsers = FORMS[command]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for field, parser in zip(fields, parsers):
            value = parser(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        if command != "building" and self.building is None:
            raise CommandError("no building")
        getattr(self, "do_" + command)(*values)

    def require_lift(self, name):
        lift = self.building.lift(name)
        if lift is None:
            raise CommandError(f"no lift {name}")
        return lift

    def require_floors(self, *floors):
        for floor in floors:
            if floor > self.building.floors:
                raise CommandError(f"no floor {floor}")

    def require_person(self, number):
        if number > len(self.building.persons):
            raise CommandError(f"no person {number}")
        return self.building.persons[number - 1]

    def require_future(self, time):
        if time <= self.building.time:
            raise CommandError(f"time {time} is over")

    def check_journey(self, time, source, target):
        self.require_floors(source, target)
        if source == target:
            raise CommandError(f"already on floor {source}")
        self.require_future(time)
        if not any(lift.serves(source, target)
                   for lift in self.building.lifts):
            raise CommandError(f"no lift from {source} to {target}")

    def do_building(self, floors):
        self.building = Building(floors, self.out)

    def do_lift(self, name, low, high, room, speed):
        building = self.building
        self.require_floors(low, high)
        if low >= high:
            raise CommandError("lift goes nowhere")
        if building.lift(name):
            raise CommandError(f"lift {name} is there already")
        if len(building.lifts) >= MAX_LIFTS:
            raise CommandError(f"more than {MAX_LIFTS} lifts")
        building.lifts.append(
            Lift(name, low, high, room, speed, building.time))
        building.choose_anew()

    def do_person(self, time, source, target):
        self.check_journey(time, source, target)
        person = self.building.announce(time, source, target)
        self.out.append(f"person {person.number}")

    def do_stream(self, time, gap, count, source, target):
        self.check_journey(time, source, target)
        numbers = [self.building.announce(time + i * gap, source,
                                          target).number
                   for i in range(count)]
        if count == 1:
            self.out.append(f"person {numbers[0]}")
        else:
            self.out.append(f"persons {numbers[0]} to {numbers[-1]}")

    def do_close(self, name):
        lift = self.require_lift(name)
        if not lift.in_service:
            raise CommandError(f"lift {name} is closed")
        lift.in_service = False
        self.building.choose_anew(closed=lift)

    def do_open(self, name):
        lift = self.require_lift(name)
        if lift.in_service:
            raise CommandError(f"lift {name} is not closed")
        lift.in_service = True
        self.building.choose_anew()

    def do_home(self, name, floor):
        self.require_floors(floor)
        lift = self.require_lift(name)
        if not lift.serves(floor):
            raise CommandError(f"lift {name} does not serve floor {floor}")
        lift.home = floor

    def do_log(self, what):
        if what not in ("all", "none"):
            self.require_lift(what)
        self.building.log = what

    def do_run(self, time):
        self.require_future(time)
        self.building.run_until(time)

    def do_finish(self):
        building = self.building
        building.finish()
        self.out.append(f"finished at {building.time}, "
                        f"{len(building.unassigned)} left waiting")

    def do_show(self):
        self.out.extend(picture(self.building))

    def do_where(self, number):
        person = self.require_person(number)
        if person.arrival > self.building.time:
            text = f"comes to {person.source} at {person.arrival}"
        elif person.entered is None:
            text = (f"waits at {person.source} for "
                    f"{person.lift or 'nothing'} since {person.arrival}")
        elif person.left is None:
            text = f"rides in {person.lift} since {person.entered}"
        else:
            text = f"left {person.lift} at {person.target} at {person.left}"
        self.out.append(f"person {number} {text}")

    def do_predict(self, number):
        if self.require_person(number).left is not None:
            raise CommandError(f"person {number} is done")
        self.out.append(predict(self.building, number))

    def do_besthome(self, name):
        lift = self.require_lift(name)
        building = self.building
        if not building.arrivals and not any(
                each.waiting for each in building.lifts):
            raise CommandError("nobody to move")
        self.out.append(best_home(building, lift))

    def do_report(self):
        self.out.extend(report(self.building))

    def do_floors(self):
        self.out.extend(floor_statistics(self.building))

    def do_slowest(self, count):
        self.out.extend(slowest(self.building, count))

    def do_waits(self, width):
        self.out.extend(wait_histogram(self.building, width))


def main():
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            interpreter.execute(words)
        except CommandError as error:
            interpreter.out.append(f"line {number}: {error}")
    if interpreter.out:
        print("\n".join(interpreter.out))


if __name__ == "__main__":
    main()
