import re
import sys


class Bad(Exception):
    def __init__(self, text, line=None):
        super().__init__(text)
        self.text, self.line = text, line


def num(low, high):
    def check(field):
        if not (field.isdigit() and low <= int(field) <= high):
            raise ValueError
        return int(field)
    return check


def word(*choices):
    def check(field):
        if field not in choices:
            raise ValueError
        return field
    return check


def fields_of(form, rest):
    """form: list of checkers; a list in the last place means one or more; None: anything."""
    least = len(form)
    if form and isinstance(form[-1], tuple):
        checker, low, high = form[-1]
        if not least - 1 + low <= len(rest) <= least - 1 + high:
            raise Bad("wrong number of fields")
        checks = form[:-1] + [checker] * (len(rest) - least + 1)
    else:
        if len(rest) != least:
            raise Bad("wrong number of fields")
        checks = form
    out = []
    for check, field in zip(checks, rest):
        try:
            out.append(check(field))
        except ValueError:
            raise Bad("bad field " + field) from None
    return out


def drive(forms, blocks, texts, app):
    """forms: word -> form; blocks: words with a block; texts: words whose handler gets (line, column)."""
    lines = sys.stdin.read().split("\n")
    out = []
    app.out = out
    at = 0
    while at < len(lines):
        number, line = at + 1, lines[at]
        at += 1
        words = line.split()
        if not words or words[0][0] == "#":
            continue
        name = words[0]
        block, closed = [], False
        if name in blocks:
            while at < len(lines):
                inner = lines[at].split()
                at += 1
                if inner == ["end"]:
                    closed = True
                    break
                if inner and inner[0][0] != "#":
                    block.append((at, inner))
        mark = len(out)
        try:
            if name in texts:
                if len(words) == 1:
                    raise Bad("wrong number of fields")
                getattr(app, "do_" + name)(line.rstrip(), line.index(name) + len(name))
                continue
            if name not in forms:
                raise Bad("unknown command " + name)
            args = fields_of(forms[name], words[1:])
            if name in blocks:
                if not closed:
                    raise Bad(name + " without end")
                args.append(block)
            app.line = number
            getattr(app, "do_" + name)(*args)
        except Bad as bad:
            del out[mark:]
            out.append("line %d: %s" % (bad.line or number, bad.text))
    if out:
        sys.stdout.write("\n".join(out) + "\n")

DIRS = {"north": (0, -1), "east": (1, 0), "south": (0, 1), "west": (-1, 0)}
ARROWS = {"north": "^", "east": ">", "south": "v", "west": "<"}


def kind(field):
    if len(field) != 1 or not "A" <= field <= "Z":
        raise ValueError
    return field


def name(field):
    if not re.fullmatch("[a-z][a-z0-9]*", field):
        raise ValueError
    return field


way = word(*DIRS)


class Item:
    def __init__(self, number, kind, spot, time, parts=()):
        self.number, self.kind, self.made_at, self.made, self.parts = number, kind, spot, time, parts
        self.moves, self.state, self.spot, self.came = 0, "at", spot, time

    def __str__(self):
        return "%d (%s)" % (self.number, self.kind)


class Place:
    """A place that keeps up to `room` items and gives them in one direction."""
    word, room = "belt", 1

    def __init__(self, spot, way=None):
        self.spot, self.way, self.items, self.halted, self.gave = spot, way, [], 0, -1

    def takes(self, kind):
        return len(self.items) < self.room

    def fits(self, kind):
        """Could an item of this kind ever come in here?"""
        return True

    is_end = False

    def take(self, item, floor):
        self.items.append(item)

    def first(self):
        return self.items[0] if self.items else None

    def ways(self, kind):
        """Directions to try for the next item."""
        return [self.way]

    def exits(self, kind=None):
        return [self.way]

    def given(self, way):
        self.items.pop(0)

    def all_items(self):
        return self.items

    def letter(self):
        return self.items[0].kind if self.items else ARROWS[self.way]

    def content(self):
        return "item %s" % self.items[0] if self.items else "empty"

    def look(self):
        return "belt %s, %s" % (self.way, self.content())


class Gate(Place):
    word, open = "gate", True

    def ways(self, kind):
        return [self.way] if self.open else []

    def letter(self):
        return self.items[0].kind if self.items else "|" if self.open else "="

    def look(self):
        return "gate %s, %s, %s" % (self.way, "open" if self.open else "closed", self.content())


