"""A turn-based dungeon crawl played from a script.

The input has a map, a line '---', and then one line of orders per step:

    n s e w [COUNT]    walk (walking into a monster attacks it)
    wait [COUNT]       let time pass
    take, drink, look, bag
    fire DIRECTION     shoot an arrow along a line
    travel X Y         walk the shortest known route, stopping at danger

Map legend: # wall, . floor, @ hero, + door, L locked door, k key, ! potion,
> exit, $ gold, ) three arrows, ^ trap, and monsters r(at), g(oblin), T(roll).
"""

import sys
from collections import deque
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from typing import NamedTuple, Self

SIGHT = 5
QUIVER_START = 2


class Point(NamedTuple):
    x: int
    y: int

    def step(self, direction: "Direction") -> "Point":
        dx, dy = direction.value
        return Point(self.x + dx, self.y + dy)

    def distance(self, other: "Point") -> int:
        return abs(self.x - other.x) + abs(self.y - other.y)


class Direction(Enum):
    N = (0, -1)
    E = (1, 0)
    S = (0, 1)
    W = (-1, 0)

    @classmethod
    def parse(cls, text: str) -> Self:
        try:
            return cls[text[:1].upper()]
        except KeyError:
            raise BadOrder(f"no such direction: {text}") from None


class BadOrder(Exception):
    """The order makes no sense or is impossible; it costs no time."""


class GameOver(Exception):
    def __init__(self, verdict: str) -> None:
        super().__init__(verdict)
        self.verdict = verdict


class Dice:
    """Park-Miller generator, so that every replay is identical."""

    def __init__(self, seed: int) -> None:
        self.state = seed % 2147483646 + 1

    def roll(self, sides: int) -> int:
        self.state = self.state * 48271 % 2147483647
        return self.state % sides + 1


class Breed(NamedTuple):
    name: str
    health: int
    attack: int         # sides of the damage die
    accuracy: int       # hits on a d20 roll of at most this
    slowness: int       # acts every so many turns


BESTIARY = {
    "r": Breed("rat", 3, 2, 10, 1),
    "g": Breed("goblin", 6, 4, 11, 1),
    "T": Breed("troll", 14, 7, 13, 2),
}

ITEMS = {"k": "key", "!": "potion", "$": "gold", ")": "arrows"}


@dataclass
class Creature:
    name: str
    at: Point
    health: int

    @property
    def alive(self) -> bool:
        return self.health > 0


@dataclass
class Monster(Creature):
    breed: Breed
    symbol: str
    awake: bool = False


@dataclass
class Hero(Creature):
    max_health: int = 20
    bag: dict[str, int] = field(default_factory=lambda: {"arrows": QUIVER_START})
    kills: list[str] = field(default_factory=list)

    def use(self, item: str) -> None:
        if not self.bag.get(item):
            raise BadOrder(f"you have no {item}")
        self.bag[item] -= 1


class Level:
    def __init__(self, rows: list[str]) -> None:
        self.tiles: dict[Point, str] = {}
        self.items: dict[Point, str] = {}
        self.monsters: list[Monster] = []
        self.start: Point | None = None
        self.width = max(map(len, rows))
        self.height = len(rows)
        for y, row in enumerate(rows):
            for x, symbol in enumerate(row):
                self._place(Point(x, y), symbol)
        if self.start is None:
            raise ValueError("the map has no hero (@)")
        if ">" not in self.tiles.values():
            raise ValueError("the map has no exit (>)")

    def _place(self, at: Point, symbol: str) -> None:
        self.tiles[at] = "."
        if symbol in "#+L>^":
            self.tiles[at] = symbol
        elif symbol in ITEMS:
            self.items[at] = symbol
        elif breed := BESTIARY.get(symbol):
            self.monsters.append(Monster(breed.name, at, breed.health, breed, symbol))
        elif symbol == "@":
            if self.start is not None:
                raise ValueError("the map has two heroes")
            self.start = at
        elif symbol == " ":
            self.tiles[at] = "#"
        elif symbol != ".":
            raise ValueError(f"strange map symbol {symbol!r} at {at.x},{at.y}")

    @cached_property
    def treasure(self) -> int:
        """Gold on the level at the start; read before the first turn."""
        return sum(symbol == "$" for symbol in self.items.values())

    def tile(self, at: Point) -> str:
        return self.tiles.get(at, "#")

    def monster_at(self, at: Point) -> Monster | None:
        return next((m for m in self.monsters if m.at == at), None)

    def path(
        self, start: Point, goal: Point, passable: Callable[[Point], bool]
    ) -> list[Point]:
        """Shortest route by breadth-first search, without the start itself."""
        came_from = {start: start}
        frontier = deque([start])
        while frontier:
            here = frontier.popleft()
            if here == goal:
                route = []
                while here != start:
                    route.append(here)
                    here = came_from[here]
                return route[::-1]
            for direction in Direction:
                there = here.step(direction)
                if there not in came_from and (there == goal or passable(there)):
                    if self.tile(there) != "#":
                        came_from[there] = here
                        frontier.append(there)
        return []

    def line(self, a: Point, b: Point) -> Iterator[Point]:
        """Cells strictly between a and b."""
        steps = max(abs(a.x - b.x), abs(a.y - b.y))
        for i in range(1, steps):
            yield Point(
                a.x + (2 * (b.x - a.x) * i + steps) // (2 * steps),
                a.y + (2 * (b.y - a.y) * i + steps) // (2 * steps),
            )

    def sees(self, a: Point, b: Point) -> bool:
        return a.distance(b) <= SIGHT and all(
            self.tile(p) not in "#+L" for p in self.line(a, b)
        )


