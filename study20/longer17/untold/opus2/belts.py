#!/usr/bin/env python3
"""Simulate a factory floor on which items move from place to place.

Reads commands from standard input and prints the answers.  The program has these parts:

  * places:       one class for each kind of place (Belt, Source, Machine, ...)
  * Floor:        the cells, the items and the simulation of ticks
  * routes:       find_ways and find_circles, which follow the directions of the places
  * Interpreter:  checks the command lines, carries them out and formats the output
"""

import heapq
import re
import sys
from collections import Counter, deque

NORTH, EAST, SOUTH, WEST = "north", "east", "south", "west"
STEPS = {NORTH: (0, -1), EAST: (1, 0), SOUTH: (0, 1), WEST: (-1, 0)}
ARROWS = {NORTH: "^", EAST: ">", SOUTH: "v", WEST: "<"}


class CommandError(Exception):
    """A mistake in the current command; its text is the message to print."""


# ---------------------------------------------------------------- items


class Item:
    """An item, its history and where it is now."""

    AT_PLACE, IN_BIN, USED, LOST = range(4)

    def __init__(self, number, kind, cell, time, pieces=()):
        self.number = number
        self.kind = kind
        self.made_at = cell
        self.made_time = time
        self.pieces = pieces
        self.moves = 0
        self.state = Item.AT_PLACE
        self.cell = cell
        self.arrived = time  # the tick in which it was made or came to its place
        self.lost_time = None
        self.used_in = None  # the item that was made of this one

    def __str__(self):
        return f"{self.number} ({self.kind})"

    def move_to(self, cell, time):
        self.moves += 1
        self.cell = cell
        self.arrived = time

    def where(self):
        x, y = self.cell
        if self.state == Item.IN_BIN:
            return f"in bin {x},{y} since {self.arrived}"
        if self.state == Item.USED:
            return f"used in item {self.used_in.number}"
        if self.state == Item.LOST:
            return f"lost at {x},{y} at {self.lost_time}"
        return f"at {x},{y}"


def content(item):
    return "empty" if item is None else f"item {item}"


def item_list(items):
    return ", ".join(map(str, items))


# ---------------------------------------------------------------- places


class Place:
    """What all places have in common."""

    name = None  # the word used in commands and messages
    can_turn = False
    on_circles = False  # whether a circle can lead through this place

    def __init__(self, cell):
        self.cell = cell
        self.halted_until = 0
        self.neighbours = {}  # direction -> place or None, set by the floor before a tick

    def ready_item(self):
        """The item that the place could give now, or None."""
        raise NotImplementedError

    def directions(self, item):
        """The directions in which the item can be given, the preferred one first."""
        raise NotImplementedError

    def release(self, direction):
        """Give away the ready item in this direction."""
        raise NotImplementedError

    def takes(self, kind):
        """Whether there is room for an item of this kind now."""
        raise NotImplementedError

    def receive(self, item):
        raise NotImplementedError

    def items(self):
        """The items that are lost when the place is removed."""
        raise NotImplementedError

    def symbol(self):
        raise NotImplementedError

    def describe(self):
        raise NotImplementedError

    def routes(self, kind=None):
        """All directions an item of this kind, or of any kind, can leave in at some time."""
        raise NotImplementedError

    def is_end_for(self, kind):
        """Whether the way of an item of this kind ends here."""
        return False


class OneItemPlace(Place):
    """A place that holds at most one item, which it passes on."""

    on_circles = True

    def __init__(self, cell):
        super().__init__(cell)
        self.item = None

    def ready_item(self):
        return self.item

    def release(self, direction):
        self.item = None

    def takes(self, kind):
        return self.item is None

    def receive(self, item):
        self.item = item

    def items(self):
        return [] if self.item is None else [self.item]

    def symbol(self):
        return self.empty_symbol() if self.item is None else self.item.kind

    def empty_symbol(self):
        raise NotImplementedError


