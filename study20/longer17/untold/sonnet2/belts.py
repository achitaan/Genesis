#!/usr/bin/env python3
"""Simulate a factory floor on which items move from place to place.

Layout of this file:
  * items and the kinds of places,
  * the factory: time, floor and the three steps of a tick,
  * analyses of the floor (ways and circles),
  * reading of commands and their output.

A cell is the pair (y, x), so that sorting cells gives the reading order.
"""

import heapq
import re
import sys
from collections import Counter, deque

STEPS = {"north": (-1, 0), "east": (0, 1), "south": (1, 0), "west": (0, -1)}
ARROWS = {"north": "^", "east": ">", "south": "v", "west": "<"}


class CommandError(Exception):
    """An error to be reported for the current command line."""


def at(cell):
    return f"{cell[1]},{cell[0]}"


def neighbour(cell, direction):
    dy, dx = STEPS[direction]
    return cell[0] + dy, cell[1] + dx


class Item:
    def __init__(self, number, kind, cell, time, pieces=()):
        self.number = number
        self.kind = kind
        self.made_cell = cell
        self.made_time = time
        self.pieces = list(pieces)
        self.moves = 0
        self.moved_at = None          # tick of the last move
        self.arrived_at = time        # tick in which it came to its place
        self.cell = cell
        self.fate = "floor"           # "floor", "bin", "used" or "lost"
        self.fate_info = None         # bin time, using item or loss time

    def __str__(self):
        return f"{self.number} ({self.kind})"

    def whereabouts(self):
        if self.fate == "bin":
            return f"in bin {at(self.cell)} since {self.fate_info}"
        if self.fate == "used":
            return f"used in item {self.fate_info}"
        if self.fate == "lost":
            return f"lost at {at(self.cell)} at {self.fate_info}"
        return f"at {at(self.cell)}"


# --------------------------------------------------------------------------
# Places
# --------------------------------------------------------------------------

class Place:
    """Base of all places. A place offers at most one item at a time."""

    name = None
    symbol = None
    turnable = True

    def __init__(self, cell, direction=None):
        self.cell = cell
        self.direction = direction
        self.halted_until = 0

    def offered(self):
        """The item that this place could give now, or None."""
        return None

    def directions(self, item_kind):
        """Directions in which an item may be given, in order of choice."""
        return (self.direction,)

    def way_directions(self, item_kind):
        """Directions that count for `way`."""
        return (self.direction,)

    def all_directions(self):
        """Directions that count for `circles`."""
        return (self.direction,)

    def can_take(self, item):
        return False

    def take(self, item):
        raise NotImplementedError

    def release(self, direction):
        """Remove the offered item, which has been given in `direction`."""
        raise NotImplementedError

    def held_items(self):
        """Items that are lost when the place is removed."""
        return []

    def describe(self):
        raise NotImplementedError

    def show(self):
        return self.symbol


class Holder(Place):
    """A place with room for one item."""

    def __init__(self, cell, direction=None):
        super().__init__(cell, direction)
        self.item = None

    def offered(self):
        return self.item

    def can_take(self, item):
        return self.item is None

    def take(self, item):
        self.item = item

    def release(self, direction):
        self.item = None

    def held_items(self):
        return [self.item] if self.item else []

    def content(self):
        return f"item {self.item}" if self.item else "empty"

    def show(self):
        return self.item.kind if self.item else self.symbol


class Belt(Holder):
    name = "belt"

    @property
    def symbol(self):
        return ARROWS[self.direction]

    def describe(self):
        return f"belt {self.direction}, {self.content()}"


class Gate(Holder):
    name = "gate"

    def __init__(self, cell, direction):
        super().__init__(cell, direction)
        self.is_open = True

    @property
    def symbol(self):
        return "|" if self.is_open else "="

    def offered(self):
        return self.item if self.is_open else None

    def describe(self):
        state = "open" if self.is_open else "closed"
        return f"gate {self.direction}, {state}, {self.content()}"


