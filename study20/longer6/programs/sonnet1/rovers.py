"""Rovers on a grid: reads commands on stdin, writes results to stdout."""

import heapq
import itertools
import re
import sys
from dataclasses import dataclass, field

COSTS = {".": 1, ":": 2, "^": 4}
ROCK = "#"
# Route letters and their (dx, dy); Y grows downwards.
MOVES = {"E": (1, 0), "N": (0, -1), "S": (0, 1), "W": (-1, 0)}
MAX_ROVERS = 6
MAX_GOALS = 6
CHARGE_PER_TICK = 5
WAIT_LIMIT = 3


class CommandError(Exception):
    pass


@dataclass
class Route:
    cost: int
    letters: str
    cells: list  # the cells entered, in order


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
        gained = min(CHARGE_PER_TICK, self.capacity - self.battery)
        if gained > 0:
            self.battery += gained
            self.reported_stuck = False


def show(cell):
    return f"{cell[0]},{cell[1]}"


# ---------------------------------------------------------------- Argument forms
# Each parser returns the value of a word, or None if the word is malformed.

def number(low, high):
    def parse(word):
        if re.fullmatch(r"0|[1-9][0-9]*", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def rover_name(word):
    return word if re.fullmatch(r"[a-z]{1,8}", word) else None


def ground_text(word):
    return word if all(c in COSTS or c == ROCK for c in word) else None


COORD = number(0, 99)

COMMANDS = {
    "map": [number(2, 20), number(2, 12)],
    "row": [COORD, ground_text],
    "charger": [COORD, COORD],
    "sample": [COORD, COORD, number(1, 99)],
    "rover": [rover_name, COORD, COORD, number(1, 999)],
    "goal": [rover_name, COORD, COORD],
    "path": [COORD, COORD, COORD, COORD],
    "tour": [rover_name],
    "run": [number(1, 50)],
    "status": [],
    "draw": [],
}


# ---------------------------------------------------------------- World

class World:
    def __init__(self, width, height):
        self.width = width
        self.height = height
        self.ground = [["."] * width for _ in range(height)]
        self.chargers = set()
        self.samples = {}
        self.rovers = {}
        self.time = 0

    def contains(self, cell):
        x, y = cell
        return 0 <= x < self.width and 0 <= y < self.height

    def terrain(self, cell):
        x, y = cell
        return self.ground[y][x]

    def rover_at(self, cell):
        return next((r for r in self.rovers.values() if r.cell == cell), None)

    def best_route(self, start, goal, blocked=frozenset()):
        """Cheapest, then shortest, then alphabetically first route, or None."""
        if self.terrain(goal) == ROCK:
            return None
        queue = [(0, 0, "", start, [])]
        done = set()
        while queue:
            cost, steps, letters, cell, cells = heapq.heappop(queue)
            if cell == goal:
                return Route(cost, letters, cells)
            if cell in done:
                continue
            done.add(cell)
            for letter, (dx, dy) in MOVES.items():
                target = (cell[0] + dx, cell[1] + dy)
                if (not self.contains(target) or target in done or target in blocked
                        or self.terrain(target) == ROCK):
                    continue
                heapq.heappush(queue, (cost + COSTS[self.terrain(target)], steps + 1,
                                       letters + letter, target, cells + [target]))
        return None

    # ------------------------------------------------------------ Simulation

    def tick(self, output):
        self.time += 1
        for name in sorted(self.rovers):
            self.turn(self.rovers[name], output)

    def check_arrival(self, rover, output):
        while rover.goals and rover.goals[0] == rover.cell:
            rover.goals.pop(0)
            output.append(f"{self.time} {rover.name} done {show(rover.cell)}")

    def turn(self, rover, output):
        self.check_arrival(rover, output)
        on_charger = rover.cell in self.chargers
        if not rover.goals:
            if on_charger:
                rover.charge()
            return

        goal = rover.goals[0]
        route = self.best_route(rover.cell, goal)
        if route is None:
            rover.goals.pop(0)
            output.append(f"{self.time} {rover.name} unreachable {show(goal)}")
            return

        if on_charger and rover.battery < min(route.cost, rover.capacity):
            rover.charge()
            return

        if self.rover_at(route.cells[0]):
            rover.waits += 1
            if rover.waits < WAIT_LIMIT:
                return
            others = {r.cell for r in self.rovers.values() if r is not rover}
            route = self.best_route(rover.cell, goal, others)
            if route is None:
                return

        target = route.cells[0]
        step_cost = COSTS[self.terrain(target)]
        if rover.battery < step_cost:
            if not rover.reported_stuck:
                output.append(f"{self.time} {rover.name} stuck {show(rover.cell)}")
                rover.reported_stuck = True
            return

        rover.cell = target
        rover.battery -= step_cost
        rover.moves += 1
        rover.waits = 0
        rover.reported_stuck = False
        if target in self.samples:
            value = self.samples.pop(target)
            rover.value += value
            output.append(f"{self.time} {rover.name} sample {show(target)} {value}")
        self.check_arrival(rover, output)


# ---------------------------------------------------------------- Commands

class Game:
    def __init__(self):
        self.world = None

    def rover(self, name):
        if name not in self.world.rovers:
            raise CommandError(f"unknown {name}")
        return self.world.rovers[name]

    def on_map(self, *cells):
        if not all(self.world.contains(c) for c in cells):
            raise CommandError("off map")

    def not_rock(self, *cells):
        if any(self.world.terrain(c) == ROCK for c in cells):
            raise CommandError("rock")

    def cmd_map(self, width, height):
        self.world = World(width, height)
        return f"map {width} {height}"

    def cmd_row(self, y, text):
        world = self.world
        self.on_map((0, y))
        if len(text) != world.width:
            raise CommandError("wrong width")
        for x, char in enumerate(text):
            cell = (x, y)
            if char == ROCK and (world.rover_at(cell) or cell in world.chargers
                                 or cell in world.samples):
                raise CommandError("occupied")
        world.ground[y] = list(text)
        return f"row {y}"

    def cmd_charger(self, x, y):
        cell = (x, y)
        self.on_map(cell)
        self.not_rock(cell)
        if cell in self.world.chargers:
            raise CommandError("duplicate")
        self.world.chargers.add(cell)
        return f"charger {show(cell)}"

    def cmd_sample(self, x, y, value):
        cell = (x, y)
        self.on_map(cell)
        self.not_rock(cell)
        total = self.world.samples.get(cell, 0) + value
        self.world.samples[cell] = total
        return f"sample {show(cell)} {total}"

    def cmd_rover(self, name, x, y, capacity):
        cell = (x, y)
        self.on_map(cell)
        if name in self.world.rovers:
            raise CommandError(f"duplicate {name}")
        if len(self.world.rovers) >= MAX_ROVERS:
            raise CommandError("too many rovers")
        self.not_rock(cell)
        if self.world.rover_at(cell):
            raise CommandError("occupied")
        self.world.rovers[name] = Rover(name, cell, capacity, capacity)
        return f"rover {name} {show(cell)}"

    def cmd_goal(self, name, x, y):
        rover = self.rover(name)
        cell = (x, y)
        self.on_map(cell)
        self.not_rock(cell)
        if len(rover.goals) >= MAX_GOALS:
            raise CommandError("too many goals")
        rover.goals.append(cell)
        return f"goal {name} {len(rover.goals)}"

    def cmd_path(self, x1, y1, x2, y2):
        start, goal = (x1, y1), (x2, y2)
        self.on_map(start, goal)
        self.not_rock(start, goal)
        route = self.world.best_route(start, goal)
        if route is None:
            raise CommandError("unreachable")
        return f"cost {route.cost} steps {len(route.letters)} {route.letters or '-'}"

    def cmd_tour(self, name):
        rover = self.rover(name)
        if not rover.goals:
            raise CommandError("no goals")

        costs = {}
        for start in {rover.cell, *rover.goals}:
            for goal in rover.goals:
                route = self.world.best_route(start, goal)
                costs[start, goal] = None if route is None else route.cost
        if any(costs[rover.cell, goal] is None for goal in rover.goals):
            raise CommandError("unreachable")

        def total(order):
            stops = [rover.cell] + [rover.goals[i] for i in order]
            return sum(costs[a, b] for a, b in zip(stops, stops[1:]))

        # Permutations come in lexicographic order and min keeps the first.
        best = min(itertools.permutations(range(len(rover.goals))), key=total)
        cost = total(best)
        rover.goals = [rover.goals[i] for i in best]
        return f"tour {name} cost {cost} " + " ".join(map(show, rover.goals))

    def cmd_run(self, ticks):
        output = []
        for _ in range(ticks):
            self.world.tick(output)
        output.append(f"time {self.world.time}")
        return "\n".join(output)

    def cmd_status(self):
        lines = [
            f"{r.name} {show(r.cell)} battery {r.battery}/{r.capacity} "
            f"goals {len(r.goals)} value {r.value} moves {r.moves}"
            for _, r in sorted(self.world.rovers.items())
        ]
        return "\n".join(lines) or "none"

    def cmd_draw(self):
        world = self.world

        def symbol(cell):
            rover = world.rover_at(cell)
            if rover:
                return rover.name[0].upper()
            if cell in world.samples:
                return "$"
            if cell in world.chargers:
                return "+"
            return world.terrain(cell)

        return "\n".join(
            "".join(symbol((x, y)) for x in range(world.width))
            for y in range(world.height))

    def run(self, words):
        command, *args = words
        parsers = COMMANDS.get(command)
        if parsers is None or len(args) != len(parsers):
            raise CommandError("usage")
        values = []
        for parser, word in zip(parsers, args):
            value = parser(word)
            if value is None:
                raise CommandError(f"bad {word}")
            values.append(value)
        if self.world is None and command != "map":
            raise CommandError("no map")
        return getattr(self, "cmd_" + command)(*values)


def main():
    game = Game()
    for line in sys.stdin.read().split("\n"):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(game.run(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
