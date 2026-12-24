#!/usr/bin/env python3
"""Find the quickest way out of an escape room building."""
import heapq
import re
import sys
from dataclasses import dataclass, field

NAME = re.compile(r"[a-z]{1,10}")

# Item locations other than a room name.
HELD = 1
GONE = 2  # used up, or not yet made


class RecordError(Exception):
    """A failure that is reported for the current input line."""


def bad_record():
    return RecordError("bad record")


# ---------------------------------------------------------------- building

@dataclass
class Item:
    weight: int
    room: str | None  # None for crafted items
    parts: tuple = ()


@dataclass
class Door:
    minutes: int
    key: str | None = None
    lever: str | None = None
    lever_down: bool = False


@dataclass
class Building:
    rooms: dict = field(default_factory=dict)   # name -> is dark
    items: dict = field(default_factory=dict)   # name -> Item
    levers: dict = field(default_factory=dict)  # name -> room
    doors: dict = field(default_factory=dict)   # room -> {other room: Door}
    start: str | None = None
    limit: int = 10
    lamp: str | None = None
    goal_room: str | None = None
    goal_items: frozenset = frozenset()

    # Name checks, used while reading records.
    def new(self, name):
        if name in self.rooms or name in self.items or name in self.levers:
            raise RecordError(f"duplicate name {name}")

    def room(self, name):
        if name not in self.rooms:
            raise RecordError(f"unknown room {name}")

    def item(self, name):
        if name not in self.items:
            raise RecordError(f"unknown item {name}")

    def lever(self, name):
        if name not in self.levers:
            raise RecordError(f"unknown lever {name}")


# ---------------------------------------------------------------- records

def form(condition):
    if not condition:
        raise bad_record()


def names(*words):
    form(all(NAME.fullmatch(w) for w in words))


def number(word, low, high):
    form(re.fullmatch(r"[0-9]+", word))
    digits = word.lstrip("0") or "0"
    form(len(digits) <= 2 and low <= int(digits) <= high)
    return int(digits)


def rec_room(building, args):
    form(len(args) == 1 or (len(args) == 2 and args[1] == "dark"))
    names(args[0])
    building.new(args[0])
    building.rooms[args[0]] = len(args) == 2
    building.doors[args[0]] = {}


def rec_item(building, args):
    form(len(args) == 3)
    name, room = args[:2]
    names(name, room)
    weight = number(args[2], 0, 99)
    building.new(name)
    building.room(room)
    building.items[name] = Item(weight, room)


def rec_lever(building, args):
    form(len(args) == 2)
    name, room = args
    names(name, room)
    building.new(name)
    building.room(room)
    building.levers[name] = room


def rec_craft(building, args):
    form(len(args) == 4)
    name, first, second = args[:3]
    names(name, first, second)
    weight = number(args[3], 0, 99)
    building.new(name)
    building.item(first)
    building.item(second)
    if first == second:
        raise RecordError("same part twice")
    building.items[name] = Item(weight, None, (first, second))


def rec_door(building, args):
    form(len(args) in (3, 5, 6))
    first, second = args[:2]
    names(first, second)
    door = Door(number(args[2], 1, 99))
    if len(args) == 5:
        form(args[3] == "key")
        names(args[4])
        door.key = args[4]
    elif len(args) == 6:
        form(args[3] == "lever" and args[5] in ("up", "down"))
        names(args[4])
        door.lever, door.lever_down = args[4], args[5] == "down"
    building.room(first)
    building.room(second)
    if door.key is not None:
        building.item(door.key)
    if door.lever is not None:
        building.lever(door.lever)
    if first == second:
        raise RecordError("door to itself")
    if second in building.doors[first]:
        raise RecordError("duplicate door")
    building.doors[first][second] = building.doors[second][first] = door


def rec_start(building, args):
    form(len(args) == 1)
    names(args[0])
    building.room(args[0])
    building.start = args[0]


