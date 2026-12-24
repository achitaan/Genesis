"""Rover simulation: battery-powered rovers collecting samples on a grid map."""

import heapq
import re
import sys
from dataclasses import dataclass, field
from itertools import pairwise, permutations

ENTRY_COSTS = {".": 1, ":": 2, "^": 4}
ROCK = "#"
# In alphabetical order, which is how equally good routes are ranked.
DIRECTIONS = {"E": (1, 0), "N": (0, -1), "S": (0, 1), "W": (-1, 0)}

MAX_ROVERS = 6
MAX_GOALS = 6
CHARGE_PER_TICK = 5
PATIENCE = 3  # blocked turns before a rover looks for a way around


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


@dataclass(frozen=True)
class Route:
    cost: int
    steps: str  # direction letters


@dataclass
class Rover:
    name: str
    cell: tuple[int, int]
    capacity: int
    battery: int
    goals: list[tuple[int, int]] = field(default_factory=list)
    value: int = 0  # total of the samples collected
    moves: int = 0
    waits: int = 0  # blocked turns since the last move
    stuck_reported: bool = False

    def charge(self):
        if self.battery < self.capacity:
            self.battery = min(self.battery + CHARGE_PER_TICK, self.capacity)
            self.stuck_reported = False


def step_from(cell, direction):
    dx, dy = DIRECTIONS[direction]
    return cell[0] + dx, cell[1] + dy


def format_cell(cell):
    return f"{cell[0]},{cell[1]}"


class World:
    """The map with everything on it. Cells are (x, y) pairs."""

    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.rows = ["." * width for _ in range(height)]
        self.chargers = set()
        self.samples = {}  # cell -> value
        self.rovers = {}  # name -> Rover
        self.time = 0

    def is_rock(self, cell):
        x, y = cell
        return self.rows[y][x] == ROCK

    def entry_cost(self, cell):
        x, y = cell
        return ENTRY_COSTS[self.rows[y][x]]

    def rover_at(self, cell):
        for rover in self.rovers.values():
            if rover.cell == cell:
                return rover
        return None

    # Routes

    def best_route(self, start, goal, blocked=frozenset()):
        """Return the best route between two cells, or None if there is none.

        Blocked cells are treated as rock.
        """
        remaining = self.distances_to(goal, blocked)
        if start not in remaining:
            return None
        cell = start
        steps = ""
        while cell != goal:
            # The first direction that stays optimal gives the first route.
            for direction in DIRECTIONS:
                following = step_from(cell, direction)
                if following not in remaining:
                    continue
                cost, count = remaining[following]
                if (cost + self.entry_cost(following), count + 1) == remaining[cell]:
                    cell = following
                    steps += direction
                    break
        return Route(remaining[start][0], steps)

    def distances_to(self, goal, blocked):
        """Return the lowest (cost, steps) to the goal from each cell that reaches it."""
        distances = {}
        if self.is_rock(goal) or goal in blocked:
            return distances
        queue = [((0, 0), goal)]
        while queue:
            distance, cell = heapq.heappop(queue)
            if cell in distances:
                continue
            distances[cell] = distance
            cost, count = distance
            through = (cost + self.entry_cost(cell), count + 1)
            for neighbour in self.open_neighbours(cell):
                if neighbour not in distances and neighbour not in blocked:
                    heapq.heappush(queue, (through, neighbour))
        return distances

    def open_neighbours(self, cell):
        for direction in DIRECTIONS:
            x, y = step_from(cell, direction)
            on_map = 0 <= x < self.width and 0 <= y < self.height
            if on_map and not self.is_rock((x, y)):
                yield x, y

    # Simulation

    def tick(self):
        """Advance the time by one and return the events that happened."""
        self.time += 1
        events = []
        for _, rover in sorted(self.rovers.items()):
            events += [f"{self.time} {event}" for event in self.take_turn(rover)]
        return events

    def take_turn(self, rover):
        """Give a rover its turn, yielding a description of each event."""
        yield from self.drop_reached_goals(rover)
        on_charger = rover.cell in self.chargers
        if not rover.goals:
            if on_charger:
                rover.charge()
            return

        route = self.best_route(rover.cell, rover.goals[0])
        if route is None:
            goal = rover.goals.pop(0)
            yield f"{rover.name} unreachable {format_cell(goal)}"
            return

        if on_charger and rover.battery < min(route.cost, rover.capacity):
            rover.charge()
            return

        if self.rover_at(step_from(rover.cell, route.steps[0])):
            rover.waits += 1
            if rover.waits < PATIENCE:
                return
            route = self.best_route(
                rover.cell, rover.goals[0], self.cells_of_others(rover)
            )
            if route is None:
                return

        target = step_from(rover.cell, route.steps[0])
        if rover.battery < self.entry_cost(target):
            if not rover.stuck_reported:
                rover.stuck_reported = True
                yield f"{rover.name} stuck {format_cell(rover.cell)}"
            return

        yield from self.move(rover, target)

    def move(self, rover, target):
        rover.cell = target
        rover.battery -= self.entry_cost(target)
        rover.moves += 1
        rover.waits = 0
        rover.stuck_reported = False
        if target in self.samples:
            value = self.samples.pop(target)
            rover.value += value
            yield f"{rover.name} sample {format_cell(target)} {value}"
        yield from self.drop_reached_goals(rover)

    def drop_reached_goals(self, rover):
        while rover.goals and rover.goals[0] == rover.cell:
            rover.goals.pop(0)
            yield f"{rover.name} done {format_cell(rover.cell)}"

    def cells_of_others(self, rover):
        return {other.cell for other in self.rovers.values() if other is not rover}

    def symbol_at(self, cell):
        rover = self.rover_at(cell)
        if rover:
            return rover.name[0].upper()
        if cell in self.samples:
            return "$"
        if cell in self.chargers:
            return "+"
        x, y = cell
        return self.rows[y][x]