class Belt(OneItemPlace):
    name = "belt"
    can_turn = True

    def __init__(self, cell, direction):
        super().__init__(cell)
        self.direction = direction

    def directions(self, item):
        return (self.direction,)

    def routes(self, kind=None):
        return (self.direction,)

    def empty_symbol(self):
        return ARROWS[self.direction]

    def describe(self):
        return f"belt {self.direction}, {content(self.item)}"


class Gate(Belt):
    name = "gate"

    def __init__(self, cell, direction):
        super().__init__(cell, direction)
        self.is_open = True

    def ready_item(self):
        return self.item if self.is_open else None

    def empty_symbol(self):
        return "|" if self.is_open else "="

    def state(self):
        return "open" if self.is_open else "closed"

    def describe(self):
        return f"gate {self.direction}, {self.state()}, {content(self.item)}"


class Switch(OneItemPlace):
    name = "switch"

    def __init__(self, cell, first, second):
        super().__init__(cell)
        self.first = first
        self.second = second
        self.next = first

    def other(self, direction):
        return self.second if direction == self.first else self.first

    def directions(self, item):
        return (self.next, self.other(self.next))

    def release(self, direction):
        super().release(direction)
        self.next = self.other(direction)

    def routes(self, kind=None):
        return (self.first, self.second)

    def empty_symbol(self):
        return "%"

    def describe(self):
        return f"switch {self.first} {self.second}, next {self.next}, {content(self.item)}"


class Sorter(OneItemPlace):
    name = "sorter"

    def __init__(self, cell, kind, matching, others):
        super().__init__(cell)
        self.kind = kind
        self.matching = matching
        self.others = others

    def directions(self, item):
        return self.routes(item.kind)

    def routes(self, kind=None):
        if kind is None:
            return (self.matching, self.others)
        return (self.matching if kind == self.kind else self.others,)

    def empty_symbol(self):
        return "?"

    def describe(self):
        return f"sorter {self.kind} {self.matching} {self.others}, {content(self.item)}"


class Source(Belt):
    """Holds its last item like a belt, but takes none."""

    name = "source"
    on_circles = False

    def __init__(self, cell, direction, kind, every, count):
        super().__init__(cell, direction)
        self.kind = kind
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0

    def takes(self, kind):
        return False

    def symbol(self):
        return "*"

    def describe(self):
        return (
            f"source {self.direction}, {self.kind} every {self.every},"
            f" {self.made} of {self.count} made, {content(self.item)}"
        )


class Store(Place):
    name = "store"
    can_turn = True
    on_circles = True

    def __init__(self, cell, direction, size):
        super().__init__(cell)
        self.direction = direction
        self.size = size
        self.queue = deque()

    def ready_item(self):
        return self.queue[0] if self.queue else None

    def directions(self, item):
        return (self.direction,)

    def release(self, direction):
        self.queue.popleft()

    def takes(self, kind):
        return len(self.queue) < self.size

    def receive(self, item):
        self.queue.append(item)

    def items(self):
        return list(self.queue)

    def symbol(self):
        return "#"

    def routes(self, kind=None):
        return (self.direction,)

    def describe(self):
        text = f"store {self.direction}, {len(self.queue)} of {self.size}"
        return f"{text}: {item_list(self.queue)}" if self.queue else text


class Recipe:
    def __init__(self, name, ticks, product, pieces):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.needed = Counter(pieces)
        self.piece_count = len(pieces)


