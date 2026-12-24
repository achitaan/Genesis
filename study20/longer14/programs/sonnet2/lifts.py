#!/usr/bin/env python3
"""Simulate the lifts of a building, second by second.

Reads commands from standard input and prints plain text.

Layout:
    model       Person, Lift and Building (the simulation itself)
    reports     text built from the state of a Building
    commands    parsing of command lines and dispatch
"""
import pickle
import re
import sys

OPEN_TIME = CLOSE_TIME = 2
TRANSFER_TIME = 1
MAX_LIFTS = 8

# What a lift is doing; None means that it rests.
OPENING, TRANSFER, CLOSING, MOVING = "opening", "transfer", "closing", "moving"


def sign(number):
    return (number > 0) - (number < 0)


def average(total, count):
    """One digit after the point, rounded half up."""
    tenths = (20 * total + count) // (2 * count)
    return "%d.%d" % divmod(tenths, 10)


# ---------------------------------------------------------------------------
# Model
# ---------------------------------------------------------------------------

class Person:
    def __init__(self, number, time, source, target):
        self.number = number
        self.time = time            # when the person comes
        self.source = source
        self.target = target
        self.lift = None            # name of the lift waited for or used
        self.entered = None
        self.left = None

    @property
    def wanted(self):
        """The direction the person wants to go in."""
        return sign(self.target - self.source)

    def queue_key(self):
        return self.time, self.number


class Lift:
    def __init__(self, name, low, high, room, speed, added):
        self.name = name
        self.low, self.high = low, high
        self.room = room
        self.speed = speed
        self.added = added
        self.floor = low
        self.direction = 0
        self.home = None
        self.in_service = True
        self.riders = []
        self.waiting = []
        self.action = None
        self.ends = 0
        self.step = 0               # +1 or -1 while moving
        self.carried = 0
        self.moved = 0
        self.stops = 0
        self.busy = 0

    def serves(self, floor):
        return self.low <= floor <= self.high

    def goals(self):
        for person in self.riders:
            yield person.target
        for person in self.waiting:
            yield person.source

    def has_goal_towards(self, direction):
        return any((goal - self.floor) * direction > 0 for goal in self.goals())

    def cost(self, person):
        way = abs(self.floor - person.source)
        direction = self.direction
        on_the_way = (person.wanted == direction
                      and (person.source - self.floor) * direction >= 0)
        if direction and not on_the_way:
            beyond = [g for g in self.goals()
                      if (g - self.floor) * direction > 0]
            far = self.floor
            if beyond:
                far = max(beyond) if direction > 0 else min(beyond)
            way = abs(far - self.floor) + abs(far - person.source)
        return self.speed * way + 5 * (len(self.riders) + len(self.waiting))

    def waiting_here(self, direction=0):
        """Those waiting on this floor who want to go in `direction`."""
        return [p for p in self.waiting
                if p.source == self.floor
                and (not direction or p.wanted == direction)]

    def is_idle(self):
        """True if nothing but a command or a new person can move it."""
        return (self.action is None and not self.waiting
                and (self.home is None or self.home == self.floor))


