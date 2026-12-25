#!/usr/bin/env python3
"""Simulation of a factory floor on which items move from place to place.

Layout of this file:
    items and places   what is on the floor
    floor              the grid, the tick and what can be asked about it
    commands           field checking, dispatch and output texts
"""

import heapq
import re
import sys
from collections import Counter, deque

# direction -> (dx, dy, arrow)
DIRECTIONS = {
    "north": (0, -1, "^"),
    "east": (1, 0, ">"),
    "south": (0, 1, "v"),
    "west": (-1, 0, "<"),
}


class CommandError(Exception):
    """An error that is reported for one input line."""


def at(pos):
    return f"{pos[0]},{pos[1]}"


def neighbour(pos, direction):
    dx, dy, _ = DIRECTIONS[direction]
    return pos[0] + dx, pos[1] + dy


def reading_order(pos):
    return pos[1], pos[0]


# ------------------------------------------------------------ items and places

class Item:
    def __init__(self, number, kind, pos, time, pieces=()):
        self.number = number
        self.kind = kind
        self.made_at = pos
        self.made_time = time
        self.pieces = list(pieces)
        self.moves = 0
        self.arrived = time          # tick in which it came to its place
        self.moved_tick = None
        # ("at", pos), ("bin", pos, time), ("used", number), ("lost", pos, time)
        self.state = ("at", pos)

    def __str__(self):
        return f"{self.number} ({self.kind})"


def content(item):
    return f"item {item}" if item else "empty"


class Recipe:
    def __init__(self, ticks, product, ingredients):
        self.ticks = ticks
        self.product = product
        self.needs = Counter(ingredients)


class Place:
    """Base class.  `item` is what a simple place holds."""

    turnable = True

    def __init__(self, direction=None):
        self.direction = direction
        self.halted_until = 0
        self.gave_tick = None
        self.item = None

    def halted(self, time):
        return time < self.halted_until

    def outputs(self, kind):
        """Directions in which an item of this kind can ever be given."""
        return (self.direction,)

    def offered(self):
        """The item that could be given now, or None."""
        return self.item

    def targets(self, item):
        """Directions to try now, in order of preference."""
        return self.outputs(item.kind)

    def accepts(self, kind):
        return False

    def put(self, item):
        self.item = item

    def take(self, direction):
        self.item = None

    def held(self):
        """All items inside that would be lost on removal."""
        return [self.item] if self.item else []


class Belt(Place):
    def accepts(self, kind):
        return self.item is None

    def symbol(self):
        return self.item.kind if self.item else DIRECTIONS[self.direction][2]

    def describe(self):
        return f"belt {self.direction}, {content(self.item)}"


class Gate(Belt):
    def __init__(self, direction):
        super().__init__(direction)
        self.closed = False

    def offered(self):
        return None if self.closed else self.item

    def symbol(self):
        if self.item:
            return self.item.kind
        return "=" if self.closed else "|"

    def describe(self):
        state = "closed" if self.closed else "open"
        return f"gate {self.direction}, {state}, {content(self.item)}"


class Source(Place):
    def __init__(self, direction, kind, every, count):
        super().__init__(direction)
        self.kind = kind
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0

    def symbol(self):
        return "*"

    def describe(self):
        return (f"source {self.direction}, {self.kind} every {self.every}, "
                f"{self.made} of {self.count} made, {content(self.item)}")


class Switch(Place):
    turnable = False
    word = "switch"

    def __init__(self, first, second):
        super().__init__()
        self.ways = (first, second)
        self.turn_index = 0

    def outputs(self, kind):
        return self.ways

    def targets(self, item):
        return (self.ways[self.turn_index], self.ways[1 - self.turn_index])

    def accepts(self, kind):
        return self.item is None

    def take(self, direction):
        self.item = None
        self.turn_index = 1 - self.ways.index(direction)

    def symbol(self):
        return self.item.kind if self.item else "%"

    def describe(self):
        return (f"switch {self.ways[0]} {self.ways[1]}, "
                f"next {self.ways[self.turn_index]}, {content(self.item)}")


