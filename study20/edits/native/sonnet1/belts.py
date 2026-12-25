"""Simulate a factory floor on which items move from place to place."""

import sys

DIRECTIONS = ("north", "east", "south", "west")
STEPS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
ARROWS = {"north": "^", "east": ">", "south": "v", "west": "<"}

BELT, SOURCE, SWITCH, SORTER = "belt", "source", "switch", "sorter"
STORE, GATE, MACHINE, BIN = "store", "gate", "machine", "bin"
# The two places of a tunnel.
ENTRANCE, TUNNEL_END = "tunnel", "tunnel end"
# Places that have room for one item, which show displays.
SINGLE = (BELT, SWITCH, SORTER, GATE, ENTRANCE, TUNNEL_END)
SYMBOLS = {SOURCE: "*", SWITCH: "%", SORTER: "?", STORE: "#", MACHINE: "&", BIN: "o",
           ENTRANCE: "(", TUNNEL_END: ")"}

# Where an item can be.
ON_FLOOR, IN_BIN, USED, LOST = "on floor", "in bin", "used", "lost"

# Numbers in the fields of commands, with their ranges.
RANGES = {
    "W": (1, 60), "H": (1, 30), "X": (1, 99), "Y": (1, 99), "LENGTH": (1, 60),
    "TICKS": (1, 999), "EVERY": (1, 999), "COUNT": (1, 9999), "SIZE": (1, 99),
    "HALT": (1, 9999), "N": (1, 9999), "MOST": (1, 10000), "I": (1, 999999),
    "SPAN": (2, 20), "REST": (1, 999),
}
# The fields of every command; one that ends in * can be repeated, and some commands
# have fields that can be left out (see REPEATS).
FORMS = {
    "floor": ["W", "H"],
    "recipe": ["RECIPE", "TICKS", "KIND", "KIND*"],
    "belt": ["X", "Y", "DIR", "LENGTH"],
    "source": ["X", "Y", "DIR", "KIND", "EVERY", "COUNT"],
    "switch": ["X", "Y", "DIR", "DIR"],
    "sorter": ["X", "Y", "KIND", "DIR", "DIR"],
    "store": ["X", "Y", "DIR", "SIZE", "LAST"],
    "gate": ["X", "Y", "DIR"],
    "machine": ["X", "Y", "DIR", "RECIPE"],
    "bin": ["X", "Y", "KIND*"],
    "tunnel": ["X", "Y", "DIR", "SPAN"],
    "service": ["X", "Y", "EVERY", "REST"],
    "remove": ["X", "Y"],
    "turn": ["X", "Y", "DIR"],
    "open": ["X", "Y"],
    "close": ["X", "Y"],
    "halt": ["X", "Y", "HALT"],
    "log": ["SWITCH"],
    "run": ["MOST"],
    "until": ["KIND", "N", "MOST"],
    "show": [],
    "look": ["X", "Y"],
    "item": ["I"],
    "way": ["X", "Y", "KIND"],
    "circles": [],
    "stuck": ["N"],
    "report": [],
}
# The least and the greatest number of fields of the commands where they differ.
REPEATS = {"recipe": (4, 9), "bin": (2, 28), "store": (4, 5)}
BUILDERS = ("source", "switch", "sorter", "store", "gate", "machine", "bin")


class CommandError(Exception):
    """An error message for the line of the current command."""


class Recipe:
    def __init__(self, name, ticks, product, pieces):
        self.name = name
        self.ticks = ticks
        self.product = product
        self.pieces = pieces


class Item:
    def __init__(self, number, kind, place, time, pieces):
        self.number = number
        self.kind = kind
        self.made_x = place.x
        self.made_y = place.y
        self.made_at = time
        self.pieces = pieces
        self.moves = 0
        self.state = ON_FLOOR
        self.x = place.x
        self.y = place.y
        # The time of the last change of place or state.
        self.since = time
        self.used_in = 0

    def label(self):
        return f"{self.number} ({self.kind})"

    def where(self):
        if self.state == ON_FLOOR:
            return f"at {self.x},{self.y}"
        if self.state == IN_BIN:
            return f"in bin {self.x},{self.y} since {self.since}"
        if self.state == USED:
            return f"used in item {self.used_in}"
        return f"lost at {self.x},{self.y} at {self.since}"

    def describe(self):
        return (f"item {self.label()}: made at {self.made_x},{self.made_y} at {self.made_at}, "
                f"{self.moves} moves, {self.where()}")