class Machine(Place):
    name = "machine"
    can_turn = True

    def __init__(self, cell, direction, recipe):
        super().__init__(cell)
        self.direction = direction
        self.recipe = recipe
        self.pieces = []  # for the next item
        self.in_work = []  # pieces of the item it is working on
        self.ticks_left = 0
        self.finished = None
        self.made = 0
        self.busy_ticks = 0

    @property
    def working(self):
        return self.ticks_left > 0

    def can_start(self):
        return (
            not self.working
            and self.finished is None
            and len(self.pieces) == self.recipe.piece_count
        )

    def start(self):
        self.in_work, self.pieces = self.pieces, []
        self.ticks_left = self.recipe.ticks

    def ready_item(self):
        return self.finished

    def directions(self, item):
        return (self.direction,)

    def release(self, direction):
        self.finished = None

    def takes(self, kind):
        present = sum(piece.kind == kind for piece in self.pieces)
        return present < self.recipe.needed[kind]

    def receive(self, item):
        self.pieces.append(item)

    def items(self):
        finished = [] if self.finished is None else [self.finished]
        return self.pieces + self.in_work + finished

    def symbol(self):
        return "&"

    def routes(self, kind=None):
        return (self.direction,)

    def is_end_for(self, kind):
        return kind in self.recipe.needed

    def describe(self):
        state = f"working, {self.ticks_left} left" if self.working else "idle"
        text = f"machine {self.direction}, {self.recipe.name}, {state}"
        if self.pieces:
            text += f", pieces: {item_list(self.pieces)}"
        if self.finished is not None:
            text += f", finished: {self.finished}"
        return text


class Bin(Place):
    name = "bin"

    def __init__(self, cell, kinds):
        super().__init__(cell)
        self.kinds = frozenset(kinds)
        self.counts = Counter()
        self.total_time = 0  # sum of the times from being made to coming here

    def ready_item(self):
        return None

    def directions(self, item):
        return ()

    def takes(self, kind):
        return not self.kinds or kind in self.kinds

    def receive(self, item):
        self.counts[item.kind] += 1
        self.total_time += item.arrived - item.made_time

    def items(self):
        return []  # those in a bin are not lost

    def item_count(self):
        return sum(self.counts.values())

    def symbol(self):
        return "o"

    def routes(self, kind=None):
        return ()

    def is_end_for(self, kind):
        return self.takes(kind)

    def describe(self):
        kinds = " ".join(sorted(self.kinds)) or "all kinds"
        text = f"bin for {kinds}, {self.item_count()} items"
        if self.counts:
            text += ": " + ", ".join(f"{kind} {n}" for kind, n in sorted(self.counts.items()))
        return text


# ---------------------------------------------------------------- floor