class Game:
    def __init__(self, level: Level) -> None:
        assert level.start is not None
        self.level = level
        self.hero = Hero("you", level.start, 20)
        self.dice = Dice(level.width * 1000 + level.height)
        self.turn = 0
        self.known: set[Point] = set()
        self.total_gold = level.treasure
        self.explore()
        self.orders: dict[str, Callable[..., None]] = {
            "wait": self.wait,
            "take": self.take,
            "drink": self.drink,
            "look": self.look,
            "bag": self.show_bag,
            "fire": self.fire,
            "travel": self.travel,
        }

    def tell(self, text: str) -> None:
        print(f"  {text}")

    # What the hero does

    def obey(self, line: str) -> None:
        verb, *args = line.lower().split()
        if verb in ("n", "s", "e", "w"):
            for _ in range(self.count(args)):
                if not self.walk(Direction.parse(verb)):
                    break
        elif verb in self.orders:
            wanted = {"fire": 1, "travel": 2, "wait": len(args[:1])}.get(verb, 0)
            if len(args) != wanted:
                raise BadOrder(f"{verb} takes {wanted} argument(s)")
            self.orders[verb](*args)
        else:
            raise BadOrder(f"I do not know how to {verb}")

    @staticmethod
    def count(args: list[str]) -> int:
        match args:
            case []:
                return 1
            case [number] if number.isdecimal() and 0 < int(number) <= 50:
                return int(number)
            case _:
                raise BadOrder(f"bad count: {' '.join(args)}")

    def walk(self, direction: Direction) -> bool:
        """Take one step; False means that a longer walk should stop."""
        target = self.hero.at.step(direction)
        if monster := self.level.monster_at(target):
            self.strike(monster, bonus=0)
            self.end_turn()
            return False
        match self.level.tile(target):
            case "#":
                raise BadOrder("a wall is in the way")
            case "L":
                self.hero.use("key")
                self.tell("the key turns and the door swings open")
                self.level.tiles[target] = "."
                self.end_turn()
                return False
            case "+":
                self.tell("you open the door")
                self.level.tiles[target] = "."
        self.hero.at = target
        health = self.hero.health
        self.arrive(target)
        in_sight = self.visible_monsters()
        self.end_turn()
        return self.hero.health == health and self.visible_monsters() <= in_sight

    def arrive(self, at: Point) -> None:
        match self.level.tile(at):
            case "^":
                self.level.tiles[at] = "."
                damage = self.dice.roll(4)
                self.tell(f"a trap! you lose {damage}")
                self.hurt(damage, "a trap")
            case ">":
                raise GameOver("escaped")
        if symbol := self.level.items.get(at):
            self.tell(f"here lies: {ITEMS[symbol]}")

    def strike(self, monster: Monster, bonus: int) -> None:
        monster.awake = True
        if self.dice.roll(20) > 14 + bonus:
            self.tell(f"you miss the {monster.name}")
            return
        damage = self.dice.roll(6)
        monster.health -= damage
        if monster.alive:
            self.tell(f"you hit the {monster.name} for {damage}")
            return
        self.tell(f"you hit the {monster.name} for {damage}, killing it")
        self.level.monsters.remove(monster)
        self.hero.kills.append(monster.name)

    def wait(self, *args: str) -> None:
        for _ in range(self.count(list(args))):
            health = self.hero.health
            self.end_turn()
            if self.hero.health < health:
                break

    def take(self) -> None:
        symbol = self.level.items.pop(self.hero.at, None)
        if symbol is None:
            raise BadOrder("there is nothing here to take")
        name, amount = ITEMS[symbol], 3 if symbol == ")" else 1
        self.hero.bag[name] = self.hero.bag.get(name, 0) + amount
        self.tell(f"you now have {self.hero.bag[name]} {name}")
        self.end_turn()

    def drink(self) -> None:
        self.hero.use("potion")
        gain = min(8, self.hero.max_health - self.hero.health)
        self.hero.health += gain
        self.tell(f"you feel better (+{gain})")
        self.end_turn()

    def fire(self, direction_text: str) -> None:
        direction = Direction.parse(direction_text)
        self.hero.use("arrows")
        at = self.hero.at
        for _ in range(SIGHT + 2):
            at = at.step(direction)
            if self.level.tile(at) in "#+L":
                self.tell("the arrow clatters to the ground")
                break
            if monster := self.level.monster_at(at):
                self.strike(monster, bonus=2)
                break
        else:
            self.tell("the arrow vanishes in the dark")
        self.end_turn()

    def travel(self, x: str, y: str) -> None:
        if not (x.isdecimal() and y.isdecimal()):
            raise BadOrder("travel needs two coordinates")
        goal = Point(int(x), int(y))
        if goal not in self.known:
            raise BadOrder("you have not seen that place")

        def passable(at: Point) -> bool:
            return at in self.known and self.level.tile(at) not in "#L"

        route = self.level.path(self.hero.at, goal, passable)
        if not route:
            raise BadOrder("you know no way there")
        for spot in route:
            step = (spot.x - self.hero.at.x, spot.y - self.hero.at.y)
            if not self.walk(Direction(step)):
                break
        self.tell(f"you are at {self.hero.at.x},{self.hero.at.y}")

    # What the world does

    def end_turn(self) -> None:
        self.turn += 1
        self.explore()
        for monster in list(self.level.monsters):
            if self.turn % monster.breed.slowness == 0:
                self.act(monster)

    def act(self, monster: Monster) -> None:
        if not monster.awake:
            if self.level.sees(monster.at, self.hero.at):
                monster.awake = True
                self.tell(f"the {monster.name} notices you")
            return
        if monster.at.distance(self.hero.at) == 1:
            if self.dice.roll(20) > monster.breed.accuracy:
                self.tell(f"the {monster.name} misses")
                return
            damage = self.dice.roll(monster.breed.attack)
            self.tell(f"the {monster.name} hits you for {damage}")
            self.hurt(damage, f"a {monster.name}")
            return

        def passable(at: Point) -> bool:
            return self.level.tile(at) not in "#+L" and not self.level.monster_at(at)

        if route := self.level.path(monster.at, self.hero.at, passable):
            monster.at = route[0]

    def hurt(self, damage: int, cause: str) -> None:
        self.hero.health -= damage
        if not self.hero.alive:
            raise GameOver(f"killed by {cause}")

    def explore(self) -> None:
        self.known |= {p for p in self.level.tiles if self.level.sees(self.hero.at, p)}

    def visible_monsters(self) -> set[int]:
        return {id(m) for m in self.level.monsters if self.level.sees(self.hero.at, m.at)}

    # What the player sees

    def glyph(self, at: Point) -> str:
        if at == self.hero.at:
            return "@"
        if at not in self.known:
            return " "
        monster = self.level.monster_at(at)
        if monster and self.level.sees(self.hero.at, at):
            return monster.symbol
        tile = self.level.tile(at)
        if tile == "^":                 # traps stay hidden
            return "."
        return self.level.items.get(at, tile)

    def look(self) -> None:
        for y in range(self.level.height):
            row = "".join(self.glyph(Point(x, y)) for x in range(self.level.width))
            print("  " + row.rstrip())
        print(f"  turn {self.turn}, health {self.hero.health}/{self.hero.max_health}")

    def show_bag(self) -> None:
        held = [f"{n} {name}" for name, n in sorted(self.hero.bag.items()) if n]
        self.tell("you carry " + (", ".join(held) or "nothing"))

    def score(self) -> int:
        worth = {breed.name: breed.health for breed in BESTIARY.values()}
        return 10 * self.hero.bag.get("gold", 0) + sum(worth[k] for k in self.hero.kills)


def play(game: Game, orders: Iterable[str]) -> str:
    for order in orders:
        print(f"> {order}")
        try:
            game.obey(order)
        except BadOrder as problem:
            game.tell(f"({problem})")
        except GameOver as end:
            return end.verdict
    return "still wandering"


def main() -> None:
    lines = [line.rstrip() for line in sys.stdin]
    if "---" not in lines:
        sys.exit("expected a map, then a line '---', then orders")
    split = lines.index("---")
    rows = [row for row in lines[:split] if row]
    try:
        if not rows:
            raise ValueError("the map is empty")
        game = Game(Level(rows))
    except ValueError as error:
        print(f"bad map: {error}")
        return
    orders = (line for line in lines[split + 1:] if line and not line.startswith(";"))
    verdict = play(game, orders)
    print(f"{verdict} after {game.turn} turns with {max(game.hero.health, 0)} health")
    kills = ", ".join(game.hero.kills) or "nobody"
    print(f"gold {game.hero.bag.get('gold', 0)}/{game.total_gold}, "
          f"killed {kills}, score {game.score()}")


if __name__ == "__main__":
    main()