def labels(items):
    return ", ".join([item.label() for item in items])


class Place:
    """A place of any type. The items that it can give are in items, the next one first."""

    def __init__(self, type_name, x, y, directions):
        self.type = type_name
        self.x = x
        self.y = y
        self.directions = directions
        self.items = []
        self.halted_until = 0
        # For a source and a sorter:
        self.kind = ""
        # For a source:
        self.every = 0
        self.count = 0
        self.blocked = 0
        # For a source and a machine:
        self.made = 0
        # For a switch, the index of the direction whose turn it is:
        self.turn = 0
        # For a store; whether it gives the item that came last:
        self.size = 1
        self.gives_last = False
        # For the two places of a tunnel, the other one:
        self.partner = None
        # For a gate:
        self.is_open = True
        # For a machine: the pieces for the next item, and those it is working with.
        self.recipe = None
        self.pieces = []
        self.in_work = []
        self.left = 0
        self.busy = 0
        # For a machine with service (service_every is 0 without): after how many
        # items it rests and how long, how many it has finished since the last
        # rest or the command, and how often it has rested.
        self.service_every = 0
        self.service_ticks = 0
        self.finished = 0
        self.rests = 0
        # For a bin; without kinds it takes all.
        self.kinds = []
        self.contents = {}
        self.total_time = 0

    def name(self):
        return f"{self.x},{self.y}"

    def is_halted(self, time):
        return time < self.halted_until

    def needs(self, kind):
        """If the recipe of a machine has this kind among its pieces."""
        return kind in self.recipe.pieces

    def bin_takes(self, kind):
        return not self.kinds or kind in self.kinds

    def takes(self, item, time):
        if self.is_halted(time) or self.type == SOURCE:
            return False
        if self.type == BIN:
            return self.bin_takes(item.kind)
        if self.type == MACHINE:
            present = len([piece for piece in self.pieces if piece.kind == item.kind])
            return present < self.recipe.pieces.count(item.kind)
        return len(self.items) < self.size

    def next_index(self):
        """The place in items of the one that is given next."""
        return len(self.items) - 1 if self.gives_last else 0

    def ways(self, kind):
        """The directions in which an item of this kind can go, the first choice first."""
        if self.type == SORTER:
            return [self.directions[0 if kind == self.kind else 1]]
        if self.type == SWITCH and self.turn == 1:
            return [self.directions[1], self.directions[0]]
        return self.directions

    def symbol(self):
        if self.type in SINGLE and self.items:
            return self.items[0].kind
        if self.type == BELT:
            return ARROWS[self.directions[0]]
        if self.type == GATE:
            return "|" if self.is_open else "="
        return SYMBOLS[self.type]

    def content(self):
        return "item " + self.items[0].label() if self.items else "empty"

    def describe(self):
        if self.type == ENTRANCE:
            return f"tunnel {self.directions[0]} to {self.partner.name()}, {self.content()}"
        if self.type == TUNNEL_END:
            return f"tunnel end {self.directions[0]} from {self.partner.name()}, {self.content()}"
        text = " ".join([self.type] + self.directions)
        if self.type == BELT:
            return f"{text}, {self.content()}"
        if self.type == SOURCE:
            return (f"{text}, {self.kind} every {self.every}, "
                    f"{self.made} of {self.count} made, {self.content()}")
        if self.type == SWITCH:
            return f"{text}, next {self.directions[self.turn]}, {self.content()}"
        if self.type == SORTER:
            return f"sorter {self.kind} {' '.join(self.directions)}, {self.content()}"
        if self.type == STORE:
            if self.gives_last:
                text += " last"
            text += f", {len(self.items)} of {self.size}"
            return f"{text}: {labels(self.items)}" if self.items else text
        if self.type == GATE:
            return f"{text}, {'open' if self.is_open else 'closed'}, {self.content()}"
        if self.type == MACHINE:
            text = f"{text}, {self.recipe.name}, {self.describe_work()}"
            if self.service_every > 0:
                text += f", rests after {self.service_every - self.finished} more"
            return text
        return self.describe_bin()

    def describe_work(self):
        text = f"working, {self.left} left" if self.in_work else "idle"
        if self.pieces:
            text += f", pieces: {labels(self.pieces)}"
        if self.items:
            text += f", finished: {labels(self.items)}"
        return text

    def describe_bin(self):
        kinds = " ".join(self.kinds) if self.kinds else "all kinds"
        text = f"bin for {kinds}, {self.bin_count()} items"
        if self.contents:
            counts = [f"{kind} {self.contents[kind]}" for kind in sorted(self.contents)]
            text += ": " + ", ".join(counts)
        return text

    def bin_count(self):
        return sum(self.contents.values())