class Switch(Holder):
    name = "switch"
    symbol = "%"
    turnable = False

    def __init__(self, cell, first, second):
        super().__init__(cell)
        self.ways = (first, second)
        self.next = 0

    def directions(self, item_kind):
        return (self.ways[self.next], self.ways[1 - self.next])

    def way_directions(self, item_kind):
        return self.ways

    def all_directions(self):
        return self.ways

    def release(self, direction):
        self.item = None
        self.next = 1 - self.ways.index(direction)

    def describe(self):
        return (f"switch {self.ways[0]} {self.ways[1]}, "
                f"next {self.ways[self.next]}, {self.content()}")


class Sorter(Holder):
    name = "sorter"
    symbol = "?"
    turnable = False

    def __init__(self, cell, kind, first, second):
        super().__init__(cell)
        self.kind = kind
        self.ways = (first, second)

    def directions(self, item_kind):
        return (self.ways[0] if item_kind == self.kind else self.ways[1],)

    way_directions = directions

    def all_directions(self):
        return self.ways

    def describe(self):
        return f"sorter {self.kind} {self.ways[0]} {self.ways[1]}, {self.content()}"


class Source(Holder):
    name = "source"
    symbol = "*"

    def __init__(self, cell, direction, kind, every, count):
        super().__init__(cell, direction)
        self.kind = kind
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0

    def can_take(self, item):
        return False

    def show(self):
        return self.symbol

    def describe(self):
        return (f"source {self.direction}, {self.kind} every {self.every}, "
                f"{self.made} of {self.count} made, {self.content()}")


class Store(Place):
    name = "store"
    symbol = "#"

    def __init__(self, cell, direction, size):
        super().__init__(cell, direction)
        self.size = size
        self.queue = deque()

    def offered(self):
        return self.queue[0] if self.queue else None

    def can_take(self, item):
        return len(self.queue) < self.size

    def take(self, item):
        self.queue.append(item)

    def release(self, direction):
        self.queue.popleft()

    def held_items(self):
        return list(self.queue)

    def describe(self):
        text = f"store {self.direction}, {len(self.queue)} of {self.size}"
        if self.queue:
            text += ": " + ", ".join(map(str, self.queue))
        return text


class Machine(Place):
    name = "machine"
    symbol = "&"

    def __init__(self, cell, direction, recipe):
        super().__init__(cell, direction)
        self.recipe = recipe
        self.pieces = []        # for the next item
        self.in_work = []
        self.left = 0           # ticks left; 0 means not working
        self.finished = None
        self.made = 0
        self.busy = 0

    def offered(self):
        return self.finished

    def can_take(self, item):
        have = sum(1 for piece in self.pieces if piece.kind == item.kind)
        return have < self.recipe.needs[item.kind]

    def take(self, item):
        self.pieces.append(item)

    def release(self, direction):
        self.finished = None

    def ready_to_start(self):
        return (self.finished is None
                and len(self.pieces) == sum(self.recipe.needs.values()))

    def held_items(self):
        done = [self.finished] if self.finished else []
        return self.in_work + self.pieces + done

    def describe(self):
        state = f"working, {self.left} left" if self.left else "idle"
        text = f"machine {self.direction}, {self.recipe.name}, {state}"
        if self.pieces:
            text += ", pieces: " + ", ".join(map(str, self.pieces))
        if self.finished:
            text += f", finished: {self.finished}"
        return text


class Bin(Place):
    name = "bin"
    symbol = "o"
    turnable = False

    def __init__(self, cell, kinds):
        super().__init__(cell)
        self.kinds = sorted(set(kinds))
        self.counts = Counter()
        self.total_time = 0

    def can_take(self, item):
        return self.accepts(item.kind)

    def accepts(self, kind):
        return not self.kinds or kind in self.kinds

    def directions(self, item_kind):
        return ()

    way_directions = directions

    def all_directions(self):
        return ()

    def describe(self):
        kinds = " ".join(self.kinds) if self.kinds else "all kinds"
        text = f"bin for {kinds}, {sum(self.counts.values())} items"
        if self.counts:
            text += ": " + ", ".join(
                f"{kind} {n}" for kind, n in sorted(self.counts.items()))
        return text


class Recipe:
    def __init__(self, name, ticks, product, inputs):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.needs = Counter(inputs)


# --------------------------------------------------------------------------
# The factory
# --------------------------------------------------------------------------

