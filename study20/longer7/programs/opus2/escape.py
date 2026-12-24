"""Find the quickest way out of an escape room building."""

import heapq
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

DEFAULT_LIMIT = 10


class RecordError(Exception):
    """A problem with one input line; the text is the message to print."""


# --- The building -----------------------------------------------------------

@dataclass(frozen=True)
class Item:
    weight: int
    room: str | None        # None for crafted items
    parts: tuple = ()       # the two parts of a crafted item


@dataclass(frozen=True)
class Door:
    rooms: tuple
    minutes: int
    key: str | None = None
    lever: str | None = None
    lever_down: bool = False    # the position in which the door is passable

    def other(self, room):
        return self.rooms[1] if room == self.rooms[0] else self.rooms[0]


@dataclass
class Building:
    rooms: dict = field(default_factory=dict)       # name -> is it dark
    items: dict = field(default_factory=dict)       # name -> Item
    levers: dict = field(default_factory=dict)      # name -> room
    doors: dict = field(default_factory=dict)       # frozenset of rooms -> Door
    start: str | None = None
    limit: int = DEFAULT_LIMIT
    lamp: str | None = None
    goal: tuple | None = None                       # (room, set of items)

    def doors_of(self, room):
        """(other room, door) pairs in order of the other room."""
        return sorted(((door.other(room), door) for door in self.doors.values()
                       if room in door.rooms), key=lambda pair: pair[0])

    def crafts(self):
        """(name, item) pairs of the crafted items, by name."""
        return [(name, item) for name, item in sorted(self.items.items(),
                                                      key=lambda pair: pair[0])
                if item.parts]


def describe(building):
    if not building.rooms:
        return ["empty building"]
    lines = []
    for room, dark in sorted(building.rooms.items()):
        lines.append(room + (" (dark)" if dark else ""))
        for other, door in building.doors_of(room):
            line = f"  door to {other}, {door.minutes} min"
            if door.key:
                line += f", key {door.key}"
            if door.lever:
                position = "down" if door.lever_down else "up"
                line += f", lever {door.lever} {position}"
            lines.append(line)
        lines += [f"  item {name}, weight {building.items[name].weight}"
                  for name in sorted(building.items)
                  if building.items[name].room == room]
        lines += [f"  lever {name}" for name in sorted(building.levers)
                  if building.levers[name] == room]
    for name, item in building.crafts():
        first, second = item.parts
        lines.append(f"craft {name} from {first} and {second}, weight {item.weight}")
    return lines


# --- Finding a plan ---------------------------------------------------------

HELD = "+"      # item places that are not rooms
ABSENT = "-"    # used up, or not made yet


class State(NamedTuple):
    room: str
    places: tuple           # per item: a room, HELD or ABSENT
    unlocked: frozenset     # key doors opened so far
    down: frozenset         # levers that are down


class Move(NamedTuple):
    action: str
    minutes: int
    state: State


class Cost(NamedTuple):
    minutes: int
    actions: int


