"""Simulate a factory floor on which items move from place to place."""
import heapq
import sys
from collections import deque

DIRECTIONS = ("north", "east", "south", "west")
STEP = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
ARROW = {"north": "^", "east": ">", "south": "v", "west": "<"}
ONE_ITEM_KINDS = ("belt", "switch", "sorter", "gate", "tunnel", "tunnel end")


class CommandError(Exception):
    pass


class Recipe:
    def __init__(self, name, ticks, made, inputs):
        self.name = name
        self.ticks = ticks
        self.made = made
        self.inputs = inputs
        self.needed = {}
        for kind in inputs:
            self.needed[kind] = self.needed.get(kind, 0) + 1


class Item:
    def __init__(self, number, kind, x, y, time, pieces):
        self.number = number
        self.kind = kind
        self.made_x = x
        self.made_y = y
        self.made_time = time
        self.pieces = pieces  # numbers of the items it was made of
        self.moves = 0
        self.state = "at"  # "at", "bin", "used" or "lost"
        self.x = x
        self.y = y
        self.since = time  # when it came to its place, or into the bin
        self.used_in = 0

    def label(self):
        return f"{self.number} ({self.kind})"


class Place:
    def __init__(self, kind, x, y, direction):
        self.kind = kind
        self.x = x
        self.y = y
        self.direction = direction
        self.halted_until = 0
        self.items = []  # the item of a one-item place or a source, or a store's queue
        # source
        self.item_kind = ""  # also the kind of a sorter
        self.every = 1
        self.count = 0
        self.made = 0
        self.blocked = 0
        # switch and sorter
        self.second = ""
        self.turn = 0
        # store
        self.size = 0
        self.last_first = False  # gives the item that came last
        # tunnel and tunnel end: the other one of the two
        self.partner = None
        # gate
        self.is_open = True
        # machine
        self.recipe = None
        self.pieces = []  # pieces for the next item
        self.working = []  # pieces of the item being made
        self.left = 0
        self.finished = None
        self.busy = 0
        self.service_every = 0  # 0 without service
        self.service_ticks = 0
        self.service_left = 0  # items to finish before the next rest
        self.rests = 0
        # bin
        self.accepted = []  # no kinds means all kinds
        self.contents = {}
        self.total = 0
        self.total_time = 0

    def exits(self, kind):
        """The directions in which an item of this kind can be given."""
        if self.kind == "switch":
            return [self.direction, self.second]
        if self.kind == "sorter":
            return [self.direction if kind == self.item_kind else self.second]
        if self.kind == "bin":
            return []
        return [self.direction]

    def all_exits(self):
        if self.kind in ("switch", "sorter"):
            return [self.direction, self.second]
        return self.exits("")

    def offered(self):
        """The item that this place would give now, or None."""
        if self.kind == "machine":
            return self.finished
        if self.kind == "gate" and not self.is_open:
            return None
        if self.items:
            return self.items[-1] if self.last_first else self.items[0]
        return None

    def take_offered(self):
        """Take the offered item out of the place."""
        if self.kind == "machine":
            self.finished = None
        elif self.last_first:
            self.items.pop()
        else:
            self.items.pop(0)

    def accepts(self, kind):
        if self.kind in ONE_ITEM_KINDS:
            return not self.items
        if self.kind == "store":
            return len(self.items) < self.size
        if self.kind == "machine":
            have = len([i for i in self.pieces if i.kind == kind])
            return have < self.recipe.needed.get(kind, 0)
        if self.kind == "bin":
            return not self.accepted or kind in self.accepted
        return False


