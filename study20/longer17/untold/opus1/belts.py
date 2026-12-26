"""Simulation of a factory floor on which items move from place to place.

Reads commands from stdin and prints the answers.  The program has these parts:

  * items and the kinds of places that hold them
  * the floor, which owns all places and items and carries out the ticks
  * questions about the floor: reports, ways and circles
  * the commands
"""

import heapq
import re
import sys
from collections import Counter, deque

# Direction -> (step in x, step in y, symbol of a belt)
DIRECTIONS = {
    "north": (0, -1, "^"),
    "east": (1, 0, ">"),
    "south": (0, 1, "v"),
    "west": (-1, 0, "<"),
}


class CommandError(Exception):
    """A command cannot be carried out; the text is the message to print."""


# ---------------------------------------------------------------------------
# Items and places


class Item:
    """An item; `state` is "floor", "bin", "used" or "lost"."""

    def __init__(self, number, kind, place, time, pieces=()):
        self.number = number
        self.kind = kind
        self.origin = place.position
        self.made_at = time
        self.pieces = list(pieces)
        self.moves = 0
        self.moved_at = None  # time of the last move
        self.state = "floor"
        self.position = place.position
        self.state_since = None  # when it was lost or came into a bin
        self.used_in = None  # number of the item that it became a part of

    def __str__(self):
        return f"{self.number} ({self.kind})"

    @property
    def here_since(self):
        return self.made_at if self.moved_at is None else self.moved_at

    def move_to(self, place, time):
        self.position = place.position
        self.moves += 1
        self.moved_at = time

    def describe(self):
        x, y = self.origin
        if self.state == "used":
            where = f"used in item {self.used_in}"
        else:
            where = "{},{}".format(*self.position)
            if self.state == "floor":
                where = f"at {where}"
            elif self.state == "bin":
                where = f"in bin {where} since {self.state_since}"
            else:
                where = f"lost at {where} at {self.state_since}"
        return (
            f"item {self}: made at {x},{y} at {self.made_at}, "
            f"{self.moves} moves, {where}"
        )


def join_items(items):
    return ", ".join(str(item) for item in items)


class Place:
    """What all places have in common."""

    type_name = ""
    is_transport = False  # whether items only pass through this place

    def __init__(self, position):
        self.position = position
        self.halted_until = 0
        self.gave_at = None  # time of the last tick in which it gave an item
        # Set by the floor before it does ticks:
        self.reading_index = 0
        self.targets = {}  # direction -> neighbour that it gives items to
        self.feeders = []  # neighbours that give items to it

    def __str__(self):
        return "{},{}".format(*self.position)

    def is_halted(self, time):
        return time < self.halted_until

    def exits(self):
        """All directions in which this place gives items."""
        return ()

    def exits_for(self, kind):
        """The directions in which an item of this kind can leave."""
        return self.exits()

    def turn(self, direction):
        raise CommandError(f"a {self.type_name} cannot turn")

    def next_item(self):
        """The item that can be given now, or None."""
        return None

    def directions_to_try(self, item):
        return self.exits_for(item.kind)

    def release(self, direction):
        """Remove the next item, which leaves in this direction."""
        raise NotImplementedError

    def accepts(self, kind):
        """Whether there is room for an item of this kind now."""
        return False

    def is_goal_for(self, kind):
        """Whether the way of an item of this kind can end here."""
        return False

    def receive(self, item, time):
        raise NotImplementedError

    def contents(self):
        """All items that are lost if the place is removed."""
        return []

    def symbol(self):
        raise NotImplementedError

    def describe(self):
        raise NotImplementedError


class Directed(Place):
    """A place that gives its items in one direction."""

    def __init__(self, position, direction):
        super().__init__(position)
        self.direction = direction

    def exits(self):
        return (self.direction,)

    def turn(self, direction):
        self.direction = direction