class Solver:
    def __init__(self, building):
        self.building = building
        self.names = sorted(building.items)
        self.index = {name: i for i, name in enumerate(self.names)}
        self.weights = [building.items[name].weight for name in self.names]
        self.doors = {room: building.doors_of(room) for room in building.rooms}
        self.levers = {room: [name for name, place in building.levers.items()
                              if place == room]
                       for room in building.rooms}
        self.crafts = [(self.index[name], *(self.index[part] for part in item.parts))
                       for name, item in building.crafts()]
        self.goal_room, goal_items = building.goal
        self.goal_items = [self.index[name] for name in goal_items]

    def initial_state(self):
        places = tuple(self.building.items[name].room or ABSENT
                       for name in self.names)
        return State(self.building.start, places, frozenset(), frozenset())

    def is_goal(self, state):
        return (state.room == self.goal_room
                and all(state.places[i] == HELD for i in self.goal_items))

    def held_names(self, state):
        return [name for name, place in zip(self.names, state.places)
                if place == HELD]

    def moves(self, state):
        yield from self.door_moves(state)
        for lever in self.levers[state.room]:
            yield Move(f"pull {lever}", 1, state._replace(down=state.down ^ {lever}))
        yield from self.item_moves(state)

    def door_moves(self, state):
        for other, door in self.doors[state.room]:
            if door.key and door not in state.unlocked:
                key = self.index[door.key]
                if state.places[key] == HELD:
                    yield Move(f"unlock {other}", 1, state._replace(
                        places=self.moved(state.places, {key: ABSENT}),
                        unlocked=state.unlocked | {door}))
            elif not door.lever or (door.lever in state.down) == door.lever_down:
                yield Move(f"go {other}", door.minutes, state._replace(room=other))

    def item_moves(self, state):
        places = state.places
        load = sum(weight for weight, place in zip(self.weights, places)
                   if place == HELD)
        limit = self.building.limit
        can_see = self.can_see(state)
        for i, name in enumerate(self.names):
            if places[i] == HELD:
                yield Move(f"drop {name}", 1, state._replace(
                    places=self.moved(places, {i: state.room})))
            elif (places[i] == state.room and can_see
                    and load + self.weights[i] <= limit):
                yield Move(f"take {name}", 1, state._replace(
                    places=self.moved(places, {i: HELD})))
        for made, first, second in self.crafts:
            if places[first] == places[second] == HELD:
                parts_weight = self.weights[first] + self.weights[second]
                if load - parts_weight + self.weights[made] <= limit:
                    change = {first: ABSENT, second: ABSENT, made: HELD}
                    yield Move(f"craft {self.names[made]}", 2, state._replace(
                        places=self.moved(places, change)))

    def can_see(self, state):
        if not self.building.rooms[state.room]:
            return True
        lamp = self.building.lamp
        return (lamp is not None
                and state.places[self.index[lamp]] in (HELD, state.room))

    @staticmethod
    def moved(places, change):
        return tuple(change.get(i, place) for i, place in enumerate(places))

    def explore(self):
        """Settle states in order of cost, up to the cost of the nearest goal.

        Returns the settled costs, the goals at the least cost, and for each
        state the (previous state, move) pairs that reach it at its own cost.
        """
        start = self.initial_state()
        costs = {start: Cost(0, 0)}
        arrivals = defaultdict(list)
        settled = {}
        goals = []
        queue = [(costs[start], 0, start)]
        pushed = 0      # breaks ties, so that states are never compared
        while queue:
            cost, _, state = heapq.heappop(queue)
            if goals and cost > settled[goals[0]]:
                break
            if state in settled:
                continue
            settled[state] = cost
            if self.is_goal(state):
                goals.append(state)
                continue
            for move in self.moves(state):
                new_cost = Cost(cost.minutes + move.minutes, cost.actions + 1)
                known = costs.get(move.state)
                if known is None or new_cost < known:
                    costs[move.state] = new_cost
                    arrivals[move.state] = []
                    pushed += 1
                    heapq.heappush(queue, (new_cost, pushed, move.state))
                if new_cost == costs[move.state]:
                    arrivals[move.state].append((state, move))
        return settled, goals, arrivals

    @staticmethod
    def best_moves(goals, arrivals):
        """For each state on a cheapest plan, its first move by action text."""
        best = {}
        seen = set(goals)
        pending = list(goals)
        while pending:
            for previous, move in arrivals[pending.pop()]:
                if previous not in best or move.action < best[previous].action:
                    best[previous] = move
                if previous not in seen:
                    seen.add(previous)
                    pending.append(previous)
        return best

    def solve(self):
        settled, goals, arrivals = self.explore()
        if not goals:
            rooms = sorted({state.room for state in settled})
            return ["no way out", f"reachable: {', '.join(rooms)}"]
        total = settled[goals[0]]
        best = self.best_moves(goals, arrivals)
        lines = [f"plan: {total.minutes} minutes, {total.actions} actions"]
        state = self.initial_state()
        clock = 0
        while not self.is_goal(state):
            move = best[state]
            clock += move.minutes
            state = move.state
            lines.append(f"{clock:>4} {move.action}")
        held = ", ".join(self.held_names(state)) or "nothing"
        lines.append(f"end: {state.room} with {held}")
        return lines


# --- Reading records --------------------------------------------------------

def require(condition):
    if not condition:
        raise RecordError("bad record")


def check_names(words):
    require(all(re.fullmatch(r"[a-z]{1,10}", word) for word in words))


