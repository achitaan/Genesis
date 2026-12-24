"""Simulate the lifts of a building, second by second.

The file has three parts: persons and lifts, the building in which they act
together, and the commands of the user.
"""

import heapq
import re
import sys
from bisect import insort
from dataclasses import dataclass, field, replace

MAX_LIFTS = 8
DOOR_SECONDS = 2
PERSON_SECONDS = 1
UP, DOWN = 1, -1


class CommandError(Exception):
    """An error on the line of a command."""


# ----------------------------------------------------------- persons and lifts

@dataclass(slots=True, eq=False)
class Person:
    number: int
    time: int                   # of coming
    start: int
    goal: int
    came: bool = False
    lift: str | None = None     # the one waited for or taken
    entered: int | None = None
    left: int | None = None

    @property
    def direction(self):
        return UP if self.goal > self.start else DOWN

    @property
    def order(self):
        return self.time, self.number

    @property
    def waiting(self):
        return self.came and self.entered is None

    @property
    def riding(self):
        return self.entered is not None and self.left is None

    @property
    def wait(self):
        return self.entered - self.time

    @property
    def ride(self):
        return self.left - self.entered


def by_order(person):
    return person.order


def by_number(person):
    return person.number


@dataclass
class Lift:
    name: str
    low: int
    high: int
    room: int
    speed: int
    added: int                  # the time when it was added
    floor: int = 0              # while it moves, the floor just left
    direction: int = 0          # UP, DOWN or 0
    home: int | None = None
    closed: bool = False
    until: int | None = None    # end of the present action, None at rest
    move: int = 0               # UP or DOWN while it moves
    doors_open: bool = False    # at the end of the present action
    riders: list = field(default_factory=list)
    queues: dict = field(default_factory=dict)  # floor -> persons by order
    carried: int = 0
    floors: int = 0
    stops: int = 0
    busy: int = 0               # seconds in which it was not resting

    def __post_init__(self):
        self.floor = self.floor or self.low

    @property
    def resting(self):
        return self.until is None

    def serves(self, *floors):
        return all(self.low <= floor <= self.high for floor in floors)

    def farthest_goal(self, direction):
        """The farthest goal beyond the floor in a direction, or None."""
        goals = [person.goal for person in self.riders]
        goals.extend(self.queues)
        farthest = max(goals, key=lambda floor: floor * direction, default=self.floor)
        return farthest if (farthest - self.floor) * direction > 0 else None

    def cost(self, person):
        distance = (person.start - self.floor) * self.direction
        if self.direction == 0 or (person.direction == self.direction
                                   and distance >= 0):
            way = abs(person.start - self.floor)
        else:
            turn = self.farthest_goal(self.direction) or self.floor
            way = abs(turn - self.floor) + abs(person.start - turn)
        persons = len(self.riders) + sum(map(len, self.queues.values()))
        return self.speed * way + 5 * persons

    def add_waiting(self, person):
        insort(self.queues.setdefault(person.start, []), person, key=by_order)

    def remove_waiting(self, person):
        queue = self.queues[person.start]
        queue.remove(person)
        if not queue:
            del self.queues[person.start]

    def next_to_enter(self):
        """The person who can enter here in the present direction, or None."""
        if len(self.riders) >= self.room:
            return None
        for person in self.queues.get(self.floor, ()):
            if self.direction in (0, person.direction):
                return person
        return None

    def next_to_leave(self):
        here = [person for person in self.riders if person.goal == self.floor]
        return min(here, key=by_number, default=None)

    def copy(self, persons):
        """Copy the lift, with `persons` (by number) in place of its own."""
        return replace(
            self,
            riders=[persons[person.number] for person in self.riders],
            queues={floor: [persons[person.number] for person in queue]
                    for floor, queue in self.queues.items()})


# ----------------------------------------------------------------- the building

