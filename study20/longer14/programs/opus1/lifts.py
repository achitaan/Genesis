"""Simulate the lifts of a building, second by second.

Commands are read from standard input, results are printed as plain text.
The simulation (Person, Lift, Building) knows nothing about the commands;
the Interpreter below translates between the two and writes the reports.

Instead of visiting every second, Building.run_to goes from one second in
which something happens to the next one. Between these seconds nothing can
change, as a resting lift only wakes up for new persons or a new home.
"""

import re
import sys
from bisect import insort
from heapq import heappop, heappush

UP, DOWN = 1, -1
LARGEST_BUILDING = 40
MOST_LIFTS = 8
DOOR_SECONDS = 2
PERSON_SECONDS = 1

# What a lift is doing
RESTING, MOVING, OPENING, CLOSING, DOORS_OPEN = range(5)


class CommandError(Exception):
    """An error that is reported for the line of the command."""


# ---------------------------------------------------------------------------
# Simulation

class Person:
    """Somebody who comes at a time to a floor and wants to go to another.

    entered and left are None as long as this has not happened; lift is the
    lift that the person has chosen, rides in or has left, or None.
    """

    __slots__ = ("number", "come", "start", "goal", "lift", "entered", "left")

    def __init__(self, number, come, start, goal):
        self.number = number
        self.come = come
        self.start = start
        self.goal = goal
        self.lift = None
        self.entered = None
        self.left = None

    def __lt__(self, other):
        """Order by the time of coming, then by number."""
        return (self.come, self.number) < (other.come, other.number)

    @property
    def direction(self):
        return UP if self.goal > self.start else DOWN

    @property
    def wait(self):
        return self.entered - self.come

    @property
    def ride(self):
        return self.left - self.entered

    def copy(self):
        twin = Person(self.number, self.come, self.start, self.goal)
        twin.lift = self.lift
        twin.entered = self.entered
        twin.left = self.left
        return twin


class Lift:
    def __init__(self, name, low, high, room, speed, added):
        self.name = name
        self.low = low
        self.high = high
        self.room = room
        self.speed = speed
        self.added = added  # the time when it was added
        self.closed = False
        self.home = None
        self.floor = low
        self.direction = None
        self.action = RESTING
        self.action_end = None
        self.heading = None  # where it moves while the action is MOVING
        # Persons by floor; floors without persons are not in the dicts
        self.waiting = {}  # by start, each list in the order of coming
        self.riding = {}  # by goal
        self.persons = 0  # number of persons waiting or riding
        self.load = 0  # number of persons riding
        # For the report
        self.carried = 0
        self.floors = 0
        self.stops = 0
        self.busy = 0  # seconds in finished periods without rest
        self.busy_since = None

    def serves(self, person):
        return (self.low <= person.start <= self.high
                and self.low <= person.goal <= self.high)

    def add_waiting(self, person):
        insort(self.waiting.setdefault(person.start, []), person)
        self.persons += 1

    def drop_waiting(self):
        """Forget all persons who wait for this lift, and return them."""
        dropped = [person for group in self.waiting.values() for person in group]
        self.waiting = {}
        self.persons -= len(dropped)
        return dropped

    def goals(self):
        return self.waiting.keys() | self.riding.keys()

    def has_goal(self, direction):
        """Is there a goal beyond this floor in this direction?"""
        return any((goal - self.floor) * direction > 0 for goal in self.goals())

    def next_to_enter(self):
        """The person to enter next at this floor, or None."""
        if self.load == self.room:
            return None
        for person in self.waiting.get(self.floor, ()):
            if self.direction in (None, person.direction):
                return person
        return None

    def cost(self, person):
        """What the choice of this lift costs a person who is about to wait."""
        ahead = (person.start - self.floor) * (self.direction or 0)
        if self.direction is None or (person.direction == self.direction and ahead >= 0):
            way = abs(person.start - self.floor)
        else:
            farthest = max((abs(goal - self.floor) for goal in self.goals()
                            if (goal - self.floor) * self.direction > 0), default=0)
            turn = self.floor + farthest * self.direction
            way = farthest + abs(turn - person.start)
        return self.speed * way + 5 * self.persons

    def next_event(self, now):
        """The next time at which this lift can do something, or None."""
        if self.action != RESTING:
            return self.action_end
        if self.persons or self.home not in (None, self.floor):
            return now + 1
        return None

    def busy_seconds(self, now):
        if self.busy_since is None:
            return self.busy
        return self.busy + now - self.busy_since + 1

    def copy(self, persons):
        """A copy for another building with the given persons, by number - 1."""
        twin = Lift.__new__(Lift)
        twin.__dict__.update(self.__dict__)
        for name in ("waiting", "riding"):
            groups = getattr(self, name)
            setattr(twin, name, {floor: [persons[person.number - 1] for person in group]
                                 for floor, group in groups.items()})
        return twin


