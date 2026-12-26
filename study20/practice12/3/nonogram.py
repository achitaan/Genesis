#!/usr/bin/env python3
"""Nonogram (picross) solver.

    puzzle NAME             start a puzzle definition
    rows 3 / 1 1 / 0        one clue list per row, separated by '/'
    cols 2 / 1 / 3          likewise for columns
    fill NAME ROW COL       fix a cell as filled (1-based)
    blank NAME ROW COL      fix a cell as empty
    clear NAME              forget all fixed cells
    line CELLS : CLUES      deduce one line; cells are '#', '.' or '?'
    solve NAME              solve and print, reporting uniqueness
    hint NAME               show one cell that logic forces
    verify NAME GRID...     check rows written with '#' and '.'
    show NAME | list

A '/' may be omitted by repeating 'rows' or 'cols' lines, which append.
"""

from __future__ import annotations

import enum
import sys
from collections import deque
from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cache
from itertools import groupby


class PuzzleError(Exception):
    """Invalid puzzle data or command."""


class Contradiction(Exception):
    """The current cells cannot satisfy the clues."""


class Cell(enum.Enum):
    UNKNOWN = "?"
    FILLED = "#"
    EMPTY = "."


Clue = tuple[int, ...]
Line = tuple[Cell, ...]
Grid = list[list[Cell]]


@cache
def solve_line(cells: Line, clue: Clue) -> Line:
    """Return every cell value that is common to all placements of the clue."""
    size = len(cells)

    @cache
    def feasible(start: int, block: int) -> bool:
        if start >= size:
            return block == len(clue)
        if cells[start] is not Cell.FILLED and feasible(start + 1, block):
            return True
        return place_end(start, block) is not None

    def place_end(start: int, block: int) -> int | None:
        """Where the search resumes if the block is placed at start."""
        if block == len(clue):
            return None
        end = start + clue[block]
        if end > size or Cell.EMPTY in cells[start:end]:
            return None
        if end < size and cells[end] is Cell.FILLED:
            return None
        following = min(end + 1, size)
        return following if feasible(following, block + 1) else None

    if not feasible(0, 0):
        raise Contradiction
    can_fill = [False] * size
    can_blank = [False] * size
    pending = [(0, 0)]
    visited = set()
    while pending:
        start, block = pending.pop()
        if (start, block) in visited or start >= size:
            continue
        visited.add((start, block))
        if cells[start] is not Cell.FILLED and feasible(start + 1, block):
            can_blank[start] = True
            pending.append((start + 1, block))
        following = place_end(start, block)
        if following is not None:
            end = start + clue[block]
            can_fill[start:end] = [True] * clue[block]
            if end < size:
                can_blank[end] = True
            pending.append((following, block + 1))

    def merge(filled: bool, blank: bool) -> Cell:
        if filled and blank:
            return Cell.UNKNOWN
        return Cell.FILLED if filled else Cell.EMPTY

    return tuple(map(merge, can_fill, can_blank))


def clue_of(cells: Sequence[Cell]) -> Clue:
    return tuple(len(list(run)) for value, run in groupby(cells)
                 if value is Cell.FILLED)


@dataclass
class SearchStats:
    lines: int = 0
    guesses: int = 0