class Building:
    """The persons, the lifts and the time.

    `write` is called with every line for the log, `logged` says for which
    lifts: a set of names, or None for all of them.
    """

    def __init__(self, floors, write):
        self.floors = floors
        self.write = write
        self.logged = set()
        self.time = 0
        self.lifts = {}         # by name, in the order in which they were added
        self.persons = {}       # by number
        self.coming = []        # heap of (time, number)
        self.stranded = []      # persons waiting without a lift

    def copy(self):
        """Return an independent copy that writes no log."""
        other = Building(self.floors, None)
        other.time = self.time
        # Persons who have left do not change any more and can be shared.
        other.persons = {
            number: person if person.left is not None else replace(person)
            for number, person in self.persons.items()}
        other.lifts = {name: lift.copy(other.persons)
                       for name, lift in self.lifts.items()}
        other.coming = self.coming.copy()
        other.stranded = [other.persons[person.number] for person in self.stranded]
        return other

    def log(self, lift, text):
        if self.logged is None or lift.name in self.logged:
            self.write(f"{self.time}: {text}")

    # Changes from outside

    def add_lift(self, name, low, high, room, speed):
        self.lifts[name] = Lift(name, low, high, room, speed, self.time)
        self.choose_anew(self.take_stranded())

    def announce(self, time, start, goal):
        number = len(self.persons) + 1
        self.persons[number] = Person(number, time, start, goal)
        heapq.heappush(self.coming, (time, number))
        return number

    def close(self, lift):
        lift.closed = True
        persons = self.take_stranded()
        for queue in lift.queues.values():
            persons += queue
        lift.queues.clear()
        self.choose_anew(persons)

    def open(self, lift):
        lift.closed = False
        self.choose_anew(self.take_stranded())

    # Choosing a lift

    def take_stranded(self):
        persons, self.stranded = self.stranded, []
        return persons

    def choose_anew(self, persons):
        for person in sorted(persons, key=by_number):
            self.choose(person)

    def choose(self, person):
        lifts = [lift for lift in self.lifts.values()
                 if not lift.closed and lift.serves(person.start, person.goal)]
        if not lifts:
            person.lift = None
            self.stranded.append(person)
            return
        lift = min(lifts, key=lambda lift: lift.cost(person))
        person.lift = lift.name
        lift.add_waiting(person)
        self.log(lift, f"person {person.number} at {person.start} "
                       f"takes {lift.name} to {person.goal}")

    # The course of time

    @property
    def active(self):
        """Is anyone still to come, riding, or waiting for a lift?"""
        return bool(self.coming) or any(lift.riders or lift.queues
                                        for lift in self.lifts.values())

    def run_to(self, end):
        # After a command, a resting lift may have something to do at once.
        # Later on, nothing happens between two events.
        following = self.time + 1
        while self.time < end:
            self.advance(min(following, end))
            following = self.next_event() or end

    def finish(self):
        following = self.time + 1
        while self.active:
            self.advance(following)
            following = self.next_event()

    def next_event(self):
        """The time when someone comes or an action ends, or None."""
        times = [lift.until for lift in self.lifts.values() if not lift.resting]
        if self.coming:
            times.append(self.coming[0][0])
        return min(times, default=None)

    def advance(self, time):
        """Go on to a time; before it, nothing may happen."""
        skipped = time - self.time - 1
        self.time = time
        for lift in self.lifts.values():
            if not lift.resting:
                lift.busy += skipped
        while self.coming and self.coming[0][0] == time:
            _, number = heapq.heappop(self.coming)
            person = self.persons[number]
            person.came = True
            self.choose(person)
        for lift in self.lifts.values():
            if lift.resting or lift.until == time:
                self.next_action(lift)
            if not lift.resting:
                lift.busy += 1

    # What a lift does next

    def next_action(self, lift):
        if lift.move:
            lift.floor += lift.move
            lift.floors += 1
            lift.move = 0
        if lift.doors_open:
            self.act_with_open_doors(lift)
        elif not (lift.direction and self.act_in_direction(lift)):
            self.act_without_direction(lift)

    def act_with_open_doors(self, lift):
        person = lift.next_to_leave()
        if person:
            self.leave(lift, person)
            return
        if (lift.direction and not lift.riders
                and lift.farthest_goal(lift.direction) is None):
            lift.direction = 0
        person = lift.next_to_enter()
        if person:
            self.enter(lift, person)
        else:
            self.close_doors(lift)

    def act_in_direction(self, lift):
        """Do the next action; if there is none, give up the direction."""
        if lift.next_to_leave() or lift.next_to_enter():
            self.open_doors(lift)
        elif lift.farthest_goal(lift.direction) is not None:
            self.start_move(lift, lift.direction)
        elif lift.floor in lift.queues:
            lift.direction = -lift.direction
            self.open_doors(lift)
        elif lift.farthest_goal(-lift.direction) is not None:
            lift.direction = -lift.direction
            self.start_move(lift, lift.direction)
        else:
            lift.direction = 0
            return False
        return True

    def act_without_direction(self, lift):
        if lift.floor in lift.queues:
            lift.direction = lift.queues[lift.floor][0].direction
            self.open_doors(lift)
        elif lift.queues:
            nearest = min(lift.queues,
                          key=lambda floor: (abs(floor - lift.floor), floor))
            lift.direction = UP if nearest > lift.floor else DOWN
            self.start_move(lift, lift.direction)
        elif lift.home not in (None, lift.floor):
            self.start_move(lift, UP if lift.home > lift.floor else DOWN)
        elif not lift.resting:
            lift.until = None
            self.log(lift, f"{lift.name} rests at {lift.floor}")

    def open_doors(self, lift):
        lift.doors_open = True
        lift.stops += 1
        lift.until = self.time + DOOR_SECONDS
        self.log(lift, f"{lift.name} opens at {lift.floor}")

    def close_doors(self, lift):
        lift.doors_open = False
        lift.until = self.time + DOOR_SECONDS
        self.log(lift, f"{lift.name} closes at {lift.floor}")

    def start_move(self, lift, move):
        lift.move = move
        lift.until = self.time + lift.speed

    def enter(self, lift, person):
        lift.remove_waiting(person)
        lift.riders.append(person)
        lift.direction = person.direction
        lift.until = self.time + PERSON_SECONDS
        person.entered = self.time
        self.log(lift, f"person {person.number} enters {lift.name} at {lift.floor}")

    def leave(self, lift, person):
        lift.riders.remove(person)
        lift.carried += 1
        lift.until = self.time + PERSON_SECONDS
        person.left = self.time
        self.log(lift, f"person {person.number} leaves {lift.name} at {lift.floor}")