class SingleSlot(Place):
    """A place with room for one item."""

    is_transport = True
    empty_symbol = ""

    def __init__(self, *args):
        super().__init__(*args)
        self.item = None

    def next_item(self):
        return self.item

    def release(self, direction):
        self.item = None

    def accepts(self, kind):
        return self.item is None

    def receive(self, item, time):
        self.item = item

    def contents(self):
        return [self.item] if self.item else []

    def describe_content(self):
        return f"item {self.item}" if self.item else "empty"

    def symbol(self):
        return self.item.kind if self.item else self.empty_symbol


class Belt(SingleSlot, Directed):
    type_name = "belt"

    @property
    def empty_symbol(self):
        return DIRECTIONS[self.direction][2]

    def describe(self):
        return f"belt {self.direction}, {self.describe_content()}"


class Gate(SingleSlot, Directed):
    type_name = "gate"

    def __init__(self, position, direction):
        super().__init__(position, direction)
        self.is_open = True

    @property
    def empty_symbol(self):
        return "|" if self.is_open else "="

    def next_item(self):
        return self.item if self.is_open else None

    def describe(self):
        state = "open" if self.is_open else "closed"
        return f"gate {self.direction}, {state}, {self.describe_content()}"


class Switch(SingleSlot):
    type_name = "switch"
    empty_symbol = "%"

    def __init__(self, position, first, second):
        super().__init__(position)
        self.first = first
        self.second = second
        self.turn_of = first

    def exits(self):
        return (self.first, self.second)

    def other(self, direction):
        return self.second if direction == self.first else self.first

    def directions_to_try(self, item):
        return (self.turn_of, self.other(self.turn_of))

    def release(self, direction):
        super().release(direction)
        self.turn_of = self.other(direction)

    def describe(self):
        return (
            f"switch {self.first} {self.second}, next {self.turn_of}, "
            f"{self.describe_content()}"
        )


class Sorter(SingleSlot):
    type_name = "sorter"
    empty_symbol = "?"

    def __init__(self, position, kind, matching, others):
        super().__init__(position)
        self.kind = kind
        self.matching = matching
        self.others = others

    def exits(self):
        return (self.matching, self.others)

    def exits_for(self, kind):
        return (self.matching if kind == self.kind else self.others,)

    def describe(self):
        return (
            f"sorter {self.kind} {self.matching} {self.others}, "
            f"{self.describe_content()}"
        )


class Store(Directed):
    type_name = "store"
    is_transport = True

    def __init__(self, position, direction, size):
        super().__init__(position, direction)
        self.size = size
        self.items = deque()

    def next_item(self):
        return self.items[0] if self.items else None

    def release(self, direction):
        self.items.popleft()

    def accepts(self, kind):
        return len(self.items) < self.size

    def receive(self, item, time):
        self.items.append(item)

    def contents(self):
        return list(self.items)

    def symbol(self):
        return "#"

    def describe(self):
        text = f"store {self.direction}, {len(self.items)} of {self.size}"
        return f"{text}: {join_items(self.items)}" if self.items else text


class Source(Directed):
    type_name = "source"

    def __init__(self, position, direction, kind, every, count):
        super().__init__(position, direction)
        self.kind = kind
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0
        self.item = None

    def next_item(self):
        return self.item

    def release(self, direction):
        self.item = None

    def contents(self):
        return [self.item] if self.item else []

    def symbol(self):
        return "*"

    def describe(self):
        content = f"item {self.item}" if self.item else "empty"
        return (
            f"source {self.direction}, {self.kind} every {self.every}, "
            f"{self.made} of {self.count} made, {content}"
        )


class Recipe:
    def __init__(self, name, ticks, product, ingredients):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.needed = Counter(ingredients)
        self.size = len(ingredients)


