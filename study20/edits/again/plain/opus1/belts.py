"""A simulation of a factory floor on which items move from place to place."""
import heapq
import sys
from collections import deque

DIRS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
BELT_SYMBOLS = {"north": "^", "east": ">", "south": "v", "west": "<"}


class CommandError(Exception):
    pass


class Item:
    def __init__(self, number, kind, cell, time, pieces):
        self.number = number
        self.kind = kind
        self.made_at = cell
        self.made_time = time
        self.pieces = pieces
        self.moves = 0
        self.state = "at"      # "at", "bin", "used" or "lost"
        self.cell = cell       # where it is, or where it was binned or lost
        self.time = time       # when it came there, or was binned or lost
        self.used_in = 0
        self.moved_at = -1

    def label(self):
        return f"{self.number} ({self.kind})"


class Place:
    """One cell of the floor. Subclasses say how they hold and give items."""

    word = ""
    can_turn = True

    def __init__(self, cell, direction):
        self.cell = cell
        self.direction = direction
        self.halted_until = 0
        self.gave_at = -1

    def offer(self):
        """The item that could be given now, or None."""
        return None

    def directions(self, kind):
        """The directions in which an item of this kind could be given."""
        return [self.direction]

    def all_directions(self):
        return [self.direction]

    def target_cell(self, direction):
        """The cell to which it gives an item in this direction."""
        return neighbour(self.cell, direction)

    def feeding_cells(self):
        """The cells from which an item could be given to this place."""
        return [neighbour(self.cell, direction) for direction in DIRS]

    def built_together(self):
        """The places that are removed if this one is removed."""
        return [self]

    def takes(self, item):
        return False

    def receive(self, item):
        pass

    def release(self, direction):
        """Remove the offered item, which was given in this direction."""

    def held(self):
        """The items that are lost if the place is removed."""
        return []

    def symbol(self):
        return "."

    def describe(self):
        return ""


class Holder(Place):
    """A place with room for one item."""

    def __init__(self, cell, direction):
        super().__init__(cell, direction)
        self.item = None

    def offer(self):
        return self.item

    def takes(self, item):
        return self.item is None

    def receive(self, item):
        self.item = item

    def release(self, direction):
        self.item = None

    def held(self):
        if self.item is None:
            return []
        return [self.item]

    def content(self):
        if self.item is None:
            return "empty"
        return f"item {self.item.label()}"

    def shown_as(self, symbol):
        if self.item is None:
            return symbol
        return self.item.kind


class Belt(Holder):
    word = "belt"

    def symbol(self):
        return self.shown_as(BELT_SYMBOLS[self.direction])

    def describe(self):
        return f"belt {self.direction}, {self.content()}"


class TunnelPart(Holder):
    """The entrance or the end of a tunnel; "other" is the opposite part."""

    word = "tunnel"
    can_turn = False

    def __init__(self, cell, direction):
        super().__init__(cell, direction)
        self.other = None

    def built_together(self):
        return [self, self.other]


class TunnelEntrance(TunnelPart):
    def __init__(self, cell, direction, end):
        super().__init__(cell, direction)
        self.other = end
        end.other = self

    def target_cell(self, direction):
        return self.other.cell

    def symbol(self):
        return self.shown_as("(")

    def describe(self):
        return f"tunnel {self.direction} to {show_cell(self.other.cell)}, {self.content()}"


class TunnelEnd(TunnelPart):
    def feeding_cells(self):
        return super().feeding_cells() + [self.other.cell]

    def symbol(self):
        return self.shown_as(")")

    def describe(self):
        return f"tunnel end {self.direction} from {show_cell(self.other.cell)}, {self.content()}"


class Gate(Holder):
    word = "gate"

    def __init__(self, cell, direction):
        super().__init__(cell, direction)
        self.is_open = True

    def offer(self):
        if self.is_open:
            return self.item
        return None

    def symbol(self):
        return self.shown_as("|" if self.is_open else "=")

    def describe(self):
        state = "open" if self.is_open else "closed"
        return f"gate {self.direction}, {state}, {self.content()}"