class Building:
    def __init__(self, floors):
        self.floors = floors
        self.time = 0
        self.lifts = []             # in the order in which they were added
        self.persons = []           # persons[n - 1] is person n
        self.arrivals = {}          # time -> persons still to come
        self.unassigned = []        # came, but wait without a lift
        self.log_choice = "none"
        self.log_lines = None       # output list, or None to stay silent

    # -- lookup -------------------------------------------------------------

    def lift(self, name):
        for lift in self.lifts:
            if lift.name == name:
                return lift
        return None

    def log(self, lift, text):
        if self.log_lines is not None and self.log_choice in ("all", lift.name):
            self.log_lines.append("%d: %s" % (self.time, text))

    # -- changes made by commands -------------------------------------------

    def add_person(self, time, source, target):
        person = Person(len(self.persons) + 1, time, source, target)
        self.persons.append(person)
        self.arrivals.setdefault(time, []).append(person)
        return person

    def add_lift(self, lift):
        self.lifts.append(lift)
        self.reassign([])

    def close(self, lift):
        lift.in_service = False
        released, lift.waiting = lift.waiting, []
        self.reassign(released)

    def open(self, lift):
        lift.in_service = True
        self.reassign([])

    def reassign(self, released):
        """Let `released` and all without a lift choose anew."""
        choosing = sorted(released + self.unassigned, key=lambda p: p.number)
        self.unassigned = []
        for person in choosing:
            self.choose(person)

    def choose(self, person):
        usable = [l for l in self.lifts
                  if l.in_service and l.serves(person.source)
                  and l.serves(person.target)]
        if not usable:
            person.lift = None
            self.unassigned.append(person)
            return
        lift = min(usable, key=lambda l: l.cost(person))  # first of equals
        person.lift = lift.name
        lift.waiting.append(person)
        self.log(lift, "person %d at %d takes %s to %d"
                 % (person.number, person.source, lift.name, person.target))

    # -- time ---------------------------------------------------------------

    def tick(self):
        self.time += 1
        for person in self.arrivals.pop(self.time, ()):
            self.choose(person)
        for lift in self.lifts:
            if lift.action is None or lift.ends == self.time:
                self.act(lift)
            if lift.action is not None:
                lift.busy += 1

    def skip_idle(self, limit=None):
        """Jump over seconds in which nothing at all can happen."""
        if not all(lift.is_idle() for lift in self.lifts):
            return
        coming = min(self.arrivals) - 1 if self.arrivals else limit
        if limit is not None:
            coming = min(coming, limit)
        if coming is not None and coming > self.time:
            self.time = coming

    def run_until(self, time):
        while self.time < time:
            self.skip_idle(time)
            if self.time < time:
                self.tick()

    def anyone_busy(self):
        """True while somebody is to come, rides or waits for a lift."""
        return bool(self.arrivals) or any(l.riders or l.waiting
                                          for l in self.lifts)

    def finish(self):
        while self.anyone_busy():
            self.skip_idle()
            self.tick()

    # -- the behaviour of a lift --------------------------------------------

    def act(self, lift):
        """Let a lift that rests or has ended an action do the next thing."""
        action = lift.action
        if action == MOVING:
            lift.floor += lift.step
            lift.moved += 1
        if action in (OPENING, TRANSFER):
            self.with_open_doors(lift)
        else:
            self.with_closed_doors(lift)

    def start(self, lift, action, duration):
        lift.action = action
        lift.ends = self.time + duration

    def open_doors(self, lift):
        lift.stops += 1
        self.log(lift, "%s opens at %d" % (lift.name, lift.floor))
        self.start(lift, OPENING, OPEN_TIME)

    def move(self, lift, step):
        lift.step = step
        self.start(lift, MOVING, lift.speed)

    def with_open_doors(self, lift):
        leaving = [p for p in lift.riders if p.target == lift.floor]
        if leaving:
            person = min(leaving, key=lambda p: p.number)
            lift.riders.remove(person)
            lift.carried += 1
            person.left = self.time
            self.log(lift, "person %d leaves %s at %d"
                     % (person.number, lift.name, lift.floor))
            self.start(lift, TRANSFER, TRANSFER_TIME)
            return
        if not lift.riders and not lift.has_goal_towards(lift.direction):
            lift.direction = 0
        if len(lift.riders) < lift.room:
            queue = lift.waiting_here(lift.direction)
            if queue:
                person = min(queue, key=Person.queue_key)
                lift.waiting.remove(person)
                lift.riders.append(person)
                person.entered = self.time
                lift.direction = person.wanted
                self.log(lift, "person %d enters %s at %d"
                         % (person.number, lift.name, lift.floor))
                self.start(lift, TRANSFER, TRANSFER_TIME)
                return
        self.log(lift, "%s closes at %d" % (lift.name, lift.floor))
        self.start(lift, CLOSING, CLOSE_TIME)

    def with_closed_doors(self, lift):
        if lift.direction and self.continue_direction(lift):
            return
        self.without_direction(lift)

    def continue_direction(self, lift):
        """The rules for a lift with a direction; False if it loses it."""
        direction = lift.direction
        if (any(p.target == lift.floor for p in lift.riders)
                or (len(lift.riders) < lift.room
                    and lift.waiting_here(direction))):
            self.open_doors(lift)
        elif lift.has_goal_towards(direction):
            self.move(lift, direction)
        elif lift.waiting_here():
            lift.direction = -direction
            self.open_doors(lift)
        elif lift.has_goal_towards(-direction):
            lift.direction = -direction
            self.move(lift, -direction)
        else:
            lift.direction = 0
            return False
        return True

    def without_direction(self, lift):
        here = lift.waiting_here()
        if here:
            lift.direction = min(here, key=Person.queue_key).wanted
            self.open_doors(lift)
        elif lift.waiting:
            floor = min((p.source for p in lift.waiting),
                        key=lambda f: (abs(f - lift.floor), f))
            lift.direction = sign(floor - lift.floor)
            self.move(lift, lift.direction)
        elif lift.home is not None and lift.home != lift.floor:
            self.move(lift, sign(lift.home - lift.floor))
        elif lift.action is not None:
            lift.action = None
            self.log(lift, "%s rests at %d" % (lift.name, lift.floor))

    # -- looking ahead ------------------------------------------------------

    def clone(self):
        """A silent copy for trying out what will happen."""
        log_lines, self.log_lines = self.log_lines, None
        try:
            return pickle.loads(pickle.dumps(self, pickle.HIGHEST_PROTOCOL))
        finally:
            self.log_lines = log_lines

    def predict(self, number):
        """The person after running on until done or nothing can change."""
        future = self.clone()
        person = future.persons[number - 1]
        while person.left is None and future.anyone_busy():
            future.skip_idle()
            future.tick()
        return person

    def best_home(self, name):
        """Return (floor, total wait, number who entered) of the best home."""
        best = None
        lift = self.lift(name)
        for floor in range(lift.low, lift.high + 1):
            future = self.clone()
            future.lift(name).home = floor
            future.finish()
            waits = future.waits()
            if best is None or sum(waits) < best[1]:
                best = floor, sum(waits), len(waits)
        return best

    def waits(self):
        return [p.entered - p.time for p in self.persons
                if p.entered is not None]


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def lift_symbol(lift):
    if lift.action is None:
        left, right = "[", "]"
    elif lift.action == MOVING:
        left = right = "^" if lift.step > 0 else "v"
    else:
        left, right = "<", ">"
    return " %s%2d%s" % (left, len(lift.riders), right)