def rec_limit(building, args):
    form(len(args) == 1)
    building.limit = number(args[0], 0, 99)


def rec_lamp(building, args):
    form(len(args) == 1)
    names(args[0])
    building.item(args[0])
    building.lamp = args[0]


def rec_goal(building, args):
    form(args)
    names(*args)
    building.room(args[0])
    for name in args[1:]:
        building.item(name)
    building.goal_room = args[0]
    building.goal_items = frozenset(args[1:])


# ---------------------------------------------------------------- description

def describe(building):
    if not building.rooms:
        return ["empty building"]
    lines = []
    for room in sorted(building.rooms):
        lines.append(room + (" (dark)" if building.rooms[room] else ""))
        for other, door in sorted(building.doors[room].items()):
            text = f"  door to {other}, {door.minutes} min"
            if door.key is not None:
                text += f", key {door.key}"
            if door.lever is not None:
                position = "down" if door.lever_down else "up"
                text += f", lever {door.lever} {position}"
            lines.append(text)
        lines.extend(f"  item {name}, weight {item.weight}"
                     for name, item in sorted(building.items.items())
                     if item.room == room)
        lines.extend(f"  lever {name}"
                     for name, where in sorted(building.levers.items())
                     if where == room)
    for name, item in sorted(building.items.items()):
        if item.parts:
            first, second = item.parts
            lines.append(f"craft {name} from {first} and {second}, "
                         f"weight {item.weight}")
    return lines


# ---------------------------------------------------------------- solving

@dataclass(frozen=True)
class State:
    room: str
    places: tuple        # location of each item, in the order of item names
    unlocked: frozenset  # unlocked key doors, each a frozenset of two rooms
    down: frozenset      # levers that are down


class Puzzle:
    """The moves available in a building."""

    def __init__(self, building):
        self.building = building
        self.names = list(building.items)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.weights = [building.items[n].weight for n in self.names]
        self.crafts = [(n, item.parts) for n, item in building.items.items()
                       if item.parts]

    def initial(self):
        places = tuple(self.building.items[n].room or GONE for n in self.names)
        return State(self.building.start, places, frozenset(), frozenset())

    def place(self, state, name):
        return state.places[self.index[name]]

    def held(self, state):
        return [n for n, p in zip(self.names, state.places) if p == HELD]

    def load(self, state):
        return sum(w for w, p in zip(self.weights, state.places) if p == HELD)

    def moved(self, state, changes):
        places = list(state.places)
        for name, where in changes.items():
            places[self.index[name]] = where
        return tuple(places)

    def is_goal(self, state):
        return (state.room == self.building.goal_room
                and all(self.place(state, n) == HELD
                        for n in self.building.goal_items))

    def moves(self, state):
        """Yield (action text, minutes, next state)."""
        yield from self.door_moves(state)
        yield from self.lever_moves(state)
        yield from self.item_moves(state)
        yield from self.craft_moves(state)

    def door_moves(self, state):
        room, places = state.room, state.places
        for other, door in self.building.doors[room].items():
            pair = frozenset((room, other))
            if door.key is not None and pair not in state.unlocked:
                if self.place(state, door.key) == HELD:
                    yield (f"unlock {other}", 1, State(
                        room, self.moved(state, {door.key: GONE}),
                        state.unlocked | {pair}, state.down))
                continue
            if (door.lever is not None
                    and (door.lever in state.down) != door.lever_down):
                continue
            yield (f"go {other}", door.minutes,
                   State(other, places, state.unlocked, state.down))

    def lever_moves(self, state):
        for lever, room in self.building.levers.items():
            if room == state.room:
                yield (f"pull {lever}", 1, State(
                    room, state.places, state.unlocked, state.down ^ {lever}))

    def item_moves(self, state):
        room, building = state.room, self.building
        lit = not building.rooms[room] or (
            building.lamp is not None
            and self.place(state, building.lamp) in (HELD, room))
        load = self.load(state)
        for name, where, weight in zip(self.names, state.places, self.weights):
            if where == HELD:
                action, destination = "drop", room
            elif where == room and lit and load + weight <= building.limit:
                action, destination = "take", HELD
            else:
                continue
            yield (f"{action} {name}", 1, State(
                room, self.moved(state, {name: destination}),
                state.unlocked, state.down))

    def craft_moves(self, state):
        load = self.load(state)
        for name, parts in self.crafts:
            if any(self.place(state, p) != HELD for p in parts):
                continue
            after = load + self.weights[self.index[name]] - sum(
                self.weights[self.index[p]] for p in parts)
            if after <= self.building.limit:
                changes = {name: HELD, **dict.fromkeys(parts, GONE)}
                yield (f"craft {name}", 2, State(
                    state.room, self.moved(state, changes),
                    state.unlocked, state.down))