class Sorter(Place):
    turnable = False
    word = "sorter"

    def __init__(self, kind, match, other):
        super().__init__()
        self.kind = kind
        self.match = match
        self.other = other

    def outputs(self, kind):
        return (self.match if kind == self.kind else self.other,)

    def all_outputs(self):
        return (self.match, self.other)

    def accepts(self, kind):
        return self.item is None

    def symbol(self):
        return self.item.kind if self.item else "?"

    def describe(self):
        return (f"sorter {self.kind} {self.match} {self.other}, "
                f"{content(self.item)}")


class Store(Place):
    def __init__(self, direction, size):
        super().__init__(direction)
        self.size = size
        self.queue = deque()

    def offered(self):
        return self.queue[0] if self.queue else None

    def accepts(self, kind):
        return len(self.queue) < self.size

    def put(self, item):
        self.queue.append(item)

    def take(self, direction):
        self.queue.popleft()

    def held(self):
        return list(self.queue)

    def symbol(self):
        return "#"

    def describe(self):
        text = f"store {self.direction}, {len(self.queue)} of {self.size}"
        if self.queue:
            text += ": " + ", ".join(str(i) for i in self.queue)
        return text


class Machine(Place):
    def __init__(self, direction, name, recipe):
        super().__init__(direction)
        self.name = name
        self.recipe = recipe
        self.pieces = []         # collected for the next item
        self.working = []        # being worked on
        self.left = 0            # ticks left; 0 means not working
        self.made = 0
        self.busy = 0

    def accepts(self, kind):
        have = sum(1 for p in self.pieces if p.kind == kind)
        return have < self.recipe.needs[kind]

    def put(self, item):
        self.pieces.append(item)

    def held(self):
        finished = [self.item] if self.item else []
        return self.working + self.pieces + finished

    def symbol(self):
        return "&"

    def describe(self):
        state = f"working, {self.left} left" if self.left else "idle"
        text = f"machine {self.direction}, {self.name}, {state}"
        if self.pieces:
            text += ", pieces: " + ", ".join(str(i) for i in self.pieces)
        if self.item:
            text += f", finished: {self.item}"
        return text


class Bin(Place):
    turnable = False
    word = "bin"

    def __init__(self, kinds):
        super().__init__()
        self.kinds = set(kinds)
        self.counts = Counter()
        self.total_time = 0

    def outputs(self, kind):
        return ()

    def offered(self):
        return None

    def accepts(self, kind):
        return not self.kinds or kind in self.kinds

    def held(self):
        return []

    def symbol(self):
        return "o"

    def describe(self):
        kinds = " ".join(sorted(self.kinds)) or "all kinds"
        text = f"bin for {kinds}, {sum(self.counts.values())} items"
        if self.counts:
            text += ": " + ", ".join(
                f"{k} {n}" for k, n in sorted(self.counts.items()))
        return text


# ----------------------------------------------------------------------- floor