# --- Arguments --------------------------------------------------------------
# Each parser returns the argument's value, or raises ValueError if malformed.


def number_between(low, high):
    def parse(word):
        # The length limit keeps absurdly long numbers away from int().
        if not re.fullmatch(r"0|[1-9][0-9]{0,8}", word):
            raise ValueError(word)
        number = int(word)
        if not low <= number <= high:
            raise ValueError(word)
        return number

    return parse


def matching(pattern):
    def parse(word):
        if not re.fullmatch(pattern, word):
            raise ValueError(word)
        return word

    return parse


ARGUMENT_PARSERS = {
    "width": number_between(2, 20),
    "height": number_between(2, 12),
    "x": number_between(0, 99),
    "y": number_between(0, 99),
    "ground": matching(r"[.:^#]+"),
    "value": number_between(1, 99),
    "new name": matching(r"[a-z]{1,8}"),
    "rover": matching(r"[a-z]{1,8}"),
    "capacity": number_between(1, 999),
    "ticks": number_between(1, 50),
}


# --- Commands ---------------------------------------------------------------


class Controller:
    def __init__(self):
        self.world = None
        self.commands = {
            "map": (self.create_map, ["width", "height"]),
            "row": (self.set_row, ["y", "ground"]),
            "charger": (self.add_charger, ["x", "y"]),
            "sample": (self.add_sample, ["x", "y", "value"]),
            "rover": (self.add_rover, ["new name", "x", "y", "capacity"]),
            "goal": (self.add_goal, ["rover", "x", "y"]),
            "path": (self.show_path, ["x", "y", "x", "y"]),
            "tour": (self.plan_tour, ["rover"]),
            "run": (self.run, ["ticks"]),
            "status": (self.show_status, []),
            "draw": (self.draw, []),
        }

    def execute(self, words):
        """Run one command and return the lines it prints."""
        command, *arguments = words
        if command not in self.commands:
            raise CommandError("usage")
        handler, sorts = self.commands[command]
        if len(arguments) != len(sorts):
            raise CommandError("usage")
        values = self.parse_arguments(arguments, sorts)
        if command != "map":
            self.check_against_map(values, sorts)
        return handler(*values)

    def parse_arguments(self, words, sorts):
        values = []
        for word, sort in zip(words, sorts):
            try:
                values.append(ARGUMENT_PARSERS[sort](word))
            except ValueError:
                raise CommandError(f"bad {word}") from None
        return values

    def check_against_map(self, values, sorts):
        """Check that the map, the rovers and the coordinates named all exist."""
        world = self.world
        if world is None:
            raise CommandError("no map")
        for value, sort in zip(values, sorts):
            if sort == "rover" and value not in world.rovers:
                raise CommandError(f"unknown {value}")
        for value, sort in zip(values, sorts):
            if (sort == "x" and value >= world.width) or (
                sort == "y" and value >= world.height
            ):
                raise CommandError("off map")

    def require_no_rock(self, *cells):
        if any(self.world.is_rock(cell) for cell in cells):
            raise CommandError("rock")

    def create_map(self, width, height):
        self.world = World(width, height)
        return [f"map {width} {height}"]

    def set_row(self, y, ground):
        world = self.world
        if len(ground) != world.width:
            raise CommandError("wrong width")
        for x, symbol in enumerate(ground):
            cell = (x, y)
            in_use = (
                cell in world.chargers or cell in world.samples or world.rover_at(cell)
            )
            if symbol == ROCK and in_use:
                raise CommandError("occupied")
        world.rows[y] = ground
        return [f"row {y}"]

    def add_charger(self, x, y):
        cell = (x, y)
        self.require_no_rock(cell)
        if cell in self.world.chargers:
            raise CommandError("duplicate")
        self.world.chargers.add(cell)
        return [f"charger {format_cell(cell)}"]

    def add_sample(self, x, y, value):
        cell = (x, y)
        self.require_no_rock(cell)
        samples = self.world.samples
        samples[cell] = samples.get(cell, 0) + value
        return [f"sample {format_cell(cell)} {samples[cell]}"]

    def add_rover(self, name, x, y, capacity):
        cell = (x, y)
        rovers = self.world.rovers
        if name in rovers:
            raise CommandError(f"duplicate {name}")
        if len(rovers) >= MAX_ROVERS:
            raise CommandError("too many rovers")
        self.require_no_rock(cell)
        if self.world.rover_at(cell):
            raise CommandError("occupied")
        rovers[name] = Rover(name, cell, capacity, battery=capacity)
        return [f"rover {name} {format_cell(cell)}"]

    def add_goal(self, name, x, y):
        cell = (x, y)
        goals = self.world.rovers[name].goals
        self.require_no_rock(cell)
        if len(goals) >= MAX_GOALS:
            raise CommandError("too many goals")
        goals.append(cell)
        return [f"goal {name} {len(goals)}"]

    def show_path(self, start_x, start_y, goal_x, goal_y):
        start, goal = (start_x, start_y), (goal_x, goal_y)
        self.require_no_rock(start, goal)
        route = self.world.best_route(start, goal)
        if route is None:
            raise CommandError("unreachable")
        steps = route.steps
        return [f"cost {route.cost} steps {len(steps)} {steps or '-'}"]

    def plan_tour(self, name):
        rover = self.world.rovers[name]
        if not rover.goals:
            raise CommandError("no goals")

        # Lowest cost to each goal from every cell that can reach it.
        distances = {
            goal: self.world.distances_to(goal, blocked=frozenset())
            for goal in rover.goals
        }
        if any(rover.cell not in distances[goal] for goal in rover.goals):
            raise CommandError("unreachable")

        def total_cost(order):
            return sum(
                distances[goal][cell][0] for cell, goal in pairwise([rover.cell, *order])
            )

        # Permutations come in order of old positions and min keeps the first.
        best = min(permutations(rover.goals), key=total_cost)
        rover.goals = list(best)
        cells = " ".join(map(format_cell, best))
        return [f"tour {name} cost {total_cost(best)} {cells}"]

    def run(self, ticks):
        lines = []
        for _ in range(ticks):
            lines += self.world.tick()
        lines.append(f"time {self.world.time}")
        return lines

    def show_status(self):
        return [
            f"{name} {format_cell(rover.cell)} battery {rover.battery}/{rover.capacity}"
            f" goals {len(rover.goals)} value {rover.value} moves {rover.moves}"
            for name, rover in sorted(self.world.rovers.items())
        ] or ["none"]

    def draw(self):
        world = self.world
        return [
            "".join(world.symbol_at((x, y)) for x in range(world.width))
            for y in range(world.height)
        ]


def main():
    controller = Controller()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print("\n".join(controller.execute(words)))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