class Floor:
    """The places and items on one floor, and the time there."""

    def __init__(self, width, height, output):
        self.width = width
        self.height = height
        self.output = output
        self.time = 0
        self.items = []
        self.cells = {}
        # All places in reading order.
        self.places = []
        self.in_bins = {}

    # The places

    def is_inside(self, x, y):
        return 1 <= x <= self.width and 1 <= y <= self.height

    def check_inside(self, x, y):
        if not self.is_inside(x, y):
            raise CommandError(f"{x},{y} is not on the floor")

    def check_free(self, x, y):
        self.check_inside(x, y)
        if (x, y) in self.cells:
            raise CommandError(f"{x},{y} is taken")

    def place_at(self, x, y):
        self.check_inside(x, y)
        if (x, y) not in self.cells:
            raise CommandError(f"nothing at {x},{y}")
        return self.cells[(x, y)]

    def update_order(self):
        self.places = [self.cells[(x, y)] for y, x in sorted([(y, x) for x, y in self.cells])]

    def add(self, places):
        for place in places:
            self.cells[(place.x, place.y)] = place
        self.update_order()

    def remove(self, place):
        """Remove the place, and with one place of a tunnel also the other one."""
        self.remove_one(place)
        if place.partner is not None:
            self.remove_one(place.partner)

    def remove_one(self, place):
        for item in place.items + place.pieces + place.in_work:
            item.state = LOST
            item.since = self.time
        del self.cells[(place.x, place.y)]
        self.update_order()

    def neighbour(self, place, direction):
        """The place next to this one, or None."""
        dx, dy = STEPS[direction]
        return self.cells.get((place.x + dx, place.y + dy))

    def target(self, place, direction):
        """The place to which this one gives in this direction, or None."""
        if place.type == ENTRANCE:
            return place.partner
        return self.neighbour(place, direction)

    # The ticks

    def make_item(self, kind, place, pieces):
        item = Item(len(self.items) + 1, kind, place, self.time, pieces)
        self.items.append(item)
        place.items.append(item)
        place.made += 1
        return item

    def log(self, text, logging):
        if logging:
            self.output.append(f"{self.time}: {text}")

    def tick(self, logging):
        active = [place for place in self.places if not place.is_halted(self.time)]
        for place in active:
            if place.type == SOURCE:
                self.run_source(place, logging)
        for place in active:
            if place.type == MACHINE:
                self.run_machine(place, logging)
        self.move_items(active, logging)
        self.begin_rests(logging)
        self.time += 1

    def begin_rests(self, logging):
        """Halt the machines that have finished enough items in this tick."""
        for place in self.places:
            if place.service_every > 0 and place.finished == place.service_every:
                place.finished = 0
                place.rests += 1
                place.halted_until = self.time + 1 + place.service_ticks
                self.log(f"machine {place.name()} rests until {place.halted_until}", logging)

    def run_source(self, source, logging):
        if self.time % source.every != 0 or source.made == source.count:
            return
        if source.items:
            source.blocked += 1
            return
        item = self.make_item(source.kind, source, [])
        self.log(f"item {item.label()} made at {source.name()}", logging)

    def run_machine(self, machine, logging):
        recipe = machine.recipe
        if machine.in_work:
            machine.left -= 1
            machine.busy += 1
            if machine.left == 0:
                self.finish_item(machine, logging)
        elif not machine.items and len(machine.pieces) == len(recipe.pieces):
            machine.in_work = machine.pieces
            machine.pieces = []
            machine.left = recipe.ticks
            self.log(f"machine {machine.name()} starts", logging)

    def finish_item(self, machine, logging):
        pieces = machine.in_work
        machine.in_work = []
        item = self.make_item(machine.recipe.product, machine, pieces)
        if machine.service_every > 0:
            machine.finished += 1
        for piece in pieces:
            piece.state = USED
            piece.used_in = item.number
        numbers = ", ".join([str(piece.number) for piece in pieces])
        self.log(f"item {item.label()} made of {numbers} at {machine.name()}", logging)

    def move_items(self, active, logging):
        """Go through the places in rounds until nothing moves.

        An item moves only once in a tick, so only places that can give something now have
        to be looked at, each of them until it has given one item."""
        waiting = [place for place in active if place.items and place.is_open]
        moved = True
        while moved:
            still_waiting = [place for place in waiting if not self.give(place, logging)]
            moved = len(still_waiting) < len(waiting)
            waiting = still_waiting

    def give(self, place, logging):
        """Let the place give its next item, if that is possible."""
        index = place.next_index()
        item = place.items[index]
        # Only the item that came last can have moved in this tick already.
        if item.moves > 0 and item.since == self.time:
            return False
        for direction in place.ways(item.kind):
            target = self.target(place, direction)
            if target is not None and target.takes(item, self.time):
                place.items.pop(index)
                if place.type == SWITCH:
                    place.turn = 1 - place.directions.index(direction)
                self.receive(target, item, logging)
                return True
        return False

    def receive(self, target, item, logging):
        item.moves += 1
        item.x = target.x
        item.y = target.y
        item.since = self.time
        if target.type == BIN:
            item.state = IN_BIN
            target.contents[item.kind] = target.contents.get(item.kind, 0) + 1
            target.total_time += self.time - item.made_at
            self.in_bins[item.kind] = self.in_bins.get(item.kind, 0) + 1
            self.log(f"item {item.label()} into bin {target.name()}", logging)
        elif target.type == MACHINE:
            target.pieces.append(item)
        else:
            target.items.append(item)

    # Questions

    def show(self):
        self.output.append(f"time {self.time}")
        for y in range(1, self.height + 1):
            row = ""
            for x in range(1, self.width + 1):
                row += self.cells[(x, y)].symbol() if (x, y) in self.cells else "."
            self.output.append(row)

    def look(self, place):
        text = f"{place.name()}: {place.describe()}"
        if place.is_halted(self.time):
            text += f", halted until {place.halted_until}"
        self.output.append(text)

    def show_item(self, number):
        if number > len(self.items):
            raise CommandError(f"no item {number}")
        waiting = [(0, self.items[number - 1])]
        while waiting:
            depth, item = waiting.pop()
            self.output.append("  " * depth + item.describe())
            for piece in reversed(item.pieces):
                waiting.append((depth + 1, piece))

    def show_way(self, start, kind):
        """Search the ways from the start, one move further each time."""
        ends = {}
        seen = {(start.x, start.y)}
        current = [] if start.type == BIN else [start]
        moves = 0
        while current:
            moves += 1
            following = []
            for place in current:
                for direction in place.ways(kind):
                    target = self.target(place, direction)
                    if target is None or target.type == SOURCE:
                        continue
                    if target.type in (BIN, MACHINE):
                        accepted = (target.bin_takes(kind) if target.type == BIN
                                    else target.needs(kind))
                        if accepted and (target.y, target.x) not in ends:
                            ends[(target.y, target.x)] = moves
                    elif (target.x, target.y) not in seen:
                        seen.add((target.x, target.y))
                        following.append(target)
            current = following
        for distance, y, x in sorted([(ends[(y, x)], y, x) for y, x in ends]):
            place = self.cells[(x, y)]
            self.output.append(f"to {place.type} {place.name()}: {distance} moves")
        if not ends:
            self.output.append(f"{kind} goes nowhere")

    def show_circles(self):
        """Places from which each other can be reached are one circle."""
        after = {}
        before = {}
        inner = [place for place in self.places if place.type not in (SOURCE, MACHINE, BIN)]
        for place in inner:
            after[(place.y, place.x)] = []
            before[(place.y, place.x)] = []
        for place in inner:
            for direction in place.directions:
                dx, dy = STEPS[direction]
                target = (place.y + dy, place.x + dx)
                if place.type == ENTRANCE:
                    target = (place.partner.y, place.partner.x)
                if target in after:
                    after[(place.y, place.x)].append(target)
                    before[target].append((place.y, place.x))
        in_circle = set()
        for place in inner:
            start = (place.y, place.x)
            if start in in_circle:
                continue
            circle = reachable(start, after) & reachable(start, before)
            if circle:
                in_circle |= circle
                cells = " ".join([f"{x},{y}" for y, x in sorted(circle)])
                self.output.append(f"circle of {len(circle)}: {cells}")
        if not in_circle:
            self.output.append("no circles")

    def show_stuck(self, least):
        found = [item for item in self.items
                 if item.state == ON_FLOOR and self.time - item.since - 1 >= least]
        # The longest stuck first; the sort keeps the order of the numbers.
        for item in sorted(found, key=lambda item: item.since):
            ticks = self.time - item.since - 1
            self.output.append(f"item {item.label()} at {item.x},{item.y} for {ticks} ticks")
        if not found:
            self.output.append("nothing is stuck")

    def report(self):
        states = {ON_FLOOR: 0, IN_BIN: 0, USED: 0, LOST: 0}
        made = {}
        for item in self.items:
            states[item.state] += 1
            made[item.kind] = made.get(item.kind, 0) + 1
        self.output.append(f"time {self.time}, {len(self.items)} items: {states[IN_BIN]} in bins, "
                           f"{states[USED]} used, {states[LOST]} lost, "
                           f"{states[ON_FLOOR]} on the floor")
        for kind in sorted(made):
            self.output.append(f"{kind}: {made[kind]} made, {self.in_bins.get(kind, 0)} in bins")
        for place in self.places:
            if place.type == SOURCE:
                self.output.append(f"source {place.name()}: {place.made} of {place.count} made, "
                                   f"{place.blocked} times blocked")
        for place in self.places:
            if place.type == MACHINE:
                share = 100 * place.busy // self.time if self.time > 0 else 0
                text = f"machine {place.name()}: {place.made} made, busy {share}%"
                if place.service_every > 0:
                    text += f", {place.rests} rests"
                self.output.append(text)
        for place in self.places:
            if place.type == BIN:
                count = place.bin_count()
                mean = str(place.total_time // count) if count > 0 else "-"
                self.output.append(f"bin {place.name()}: {count} items, mean time {mean}")


def reachable(start, links):
    """All cells that can be reached from the start by one or more links."""
    found = set()
    waiting = [start]
    while waiting:
        for target in links[waiting.pop()]:
            if target not in found:
                found.add(target)
                waiting.append(target)
    return found


def is_recipe_name(text):
    if not "a" <= text[0] <= "z":
        return False
    return all(["a" <= char <= "z" or "0" <= char <= "9" for char in text])


def is_good_field(form, text):
    if form in RANGES:
        low, high = RANGES[form]
        return text.isdigit() and low <= int(text) <= high
    if form == "DIR":
        return text in DIRECTIONS
    if form == "RECIPE":
        return is_recipe_name(text)
    if form == "LAST":
        return text == "last"
    if form == "SWITCH":
        return text in ("on", "off")
    return len(text) == 1 and "A" <= text <= "Z"


def check_fields(command, fields):
    if command not in FORMS:
        raise CommandError(f"unknown command {command}")
    forms = FORMS[command]
    least, most = REPEATS.get(command, (len(forms), len(forms)))
    if not least <= len(fields) <= most:
        raise CommandError("wrong number of fields")
    for i, field in enumerate(fields):
        form = forms[min(i, len(forms) - 1)].rstrip("*")
        if not is_good_field(form, field):
            raise CommandError(f"bad field {field}")


class Factory:
    """Carries out the commands; keeps what stays when a new floor is made."""

    def __init__(self):
        self.output = []
        self.floor = None
        self.recipes = {}
        self.logging = False

    def add_recipe(self, fields):
        name = fields[0]
        if name in self.recipes:
            raise CommandError(f"recipe {name} is there already")
        self.recipes[name] = Recipe(name, int(fields[1]), fields[2], fields[3:])

    def build_belts(self, floor, fields):
        x = int(fields[0])
        y = int(fields[1])
        direction = fields[2]
        dx, dy = STEPS[direction]
        belts = []
        for i in range(int(fields[3])):
            floor.check_free(x + i * dx, y + i * dy)
            belts.append(Place(BELT, x + i * dx, y + i * dy, [direction]))
        floor.add(belts)

    def build_tunnel(self, floor, fields):
        x = int(fields[0])
        y = int(fields[1])
        direction = fields[2]
        dx, dy = STEPS[direction]
        end_x = x + int(fields[3]) * dx
        end_y = y + int(fields[3]) * dy
        floor.check_free(x, y)
        floor.check_free(end_x, end_y)
        entrance = Place(ENTRANCE, x, y, [direction])
        end = Place(TUNNEL_END, end_x, end_y, [direction])
        entrance.partner = end
        end.partner = entrance
        floor.add([entrance, end])

    def build(self, floor, type_name, fields):
        """Build one place of any type but belt and tunnel."""
        x = int(fields[0])
        y = int(fields[1])
        floor.check_free(x, y)
        place = Place(type_name, x, y, [field for field in fields[2:] if field in DIRECTIONS])
        if type_name in (SWITCH, SORTER) and place.directions[0] == place.directions[1]:
            raise CommandError("both ways are the same")
        if type_name == SOURCE:
            place.kind = fields[3]
            place.every = int(fields[4])
            place.count = int(fields[5])
        elif type_name == SORTER:
            place.kind = fields[2]
        elif type_name == STORE:
            place.size = int(fields[3])
            place.gives_last = len(fields) > 4
        elif type_name == MACHINE:
            if fields[3] not in self.recipes:
                raise CommandError(f"no recipe {fields[3]}")
            place.recipe = self.recipes[fields[3]]
        elif type_name == BIN:
            place.kinds = sorted(set(fields[2:]))
        floor.add([place])

    def turn(self, place, direction):
        if place.type in (SWITCH, SORTER, BIN):
            raise CommandError(f"a {place.type} cannot turn")
        if place.type in (ENTRANCE, TUNNEL_END):
            raise CommandError("a tunnel cannot turn")
        place.directions = [direction]

    def set_gate(self, place, is_open):
        if place.type != GATE:
            raise CommandError(f"{place.name()} is no gate")
        if place.is_open == is_open:
            state = "open" if is_open else "closed"
            raise CommandError(f"gate {place.name()} is {state} already")
        place.is_open = is_open

    def set_service(self, place, every, ticks):
        if place.type != MACHINE:
            raise CommandError(f"{place.name()} is no machine")
        place.service_every = every
        place.service_ticks = ticks
        place.finished = 0

    def run_until(self, floor, kind, wanted, most):
        count = floor.in_bins.get(kind, 0)
        if count >= wanted:
            raise CommandError(f"{count} {kind} are in bins already")
        ticks = 0
        while count < wanted and ticks < most:
            floor.tick(self.logging)
            ticks += 1
            count = floor.in_bins.get(kind, 0)
        only = "only " if count < wanted else ""
        self.output.append(f"{only}{count} {kind} in bins at {floor.time}")

    def run_place_command(self, floor, command, fields):
        """Carry out a command about the place at X Y."""
        place = floor.place_at(int(fields[0]), int(fields[1]))
        if command == "remove":
            floor.remove(place)
        elif command == "turn":
            self.turn(place, fields[2])
        elif command == "open":
            self.set_gate(place, True)
        elif command == "close":
            self.set_gate(place, False)
        elif command == "halt":
            place.halted_until = floor.time + int(fields[2])
        elif command == "look":
            floor.look(place)
        elif command == "service":
            self.set_service(place, int(fields[2]), int(fields[3]))
        else:
            floor.show_way(place, fields[2])

    def run_floor_command(self, floor, command, fields):
        if command == "belt":
            self.build_belts(floor, fields)
        elif command == "tunnel":
            self.build_tunnel(floor, fields)
        elif command in BUILDERS:
            self.build(floor, command, fields)
        elif command == "run":
            for _ in range(int(fields[0])):
                floor.tick(self.logging)
        elif command == "until":
            self.run_until(floor, fields[0], int(fields[1]), int(fields[2]))
        elif command == "show":
            floor.show()
        elif command == "item":
            floor.show_item(int(fields[0]))
        elif command == "circles":
            floor.show_circles()
        elif command == "stuck":
            floor.show_stuck(int(fields[0]))
        elif command == "report":
            floor.report()
        else:
            self.run_place_command(floor, command, fields)

    def run_command(self, command, fields):
        check_fields(command, fields)
        if command == "floor":
            self.floor = Floor(int(fields[0]), int(fields[1]), self.output)
        elif command == "recipe":
            self.add_recipe(fields)
        elif command == "log":
            self.logging = fields[0] == "on"
        elif self.floor is None:
            raise CommandError("no floor")
        else:
            self.run_floor_command(self.floor, command, fields)


def main():
    factory = Factory()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            factory.run_command(words[0], words[1:])
        except CommandError as error:
            factory.output.append(f"line {number}: {error}")
    for text in factory.output:
        print(text)


main()
