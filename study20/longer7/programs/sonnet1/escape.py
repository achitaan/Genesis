"""Find the quickest way out of an escape room building.

Parser reads the records into a Building.  Solver explores every reachable
situation, measures each one's distance to the goal, and then walks from the
start choosing the alphabetically first action that stays on a best plan.
"""
import heapq
import re
import sys
from dataclasses import dataclass, field

HELD = "+held"
GONE = "+gone"   # used up, or not crafted yet
# (the "+" keeps these apart from room names)


class LineError(Exception):
    """A bad line; the text is the message to print."""


def bad_record():
    return LineError("bad record")


def require(condition):
    if not condition:
        raise bad_record()


def parse_name(word):
    require(re.fullmatch(r"[a-z]{1,10}", word))
    return word


def parse_number(word, low, high):
    require(re.fullmatch(r"[0-9]+", word))
    digits = word.lstrip("0") or "0"
    require(len(digits) <= len(str(high)) and low <= int(digits) <= high)
    return int(digits)


# ---------------------------------------------------------------- building

@dataclass
class Item:
    weight: int
    room: str = GONE                 # where it lies at the start
    parts: tuple = None              # set for crafted items


@dataclass
class Door:
    rooms: frozenset
    minutes: int
    key: str = None
    lever: str = None
    lever_down: bool = False

    def other(self, room):
        (result,) = self.rooms - {room}
        return result


@dataclass
class Building:
    rooms: dict = field(default_factory=dict)    # name -> is dark
    items: dict = field(default_factory=dict)    # name -> Item
    levers: dict = field(default_factory=dict)   # name -> room
    doors: dict = field(default_factory=dict)    # frozenset -> Door
    start: str = None
    limit: int = 10
    lamp: str = None
    goal_room: str = None
    goal_items: frozenset = frozenset()

    def doors_of(self, room):
        return [d for d in self.doors.values() if room in d.rooms]

    def describe(self):
        if not self.rooms:
            return ["empty building"]
        lines = []
        for room in sorted(self.rooms):
            lines.append(room + (" (dark)" if self.rooms[room] else ""))
            for door in sorted(self.doors_of(room),
                               key=lambda d: d.other(room)):
                text = f"  door to {door.other(room)}, {door.minutes} min"
                if door.key:
                    text += f", key {door.key}"
                elif door.lever:
                    position = "down" if door.lever_down else "up"
                    text += f", lever {door.lever} {position}"
                lines.append(text)
            for name in sorted(self.items):
                if self.items[name].room == room:
                    weight = self.items[name].weight
                    lines.append(f"  item {name}, weight {weight}")
            lines += [f"  lever {name}" for name in sorted(self.levers)
                      if self.levers[name] == room]
        for name in sorted(self.items):
            item = self.items[name]
            if item.parts:
                first, second = item.parts
                lines.append(f"craft {name} from {first} and {second}, "
                             f"weight {item.weight}")
        return lines


# ----------------------------------------------------------------- solving

@dataclass(frozen=True)
class State:
    room: str
    places: tuple        # place of each item, in the order of Solver.names
    unlocked: frozenset  # room pairs of unlocked doors
    down: frozenset      # levers that are down