class Building:
    def __init__(self, floors, log):
        self.floors = floors
        self.log = log  # called with a lift and the text of an event
        self.time = 0
        self.lifts = {}  # by name, in the order in which they were added
        self.persons = []  # in the order of their numbers
        self.coming = []  # heap of the persons who are still to come
        self.stranded = []  # persons who wait without a lift

    def copy(self):
        """An independent copy that logs nothing, for trying out the future."""
        twin = Building(self.floors, lambda lift, text: None)
        twin.time = self.time
        # Nothing happens any more to persons who have left
        twin.persons = [person if person.left is not None else person.copy()
                        for person in self.persons]
        twin.lifts = {name: lift.copy(twin.persons) for name, lift in self.lifts.items()}
        for person in twin.persons:
            if person.lift is not None and person.left is None:
                person.lift = twin.lifts[person.lift.name]
        twin.coming = [twin.persons[person.number - 1] for person in self.coming]
        twin.stranded = [twin.persons[person.number - 1] for person in self.stranded]
        return twin

    # Changes from outside

    def add_lift(self, name, low, high, room, speed):
        self.lifts[name] = Lift(name, low, high, room, speed, self.time)
        self.choose_anew()

    def add_person(self, come, start, goal):
        person = Person(len(self.persons) + 1, come, start, goal)
        self.persons.append(person)
        heappush(self.coming, person)

    def close_lift(self, lift):
        lift.closed = True
        self.choose_anew(lift.drop_waiting())

    def open_lift(self, lift):
        lift.closed = False
        self.choose_anew()

    # Choosing a lift

    def choose_anew(self, others=()):
        """All persons without a lift, and the others, choose in the order of
        their numbers."""
        persons = sorted([*self.stranded, *others], key=lambda person: person.number)
        self.stranded = []
        for person in persons:
            self.choose(person)

    def choose(self, person):
        lifts = [lift for lift in self.lifts.values() if not lift.closed and lift.serves(person)]
        if not lifts:
            person.lift = None
            self.stranded.append(person)
            return
        lift = min(lifts, key=lambda lift: lift.cost(person))
        person.lift = lift
        lift.add_waiting(person)
        self.log(lift, f"person {person.number} at {person.start} takes {lift.name} to {person.goal}")

    # The passing of time

    def next_event(self):
        """The next time at which something can happen, or None."""
        times = [lift.next_event(self.time) for lift in self.lifts.values()]
        if self.coming:
            times.append(self.coming[0].come)
        return min((time for time in times if time is not None), default=None)

    def run_to(self, end):
        while (time := self.next_event()) is not None and time <= end:
            self.do_second(time)
        self.time = end

    def finish(self):
        while self.coming or any(lift.persons for lift in self.lifts.values()):
            self.do_second(self.next_event())

    def do_second(self, time):
        self.time = time
        while self.coming and self.coming[0].come == time:
            self.choose(heappop(self.coming))
        for lift in self.lifts.values():
            if lift.action == RESTING or lift.action_end == time:
                self.next_action(lift)

    def next_action(self, lift):
        if lift.action == MOVING:
            lift.floor += lift.heading
            lift.floors += 1
        if lift.action in (OPENING, DOORS_OPEN):
            self.act_with_open_doors(lift)
        else:
            self.act_with_closed_doors(lift)

    def act_with_open_doors(self, lift):
        floor = lift.floor
        if floor in lift.riding:
            self.leave(lift)
            return
        if lift.load == 0 and lift.direction is not None and not lift.has_goal(lift.direction):
            lift.direction = None
        person = lift.next_to_enter()
        if person is not None:
            self.enter(lift, person)
        else:
            self.log(lift, f"{lift.name} closes at {floor}")
            self.begin(lift, CLOSING, DOOR_SECONDS)

    def act_with_closed_doors(self, lift):
        floor = lift.floor
        if lift.direction is not None:
            if floor in lift.riding or lift.next_to_enter() is not None:
                self.open_doors(lift)
                return
            if lift.has_goal(lift.direction):
                self.move(lift, lift.direction)
                return
            if floor in lift.waiting:
                lift.direction = -lift.direction
                self.open_doors(lift)
                return
            if lift.has_goal(-lift.direction):
                lift.direction = -lift.direction
                self.move(lift, lift.direction)
                return
            lift.direction = None

        if floor in lift.waiting:
            lift.direction = lift.waiting[floor][0].direction
            self.open_doors(lift)
        elif lift.waiting:
            nearest = min(lift.waiting, key=lambda other: (abs(other - floor), other))
            lift.direction = UP if nearest > floor else DOWN
            self.move(lift, lift.direction)
        elif lift.home not in (None, floor):
            self.move(lift, UP if lift.home > floor else DOWN)
        else:
            self.rest(lift)

    # Actions of a lift

    def begin(self, lift, action, seconds):
        lift.action = action
        lift.action_end = self.time + seconds
        if lift.busy_since is None:
            lift.busy_since = self.time

    def rest(self, lift):
        if lift.action == RESTING:
            return
        self.log(lift, f"{lift.name} rests at {lift.floor}")
        lift.action = RESTING
        lift.action_end = None
        lift.busy += self.time - lift.busy_since
        lift.busy_since = None

    def move(self, lift, heading):
        lift.heading = heading
        self.begin(lift, MOVING, lift.speed)

    def open_doors(self, lift):
        lift.stops += 1
        self.log(lift, f"{lift.name} opens at {lift.floor}")
        self.begin(lift, OPENING, DOOR_SECONDS)

    def enter(self, lift, person):
        group = lift.waiting[lift.floor]
        group.remove(person)
        if not group:
            del lift.waiting[lift.floor]
        lift.riding.setdefault(person.goal, []).append(person)
        lift.load += 1
        lift.direction = person.direction
        person.entered = self.time
        self.log(lift, f"person {person.number} enters {lift.name} at {lift.floor}")
        self.begin(lift, DOORS_OPEN, PERSON_SECONDS)

    def leave(self, lift):
        group = lift.riding[lift.floor]
        person = min(group, key=lambda rider: rider.number)
        group.remove(person)
        if not group:
            del lift.riding[lift.floor]
        lift.load -= 1
        lift.persons -= 1
        lift.carried += 1
        person.left = self.time
        self.log(lift, f"person {person.number} leaves {lift.name} at {lift.floor}")
        self.begin(lift, DOORS_OPEN, PERSON_SECONDS)


