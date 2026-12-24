"""grotto: a text adventure world model with undo and redo.

The input has two parts separated by a line holding only `---`: a world
description, then the player's commands, one per line.

World description:

    room KEY "Title" "Description" [dark]
    exit KEY DIRECTION KEY [locked THING]     (the reverse is added too)
    item KEY "Name" in PLACE [flags: fixed container closed light]
    goal THING in PLACE

The mutable part of the world is a few tables of properties written only
through `World.write`, which journals the previous value.  Undo is therefore
nothing more than replaying one turn's journal backwards.
"""

import shlex
import sys
from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from enum import Enum, Flag, auto
from typing import Any

PLAYER = "player"
CARRY_LIMIT = 4


class Direction(Enum):
    NORTH = ("n", "south")
    SOUTH = ("s", "north")
    EAST = ("e", "west")
    WEST = ("w", "east")
    UP = ("u", "down")
    DOWN = ("d", "up")

    def __init__(self, short: str, opposite: str):
        self.short = short
        self._opposite = opposite

    @property
    def opposite(self) -> "Direction":
        return Direction[self._opposite.upper()]

    @classmethod
    def parse(cls, word: str) -> "Direction | None":
        for direction in cls:
            if word in (direction.short, direction.name.lower()):
                return direction
        return None


class Trait(Flag):
    NONE = 0
    FIXED = auto()
    CONTAINER = auto()
    CLOSED = auto()
    LIGHT = auto()


@dataclass(frozen=True)
class Room:
    key: str
    title: str
    description: str
    dark: bool = False


@dataclass(frozen=True)
class Item:
    key: str
    name: str
    traits: Trait

    def __str__(self) -> str:
        article = "an" if self.name[0].lower() in "aeiou" else "a"
        return f"{article} {self.name}"


class WorldError(Exception):
    """The world description is unusable."""


class Refusal(Exception):
    """The player asked for something the world does not allow."""


@dataclass
class Turn:
    command: str
    # (table, key, old value, new value)
    changes: list[tuple[str, str, Any, Any]] = field(default_factory=list)


class World:
    def __init__(self):
        self.rooms: dict[str, Room] = {}
        self.items: dict[str, Item] = {}
        self.exits: dict[tuple[str, Direction], tuple[str, str]] = {}
        self.goals: list[tuple[str, str]] = []
        self.state: dict[str, dict[str, Any]] = {
            "place": {},   # item or player -> room, item or player
            "open": {},    # container -> bool
            "lit": {},     # lamp -> bool
            "locked": {},  # passage -> key item, or None when unlocked
        }
        self.turn: Turn | None = None

    def read(self, table: str, key: str, default: Any = None) -> Any:
        return self.state[table].get(key, default)

    def write(self, table: str, key: str, value: Any) -> None:
        old = self.read(table, key)
        if old != value:
            if self.turn is not None:
                self.turn.changes.append((table, key, old, value))
            self.state[table][key] = value

    def replay(self, turn: Turn, *, backwards: bool) -> None:
        changes = reversed(turn.changes) if backwards else turn.changes
        for table, key, old, new in changes:
            self.state[table][key] = old if backwards else new

    @contextmanager
    def recording(self, command: str):
        """Journal changes; a refusal part way through leaves no trace."""
        self.turn = turn = Turn(command)
        try:
            yield turn
        except Refusal:
            self.replay(turn, backwards=True)
            raise
        finally:
            self.turn = None

    @property
    def here(self) -> Room:
        return self.rooms[self.read("place", PLAYER)]

    def contents(self, place: str) -> list[Item]:
        return [item for key, item in self.items.items() if self.read("place", key) == place]

    def is_open(self, item: Item) -> bool:
        return Trait.CONTAINER in item.traits and self.read("open", item.key, False)

    def reachable(self, place: str) -> list[Item]:
        """Items in a place, looking inside open containers too."""
        found, queue = [], deque(self.contents(place))
        while queue:
            item = queue.popleft()
            found.append(item)
            if self.is_open(item):
                queue.extend(self.contents(item.key))
        return found

    def is_lit(self) -> bool:
        nearby = self.reachable(PLAYER) + self.reachable(self.here.key)
        return not self.here.dark or any(self.read("lit", item.key) for item in nearby)

    def won(self) -> bool:
        return bool(self.goals) and all(self.read("place", i) == p for i, p in self.goals)


