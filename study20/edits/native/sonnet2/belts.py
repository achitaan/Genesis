"""Simulate a factory floor on which items move from place to place.

Commands are read from standard input, one per line, and answered on
standard output.  Cells are numbered in reading order, so that sorting places
by their cell puts them in the order in which they take their turns.
"""

import sys

# The kinds of fields each command takes.  "A-B" is a number from A to B,
# "a|b" one of these words, "kind*" stands for any number of kinds up to the
# number behind it and "kind+" for the same with at least one.
FORMS = {
    "floor": "1-60 1-30",
    "recipe": "recipe 1-999 kind kind+6",
    "belt": "1-99 1-99 dir 1-60",
    "tunnel": "1-99 1-99 dir 2-20",
    "source": "1-99 1-99 dir kind 1-999 1-9999",
    "switch": "1-99 1-99 dir dir",
    "sorter": "1-99 1-99 kind dir dir",
    "store": "1-99 1-99 dir 1-99",
    "gate": "1-99 1-99 dir",
    "machine": "1-99 1-99 dir recipe",
    "bin": "1-99 1-99 kind*26",
    "remove": "1-99 1-99",
    "turn": "1-99 1-99 dir",
    "open": "1-99 1-99",
    "close": "1-99 1-99",
    "halt": "1-99 1-99 1-9999",
    "service": "1-99 1-99 1-999 1-999",
    "log": "on|off",
    "run": "1-10000",
    "until": "kind 1-9999 1-10000",
    "show": "",
    "look": "1-99 1-99",
    "item": "1-999999",
    "way": "1-99 1-99 kind",
    "circles": "",
    "stuck": "1-9999",
    "report": "",
}
# The form of a store that gives the item that came last.
LAST_STORE_FORM = "1-99 1-99 dir 1-99 last"
BUILDING = ("source", "switch", "sorter", "store", "gate", "machine", "bin")
DIRECTIONS = ("north", "east", "south", "west")
STEP_X = (0, 1, 0, -1)
STEP_Y = (-1, 0, 1, 0)

# What can have become of an item.
ON_FLOOR = 0
IN_BIN = 1
USED = 2
LOST = 3


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields

def is_number(text, low, high):
    """Tell whether text is a number from low to high."""
    if not text or not all("0" <= c <= "9" for c in text):
        return False
    digits = text.lstrip("0")
    if len(digits) > 6:
        return False
    return low <= int("0" + digits) <= high


def fits(form, text):
    """Tell whether a field has the right form."""
    if form == "last":
        return text == form
    if form == "dir":
        return text in DIRECTIONS
    if form == "kind":
        return len(text) == 1 and "A" <= text <= "Z"
    if form == "recipe":
        return "a" <= text[0] <= "z" and all(
            "a" <= c <= "z" or "0" <= c <= "9" for c in text)
    if "|" in form:
        return text in form.split("|")
    low, _, high = form.partition("-")
    return is_number(text, int(low), int(high))


def check_form(form, fields):
    """Check the number and the form of the fields of a command."""
    forms = form.split()
    most = len(forms)
    if forms and forms[-1].startswith("kind*"):
        extra = int(forms.pop()[5:])
        most = len(forms) + extra
    elif forms and forms[-1].startswith("kind+"):
        extra = int(forms.pop()[5:])
        forms.append("kind")
        most = len(forms) + extra - 1
    if not len(forms) <= len(fields) <= most:
        raise CommandError("wrong number of fields")
    for i, field in enumerate(fields):
        if not fits(forms[i] if i < len(forms) else "kind", field):
            raise CommandError("bad field " + field)


# ---------------------------------------------------------------- the floor

class Recipe:
    def __init__(self, name, ticks, product, needs):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.needs = needs  # kinds, each as often as it is needed