def picture(building):
    lines = ["time %d" % building.time]
    if building.lifts:
        lines.append("  " + "".join("  %s  " % l.name for l in building.lifts))
    queues = {}
    came = [p for p in building.persons
            if p.time <= building.time and p.entered is None]
    for person in sorted(came, key=Person.queue_key):
        queues.setdefault(person.source, []).append(
            " %d>%d" % (person.number, person.target))
    for floor in range(building.floors, 0, -1):
        cells = ["%2d" % floor]
        for lift in building.lifts:
            if not lift.serves(floor):
                cells.append("     ")
            elif lift.floor != floor:
                cells.append("  .  ")
            else:
                cells.append(lift_symbol(lift))
        lines.append("".join(cells + queues.get(floor, [])))
    return [line.rstrip() for line in lines]


def whereabouts(building, person):
    if person.time > building.time:
        return "person %d comes to %d at %d" % (person.number, person.source,
                                                person.time)
    if person.left is not None:
        return "person %d left %s at %d at %d" % (
            person.number, person.lift, person.target, person.left)
    if person.entered is not None:
        return "person %d rides in %s since %d" % (person.number, person.lift,
                                                   person.entered)
    return "person %d waits at %d for %s since %d" % (
        person.number, person.source, person.lift or "nothing", person.time)


def summary(label, timed):
    """`timed` is [(seconds, person number)]."""
    if not timed:
        return "%s: none" % label
    longest, number = min(timed, key=lambda item: (-item[0], item[1]))
    return "%s: average %s, longest %d by person %d" % (
        label, average(sum(t for t, _ in timed), len(timed)), longest, number)