@dataclass
class Puzzle:
    name: str
    rows: list[Clue] = field(default_factory=list)
    cols: list[Clue] = field(default_factory=list)
    fixed: dict[tuple[int, int], Cell] = field(default_factory=dict)

    @property
    def height(self) -> int:
        return len(self.rows)

    @property
    def width(self) -> int:
        return len(self.cols)

    def validate(self) -> None:
        if not self.rows or not self.cols:
            raise PuzzleError(f"{self.name} needs both rows and cols")
        if self.width > 40 or self.height > 40:
            raise PuzzleError("puzzles are limited to 40x40")
        for label, clues, size in (("row", self.rows, self.width),
                                   ("column", self.cols, self.height)):
            for number, clue in enumerate(clues, start=1):
                if sum(clue) + max(len(clue) - 1, 0) > size:
                    raise PuzzleError(f"{label} {number} clue does not fit in {size}")
        if sum(map(sum, self.rows)) != sum(map(sum, self.cols)):
            raise PuzzleError("row and column totals differ")

    def empty_grid(self) -> Grid:
        self.validate()
        grid = [[Cell.UNKNOWN] * self.width for _ in range(self.height)]
        for (row, col), value in self.fixed.items():
            grid[row][col] = value
        return grid

    def propagate(self, grid: Grid, stats: SearchStats) -> None:
        """Apply the line solver until nothing changes. Mutates grid."""
        queue = deque([(True, i) for i in range(self.height)]
                      + [(False, j) for j in range(self.width)])
        queued = set(queue)
        while queue:
            is_row, index = item = queue.popleft()
            queued.discard(item)
            before = (tuple(grid[index]) if is_row
                      else tuple(row[index] for row in grid))
            after = solve_line(before, (self.rows if is_row else self.cols)[index])
            stats.lines += 1
            for other, (old, new) in enumerate(zip(before, after)):
                if old is new:
                    continue
                row, col = (index, other) if is_row else (other, index)
                grid[row][col] = new
                crossing = (not is_row, other)
                if crossing not in queued:
                    queued.add(crossing)
                    queue.append(crossing)

    def solutions(self, grid: Grid, stats: SearchStats, limit: int) -> list[Grid]:
        """Depth-first search returning up to `limit` solutions."""
        try:
            self.propagate(grid, stats)
        except Contradiction:
            return []
        unknown = [(r, c) for r, row in enumerate(grid)
                   for c, value in enumerate(row) if value is Cell.UNKNOWN]
        if not unknown:
            return [grid]
        row, col = max(unknown, key=lambda rc: self.constraint(grid, *rc))
        found: list[Grid] = []
        for guess in (Cell.FILLED, Cell.EMPTY):
            stats.guesses += 1
            branch = [list(line) for line in grid]
            branch[row][col] = guess
            found += self.solutions(branch, stats, limit - len(found))
            if len(found) >= limit:
                break
        return found

    @staticmethod
    def constraint(grid: Grid, row: int, col: int) -> int:
        """Number of known cells sharing a line with the given cell."""
        line = grid[row] + [other[col] for other in grid]
        return sum(value is not Cell.UNKNOWN for value in line)


def render(grid: Grid) -> str:
    return "\n".join("  " + " ".join(c.value for c in row) for row in grid)


def parse_clues(text: str) -> list[Clue]:
    clues = []
    for part in text.split("/"):
        words = part.split()
        if not words or not all(w.isdecimal() for w in words):
            raise PuzzleError(f"bad clue {part.strip()!r}")
        numbers = tuple(map(int, words))
        if numbers == (0,):
            numbers = ()
        elif 0 in numbers:
            raise PuzzleError("0 must appear alone")
        clues.append(numbers)
    return clues


def parse_cells(text: str) -> Line:
    try:
        return tuple(Cell(ch) for ch in text)
    except ValueError:
        raise PuzzleError(f"cells must be '#', '.' or '?': {text!r}") from None