class Floor:
    def __init__(self, width, height, out, log):
        self.width = width
        self.height = height
        self.out = out
        self.log_enabled = log       # callable giving the state of the log
        self.places = {}
        self.items = []
        self.time = 0
        self.in_bins = Counter()

    def on_floor(self, pos):
        return 1 <= pos[0] <= self.width and 1 <= pos[1] <= self.height

    def sorted_places(self, cls=Place):
        return [(pos, self.places[pos])
                for pos in sorted(self.places, key=reading_order)
                if isinstance(self.places[pos], cls)]

    def log(self, message):
        if self.log_enabled():
            self.out.append(f"{self.time}: {message}")

    def new_item(self, kind, pos, pieces=()):
        item = Item(len(self.items) + 1, kind, pos, self.time, pieces)
        self.items.append(item)
        return item

    def remove(self, pos):
        for item in self.places.pop(pos).held():
            item.state = ("lost", pos, self.time)

    # -- the tick

    def tick(self, sources, machines):
        self.feed_sources(sources)
        self.work_machines(machines)
        self.move_items()
        self.time += 1

    def feed_sources(self, sources):
        for pos, source in sources:
            if (source.halted(self.time) or self.time % source.every
                    or source.made >= source.count):
                continue
            if source.item:
                source.blocked += 1
                continue
            source.item = self.new_item(source.kind, pos)
            source.made += 1
            self.log(f"item {source.item} made at {at(pos)}")

    def work_machines(self, machines):
        for pos, machine in machines:
            if machine.halted(self.time):
                continue
            recipe = machine.recipe
            if machine.left:
                machine.left -= 1
                machine.busy += 1
                if not machine.left:
                    self.finish(pos, machine)
            elif not machine.item and len(machine.pieces) == sum(
                    recipe.needs.values()):
                machine.working, machine.pieces = machine.pieces, []
                machine.left = recipe.ticks
                self.log(f"machine {at(pos)} starts")

    def finish(self, pos, machine):
        product = self.new_item(machine.recipe.product, pos, machine.working)
        for piece in machine.working:
            piece.state = ("used", product.number)
        numbers = ", ".join(str(p.number) for p in machine.working)
        machine.working = []
        machine.item = product
        machine.made += 1
        self.log(f"item {product} made of {numbers} at {at(pos)}")

    def move_items(self):
        """Move items in rounds through the places in reading order.

        A place that could not give can only do so later after one of its
        neighbours has given an item, so only those are looked at again.
        """
        current = [reading_order(pos) for pos, place in self.places.items()
                   if place.offered()]
        heapq.heapify(current)
        while current:
            queued = set(current)
            following = set()
            while current:
                key = heapq.heappop(current)
                pos = (key[1], key[0])
                if not self.try_give(pos):
                    continue
                for direction in DIRECTIONS:
                    other = neighbour(pos, direction)
                    place = self.places.get(other)
                    if not place or not place.offered():
                        continue
                    if place.gave_tick == self.time:
                        continue
                    other_key = reading_order(other)
                    if other_key < key:
                        following.add(other_key)
                    elif other_key not in queued:
                        queued.add(other_key)
                        heapq.heappush(current, other_key)
            current = list(following)
            heapq.heapify(current)

    def try_give(self, pos):
        place = self.places[pos]
        item = place.offered()
        if (not item or item.moved_tick == self.time
                or place.gave_tick == self.time or place.halted(self.time)):
            return False
        for direction in place.targets(item):
            target_pos = neighbour(pos, direction)
            target = self.places.get(target_pos)
            if (target and not target.halted(self.time)
                    and target.accepts(item.kind)):
                place.take(direction)
                place.gave_tick = self.time
                self.deliver(item, target_pos, target)
                return True
        return False

    def deliver(self, item, pos, target):
        item.moves += 1
        item.moved_tick = item.arrived = self.time
        if isinstance(target, Bin):
            item.state = ("bin", pos, self.time)
            target.counts[item.kind] += 1
            target.total_time += self.time - item.made_time
            self.in_bins[item.kind] += 1
            self.log(f"item {item} into bin {at(pos)}")
        else:
            item.state = ("at", pos)
            target.put(item)

    def run(self, ticks, stop=lambda: False):
        sources = self.sorted_places(Source)
        machines = self.sorted_places(Machine)
        for _ in range(ticks):
            self.tick(sources, machines)
            if stop():
                break

    # -- questions

    def picture(self):
        rows = []
        for y in range(1, self.height + 1):
            rows.append("".join(
                self.places[x, y].symbol() if (x, y) in self.places else "."
                for x in range(1, self.width + 1)))
        return rows

    def history(self, item):
        """Lines about an item and all the pieces it was made of."""
        lines = []
        stack = [(0, item)]
        while stack:
            depth, current = stack.pop()
            state = current.state
            if state[0] == "at":
                where = f"at {at(state[1])}"
            elif state[0] == "bin":
                where = f"in bin {at(state[1])} since {state[2]}"
            elif state[0] == "used":
                where = f"used in item {state[1]}"
            else:
                where = f"lost at {at(state[1])} at {state[2]}"
            lines.append(
                f"{'  ' * depth}item {current}: made at {at(current.made_at)} "
                f"at {current.made_time}, {current.moves} moves, {where}")
            stack.extend((depth + 1, p) for p in reversed(current.pieces))
        return lines

    def ways(self, start, kind):
        """Sorted (moves, reading order) of all ends an item can reach."""
        ends = {}
        seen = set()
        queue = deque([(start, 0)])
        while queue:
            pos, moves = queue.popleft()
            for direction in self.places[pos].outputs(kind):
                other = neighbour(pos, direction)
                place = self.places.get(other)
                if place is None or isinstance(place, Source):
                    continue
                if isinstance(place, (Bin, Machine)):
                    if isinstance(place, Bin):
                        wanted = place.accepts(kind)
                    else:
                        wanted = place.recipe.needs[kind] > 0
                    if wanted:
                        ends.setdefault(other, moves + 1)
                elif other not in seen:
                    seen.add(other)
                    queue.append((other, moves + 1))
        return sorted((m, reading_order(p)) for p, m in ends.items())

    def circles(self):
        """Strongly connected groups of passing places (Tarjan, iterative)."""
        passing = {p: place for p, place in self.places.items()
                   if not isinstance(place, (Source, Machine, Bin))}

        def successors(pos):
            place = passing[pos]
            directions = (place.all_outputs() if isinstance(place, Sorter)
                          else place.outputs(None))
            return iter([n for n in (neighbour(pos, d) for d in directions)
                         if n in passing])

        index, low, stack, on_stack, result = {}, {}, [], set(), []

        def visit(pos):
            index[pos] = low[pos] = len(index)
            stack.append(pos)
            on_stack.add(pos)

        for root in passing:
            if root in index:
                continue
            visit(root)
            work = [(root, successors(root))]
            while work:
                pos, rest = work[-1]
                for other in rest:
                    if other not in index:
                        visit(other)
                        work.append((other, successors(other)))
                        break
                    if other in on_stack:
                        low[pos] = min(low[pos], index[other])
                else:
                    work.pop()
                    if work:
                        parent = work[-1][0]
                        low[parent] = min(low[parent], low[pos])
                    if low[pos] == index[pos]:
                        group = []
                        while not group or group[-1] != pos:
                            group.append(stack.pop())
                            on_stack.discard(group[-1])
                        if len(group) > 1:
                            result.append(sorted(group, key=reading_order))
        return sorted(result, key=lambda g: reading_order(g[0]))

    def report(self):
        states = Counter(item.state[0] for item in self.items)
        lines = [f"time {self.time}, {len(self.items)} items: "
                 f"{states['bin']} in bins, {states['used']} used, "
                 f"{states['lost']} lost, {states['at']} on the floor"]
        made = Counter(item.kind for item in self.items)
        for kind in sorted(made):
            lines.append(
                f"{kind}: {made[kind]} made, {self.in_bins[kind]} in bins")
        for pos, s in self.sorted_places(Source):
            lines.append(f"source {at(pos)}: {s.made} of {s.count} made, "
                         f"{s.blocked} times blocked")
        for pos, m in self.sorted_places(Machine):
            share = 100 * m.busy // self.time if self.time else 0
            lines.append(f"machine {at(pos)}: {m.made} made, busy {share}%")
        for pos, b in self.sorted_places(Bin):
            count = sum(b.counts.values())
            mean = b.total_time // count if count else "-"
            lines.append(f"bin {at(pos)}: {count} items, mean time {mean}")
        return lines