# ---------------------------------------------------------------------------
# Reports

def average(values):
    """The average with one digit, rounded half up, or - without values."""
    if not values:
        return "-"
    tenths = (20 * sum(values) + len(values)) // (2 * len(values))
    return f"{tenths // 10}.{tenths % 10}"


def picture_lines(building):
    """The lines of the command show."""
    lifts = building.lifts.values()
    lines = [f"time {building.time}"]
    if lifts:
        lines.append("  " + "".join(f"  {lift.name}  " for lift in lifts))
    waiting = {}
    for person in sorted(building.persons):
        if person.come <= building.time and person.entered is None:
            waiting.setdefault(person.start, []).append(f" {person.number}>{person.goal}")
    for floor in range(building.floors, 0, -1):
        lines.append(f"{floor:2}" + "".join(lift_sign(lift, floor) for lift in lifts)
                     + "".join(waiting.get(floor, [])))
    return [line.rstrip() for line in lines]


def lift_sign(lift, floor):
    if not lift.low <= floor <= lift.high:
        return "     "
    if floor != lift.floor:
        return "  .  "
    if lift.action == RESTING:
        left, right = "[]"
    elif lift.action == MOVING:
        left = right = "^" if lift.heading == UP else "v"
    else:
        left, right = "<>"
    return f" {left}{lift.load:2}{right}"


def longest_text(name, times):
    """A line of the report about pairs (time, person number)."""
    if not times:
        return f"{name}: none"
    longest, number = max(times, key=lambda pair: (pair[0], -pair[1]))
    return (f"{name}: average {average([time for time, _ in times])}, "
            f"longest {longest} by person {number}")


def report_lines(building):
    """The lines of the command report."""
    now = building.time
    came = [person for person in building.persons if person.come <= now]
    entered = [person for person in came if person.entered is not None]
    done = [person for person in entered if person.left is not None]
    lines = [
        f"time {now}: {len(came)} came, {len(came) - len(entered)} waiting, "
        f"{len(entered) - len(done)} riding, {len(done)} done",
        longest_text("wait", [(person.wait, person.number) for person in entered]),
        longest_text("ride", [(person.ride, person.number) for person in done]),
    ]
    for lift in building.lifts.values():
        seconds = now - lift.added
        share = lift.busy_seconds(now) * 100 // seconds if seconds else 0
        lines.append(f"{lift.name}: {lift.carried} carried, {lift.floors} floors, "
                     f"{lift.stops} stops, busy {share}%" + (", closed" if lift.closed else ""))
    return lines