class WorldBuilder:
    def __init__(self):
        self.world = World()

    def build(self, lines: list[str]) -> World:
        for number, line in enumerate(lines, start=1):
            try:
                words = shlex.split(line, comments=True)
                if words:
                    self.declare(words)
            except (WorldError, ValueError) as error:
                raise WorldError(f"world line {number}: {error}") from None
        if not self.world.rooms:
            raise WorldError("the world has no rooms")
        start = next(iter(self.world.rooms))
        self.world.write("place", PLAYER, start)
        return self.world

    def declare(self, words: list[str]) -> None:
        world = self.world
        match words:
            case ["room", key, title, description, *rest] if rest in ([], ["dark"]):
                world.rooms[key] = Room(key, title, description, bool(rest))
            case ["exit", origin, way, target, *rest]:
                self.link(origin, way, target, rest)
            case ["item", key, name, "in", place, *flags]:
                self.known(place, world.rooms, world.items)
                traits = Trait.NONE
                for flag in flags:
                    if flag.upper() not in Trait.__members__:
                        raise WorldError(f"unknown flag '{flag}'")
                    traits |= Trait[flag.upper()]
                world.items[key] = Item(key, name, traits)
                world.write("place", key, place)
                world.write("open", key, Trait.CLOSED not in traits)
            case ["goal", item, "in", place]:
                self.known(item, world.items)
                self.known(place, world.rooms, world.items)
                world.goals.append((item, place))
            case _:
                raise WorldError(f"cannot understand '{' '.join(words)}'")

    def link(self, origin: str, way: str, target: str, rest: list[str]) -> None:
        self.known(origin, self.world.rooms)
        self.known(target, self.world.rooms)
        direction = Direction.parse(way)
        if direction is None:
            raise WorldError(f"unknown direction '{way}'")
        match rest:
            case []:
                key_item = None
            case ["locked", key_item]:
                pass
            case _:
                raise WorldError("expected 'locked ITEM' after an exit")
        door = f"{origin}-{target}"  # shared by the exits on both sides
        self.world.write("locked", door, key_item)
        self.world.exits[origin, direction] = (target, door)
        self.world.exits[target, direction.opposite] = (origin, door)

    @staticmethod
    def known(key: str, *tables: dict) -> None:
        if not any(key in table for table in tables):
            raise WorldError(f"'{key}' is not defined yet")