class Machine(Directed):
    type_name = "machine"

    def __init__(self, position, direction, recipe):
        super().__init__(position, direction)
        self.recipe = recipe
        self.pieces = []  # for the next item
        self.in_work = []  # pieces of the item that is being made
        self.ticks_left = 0
        self.finished = None
        self.made = 0
        self.busy_ticks = 0

    @property
    def is_working(self):
        return self.ticks_left > 0

    def can_start(self):
        return (
            not self.is_working
            and self.finished is None
            and len(self.pieces) == self.recipe.size
        )

    def start(self):
        self.in_work, self.pieces = self.pieces, []
        self.ticks_left = self.recipe.ticks

    def next_item(self):
        return self.finished

    def release(self, direction):
        self.finished = None

    def accepts(self, kind):
        present = sum(piece.kind == kind for piece in self.pieces)
        return present < self.recipe.needed[kind]

    def is_goal_for(self, kind):
        return kind in self.recipe.needed

    def receive(self, item, time):
        self.pieces.append(item)

    def contents(self):
        finished = [self.finished] if self.finished else []
        return self.in_work + self.pieces + finished

    def symbol(self):
        return "&"

    def describe(self):
        state = f"working, {self.ticks_left} left" if self.is_working else "idle"
        text = f"machine {self.direction}, {self.recipe.name}, {state}"
        if self.pieces:
            text += f", pieces: {join_items(self.pieces)}"
        if self.finished:
            text += f", finished: {self.finished}"
        return text


class Bin(Place):
    type_name = "bin"

    def __init__(self, position, kinds):
        super().__init__(position)
        self.kinds = sorted(set(kinds))
        self.counts = Counter()
        self.total_time = 0  # sum of the times from making to arrival

    @property
    def item_count(self):
        return sum(self.counts.values())

    def accepts(self, kind):
        return not self.kinds or kind in self.kinds

    def is_goal_for(self, kind):
        return self.accepts(kind)

    def receive(self, item, time):
        item.state = "bin"
        item.state_since = time
        self.counts[item.kind] += 1
        self.total_time += time - item.made_at

    def symbol(self):
        return "o"

    def describe(self):
        kinds = " ".join(self.kinds) if self.kinds else "all kinds"
        text = f"bin for {kinds}, {self.item_count} items"
        if self.counts:
            counts = (f"{kind} {n}" for kind, n in sorted(self.counts.items()))
            text += ": " + ", ".join(counts)
        return text


def reading_order(place):
    """Sort key: row by row from the top, in each row from left to right."""
    x, y = place.position
    return y, x


# ---------------------------------------------------------------------------
# The floor