class Solver:
    def __init__(self, building):
        self.building = building
        self.names = sorted(building.items)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.doors = {room: [] for room in building.rooms}
        for door in building.doors.values():
            for room in door.rooms:
                self.doors[room].append(door)

    def start_state(self):
        places = tuple(self.building.items[n].room for n in self.names)
        return State(self.building.start, places, frozenset(), frozenset())

    def place(self, state, name):
        return state.places[self.index[name]]

    def held(self, state):
        return [n for n, p in zip(self.names, state.places) if p == HELD]

    def is_goal(self, state):
        return (state.room == self.building.goal_room
                and all(self.place(state, name) == HELD
                        for name in self.building.goal_items))

    def moved(self, state, changes):
        places = list(state.places)
        for name, place in changes.items():
            places[self.index[name]] = place
        return tuple(places)

    def actions(self, state):
        """Yield (text, minutes, next state) for every possible action."""
        building = self.building
        room, places = state.room, state.places
        unlocked, down = state.unlocked, state.down
        load = sum(building.items[n].weight for n in self.held(state))

        for door in self.doors[room]:
            other = door.other(room)
            locked = door.key and door.rooms not in unlocked
            blocked = door.lever and (door.lever in down) != door.lever_down
            if not locked and not blocked:
                yield (f"go {other}", door.minutes,
                       State(other, places, unlocked, down))
            if locked and self.place(state, door.key) == HELD:
                yield (f"unlock {other}", 1,
                       State(room, self.moved(state, {door.key: GONE}),
                             unlocked | {door.rooms}, down))

        for lever, where in building.levers.items():
            if where == room:
                yield (f"pull {lever}", 1,
                       State(room, places, unlocked, down ^ {lever}))

        lamp = building.lamp
        lit = (not building.rooms[room]
               or (lamp is not None
                   and self.place(state, lamp) in (HELD, room)))
        for name, place in zip(self.names, places):
            item = building.items[name]
            if place == room and lit and load + item.weight <= building.limit:
                yield (f"take {name}", 1,
                       State(room, self.moved(state, {name: HELD}),
                             unlocked, down))
            elif place == HELD:
                yield (f"drop {name}", 1,
                       State(room, self.moved(state, {name: room}),
                             unlocked, down))
            if item.parts and all(self.place(state, p) == HELD
                                  for p in item.parts):
                total = load + item.weight - sum(
                    building.items[p].weight for p in item.parts)
                if total <= building.limit:
                    changes = {p: GONE for p in item.parts}
                    changes[name] = HELD
                    yield (f"craft {name}", 2,
                           State(room, self.moved(state, changes),
                                 unlocked, down))

    def explore(self):
        """Return {state: [(text, minutes, next)]} for all reachable states."""
        start = self.start_state()
        graph = {}
        pending = [start]
        seen = {start}
        while pending:
            state = pending.pop()
            graph[state] = ([] if self.is_goal(state)
                            else list(self.actions(state)))
            for _, _, following in graph[state]:
                if following not in seen:
                    seen.add(following)
                    pending.append(following)
        return graph

    def distances(self, graph):
        """Return {state: (minutes, actions)} to reach the goal."""
        reverse = {state: [] for state in graph}
        for state, edges in graph.items():
            for _, minutes, following in edges:
                reverse[following].append((state, minutes))
        best = {state: (0, 0) for state in graph if self.is_goal(state)}
        queue = [(cost, i, state)
                 for i, (state, cost) in enumerate(best.items())]
        counter = len(queue)        # tie-breaker: states are not ordered
        while queue:
            cost, _, state = heapq.heappop(queue)
            if cost > best[state]:
                continue
            for previous, minutes in reverse[state]:
                candidate = (cost[0] + minutes, cost[1] + 1)
                if previous not in best or candidate < best[previous]:
                    best[previous] = candidate
                    heapq.heappush(queue, (candidate, counter, previous))
                    counter += 1
        return best

    def solve(self):
        graph = self.explore()
        best = self.distances(graph)
        state = self.start_state()
        if state not in best:
            rooms = sorted({s.room for s in graph})
            return ["no way out", "reachable: " + ", ".join(rooms)]
        minutes, count = best[state]
        lines = [f"plan: {minutes} minutes, {count} actions"]
        elapsed = 0
        while best[state] != (0, 0):
            remaining = best[state]
            text, cost, state = min(
                (edge for edge in graph[state]
                 if edge[2] in best
                 and (best[edge[2]][0] + edge[1],
                      best[edge[2]][1] + 1) == remaining),
                key=lambda edge: edge[0])
            elapsed += cost
            lines.append(f"{elapsed:>4} {text}")
        items = ", ".join(self.held(state)) or "nothing"
        lines.append(f"end: {state.room} with {items}")
        return lines


# ----------------------------------------------------------------- parsing