def explore(puzzle):
    """Return {state: moves} for every reachable state."""
    start = puzzle.initial()
    graph = {start: None}
    pending = [start]
    while pending:
        state = pending.pop()
        graph[state] = [] if puzzle.is_goal(state) else list(puzzle.moves(state))
        for _, _, following in graph[state]:
            if following not in graph:
                graph[following] = None
                pending.append(following)
    return graph


def costs_to_goal(puzzle, graph):
    """Cheapest (minutes, actions) from each state to a goal state."""
    states = list(graph)
    ids = {state: i for i, state in enumerate(states)}
    incoming = [[] for _ in states]
    for state, moves in graph.items():
        for _, minutes, following in moves:
            incoming[ids[following]].append((ids[state], minutes))
    queue = [(0, 0, i) for i, s in enumerate(states) if puzzle.is_goal(s)]
    heapq.heapify(queue)
    best = {}
    while queue:
        minutes, actions, i = heapq.heappop(queue)
        if states[i] in best:
            continue
        best[states[i]] = (minutes, actions)
        for previous, step in incoming[i]:
            if states[previous] not in best:
                heapq.heappush(queue, (minutes + step, actions + 1, previous))
    return best


def solve(building):
    puzzle = Puzzle(building)
    graph = explore(puzzle)
    cost = costs_to_goal(puzzle, graph)
    state = puzzle.initial()
    if state not in cost:
        rooms = sorted({s.room for s in graph})
        return ["no way out", "reachable: " + ", ".join(rooms)]
    total, count = cost[state]
    lines = [f"plan: {total} minutes, {count} actions"]
    clock = 0
    while not puzzle.is_goal(state):
        minutes, actions = cost[state]
        # The first action in text order that keeps the plan optimal.
        text, step, state = min(
            (move for move in graph[state]
             if cost.get(move[2]) == (minutes - move[1], actions - 1)),
            key=lambda move: move[0])
        clock += step
        lines.append(f"{clock:>4} {text}")
    carried = ", ".join(sorted(puzzle.held(state))) or "nothing"
    lines.append(f"end: {state.room} with {carried}")
    return lines


# ---------------------------------------------------------------- commands

def rec_describe(building, args):
    form(not args)
    print("\n".join(describe(building)))


def rec_solve(building, args):
    form(not args)
    if building.start is None:
        raise RecordError("no start")
    if building.goal_room is None:
        raise RecordError("no goal")
    print("\n".join(solve(building)))


RECORDS = {
    "room": rec_room, "item": rec_item, "lever": rec_lever,
    "craft": rec_craft, "door": rec_door, "start": rec_start,
    "limit": rec_limit, "lamp": rec_lamp, "goal": rec_goal,
    "describe": rec_describe, "solve": rec_solve,
}


def main():
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    building = Building()
    for line_number, line in enumerate(text.split("\n"), 1):
        words = [w for w in line.rstrip("\r").split(" ") if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in RECORDS:
                raise bad_record()
            RECORDS[words[0]](building, words[1:])
        except RecordError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