def report(building):
    came = [p for p in building.persons if p.time <= building.time]
    entered = [p for p in came if p.entered is not None]
    done = [p for p in came if p.left is not None]
    lines = [
        "time %d: %d came, %d waiting, %d riding, %d done"
        % (building.time, len(came), len(came) - len(entered),
           len(entered) - len(done), len(done)),
        summary("wait", [(p.entered - p.time, p.number) for p in entered]),
        summary("ride", [(p.left - p.entered, p.number) for p in done]),
    ]
    for lift in building.lifts:
        seconds = building.time - lift.added
        busy = lift.busy * 100 // seconds if seconds else 0
        lines.append("%s: %d carried, %d floors, %d stops, busy %d%%%s"
                     % (lift.name, lift.carried, lift.moved, lift.stops, busy,
                        "" if lift.in_service else ", closed"))
    return lines


def floor_table(building):
    came = [p for p in building.persons if p.time <= building.time]
    lines = []
    for floor in range(building.floors, 0, -1):
        here = [p for p in came if p.source == floor]
        arrived = sum(1 for p in came
                      if p.target == floor and p.left is not None)
        if not here and not arrived:
            continue
        up = sum(1 for p in here if p.wanted > 0)
        waits = [p.entered - p.time for p in here if p.entered is not None]
        wait = average(sum(waits), len(waits)) if waits else "-"
        lines.append("floor %d: %d up, %d down, %d arrived, wait %s"
                     % (floor, up, len(here) - up, arrived, wait))
    return lines or ["nobody came"]


def slowest(building, count):
    done = [p for p in building.persons if p.left is not None]
    done.sort(key=lambda p: (p.time - p.left, p.number))
    return ["person %d: %d seconds from %d to %d, %d of them waiting"
            % (p.number, p.left - p.time, p.source, p.target,
               p.entered - p.time)
            for p in done[:count]] or ["nobody is done"]