class Floor:
    """The cells with their places, all items, and the simulation."""

    def __init__(self, width, height, log):
        self.width = width
        self.height = height
        self.log = log  # called with the text of every event
        self.time = 0
        self.places = {}  # (x, y) -> Place
        self.items = []  # item number I is at index I - 1
        self.in_bins = Counter()  # kind -> items that have gone into bins
        self._order = None  # places in reading order, None after a change
        self._halt_ends = set()
        self._settled = False  # True while no item can move until something changes

    # Building and changing

    def contains(self, cell):
        x, y = cell
        return 1 <= x <= self.width and 1 <= y <= self.height

    def add(self, place):
        self.places[place.cell] = place
        self.changed()

    def remove(self, cell):
        for item in self.places.pop(cell).items():
            item.state = Item.LOST
            item.lost_time = self.time
        self.changed()

    def halt(self, place, ticks):
        place.halted_until = self.time + ticks
        self._halt_ends.add(place.halted_until)
        self.changed()

    def changed(self):
        """Must be called after every change of a place from outside."""
        self._order = None
        self._settled = False

    def places_in_order(self):
        return [self.places[cell] for cell in sorted(self.places, key=reading_order)]

    def neighbour(self, place, direction):
        """The place next to this one, or None."""
        x, y = place.cell
        dx, dy = STEPS[direction]
        return self.places.get((x + dx, y + dy))

    # Simulation

    def tick(self):
        if self._order is None:
            self._order = self.places_in_order()
            for place in self._order:
                place.neighbours = {way: self.neighbour(place, way) for way in STEPS}
            self._sources = [place for place in self._order if isinstance(place, Source)]
            self._machines = [place for place in self._order if isinstance(place, Machine)]
        if self.time in self._halt_ends:
            self._halt_ends.remove(self.time)
            self._settled = False
        for source in self._sources:
            self._run_source(source)
        for machine in self._machines:
            self._run_machine(machine)
        if not self._settled:
            self._settled = not self._move_items()
        self.time += 1

    def _make_item(self, kind, cell, pieces=()):
        item = Item(len(self.items) + 1, kind, cell, self.time, pieces)
        self.items.append(item)
        self._settled = False
        return item

    def _run_source(self, source):
        if (
            self.time % source.every != 0
            or source.made == source.count
            or source.halted_until > self.time
        ):
            return
        if source.item is not None:
            source.blocked += 1
            return
        source.item = self._make_item(source.kind, source.cell)
        source.made += 1
        self._report("item {} made at {},{}", source.item, *source.cell)

    def _run_machine(self, machine):
        if machine.halted_until > self.time:
            return
        if machine.working:
            machine.ticks_left -= 1
            machine.busy_ticks += 1
            if not machine.working:
                self._finish_item(machine)
        elif machine.can_start():
            machine.start()
            self._settled = False
            self._report("machine {},{} starts", *machine.cell)

    def _finish_item(self, machine):
        pieces, machine.in_work = machine.in_work, []
        item = self._make_item(machine.recipe.product, machine.cell, pieces)
        for piece in pieces:
            piece.state = Item.USED
            piece.used_in = item
        machine.finished = item
        machine.made += 1
        numbers = ", ".join(str(piece.number) for piece in pieces)
        self._report("item {} made of {} at {},{}", item, numbers, *machine.cell)

    def _move_items(self):
        """Do the rounds of the third step of a tick; return whether an item moved.

        The only places that can give in this tick are those with an item at its start, each
        of them once.  A place that failed to give can succeed only after one of its
        neighbours has given an item away, so it is tried again only then: in the same round
        if its turn is still to come, otherwise in the next one.
        """
        order = self._order
        waiting = {}  # place that did not take an item -> positions of those that tried
        retries = []  # heap of (round, position in reading order)
        queued = set()  # the positions in retries
        given = set()  # the positions that have given an item

        def attempt(current_round, position):
            giver = order[position]
            if not self._give(giver, position, waiting):
                return
            given.add(position)
            for waiter in waiting.pop(giver, ()):
                if waiter not in given and waiter not in queued:
                    queued.add(waiter)
                    next_round = current_round if waiter > position else current_round + 1
                    heapq.heappush(retries, (next_round, waiter))

        candidates = [
            position
            for position, place in enumerate(order)
            if place.ready_item() is not None and place.halted_until <= self.time
        ]
        for position in candidates:
            attempt(1, position)
        while retries:
            current_round, position = heapq.heappop(retries)
            queued.discard(position)
            attempt(current_round, position)
        return bool(given)

    def _give(self, giver, position, waiting):
        """Move the ready item of the giver on if possible, else note whom it waits for."""
        item = giver.ready_item()
        for direction in giver.directions(item):
            taker = giver.neighbours[direction]
            if taker is None or taker.halted_until > self.time:
                continue
            if taker.takes(item.kind):
                giver.release(direction)
                item.move_to(taker.cell, self.time)
                taker.receive(item)
                if isinstance(taker, Bin):
                    item.state = Item.IN_BIN
                    self.in_bins[item.kind] += 1
                    self._report("item {} into bin {},{}", item, *taker.cell)
                return True
            waiting.setdefault(taker, []).append(position)
        return False

    def _report(self, form, *values):
        self.log(self.time, form, values)


def reading_order(cell):
    x, y = cell
    return y, x


# ---------------------------------------------------------------- routes


def find_ways(floor, start, kind):
    """All ends that an item of this kind can reach from the place, as (moves, place)."""
    ends = {}
    distances = {start: 0}
    queue = deque([start])
    while queue:
        place = queue.popleft()
        moves = distances[place] + 1
        for direction in place.routes(kind):
            target = floor.neighbour(place, direction)
            if target is None:
                continue
            if target.is_end_for(kind):
                ends.setdefault(target, moves)
            elif target.on_circles and target not in distances:
                distances[target] = moves
                queue.append(target)
    return sorted(
        ((moves, place) for place, moves in ends.items()),
        key=lambda end: (end[0], reading_order(end[1].cell)),
    )