class Entrance(Place):
    """The beginning of a tunnel; its way is the cell where the tunnel ends."""
    word = "tunnel"

    def __init__(self, spot, way, exit_):
        super().__init__(spot)
        self.direction, self.other = way, exit_

    def ways(self, kind=None):
        return [self.other]

    exits = ways

    def letter(self):
        return self.items[0].kind if self.items else "("

    def look(self):
        return "tunnel %s to %d,%d, %s" % (self.direction, *self.other, self.content())


class Exit(Entrance):
    def ways(self, kind=None):
        return [self.direction]

    exits = ways

    def letter(self):
        return self.items[0].kind if self.items else ")"

    def look(self):
        return "tunnel end %s from %d,%d, %s" % (self.direction, *self.other, self.content())


class Source(Place):
    word = "source"

    def __init__(self, spot, way, kind, every, count):
        super().__init__(spot, way)
        self.kind, self.every, self.count, self.made, self.missed = kind, every, count, 0, 0

    def takes(self, kind):
        return False

    fits = takes

    def letter(self):
        return "*"

    def look(self):
        return "source %s, %s every %d, %d of %d made, %s" % (self.way, self.kind, self.every, self.made, self.count, self.content())


class Switch(Place):
    word = "switch"

    def __init__(self, spot, one, two):
        super().__init__(spot)
        self.next = [one, two]
        self.both = [one, two]

    def ways(self, kind):
        return list(self.next)

    def exits(self, kind=None):
        return self.both

    def given(self, way):
        self.items.pop(0)
        self.next = [w for w in self.both if w != way] + [way]

    def letter(self):
        return self.items[0].kind if self.items else "%"

    def look(self):
        return "switch %s %s, next %s, %s" % (*self.both, self.next[0], self.content())


class Sorter(Place):
    word = "sorter"

    def __init__(self, spot, kind, one, two):
        super().__init__(spot)
        self.kind, self.one, self.two = kind, one, two

    def ways(self, kind):
        return [self.one if kind == self.kind else self.two]

    def exits(self, kind=None):
        return self.ways(kind) if kind else [self.one, self.two]

    def letter(self):
        return self.items[0].kind if self.items else "?"

    def look(self):
        return "sorter %s %s %s, %s" % (self.kind, self.one, self.two, self.content())


class Shelf(Place):
    word = "store"

    def __init__(self, spot, way, room, last):
        super().__init__(spot, way)
        self.room, self.last = room, last

    def first(self):
        return self.items[-1 if self.last else 0] if self.items else None

    def given(self, way):
        self.items.pop(-1 if self.last else 0)

    def letter(self):
        return "#"

    def look(self):
        return "store %s%s, %d of %d" % (self.way, " last" if self.last else "", len(self.items), self.room) + (": " + ", ".join(map(str, self.items)) if self.items else "")


class Machine(Place):
    word, is_end = "machine", True

    def __init__(self, spot, way, title, recipe):
        super().__init__(spot, way)
        self.title, (self.ticks, self.product, self.needs) = title, recipe
        self.pieces, self.working, self.left, self.busy, self.made = [], [], 0, 0, 0
        self.service, self.rests = None, 0      # service: EVERY, TICKS and how many items are still to come

    def rest(self, floor):
        """At the end of a tick: the machine may be halted for its service."""
        if self.service and self.service[2] == 0:
            every, ticks, _ = self.service
            self.service = [every, ticks, every]
            self.rests += 1
            self.halted = floor.time + 1 + ticks
            floor.say("machine %d,%d rests until %d" % (*self.spot, self.halted))

    def fits(self, kind):
        return kind in self.needs

    def takes(self, kind):
        return sum(i.kind == kind for i in self.pieces) < self.needs.count(kind)

    def take(self, item, floor):
        self.pieces.append(item)

    def all_items(self):
        return self.items + self.working + self.pieces

    def letter(self):
        return "&"

    def work(self, floor):
        if self.working:
            self.left -= 1
            self.busy += 1
            if self.left == 0:
                item = floor.make(self.product, self.spot, tuple(self.working))
                for piece in self.working:
                    piece.state = "used"
                    piece.used = item.number
                floor.say("item %s made of %s at %d,%d" % (item, ", ".join(str(p.number) for p in self.working), *self.spot))
                self.working = []
                self.items = [item]
                self.made += 1
                if self.service:
                    self.service[2] -= 1
        elif not self.items and len(self.pieces) == len(self.needs):
            self.working, self.pieces, self.left = self.pieces, [], self.ticks
            floor.say("machine %d,%d starts" % self.spot)

    def look(self):
        text = "machine %s, %s, %s" % (self.way, self.title, "working, %d left" % self.left if self.working else "idle")
        if self.pieces:
            text += ", pieces: " + ", ".join(map(str, self.pieces))
        text += ", finished: %s" % self.items[0] if self.items else ""
        return text + (", rests after %d more" % self.service[2] if self.service else "")