class Factory:
    def __init__(self, width, height, log):
        """`log` is a function that receives the messages of events."""
        self.width = width
        self.height = height
        self.log = log
        self.time = 0
        self.places = {}
        self.items = []
        self.live = {}                # number -> item on the floor
        self.made_by_kind = Counter()
        self.binned_by_kind = Counter()
        self._order = None

    def contains(self, cell):
        return 1 <= cell[0] <= self.height and 1 <= cell[1] <= self.width

    def build(self, place):
        self.places[place.cell] = place
        self._order = None

    def remove(self, cell):
        place = self.places.pop(cell)
        self._order = None
        for item in place.held_items():
            item.fate = "lost"
            item.fate_info = self.time
            del self.live[item.number]

    def ordered_places(self):
        if self._order is None:
            self._order = [self.places[c] for c in sorted(self.places)]
        return self._order

    def is_halted(self, place):
        return self.time < place.halted_until

    def new_item(self, kind, place, pieces=()):
        item = Item(len(self.items) + 1, kind, place.cell, self.time, pieces)
        self.items.append(item)
        self.live[item.number] = item
        self.made_by_kind[kind] += 1
        return item

    def tick(self):
        active = [p for p in self.ordered_places() if not self.is_halted(p)]
        for place in active:
            if isinstance(place, Source):
                self.run_source(place)
        for place in active:
            if isinstance(place, Machine):
                self.run_machine(place)
        self.move_items(active)
        self.time += 1

    def run_source(self, source):
        if self.time % source.every or source.made >= source.count:
            return
        if source.item:
            source.blocked += 1
            return
        source.item = self.new_item(source.kind, source)
        source.made += 1
        self.log(f"item {source.item} made at {at(source.cell)}")

    def run_machine(self, machine):
        if machine.left:
            machine.left -= 1
            machine.busy += 1
            if not machine.left:
                self.finish_item(machine)
        elif machine.ready_to_start():
            machine.in_work, machine.pieces = machine.pieces, []
            machine.left = machine.recipe.ticks
            self.log(f"machine {at(machine.cell)} starts")

    def finish_item(self, machine):
        pieces = machine.in_work
        machine.in_work = []
        item = self.new_item(machine.recipe.product, machine, pieces)
        for piece in pieces:
            piece.fate = "used"
            piece.fate_info = item.number
            del self.live[piece.number]
        machine.finished = item
        machine.made += 1
        numbers = ", ".join(str(piece.number) for piece in pieces)
        self.log(f"item {item} made of {numbers} at {at(machine.cell)}")

    def move_items(self, places):
        """Rounds over the places in reading order, until nothing moves.

        Only a place that held a movable item from the start can give in this
        tick (an item that arrives has moved already). Such a place that
        cannot give waits until one of its targets gives something itself;
        it is then tried later in the same round if it comes after that
        place, else in the next round.
        """
        current = []
        for place in places:
            item = place.offered()
            if item is not None and item.moved_at != self.time:
                current.append(place.cell)
        heapq.heapify(current)
        waiting = {}                  # target cell -> cells that wait for it
        later = []
        while current:
            cell = heapq.heappop(current)
            blocked_by = self.try_give(self.places[cell])
            if blocked_by is None:
                for waiter in waiting.pop(cell, ()):
                    heapq.heappush(current if waiter > cell else later, waiter)
            else:
                for target in blocked_by:
                    waiting.setdefault(target, set()).add(cell)
            if not current:
                current, later = later, []
                heapq.heapify(current)

    def try_give(self, place):
        """Give the offered item; return None, or the cells that refused."""
        item = place.offered()
        if item is None or item.moved_at == self.time:
            return ()
        refused = []
        for direction in place.directions(item.kind):
            cell = neighbour(place.cell, direction)
            target = self.places.get(cell)
            if target is None:
                continue
            if not self.is_halted(target) and target.can_take(item):
                place.release(direction)
                self.deliver(item, target)
                # A woken waiter may be listed for two targets; its item then
                # counts as moved, so a second try does nothing.
                return None
            refused.append(cell)
        return refused

    def deliver(self, item, target):
        item.moves += 1
        item.moved_at = item.arrived_at = self.time
        item.cell = target.cell
        if isinstance(target, Bin):
            item.fate = "bin"
            item.fate_info = self.time
            del self.live[item.number]
            target.counts[item.kind] += 1
            target.total_time += self.time - item.made_time
            self.binned_by_kind[item.kind] += 1
            self.log(f"item {item} into bin {at(target.cell)}")
        else:
            target.take(item)

    # -- analyses ----------------------------------------------------------

    def ways(self, start, kind):
        """(moves, cell) for every end that an item at `start` can reach."""
        ends = []
        seen = set()
        queue = deque([(start, 0)])
        while queue:
            cell, moves = queue.popleft()
            for direction in self.places[cell].way_directions(kind):
                target_cell = neighbour(cell, direction)
                target = self.places.get(target_cell)
                if target is None or target_cell in seen:
                    continue
                seen.add(target_cell)
                if isinstance(target, Bin):
                    if target.accepts(kind):
                        ends.append((moves + 1, target_cell))
                elif isinstance(target, Machine):
                    if target.recipe.needs[kind]:
                        ends.append((moves + 1, target_cell))
                elif not isinstance(target, Source):
                    queue.append((target_cell, moves + 1))
        return sorted(ends)

    def circles(self):
        """Strongly connected groups of two or more passing places."""
        passing = {cell for cell, place in self.places.items()
                   if not isinstance(place, (Source, Machine, Bin))}
        graph = {cell: [] for cell in passing}
        reverse = {cell: [] for cell in passing}
        for cell in passing:
            for direction in self.places[cell].all_directions():
                target = neighbour(cell, direction)
                if target in passing:
                    graph[cell].append(target)
                    reverse[target].append(cell)
        # Kosaraju: order by finishing time, then search the reversed graph.
        finished, seen = [], set()
        for root in graph:
            if root in seen:
                continue
            seen.add(root)
            stack = [(root, iter(graph[root]))]
            while stack:
                cell, targets = stack[-1]
                for target in targets:
                    if target not in seen:
                        seen.add(target)
                        stack.append((target, iter(graph[target])))
                        break
                else:
                    stack.pop()
                    finished.append(cell)
        assigned, circles = set(), []
        for root in reversed(finished):
            if root in assigned:
                continue
            assigned.add(root)
            group, stack = [], [root]
            while stack:
                cell = stack.pop()
                group.append(cell)
                for source in reverse[cell]:
                    if source not in assigned:
                        assigned.add(source)
                        stack.append(source)
            if len(group) > 1:
                circles.append(sorted(group))
        return sorted(circles)