class Item:
    def __init__(self, number, kind, origin, time):
        self.number = number
        self.kind = kind
        self.origin = origin  # the cell in which it was made, as text
        self.made = time
        self.pieces = []
        self.moves = 0
        self.state = ON_FLOOR
        self.where = origin  # the cell of its last place, as text
        self.since = time  # the time at which its state or place began
        self.used_in = 0  # number of the item it was used in

    def text(self):
        return f"item {self.short()}"

    def short(self):
        return f"{self.number} ({self.kind})"


class Place:
    """What the places of all types have in common.

    items are those that lie in the place ready to be given, first one first.
    """

    def __init__(self, type_name, x, y, directions):
        self.type = type_name
        self.x = x
        self.y = y
        self.cell = f"{x},{y}"
        self.directions = directions  # numbers of the directions it gives in
        self.items = []
        self.size = 1  # how many items there is room for
        self.halted_until = 0
        self.turn = 0  # switch: index of the direction whose turn it is
        self.newest_first = False  # store: whether it gives the last one first
        self.other = None  # tunnel: the place at the other side
        self.closed = False  # gate
        self.kind = ""  # source: what it makes, sorter: what goes first
        self.source = None
        self.machine = None
        self.bin = None

    def is_carrier(self):
        """Tell whether items only pass through this place."""
        return not (self.source or self.machine or self.bin)

    def takes(self, kind):
        """Tell whether there is room for an item of this kind."""
        if self.machine:
            return self.machine.misses(kind)
        if self.bin:
            return self.bin.accepts(kind)
        return self.source is None and len(self.items) < self.size

    def ways(self, kind):
        """Return the directions in which an item of this kind can go."""
        if self.type == "sorter":
            return [self.directions[0 if kind == self.kind else 1]]
        return self.directions

    def contents(self):
        """Return all items that are lost if the place is removed."""
        if self.machine:
            return self.items + self.machine.pieces + self.machine.in_work
        return self.items


class Source:
    def __init__(self, every, count):
        self.every = every
        self.count = count
        self.made = 0
        self.blocked = 0


class Machine:
    def __init__(self, recipe):
        self.recipe = recipe
        self.pieces = []  # for the next item
        self.in_work = []  # for the item it is working on
        self.left = 0  # ticks, 0 if it is not working
        self.made = 0
        self.busy = 0
        self.every = 0  # service after this many items, 0 without service
        self.rest_ticks = 0
        self.before_rest = 0  # items to finish before the next rest
        self.rest_due = False  # whether it rests after this tick
        self.rests = 0

    def serve(self, every, ticks):
        """Begin a service, and count the items from now on."""
        self.every = every
        self.rest_ticks = ticks
        self.before_rest = every

    def count_item(self):
        """Count a finished item towards the next rest."""
        if self.every == 0:
            return
        self.before_rest -= 1
        if self.before_rest == 0:
            self.before_rest = self.every
            self.rest_due = True

    def misses(self, kind):
        """Tell whether a piece of this kind is missing for the next item."""
        here = sum(1 for piece in self.pieces if piece.kind == kind)
        return here < self.recipe.needs.count(kind)

    def is_ready(self):
        return len(self.pieces) == len(self.recipe.needs)


class Bin:
    def __init__(self, kinds):
        self.kinds = kinds  # sorted; all kinds if there are none
        self.counts = {}
        self.total = 0
        self.waited = 0  # sum of the times from being made to coming here

    def accepts(self, kind):
        return not self.kinds or kind in self.kinds


def count_kind(counts, kind):
    counts[kind] = counts.get(kind, 0) + 1


