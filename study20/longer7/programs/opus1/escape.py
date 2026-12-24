"""Find the quickest way out of an escape room building."""

import heapq
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from typing import NamedTuple

DEFAULT_LIMIT = 10
MAX_NUMBER = 99

NAME_RE = re.compile(r"[a-z]{1,10}")
DIGITS_RE = re.compile(r"[0-9]+")


class RecordError(Exception):
    """A failure to be reported against the current line."""


# --- The building -----------------------------------------------------------


@dataclass(frozen=True)
class Room:
    name: str
    dark: bool


@dataclass(frozen=True)
class Item:
    name: str
    weight: int
    room: str | None = None  # None for crafted items
    parts: tuple = ()  # empty for items placed in a room


@dataclass(frozen=True)
class Lever:
    name: str
    room: str


@dataclass(frozen=True)
class Door:
    rooms: tuple
    minutes: int
    key: str | None = None
    lever: str | None = None
    lever_down: bool = False  # the position in which the door is passable

    def other(self, room):
        first, second = self.rooms
        return second if room == first else first


@dataclass
class Building:
    rooms: dict = field(default_factory=dict)
    items: dict = field(default_factory=dict)
    levers: dict = field(default_factory=dict)
    doors: dict = field(default_factory=dict)  # frozenset of two rooms: Door
    start: str | None = None
    limit: int = DEFAULT_LIMIT
    lamp: str | None = None
    goal_room: str | None = None
    goal_items: frozenset = frozenset()

    def has_name(self, name):
        return name in self.rooms or name in self.items or name in self.levers

    def doors_by_room(self):
        """Return {room: [(other room, door)]}, sorted by the other room."""
        exits = {room: [] for room in self.rooms}
        for door in self.doors.values():
            for room in door.rooms:
                exits[room].append((door.other(room), door))
        for doors in exits.values():
            doors.sort(key=lambda exit_: exit_[0])
        return exits


# --- Solving ----------------------------------------------------------------


class Situation(NamedTuple):
    room: str
    held: frozenset
    lying: frozenset  # (item, room) pairs
    levers_down: frozenset
    unlocked: frozenset  # doors


class Move(NamedTuple):
    text: str
    minutes: int
    result: Situation