# --------------------------------------------------------------------------
# Fields of commands
# --------------------------------------------------------------------------

def number_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise ValueError
    return parse


def pattern_field(pattern):
    def parse(text):
        if re.fullmatch(pattern, text):
            return text
        raise ValueError
    return parse


XY = number_field(1, 99)
DIR = pattern_field("north|east|south|west")
KIND = pattern_field("[A-Z]")
RECIPE = pattern_field("[a-z][a-z0-9]*")
ITEMS = number_field(1, 999999)


class Form:
    """The fields of a command: fixed ones and then repeated ones."""

    def __init__(self, fixed, repeated=None, least=0, most=0):
        self.fixed = fixed
        self.repeated = repeated
        self.least = least
        self.most = most

    def parse(self, fields):
        extra = len(fields) - len(self.fixed)
        if not self.least <= extra <= self.most:
            raise CommandError("wrong number of fields")
        parsers = list(self.fixed) + [self.repeated] * extra
        values = []
        for parser, field in zip(parsers, fields):
            try:
                values.append(parser(field))
            except ValueError:
                raise CommandError(f"bad field {field}") from None
        return values


FORMS = {
    "floor": Form([number_field(1, 60), number_field(1, 30)]),
    "recipe": Form([RECIPE, number_field(1, 999), KIND], KIND, 1, 6),
    "belt": Form([XY, XY, DIR, number_field(1, 60)]),
    "source": Form([XY, XY, DIR, KIND, number_field(1, 999),
                    number_field(1, 9999)]),
    "switch": Form([XY, XY, DIR, DIR]),
    "sorter": Form([XY, XY, KIND, DIR, DIR]),
    "store": Form([XY, XY, DIR, number_field(1, 99)]),
    "gate": Form([XY, XY, DIR]),
    "machine": Form([XY, XY, DIR, RECIPE]),
    "bin": Form([XY, XY], KIND, 0, 26),
    "remove": Form([XY, XY]),
    "turn": Form([XY, XY, DIR]),
    "open": Form([XY, XY]),
    "close": Form([XY, XY]),
    "halt": Form([XY, XY, number_field(1, 9999)]),
    "log": Form([pattern_field("on|off")]),
    "run": Form([number_field(1, 10000)]),
    "until": Form([KIND, number_field(1, 9999), number_field(1, 10000)]),
    "show": Form([]),
    "look": Form([XY, XY]),
    "item": Form([ITEMS]),
    "way": Form([XY, XY, KIND]),
    "circles": Form([]),
    "stuck": Form([number_field(1, 9999)]),
    "report": Form([]),
}