class Floor:
    def __init__(self, width, height, output):
        self.width = width
        self.height = height
        self.output = output
        self.logging = False
        self.time = 0
        self.places = {}  # index of the cell in reading order -> Place
        self.order = []  # all places in reading order
        self.items = []
        self.binned = {}  # kind -> number of items that went into bins

    # ------------------------------------------------ cells

    def index(self, x, y):
        return (y - 1) * self.width + x - 1

    def check_cell(self, x, y):
        if not (1 <= x <= self.width and 1 <= y <= self.height):
            raise CommandError(f"{x},{y} is not on the floor")

    def check_free(self, x, y):
        self.check_cell(x, y)
        if self.index(x, y) in self.places:
            raise CommandError(f"{x},{y} is taken")

    def place_at(self, x, y):
        self.check_cell(x, y)
        place = self.places.get(self.index(x, y))
        if place is None:
            raise CommandError(f"nothing at {x},{y}")
        return place

    def targets(self, place, directions):
        """Return for each direction the place that is given to, or None.

        The entrance of a tunnel gives to its end only, wherever that is.
        """
        if place.type == "tunnel":
            return [place.other]
        return [self.neighbour(place, direction) for direction in directions]

    def neighbour(self, place, direction):
        """Return the place in this direction, or None."""
        x = place.x + STEP_X[direction]
        y = place.y + STEP_Y[direction]
        if not (1 <= x <= self.width and 1 <= y <= self.height):
            return None
        return self.places.get(self.index(x, y))

    # ------------------------------------------------ building

    def add(self, place):
        self.places[self.index(place.x, place.y)] = place
        self.sort_places()

    def sort_places(self):
        self.order = [self.places[index] for index in sorted(self.places)]

    def add_belts(self, x, y, direction, length):
        belts = []
        for i in range(length):
            belt = Place("belt", x + i * STEP_X[direction],
                         y + i * STEP_Y[direction], [direction])
            self.check_free(belt.x, belt.y)
            belts.append(belt)
        for belt in belts:
            self.add(belt)

    def add_tunnel(self, x, y, direction, length):
        self.check_free(x, y)
        end_x = x + length * STEP_X[direction]
        end_y = y + length * STEP_Y[direction]
        self.check_free(end_x, end_y)
        entrance = Place("tunnel", x, y, [direction])
        end = Place("tunnel end", end_x, end_y, [direction])
        entrance.other = end
        end.other = entrance
        self.add(entrance)
        self.add(end)

    def remove(self, place):
        """Remove a place, and with one side of a tunnel also the other."""
        self.take_away(place)
        if place.other is not None:
            self.take_away(place.other)
        self.sort_places()

    def take_away(self, place):
        for item in place.contents():
            item.state = LOST
            item.since = self.time
        del self.places[self.index(place.x, place.y)]

    # ------------------------------------------------ ticks

    def log(self, text):
        if self.logging:
            self.output.append(f"{self.time}: {text}")

    def tick(self):
        places = [place for place in self.order
                  if place.halted_until <= self.time]
        for place in places:
            if place.source:
                self.run_source(place, place.source)
        for place in places:
            if place.machine:
                self.run_machine(place, place.machine)
        self.move_items(places)
        self.begin_rests()
        self.time += 1

    def begin_rests(self):
        """Halt the machines that have finished enough items for a rest."""
        for place in self.order:
            machine = place.machine
            if machine and machine.rest_due:
                machine.rest_due = False
                machine.rests += 1
                place.halted_until = self.time + 1 + machine.rest_ticks
                self.log(f"machine {place.cell} rests until "
                         f"{place.halted_until}")

    def new_item(self, kind, place):
        item = Item(len(self.items) + 1, kind, place.cell, self.time)
        self.items.append(item)
        place.items.append(item)
        return item

    def run_source(self, place, source):
        if self.time % source.every != 0 or source.made == source.count:
            return
        if place.items:
            source.blocked += 1
            return
        item = self.new_item(place.kind, place)
        source.made += 1
        self.log(f"{item.text()} made at {place.cell}")

    def run_machine(self, place, machine):
        if machine.left > 0:
            machine.left -= 1
            machine.busy += 1
            if machine.left == 0:
                self.finish_item(place, machine)
        elif not place.items and machine.is_ready():
            machine.in_work = machine.pieces
            machine.pieces = []
            machine.left = machine.recipe.ticks
            self.log(f"machine {place.cell} starts")

    def finish_item(self, place, machine):
        item = self.new_item(machine.recipe.product, place)
        item.pieces = machine.in_work
        machine.in_work = []
        machine.made += 1
        machine.count_item()
        for piece in item.pieces:
            piece.state = USED
            piece.used_in = item.number
        numbers = ", ".join(str(piece.number) for piece in item.pieces)
        self.log(f"{item.text()} made of {numbers} at {place.cell}")

    def move_items(self, places):
        """Let the places give items in rounds until nothing moves.

        Each place gives at most one item, and no item moves twice, so that
        only places that have an item before the first round can give one.
        """
        waiting = [place for place in places
                   if place.items and not place.closed]
        moved = True
        while moved:
            still_waiting = [place for place in waiting
                             if not self.give(place)]
            moved = len(still_waiting) < len(waiting)
            waiting = still_waiting

    def give(self, place):
        """Move the next item of a place on, and tell whether it could."""
        item = place.items[-1] if place.newest_first else place.items[0]
        # A store that gives the last one first waits if that one has moved.
        if place.newest_first and item.since == self.time:
            return False
        targets = self.targets(place, place.ways(item.kind))
        for i in range(len(targets)):
            way = (place.turn + i) % len(targets)
            target = targets[way]
            if (target is not None and target.halted_until <= self.time
                    and target.takes(item.kind)):
                if place.newest_first:
                    place.items.pop()
                else:
                    place.items.pop(0)
                if place.type == "switch":
                    place.turn = 1 - way
                self.put(item, target)
                return True
        return False

    def put(self, item, target):
        item.moves += 1
        item.where = target.cell
        item.since = self.time
        if target.machine:
            target.machine.pieces.append(item)
        elif target.bin:
            item.state = IN_BIN
            count_kind(target.bin.counts, item.kind)
            target.bin.total += 1
            target.bin.waited += self.time - item.made
            count_kind(self.binned, item.kind)
            self.log(f"{item.text()} into bin {target.cell}")
        else:
            target.items.append(item)

    # ------------------------------------------------ ways

    def distances(self, start, kind):
        """Return the ends of the ways from a place: (moves, cell index)."""
        ends = {}
        seen = set()
        places = [start] if start.bin is None else []
        moves = 0
        while places:
            moves += 1
            following = []
            for place in places:
                for target in self.targets(place, place.ways(kind)):
                    if target is None or target.source:
                        continue
                    index = self.index(target.x, target.y)
                    if index in seen:
                        continue
                    seen.add(index)
                    if target.is_carrier():
                        following.append(target)
                    elif target.machine:
                        if kind in target.machine.recipe.needs:
                            ends[index] = moves
                    elif target.takes(kind):
                        ends[index] = moves
            places = following
        return sorted((ends[index], index) for index in ends)

    def carrier_links(self):
        """Return for each carrier the carriers that it can give to."""
        links = {}
        for index in sorted(self.places):
            place = self.places[index]
            if not place.is_carrier():
                continue
            links[index] = []
            for target in self.targets(place, place.directions):
                if target is not None and target.is_carrier():
                    links[index].append(self.index(target.x, target.y))
        return links

    def circles(self):
        """Return the circles as sorted lists of cell indexes."""
        links = self.carrier_links()
        back = {index: [] for index in links}
        for index in links:
            for target in links[index]:
                back[target].append(index)
        found = []
        done = set()
        for start in reversed(finishing_order(links)):
            if start in done:
                continue
            done.add(start)
            circle = [start]
            for index in circle:  # grows while it is gone through
                for other in back[index]:
                    if other not in done:
                        done.add(other)
                        circle.append(other)
            if len(circle) > 1:
                found.append(sorted(circle))
        return sorted(found)