class Solver:
    """Searches all situations reachable in a building."""

    def __init__(self, building):
        self.building = building
        self.items = building.items
        self.crafts = [item for item in self.items.values() if item.parts]
        self.exits = building.doors_by_room()
        self.levers_in = defaultdict(list)
        for lever in building.levers.values():
            self.levers_in[lever.room].append(lever.name)

    def initial(self):
        placed = (item for item in self.items.values() if item.room is not None)
        return Situation(
            room=self.building.start,
            held=frozenset(),
            lying=frozenset((item.name, item.room) for item in placed),
            levers_down=frozenset(),
            unlocked=frozenset(),
        )

    def is_goal(self, situation):
        building = self.building
        return (
            situation.room == building.goal_room
            and building.goal_items <= situation.held
        )

    def can_hold(self, held):
        return sum(self.items[name].weight for name in held) <= self.building.limit

    def can_see(self, situation):
        lamp = self.building.lamp
        return (
            not self.building.rooms[situation.room].dark
            or lamp in situation.held
            or (lamp, situation.room) in situation.lying
        )

    def moves(self, situation):
        """Yield every possible move; their texts are all different."""
        yield from self._door_moves(situation)
        for lever in self.levers_in[situation.room]:
            levers_down = situation.levers_down ^ {lever}
            yield Move(f"pull {lever}", 1, situation._replace(levers_down=levers_down))
        yield from self._item_moves(situation)
        yield from self._craft_moves(situation)

    def _door_moves(self, situation):
        held = situation.held
        for room, door in self.exits[situation.room]:
            if door.key is not None and door not in situation.unlocked:
                if door.key in held:
                    result = situation._replace(
                        held=held - {door.key}, unlocked=situation.unlocked | {door}
                    )
                    yield Move(f"unlock {room}", 1, result)
                continue
            if door.lever is not None:
                if (door.lever in situation.levers_down) != door.lever_down:
                    continue
            yield Move(f"go {room}", door.minutes, situation._replace(room=room))

    def _item_moves(self, situation):
        held, lying = situation.held, situation.lying
        if self.can_see(situation):
            for place in lying:
                name, room = place
                if room == situation.room and self.can_hold(held | {name}):
                    result = situation._replace(held=held | {name}, lying=lying - {place})
                    yield Move(f"take {name}", 1, result)
        for name in held:
            result = situation._replace(
                held=held - {name}, lying=lying | {(name, situation.room)}
            )
            yield Move(f"drop {name}", 1, result)

    def _craft_moves(self, situation):
        for item in self.crafts:
            if situation.held.issuperset(item.parts):
                held = situation.held.difference(item.parts) | {item.name}
                if self.can_hold(held):
                    yield Move(f"craft {item.name}", 2, situation._replace(held=held))

    def solve(self):
        """Return (plan, rooms).

        plan is the list of best moves, or None if the goal is out of reach;
        in that case rooms is the set of all rooms that can be entered.
        """
        start = self.initial()
        costs = {start: (0, 0)}  # (minutes, actions), the least known
        arrivals = {start: []}  # (previous situation, move) at that cost
        order = 0  # breaks ties in the queue without comparing situations
        queue = [((0, 0), order, start)]
        settled = set()
        goals = []
        goal_cost = None
        while queue:
            cost, _, situation = heapq.heappop(queue)
            if goal_cost is not None and cost > goal_cost:
                break
            if situation in settled:
                continue
            settled.add(situation)
            if self.is_goal(situation):
                goal_cost = cost
                goals.append(situation)
                continue
            for move in self.moves(situation):
                new_cost = (cost[0] + move.minutes, cost[1] + 1)
                result = move.result
                if result not in costs or new_cost < costs[result]:
                    costs[result] = new_cost
                    arrivals[result] = [(situation, move)]
                    order += 1
                    heapq.heappush(queue, (new_cost, order, result))
                elif new_cost == costs[result]:
                    arrivals[result].append((situation, move))
        if goals:
            return self._first_plan(start, goals, arrivals), None
        return None, {situation.room for situation in settled}

    @staticmethod
    def _first_plan(start, goals, arrivals):
        """Pick, among all cheapest plans, the first in order of action texts."""
        onward = defaultdict(list)  # moves that lie on some cheapest plan
        useful = set(goals)
        pending = list(goals)
        while pending:
            for previous, move in arrivals[pending.pop()]:
                onward[previous].append(move)
                if previous not in useful:
                    useful.add(previous)
                    pending.append(previous)
        plan = []
        situation = start
        while onward[situation]:
            move = min(onward[situation], key=lambda candidate: candidate.text)
            plan.append(move)
            situation = move.result
        return plan


# --- Reports ----------------------------------------------------------------


def solution_lines(building):
    solver = Solver(building)
    plan, rooms = solver.solve()
    if plan is None:
        return ["no way out", f"reachable: {', '.join(sorted(rooms))}"]
    lines = []
    time = 0
    for move in plan:
        time += move.minutes
        lines.append(f"{time:>4} {move.text}")
    end = plan[-1].result if plan else solver.initial()
    items = ", ".join(sorted(end.held)) or "nothing"
    return [
        f"plan: {time} minutes, {len(plan)} actions",
        *lines,
        f"end: {end.room} with {items}",
    ]


def describe_door(room, door):
    text = f"  door to {room}, {door.minutes} min"
    if door.key is not None:
        text += f", key {door.key}"
    if door.lever is not None:
        text += f", lever {door.lever} {'down' if door.lever_down else 'up'}"
    return text


def description_lines(building):
    if not building.rooms:
        return ["empty building"]
    exits = building.doors_by_room()
    items = [item for _, item in sorted(building.items.items())]
    levers = sorted(building.levers.values(), key=lambda lever: lever.name)
    lines = []
    for name, room in sorted(building.rooms.items()):
        lines.append(f"{name} (dark)" if room.dark else name)
        lines.extend(describe_door(other, door) for other, door in exits[name])
        lines.extend(
            f"  item {item.name}, weight {item.weight}"
            for item in items
            if item.room == name
        )
        lines.extend(f"  lever {lever.name}" for lever in levers if lever.room == name)
    for item in items:
        if item.parts:
            parts = " and ".join(item.parts)
            lines.append(f"craft {item.name} from {parts}, weight {item.weight}")
    return lines


# --- Records ----------------------------------------------------------------


def require(condition):
    if not condition:
        raise RecordError("bad record")


def require_names(words):
    require(all(NAME_RE.fullmatch(word) for word in words))


def parse_number(word, low=0):
    require(DIGITS_RE.fullmatch(word))
    digits = word.lstrip("0") or "0"
    require(len(digits) <= len(str(MAX_NUMBER)))
    require(int(digits) >= low)
    return int(digits)