class Parser:
    def __init__(self):
        self.building = Building()
        self.records = {
            "room": self.room, "item": self.item, "lever": self.lever,
            "craft": self.craft, "door": self.door, "start": self.start,
            "limit": self.limit, "lamp": self.lamp, "goal": self.goal,
            "describe": self.describe, "solve": self.solve,
        }

    def record(self, words):
        """Apply one record and return the lines to print."""
        handler = self.records.get(words[0])
        if handler is None:
            raise bad_record()
        return handler(words[1:]) or []

    # -- name checks

    def new_name(self, name):
        building = self.building
        if any(name in group for group in
               (building.rooms, building.items, building.levers)):
            raise LineError(f"duplicate name {name}")

    @staticmethod
    def known(kind, group, name):
        if name not in group:
            raise LineError(f"unknown {kind} {name}")

    def known_room(self, name):
        self.known("room", self.building.rooms, name)

    def known_item(self, name):
        self.known("item", self.building.items, name)

    # -- records: each checks form, then names, then extras, then applies

    def room(self, args):
        require(len(args) == 1 or (len(args) == 2 and args[1] == "dark"))
        name = parse_name(args[0])
        self.new_name(name)
        self.building.rooms[name] = len(args) == 2

    def item(self, args):
        require(len(args) == 3)
        name, room = parse_name(args[0]), parse_name(args[1])
        weight = parse_number(args[2], 0, 99)
        self.new_name(name)
        self.known_room(room)
        self.building.items[name] = Item(weight, room)

    def lever(self, args):
        require(len(args) == 2)
        name, room = parse_name(args[0]), parse_name(args[1])
        self.new_name(name)
        self.known_room(room)
        self.building.levers[name] = room

    def craft(self, args):
        require(len(args) == 4)
        name, first, second = (parse_name(word) for word in args[:3])
        weight = parse_number(args[3], 0, 99)
        self.new_name(name)
        self.known_item(first)
        self.known_item(second)
        if first == second:
            raise LineError("same part twice")
        self.building.items[name] = Item(weight, parts=(first, second))

    def door(self, args):
        require(len(args) in (3, 5, 6))
        first, second = parse_name(args[0]), parse_name(args[1])
        minutes = parse_number(args[2], 1, 99)
        key = lever = None
        lever_down = False
        if len(args) == 5:
            require(args[3] == "key")
            key = parse_name(args[4])
        elif len(args) == 6:
            require(args[3] == "lever" and args[5] in ("up", "down"))
            lever = parse_name(args[4])
            lever_down = args[5] == "down"
        self.known_room(first)
        self.known_room(second)
        if key:
            self.known_item(key)
        if lever:
            self.known("lever", self.building.levers, lever)
        if first == second:
            raise LineError("door to itself")
        pair = frozenset((first, second))
        if pair in self.building.doors:
            raise LineError("duplicate door")
        self.building.doors[pair] = Door(pair, minutes, key, lever,
                                         lever_down)

    def start(self, args):
        require(len(args) == 1)
        room = parse_name(args[0])
        self.known_room(room)
        self.building.start = room

    def limit(self, args):
        require(len(args) == 1)
        self.building.limit = parse_number(args[0], 0, 99)

    def lamp(self, args):
        require(len(args) == 1)
        item = parse_name(args[0])
        self.known_item(item)
        self.building.lamp = item

    def goal(self, args):
        require(args)
        names = [parse_name(word) for word in args]
        self.known_room(names[0])
        for item in names[1:]:
            self.known_item(item)
        self.building.goal_room = names[0]
        self.building.goal_items = frozenset(names[1:])

    def describe(self, args):
        require(not args)
        return self.building.describe()

    def solve(self, args):
        require(not args)
        if self.building.start is None:
            raise LineError("no start")
        if self.building.goal_room is None:
            raise LineError("no goal")
        return Solver(self.building).solve()


def main():
    sys.stdout.reconfigure(encoding="utf-8")
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    parser = Parser()
    for number, raw in enumerate(text.split("\n"), 1):
        words = [w for w in raw.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            output = parser.record(words)
        except LineError as error:
            output = [f"line {number}: {error}"]
        for line in output:
            print(line)


if __name__ == "__main__":
    main()