# -------------------------------------------------------------------- commands

def number(low, high):
    def parse(text):
        if text.isdigit() and low <= int(text) <= high:
            return int(text)
        raise CommandError(f"bad field {text}")
    return parse


def matching(pattern):
    regex = re.compile(pattern)

    def parse(text):
        if regex.fullmatch(text):
            return text
        raise CommandError(f"bad field {text}")
    return parse


XY = number(1, 99)
DIR = matching("|".join(DIRECTIONS))
KIND = matching("[A-Z]")
RECIPE = matching("[a-z][a-z0-9]*")
ON_OFF = matching("on|off")
TICKS = number(1, 9999)


class Command:
    """The form of a command.

    `fields` are the parsers of the fixed fields; `rest` is the parser of
    any further fields, of which there are `low` to `high`.
    `target` says what is required of the cell X,Y in the first two fields.
    """

    def __init__(self, *fields, rest=None, low=0, high=0, target=None,
                 needs_floor=True):
        self.fields = fields
        self.rest = rest
        self.low = low
        self.high = high
        self.target = target
        self.needs_floor = needs_floor

    def parse(self, words):
        extra = len(words) - len(self.fields)
        if not self.low <= extra <= self.high:
            raise CommandError("wrong number of fields")
        parsers = list(self.fields) + [self.rest] * extra
        return [parse(word) for parse, word in zip(parsers, words)]