class Factory:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.time = 0
        self.places = {}
        self.items = []
        self.kind_in_bins = {}
        self.ordered = []
        self.ordered_valid = True

    def on_floor(self, x, y):
        return 1 <= x <= self.width and 1 <= y <= self.height

    def key(self, x, y):
        return (y - 1) * self.width + (x - 1)

    def get(self, x, y):
        if not self.on_floor(x, y):
            return None
        return self.places.get(self.key(x, y))

    def neighbour(self, place, direction):
        dx, dy = STEP[direction]
        return self.get(place.x + dx, place.y + dy)

    def target(self, place, direction):
        """The place to which this one gives in one of its directions."""
        if place.kind == "tunnel":
            return place.partner
        return self.neighbour(place, direction)

    def add(self, place):
        self.places[self.key(place.x, place.y)] = place
        self.ordered_valid = False

    def reading_order(self):
        if not self.ordered_valid:
            self.ordered = [self.places[k] for k in sorted(self.places)]
            self.ordered_valid = True
        return self.ordered

    def remove(self, place):
        lost = list(place.items) + place.pieces + place.working
        if place.finished is not None:
            lost.append(place.finished)
        if place.kind != "bin":
            for item in lost:
                item.state = "lost"
                item.since = self.time
        del self.places[self.key(place.x, place.y)]
        self.ordered_valid = False

    def new_item(self, kind, place, pieces):
        item = Item(len(self.items) + 1, kind, place.x, place.y, self.time, pieces)
        self.items.append(item)
        return item