class RecordReader:
    """Applies records to a building; each handler returns lines to print."""

    def __init__(self):
        self.building = Building()
        self.handlers = {
            "room": self.read_room,
            "item": self.read_item,
            "lever": self.read_lever,
            "craft": self.read_craft,
            "door": self.read_door,
            "start": self.read_start,
            "limit": self.read_limit,
            "lamp": self.read_lamp,
            "goal": self.read_goal,
            "describe": self.read_describe,
            "solve": self.read_solve,
        }

    def read(self, words):
        require(words[0] in self.handlers)
        return self.handlers[words[0]](words[1:]) or []

    def check_new(self, name):
        if self.building.has_name(name):
            raise RecordError(f"duplicate name {name}")

    def check_room(self, name):
        if name not in self.building.rooms:
            raise RecordError(f"unknown room {name}")

    def check_item(self, name):
        if name not in self.building.items:
            raise RecordError(f"unknown item {name}")

    def check_lever(self, name):
        if name not in self.building.levers:
            raise RecordError(f"unknown lever {name}")

    def read_room(self, words):
        require(len(words) == 1 or len(words) == 2 and words[1] == "dark")
        name = words[0]
        require_names([name])
        self.check_new(name)
        self.building.rooms[name] = Room(name, dark=len(words) == 2)

    def read_item(self, words):
        require(len(words) == 3)
        name, room = words[:2]
        require_names([name, room])
        weight = parse_number(words[2])
        self.check_new(name)
        self.check_room(room)
        self.building.items[name] = Item(name, weight, room=room)

    def read_lever(self, words):
        require(len(words) == 2)
        require_names(words)
        name, room = words
        self.check_new(name)
        self.check_room(room)
        self.building.levers[name] = Lever(name, room)

    def read_craft(self, words):
        require(len(words) == 4)
        name, *parts = words[:3]
        require_names(words[:3])
        weight = parse_number(words[3])
        self.check_new(name)
        for part in parts:
            self.check_item(part)
        if parts[0] == parts[1]:
            raise RecordError("same part twice")
        self.building.items[name] = Item(name, weight, parts=tuple(parts))

    def read_door(self, words):
        require(len(words) >= 3)
        rooms = tuple(words[:2])
        require_names(rooms)
        minutes = parse_number(words[2], low=1)
        door = Door(rooms, minutes, **self.parse_fastening(words[3:]))
        for room in rooms:
            self.check_room(room)
        if door.key is not None:
            self.check_item(door.key)
        if door.lever is not None:
            self.check_lever(door.lever)
        if rooms[0] == rooms[1]:
            raise RecordError("door to itself")
        if frozenset(rooms) in self.building.doors:
            raise RecordError("duplicate door")
        self.building.doors[frozenset(rooms)] = door

    @staticmethod
    def parse_fastening(words):
        """Return the Door fields given by the optional end of a door record."""
        if not words:
            return {}
        require(len(words) >= 2)
        require_names([words[1]])
        if words[0] == "key":
            require(len(words) == 2)
            return {"key": words[1]}
        require(words[0] == "lever" and len(words) == 3 and words[2] in ("up", "down"))
        return {"lever": words[1], "lever_down": words[2] == "down"}

    def read_start(self, words):
        require(len(words) == 1)
        require_names(words)
        self.check_room(words[0])
        self.building.start = words[0]

    def read_limit(self, words):
        require(len(words) == 1)
        self.building.limit = parse_number(words[0])

    def read_lamp(self, words):
        require(len(words) == 1)
        require_names(words)
        self.check_item(words[0])
        self.building.lamp = words[0]

    def read_goal(self, words):
        require(words)
        require_names(words)
        room, *items = words
        self.check_room(room)
        for item in items:
            self.check_item(item)
        self.building.goal_room = room
        self.building.goal_items = frozenset(items)

    def read_describe(self, words):
        require(not words)
        return description_lines(self.building)

    def read_solve(self, words):
        require(not words)
        if self.building.start is None:
            raise RecordError("no start")
        if self.building.goal_room is None:
            raise RecordError("no goal")
        return solution_lines(self.building)


def run(text):
    """Return the output lines for a whole input."""
    reader = RecordReader()
    output = []
    for number, line in enumerate(text.split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            output.extend(reader.read(words))
        except RecordError as error:
            output.append(f"line {number}: {error}")
    return output


def main():
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