class Floor:
    """All places and items, and the time.

    `awake` holds the places that may be able to give an item in the next tick.
    A place that fails because its neighbour has no room falls asleep; it is
    woken when the neighbour gives an item or starts to work, or by any command
    that changes the floor.  This does not change what happens, it only avoids
    trying again and again what cannot succeed.

    What only depends on the layout of the floor is prepared before the first
    tick after a change.
    """

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.time = 0
        self.places = {}  # (x, y) -> Place
        self.items = []
        self.in_bins = Counter()  # kind -> number of items that went into bins
        self.awake = set()
        self.is_prepared = False
        self.sources = []
        self.machines = []

    # Places

    def contains(self, position):
        x, y = position
        return 1 <= x <= self.width and 1 <= y <= self.height

    def places_in_order(self, place_type=Place):
        return sorted(
            (p for p in self.places.values() if isinstance(p, place_type)),
            key=reading_order,
        )

    def neighbour(self, place, direction):
        x, y = place.position
        dx, dy, _ = DIRECTIONS[direction]
        return self.places.get((x + dx, y + dy))

    def add(self, place):
        self.places[place.position] = place
        self.changed()

    def remove(self, place):
        for item in place.contents():
            item.state = "lost"
            item.state_since = self.time
        del self.places[place.position]
        self.changed()

    def changed(self):
        """Must be called after every change that is not made by a tick."""
        self.is_prepared = False

    def _prepare(self):
        """Connect the places with each other and wake them all."""
        places = self.places_in_order()
        for index, place in enumerate(places):
            place.reading_index = index
            place.feeders = []
        for place in places:
            neighbours = {d: self.neighbour(place, d) for d in place.exits()}
            place.targets = {d: target for d, target in neighbours.items() if target}
            for target in place.targets.values():
                target.feeders.append(place)
        self.sources = self.places_in_order(Source)
        self.machines = self.places_in_order(Machine)
        self.awake = set(places)
        self.is_prepared = True

    # Ticks

    def tick(self, log):
        """Do one tick; `log` is called with a text for every event."""
        if not self.is_prepared:
            self._prepare()
        for source in self.sources:
            self._run_source(source, log)
        for machine in self.machines:
            self._run_machine(machine, log)
        self._move_items(log)
        self.time += 1

    def _make_item(self, kind, place, pieces=()):
        item = Item(len(self.items) + 1, kind, place, self.time, pieces)
        self.items.append(item)
        place.made += 1
        self.awake.add(place)
        return item

    def _run_source(self, source, log):
        if (
            self.time % source.every
            or source.made == source.count
            or source.is_halted(self.time)
        ):
            return
        if source.item:
            source.blocked += 1
            return
        source.item = self._make_item(source.kind, source)
        log(f"item {source.item} made at {source}")

    def _run_machine(self, machine, log):
        if machine.is_halted(self.time):
            return
        if machine.is_working:
            machine.ticks_left -= 1
            machine.busy_ticks += 1
            if not machine.is_working:
                self._finish_item(machine, log)
        elif machine.can_start():
            machine.start()
            self.awake.update(machine.feeders)
            log(f"machine {machine} starts")

    def _finish_item(self, machine, log):
        pieces, machine.in_work = machine.in_work, []
        item = self._make_item(machine.recipe.product, machine, pieces)
        for piece in pieces:
            piece.state = "used"
            piece.used_in = item.number
        machine.finished = item
        numbers = ", ".join(str(piece.number) for piece in pieces)
        log(f"item {item} made of {numbers} at {machine}")

    def _move_items(self, log):
        """Move items in rounds through all places in reading order.

        The queue has the places to try as (round, reading index, place); an
        index belongs to one place, so that places are never compared.
        """
        queue = [(1, place.reading_index, place) for place in self.awake]
        heapq.heapify(queue)
        self.awake = set()
        while queue:
            round_number, index, place = heapq.heappop(queue)
            if not self._try_to_give(place, log):
                continue
            # The place has room now: its feeders can try (again), in this
            # round if their turn is still to come, else in the next one.
            for feeder in place.feeders:
                if feeder.gave_at != self.time:
                    turn = round_number + (feeder.reading_index < index)
                    heapq.heappush(queue, (turn, feeder.reading_index, feeder))

    def _try_to_give(self, place, log):
        """Let a place give its next item if it can; tell whether it did."""
        time = self.time
        item = place.next_item()
        if item is None or place.gave_at == time or item.moved_at == time:
            return False
        if place.is_halted(time):
            self.awake.add(place)
            return False
        for direction in place.directions_to_try(item):
            target = place.targets.get(direction)
            if target is None:
                continue
            if target.is_halted(time):
                self.awake.add(place)
            elif target.accepts(item.kind):
                self._move(item, place, direction, target, log)
                return True
        return False

    def _move(self, item, place, direction, target, log):
        place.release(direction)
        place.gave_at = self.time
        item.move_to(target, self.time)
        target.receive(item, self.time)
        self.awake.update((place, target))
        if item.state == "bin":
            self.in_bins[item.kind] += 1
            log(f"item {item} into bin {target}")

    # Questions

    def ways(self, start, kind):
        """The ends that an item of this kind can reach, as (moves, place)."""
        distances = {}
        queue = deque([(start, 0)])
        ends = []
        while queue:
            place, moves = queue.popleft()
            for direction in place.exits_for(kind):
                target = self.neighbour(place, direction)
                if target is None or target in distances:
                    continue
                if target.is_transport:
                    queue.append((target, moves + 1))
                elif not target.is_goal_for(kind):
                    continue
                else:
                    ends.append((moves + 1, target))
                distances[target] = moves + 1
        return sorted(ends, key=lambda end: (end[0], reading_order(end[1])))

    def circles(self):
        """Groups of transport places that can be reached from each other."""
        places = [p for p in self.places_in_order() if p.is_transport]
        forward = {place: [] for place in places}
        backward = {place: [] for place in places}
        for place in places:
            for direction in place.exits():
                target = self.neighbour(place, direction)
                if target in forward:
                    forward[place].append(target)
                    backward[target].append(place)
        circles = []
        grouped = set()
        for place in reversed(finishing_order(places, forward)):
            group = reachable(place, backward, grouped)
            grouped |= group
            if len(group) > 1:
                circles.append(sorted(group, key=reading_order))
        return sorted(circles, key=lambda circle: reading_order(circle[0]))