def wait_histogram(building, width):
    waits = building.waits()
    if not waits:
        return ["nobody has entered"]
    classes = [0] * (max(waits) // width + 1)
    for wait in waits:
        classes[wait // width] += 1
    most = max(classes)
    lines = []
    for index, count in enumerate(classes):
        stars = "*" * ((count * 40 + most - 1) // most)
        low = index * width
        lines.append(("%d-%d: %d %s"
                      % (low, low + width - 1, count, stars)).rstrip())
    return lines


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

class CommandError(Exception):
    pass


def number_field(low, high):
    def parse(text):
        if re.match(r"[0-9]+\Z", text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def name_field(text):
    return text if re.match(r"[A-Z]\Z", text) else None


def log_field(text):
    return text if text in ("all", "none") else name_field(text)


FLOOR = number_field(1, 40)
TIME = number_field(1, 100000)
PERSON = number_field(1, 99999)

FORMS = {
    "building": (number_field(2, 40),),
    "lift": (name_field, FLOOR, FLOOR, number_field(1, 20), number_field(1, 9)),
    "person": (TIME, FLOOR, FLOOR),
    "stream": (TIME, number_field(0, 1000), number_field(1, 500),
               FLOOR, FLOOR),
    "close": (name_field,),
    "open": (name_field,),
    "home": (name_field, FLOOR),
    "log": (log_field,),
    "run": (TIME,),
    "finish": (),
    "show": (),
    "where": (PERSON,),
    "predict": (PERSON,),
    "besthome": (name_field,),
    "report": (),
    "floors": (),
    "slowest": (number_field(1, 50),),
    "waits": (number_field(1, 1000),),
}


class Session:
    def __init__(self):
        self.output = []
        self.building = None

    def execute(self, words):
        """Execute one command, given as its words."""
        command, fields = words[0], words[1:]
        if command not in FORMS:
            raise CommandError("unknown command %s" % command)
        parsers = FORMS[command]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for text, parser in zip(fields, parsers):
            value = parser(text)
            if value is None:
                raise CommandError("bad field %s" % text)
            values.append(value)
        if command != "building" and self.building is None:
            raise CommandError("no building")
        getattr(self, "cmd_" + command)(*values)

    # -- checks -------------------------------------------------------------

    def need_lift(self, name):
        lift = self.building.lift(name)
        if lift is None:
            raise CommandError("no lift %s" % name)
        return lift

    def need_person(self, number):
        if number > len(self.building.persons):
            raise CommandError("no person %d" % number)
        return self.building.persons[number - 1]

    def need_floors(self, *floors):
        for floor in floors:
            if floor > self.building.floors:
                raise CommandError("no floor %d" % floor)

    def need_journey(self, time, source, target):
        self.need_floors(source, target)
        if source == target:
            raise CommandError("already on floor %d" % source)
        if time <= self.building.time:
            raise CommandError("time %d is over" % time)
        if not any(l.serves(source) and l.serves(target)
                   for l in self.building.lifts):
            raise CommandError("no lift from %d to %d" % (source, target))

    # -- commands -----------------------------------------------------------

    def cmd_building(self, floors):
        self.building = Building(floors)
        self.building.log_lines = self.output

    def cmd_lift(self, name, low, high, room, speed):
        self.need_floors(low, high)
        if low >= high:
            raise CommandError("lift goes nowhere")
        if self.building.lift(name):
            raise CommandError("lift %s is there already" % name)
        if len(self.building.lifts) >= MAX_LIFTS:
            raise CommandError("more than 8 lifts")
        self.building.add_lift(
            Lift(name, low, high, room, speed, self.building.time))

    def cmd_person(self, time, source, target):
        self.need_journey(time, source, target)
        person = self.building.add_person(time, source, target)
        self.output.append("person %d" % person.number)

    def cmd_stream(self, time, gap, count, source, target):
        self.need_journey(time, source, target)
        numbers = [self.building.add_person(time + i * gap, source,
                                            target).number
                   for i in range(count)]
        if count == 1:
            self.output.append("person %d" % numbers[0])
        else:
            self.output.append("persons %d to %d" % (numbers[0], numbers[-1]))

    def cmd_close(self, name):
        lift = self.need_lift(name)
        if not lift.in_service:
            raise CommandError("lift %s is closed" % name)
        self.building.close(lift)

    def cmd_open(self, name):
        lift = self.need_lift(name)
        if lift.in_service:
            raise CommandError("lift %s is not closed" % name)
        self.building.open(lift)

    def cmd_home(self, name, floor):
        self.need_floors(floor)
        lift = self.need_lift(name)
        if not lift.serves(floor):
            raise CommandError("lift %s does not serve floor %d"
                               % (name, floor))
        lift.home = floor

    def cmd_log(self, what):
        if what not in ("all", "none"):
            self.need_lift(what)
        self.building.log_choice = what

    def cmd_run(self, time):
        if time <= self.building.time:
            raise CommandError("time %d is over" % time)
        self.building.run_until(time)

    def cmd_finish(self):
        self.building.finish()
        self.output.append("finished at %d, %d left waiting"
                           % (self.building.time,
                              len(self.building.unassigned)))

    def cmd_show(self):
        self.output.extend(picture(self.building))

    def cmd_where(self, number):
        person = self.need_person(number)
        self.output.append(whereabouts(self.building, person))

    def cmd_predict(self, number):
        if self.need_person(number).left is not None:
            raise CommandError("person %d is done" % number)
        person = self.building.predict(number)
        if person.left is None:
            self.output.append("person %d is left waiting" % number)
        else:
            self.output.append(
                "person %d enters %s at %d and leaves it at %d"
                % (number, person.lift, person.entered, person.left))

    def cmd_besthome(self, name):
        self.need_lift(name)
        if not (self.building.arrivals
                or any(l.waiting for l in self.building.lifts)):
            raise CommandError("nobody to move")
        floor, total, count = self.building.best_home(name)
        self.output.append("best home for %s: %d, wait %s"
                           % (name, floor,
                              average(total, count) if count else "-"))

    def cmd_report(self):
        self.output.extend(report(self.building))

    def cmd_floors(self):
        self.output.extend(floor_table(self.building))

    def cmd_slowest(self, count):
        self.output.extend(slowest(self.building, count))

    def cmd_waits(self, width):
        self.output.extend(wait_histogram(self.building, width))


def run(source):
    """Execute all commands of the input and return the output lines."""
    session = Session()
    for number, line in enumerate(source.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            session.execute(words)
        except CommandError as error:
            session.output.append("line %d: %s" % (number, error))
    return session.output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