class Game:
    """Player commands: every `do_x` method implements the verb x."""

    ALIASES = {"l": "look", "i": "inventory", "get": "take"}
    FREE = {"look", "inventory", "history", "undo", "redo"}

    def __init__(self, world: World):
        self.world = world
        self.done: list[Turn] = []
        self.undone: list[Turn] = []

    def execute(self, line: str) -> str:
        words = [w for w in line.lower().split() if w not in ("the", "a", "an", "to")]
        if not words:
            return "Beg your pardon?"
        if Direction.parse(words[0]):
            words.insert(0, "go")
        verb, *args = words
        verb = self.ALIASES.get(verb, verb)
        method = getattr(self, f"do_{verb}", None)
        if method is None:
            return f'I don\'t know how to "{verb}".'
        try:
            if verb in self.FREE:
                return method(args)
            had_won = self.world.won()
            with self.world.recording(line) as turn:
                reply = method(args)
        except Refusal as refusal:
            return str(refusal)
        self.done.append(turn)
        self.undone.clear()
        if self.world.won() and not had_won:
            reply += "\n*** You have won ***"
        return reply

    def find(self, words: list[str], *places: str) -> Item:
        """The unique item in reach whose name contains all the words."""
        if not words:
            raise Refusal("You need to say what.")
        world = self.world
        if PLAYER not in places and not world.is_lit():
            raise Refusal("It is too dark to see.")
        found = [
            item
            for place in places or (PLAYER, world.here.key)
            for item in world.reachable(place)
            if set(words) <= set(item.name.lower().split())
        ]
        match found:
            case [item]:
                return item
            case []:
                where = "You aren't carrying" if places == (PLAYER,) else "You can't see"
                raise Refusal(f"{where} any \"{' '.join(words)}\".")
            case _:
                raise Refusal(f"Which one: {' or '.join(item.name for item in found)}?")

    def split_on(self, args: list[str], word: str) -> tuple[list[str], list[str]]:
        if word not in args:
            raise Refusal(f'I expected "{word}" in there somewhere.')
        middle = args.index(word)
        return args[:middle], args[middle + 1:]

    def describe(self) -> str:
        world, room = self.world, self.world.here
        if not world.is_lit():
            return "It is pitch dark."
        lines = [f"[{room.title}]", room.description]
        for item in world.contents(room.key):
            inside = ""
            if Trait.CONTAINER in item.traits:
                names = ", ".join(map(str, world.contents(item.key))) or "nothing"
                inside = f" (holding {names})" if world.is_open(item) else " (closed)"
            lines.append(f"There is {item} here{inside}.")
        ways = [way.name.lower() for way in Direction if (room.key, way) in world.exits]
        lines.append(f"Exits: {', '.join(ways) or 'none'}.")
        return "\n".join(lines)

    def do_look(self, args):
        return self.describe()

    def do_inventory(self, args):
        carried = self.world.contents(PLAYER)
        return "You carry " + (", ".join(map(str, carried)) or "nothing") + "."

    def do_go(self, args):
        world = self.world
        direction = Direction.parse(args[0]) if args else None
        if direction is None:
            raise Refusal("Go where?")
        if (world.here.key, direction) not in world.exits:
            raise Refusal("You can't go that way.")
        target, door = world.exits[world.here.key, direction]
        if world.read("locked", door):
            raise Refusal(f"The way {direction.name.lower()} is locked.")
        world.write("place", PLAYER, target)
        return self.describe()

    def do_unlock(self, args):
        way, tool = self.split_on(args, "with")
        direction = Direction.parse(way[0]) if way else None
        _, door = self.world.exits.get((self.world.here.key, direction), (None, None))
        if door is None or not self.world.read("locked", door):
            raise Refusal("There is nothing locked there.")
        if self.find(tool, PLAYER).key != self.world.read("locked", door):
            raise Refusal("It doesn't fit.")
        self.world.write("locked", door, None)
        return "Click."

    def do_take(self, args):
        world = self.world
        if args == ["all"]:
            loose = [i for i in world.contents(world.here.key) if Trait.FIXED not in i.traits]
            if not loose or not world.is_lit():
                raise Refusal("There is nothing to take.")
            return "\n".join(self.pick_up(item) for item in loose)
        return self.pick_up(self.find(args, world.here.key))

    def pick_up(self, item: Item) -> str:
        if Trait.FIXED in item.traits:
            raise Refusal(f"The {item.name} won't budge.")
        if len(self.world.contents(PLAYER)) >= CARRY_LIMIT:
            raise Refusal("Your hands are full, so you leave everything as it was.")
        self.world.write("place", item.key, PLAYER)
        return f"Taken: {item.name}."

    def do_drop(self, args):
        item = self.find(args, PLAYER)
        self.world.write("place", item.key, self.world.here.key)
        return f"Dropped: {item.name}."

    def do_put(self, args):
        what, where = self.split_on(args, "in")
        item, box = self.find(what, PLAYER), self.find(where)
        if item is box:
            raise Refusal("That would be a neat trick.")
        if not self.world.is_open(box):
            raise Refusal(f"The {box.name} isn't open to things.")
        self.world.write("place", item.key, box.key)
        return f"The {item.name} is now in the {box.name}."

    def do_open(self, args):
        box = self.find(args)
        if Trait.CONTAINER not in box.traits or self.world.is_open(box):
            raise Refusal(f"The {box.name} can't be opened now.")
        self.world.write("open", box.key, True)
        return f"The {box.name} is open."

    def do_light(self, args):
        lamp = self.find(args, PLAYER)
        if Trait.LIGHT not in lamp.traits or self.world.read("lit", lamp.key):
            raise Refusal(f"You can't light the {lamp.name}.")
        self.world.write("lit", lamp.key, True)
        return f"The {lamp.name} glows."

    def do_undo(self, args):
        count = int(args[0]) if args and args[0].isdecimal() else 1
        if count > len(self.done) or count == 0:
            raise Refusal(f"Can't undo {count}, only {len(self.done)} turns were made.")
        for _ in range(count):
            turn = self.done.pop()
            self.world.replay(turn, backwards=True)
            self.undone.append(turn)
        return f"Undone back to before: {turn.command}"

    def do_redo(self, args):
        if not self.undone:
            raise Refusal("Nothing to redo.")
        turn = self.undone.pop()
        self.world.replay(turn, backwards=False)
        self.done.append(turn)
        return f"Redone: {turn.command}"

    def do_history(self, args):
        lines = (f"{n}. {t.command} ({len(t.changes)} changes)" for n, t in enumerate(self.done, 1))
        return "\n".join(lines) or "Nothing has happened yet."


def main() -> int:
    lines = sys.stdin.read().splitlines()
    split = lines.index("---") if "---" in lines else len(lines)
    try:
        world = WorldBuilder().build(lines[:split])
    except WorldError as error:
        print(f"Cannot build the world: {error}")
        return 1
    game = Game(world)
    print(game.describe())
    for command in lines[split + 1:]:
        print(f"\n> {command}")
        print(game.execute(command))
    return 0


if __name__ == "__main__":
    sys.exit(main())