def finishing_order(links):
    """Return the nodes of a graph in the order a depth first search ends."""
    order = []
    seen = set()
    for start in links:
        if start in seen:
            continue
        seen.add(start)
        path = [start]
        tried = [0]  # for each node of the path, how many links are done
        while path:
            node = path[-1]
            if tried[-1] == len(links[node]):
                order.append(node)
                path.pop()
                tried.pop()
                continue
            target = links[node][tried[-1]]
            tried[-1] += 1
            if target not in seen:
                seen.add(target)
                path.append(target)
                tried.append(0)
    return order


# ---------------------------------------------------------------- printing

def symbol(place):
    """Return the character of a place on the map."""
    if place.source:
        return "*"
    if place.machine:
        return "&"
    if place.bin:
        return "o"
    if place.type == "store":
        return "#"
    if place.items:
        return place.items[0].kind
    if place.type == "belt":
        return "^>v<"[place.directions[0]]
    if place.type == "gate":
        return "=" if place.closed else "|"
    if place.type == "tunnel":
        return "("
    if place.type == "tunnel end":
        return ")"
    return "%" if place.type == "switch" else "?"


def items_text(items):
    return ", ".join(item.short() for item in items)


def counts_text(counts):
    return ", ".join(f"{kind} {counts[kind]}" for kind in sorted(counts))