# -------------------------------------------------------------------- reporting

def average(values):
    """The average with one digit, rounded half up, or - without values."""
    if not values:
        return "-"
    tenths = (20 * sum(values) + len(values)) // (2 * len(values))
    return f"{tenths // 10}.{tenths % 10}"


def picture_of(lift, floor):
    """The five characters for a lift at one of the floors."""
    if not lift.serves(floor):
        return " " * 5
    if floor != lift.floor:
        return "  .  "
    if lift.resting:
        left, right = "[]"
    elif lift.move:
        left = right = "^" if lift.move == UP else "v"
    else:
        left, right = "<>"
    return f" {left}{len(lift.riders):2d}{right}"


def times_line(title, persons, seconds):
    """A line of the report with average and longest of some times."""
    if not persons:
        return f"{title}: none"
    longest = max(persons, key=lambda person: (seconds(person), -person.number))
    return (f"{title}: average {average([seconds(p) for p in persons])}, "
            f"longest {seconds(longest)} by person {longest.number}")


# ----------------------------------------------------------- fields of commands

def number(low, high):
    """Return a parser for numbers from low to high."""
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise CommandError(f"bad field {text}")
        return int(text)
    return parse


def lift_name(text):
    if not re.fullmatch(r"[A-Z]", text):
        raise CommandError(f"bad field {text}")
    return text


def log_choice(text):
    return text if text in ("all", "none") else lift_name(text)


floor_number = number(1, 40)
any_time = number(1, 100000)
person_number = number(1, 99999)


# --------------------------------------------------------------------- commands