def find_circles(floor):
    """The circles as lists of cells in reading order, sorted by their first cells.

    These are the strongly connected parts with more than one place (Kosaraju's method).
    """
    graph = {}
    for place in floor.places_in_order():
        if place.on_circles:
            targets = [floor.neighbour(place, direction) for direction in place.routes()]
            graph[place] = [target for target in targets if target and target.on_circles]
    backwards = {place: [] for place in graph}
    for place, targets in graph.items():
        for target in targets:
            backwards[target].append(place)

    circles = []
    assigned = set()
    for root in reversed(finishing_order(graph)):
        if root in assigned:
            continue
        assigned.add(root)
        members = [root]
        for place in members:  # grows while it is gone through
            for previous in backwards[place]:
                if previous not in assigned:
                    assigned.add(previous)
                    members.append(previous)
        if len(members) > 1:
            circles.append(sorted((place.cell for place in members), key=reading_order))
    return sorted(circles, key=lambda circle: reading_order(circle[0]))


def finishing_order(graph):
    """The nodes in the order in which a depth-first search leaves them."""
    order = []
    seen = set()
    for root in graph:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(graph[root]))]
        while stack:
            node, targets = stack[-1]
            target = next((target for target in targets if target not in seen), None)
            if target is None:
                order.append(node)
                stack.pop()
            else:
                seen.add(target)
                stack.append((target, iter(graph[target])))
    return order


# ---------------------------------------------------------------- fields


def bad_field(field):
    return CommandError(f"bad field {field}")