BUILDERS = {"belt", "source", "switch", "sorter", "store", "gate", "machine",
            "bin"}
ON_PLACE = {"remove", "turn", "open", "close", "halt", "look", "way"}
WITHOUT_FLOOR = {"recipe", "log"}


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

class Interpreter:
    def __init__(self, out):
        self.out = out
        self.factory = None
        self.recipes = {}
        self.logging = False

    def log(self, message):
        if self.logging:
            self.out(f"{self.factory.time}: {message}")

    def execute(self, word, fields):
        if word not in FORMS:
            raise CommandError(f"unknown command {word}")
        values = FORMS[word].parse(fields)
        if word not in WITHOUT_FLOOR and word != "floor" and not self.factory:
            raise CommandError("no floor")
        if word in BUILDERS or word in ON_PLACE:
            x, y, *rest = values
            cell = (y, x)
            if not self.factory.contains(cell):
                raise CommandError(f"{at(cell)} is not on the floor")
            if word in BUILDERS:
                if cell in self.factory.places:
                    raise CommandError(f"{at(cell)} is taken")
                getattr(self, "build_" + word)(cell, *rest)
            else:
                place = self.factory.places.get(cell)
                if place is None:
                    raise CommandError(f"nothing at {at(cell)}")
                getattr(self, "do_" + word)(place, *rest)
        else:
            getattr(self, "do_" + word)(*values)

    # -- setting up --------------------------------------------------------

    def do_floor(self, width, height):
        self.factory = Factory(width, height, self.log)

    def do_recipe(self, name, ticks, product, *inputs):
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, ticks, product, inputs)

    def build_belt(self, cell, direction, length):
        cells = []
        for _ in range(length):
            if not self.factory.contains(cell):
                raise CommandError(f"{at(cell)} is not on the floor")
            if cell in self.factory.places:
                raise CommandError(f"{at(cell)} is taken")
            cells.append(cell)
            cell = neighbour(cell, direction)
        for belt_cell in cells:
            self.factory.build(Belt(belt_cell, direction))

    def build_source(self, cell, direction, kind, every, count):
        self.factory.build(Source(cell, direction, kind, every, count))

    def build_switch(self, cell, first, second):
        if first == second:
            raise CommandError("both ways are the same")
        self.factory.build(Switch(cell, first, second))

    def build_sorter(self, cell, kind, first, second):
        if first == second:
            raise CommandError("both ways are the same")
        self.factory.build(Sorter(cell, kind, first, second))

    def build_store(self, cell, direction, size):
        self.factory.build(Store(cell, direction, size))

    def build_gate(self, cell, direction):
        self.factory.build(Gate(cell, direction))

    def build_machine(self, cell, direction, recipe):
        if recipe not in self.recipes:
            raise CommandError(f"no recipe {recipe}")
        self.factory.build(Machine(cell, direction, self.recipes[recipe]))

    def build_bin(self, cell, *kinds):
        self.factory.build(Bin(cell, kinds))

    # -- changing places ---------------------------------------------------

    def do_remove(self, place):
        self.factory.remove(place.cell)

    def do_turn(self, place, direction):
        if not place.turnable:
            raise CommandError(f"a {place.name} cannot turn")
        place.direction = direction

    def set_gate(self, place, is_open):
        if not isinstance(place, Gate):
            raise CommandError(f"{at(place.cell)} is no gate")
        if place.is_open == is_open:
            state = "open" if is_open else "closed"
            raise CommandError(f"gate {at(place.cell)} is {state} already")
        place.is_open = is_open

    def do_open(self, place):
        self.set_gate(place, True)

    def do_close(self, place):
        self.set_gate(place, False)

    def do_halt(self, place, ticks):
        place.halted_until = self.factory.time + ticks

    # -- running -----------------------------------------------------------

    def do_log(self, state):
        self.logging = state == "on"

    def do_run(self, ticks):
        for _ in range(ticks):
            self.factory.tick()

    def do_until(self, kind, wanted, most):
        binned = self.factory.binned_by_kind
        if binned[kind] >= wanted:
            raise CommandError(f"{binned[kind]} {kind} are in bins already")
        for _ in range(most):
            self.factory.tick()
            if binned[kind] >= wanted:
                break
        prefix = "" if binned[kind] >= wanted else "only "
        self.out(f"{prefix}{binned[kind]} {kind} in bins at {self.factory.time}")

    # -- looking -----------------------------------------------------------

    def do_show(self):
        factory = self.factory
        self.out(f"time {factory.time}")
        for y in range(1, factory.height + 1):
            row = (factory.places.get((y, x))
                   for x in range(1, factory.width + 1))
            self.out("".join(place.show() if place else "." for place in row))

    def do_look(self, place):
        text = f"{at(place.cell)}: {place.describe()}"
        if self.factory.is_halted(place):
            text += f", halted until {place.halted_until}"
        self.out(text)

    def do_item(self, number):
        items = self.factory.items
        if number > len(items):
            raise CommandError(f"no item {number}")
        stack = [(items[number - 1], 0)]
        while stack:
            item, depth = stack.pop()
            self.out(f"{'  ' * depth}item {item}: made at {at(item.made_cell)} "
                     f"at {item.made_time}, {item.moves} moves, "
                     f"{item.whereabouts()}")
            stack.extend((piece, depth + 1) for piece in reversed(item.pieces))

    def do_way(self, place, kind):
        ends = self.factory.ways(place.cell, kind)
        for moves, cell in ends:
            end = self.factory.places[cell].name
            self.out(f"to {end} {at(cell)}: {moves} moves")
        if not ends:
            self.out(f"{kind} goes nowhere")

    def do_circles(self):
        circles = self.factory.circles()
        for circle in circles:
            cells = " ".join(at(cell) for cell in circle)
            self.out(f"circle of {len(circle)}: {cells}")
        if not circles:
            self.out("no circles")

    def do_stuck(self, limit):
        found = False
        for number in sorted(self.factory.live):
            item = self.factory.live[number]
            waited = self.factory.time - (item.arrived_at + 1)
            if waited >= limit:
                found = True
                self.out(f"item {item} at {at(item.cell)} for {waited} ticks")
        if not found:
            self.out("nothing is stuck")

    def do_report(self):
        factory = self.factory
        fates = Counter(item.fate for item in factory.items)
        self.out(f"time {factory.time}, {len(factory.items)} items: "
                 f"{fates['bin']} in bins, {fates['used']} used, "
                 f"{fates['lost']} lost, {fates['floor']} on the floor")
        for kind, made in sorted(factory.made_by_kind.items()):
            self.out(f"{kind}: {made} made, "
                     f"{factory.binned_by_kind[kind]} in bins")
        places = factory.ordered_places()
        for place in places:
            if isinstance(place, Source):
                self.out(f"source {at(place.cell)}: {place.made} of "
                         f"{place.count} made, {place.blocked} times blocked")
        for place in places:
            if isinstance(place, Machine):
                share = place.busy * 100 // factory.time if factory.time else 0
                self.out(f"machine {at(place.cell)}: {place.made} made, "
                         f"busy {share}%")
        for place in places:
            if isinstance(place, Bin):
                count = sum(place.counts.values())
                mean = place.total_time // count if count else "-"
                self.out(f"bin {at(place.cell)}: {count} items, "
                         f"mean time {mean}")


def run(lines, out):
    interpreter = Interpreter(out)
    for number, line in enumerate(lines, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            interpreter.execute(words[0], words[1:])
        except CommandError as error:
            out(f"line {number}: {error}")


def main():
    lines = sys.stdin.read().split("\n")
    run([line.rstrip("\r") for line in lines], print)


if __name__ == "__main__":
    main()