def parse_number(word, low, high):
    require(re.fullmatch(r"[0-9]+", word))
    digits = word.lstrip("0") or "0"
    require(len(digits) <= len(str(high)) and low <= int(digits) <= high)
    return int(digits)


class Reader:
    """Applies records to a building; each returns the lines to print."""

    def __init__(self):
        self.building = Building()
        self.records = {
            "room": self.do_room,
            "item": self.do_item,
            "lever": self.do_lever,
            "craft": self.do_craft,
            "door": self.do_door,
            "start": self.do_start,
            "limit": self.do_limit,
            "lamp": self.do_lamp,
            "goal": self.do_goal,
            "describe": self.do_describe,
            "solve": self.do_solve,
        }

    def execute(self, words):
        require(words[0] in self.records)
        return self.records[words[0]](words[1:]) or []

    # Name checks

    def need_new(self, name):
        building = self.building
        if any(name in names for names in
               (building.rooms, building.items, building.levers)):
            raise RecordError(f"duplicate name {name}")

    def need_room(self, name):
        if name not in self.building.rooms:
            raise RecordError(f"unknown room {name}")

    def need_item(self, name):
        if name not in self.building.items:
            raise RecordError(f"unknown item {name}")

    def need_lever(self, name):
        if name not in self.building.levers:
            raise RecordError(f"unknown lever {name}")

    # Records

    def do_room(self, words):
        require(len(words) == 1 or len(words) == 2 and words[1] == "dark")
        check_names(words[:1])
        self.need_new(words[0])
        self.building.rooms[words[0]] = len(words) == 2

    def do_item(self, words):
        require(len(words) == 3)
        name, room = words[:2]
        check_names((name, room))
        weight = parse_number(words[2], 0, 99)
        self.need_new(name)
        self.need_room(room)
        self.building.items[name] = Item(weight, room)

    def do_lever(self, words):
        require(len(words) == 2)
        check_names(words)
        name, room = words
        self.need_new(name)
        self.need_room(room)
        self.building.levers[name] = room

    def do_craft(self, words):
        require(len(words) == 4)
        name, first, second = words[:3]
        check_names((name, first, second))
        weight = parse_number(words[3], 0, 99)
        self.need_new(name)
        self.need_item(first)
        self.need_item(second)
        if first == second:
            raise RecordError("same part twice")
        self.building.items[name] = Item(weight, None, (first, second))

    def do_door(self, words):
        require(len(words) >= 3)
        rooms = tuple(words[:2])
        check_names(rooms)
        minutes = parse_number(words[2], 1, 99)
        condition = words[3:]
        key = lever = None
        lever_down = False
        if len(condition) == 2 and condition[0] == "key":
            key = condition[1]
            check_names((key,))
        elif (len(condition) == 3 and condition[0] == "lever"
                and condition[2] in ("up", "down")):
            lever = condition[1]
            lever_down = condition[2] == "down"
            check_names((lever,))
        else:
            require(not condition)
        for room in rooms:
            self.need_room(room)
        if key:
            self.need_item(key)
        if lever:
            self.need_lever(lever)
        if rooms[0] == rooms[1]:
            raise RecordError("door to itself")
        if frozenset(rooms) in self.building.doors:
            raise RecordError("duplicate door")
        self.building.doors[frozenset(rooms)] = Door(rooms, minutes, key, lever,
                                                     lever_down)

    def do_start(self, words):
        require(len(words) == 1)
        check_names(words)
        self.need_room(words[0])
        self.building.start = words[0]

    def do_limit(self, words):
        require(len(words) == 1)
        self.building.limit = parse_number(words[0], 0, 99)

    def do_lamp(self, words):
        require(len(words) == 1)
        check_names(words)
        self.need_item(words[0])
        self.building.lamp = words[0]

    def do_goal(self, words):
        require(words)
        check_names(words)
        room, *items = words
        self.need_room(room)
        for item in items:
            self.need_item(item)
        self.building.goal = (room, set(items))

    def do_describe(self, words):
        require(not words)
        return describe(self.building)

    def do_solve(self, words):
        require(not words)
        if self.building.start is None:
            raise RecordError("no start")
        if self.building.goal is None:
            raise RecordError("no goal")
        return Solver(self.building).solve()


def run(text):
    reader = Reader()
    for number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            yield from reader.execute(words)
        except RecordError as error:
            yield f"line {number}: {error}"


def main():
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