def number(low, high):
    def read(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        raise bad_field(field)

    return read


def matching(pattern):
    def read(field):
        if re.fullmatch(pattern, field):
            return field
        raise bad_field(field)

    return read


COORDINATE = number(1, 99)
DIRECTION = matching("north|east|south|west")
KIND = matching("[A-Z]")
RECIPE = matching("[a-z][a-z0-9]*")


class Command:
    """A method with the readers of its fields.

    If repeat is given as (low, high), the last reader is used for low to high fields.
    """

    def __init__(self, method, *readers, repeat=(1, 1)):
        self.method = method
        self.readers = readers
        self.repeat = repeat

    def run(self, fields):
        readers = list(self.readers)
        if readers:
            low, high = self.repeat
            count = len(fields) - (len(readers) - 1)
            if not low <= count <= high:
                raise CommandError("wrong number of fields")
            readers = readers[:-1] + readers[-1:] * count
        elif fields:
            raise CommandError("wrong number of fields")
        return self.method(*[read(field) for read, field in zip(readers, fields)])


# ---------------------------------------------------------------- commands


class Interpreter:
    """Carries out command lines and writes their output with the function output."""

    def __init__(self, output):
        self.output = output
        self.recipes = {}
        self.logging = False
        self.current_floor = None
        xy = (COORDINATE, COORDINATE)
        self.commands = {
            "floor": Command(self.new_floor, number(1, 60), number(1, 30)),
            "recipe": Command(self.recipe, RECIPE, number(1, 999), KIND, repeat=(2, 7)),
            "belt": Command(self.belt, *xy, DIRECTION, number(1, 60)),
            "source": Command(
                self.source, *xy, DIRECTION, KIND, number(1, 999), number(1, 9999)
            ),
            "switch": Command(self.switch, *xy, DIRECTION, DIRECTION),
            "sorter": Command(self.sorter, *xy, KIND, DIRECTION, DIRECTION),
            "store": Command(self.store, *xy, DIRECTION, number(1, 99)),
            "gate": Command(self.gate, *xy, DIRECTION),
            "machine": Command(self.machine, *xy, DIRECTION, RECIPE),
            "bin": Command(self.bin, *xy, KIND, repeat=(0, 26)),
            "remove": Command(self.remove, *xy),
            "turn": Command(self.turn, *xy, DIRECTION),
            "open": Command(self.open, *xy),
            "close": Command(self.close, *xy),
            "halt": Command(self.halt, *xy, number(1, 9999)),
            "log": Command(self.log, matching("on|off")),
            "run": Command(self.run, number(1, 10000)),
            "until": Command(self.until, KIND, number(1, 9999), number(1, 10000)),
            "show": Command(self.show),
            "look": Command(self.look, *xy),
            "item": Command(self.item, number(1, 999999)),
            "way": Command(self.way, *xy, KIND),
            "circles": Command(self.circles),
            "stuck": Command(self.stuck, number(1, 9999)),
            "report": Command(self.report),
        }

    def execute(self, line):
        word, *fields = line.split()
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        self.commands[word].run(fields)

    # Checks

    @property
    def floor(self):
        if self.current_floor is None:
            raise CommandError("no floor")
        return self.current_floor

    def check_free(self, x, y):
        self.check_on_floor(x, y)
        if (x, y) in self.floor.places:
            raise CommandError(f"{x},{y} is taken")

    def check_on_floor(self, x, y):
        if not self.floor.contains((x, y)):
            raise CommandError(f"{x},{y} is not on the floor")

    def place_at(self, x, y):
        self.check_on_floor(x, y)
        place = self.floor.places.get((x, y))
        if place is None:
            raise CommandError(f"nothing at {x},{y}")
        return place

    def gate_at(self, x, y):
        place = self.place_at(x, y)
        if not isinstance(place, Gate):
            raise CommandError(f"{x},{y} is no gate")
        return place

    @staticmethod
    def check_different(first, second):
        if first == second:
            raise CommandError("both ways are the same")

    # Building

    def new_floor(self, width, height):
        self.current_floor = Floor(width, height, self.log_event)

    def recipe(self, name, ticks, product, *pieces):
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, ticks, product, pieces)

    def belt(self, x, y, direction, length):
        dx, dy = STEPS[direction]
        cells = [(x + i * dx, y + i * dy) for i in range(length)]
        for cell in cells:
            self.check_free(*cell)
        for cell in cells:
            self.floor.add(Belt(cell, direction))

    def source(self, x, y, direction, kind, every, count):
        self.check_free(x, y)
        self.floor.add(Source((x, y), direction, kind, every, count))

    def switch(self, x, y, first, second):
        self.check_free(x, y)
        self.check_different(first, second)
        self.floor.add(Switch((x, y), first, second))

    def sorter(self, x, y, kind, matching_direction, other_direction):
        self.check_free(x, y)
        self.check_different(matching_direction, other_direction)
        self.floor.add(Sorter((x, y), kind, matching_direction, other_direction))

    def store(self, x, y, direction, size):
        self.check_free(x, y)
        self.floor.add(Store((x, y), direction, size))

    def gate(self, x, y, direction):
        self.check_free(x, y)
        self.floor.add(Gate((x, y), direction))

    def machine(self, x, y, direction, recipe):
        self.check_free(x, y)
        if recipe not in self.recipes:
            raise CommandError(f"no recipe {recipe}")
        self.floor.add(Machine((x, y), direction, self.recipes[recipe]))

    def bin(self, x, y, *kinds):
        self.check_free(x, y)
        self.floor.add(Bin((x, y), kinds))

    # Changing places

    def remove(self, x, y):
        self.floor.remove(self.place_at(x, y).cell)

    def turn(self, x, y, direction):
        place = self.place_at(x, y)
        if not place.can_turn:
            raise CommandError(f"a {place.name} cannot turn")
        place.direction = direction
        self.floor.changed()

    def open(self, x, y):
        self.set_gate(x, y, True)

    def close(self, x, y):
        self.set_gate(x, y, False)

    def set_gate(self, x, y, is_open):
        gate = self.gate_at(x, y)
        if gate.is_open == is_open:
            raise CommandError(f"gate {x},{y} is {gate.state()} already")
        gate.is_open = is_open
        self.floor.changed()

    def halt(self, x, y, ticks):
        self.floor.halt(self.place_at(x, y), ticks)

    # Running

    def log(self, state):
        self.logging = state == "on"

    def log_event(self, time, form, values):
        if self.logging:
            self.output(f"{time}: {form.format(*values)}")

    def run(self, ticks):
        floor = self.floor
        for _ in range(ticks):
            floor.tick()

    def until(self, kind, wanted, most):
        floor = self.floor
        if floor.in_bins[kind] >= wanted:
            raise CommandError(f"{floor.in_bins[kind]} {kind} are in bins already")
        for _ in range(most):
            floor.tick()
            if floor.in_bins[kind] >= wanted:
                break
        count = floor.in_bins[kind]
        only = "" if count >= wanted else "only "
        self.output(f"{only}{count} {kind} in bins at {floor.time}")

    # Asking

    def show(self):
        floor = self.floor
        self.output(f"time {floor.time}")
        for y in range(1, floor.height + 1):
            row = [floor.places.get((x, y)) for x in range(1, floor.width + 1)]
            self.output("".join("." if place is None else place.symbol() for place in row))

    def look(self, x, y):
        place = self.place_at(x, y)
        text = f"{x},{y}: {place.describe()}"
        if place.halted_until > self.floor.time:
            text += f", halted until {place.halted_until}"
        self.output(text)

    def item(self, wanted):
        items = self.floor.items
        if wanted > len(items):
            raise CommandError(f"no item {wanted}")
        waiting = [(0, items[wanted - 1])]
        while waiting:
            depth, item = waiting.pop()
            x, y = item.made_at
            self.output(
                f"{'  ' * depth}item {item}: made at {x},{y} at {item.made_time},"
                f" {item.moves} moves, {item.where()}"
            )
            waiting.extend((depth + 1, piece) for piece in reversed(item.pieces))

    def way(self, x, y, kind):
        ends = find_ways(self.floor, self.place_at(x, y), kind)
        for moves, place in ends:
            end_x, end_y = place.cell
            self.output(f"to {place.name} {end_x},{end_y}: {moves} moves")
        if not ends:
            self.output(f"{kind} goes nowhere")

    def circles(self):
        circles = find_circles(self.floor)
        for circle in circles:
            cells = " ".join(f"{x},{y}" for x, y in circle)
            self.output(f"circle of {len(circle)}: {cells}")
        if not circles:
            self.output("no circles")

    def stuck(self, least):
        found = False
        for item in self.floor.items:
            ticks = self.floor.time - item.arrived - 1
            if item.state == Item.AT_PLACE and ticks >= least:
                found = True
                x, y = item.cell
                self.output(f"item {item} at {x},{y} for {ticks} ticks")
        if not found:
            self.output("nothing is stuck")

    def report(self):
        floor = self.floor
        states = Counter(item.state for item in floor.items)
        self.output(
            f"time {floor.time}, {len(floor.items)} items: {states[Item.IN_BIN]} in bins,"
            f" {states[Item.USED]} used, {states[Item.LOST]} lost,"
            f" {states[Item.AT_PLACE]} on the floor"
        )
        made = Counter(item.kind for item in floor.items)
        for kind in sorted(made):
            self.output(f"{kind}: {made[kind]} made, {floor.in_bins[kind]} in bins")
        places = floor.places_in_order()
        for reported_class, summary in (
            (Source, self.source_summary),
            (Machine, self.machine_summary),
            (Bin, self.bin_summary),
        ):
            for place in places:
                if isinstance(place, reported_class):
                    x, y = place.cell
                    self.output(f"{place.name} {x},{y}: {summary(place)}")

    @staticmethod
    def source_summary(source):
        return f"{source.made} of {source.count} made, {source.blocked} times blocked"

    def machine_summary(self, machine):
        time = self.floor.time
        busy = machine.busy_ticks * 100 // time if time else 0
        return f"{machine.made} made, busy {busy}%"

    @staticmethod
    def bin_summary(place):
        count = place.item_count()
        mean = place.total_time // count if count else "-"
        return f"{count} items, mean time {mean}"


def main():
    write = sys.stdout.write
    interpreter = Interpreter(lambda text: write(text + "\n"))
    for line_number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            interpreter.execute(line)
        except CommandError as error:
            write(f"line {line_number}: {error}\n")


if __name__ == "__main__":
    main()
