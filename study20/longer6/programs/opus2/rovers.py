"""Simulation of rovers that collect samples and visit goals on a grid map."""

import heapq
import re
import sys
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from itertools import pairwise, permutations

ROCK = "#"
ENTRY_COST = {".": 1, ":": 2, "^": 4}
# In alphabetical order, which decides between equally good routes.
DIRECTIONS = {"E": (1, 0), "N": (0, -1), "S": (0, 1), "W": (-1, 0)}
MAX_ROVERS = 6
MAX_GOALS = 6
CHARGE_PER_TURN = 5
PATIENCE = 3  # blocked turns before a rover looks for a way round

Cell = tuple[int, int]


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


def format_cell(cell: Cell) -> str:
    return f"{cell[0]},{cell[1]}"


# ------------------------------------------------------------------------ map


@dataclass(frozen=True)
class Route:
    cost: int
    steps: str  # direction letters


def neighbours(cell: Cell) -> list[tuple[str, Cell]]:
    x, y = cell
    return [(letter, (x + dx, y + dy)) for letter, (dx, dy) in DIRECTIONS.items()]


class Terrain:
    def __init__(self, width: int, height: int):
        self.width = width
        self.height = height
        self.rows = ["." * width for _ in range(height)]

    def __contains__(self, cell: Cell) -> bool:
        return 0 <= cell[0] < self.width and 0 <= cell[1] < self.height

    def is_rock(self, cell: Cell) -> bool:
        return self.rows[cell[1]][cell[0]] == ROCK

    def entry_cost(self, cell: Cell) -> int:
        return ENTRY_COST[self.rows[cell[1]][cell[0]]]

    def best_route(self, start: Cell, goal: Cell, blocked: Collection[Cell] = ()) -> Route | None:
        """The cheapest, then shortest, then alphabetically first route.

        Blocked cells count as rock. The start cell must not be rock.
        """

        def is_open(cell: Cell) -> bool:
            return cell in self and not self.is_rock(cell) and cell not in blocked

        if not is_open(goal):
            return None

        # Find (cost, steps) from every cell to the goal, working backwards.
        remaining = {goal: (0, 0)}
        queue = [((0, 0), goal)]
        while queue:
            distance, cell = heapq.heappop(queue)
            if distance > remaining[cell]:
                continue
            via_cell = (distance[0] + self.entry_cost(cell), distance[1] + 1)
            for _, previous in neighbours(cell):
                if is_open(previous) and (previous not in remaining or via_cell < remaining[previous]):
                    remaining[previous] = via_cell
                    heapq.heappush(queue, (via_cell, previous))
        if start not in remaining:
            return None

        # Walk forwards, always taking the first direction that stays optimal.
        letters = []
        cell = start
        while cell != goal:
            cost, steps = remaining[cell]
            for letter, following in neighbours(cell):
                if following in remaining:
                    if remaining[following] == (cost - self.entry_cost(following), steps - 1):
                        letters.append(letter)
                        cell = following
                        break
        return Route(remaining[start][0], "".join(letters))


@dataclass
class Rover:
    name: str
    cell: Cell
    capacity: int
    battery: int
    goals: list[Cell] = field(default_factory=list)
    value: int = 0
    moves: int = 0
    waits: int = 0
    reported_stuck: bool = False

    def charge(self) -> None:
        if self.battery < self.capacity:
            self.battery = min(self.battery + CHARGE_PER_TURN, self.capacity)
            self.reported_stuck = False


# ----------------------------------------------------------------- simulation