def machine_text(place, machine):
    text = machine.recipe.name
    if machine.left > 0:
        text += f", working, {machine.left} left"
    else:
        text += ", idle"
    if machine.pieces:
        text += ", pieces: " + items_text(machine.pieces)
    if place.items:
        text += ", finished: " + items_text(place.items)
    if machine.every > 0:
        text += f", rests after {machine.before_rest} more"
    return text


def bin_text(contents):
    kinds = " ".join(contents.kinds) if contents.kinds else "all kinds"
    text = f"bin for {kinds}, {contents.total} items"
    if contents.counts:
        text += ": " + counts_text(contents.counts)
    return text


def place_text(place):
    """Describe a place for the command look."""
    if place.bin:
        return bin_text(place.bin)
    names = " ".join(DIRECTIONS[d] for d in place.directions)
    content = place.items[0].text() if place.items else "empty"
    if place.source:
        source = place.source
        return (f"source {names}, {place.kind} every {source.every}, "
                f"{source.made} of {source.count} made, {content}")
    if place.machine:
        return f"machine {names}, {machine_text(place, place.machine)}"
    if place.type == "store":
        last = " last" if place.newest_first else ""
        text = f"store {names}{last}, {len(place.items)} of {place.size}"
        if place.items:
            text += ": " + items_text(place.items)
        return text
    if place.type == "switch":
        following = DIRECTIONS[place.directions[place.turn]]
        return f"switch {names}, next {following}, {content}"
    if place.type == "sorter":
        return f"sorter {place.kind} {names}, {content}"
    if place.type == "gate":
        state = "closed" if place.closed else "open"
        return f"gate {names}, {state}, {content}"
    if place.type == "tunnel":
        return f"tunnel {names} to {place.other.cell}, {content}"
    if place.type == "tunnel end":
        return f"tunnel end {names} from {place.other.cell}, {content}"
    return f"belt {names}, {content}"


def item_text(item):
    """Describe an item for the command item, without its pieces."""
    if item.state == IN_BIN:
        where = f"in bin {item.where} since {item.since}"
    elif item.state == USED:
        where = f"used in item {item.used_in}"
    elif item.state == LOST:
        where = f"lost at {item.where} at {item.since}"
    else:
        where = f"at {item.where}"
    return (f"{item.text()}: made at {item.origin} at {item.made}, "
            f"{item.moves} moves, {where}")


# ---------------------------------------------------------------- commands