class Switch(Holder):
    word = "switch"
    can_turn = False

    def __init__(self, cell, first, second):
        super().__init__(cell, first)
        self.ways = [first, second]
        self.turn = 0

    def directions(self, kind):
        return [self.ways[self.turn], self.ways[1 - self.turn]]

    def all_directions(self):
        return self.ways

    def release(self, direction):
        self.item = None
        self.turn = 1 - self.ways.index(direction)

    def symbol(self):
        return self.shown_as("%")

    def describe(self):
        first, second = self.ways
        return f"switch {first} {second}, next {self.ways[self.turn]}, {self.content()}"


class Sorter(Holder):
    word = "sorter"
    can_turn = False

    def __init__(self, cell, kind, first, second):
        super().__init__(cell, first)
        self.kind = kind
        self.first = first
        self.second = second

    def directions(self, kind):
        return [self.first if kind == self.kind else self.second]

    def all_directions(self):
        return [self.first, self.second]

    def symbol(self):
        return self.shown_as("?")

    def describe(self):
        return f"sorter {self.kind} {self.first} {self.second}, {self.content()}"


class Source(Holder):
    word = "source"

    def __init__(self, cell, direction, kind, every, count):
        super().__init__(cell, direction)
        self.kind = kind
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0

    def takes(self, item):
        return False

    def symbol(self):
        return "*"

    def describe(self):
        return (f"source {self.direction}, {self.kind} every {self.every}, "
                f"{self.made} of {self.count} made, {self.content()}")


class Store(Place):
    word = "store"

    def __init__(self, cell, direction, size, last_first):
        super().__init__(cell, direction)
        self.size = size
        self.last_first = last_first
        self.items = deque()

    def offer(self):
        if self.items:
            return self.items[-1 if self.last_first else 0]
        return None

    def takes(self, item):
        return len(self.items) < self.size

    def receive(self, item):
        self.items.append(item)

    def release(self, direction):
        if self.last_first:
            self.items.pop()
        else:
            self.items.popleft()

    def held(self):
        return list(self.items)

    def symbol(self):
        return "#"

    def describe(self):
        order = " last" if self.last_first else ""
        text = f"store {self.direction}{order}, {len(self.items)} of {self.size}"
        if self.items:
            text += ": " + ", ".join([item.label() for item in self.items])
        return text


class Recipe:
    def __init__(self, name, ticks, product, inputs):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.inputs = inputs
        self.needed = {}
        for kind in inputs:
            self.needed[kind] = self.needed.get(kind, 0) + 1


class Machine(Place):
    word = "machine"

    def __init__(self, cell, direction, recipe):
        super().__init__(cell, direction)
        self.recipe = recipe
        self.pieces = []       # for the next item
        self.in_work = []
        self.left = 0          # ticks left; 0 if it is not working
        self.finished = None
        self.made = 0
        self.busy = 0
        self.service_every = 0  # items between two rests; 0 without service
        self.rest_ticks = 0
        self.until_rest = 0     # items to finish before the next rest
        self.rests = 0

    def set_service(self, every, ticks):
        self.service_every = every
        self.rest_ticks = ticks
        self.until_rest = every

    def needs_rest(self):
        return self.service_every > 0 and self.until_rest == 0

    def rest(self, start):
        self.halted_until = start + self.rest_ticks
        self.until_rest = self.service_every
        self.rests += 1

    def finish(self, item):
        self.in_work = []
        self.finished = item
        self.made += 1
        if self.service_every > 0:
            self.until_rest -= 1

    def offer(self):
        return self.finished

    def takes(self, item):
        have = 0
        for piece in self.pieces:
            if piece.kind == item.kind:
                have += 1
        return have < self.recipe.needed.get(item.kind, 0)

    def receive(self, item):
        self.pieces.append(item)

    def release(self, direction):
        self.finished = None

    def held(self):
        items = self.in_work + self.pieces
        if self.finished is not None:
            items.append(self.finished)
        return items

    def symbol(self):
        return "&"

    def describe(self):
        text = f"machine {self.direction}, {self.recipe.name}, "
        if self.left > 0:
            text += f"working, {self.left} left"
        else:
            text += "idle"
        if self.pieces:
            text += ", pieces: " + ", ".join([piece.label() for piece in self.pieces])
        if self.finished is not None:
            text += f", finished: {self.finished.label()}"
        if self.service_every > 0:
            text += f", rests after {self.until_rest} more"
        return text


