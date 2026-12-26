"""Simulate robots that push crates around a warehouse, tick by tick.

Input:
    a map block between 'map' and 'end': # wall, . floor, G goal, C crate
    robot NAME ROW COL HEADING PROGRAM
Program letters: F forward, L turn left, R turn right, W wait,
and N(...) repeats a group N times, e.g. 3(FFR).
All robots act once per tick. Robots that want the same cell, or that would
swap places, are all blocked for that tick.
"""

from __future__ import annotations

import sys
from collections import Counter
from dataclasses import dataclass, field
from enum import IntEnum
from typing import NamedTuple

MAX_PROGRAM = 500


class Heading(IntEnum):
    N = 0
    E = 1
    S = 2
    W = 3

    def turned(self, quarter_turns: int) -> Heading:
        return Heading((self + quarter_turns) % 4)


class Cell(NamedTuple):
    row: int
    col: int

    def step(self, heading: Heading) -> Cell:
        dr, dc = ((-1, 0), (0, 1), (1, 0), (0, -1))[heading]
        return Cell(self.row + dr, self.col + dc)

    def __str__(self) -> str:
        return f"({self.row},{self.col})"


class ProgramError(ValueError):
    pass


def expand(source: str) -> str:
    """Expand nested repeat groups with an explicit stack."""
    stack: list[tuple[int, list[str]]] = [(1, [])]
    digits = ""
    for position, char in enumerate(source.upper()):
        if char.isdigit():
            digits += char
        elif char == "(":
            if not digits:
                raise ProgramError(f"group at {position} has no repeat count")
            stack.append((int(digits), []))
            digits = ""
        elif digits:
            raise ProgramError(f"count {digits} is not followed by '('")
        elif char == ")":
            if len(stack) == 1:
                raise ProgramError("unmatched ')'")
            times, body = stack.pop()
            if times * len(body) > MAX_PROGRAM:
                raise ProgramError("program is too long")
            stack[-1][1].extend(body * times)
        elif char in "FLRW":
            stack[-1][1].append(char)
        else:
            raise ProgramError(f"unknown instruction '{char}'")
    if digits or len(stack) != 1:
        raise ProgramError("program ends inside a group")
    result = "".join(stack[0][1])
    if len(result) > MAX_PROGRAM:
        raise ProgramError("program is too long")
    return result


@dataclass
class Robot:
    name: str
    cell: Cell
    heading: Heading
    program: str
    pc: int = 0
    stats: Counter = field(default_factory=Counter)

    @property
    def done(self) -> bool:
        return self.pc >= len(self.program)


@dataclass
class Intent:
    robot: Robot
    target: Cell
    crate_to: Cell | None = None