class Session:
    """Carries out the commands and collects the output."""

    def __init__(self):
        self.output = []
        self.building = None
        # For every command its handler and the forms of its fields.
        self.commands = {
            "building": (self.new_building, [number(2, 40)]),
            "lift": (self.add_lift, [lift_name, floor_number, floor_number,
                                     number(1, 20), number(1, 9)]),
            "person": (self.add_person, [any_time, floor_number, floor_number]),
            "stream": (self.add_stream, [any_time, number(0, 1000), number(1, 500),
                                         floor_number, floor_number]),
            "close": (self.close_lift, [lift_name]),
            "open": (self.open_lift, [lift_name]),
            "home": (self.set_home, [lift_name, floor_number]),
            "log": (self.set_log, [log_choice]),
            "run": (self.run_to, [any_time]),
            "finish": (self.finish, []),
            "show": (self.show, []),
            "where": (self.where, [person_number]),
            "predict": (self.predict, [person_number]),
            "besthome": (self.best_home, [lift_name]),
            "report": (self.report, []),
            "floors": (self.report_floors, []),
            "slowest": (self.slowest, [number(1, 50)]),
            "waits": (self.waits, [number(1, 1000)]),
        }

    def print(self, line):
        self.output.append(line)

    def run(self, text):
        for line_number, line in enumerate(text.split("\n"), 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.command(*words)
            except CommandError as error:
                self.print(f"line {line_number}: {error}")

    def command(self, word, *fields):
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        handler, parsers = self.commands[word]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = [parse(text) for parse, text in zip(parsers, fields)]
        if self.building is None and word != "building":
            raise CommandError("no building")
        handler(*values)

    # Common checks

    def check_floors(self, *floors):
        for floor in floors:
            if floor > self.building.floors:
                raise CommandError(f"no floor {floor}")

    def find_lift(self, name):
        if name not in self.building.lifts:
            raise CommandError(f"no lift {name}")
        return self.building.lifts[name]

    def find_person(self, person):
        if person not in self.building.persons:
            raise CommandError(f"no person {person}")
        return self.building.persons[person]

    def check_journey(self, time, start, goal):
        self.check_floors(start, goal)
        if start == goal:
            raise CommandError(f"already on floor {goal}")
        self.check_time(time)
        if not any(lift.serves(start, goal)
                   for lift in self.building.lifts.values()):
            raise CommandError(f"no lift from {start} to {goal}")

    def check_time(self, time):
        if time <= self.building.time:
            raise CommandError(f"time {time} is over")

    # Building, lifts and persons

    def new_building(self, floors):
        self.building = Building(floors, self.print)

    def add_lift(self, name, low, high, room, speed):
        self.check_floors(low, high)
        if low >= high:
            raise CommandError("lift goes nowhere")
        if name in self.building.lifts:
            raise CommandError(f"lift {name} is there already")
        if len(self.building.lifts) >= MAX_LIFTS:
            raise CommandError(f"more than {MAX_LIFTS} lifts")
        self.building.add_lift(name, low, high, room, speed)

    def add_person(self, time, start, goal):
        self.check_journey(time, start, goal)
        self.print(f"person {self.building.announce(time, start, goal)}")

    def add_stream(self, time, gap, count, start, goal):
        self.check_journey(time, start, goal)
        numbers = [self.building.announce(time + k * gap, start, goal)
                   for k in range(count)]
        if count == 1:
            self.print(f"person {numbers[0]}")
        else:
            self.print(f"persons {numbers[0]} to {numbers[-1]}")

    def close_lift(self, name):
        lift = self.find_lift(name)
        if lift.closed:
            raise CommandError(f"lift {name} is closed")
        self.building.close(lift)

    def open_lift(self, name):
        lift = self.find_lift(name)
        if not lift.closed:
            raise CommandError(f"lift {name} is not closed")
        self.building.open(lift)

    def set_home(self, name, floor):
        self.check_floors(floor)
        lift = self.find_lift(name)
        if not lift.serves(floor):
            raise CommandError(f"lift {name} does not serve floor {floor}")
        lift.home = floor

    def set_log(self, choice):
        if choice == "all":
            self.building.logged = None
        elif choice == "none":
            self.building.logged = set()
        else:
            self.building.logged = {self.find_lift(choice).name}

    # The course of time

    def run_to(self, time):
        self.check_time(time)
        self.building.run_to(time)

    def finish(self):
        self.building.finish()
        self.print(f"finished at {self.building.time}, "
                   f"{len(self.building.stranded)} left waiting")

    def predict(self, person_number):
        if self.find_person(person_number).left is not None:
            raise CommandError(f"person {person_number} is done")
        future = self.building.copy()
        future.finish()
        person = future.persons[person_number]
        if person.left is None:
            self.print(f"person {person.number} is left waiting")
        else:
            self.print(f"person {person.number} enters {person.lift} at "
                       f"{person.entered} and leaves it at {person.left}")

    def best_home(self, name):
        lift = self.find_lift(name)
        building = self.building
        if not building.coming and not any(other.queues for other
                                           in building.lifts.values()):
            raise CommandError("nobody to move")
        best_home, best_waits = None, None
        for floor in range(lift.low, lift.high + 1):
            future = building.copy()
            future.lifts[name].home = floor
            future.finish()
            waits = [person.wait for person in future.persons.values()
                     if person.entered is not None]
            if best_home is None or sum(waits) < sum(best_waits):
                best_home, best_waits = floor, waits
        self.print(f"best home for {name}: {best_home}, wait {average(best_waits)}")

    # Looking at the building

    def persons_where(self, condition):
        return [person for person in self.building.persons.values()
                if condition(person)]

    def entered_persons(self):
        return self.persons_where(lambda person: person.entered is not None)

    def done_persons(self):
        return self.persons_where(lambda person: person.left is not None)

    def show(self):
        building = self.building
        lifts = building.lifts.values()
        self.print(f"time {building.time}")
        if lifts:
            names = "".join(f"  {lift.name}  " for lift in lifts)
            self.print(f"  {names}".rstrip())
        waiting = {floor: [] for floor in range(building.floors, 0, -1)}
        for person in sorted(self.persons_where(lambda p: p.waiting), key=by_order):
            waiting[person.start].append(f" {person.number}>{person.goal}")
        for floor, persons in waiting.items():
            columns = "".join(picture_of(lift, floor) for lift in lifts)
            self.print(f"{floor:2d}{columns}{''.join(persons)}".rstrip())

    def where(self, person_number):
        person = self.find_person(person_number)
        if not person.came:
            state = f"comes to {person.start} at {person.time}"
        elif person.waiting:
            state = (f"waits at {person.start} for {person.lift or 'nothing'} "
                     f"since {person.time}")
        elif person.riding:
            state = f"rides in {person.lift} since {person.entered}"
        else:
            state = f"left {person.lift} at {person.goal} at {person.left}"
        self.print(f"person {person.number} {state}")

    def report(self):
        building = self.building
        came = self.persons_where(lambda person: person.came)
        entered = self.entered_persons()
        done = self.done_persons()
        self.print(f"time {building.time}: {len(came)} came, "
                   f"{len(came) - len(entered)} waiting, "
                   f"{len(entered) - len(done)} riding, {len(done)} done")
        self.print(times_line("wait", entered, lambda person: person.wait))
        self.print(times_line("ride", done, lambda person: person.ride))
        for lift in building.lifts.values():
            seconds = building.time - lift.added
            busy = lift.busy * 100 // seconds if seconds else 0
            closed = ", closed" if lift.closed else ""
            self.print(f"{lift.name}: {lift.carried} carried, {lift.floors} floors, "
                       f"{lift.stops} stops, busy {busy}%{closed}")

    def report_floors(self):
        came = self.persons_where(lambda person: person.came)
        if not came:
            self.print("nobody came")
        for floor in range(self.building.floors, 0, -1):
            here = [person for person in came if person.start == floor]
            up = sum(person.direction == UP for person in here)
            arrived = sum(person.goal == floor and person.left is not None
                          for person in came)
            waits = [person.wait for person in here if person.entered is not None]
            if here or arrived:
                self.print(f"floor {floor}: {up} up, {len(here) - up} down, "
                           f"{arrived} arrived, wait {average(waits)}")

    def slowest(self, count):
        done = self.done_persons()
        if not done:
            self.print("nobody is done")
        done.sort(key=lambda person: (person.time - person.left, person.number))
        for person in done[:count]:
            self.print(f"person {person.number}: {person.left - person.time} seconds "
                       f"from {person.start} to {person.goal}, "
                       f"{person.wait} of them waiting")

    def waits(self, width):
        classes = [person.wait // width for person in self.entered_persons()]
        if not classes:
            self.print("nobody has entered")
            return
        counts = [0] * (max(classes) + 1)
        for index in classes:
            counts[index] += 1
        most = max(counts)
        for index, count in enumerate(counts):
            stars = "*" * ((count * 40 + most - 1) // most)
            low = index * width
            self.print(f"{low}-{low + width - 1}: {count} {stars}".rstrip())


def main():
    session = Session()
    session.run(sys.stdin.read())
    for line in session.output:
        print(line)


if __name__ == "__main__":
    main()