def reachable(start, edges, excluded):
    """All nodes that can be reached from start without the excluded ones."""
    found = {start} - excluded
    todo = list(found)
    while todo:
        for target in edges[todo.pop()]:
            if target not in found and target not in excluded:
                found.add(target)
                todo.append(target)
    return found


def finishing_order(nodes, edges):
    """The nodes in the order in which a depth first search leaves them."""
    order = []
    seen = set()
    for root in nodes:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, iter(edges[root]))]
        while stack:
            node, targets = stack[-1]
            target = next((t for t in targets if t not in seen), None)
            if target is None:
                order.append(node)
                stack.pop()
            else:
                seen.add(target)
                stack.append((target, iter(edges[target])))
    return order


# ---------------------------------------------------------------------------
# Fields of commands.  A parser returns None for a field that is wrong.


def number_between(lowest, highest):
    def parse(field):
        if re.fullmatch(r"[0-9]+", field) and lowest <= int(field) <= highest:
            return int(field)
        return None

    return parse


def matching(pattern):
    def parse(field):
        return field if re.fullmatch(pattern, field) else None

    return parse


COORDINATE = number_between(1, 99)
DIRECTION = matching("|".join(DIRECTIONS))
KIND = matching("[A-Z]")
RECIPE = matching("[a-z][a-z0-9]*")


class Command:
    """The form of a command: its fields and how many more of the last kind."""

    def __init__(self, handler, *fields, repeated=None, at_least=0, at_most=0):
        self.handler = handler
        self.fields = fields
        self.repeated = repeated
        self.at_least = at_least
        self.at_most = at_most

    def parse(self, fields):
        extra = len(fields) - len(self.fields)
        if not self.at_least <= extra <= self.at_most:
            raise CommandError("wrong number of fields")
        values = []
        for field, parse in zip(fields, (*self.fields, *[self.repeated] * extra)):
            value = parse(field)
            if value is None:
                raise CommandError(f"bad field {field}")
            values.append(value)
        return values


# ---------------------------------------------------------------------------
# Commands