class Bin(Place):
    word, is_end = "bin", True

    def __init__(self, spot, kinds):
        super().__init__(spot)
        self.kinds, self.got, self.time = sorted(set(kinds)), [], 0

    def takes(self, kind):
        return not self.kinds or kind in self.kinds

    fits = takes

    def take(self, item, floor):
        item.state = "bin"
        self.got.append(item)
        floor.binned[item.kind] = floor.binned.get(item.kind, 0) + 1
        self.time += floor.time - item.made
        floor.say("item %s into bin %d,%d" % (item, *self.spot))

    def exits(self, kind=None):
        return []

    def letter(self):
        return "o"

    def look(self):
        text = "bin for %s, %d items" % (" ".join(self.kinds) or "all kinds", len(self.got))
        kinds = sorted({i.kind for i in self.got})
        return text + (": " + ", ".join("%s %d" % (k, sum(i.kind == k for i in self.got)) for k in kinds) if kinds else "")


class Floor:
    def __init__(self, width, height, app):
        self.width, self.height, self.app = width, height, app
        self.places, self.order, self.items, self.time, self.binned = {}, [], [], 0, {}

    def say(self, text):
        if self.app.log:
            self.app.out.append("%d: %s" % (self.time, text))

    def make(self, kind, spot, parts=()):
        item = Item(len(self.items) + 1, kind, spot, self.time, parts)
        self.items.append(item)
        return item

    def sort(self):
        self.order = sorted(self.places.values(), key=lambda p: (p.spot[1], p.spot[0]))

    def next(self, spot, way):
        """The place in a direction, or in a cell, from here."""
        if way not in DIRS:
            return self.places.get(way)
        return self.places.get((spot[0] + DIRS[way][0], spot[1] + DIRS[way][1]))

    def tick(self):
        now = self.time
        active = [p for p in self.order if p.halted <= now]
        for p in active:
            if p.word == "source" and now % p.every == 0 and p.made < p.count:
                if p.items:
                    p.missed += 1
                else:
                    p.items.append(self.make(p.kind, p.spot))
                    p.made += 1
                    self.say("item %s made at %d,%d" % (p.items[0], *p.spot))
        for p in active:
            if p.word == "machine":
                p.work(self)
        moved = True
        while moved:
            moved = False
            for p in active:
                item = p.first()
                if item is None or item.moved_in == now or p.gave == now:
                    continue
                for way in p.ways(item.kind):
                    goal = self.next(p.spot, way)
                    if goal and goal.halted <= now and goal.takes(item.kind):
                        p.given(way)
                        p.gave = now
                        item.moved_in, item.came, item.spot = now, now, goal.spot
                        item.moves += 1
                        goal.take(item, self)
                        moved = True
                        break
        for p in active:
            if p.word == "machine":
                p.rest(self)
        self.time += 1


Item.moved_in = -1