COMMANDS = {
    "floor": Command(number(1, 60), number(1, 30), needs_floor=False),
    "recipe": Command(RECIPE, number(1, 999), KIND, rest=KIND, low=1, high=6,
                      needs_floor=False),
    "belt": Command(XY, XY, DIR, number(1, 60)),
    "source": Command(XY, XY, DIR, KIND, number(1, 999), number(1, 9999),
                      target="free"),
    "switch": Command(XY, XY, DIR, DIR, target="free"),
    "sorter": Command(XY, XY, KIND, DIR, DIR, target="free"),
    "store": Command(XY, XY, DIR, number(1, 99), target="free"),
    "gate": Command(XY, XY, DIR, target="free"),
    "machine": Command(XY, XY, DIR, RECIPE, target="free"),
    "bin": Command(XY, XY, rest=KIND, high=26, target="free"),
    "remove": Command(XY, XY, target="used"),
    "turn": Command(XY, XY, DIR, target="used"),
    "open": Command(XY, XY, target="used"),
    "close": Command(XY, XY, target="used"),
    "halt": Command(XY, XY, TICKS, target="used"),
    "log": Command(ON_OFF, needs_floor=False),
    "run": Command(number(1, 10000)),
    "until": Command(KIND, number(1, 9999), number(1, 10000)),
    "show": Command(),
    "look": Command(XY, XY, target="used"),
    "item": Command(number(1, 999999)),
    "way": Command(XY, XY, KIND, target="used"),
    "circles": Command(),
    "stuck": Command(number(1, 9999)),
    "report": Command(),
}