class Simulation:
    """The state of the program; every cmd_ method carries out one command."""

    def __init__(self, output):
        self.output = output
        self.recipes = {}
        self.is_logging = False
        self._floor = None
        at = (COORDINATE, COORDINATE)
        self.commands = {
            "floor": Command(
                self.cmd_floor, number_between(1, 60), number_between(1, 30)
            ),
            "recipe": Command(
                self.cmd_recipe,
                RECIPE,
                number_between(1, 999),
                KIND,
                repeated=KIND,
                at_least=1,
                at_most=6,
            ),
            "belt": Command(self.cmd_belt, *at, DIRECTION, number_between(1, 60)),
            "source": Command(
                self.cmd_source,
                *at,
                DIRECTION,
                KIND,
                number_between(1, 999),
                number_between(1, 9999),
            ),
            "switch": Command(self.cmd_switch, *at, DIRECTION, DIRECTION),
            "sorter": Command(self.cmd_sorter, *at, KIND, DIRECTION, DIRECTION),
            "store": Command(self.cmd_store, *at, DIRECTION, number_between(1, 99)),
            "gate": Command(self.cmd_gate, *at, DIRECTION),
            "machine": Command(self.cmd_machine, *at, DIRECTION, RECIPE),
            "bin": Command(self.cmd_bin, *at, repeated=KIND, at_most=26),
            "remove": Command(self.cmd_remove, *at),
            "turn": Command(self.cmd_turn, *at, DIRECTION),
            "open": Command(self.cmd_open, *at),
            "close": Command(self.cmd_close, *at),
            "halt": Command(self.cmd_halt, *at, number_between(1, 9999)),
            "log": Command(self.cmd_log, matching("on|off")),
            "run": Command(self.cmd_run, number_between(1, 10000)),
            "until": Command(
                self.cmd_until, KIND, number_between(1, 9999), number_between(1, 10000)
            ),
            "show": Command(self.cmd_show),
            "look": Command(self.cmd_look, *at),
            "item": Command(self.cmd_item, number_between(1, 999999)),
            "way": Command(self.cmd_way, *at, KIND),
            "circles": Command(self.cmd_circles),
            "stuck": Command(self.cmd_stuck, number_between(1, 9999)),
            "report": Command(self.cmd_report),
        }

    def execute(self, line):
        word, *fields = line.split()
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        command = self.commands[word]
        command.handler(*command.parse(fields))

    # Helpers

    @property
    def floor(self):
        if self._floor is None:
            raise CommandError("no floor")
        return self._floor

    def require_free(self, x, y):
        if not self.floor.contains((x, y)):
            raise CommandError(f"{x},{y} is not on the floor")
        if (x, y) in self.floor.places:
            raise CommandError(f"{x},{y} is taken")

    def place_at(self, x, y):
        if not self.floor.contains((x, y)):
            raise CommandError(f"{x},{y} is not on the floor")
        if (x, y) not in self.floor.places:
            raise CommandError(f"nothing at {x},{y}")
        return self.floor.places[x, y]

    def log(self, event):
        if self.is_logging:
            self.output.append(f"{self.floor.time}: {event}")

    # Setting up

    def cmd_floor(self, width, height):
        self._floor = Floor(width, height)

    def cmd_recipe(self, name, ticks, product, *ingredients):
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, ticks, product, ingredients)

    def cmd_belt(self, x, y, direction, length):
        dx, dy, _ = DIRECTIONS[direction]
        cells = [(x + i * dx, y + i * dy) for i in range(length)]
        for cell in cells:
            self.require_free(*cell)
        for cell in cells:
            self.floor.add(Belt(cell, direction))

    def cmd_source(self, x, y, direction, kind, every, count):
        self.require_free(x, y)
        self.floor.add(Source((x, y), direction, kind, every, count))

    def cmd_switch(self, x, y, first, second):
        self.require_free(x, y)
        if first == second:
            raise CommandError("both ways are the same")
        self.floor.add(Switch((x, y), first, second))

    def cmd_sorter(self, x, y, kind, matching_way, other_way):
        self.require_free(x, y)
        if matching_way == other_way:
            raise CommandError("both ways are the same")
        self.floor.add(Sorter((x, y), kind, matching_way, other_way))

    def cmd_store(self, x, y, direction, size):
        self.require_free(x, y)
        self.floor.add(Store((x, y), direction, size))

    def cmd_gate(self, x, y, direction):
        self.require_free(x, y)
        self.floor.add(Gate((x, y), direction))

    def cmd_machine(self, x, y, direction, recipe):
        self.require_free(x, y)
        if recipe not in self.recipes:
            raise CommandError(f"no recipe {recipe}")
        self.floor.add(Machine((x, y), direction, self.recipes[recipe]))

    def cmd_bin(self, x, y, *kinds):
        self.require_free(x, y)
        self.floor.add(Bin((x, y), kinds))

    # Changing places

    def cmd_remove(self, x, y):
        self.floor.remove(self.place_at(x, y))

    def cmd_turn(self, x, y, direction):
        self.place_at(x, y).turn(direction)
        self.floor.changed()

    def cmd_open(self, x, y):
        self.set_gate(x, y, True)

    def cmd_close(self, x, y):
        self.set_gate(x, y, False)

    def set_gate(self, x, y, is_open):
        gate = self.place_at(x, y)
        if not isinstance(gate, Gate):
            raise CommandError(f"{x},{y} is no gate")
        if gate.is_open == is_open:
            state = "open" if is_open else "closed"
            raise CommandError(f"gate {x},{y} is {state} already")
        gate.is_open = is_open
        self.floor.changed()

    def cmd_halt(self, x, y, ticks):
        self.place_at(x, y).halted_until = self.floor.time + ticks
        self.floor.changed()

    # Running

    def cmd_log(self, state):
        self.is_logging = state == "on"

    def cmd_run(self, ticks):
        floor = self.floor
        for _ in range(ticks):
            floor.tick(self.log)

    def cmd_until(self, kind, wanted, most):
        floor = self.floor
        if floor.in_bins[kind] >= wanted:
            raise CommandError(f"{floor.in_bins[kind]} {kind} are in bins already")
        for _ in range(most):
            floor.tick(self.log)
            if floor.in_bins[kind] >= wanted:
                break
        count = floor.in_bins[kind]
        prefix = "" if count >= wanted else "only "
        self.output.append(f"{prefix}{count} {kind} in bins at {floor.time}")

    # Questions

    def cmd_show(self):
        floor = self.floor
        self.output.append(f"time {floor.time}")
        for y in range(1, floor.height + 1):
            row = (floor.places.get((x, y)) for x in range(1, floor.width + 1))
            self.output.append("".join(p.symbol() if p else "." for p in row))

    def cmd_look(self, x, y):
        place = self.place_at(x, y)
        text = f"{place}: {place.describe()}"
        if place.is_halted(self.floor.time):
            text += f", halted until {place.halted_until}"
        self.output.append(text)

    def cmd_item(self, number):
        items = self.floor.items
        if number > len(items):
            raise CommandError(f"no item {number}")
        todo = [(0, items[number - 1])]
        while todo:
            depth, item = todo.pop()
            self.output.append("  " * depth + item.describe())
            todo.extend((depth + 1, piece) for piece in reversed(item.pieces))

    def cmd_way(self, x, y, kind):
        ways = self.floor.ways(self.place_at(x, y), kind)
        for moves, place in ways:
            self.output.append(f"to {place.type_name} {place}: {moves} moves")
        if not ways:
            self.output.append(f"{kind} goes nowhere")

    def cmd_circles(self):
        circles = self.floor.circles()
        for circle in circles:
            places = " ".join(str(place) for place in circle)
            self.output.append(f"circle of {len(circle)}: {places}")
        if not circles:
            self.output.append("no circles")

    def cmd_stuck(self, least):
        floor = self.floor
        found = False
        for item in floor.items:
            ticks = floor.time - item.here_since - 1
            if item.state == "floor" and ticks >= least:
                x, y = item.position
                self.output.append(f"item {item} at {x},{y} for {ticks} ticks")
                found = True
        if not found:
            self.output.append("nothing is stuck")

    def cmd_report(self):
        floor = self.floor
        states = Counter(item.state for item in floor.items)
        self.output.append(
            f"time {floor.time}, {len(floor.items)} items: {states['bin']} in bins, "
            f"{states['used']} used, {states['lost']} lost, "
            f"{states['floor']} on the floor"
        )
        made = Counter(item.kind for item in floor.items)
        for kind, count in sorted(made.items()):
            self.output.append(f"{kind}: {count} made, {floor.in_bins[kind]} in bins")
        for source in floor.places_in_order(Source):
            self.output.append(
                f"source {source}: {source.made} of {source.count} made, "
                f"{source.blocked} times blocked"
            )
        for machine in floor.places_in_order(Machine):
            busy = 100 * machine.busy_ticks // floor.time if floor.time else 0
            self.output.append(
                f"machine {machine}: {machine.made} made, busy {busy}%"
            )
        for place in floor.places_in_order(Bin):
            count = place.item_count
            mean = place.total_time // count if count else "-"
            self.output.append(f"bin {place}: {count} items, mean time {mean}")


def run(text):
    """Carry out all commands of the input and return the lines of the output."""
    output = []
    simulation = Simulation(output)
    for number, line in enumerate(text.split("\n"), start=1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        try:
            simulation.execute(stripped)
        except CommandError as error:
            output.append(f"line {number}: {error}")
    return output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