class App:
    def __init__(self):
        self.floor, self.recipes, self.log = None, {}, False

    # ------------------------------------------------- help
    def need_floor(self):
        if not self.floor:
            raise Bad("no floor")
        return self.floor

    def inside(self, x, y):
        f = self.need_floor()
        if x > f.width or y > f.height:
            raise Bad("%d,%d is not on the floor" % (x, y))
        return f

    def free(self, x, y):
        if (x, y) in self.inside(x, y).places:
            raise Bad("%d,%d is taken" % (x, y))

    def at(self, x, y):
        place = self.inside(x, y).places.get((x, y))
        if not place:
            raise Bad("nothing at %d,%d" % (x, y))
        return place

    def put(self, place):
        self.floor.places[place.spot] = place
        self.floor.sort()

    # ------------------------------------------------- building
    def do_floor(self, w, h):
        self.floor = Floor(w, h, self)

    def do_recipe(self, title, ticks, kinds):
        raise NotImplementedError

    def do_belt(self, x, y, way, length):
        dx, dy = DIRS[way]
        cells = [(x + k * dx, y + k * dy) for k in range(length)]
        for cx, cy in cells:
            if cx < 1 or cy < 1:
                self.need_floor()
                raise Bad("%d,%d is not on the floor" % (cx, cy))
            self.free(cx, cy)
        for cell in cells:
            self.put(Place(cell, way))

    def do_tunnel(self, x, y, way, length):
        dx, dy = DIRS[way]
        begin, end = (x, y), (x + length * dx, y + length * dy)
        self.free(x, y)
        if end[0] < 1 or end[1] < 1:
            raise Bad("%d,%d is not on the floor" % end)
        self.free(*end)
        self.put(Entrance(begin, way, end))
        self.put(Exit(end, way, begin))

    def do_source(self, x, y, way, kind, every, count):
        self.free(x, y)
        self.put(Source((x, y), way, kind, every, count))

    def two(self, one, two):
        if one == two:
            raise Bad("both ways are the same")

    def do_switch(self, x, y, one, two):
        self.free(x, y)
        self.two(one, two)
        self.put(Switch((x, y), one, two))

    def do_sorter(self, x, y, kind, one, two):
        self.free(x, y)
        self.two(one, two)
        self.put(Sorter((x, y), kind, one, two))

    def do_store(self, x, y, way, size, last=None):
        self.free(x, y)
        self.put(Shelf((x, y), way, size, last))

    def do_gate(self, x, y, way):
        self.free(x, y)
        self.put(Gate((x, y), way))

    def do_machine(self, x, y, way, title):
        self.free(x, y)
        if title not in self.recipes:
            raise Bad("no recipe " + title)
        self.put(Machine((x, y), way, title, self.recipes[title]))

    def do_bin(self, x, y, *kinds):
        self.free(x, y)
        self.put(Bin((x, y), kinds))

    def do_remove(self, x, y):
        place = self.at(x, y)
        for spot in [place.spot] + ([place.other] if place.word == "tunnel" else []):
            for item in self.floor.places.pop(spot).all_items():
                item.state, item.lost = "lost", self.floor.time
        self.floor.sort()

    def do_turn(self, x, y, way):
        place = self.at(x, y)
        if place.way is None:
            raise Bad("a %s cannot turn" % place.word)
        place.way = way

    def swing(self, x, y, open_):
        place = self.at(x, y)
        if place.word != "gate":
            raise Bad("%d,%d is no gate" % (x, y))
        if place.open == open_:
            raise Bad("gate %d,%d is %s already" % (x, y, "open" if open_ else "closed"))
        place.open = open_

    def do_open(self, x, y):
        self.swing(x, y, True)

    def do_close(self, x, y):
        self.swing(x, y, False)

    def do_halt(self, x, y, ticks):
        self.at(x, y).halted = self.floor.time + ticks

    def do_service(self, x, y, every, ticks):
        place = self.at(x, y)
        if place.word != "machine":
            raise Bad("%d,%d is no machine" % (x, y))
        place.service = [every, ticks, every]

    def do_log(self, state):
        self.log = state == "on"

    # ------------------------------------------------- time
    def do_run(self, ticks):
        f = self.need_floor()
        for _ in range(ticks):
            f.tick()

    def in_bins(self, kind):
        return self.floor.binned.get(kind, 0)

    def do_until(self, kind, count, most):
        f = self.need_floor()
        have = self.in_bins(kind)
        if have >= count:
            raise Bad("%d %s are in bins already" % (have, kind))
        while most and have < count:
            f.tick()
            most -= 1
            have = self.in_bins(kind)
        self.out.append("%s%d %s in bins at %d" % ("only " if have < count else "", have, kind, f.time))

    # ------------------------------------------------- reports
    def do_show(self):
        f = self.need_floor()
        self.out.append("time %d" % f.time)
        for y in range(1, f.height + 1):
            self.out.append("".join(f.places[x, y].letter() if (x, y) in f.places else "." for x in range(1, f.width + 1)))

    def do_look(self, x, y):
        place = self.at(x, y)
        self.out.append("%d,%d: %s" % (x, y, place.look()) + (", halted until %d" % place.halted if place.halted > self.floor.time else ""))

    def where(self, item):
        if item.state == "lost":
            return "lost at %d,%d at %d" % (*item.spot, item.lost)
        if item.state == "used":
            return "used in item %d" % item.used
        if item.state == "bin":
            return "in bin %d,%d since %d" % (*item.spot, item.came)
        return "at %d,%d" % item.spot

    def do_item(self, number):
        f = self.need_floor()
        if number > len(f.items):
            raise Bad("no item %d" % number)
        stack = [(f.items[number - 1], 0)]
        while stack:
            item, depth = stack.pop()
            self.out.append("%sitem %s: made at %d,%d at %d, %d moves, %s" % ("  " * depth, item, *item.made_at, item.made, item.moves, self.where(item)))
            stack += [(p, depth + 1) for p in item.parts[::-1]]

    def do_way(self, x, y, kind):
        self.at(x, y)
        f = self.floor
        far, edge, steps = {}, [(x, y)], 0
        while edge:
            steps += 1
            new = []
            for spot in edge:
                for way in f.places[spot].exits(kind):
                    goal = f.next(spot, way)
                    if goal and goal.fits(kind) and goal.spot not in far:
                        far[goal.spot] = steps
                        if not goal.is_end:
                            new.append(goal.spot)
            edge = new
        ends = sorted((n, s[1], s[0]) for s, n in far.items() if f.places[s].is_end)
        for n, ty, tx in ends:
            self.out.append("to %s %d,%d: %d moves" % (f.places[tx, ty].word, tx, ty, n))
        if not ends:
            self.out.append("%s goes nowhere" % kind)

    def do_circles(self):
        f = self.need_floor()
        reach = {}
        for p in f.order:
            seen, stack = set(), [p] if not p.is_end else []
            while stack:
                here = stack.pop()
                for way in here.exits():
                    goal = f.next(here.spot, way)
                    if goal and not goal.is_end and goal.word != "source" and goal.spot not in seen:
                        seen.add(goal.spot)
                        stack.append(goal)
            reach[p.spot] = seen
        done = set()
        for p in f.order:
            if p.spot in reach[p.spot] and p.spot not in done:
                ring = [q.spot for q in f.order if q.spot in reach[p.spot] and p.spot in reach[q.spot]]
                done.update(ring)
                self.out.append("circle of %d: %s" % (len(ring), " ".join("%d,%d" % s for s in ring)))
        if not done:
            self.out.append("no circles")

    def do_stuck(self, ticks):
        f = self.need_floor()
        found = [item for item in f.items if item.state == "at" and f.time - item.came - 1 >= ticks]
        for item in sorted(found, key=lambda item: (item.came, item.number)):
            self.out.append("item %s at %d,%d for %d ticks" % (item, *item.spot, f.time - item.came - 1))
        if not found:
            self.out.append("nothing is stuck")

    def do_report(self):
        f = self.need_floor()
        states = [i.state for i in f.items]
        self.out.append("time %d, %d items: %d in bins, %d used, %d lost, %d on the floor" % (
            f.time, len(states), states.count("bin"), states.count("used"), states.count("lost"), states.count("at")))
        for k in sorted({i.kind for i in f.items}):
            mine = [i for i in f.items if i.kind == k]
            self.out.append("%s: %d made, %d in bins" % (k, len(mine), sum(i.state == "bin" for i in mine)))
        for p in f.order:
            if p.word == "source":
                self.out.append("source %d,%d: %d of %d made, %d times blocked" % (*p.spot, p.made, p.count, p.missed))
        for p in f.order:
            if p.word == "machine":
                rests = ", %d rests" % p.rests if p.service else ""
                self.out.append("machine %d,%d: %d made, busy %d%%%s" % (*p.spot, p.made, p.busy * 100 // f.time if f.time else 0, rests))
        for p in f.order:
            if p.word == "bin":
                self.out.append("bin %d,%d: %d items, mean time %s" % (*p.spot, len(p.got), p.time // len(p.got) if p.got else "-"))


def do_recipe(self, title, ticks, product, *needs):
    if title in self.recipes:
        raise Bad("recipe %s is there already" % title)
    self.recipes[title] = (ticks, product, list(needs))


App.do_recipe = do_recipe
X = num(1, 99)
FORMS = {
    "floor": [num(1, 60), num(1, 30)], "recipe": [name, num(1, 999), kind, (kind, 1, 6)], "belt": [X, X, way, num(1, 60)],
    "source": [X, X, way, kind, num(1, 999), num(1, 9999)], "switch": [X, X, way, way], "sorter": [X, X, kind, way, way],
    "store": [X, X, way, num(1, 99), (word("last"), 0, 1)],
    "tunnel": [X, X, way, num(2, 20)], "service": [X, X, num(1, 999), num(1, 999)], "gate": [X, X, way], "machine": [X, X, way, name], "bin": [X, X, (kind, 0, 26)],
    "remove": [X, X], "turn": [X, X, way], "open": [X, X], "close": [X, X], "halt": [X, X, num(1, 9999)], "log": [word("on", "off")],
    "run": [num(1, 10000)], "until": [kind, num(1, 9999), num(1, 10000)], "show": [], "look": [X, X], "item": [num(1, 999999)],
    "way": [X, X, kind], "circles": [], "stuck": [num(1, 9999)], "report": []}

if __name__ == "__main__":
    drive(FORMS, (), (), App())
