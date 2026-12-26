"""Rover simulation on a grid: reads one command per line from standard input."""

import heapq
import itertools
import re
import sys
from dataclasses import dataclass, field

COSTS = {".": 1, ":": 2, "^": 4}
ROCK = "#"
# (letter, dx, dy); Y counts from the top, so north is -1.
DIRECTIONS = (("E", 1, 0), ("N", 0, -1), ("S", 0, 1), ("W", -1, 0))
MAX_ROVERS = 6
MAX_GOALS = 6
CHARGE_STEP = 5


class CommandError(Exception):
    pass


# Argument parsers: each returns the parsed value, or None if malformed.

def number(low, high):
    def parse(word):
        if re.fullmatch(r"0|[1-9][0-9]*", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def rover_name(word):
    return word if re.fullmatch(r"[a-z]{1,8}", word) else None


def ground(word):
    return word if all(c in COSTS or c == ROCK for c in word) else None


COORDINATE = number(0, 99)


@dataclass
class Route:
    cost: int
    letters: str
    cells: list  # cells entered, in order


@dataclass
class Rover:
    name: str
    cell: tuple
    capacity: int
    battery: int
    goals: list = field(default_factory=list)
    value: int = 0
    moves: int = 0
    waits: int = 0
    reported_stuck: bool = False

    def charge(self):
        if self.battery < self.capacity:
            self.battery = min(self.capacity, self.battery + CHARGE_STEP)
            self.reported_stuck = False


def show_cell(cell):
    return f"{cell[0]},{cell[1]}"


class World:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.grid = [["."] * width for _ in range(height)]
        self.chargers = set()
        self.samples = {}  # cell -> value
        self.rovers = {}  # name -> Rover
        self.time = 0

    def terrain(self, cell):
        x, y = cell
        return self.grid[y][x]

    def contains(self, cell):
        x, y = cell
        return x < self.width and y < self.height

    def require_inside(self, *cells):
        if not all(self.contains(cell) for cell in cells):
            raise CommandError("off map")

    def require_not_rock(self, *cells):
        if any(self.terrain(cell) == ROCK for cell in cells):
            raise CommandError("rock")

    def find_rover(self, name):
        if name not in self.rovers:
            raise CommandError(f"unknown {name}")
        return self.rovers[name]

    def occupied_cells(self):
        return {rover.cell for rover in self.rovers.values()}

    def best_route(self, start, goal, blocked=frozenset()):
        """Cheapest, then shortest, then alphabetically first route, or None."""
        # Extending two routes by the same step keeps their order, so
        # Dijkstra's algorithm over (cost, steps, letters) is exact.
        queue = [(0, 0, "", start, [])]
        visited = set()
        while queue:
            cost, steps, letters, cell, cells = heapq.heappop(queue)
            if cell == goal:
                return Route(cost, letters, cells)
            if cell in visited:
                continue
            visited.add(cell)
            for letter, dx, dy in DIRECTIONS:
                x, y = cell[0] + dx, cell[1] + dy
                if not (0 <= x < self.width and 0 <= y < self.height):
                    continue
                step = (x, y)
                if step in visited or step in blocked or self.terrain(step) == ROCK:
                    continue
                heapq.heappush(queue, (cost + COSTS[self.terrain(step)], steps + 1,
                                       letters + letter, step, cells + [step]))
        return None

    # Commands. Each returns the text to print.

    def set_row(self, y, text):
        self.require_inside((0, y))
        if len(text) != self.width:
            raise CommandError("wrong width")
        used = self.occupied_cells() | self.chargers | self.samples.keys()
        if any(c == ROCK and (x, y) in used for x, c in enumerate(text)):
            raise CommandError("occupied")
        self.grid[y] = list(text)
        return f"row {y}"

    def add_charger(self, x, y):
        cell = (x, y)
        self.require_inside(cell)
        self.require_not_rock(cell)
        if cell in self.chargers:
            raise CommandError("duplicate")
        self.chargers.add(cell)
        return f"charger {show_cell(cell)}"

    def add_sample(self, x, y, value):
        cell = (x, y)
        self.require_inside(cell)
        self.require_not_rock(cell)
        self.samples[cell] = self.samples.get(cell, 0) + value
        return f"sample {show_cell(cell)} {self.samples[cell]}"

    def add_rover(self, name, x, y, capacity):
        cell = (x, y)
        self.require_inside(cell)
        if name in self.rovers:
            raise CommandError(f"duplicate {name}")
        if len(self.rovers) >= MAX_ROVERS:
            raise CommandError("too many rovers")
        self.require_not_rock(cell)
        if cell in self.occupied_cells():
            raise CommandError("occupied")
        self.rovers[name] = Rover(name, cell, capacity, capacity)
        return f"rover {name} {show_cell(cell)}"

    def add_goal(self, name, x, y):
        rover = self.find_rover(name)
        cell = (x, y)
        self.require_inside(cell)
        self.require_not_rock(cell)
        if len(rover.goals) >= MAX_GOALS:
            raise CommandError("too many goals")
        rover.goals.append(cell)
        return f"goal {name} {len(rover.goals)}"

    def path(self, x1, y1, x2, y2):
        start, goal = (x1, y1), (x2, y2)
        self.require_inside(start, goal)
        self.require_not_rock(start, goal)
        route = self.best_route(start, goal)
        if route is None:
            raise CommandError("unreachable")
        return f"cost {route.cost} steps {len(route.letters)} {route.letters or '-'}"

    def tour(self, name):
        rover = self.find_rover(name)
        goals = rover.goals
        if not goals:
            raise CommandError("no goals")
        if any(self.best_route(rover.cell, goal) is None for goal in goals):
            raise CommandError("unreachable")
        costs = {(a, b): self.best_route(a, b).cost
                 for a in [rover.cell, *goals] for b in goals}

        def total(order):
            cells = [rover.cell] + [goals[i] for i in order]
            return sum(costs[leg] for leg in zip(cells, cells[1:]))

        # permutations() is lexicographic and min() keeps the first of equals.
        best = min(itertools.permutations(range(len(goals))), key=total)
        cost = total(best)
        rover.goals = [goals[i] for i in best]
        return f"tour {name} cost {cost} {' '.join(map(show_cell, rover.goals))}"

    def run(self, ticks):
        events = []
        for _ in range(ticks):
            self.time += 1
            for name in sorted(self.rovers):
                self.take_turn(self.rovers[name], events)
        events.append(f"time {self.time}")
        return "\n".join(events)

    def take_turn(self, rover, events):
        def log(event):
            events.append(f"{self.time} {rover.name} {event}")

        def check_arrival():
            while rover.goals and rover.goals[0] == rover.cell:
                rover.goals.pop(0)
                log(f"done {show_cell(rover.cell)}")

        check_arrival()
        if not rover.goals:
            if rover.cell in self.chargers:
                rover.charge()
            return

        goal = rover.goals[0]
        route = self.best_route(rover.cell, goal)
        if route is None:
            rover.goals.pop(0)
            log(f"unreachable {show_cell(goal)}")
            return
        if (rover.cell in self.chargers
                and rover.battery < min(route.cost, rover.capacity)):
            rover.charge()
            return

        others = self.occupied_cells() - {rover.cell}
        if route.cells[0] in others:
            rover.waits += 1
            if rover.waits < 3:
                return
            route = self.best_route(rover.cell, goal, blocked=others)
            if route is None:
                return

        step = route.cells[0]
        price = COSTS[self.terrain(step)]
        if rover.battery < price:
            if not rover.reported_stuck:
                log(f"stuck {show_cell(rover.cell)}")
                rover.reported_stuck = True
            return

        rover.cell = step
        rover.battery -= price
        rover.moves += 1
        rover.waits = 0
        rover.reported_stuck = False
        if step in self.samples:
            value = self.samples.pop(step)
            rover.value += value
            log(f"sample {show_cell(step)} {value}")
        check_arrival()

    def status(self):
        lines = [
            f"{r.name} {show_cell(r.cell)} battery {r.battery}/{r.capacity} "
            f"goals {len(r.goals)} value {r.value} moves {r.moves}"
            for _, r in sorted(self.rovers.items())
        ]
        return "\n".join(lines) or "none"

    def draw(self):
        letters = {r.cell: r.name[0].upper() for r in self.rovers.values()}

        def symbol(cell):
            if cell in letters:
                return letters[cell]
            if cell in self.samples:
                return "$"
            if cell in self.chargers:
                return "+"
            return self.terrain(cell)

        return "\n".join("".join(symbol((x, y)) for x in range(self.width))
                         for y in range(self.height))


# Every command but "map", which creates the World.
COMMANDS = {
    "row": (World.set_row, [COORDINATE, ground]),
    "charger": (World.add_charger, [COORDINATE, COORDINATE]),
    "sample": (World.add_sample, [COORDINATE, COORDINATE, number(1, 99)]),
    "rover": (World.add_rover, [rover_name, COORDINATE, COORDINATE, number(1, 999)]),
    "goal": (World.add_goal, [rover_name, COORDINATE, COORDINATE]),
    "path": (World.path, [COORDINATE] * 4),
    "tour": (World.tour, [rover_name]),
    "run": (World.run, [number(1, 50)]),
    "status": (World.status, []),
    "draw": (World.draw, []),
}
MAP_PARSERS = [number(2, 20), number(2, 12)]


def parse_arguments(words, parsers):
    if len(words) != len(parsers):
        raise CommandError("usage")
    values = []
    for parse, word in zip(parsers, words):
        value = parse(word)
        if value is None:
            raise CommandError(f"bad {word}")
        values.append(value)
    return values


def main():
    world = None
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        name, arguments = words[0], words[1:]
        try:
            if name == "map":
                width, height = parse_arguments(arguments, MAP_PARSERS)
                world = World(width, height)
                print(f"map {width} {height}")
                continue
            if name not in COMMANDS:
                raise CommandError("usage")
            handler, parsers = COMMANDS[name]
            values = parse_arguments(arguments, parsers)
            if world is None:
                raise CommandError("no map")
            print(handler(world, *values))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