class Factory:
    """Carries out the commands."""

    def __init__(self, output):
        self.output = output
        self.recipes = {}
        self.floor = None
        self.logging = False

    def say(self, text):
        self.output.append(text)

    def run(self, command, fields):
        """Carry out a command whose fields have the right form."""
        if command == "floor":
            self.floor = Floor(int(fields[0]), int(fields[1]), self.output)
            self.floor.logging = self.logging
            return
        if command == "recipe":
            self.add_recipe(fields)
            return
        if command == "log":
            self.logging = fields[0] == "on"
            if self.floor is not None:
                self.floor.logging = self.logging
            return
        if self.floor is None:
            raise CommandError("no floor")
        floor = self.floor
        if FORMS[command].startswith("1-99 1-99"):
            x = int(fields[0])
            y = int(fields[1])
            if command == "belt":
                floor.add_belts(x, y, DIRECTIONS.index(fields[2]),
                                int(fields[3]))
            elif command == "tunnel":
                floor.add_tunnel(x, y, DIRECTIONS.index(fields[2]),
                                 int(fields[3]))
            elif command in BUILDING:
                floor.check_free(x, y)
                floor.add(self.new_place(command, x, y, fields[2:]))
            else:
                self.run_at(floor, command, floor.place_at(x, y), fields)
        elif command == "run":
            for _ in range(int(fields[0])):
                floor.tick()
        elif command == "until":
            self.run_until(floor, fields[0], int(fields[1]), int(fields[2]))
        elif command == "show":
            self.show(floor)
        elif command == "item":
            self.print_item(floor, int(fields[0]))
        elif command == "circles":
            self.print_circles(floor)
        elif command == "stuck":
            self.print_stuck(floor, int(fields[0]))
        elif command == "report":
            self.report(floor)

    def run_at(self, floor, command, place, fields):
        """Carry out a command for a place that is there."""
        if command == "remove":
            floor.remove(place)
        elif command == "turn":
            if place.type in ("switch", "sorter", "bin"):
                raise CommandError(f"a {place.type} cannot turn")
            if place.other is not None:
                raise CommandError("a tunnel cannot turn")
            place.directions = [DIRECTIONS.index(fields[2])]
        elif command == "open":
            self.set_gate(place, False)
        elif command == "close":
            self.set_gate(place, True)
        elif command == "halt":
            place.halted_until = floor.time + int(fields[2])
        elif command == "service":
            if place.machine is None:
                raise CommandError(f"{place.cell} is no machine")
            place.machine.serve(int(fields[2]), int(fields[3]))
        elif command == "look":
            text = f"{place.cell}: {place_text(place)}"
            if place.halted_until > floor.time:
                text += f", halted until {place.halted_until}"
            self.say(text)
        elif command == "way":
            self.print_ways(floor, place, fields[2])

    # ------------------------------------------------ building

    def add_recipe(self, fields):
        name = fields[0]
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, int(fields[1]), fields[2],
                                    fields[3:])

    def new_place(self, command, x, y, fields):
        """Make a place from the fields that follow X and Y."""
        ways = []
        if command in ("switch", "sorter"):
            ways = fields[-2:]
        elif command != "bin":
            ways = fields[:1]
        directions = [DIRECTIONS.index(way) for way in ways]
        place = Place(command, x, y, directions)
        if len(directions) == 2 and directions[0] == directions[1]:
            raise CommandError("both ways are the same")
        if command == "source":
            place.kind = fields[1]
            place.source = Source(int(fields[2]), int(fields[3]))
        elif command == "sorter":
            place.kind = fields[0]
        elif command == "store":
            place.size = int(fields[1])
            place.newest_first = len(fields) > 2
        elif command == "machine":
            if fields[1] not in self.recipes:
                raise CommandError("no recipe " + fields[1])
            place.machine = Machine(self.recipes[fields[1]])
        elif command == "bin":
            place.bin = Bin(sorted(set(fields)))
        return place

    def set_gate(self, place, closed):
        if place.type != "gate":
            raise CommandError(f"{place.cell} is no gate")
        if place.closed == closed:
            state = "closed" if closed else "open"
            raise CommandError(f"gate {place.cell} is {state} already")
        place.closed = closed

    # ------------------------------------------------ running and printing

    def run_until(self, floor, kind, number, most):
        there = floor.binned.get(kind, 0)
        if there >= number:
            raise CommandError(f"{there} {kind} are in bins already")
        ticks = 0
        while ticks < most and floor.binned.get(kind, 0) < number:
            floor.tick()
            ticks += 1
        there = floor.binned.get(kind, 0)
        only = "only " if there < number else ""
        self.say(f"{only}{there} {kind} in bins at {floor.time}")

    def show(self, floor):
        self.say(f"time {floor.time}")
        for y in range(1, floor.height + 1):
            row = ""
            for x in range(1, floor.width + 1):
                place = floor.places.get(floor.index(x, y))
                row += "." if place is None else symbol(place)
            self.say(row)

    def print_item(self, floor, number):
        if number > len(floor.items):
            raise CommandError(f"no item {number}")
        todo = [(0, floor.items[number - 1])]
        while todo:
            depth, item = todo.pop()
            self.say("  " * depth + item_text(item))
            for piece in reversed(item.pieces):
                todo.append((depth + 1, piece))

    def print_ways(self, floor, place, kind):
        ends = floor.distances(place, kind)
        for moves, index in ends:
            end = floor.places[index]
            self.say(f"to {end.type} {end.cell}: {moves} moves")
        if not ends:
            self.say(f"{kind} goes nowhere")

    def print_circles(self, floor):
        circles = floor.circles()
        for circle in circles:
            cells = " ".join(floor.places[index].cell for index in circle)
            self.say(f"circle of {len(circle)}: {cells}")
        if not circles:
            self.say("no circles")

    def print_stuck(self, floor, least):
        found = []  # (ticks as a negative number, number of the item)
        for item in floor.items:
            ticks = floor.time - item.since - 1
            if item.state == ON_FLOOR and ticks >= least:
                found.append((-ticks, item.number))
        for negated, number in sorted(found):
            item = floor.items[number - 1]
            self.say(f"{item.text()} at {item.where} for {-negated} ticks")
        if not found:
            self.say("nothing is stuck")

    def report(self, floor):
        states = [0, 0, 0, 0]
        made = {}
        for item in floor.items:
            states[item.state] += 1
            count_kind(made, item.kind)
        self.say(f"time {floor.time}, {len(floor.items)} items: "
                 f"{states[IN_BIN]} in bins, {states[USED]} used, "
                 f"{states[LOST]} lost, {states[ON_FLOOR]} on the floor")
        for kind in sorted(made):
            binned = floor.binned.get(kind, 0)
            self.say(f"{kind}: {made[kind]} made, {binned} in bins")
        places = floor.order
        for place in places:
            if place.source:
                source = place.source
                self.say(f"source {place.cell}: {source.made} of "
                         f"{source.count} made, {source.blocked} times "
                         "blocked")
        for place in places:
            if place.machine:
                busy = 100 * place.machine.busy // max(floor.time, 1)
                machine = place.machine
                rests = f", {machine.rests} rests" if machine.every > 0 else ""
                self.say(f"machine {place.cell}: {machine.made} made, "
                         f"busy {busy}%{rests}")
        for place in places:
            if place.bin:
                total = place.bin.total
                mean = str(place.bin.waited // total) if total else "-"
                self.say(f"bin {place.cell}: {total} items, mean time {mean}")


def run_program(text):
    """Run all commands and return the lines of the output."""
    output = []
    factory = Factory(output)
    for i, line in enumerate(text.split("\n")):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in FORMS:
                raise CommandError("unknown command " + words[0])
            form = FORMS[words[0]]
            if words[0] == "store" and len(words) == 6:
                form = LAST_STORE_FORM
            check_form(form, words[1:])
            factory.run(words[0], words[1:])
        except CommandError as error:
            output.append(f"line {i + 1}: {error.message}")
    return output


def main():
    output = run_program(sys.stdin.read())
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