class Interpreter:
    def __init__(self, out):
        self.out = out
        self.floor = None
        self.recipes = {}
        self.logging = False

    def say(self, text):
        self.out.append(text)

    def run(self, lines):
        for line_number, line in enumerate(lines, 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.execute(words[0], words[1:])
            except CommandError as error:
                self.say(f"line {line_number}: {error}")

    def execute(self, name, words):
        command = COMMANDS.get(name)
        if command is None:
            raise CommandError(f"unknown command {name}")
        args = command.parse(words)
        if command.needs_floor and self.floor is None:
            raise CommandError("no floor")
        if command.target:
            pos = (args[0], args[1])
            self.check_cell(pos, command.target)
            args = [pos] + args[2:]
        getattr(self, "do_" + name)(*args)

    def check_cell(self, pos, wanted):
        if not self.floor.on_floor(pos):
            raise CommandError(f"{at(pos)} is not on the floor")
        if wanted == "free" and pos in self.floor.places:
            raise CommandError(f"{at(pos)} is taken")
        if wanted == "used" and pos not in self.floor.places:
            raise CommandError(f"nothing at {at(pos)}")

    # -- building

    def do_floor(self, width, height):
        self.floor = Floor(width, height, self.out, lambda: self.logging)

    def do_recipe(self, name, ticks, product, *ingredients):
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(ticks, product, ingredients)

    def build(self, pos, place):
        self.floor.places[pos] = place

    def do_belt(self, x, y, direction, length):
        cells = []
        pos = (x, y)
        for _ in range(length):
            self.check_cell(pos, "free")
            cells.append(pos)
            pos = neighbour(pos, direction)
        for cell in cells:
            self.build(cell, Belt(direction))

    def do_source(self, pos, direction, kind, every, count):
        self.build(pos, Source(direction, kind, every, count))

    def do_switch(self, pos, first, second):
        if first == second:
            raise CommandError("both ways are the same")
        self.build(pos, Switch(first, second))

    def do_sorter(self, pos, kind, first, second):
        if first == second:
            raise CommandError("both ways are the same")
        self.build(pos, Sorter(kind, first, second))

    def do_store(self, pos, direction, size):
        self.build(pos, Store(direction, size))

    def do_gate(self, pos, direction):
        self.build(pos, Gate(direction))

    def do_machine(self, pos, direction, name):
        if name not in self.recipes:
            raise CommandError(f"no recipe {name}")
        self.build(pos, Machine(direction, name, self.recipes[name]))

    def do_bin(self, pos, *kinds):
        self.build(pos, Bin(kinds))

    # -- changing

    def do_remove(self, pos):
        self.floor.remove(pos)

    def do_turn(self, pos, direction):
        place = self.floor.places[pos]
        if not place.turnable:
            raise CommandError(f"a {place.word} cannot turn")
        place.direction = direction

    def set_gate(self, pos, closed):
        place = self.floor.places[pos]
        if not isinstance(place, Gate):
            raise CommandError(f"{at(pos)} is no gate")
        if place.closed == closed:
            state = "closed" if closed else "open"
            raise CommandError(f"gate {at(pos)} is {state} already")
        place.closed = closed

    def do_open(self, pos):
        self.set_gate(pos, False)

    def do_close(self, pos):
        self.set_gate(pos, True)

    def do_halt(self, pos, ticks):
        self.floor.places[pos].halted_until = self.floor.time + ticks

    # -- running

    def do_log(self, state):
        self.logging = state == "on"

    def do_run(self, ticks):
        self.floor.run(ticks)

    def do_until(self, kind, wanted, most):
        in_bins = self.floor.in_bins
        if in_bins[kind] >= wanted:
            raise CommandError(f"{in_bins[kind]} {kind} are in bins already")
        self.floor.run(most, lambda: in_bins[kind] >= wanted)
        prefix = "" if in_bins[kind] >= wanted else "only "
        self.say(f"{prefix}{in_bins[kind]} {kind} in bins at {self.floor.time}")

    # -- questions

    def do_show(self):
        self.say(f"time {self.floor.time}")
        self.out.extend(self.floor.picture())

    def do_look(self, pos):
        place = self.floor.places[pos]
        text = f"{at(pos)}: {place.describe()}"
        if place.halted(self.floor.time):
            text += f", halted until {place.halted_until}"
        self.say(text)

    def do_item(self, item_number):
        if item_number > len(self.floor.items):
            raise CommandError(f"no item {item_number}")
        self.out.extend(self.floor.history(self.floor.items[item_number - 1]))

    def do_way(self, pos, kind):
        ends = self.floor.ways(pos, kind)
        for moves, (y, x) in ends:
            what = ("bin" if isinstance(self.floor.places[x, y], Bin)
                    else "machine")
            self.say(f"to {what} {x},{y}: {moves} moves")
        if not ends:
            self.say(f"{kind} goes nowhere")

    def do_circles(self):
        circles = self.floor.circles()
        for group in circles:
            cells = " ".join(at(p) for p in group)
            self.say(f"circle of {len(group)}: {cells}")
        if not circles:
            self.say("no circles")

    def do_stuck(self, limit):
        found = False
        for item in self.floor.items:
            if item.state[0] != "at":
                continue
            ticks = max(self.floor.time - item.arrived - 1, 0)
            if ticks >= limit:
                found = True
                self.say(f"item {item} at {at(item.state[1])} for {ticks} ticks")
        if not found:
            self.say("nothing is stuck")

    def do_report(self):
        self.out.extend(self.floor.report())


class Output(list):
    """Collects lines and writes them out in larger portions."""

    def append(self, line):
        super().append(line)
        if len(self) >= 10000:
            self.flush()

    def extend(self, lines):
        for line in lines:
            self.append(line)

    def flush(self):
        sys.stdout.write("".join(line + "\n" for line in self))
        self.clear()


def main():
    out = Output()
    Interpreter(out).run(sys.stdin.read().split("\n"))
    out.flush()


if __name__ == "__main__":
    main()