class Bin(Place):
    word = "bin"
    can_turn = False

    def __init__(self, cell, kinds):
        super().__init__(cell, "north")
        self.kinds = kinds
        self.items = []

    def directions(self, kind):
        return []

    def all_directions(self):
        return []

    def takes(self, item):
        return self.accepts(item.kind)

    def accepts(self, kind):
        return not self.kinds or kind in self.kinds

    def receive(self, item):
        self.items.append(item)

    def symbol(self):
        return "o"

    def describe(self):
        if self.kinds:
            wanted = " ".join(sorted(set(self.kinds)))
        else:
            wanted = "all kinds"
        text = f"bin for {wanted}, {len(self.items)} items"
        counts = {}
        for item in self.items:
            counts[item.kind] = counts.get(item.kind, 0) + 1
        if counts:
            text += ": " + ", ".join([f"{kind} {counts[kind]}" for kind in sorted(counts)])
        return text


def show_cell(cell):
    return f"{cell[1]},{cell[0]}"


def neighbour(cell, direction):
    """The next cell; cells are (row, column), so that they sort in reading order."""
    dx, dy = DIRS[direction]
    return (cell[0] + dy, cell[1] + dx)


class Floor:
    def __init__(self, width, height, output):
        self.width = width
        self.height = height
        self.output = output
        self.places = {}
        self.items = []
        self.time = 0
        self.binned = {}
        self.log = False

    def emit(self, text):
        self.output.append(text)

    def has_cell(self, cell):
        return 1 <= cell[0] <= self.height and 1 <= cell[1] <= self.width

    def ordered(self):
        return [self.places[cell] for cell in sorted(self.places)]

    def new_item(self, kind, cell, pieces):
        item = Item(len(self.items) + 1, kind, cell, self.time, pieces)
        self.items.append(item)
        return item

    # ---- one tick

    def tick(self):
        places = self.ordered()
        active = [place for place in places if place.halted_until <= self.time]
        for place in active:
            if isinstance(place, Source):
                self.work_source(place)
        for place in active:
            if isinstance(place, Machine):
                self.work_machine(place)
        self.move_items(active)
        for place in active:
            if isinstance(place, Machine) and place.needs_rest():
                self.begin_rest(place)
        self.time += 1

    def work_source(self, source):
        if self.time % source.every != 0 or source.made >= source.count:
            return
        if source.item is not None:
            source.blocked += 1
            return
        source.item = self.new_item(source.kind, source.cell, [])
        source.made += 1
        if self.log:
            self.emit(f"{self.time}: item {source.item.label()} made at {show_cell(source.cell)}")

    def work_machine(self, machine):
        recipe = machine.recipe
        if machine.left > 0:
            machine.left -= 1
            machine.busy += 1
            if machine.left == 0:
                self.finish_item(machine)
        elif machine.finished is None and len(machine.pieces) == len(recipe.inputs):
            machine.in_work = machine.pieces
            machine.pieces = []
            machine.left = recipe.ticks
            if self.log:
                self.emit(f"{self.time}: machine {show_cell(machine.cell)} starts")

    def finish_item(self, machine):
        item = self.new_item(machine.recipe.product, machine.cell, machine.in_work)
        for piece in machine.in_work:
            piece.state = "used"
            piece.used_in = item.number
        machine.finish(item)
        if self.log:
            numbers = ", ".join([str(piece.number) for piece in item.pieces])
            self.emit(f"{self.time}: item {item.label()} made of {numbers} at {show_cell(machine.cell)}")

    def begin_rest(self, machine):
        """Let a machine rest from the next tick on."""
        machine.rest(self.time + 1)
        if self.log:
            self.emit(f"{self.time}: machine {show_cell(machine.cell)} "
                      f"rests until {machine.halted_until}")

    def move_items(self, active):
        """Move items in rounds in reading order until nothing moves.

        After the first round only a place that leads to one that has just
        given an item can have become able to give.
        """
        current = [place.cell for place in active if place.offer() is not None]
        while current:
            heapq.heapify(current)
            following = set()
            queued = set(current)
            while current:
                cell = heapq.heappop(current)
                place = self.places[cell]
                if not self.give(place):
                    continue
                for other in place.feeding_cells():
                    if not self.gives_to(other, cell):
                        continue
                    if other < cell:
                        following.add(other)
                    elif other not in queued:
                        queued.add(other)
                        heapq.heappush(current, other)
            current = list(following)

    def gives_to(self, cell, target):
        """Whether the place at cell is waiting to give an item towards target."""
        place = self.places.get(cell)
        if place is None or place.halted_until > self.time or place.gave_at == self.time:
            return False
        item = place.offer()
        if item is None:
            return False
        for direction in place.directions(item.kind):
            if place.target_cell(direction) == target:
                return True
        return False

    def give(self, place):
        item = place.offer()
        if item is None or place.gave_at == self.time or item.moved_at == self.time:
            return False
        for direction in place.directions(item.kind):
            target = self.places.get(place.target_cell(direction))
            if target is None or target.halted_until > self.time or not target.takes(item):
                continue
            place.release(direction)
            place.gave_at = self.time
            self.arrive(item, target)
            return True
        return False

    def arrive(self, item, target):
        item.moved_at = self.time
        item.moves += 1
        item.cell = target.cell
        item.time = self.time
        target.receive(item)
        if isinstance(target, Bin):
            item.state = "bin"
            self.binned[item.kind] = self.binned.get(item.kind, 0) + 1
            if self.log:
                self.emit(f"{self.time}: item {item.label()} into bin {show_cell(target.cell)}")

    # ---- commands that run or change the floor

    def run(self, ticks):
        for _ in range(ticks):
            self.tick()

    def until(self, kind, wanted, most):
        have = self.binned.get(kind, 0)
        if have >= wanted:
            raise CommandError(f"{have} {kind} are in bins already")
        for _ in range(most):
            self.tick()
            if self.binned.get(kind, 0) >= wanted:
                break
        have = self.binned.get(kind, 0)
        if have >= wanted:
            self.emit(f"{have} {kind} in bins at {self.time}")
        else:
            self.emit(f"only {have} {kind} in bins at {self.time}")

    def remove(self, place):
        for part in place.built_together():
            for item in part.held():
                item.state = "lost"
                item.time = self.time
            del self.places[part.cell]

    # ---- questions

    def show(self):
        self.emit(f"time {self.time}")
        for row in range(1, self.height + 1):
            symbols = []
            for column in range(1, self.width + 1):
                place = self.places.get((row, column))
                symbols.append("." if place is None else place.symbol())
            self.emit("".join(symbols))

    def look(self, place):
        text = f"{show_cell(place.cell)}: {place.describe()}"
        if place.halted_until > self.time:
            text += f", halted until {place.halted_until}"
        self.emit(text)

    def history(self, number):
        if number > len(self.items):
            raise CommandError(f"no item {number}")
        stack = [(self.items[number - 1], 0)]
        while stack:
            item, depth = stack.pop()
            if item.state == "at":
                where = f"at {show_cell(item.cell)}"
            elif item.state == "bin":
                where = f"in bin {show_cell(item.cell)} since {item.time}"
            elif item.state == "used":
                where = f"used in item {item.used_in}"
            else:
                where = f"lost at {show_cell(item.cell)} at {item.time}"
            self.emit(f"{'  ' * depth}item {item.label()}: made at {show_cell(item.made_at)} "
                      f"at {item.made_time}, {item.moves} moves, {where}")
            for piece in reversed(item.pieces):
                stack.append((piece, depth + 1))

    def way(self, start, kind):
        ends = []
        seen = set()
        queue = deque([(start.cell, 0)])
        while queue:
            cell, moves = queue.popleft()
            place = self.places[cell]
            if isinstance(place, Switch):
                directions = place.all_directions()
            else:
                directions = place.directions(kind)
            for direction in directions:
                other = place.target_cell(direction)
                target = self.places.get(other)
                if target is None or other in seen:
                    continue
                seen.add(other)
                if isinstance(target, Bin):
                    if target.accepts(kind):
                        ends.append((moves + 1, other, "bin"))
                elif isinstance(target, Machine):
                    if kind in target.recipe.needed:
                        ends.append((moves + 1, other, "machine"))
                elif not isinstance(target, Source) and other != start.cell:
                    queue.append((other, moves + 1))
        if not ends:
            self.emit(f"{kind} goes nowhere")
        for moves, cell, word in sorted(ends):
            self.emit(f"to {word} {show_cell(cell)}: {moves} moves")

    def circles(self):
        """Print the strongly connected groups of places that only pass items on."""
        forward = {}
        backward = {}
        for cell, place in self.places.items():
            if not isinstance(place, (Source, Machine, Bin)):
                forward[cell] = []
                backward[cell] = []
        for cell in forward:
            place = self.places[cell]
            for direction in place.all_directions():
                other = place.target_cell(direction)
                if other in forward:
                    forward[cell].append(other)
                    backward[other].append(cell)
        found = []
        assigned = set()
        for root in reversed(finishing_order(forward)):
            if root in assigned:
                continue
            assigned.add(root)
            group = [root]
            for cell in group:
                for other in backward[cell]:
                    if other not in assigned:
                        assigned.add(other)
                        group.append(other)
            if len(group) > 1:
                found.append(sorted(group))
        if not found:
            self.emit("no circles")
        for group in sorted(found):
            cells = " ".join([show_cell(cell) for cell in group])
            self.emit(f"circle of {len(group)}: {cells}")

    def stuck(self, limit):
        found = []
        for item in self.items:
            ticks = self.time - 1 - item.time
            if item.state == "at" and ticks >= limit:
                found.append((ticks, item))
        if not found:
            self.emit("nothing is stuck")
        for ticks, item in sorted(found, key=lambda entry: (-entry[0], entry[1].number)):
            self.emit(f"item {item.label()} at {show_cell(item.cell)} for {ticks} ticks")

    def report(self):
        states = {"at": 0, "bin": 0, "used": 0, "lost": 0}
        made = {}
        in_bins = {}
        for item in self.items:
            states[item.state] += 1
            made[item.kind] = made.get(item.kind, 0) + 1
            if item.state == "bin":
                in_bins[item.kind] = in_bins.get(item.kind, 0) + 1
        self.emit(f"time {self.time}, {len(self.items)} items: {states['bin']} in bins, "
                  f"{states['used']} used, {states['lost']} lost, {states['at']} on the floor")
        for kind in sorted(made):
            self.emit(f"{kind}: {made[kind]} made, {in_bins.get(kind, 0)} in bins")
        places = self.ordered()
        for place in places:
            if isinstance(place, Source):
                self.emit(f"source {show_cell(place.cell)}: {place.made} of {place.count} made, "
                          f"{place.blocked} times blocked")
        for place in places:
            if isinstance(place, Machine):
                share = 0 if self.time == 0 else place.busy * 100 // self.time
                rests = f", {place.rests} rests" if place.service_every > 0 else ""
                self.emit(f"machine {show_cell(place.cell)}: {place.made} made, "
                          f"busy {share}%{rests}")
        for place in places:
            if isinstance(place, Bin):
                mean = "-"
                if place.items:
                    total = sum([item.time - item.made_time for item in place.items])
                    mean = str(total // len(place.items))
                self.emit(f"bin {show_cell(place.cell)}: {len(place.items)} items, mean time {mean}")


def finishing_order(graph):
    """The nodes of the graph in the order in which a depth first search leaves them."""
    order = []
    seen = set()
    for root in graph:
        if root in seen:
            continue
        seen.add(root)
        stack = [(root, 0)]
        while stack:
            node, index = stack.pop()
            if index < len(graph[node]):
                stack.append((node, index + 1))
                other = graph[node][index]
                if other not in seen:
                    seen.add(other)
                    stack.append((other, 0))
            else:
                order.append(node)
    return order


# ---------------------------------------------------------------- reading commands

# The form of every command: one letter for the type of each field.
FORMS = {
    "floor": "WH", "recipe": "",  "belt": "xydl", "tunnel": "xydu",
    "source": "xydkec", "switch": "xydd", "sorter": "xykdd",
    "store": "xyds", "gate": "xyd", "machine": "xydr", "bin": "",
    "remove": "xy", "turn": "xyd", "open": "xy", "close": "xy", "halt": "xyt",
    "service": "xyeT",
    "log": "o", "run": "n", "until": "kcn", "show": "", "look": "xy", "item": "i",
    "way": "xyk", "circles": "", "stuck": "c", "report": "",
}
RANGES = {
    "W": (1, 60), "H": (1, 30), "x": (1, 99), "y": (1, 99), "l": (1, 60), "e": (1, 999),
    "c": (1, 9999), "s": (1, 99), "t": (1, 9999), "n": (1, 10000), "i": (1, 999999),
    "T": (1, 999), "u": (2, 20),
}
BUILDING = ("belt", "tunnel", "source", "switch", "sorter", "store", "gate", "machine", "bin")
CHANGING = ("remove", "turn", "open", "close", "halt", "service", "look", "way")


def is_kind(text):
    return len(text) == 1 and "A" <= text <= "Z"


def is_recipe_name(text):
    if not "a" <= text[0] <= "z":
        return False
    for char in text:
        if not ("a" <= char <= "z" or "0" <= char <= "9"):
            return False
    return True


def parse_field(code, text):
    """The value of a field of the given type."""
    if code in RANGES:
        low, high = RANGES[code]
        if text.isdigit() and low <= int(text) <= high:
            return int(text)
    elif code == "d":
        if text in DIRS:
            return text
    elif code == "k":
        if is_kind(text):
            return text
    elif code == "r":
        if is_recipe_name(text):
            return text
    elif code == "o":
        if text in ("on", "off"):
            return text
    elif code == "a":
        if text == "last":
            return text
    raise CommandError(f"bad field {text}")


def parse_command(word, fields):
    if word not in FORMS:
        raise CommandError(f"unknown command {word}")
    form = FORMS[word]
    if word == "recipe":
        if not 4 <= len(fields) <= 9:
            raise CommandError("wrong number of fields")
        form = "rT" + "k" * (len(fields) - 2)
    elif word == "bin":
        if not 2 <= len(fields) <= 28:
            raise CommandError("wrong number of fields")
        form = "xy" + "k" * (len(fields) - 2)
    elif word == "store" and len(fields) == len(form) + 1:
        form += "a"
    elif len(fields) != len(form):
        raise CommandError("wrong number of fields")
    return [parse_field(code, text) for code, text in zip(form, fields)]


class Factory:
    def __init__(self):
        self.output = []
        self.recipes = {}
        self.floor = None
        self.log = False

    def run_line(self, line):
        fields = [field for field in line.split(" ") if field]
        if not fields or fields[0].startswith("#"):
            return
        word = fields[0]
        values = parse_command(word, fields[1:])
        if word == "recipe":
            self.add_recipe(values)
        elif word == "log":
            self.log = values[0] == "on"
            if self.floor is not None:
                self.floor.log = self.log
        elif word == "floor":
            self.floor = Floor(values[0], values[1], self.output)
            self.floor.log = self.log
        else:
            self.floor_command(word, values)

    def add_recipe(self, values):
        name = values[0]
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, values[1], values[2], values[3:])

    def floor_command(self, word, values):
        floor = self.floor
        if floor is None:
            raise CommandError("no floor")
        if word == "belt":
            self.build_belt(values)
        elif word == "tunnel":
            self.build_tunnel(values)
        elif word in BUILDING:
            self.build(word, values)
        elif word in CHANGING:
            self.change(word, values)
        elif word == "run":
            floor.run(values[0])
        elif word == "until":
            floor.until(values[0], values[1], values[2])
        elif word == "show":
            floor.show()
        elif word == "item":
            floor.history(values[0])
        elif word == "circles":
            floor.circles()
        elif word == "stuck":
            floor.stuck(values[0])
        else:
            floor.report()

    def free_cell(self, x, y):
        cell = (y, x)
        if not self.floor.has_cell(cell):
            raise CommandError(f"{x},{y} is not on the floor")
        if cell in self.floor.places:
            raise CommandError(f"{x},{y} is taken")
        return cell

    def build_belt(self, values):
        x, y, direction, length = values
        dx, dy = DIRS[direction]
        cells = []
        for step in range(length):
            cells.append(self.free_cell(x + dx * step, y + dy * step))
        for cell in cells:
            self.floor.places[cell] = Belt(cell, direction)

    def build_tunnel(self, values):
        x, y, direction, length = values
        dx, dy = DIRS[direction]
        start = self.free_cell(x, y)
        end = TunnelEnd(self.free_cell(x + dx * length, y + dy * length), direction)
        self.floor.places[start] = TunnelEntrance(start, direction, end)
        self.floor.places[end.cell] = end

    def build(self, word, values):
        cell = self.free_cell(values[0], values[1])
        rest = values[2:]
        if word == "source":
            place = Source(cell, rest[0], rest[1], rest[2], rest[3])
        elif word == "switch":
            if rest[0] == rest[1]:
                raise CommandError("both ways are the same")
            place = Switch(cell, rest[0], rest[1])
        elif word == "sorter":
            if rest[1] == rest[2]:
                raise CommandError("both ways are the same")
            place = Sorter(cell, rest[0], rest[1], rest[2])
        elif word == "store":
            place = Store(cell, rest[0], rest[1], len(rest) > 2)
        elif word == "gate":
            place = Gate(cell, rest[0])
        elif word == "machine":
            if rest[1] not in self.recipes:
                raise CommandError(f"no recipe {rest[1]}")
            place = Machine(cell, rest[0], self.recipes[rest[1]])
        else:
            place = Bin(cell, rest)
        self.floor.places[cell] = place

    def change(self, word, values):
        floor = self.floor
        x, y = values[0], values[1]
        cell = (y, x)
        if not floor.has_cell(cell):
            raise CommandError(f"{x},{y} is not on the floor")
        if cell not in floor.places:
            raise CommandError(f"nothing at {x},{y}")
        place = floor.places[cell]
        if word == "remove":
            floor.remove(place)
        elif word == "turn":
            if not place.can_turn:
                raise CommandError(f"a {place.word} cannot turn")
            place.direction = values[2]
        elif word in ("open", "close"):
            self.set_gate(place, word == "open")
        elif word == "halt":
            place.halted_until = floor.time + values[2]
        elif word == "service":
            if not isinstance(place, Machine):
                raise CommandError(f"{x},{y} is no machine")
            place.set_service(values[2], values[3])
        elif word == "look":
            floor.look(place)
        else:
            floor.way(place, values[2])

    def set_gate(self, place, is_open):
        where = show_cell(place.cell)
        if not isinstance(place, Gate):
            raise CommandError(f"{where} is no gate")
        if place.is_open == is_open:
            state = "open" if is_open else "closed"
            raise CommandError(f"gate {where} is {state} already")
        place.is_open = is_open


def main():
    factory = Factory()
    lines = sys.stdin.read().split("\n")
    for number, line in enumerate(lines, 1):
        try:
            factory.run_line(line.rstrip("\r"))
        except CommandError as error:
            factory.output.append(f"line {number}: {error}")
    for text in factory.output:
        print(text)


if __name__ == "__main__":
    main()