@dataclass
class Warehouse:
    walls: set[Cell]
    goals: set[Cell]
    crates: set[Cell]
    height: int
    width: int
    robots: list[Robot] = field(default_factory=list)
    log: list[str] = field(default_factory=list)

    @classmethod
    def parse(cls, rows: list[str]) -> Warehouse:
        if not rows:
            raise ValueError("the map is empty")
        width = max(map(len, rows))
        walls, goals, crates = set(), set(), set()
        for r, row in enumerate(rows):
            for c, char in enumerate(row.ljust(width, "#")):
                cell = Cell(r, c)
                match char:
                    case "#":
                        walls.add(cell)
                    case "G":
                        goals.add(cell)
                    case "C":
                        crates.add(cell)
                    case "*":
                        goals.add(cell)
                        crates.add(cell)
                    case ".":
                        pass
                    case _:
                        raise ValueError(f"unknown map symbol '{char}' in row {r}")
        return cls(walls, goals, crates, len(rows), width)

    def inside(self, cell: Cell) -> bool:
        return 0 <= cell.row < self.height and 0 <= cell.col < self.width

    def solid(self, cell: Cell) -> bool:
        return not self.inside(cell) or cell in self.walls

    def occupant(self, cell: Cell) -> Robot | None:
        return next((r for r in self.robots if r.cell == cell), None)

    def add_robot(self, name: str, row: str, col: str, heading: str, program: str) -> None:
        if any(r.name == name for r in self.robots):
            raise ValueError(f"duplicate robot name {name}")
        try:
            cell = Cell(int(row), int(col))
            facing = Heading[heading.upper()]
        except (ValueError, KeyError):
            raise ValueError(f"bad position or heading for {name}") from None
        if self.solid(cell) or cell in self.crates or self.occupant(cell):
            raise ValueError(f"{name} cannot start at {cell}")
        self.robots.append(Robot(name, cell, facing, expand(program)))

    def plan(self, robot: Robot) -> Intent | None:
        """Turn the next instruction into a movement wish, if it moves."""
        action = robot.program[robot.pc]
        match action:
            case "L" | "R":
                robot.heading = robot.heading.turned(-1 if action == "L" else 1)
                robot.stats["turns"] += 1
            case "W":
                robot.stats["waits"] += 1
            case "F":
                target = robot.cell.step(robot.heading)
                if self.solid(target):
                    robot.stats["bumps"] += 1
                elif target not in self.crates:
                    return Intent(robot, target)
                else:
                    beyond = target.step(robot.heading)
                    if self.solid(beyond) or beyond in self.crates or self.occupant(beyond):
                        robot.stats["bumps"] += 1
                    else:
                        return Intent(robot, target, beyond)
        robot.pc += 1
        return None

    def resolve(self, intents: list[Intent]) -> list[Intent]:
        """Drop conflicting wishes until the remaining ones are consistent."""
        claims = Counter()
        for intent in intents:
            claims[intent.target] += 1
            if intent.crate_to:
                claims[intent.crate_to] += 1
        allowed = [
            i for i in intents
            if claims[i.target] == 1 and (not i.crate_to or claims[i.crate_to] == 1)
        ]
        while True:
            moving = {i.robot.cell: i for i in allowed}

            def blocked(intent: Intent) -> bool:
                other = self.occupant(intent.target)
                if other is None:
                    return False
                leaving = moving.get(other.cell)
                return leaving is None or leaving.target == intent.robot.cell

            still = [i for i in allowed if not blocked(i)]
            if len(still) == len(allowed):
                return allowed
            allowed = still

    def tick(self, number: int) -> None:
        intents: list[Intent] = []
        for robot in self.robots:
            if not robot.done and (intent := self.plan(robot)):
                intents.append(intent)
        moves = self.resolve(intents)
        winners = {m.robot.name for m in moves}
        for intent in intents:
            intent.robot.pc += 1
            if intent.robot.name not in winners:
                intent.robot.stats["yields"] += 1
                self.log.append(f"t{number}: {intent.robot.name} yields at {intent.robot.cell}")
        for move in moves:
            if move.crate_to:
                self.crates.remove(move.target)
                self.crates.add(move.crate_to)
                move.robot.stats["pushes"] += 1
                if move.crate_to in self.goals:
                    self.log.append(f"t{number}: {move.robot.name} delivers to {move.crate_to}")
        for move in moves:
            move.robot.cell = move.target
            move.robot.stats["moves"] += 1

    def run(self) -> int:
        ticks = 0
        while not all(r.done for r in self.robots):
            ticks += 1
            self.tick(ticks)
        return ticks

    def picture(self) -> str:
        arrows = "^>v<"
        here = {r.cell: arrows[r.heading] for r in self.robots}

        def symbol(cell: Cell) -> str:
            if cell in self.walls:
                return "#"
            if cell in here:
                return here[cell]
            if cell in self.crates:
                return "*" if cell in self.goals else "C"
            return "G" if cell in self.goals else "."

        return "\n".join(
            "".join(symbol(Cell(r, c)) for c in range(self.width))
            for r in range(self.height)
        )


def load(lines: list[str]) -> tuple[Warehouse, list[str]]:
    complaints: list[str] = []
    stream = iter(enumerate(lines, 1))
    warehouse: Warehouse | None = None
    for number, line in stream:
        words = line.split()
        if not words or words[0].startswith("//"):
            continue
        try:
            if words == ["map"]:
                rows = []
                for _, row in stream:
                    if row.strip() == "end":
                        break
                    rows.append(row.strip())
                if warehouse:
                    raise ValueError("a second map is ignored")
                warehouse = Warehouse.parse(rows)
            elif words[0] == "robot":
                if warehouse is None:
                    raise ValueError("robot given before the map")
                if len(words) != 6:
                    raise ValueError("robot needs NAME ROW COL HEADING PROGRAM")
                warehouse.add_robot(*words[1:])
            else:
                raise ValueError(f"unknown directive '{words[0]}'")
        except ValueError as error:
            complaints.append(f"line {number}: {error}")
    if warehouse is None:
        raise SystemExit("no usable map in the input")
    return warehouse, complaints


def main() -> None:
    warehouse, complaints = load(sys.stdin.read().splitlines())
    for complaint in complaints:
        print(complaint)
    print("start")
    print(warehouse.picture())
    ticks = warehouse.run()
    for entry in warehouse.log:
        print(entry)
    print(f"finished after {ticks} ticks")
    print(warehouse.picture())
    for robot in warehouse.robots:
        summary = ", ".join(f"{k}={v}" for k, v in sorted(robot.stats.items()))
        print(f"{robot.name} at {robot.cell} facing {robot.heading.name}: {summary or 'idle'}")
    covered = len(warehouse.goals & warehouse.crates)
    print(f"goals filled: {covered}/{len(warehouse.goals)}")


if __name__ == "__main__":
    main()