class Workbench:
    def __init__(self) -> None:
        self.puzzles: dict[str, Puzzle] = {}
        self.current: Puzzle | None = None

    def get(self, name: str) -> Puzzle:
        if name not in self.puzzles:
            raise PuzzleError(f"unknown puzzle {name}")
        return self.puzzles[name]

    def run(self, line: str) -> None:
        command, _, rest = line.partition(" ")
        args = rest.split()
        match command, args:
            case "puzzle", [name]:
                if name in self.puzzles:
                    raise PuzzleError(f"{name} already defined")
                self.current = self.puzzles[name] = Puzzle(name)
            case ("rows" | "cols"), [_, *_]:
                if self.current is None:
                    raise PuzzleError("no puzzle started")
                getattr(self.current, command).extend(parse_clues(rest))
            case ("fill" | "blank"), [name, row, col]:
                value = Cell.FILLED if command == "fill" else Cell.EMPTY
                self.fix(self.get(name), row, col, value)
            case "clear", [name]:
                self.get(name).fixed.clear()
                print(f"{name}: cleared")
            case "line", [cells, ":", *clue]:
                self.deduce(parse_cells(cells), parse_clues(" ".join(clue))[0])
            case "solve", [name]:
                self.solve(self.get(name))
            case "hint", [name]:
                self.hint(self.get(name))
            case "verify", [name, *grid]:
                self.verify(self.get(name), [parse_cells(row) for row in grid])
            case "show", [name]:
                puzzle = self.get(name)
                print(f"{name} ({puzzle.width}x{puzzle.height})")
                print(render(puzzle.empty_grid()))
            case "list", []:
                for puzzle in self.puzzles.values():
                    print(f"{puzzle.name}: {puzzle.width}x{puzzle.height}, "
                          f"{len(puzzle.fixed)} fixed")
            case _:
                raise PuzzleError(f"bad command: {line}")

    def fix(self, puzzle: Puzzle, row: str, col: str, value: Cell) -> None:
        if not (row.isdecimal() and col.isdecimal()
                and 1 <= int(row) <= puzzle.height
                and 1 <= int(col) <= puzzle.width):
            raise PuzzleError(f"cell {row},{col} is outside {puzzle.name}")
        puzzle.fixed[int(row) - 1, int(col) - 1] = value
        print(f"{puzzle.name}: cell {row},{col} set to {value.value}")

    def deduce(self, cells: Line, clue: Clue) -> None:
        result = solve_line(cells, clue)
        text = "".join(c.value for c in result)
        print(f"line {''.join(c.value for c in cells)} -> {text}")

    def solve(self, puzzle: Puzzle) -> None:
        stats = SearchStats()
        found = puzzle.solutions(puzzle.empty_grid(), stats, limit=2)
        if not found:
            print(f"{puzzle.name}: no solution")
            return
        kind = "unique solution" if len(found) == 1 else "multiple solutions"
        print(f"{puzzle.name}: {kind} "
              f"({stats.lines} line passes, {stats.guesses} guesses)")
        for number, grid in enumerate(found, start=1):
            if len(found) > 1:
                print(f" solution {number}")
            print(render(grid))

    def hint(self, puzzle: Puzzle) -> None:
        grid = puzzle.empty_grid()
        puzzle.propagate(grid, SearchStats())
        for r, row in enumerate(grid):
            for c, value in enumerate(row):
                if value is not Cell.UNKNOWN and (r, c) not in puzzle.fixed:
                    print(f"{puzzle.name}: row {r + 1} col {c + 1} is {value.value}")
                    return
        print(f"{puzzle.name}: logic alone gives no new cell")

    def verify(self, puzzle: Puzzle, grid: list[Line]) -> None:
        puzzle.validate()
        if len(grid) != puzzle.height or any(len(r) != puzzle.width for r in grid):
            raise PuzzleError(f"grid must be {puzzle.width}x{puzzle.height}")
        wrong = [f"row {i}" for i, (row, clue)
                 in enumerate(zip(grid, puzzle.rows), 1) if clue_of(row) != clue]
        wrong += [f"col {j}" for j, (col, clue)
                  in enumerate(zip(zip(*grid), puzzle.cols), 1) if clue_of(col) != clue]
        verdict = f"wrong: {', '.join(wrong)}" if wrong else "correct"
        print(f"{puzzle.name}: {verdict}")


def main() -> None:
    bench = Workbench()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.strip()
        # '#' is a cell symbol, so only a leading '#' followed by space comments.
        if not line or line == "#" or line.startswith("# "):
            continue
        try:
            bench.run(line)
        except PuzzleError as error:
            print(f"line {number}: {error}")
        except Contradiction:
            print(f"line {number}: contradiction, no placement fits")


if __name__ == "__main__":
    main()