class Simulator:
    def __init__(self):
        self.factory = None
        self.recipes = {}
        self.logging = False
        self.output = []

    def emit(self, line):
        self.output.append(line)

    def log(self, text):
        if self.logging:
            self.emit(f"{self.factory.time}: {text}")

    # ------------------------------------------------------------ one tick

    def tick(self):
        factory = self.factory
        places = factory.reading_order()
        time = factory.time
        resting = []
        for place in places:
            if place.kind == "source" and time >= place.halted_until:
                self.run_source(place)
        for place in places:
            if place.kind == "machine" and time >= place.halted_until:
                self.run_machine(place)
                if place.service_every and place.service_left == 0:
                    resting.append(place)
        self.move_items()
        for place in resting:
            self.rest(place)
        factory.time += 1

    def run_source(self, place):
        if self.factory.time % place.every != 0 or place.made >= place.count:
            return
        if place.items:
            place.blocked += 1
            return
        item = self.factory.new_item(place.item_kind, place, [])
        place.items.append(item)
        place.made += 1
        self.log(f"item {item.label()} made at {place.x},{place.y}")

    def run_machine(self, place):
        recipe = place.recipe
        if place.working:
            place.left -= 1
            place.busy += 1
            if place.left == 0:
                numbers = [piece.number for piece in place.working]
                item = self.factory.new_item(recipe.made, place, numbers)
                for piece in place.working:
                    piece.state = "used"
                    piece.used_in = item.number
                place.working = []
                place.finished = item
                place.made += 1
                if place.service_every:
                    place.service_left -= 1
                listed = ", ".join([str(n) for n in numbers])
                self.log(f"item {item.label()} made of {listed} at {place.x},{place.y}")
        elif place.finished is None and len(place.pieces) == len(recipe.inputs):
            place.working = place.pieces
            place.pieces = []
            place.left = recipe.ticks
            self.log(f"machine {place.x},{place.y} starts")

    def rest(self, place):
        """Halt a machine for its service, beginning after this tick."""
        place.halted_until = self.factory.time + 1 + place.service_ticks
        place.service_left = place.service_every
        place.rests += 1
        self.log(f"machine {place.x},{place.y} rests until {place.halted_until}")

    def movable_item(self, place):
        """The item that this place offers, if it has not moved in this tick."""
        item = place.offered()
        if item is not None and item.moves and item.since == self.factory.time:
            return None
        return item

    def move_items(self):
        """Move items in reading order, round after round, until nothing moves.

        A place that could not give its item is looked at again only when a
        neighbour, or the end of its tunnel, has given one, which is the only
        way to make room.
        """
        factory = self.factory
        time = factory.time
        queue = []
        for place in factory.reading_order():
            if time < place.halted_until:
                continue
            if self.movable_item(place) is not None:
                queue.append((0, factory.key(place.x, place.y)))
        heapq.heapify(queue)
        waiting = set()
        while queue:
            turn, key = heapq.heappop(queue)
            place = factory.places[key]
            if not self.give(place):
                waiting.add(key)
                continue
            others = [factory.neighbour(place, direction) for direction in DIRECTIONS]
            if place.kind == "tunnel end":
                others.append(place.partner)
            for other in others:
                if other is None:
                    continue
                other_key = factory.key(other.x, other.y)
                if other_key in waiting:
                    waiting.remove(other_key)
                    next_turn = turn if other_key > key else turn + 1
                    heapq.heappush(queue, (next_turn, other_key))

    def give(self, place):
        """Give one item to a neighbour, if one can take it."""
        factory = self.factory
        item = self.movable_item(place)
        if item is None:
            return False
        exits = place.exits(item.kind)
        if place.kind == "switch" and place.turn == 1:
            exits = [exits[1], exits[0]]
        for direction in exits:
            target = factory.target(place, direction)
            if target is None or factory.time < target.halted_until:
                continue
            if not target.accepts(item.kind):
                continue
            place.take_offered()
            if place.kind == "switch":
                place.turn = 1 if direction == place.direction else 0
            self.receive(target, item)
            return True
        return False

    def receive(self, target, item):
        factory = self.factory
        item.moves += 1
        item.x = target.x
        item.y = target.y
        item.since = factory.time
        if target.kind == "bin":
            item.state = "bin"
            target.contents[item.kind] = target.contents.get(item.kind, 0) + 1
            target.total += 1
            target.total_time += factory.time - item.made_time
            factory.kind_in_bins[item.kind] = factory.kind_in_bins.get(item.kind, 0) + 1
            self.log(f"item {item.label()} into bin {target.x},{target.y}")
        elif target.kind == "machine":
            target.pieces.append(item)
        else:
            target.items.append(item)

    # ------------------------------------------------------------ building

    def check_free(self, x, y):
        if not self.factory.on_floor(x, y):
            raise CommandError(f"{x},{y} is not on the floor")
        if self.factory.get(x, y) is not None:
            raise CommandError(f"{x},{y} is taken")

    def existing(self, x, y):
        if not self.factory.on_floor(x, y):
            raise CommandError(f"{x},{y} is not on the floor")
        place = self.factory.get(x, y)
        if place is None:
            raise CommandError(f"nothing at {x},{y}")
        return place

    def build(self, command, x, y, fields):
        if command == "belt":
            self.build_belt(x, y, fields[0], int(fields[1]))
            return
        if command == "tunnel":
            self.build_tunnel(x, y, fields[0], int(fields[1]))
            return
        self.check_free(x, y)
        if command == "source":
            place = Place("source", x, y, fields[0])
            place.item_kind = fields[1]
            place.every = int(fields[2])
            place.count = int(fields[3])
        elif command == "switch":
            if fields[0] == fields[1]:
                raise CommandError("both ways are the same")
            place = Place("switch", x, y, fields[0])
            place.second = fields[1]
        elif command == "sorter":
            if fields[1] == fields[2]:
                raise CommandError("both ways are the same")
            place = Place("sorter", x, y, fields[1])
            place.item_kind = fields[0]
            place.second = fields[2]
        elif command == "store":
            place = Place("store", x, y, fields[0])
            place.size = int(fields[1])
            place.last_first = len(fields) > 2
        elif command == "gate":
            place = Place("gate", x, y, fields[0])
        elif command == "machine":
            if fields[1] not in self.recipes:
                raise CommandError(f"no recipe {fields[1]}")
            place = Place("machine", x, y, fields[0])
            place.recipe = self.recipes[fields[1]]
        else:
            place = Place("bin", x, y, "")
            place.accepted = sorted(set(fields))
        self.factory.add(place)

    def build_belt(self, x, y, direction, length):
        dx, dy = STEP[direction]
        cells = [(x + dx * i, y + dy * i) for i in range(length)]
        for cx, cy in cells:
            self.check_free(cx, cy)
        for cx, cy in cells:
            self.factory.add(Place("belt", cx, cy, direction))

    def build_tunnel(self, x, y, direction, length):
        dx, dy = STEP[direction]
        end_x = x + dx * length
        end_y = y + dy * length
        self.check_free(x, y)
        self.check_free(end_x, end_y)
        entrance = Place("tunnel", x, y, direction)
        end = Place("tunnel end", end_x, end_y, direction)
        entrance.partner = end
        end.partner = entrance
        self.factory.add(entrance)
        self.factory.add(end)

    # ------------------------------------------------------------ changing

    def change(self, command, x, y, fields):
        place = self.existing(x, y)
        if command == "remove":
            self.factory.remove(place)
            if place.partner is not None:
                self.factory.remove(place.partner)
        elif command == "turn":
            if place.kind in ("switch", "sorter", "bin"):
                raise CommandError(f"a {place.kind} cannot turn")
            if place.partner is not None:
                raise CommandError("a tunnel cannot turn")
            place.direction = fields[0]
        elif command == "halt":
            place.halted_until = self.factory.time + int(fields[0])
        elif command == "service":
            if place.kind != "machine":
                raise CommandError(f"{x},{y} is no machine")
            place.service_every = int(fields[0])
            place.service_ticks = int(fields[1])
            place.service_left = place.service_every
        else:
            if place.kind != "gate":
                raise CommandError(f"{x},{y} is no gate")
            opening = command == "open"
            if place.is_open == opening:
                state = "open" if opening else "closed"
                raise CommandError(f"gate {x},{y} is {state} already")
            place.is_open = opening

    # ------------------------------------------------------------ running

    def run(self, ticks):
        for _ in range(ticks):
            self.tick()

    def until(self, kind, wanted, most):
        factory = self.factory
        have = factory.kind_in_bins.get(kind, 0)
        if have >= wanted:
            raise CommandError(f"{have} {kind} are in bins already")
        for _ in range(most):
            self.tick()
            if factory.kind_in_bins.get(kind, 0) >= wanted:
                break
        have = factory.kind_in_bins.get(kind, 0)
        prefix = "" if have >= wanted else "only "
        self.emit(f"{prefix}{have} {kind} in bins at {factory.time}")

    # ------------------------------------------------------------ looking

    def symbol(self, place):
        if place is None:
            return "."
        if place.kind in ONE_ITEM_KINDS and place.items:
            return place.items[0].kind
        if place.kind == "belt":
            return ARROW[place.direction]
        if place.kind == "gate":
            return "|" if place.is_open else "="
        symbols = {"switch": "%", "sorter": "?", "source": "*", "store": "#",
                   "machine": "&", "bin": "o", "tunnel": "(", "tunnel end": ")"}
        return symbols[place.kind]

    def show(self):
        factory = self.factory
        self.emit(f"time {factory.time}")
        for y in range(1, factory.height + 1):
            self.emit("".join([self.symbol(factory.get(x, y))
                               for x in range(1, factory.width + 1)]))

    def describe(self, place):
        content = "item " + place.items[0].label() if place.items else "empty"
        if place.kind == "belt":
            return f"belt {place.direction}, {content}"
        if place.kind == "source":
            return (f"source {place.direction}, {place.item_kind} every {place.every}, "
                    f"{place.made} of {place.count} made, {content}")
        if place.kind == "switch":
            turn = place.direction if place.turn == 0 else place.second
            return f"switch {place.direction} {place.second}, next {turn}, {content}"
        if place.kind == "sorter":
            return f"sorter {place.item_kind} {place.direction} {place.second}, {content}"
        if place.kind == "store":
            last = " last" if place.last_first else ""
            text = f"store {place.direction}{last}, {len(place.items)} of {place.size}"
            if place.items:
                text += ": " + ", ".join([i.label() for i in place.items])
            return text
        if place.kind == "gate":
            state = "open" if place.is_open else "closed"
            return f"gate {place.direction}, {state}, {content}"
        if place.kind == "tunnel":
            other = place.partner
            return f"tunnel {place.direction} to {other.x},{other.y}, {content}"
        if place.kind == "tunnel end":
            other = place.partner
            return f"tunnel end {place.direction} from {other.x},{other.y}, {content}"
        if place.kind == "machine":
            text = f"machine {place.direction}, {place.recipe.name}, "
            text += f"working, {place.left} left" if place.working else "idle"
            if place.pieces:
                text += ", pieces: " + ", ".join([i.label() for i in place.pieces])
            if place.finished is not None:
                text += ", finished: " + place.finished.label()
            if place.service_every:
                text += f", rests after {place.service_left} more"
            return text
        kinds = " ".join(place.accepted) if place.accepted else "all kinds"
        text = f"bin for {kinds}, {place.total} items"
        if place.contents:
            text += ": " + ", ".join([f"{k} {place.contents[k]}" for k in sorted(place.contents)])
        return text

    def look(self, x, y):
        place = self.existing(x, y)
        text = f"{x},{y}: {self.describe(place)}"
        if self.factory.time < place.halted_until:
            text += f", halted until {place.halted_until}"
        self.emit(text)

    def show_item(self, number):
        factory = self.factory
        if number > len(factory.items):
            raise CommandError(f"no item {number}")
        stack = [(number, 0)]
        while stack:
            current, depth = stack.pop()
            item = factory.items[current - 1]
            if item.state == "at":
                where = f"at {item.x},{item.y}"
            elif item.state == "bin":
                where = f"in bin {item.x},{item.y} since {item.since}"
            elif item.state == "used":
                where = f"used in item {item.used_in}"
            else:
                where = f"lost at {item.x},{item.y} at {item.since}"
            self.emit(f"{'  ' * depth}item {item.label()}: made at {item.made_x},{item.made_y} "
                      f"at {item.made_time}, {item.moves} moves, {where}")
            for piece in reversed(item.pieces):
                stack.append((piece, depth + 1))

    def way(self, x, y, kind):
        factory = self.factory
        start = self.existing(x, y)
        ends = {}  # key of the end -> (moves, key, text)
        visited = {factory.key(x, y)}
        queue = deque([(start, 0)])
        while queue:
            place, moves = queue.popleft()
            for direction in place.exits(kind):
                target = factory.target(place, direction)
                if target is None or target.kind == "source":
                    continue
                key = factory.key(target.x, target.y)
                if target.kind in ("bin", "machine"):
                    if target.kind == "bin":
                        takes = target.accepts(kind)
                    else:
                        takes = kind in target.recipe.needed
                    if takes and key not in ends:
                        text = f"to {target.kind} {target.x},{target.y}: {moves + 1} moves"
                        ends[key] = (moves + 1, key, text)
                elif key not in visited:
                    visited.add(key)
                    queue.append((target, moves + 1))
        for end in sorted(ends.values()):
            self.emit(end[2])
        if not ends:
            self.emit(f"{kind} goes nowhere")

    def circles(self):
        factory = self.factory
        graph = {}
        for place in factory.reading_order():
            if place.kind in ("source", "machine", "bin"):
                continue
            edges = []
            for direction in place.all_exits():
                target = factory.target(place, direction)
                if target is not None and target.kind not in ("source", "machine", "bin"):
                    edges.append(factory.key(target.x, target.y))
            graph[factory.key(place.x, place.y)] = edges
        found = [sorted(c) for c in strong_components(graph) if len(c) > 1]
        for circle in sorted(found):
            cells = " ".join([f"{factory.places[k].x},{factory.places[k].y}" for k in circle])
            self.emit(f"circle of {len(circle)}: {cells}")
        if not found:
            self.emit("no circles")

    def stuck(self, limit):
        factory = self.factory
        found = []
        for item in factory.items:
            if item.state != "at":
                continue
            ticks = max(factory.time - 1 - item.since, 0)
            if ticks >= limit:
                found.append((-ticks, item.number))
        for minus_ticks, number in sorted(found):
            item = factory.items[number - 1]
            self.emit(f"item {item.label()} at {item.x},{item.y} for {-minus_ticks} ticks")
        if not found:
            self.emit("nothing is stuck")

    def report(self):
        factory = self.factory
        states = {"bin": 0, "used": 0, "lost": 0, "at": 0}
        made = {}
        for item in factory.items:
            states[item.state] += 1
            made[item.kind] = made.get(item.kind, 0) + 1
        self.emit(f"time {factory.time}, {len(factory.items)} items: {states['bin']} in bins, "
                  f"{states['used']} used, {states['lost']} lost, {states['at']} on the floor")
        for kind in sorted(made):
            self.emit(f"{kind}: {made[kind]} made, {factory.kind_in_bins.get(kind, 0)} in bins")
        places = factory.reading_order()
        for place in places:
            if place.kind == "source":
                self.emit(f"source {place.x},{place.y}: {place.made} of {place.count} made, "
                          f"{place.blocked} times blocked")
        for place in places:
            if place.kind == "machine":
                share = place.busy * 100 // factory.time if factory.time else 0
                rests = f", {place.rests} rests" if place.service_every else ""
                self.emit(f"machine {place.x},{place.y}: {place.made} made, busy {share}%{rests}")
        for place in places:
            if place.kind == "bin":
                mean = str(place.total_time // place.total) if place.total else "-"
                self.emit(f"bin {place.x},{place.y}: {place.total} items, mean time {mean}")

    # ------------------------------------------------------------ commands

    def run_line(self, line):
        fields = [f for f in line.split(" ") if f]
        command = fields[0]
        args = fields[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        check_fields(command, args)
        if command == "recipe":
            name = args[0]
            if name in self.recipes:
                raise CommandError(f"recipe {name} is there already")
            self.recipes[name] = Recipe(name, int(args[1]), args[2], args[3:])
            return
        if command == "log":
            self.logging = args[0] == "on"
            return
        if command == "floor":
            self.factory = Factory(int(args[0]), int(args[1]))
            return
        if self.factory is None:
            raise CommandError("no floor")
        if command in BUILD_COMMANDS:
            self.build(command, int(args[0]), int(args[1]), args[2:])
        elif command in CHANGE_COMMANDS:
            self.change(command, int(args[0]), int(args[1]), args[2:])
        elif command == "run":
            self.run(int(args[0]))
        elif command == "until":
            self.until(args[0], int(args[1]), int(args[2]))
        elif command == "show":
            self.show()
        elif command == "look":
            self.look(int(args[0]), int(args[1]))
        elif command == "item":
            self.show_item(int(args[0]))
        elif command == "way":
            self.way(int(args[0]), int(args[1]), args[2])
        elif command == "circles":
            self.circles()
        elif command == "stuck":
            self.stuck(int(args[0]))
        else:
            self.report()


def strong_components(graph):
    """Tarjan's algorithm without recursion."""
    index = {}
    low = {}
    stack = []
    on_stack = set()
    components = []
    for root in graph:
        if root in index:
            continue
        work = [(root, 0)]
        while work:
            node, next_edge = work.pop()
            if next_edge == 0:
                index[node] = low[node] = len(index)
                stack.append(node)
                on_stack.add(node)
            edges = graph[node]
            descended = False
            while next_edge < len(edges):
                target = edges[next_edge]
                next_edge += 1
                if target not in index:
                    work.append((node, next_edge))
                    work.append((target, 0))
                    descended = True
                    break
                if target in on_stack:
                    low[node] = min(low[node], index[target])
            if descended:
                continue
            if work:
                parent = work[-1][0]
                low[parent] = min(low[parent], low[node])
            if low[node] == index[node]:
                component = []
                while True:
                    member = stack.pop()
                    on_stack.remove(member)
                    component.append(member)
                    if member == node:
                        break
                components.append(component)
    return components


# The lowest and the highest number for the forms of fields that are numbers.
NUMBER_FIELDS = {"x": (1, 99), "width": (1, 60), "height": (1, 30), "length": (1, 60),
                 "tunnel": (2, 20),
                 "every": (1, 999), "count": (1, 9999), "size": (1, 99), "ticks": (1, 999),
                 "halt": (1, 9999), "run": (1, 10000), "wanted": (1, 9999),
                 "most": (1, 10000), "item": (1, 999999), "stuck": (1, 9999)}

FORMS = {
    "floor": ["width", "height"],
    "recipe": ["recipe", "ticks", "kind", "kind"],
    "belt": ["x", "x", "dir", "length"],
    "tunnel": ["x", "x", "dir", "tunnel"],
    "source": ["x", "x", "dir", "kind", "every", "count"],
    "switch": ["x", "x", "dir", "dir"],
    "sorter": ["x", "x", "kind", "dir", "dir"],
    "store": ["x", "x", "dir", "size"],
    "gate": ["x", "x", "dir"],
    "machine": ["x", "x", "dir", "recipe"],
    "bin": ["x", "x"],
    "remove": ["x", "x"],
    "turn": ["x", "x", "dir"],
    "open": ["x", "x"],
    "close": ["x", "x"],
    "halt": ["x", "x", "halt"],
    "service": ["x", "x", "every", "ticks"],
    "log": ["onoff"],
    "run": ["run"],
    "until": ["kind", "wanted", "most"],
    "show": [],
    "look": ["x", "x"],
    "item": ["item"],
    "way": ["x", "x", "kind"],
    "circles": [],
    "stuck": ["stuck"],
    "report": [],
}
# Fields that can stand behind those of the form, or be missing.
EXTRA_FIELDS = {"recipe": ["kind"] * 5, "bin": ["kind"] * 26, "store": ["last"]}

BUILD_COMMANDS = ("belt", "tunnel", "source", "switch", "sorter", "store", "gate", "machine", "bin")
CHANGE_COMMANDS = ("remove", "turn", "open", "close", "halt", "service")


def is_kind(text):
    return len(text) == 1 and "A" <= text <= "Z"


def is_recipe_name(text):
    if not "a" <= text[0] <= "z":
        return False
    return all(["a" <= c <= "z" or "0" <= c <= "9" for c in text])


def is_valid(form, text):
    if form == "dir":
        return text in DIRECTIONS
    if form == "kind":
        return is_kind(text)
    if form == "recipe":
        return is_recipe_name(text)
    if form == "onoff":
        return text in ("on", "off")
    if form == "last":
        return text == "last"
    low, high = NUMBER_FIELDS[form]
    if not text.isdigit() or len(text.lstrip("0")) > 7:
        return False
    return low <= int(text) <= high


def check_fields(command, args):
    needed = FORMS[command]
    forms = needed + EXTRA_FIELDS.get(command, [])
    if len(args) < len(needed) or len(args) > len(forms):
        raise CommandError("wrong number of fields")
    for form, text in zip(forms, args):
        if not is_valid(form, text):
            raise CommandError(f"bad field {text}")


def main():
    simulator = Simulator()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue
        try:
            simulator.run_line(line)
        except CommandError as error:
            simulator.emit(f"line {number}: {error}")
    if simulator.output:
        print("\n".join(simulator.output))


if __name__ == "__main__":
    main()