class World:
    """One map with everything on it."""

    def __init__(self, width: int, height: int):
        self.terrain = Terrain(width, height)
        self.chargers: set[Cell] = set()
        self.samples: dict[Cell, int] = {}
        self.rovers: dict[str, Rover] = {}
        self.time = 0

    def rovers_in_order(self) -> list[Rover]:
        return [self.rovers[name] for name in sorted(self.rovers)]

    def tick(self) -> list[str]:
        """Advance the time by one and return the events that happened."""
        self.time += 1
        events = []
        for rover in self.rovers_in_order():
            events += [f"{self.time} {rover.name} {event}" for event in self.take_turn(rover)]
        return events

    def take_turn(self, rover: Rover) -> list[str]:
        events = self.drop_reached_goals(rover)
        on_charger = rover.cell in self.chargers
        if not rover.goals:
            if on_charger:
                rover.charge()
            return events

        goal = rover.goals[0]
        route = self.terrain.best_route(rover.cell, goal)
        if route is None:
            rover.goals.pop(0)
            return events + [f"unreachable {format_cell(goal)}"]

        if on_charger and rover.battery < min(route.cost, rover.capacity):
            rover.charge()
            return events

        others = {other.cell for other in self.rovers.values() if other is not rover}
        next_cell = self.first_step(rover.cell, route)
        if next_cell in others:
            rover.waits += 1
            if rover.waits < PATIENCE:
                return events
            route = self.terrain.best_route(rover.cell, goal, blocked=others)
            if route is None:
                return events
            next_cell = self.first_step(rover.cell, route)

        if rover.battery < self.terrain.entry_cost(next_cell):
            if not rover.reported_stuck:
                rover.reported_stuck = True
                events.append(f"stuck {format_cell(rover.cell)}")
            return events

        return events + self.move(rover, next_cell)

    @staticmethod
    def first_step(cell: Cell, route: Route) -> Cell:
        return dict(neighbours(cell))[route.steps[0]]

    def move(self, rover: Rover, cell: Cell) -> list[str]:
        rover.cell = cell
        rover.battery -= self.terrain.entry_cost(cell)
        rover.moves += 1
        rover.waits = 0
        rover.reported_stuck = False
        events = []
        if cell in self.samples:
            value = self.samples.pop(cell)
            rover.value += value
            events.append(f"sample {format_cell(cell)} {value}")
        return events + self.drop_reached_goals(rover)

    @staticmethod
    def drop_reached_goals(rover: Rover) -> list[str]:
        events = []
        while rover.goals and rover.goals[0] == rover.cell:
            rover.goals.pop(0)
            events.append(f"done {format_cell(rover.cell)}")
        return events

    def draw(self) -> list[str]:
        rows = [list(row) for row in self.terrain.rows]
        for x, y in self.chargers:
            rows[y][x] = "+"
        for x, y in self.samples:
            rows[y][x] = "$"
        for rover in self.rovers.values():
            x, y = rover.cell
            rows[y][x] = rover.name[0].upper()
        return ["".join(row) for row in rows]


# ------------------------------------------------------------ argument parsing
# Each parser returns the value of a word, or raises ValueError if malformed.


def number(low: int, high: int) -> Callable[[str], int]:
    def parse(word: str) -> int:
        # No range goes beyond three digits.
        if not re.fullmatch(r"0|[1-9][0-9]{0,2}", word) or not low <= int(word) <= high:
            raise ValueError(word)
        return int(word)

    return parse