def floor_lines(building):
    """The lines of the command floors."""
    came = [[] for _ in range(building.floors + 1)]
    arrived = [0] * (building.floors + 1)
    for person in building.persons:
        if person.come <= building.time:
            came[person.start].append(person)
        if person.left is not None:
            arrived[person.goal] += 1
    lines = []
    for floor in range(building.floors, 0, -1):
        if came[floor] or arrived[floor]:
            up = sum(person.direction == UP for person in came[floor])
            waits = [person.wait for person in came[floor] if person.entered is not None]
            lines.append(f"floor {floor}: {up} up, {len(came[floor]) - up} down, "
                         f"{arrived[floor]} arrived, wait {average(waits)}")
    return lines or ["nobody came"]


def slowest_lines(building, count):
    """The lines of the command slowest."""
    done = [person for person in building.persons if person.left is not None]
    done.sort(key=lambda person: (person.come - person.left, person.number))
    return [f"person {person.number}: {person.left - person.come} seconds from {person.start} "
            f"to {person.goal}, {person.wait} of them waiting"
            for person in done[:count]] or ["nobody is done"]


def wait_lines(building, width):
    """The lines of the command waits."""
    classes = [person.wait // width for person in building.persons if person.entered is not None]
    if not classes:
        return ["nobody has entered"]
    counts = [0] * (max(classes) + 1)
    for number in classes:
        counts[number] += 1
    most = max(counts)
    lines = []
    for number, count in enumerate(counts):
        stars = "*" * -(-count * 40 // most)
        lines.append(f"{number * width}-{(number + 1) * width - 1}: {count} {stars}".rstrip())
    return lines


# ---------------------------------------------------------------------------
# Fields of commands. A field type takes the text of a field, and returns its
# value or raises ValueError.

def number_field(low, high):
    def convert(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return convert


def name_field(text):
    if not re.fullmatch("[A-Z]", text):
        raise ValueError(text)
    return text


def log_field(text):
    return text if text in ("all", "none") else name_field(text)


floor_field = number_field(1, LARGEST_BUILDING)
time_field = number_field(1, 100000)
person_field = number_field(1, 99999)


def convert_fields(types, fields):
    if len(fields) != len(types):
        raise CommandError("wrong number of fields")
    values = []
    for convert, text in zip(types, fields):
        try:
            values.append(convert(text))
        except ValueError:
            raise CommandError(f"bad field {text}") from None
    return values


# ---------------------------------------------------------------------------
# Commands

class Interpreter:
    def __init__(self):
        self.output = []
        self.building = None
        self.logged = "none"  # all, none or the name of a lift

    def run(self, text):
        for number, line in enumerate(text.split("\n"), 1):
            fields = line.split()
            if not fields or fields[0].startswith("#"):
                continue
            try:
                self.command(*fields)
            except CommandError as error:
                self.output.append(f"line {number}: {error}")
        return self.output

    def command(self, word, *fields):
        if word not in self.COMMANDS:
            raise CommandError(f"unknown command {word}")
        types, action = self.COMMANDS[word]
        values = convert_fields(types, fields)
        if word != "building" and self.building is None:
            raise CommandError("no building")
        action(self, *values)

    def write_event(self, lift, text):
        if self.logged in ("all", lift.name):
            self.output.append(f"{self.building.time}: {text}")

    # Checks

    def check_floors(self, *floors):
        for floor in floors:
            if floor > self.building.floors:
                raise CommandError(f"no floor {floor}")

    def check_time(self, time):
        if time <= self.building.time:
            raise CommandError(f"time {time} is over")

    def find_lift(self, name):
        if name not in self.building.lifts:
            raise CommandError(f"no lift {name}")
        return self.building.lifts[name]

    def find_person(self, number):
        if number > len(self.building.persons):
            raise CommandError(f"no person {number}")
        return self.building.persons[number - 1]

    # Building, lifts and persons

    def new_building(self, floors):
        self.building = Building(floors, self.write_event)
        self.logged = "none"

    def lift(self, name, low, high, room, speed):
        self.check_floors(low, high)
        if low >= high:
            raise CommandError("lift goes nowhere")
        if name in self.building.lifts:
            raise CommandError(f"lift {name} is there already")
        if len(self.building.lifts) == MOST_LIFTS:
            raise CommandError(f"more than {MOST_LIFTS} lifts")
        self.building.add_lift(name, low, high, room, speed)

    def person(self, time, start, goal):
        self.stream(time, 0, 1, start, goal)

    def stream(self, time, gap, count, start, goal):
        building = self.building
        self.check_floors(start, goal)
        if start == goal:
            raise CommandError(f"already on floor {start}")
        self.check_time(time)
        if not any(lift.serves(Person(0, time, start, goal)) for lift in building.lifts.values()):
            raise CommandError(f"no lift from {start} to {goal}")
        first = len(building.persons) + 1
        for number in range(count):
            building.add_person(time + number * gap, start, goal)
        last = len(building.persons)
        self.output.append(f"person {first}" if count == 1 else f"persons {first} to {last}")

    def close(self, name):
        lift = self.find_lift(name)
        if lift.closed:
            raise CommandError(f"lift {name} is closed")
        self.building.close_lift(lift)

    def open(self, name):
        lift = self.find_lift(name)
        if not lift.closed:
            raise CommandError(f"lift {name} is not closed")
        self.building.open_lift(lift)

    def home(self, name, floor):
        self.check_floors(floor)
        lift = self.find_lift(name)
        if not lift.low <= floor <= lift.high:
            raise CommandError(f"lift {name} does not serve floor {floor}")
        lift.home = floor

    # Time

    def log(self, what):
        if what not in ("all", "none"):
            self.find_lift(what)
        self.logged = what

    def run_to(self, time):
        self.check_time(time)
        self.building.run_to(time)

    def finish(self):
        self.building.finish()
        self.output.append(f"finished at {self.building.time}, "
                           f"{len(self.building.stranded)} left waiting")

    # Questions

    def show(self):
        self.output += picture_lines(self.building)

    def where(self, number):
        person = self.find_person(number)
        if person.come > self.building.time:
            state = f"comes to {person.start} at {person.come}"
        elif person.entered is None:
            lift = person.lift.name if person.lift else "nothing"
            state = f"waits at {person.start} for {lift} since {person.come}"
        elif person.left is None:
            state = f"rides in {person.lift.name} since {person.entered}"
        else:
            state = f"left {person.lift.name} at {person.goal} at {person.left}"
        self.output.append(f"person {number} {state}")

    def predict(self, number):
        if self.find_person(number).left is not None:
            raise CommandError(f"person {number} is done")
        future = self.building.copy()
        future.finish()
        person = future.persons[number - 1]
        if person.left is None:
            self.output.append(f"person {number} is left waiting")
        else:
            self.output.append(f"person {number} enters {person.lift.name} at {person.entered} "
                               f"and leaves it at {person.left}")

    def best_home(self, name):
        lift = self.find_lift(name)
        building = self.building
        if not building.coming and not any(other.waiting for other in building.lifts.values()):
            raise CommandError("nobody to move")
        best_floor = best_waits = None
        for floor in range(lift.low, lift.high + 1):
            future = building.copy()
            future.lifts[name].home = floor
            future.finish()
            waits = [person.wait for person in future.persons if person.entered is not None]
            if best_waits is None or sum(waits) < sum(best_waits):
                best_floor, best_waits = floor, waits
        self.output.append(f"best home for {name}: {best_floor}, wait {average(best_waits)}")

    def report(self):
        self.output += report_lines(self.building)

    def floors(self):
        self.output += floor_lines(self.building)

    def slowest(self, count):
        self.output += slowest_lines(self.building, count)

    def waits(self, width):
        self.output += wait_lines(self.building, width)

    # For every command the types of its fields, and what does it
    COMMANDS = {
        "building": ([number_field(2, LARGEST_BUILDING)], new_building),
        "lift": ([name_field, floor_field, floor_field, number_field(1, 20),
                  number_field(1, 9)], lift),
        "person": ([time_field, floor_field, floor_field], person),
        "stream": ([time_field, number_field(0, 1000), number_field(1, 500),
                    floor_field, floor_field], stream),
        "close": ([name_field], close),
        "open": ([name_field], open),
        "home": ([name_field, floor_field], home),
        "log": ([log_field], log),
        "run": ([time_field], run_to),
        "finish": ([], finish),
        "show": ([], show),
        "where": ([person_field], where),
        "predict": ([person_field], predict),
        "besthome": ([name_field], best_home),
        "report": ([], report),
        "floors": ([], floors),
        "slowest": ([number_field(1, 50)], slowest),
        "waits": ([number_field(1, 1000)], waits),
    }


def main():
    for line in Interpreter().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