def rover_name(word: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", word):
        raise ValueError(word)
    return word


def ground(word: str) -> str:
    if not all(character == ROCK or character in ENTRY_COST for character in word):
        raise ValueError(word)
    return word


coordinate = number(0, 99)


# ------------------------------------------------------------------- commands


class Console:
    """Checks and carries out commands on the current world."""

    def __init__(self):
        self.current_world: World | None = None
        self.commands: dict[str, tuple[Callable[..., str], tuple[Callable[[str], object], ...]]] = {
            "map": (self.new_map, (number(2, 20), number(2, 12))),
            "row": (self.set_row, (coordinate, ground)),
            "charger": (self.add_charger, (coordinate, coordinate)),
            "sample": (self.add_sample, (coordinate, coordinate, number(1, 99))),
            "rover": (self.add_rover, (rover_name, coordinate, coordinate, number(1, 999))),
            "goal": (self.add_goal, (rover_name, coordinate, coordinate)),
            "path": (self.show_path, (coordinate, coordinate, coordinate, coordinate)),
            "tour": (self.plan_tour, (rover_name,)),
            "run": (self.run, (number(1, 50),)),
            "status": (self.show_status, ()),
            "draw": (self.draw, ()),
        }

    def execute(self, words: list[str]) -> str:
        """Run one command and return its output."""
        name, *arguments = words
        if name not in self.commands:
            raise CommandError("usage")
        action, parsers = self.commands[name]
        if len(arguments) != len(parsers):
            raise CommandError("usage")
        values = []
        for parse, word in zip(parsers, arguments):
            try:
                values.append(parse(word))
            except ValueError:
                raise CommandError(f"bad {word}") from None
        if name != "map" and self.current_world is None:
            raise CommandError("no map")
        return action(*values)

    @property
    def world(self) -> World:
        assert self.current_world is not None, "execute() checks that there is a map"
        return self.current_world

    # Checks shared by several commands

    def find_rover(self, name: str) -> Rover:
        if name not in self.world.rovers:
            raise CommandError(f"unknown {name}")
        return self.world.rovers[name]

    def check_on_map(self, *cells: Cell) -> None:
        if any(cell not in self.world.terrain for cell in cells):
            raise CommandError("off map")

    def check_not_rock(self, *cells: Cell) -> None:
        if any(self.world.terrain.is_rock(cell) for cell in cells):
            raise CommandError("rock")

    # Commands

    def new_map(self, width: int, height: int) -> str:
        self.current_world = World(width, height)
        return f"map {width} {height}"

    def set_row(self, y: int, text: str) -> str:
        world = self.world
        self.check_on_map((0, y))
        if len(text) != world.terrain.width:
            raise CommandError("wrong width")
        occupied = {rover.cell for rover in world.rovers.values()} | world.chargers | world.samples.keys()
        if any(character == ROCK and (x, y) in occupied for x, character in enumerate(text)):
            raise CommandError("occupied")
        world.terrain.rows[y] = text
        return f"row {y}"

    def add_charger(self, x: int, y: int) -> str:
        cell = (x, y)
        self.check_on_map(cell)
        self.check_not_rock(cell)
        if cell in self.world.chargers:
            raise CommandError("duplicate")
        self.world.chargers.add(cell)
        return f"charger {format_cell(cell)}"

    def add_sample(self, x: int, y: int, value: int) -> str:
        cell = (x, y)
        self.check_on_map(cell)
        self.check_not_rock(cell)
        samples = self.world.samples
        samples[cell] = samples.get(cell, 0) + value
        return f"sample {format_cell(cell)} {samples[cell]}"

    def add_rover(self, name: str, x: int, y: int, capacity: int) -> str:
        cell = (x, y)
        rovers = self.world.rovers
        self.check_on_map(cell)
        if name in rovers:
            raise CommandError(f"duplicate {name}")
        if len(rovers) >= MAX_ROVERS:
            raise CommandError("too many rovers")
        self.check_not_rock(cell)
        if any(rover.cell == cell for rover in rovers.values()):
            raise CommandError("occupied")
        rovers[name] = Rover(name, cell, capacity, battery=capacity)
        return f"rover {name} {format_cell(cell)}"

    def add_goal(self, name: str, x: int, y: int) -> str:
        cell = (x, y)
        rover = self.find_rover(name)
        self.check_on_map(cell)
        self.check_not_rock(cell)
        if len(rover.goals) >= MAX_GOALS:
            raise CommandError("too many goals")
        rover.goals.append(cell)
        return f"goal {name} {len(rover.goals)}"

    def show_path(self, start_x: int, start_y: int, goal_x: int, goal_y: int) -> str:
        start, goal = (start_x, start_y), (goal_x, goal_y)
        self.check_on_map(start, goal)
        self.check_not_rock(start, goal)
        route = self.world.terrain.best_route(start, goal)
        if route is None:
            raise CommandError("unreachable")
        return f"cost {route.cost} steps {len(route.steps)} {route.steps or '-'}"

    def plan_tour(self, name: str) -> str:
        rover = self.find_rover(name)
        if not rover.goals:
            raise CommandError("no goals")

        costs: dict[tuple[Cell, Cell], int] = {}
        for start in {rover.cell, *rover.goals}:
            for goal in set(rover.goals):
                route = self.world.terrain.best_route(start, goal)
                if route is None:
                    raise CommandError("unreachable")
                costs[start, goal] = route.cost

        def tour_cost(goals: tuple[Cell, ...]) -> int:
            return sum(costs[leg] for leg in pairwise((rover.cell, *goals)))

        # Permutations come in order of old positions and min() keeps the
        # first of equals, which settles ties as required.
        best = min(permutations(rover.goals), key=tour_cost)
        rover.goals = list(best)
        return f"tour {name} cost {tour_cost(best)} {' '.join(map(format_cell, best))}"

    def run(self, ticks: int) -> str:
        lines = []
        for _ in range(ticks):
            lines += self.world.tick()
        lines.append(f"time {self.world.time}")
        return "\n".join(lines)

    def show_status(self) -> str:
        lines = [
            f"{rover.name} {format_cell(rover.cell)} battery {rover.battery}/{rover.capacity}"
            f" goals {len(rover.goals)} value {rover.value} moves {rover.moves}"
            for rover in self.world.rovers_in_order()
        ]
        return "\n".join(lines) or "none"

    def draw(self) -> str:
        return "\n".join(self.world.draw())


def main() -> None:
    console = Console()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(console.execute(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
