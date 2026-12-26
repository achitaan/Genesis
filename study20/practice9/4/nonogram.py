"""Nonogram (picross) workbench.

Input is a series of blocks:

    puzzle NAME WIDTH HEIGHT
    rows: 3 / 1 1 / ...
    cols: ...
    end

followed by commands such as ``solve NAME``, ``line 10 3 2 ??#???????``,
``check NAME`` (with a picture) and ``stats``.
"""

from __future__ import annotations

import sys
from collections import deque
from dataclasses import dataclass, field
from enum import IntEnum
from functools import lru_cache
from typing import Iterator


class Cell(IntEnum):
    UNKNOWN = 0
    FILLED = 1
    EMPTY = 2

    @property
    def glyph(self) -> str:
        return "?#."[self.value]

    @classmethod
    def from_glyph(cls, ch: str) -> Cell:
        index = "?#.".find(ch)
        if index < 0:
            raise PuzzleError(f"unknown cell character {ch!r}")
        return cls(index)


class PuzzleError(Exception):
    """Any problem with the input that should be reported, not crash."""


class Contradiction(Exception):
    """A line admits no placement of its blocks."""


Clue = tuple[int, ...]
Line = tuple[Cell, ...]


@lru_cache(maxsize=None)
def solve_line(clue: Clue, line: Line) -> Line:
    """Return the line with every forced cell filled in.

    A forward table records which (position, block) states can be reached,
    then a backward sweep keeps only those which also reach the end.
    """
    size = len(line)

    def fits(start: int, length: int) -> bool:
        end = start + length
        if end > size:
            return False
        if any(c is Cell.EMPTY for c in line[start:end]):
            return False
        return end == size or line[end] is not Cell.FILLED

    @lru_cache(maxsize=None)
    def feasible(pos: int, block: int) -> bool:
        if pos >= size:
            return block == len(clue)
        if line[pos] is not Cell.FILLED and feasible(pos + 1, block):
            return True
        if block < len(clue) and fits(pos, clue[block]):
            return feasible(pos + clue[block] + 1, block + 1)
        return False

    if not feasible(0, 0):
        raise Contradiction

    can_fill = [False] * size
    can_blank = [False] * size
    pending = [(0, 0)]
    seen = {(0, 0)}
    while pending:
        pos, block = pending.pop()
        if pos >= size:
            continue
        moves: list[tuple[int, int]] = []
        if line[pos] is not Cell.FILLED and feasible(pos + 1, block):
            can_blank[pos] = True
            moves.append((pos + 1, block))
        if block < len(clue) and fits(pos, clue[block]):
            after = pos + clue[block]
            if feasible(after + 1, block + 1):
                for i in range(pos, after):
                    can_fill[i] = True
                if after < size:
                    can_blank[after] = True
                moves.append((after + 1, block + 1))
        for state in moves:
            if state not in seen:
                seen.add(state)
                pending.append(state)

    result = []
    for filled, blank in zip(can_fill, can_blank):
        if filled and blank:
            result.append(Cell.UNKNOWN)
        else:
            result.append(Cell.FILLED if filled else Cell.EMPTY)
    return tuple(result)


def runs(line: Line) -> Clue:
    """The clue that a finished line actually satisfies."""
    lengths: list[int] = []
    current = 0
    for cell in (*line, Cell.EMPTY):
        if cell is Cell.FILLED:
            current += 1
        elif current:
            lengths.append(current)
            current = 0
    return tuple(lengths)


@dataclass
class SearchStats:
    line_calls: int = 0
    guesses: int = 0
    deepest: int = 0


@dataclass(frozen=True)
class Puzzle:
    name: str
    rows: tuple[Clue, ...]
    cols: tuple[Clue, ...]

    @property
    def width(self) -> int:
        return len(self.cols)

    @property
    def height(self) -> int:
        return len(self.rows)

    def blank(self) -> list[list[Cell]]:
        return [[Cell.UNKNOWN] * self.width for _ in range(self.height)]

    def totals(self) -> tuple[int, int]:
        return sum(map(sum, self.rows)), sum(map(sum, self.cols))


@dataclass
class Solver:
    puzzle: Puzzle
    limit: int = 2
    stats: SearchStats = field(default_factory=SearchStats)

    def propagate(self, grid: list[list[Cell]]) -> None:
        h, w = self.puzzle.height, self.puzzle.width
        queue = deque([("r", r) for r in range(h)] + [("c", c) for c in range(w)])
        queued = set(queue)
        while queue:
            kind, index = key = queue.popleft()
            queued.discard(key)
            if kind == "r":
                old = tuple(grid[index])
                clue = self.puzzle.rows[index]
            else:
                old = tuple(row[index] for row in grid)
                clue = self.puzzle.cols[index]
            self.stats.line_calls += 1
            new = solve_line(clue, old)
            for i, (before, after) in enumerate(zip(old, new)):
                if before == after:
                    continue
                r, c = (index, i) if kind == "r" else (i, index)
                grid[r][c] = after
                other = ("c", i) if kind == "r" else ("r", i)
                if other not in queued:
                    queued.add(other)
                    queue.append(other)

    def solutions(self, grid: list[list[Cell]], depth: int = 0) -> Iterator[list[list[Cell]]]:
        try:
            self.propagate(grid)
        except Contradiction:
            return
        self.stats.deepest = max(self.stats.deepest, depth)
        unknown = [
            (r, c)
            for r, row in enumerate(grid)
            for c, cell in enumerate(row)
            if cell is Cell.UNKNOWN
        ]
        if not unknown:
            yield grid
            return

        def openness(pos: tuple[int, int]) -> int:
            r, c = pos
            return grid[r].count(Cell.UNKNOWN) + sum(row[c] is Cell.UNKNOWN for row in grid)

        r, c = min(unknown, key=openness)
        for choice in (Cell.FILLED, Cell.EMPTY):
            self.stats.guesses += 1
            child = [row[:] for row in grid]
            child[r][c] = choice
            yield from self.solutions(child, depth + 1)

    def run(self) -> list[list[list[Cell]]]:
        found = []
        for solution in self.solutions(self.puzzle.blank()):
            found.append(solution)
            if len(found) >= self.limit:
                break
        return found


def render(grid: list[list[Cell]]) -> list[str]:
    return ["  " + "".join(cell.glyph for cell in row) for row in grid]


def parse_clues(text: str, limit: int) -> tuple[Clue, ...]:
    clues = []
    for part in text.split("/"):
        try:
            numbers = [int(tok) for tok in part.split()]
        except ValueError:
            raise PuzzleError(f"bad clue {part.strip()!r}") from None
        if numbers == [0]:
            numbers = []
        if any(n <= 0 for n in numbers):
            raise PuzzleError(f"clue numbers must be positive: {part.strip()!r}")
        if sum(numbers) + max(len(numbers) - 1, 0) > limit:
            raise PuzzleError(f"clue {part.strip()!r} does not fit in {limit} cells")
        clues.append(tuple(numbers))
    return tuple(clues)


class Workbench:
    def __init__(self, lines: list[str]) -> None:
        self.lines = deque(enumerate(lines, 1))
        self.puzzles: dict[str, Puzzle] = {}
        self.solved = 0
        self.errors = 0
        self.total_guesses = 0

    def next_line(self) -> tuple[int, str] | None:
        while self.lines:
            number, raw = self.lines.popleft()
            text = raw.strip()
            if text and not text.startswith("%"):
                return number, text
        return None

    def block_until_end(self) -> list[str]:
        body = []
        while (item := self.next_line()) is not None:
            if item[1] == "end":
                return body
            body.append(item[1])
        raise PuzzleError("missing 'end'")

    def lookup(self, name: str) -> Puzzle:
        try:
            return self.puzzles[name]
        except KeyError:
            raise PuzzleError(f"no puzzle called {name!r}") from None

    def cmd_puzzle(self, args: list[str]) -> None:
        body = self.block_until_end()
        if len(args) != 3 or not (args[1].isdigit() and args[2].isdigit()):
            raise PuzzleError("usage: puzzle NAME WIDTH HEIGHT")
        name, width, height = args[0], int(args[1]), int(args[2])
        if not (1 <= width <= 30 and 1 <= height <= 30):
            raise PuzzleError(f"size {width}x{height} is out of range")
        sections: dict[str, str] = {}
        for line in body:
            key, sep, value = line.partition(":")
            if not sep or key not in ("rows", "cols"):
                raise PuzzleError(f"unexpected line in puzzle: {line!r}")
            sections[key] = value
        if len(sections) != 2:
            raise PuzzleError("puzzle needs both rows and cols")
        rows = parse_clues(sections["rows"], width)
        cols = parse_clues(sections["cols"], height)
        if (len(rows), len(cols)) != (height, width):
            raise PuzzleError(
                f"expected {height} row and {width} column clues, got {len(rows)} and {len(cols)}"
            )
        self.puzzles[name] = Puzzle(name, rows, cols)
        print(f"loaded {name}: {width}x{height}")

    def cmd_solve(self, args: list[str]) -> None:
        if len(args) != 1:
            raise PuzzleError("usage: solve NAME")
        puzzle = self.lookup(args[0])
        by_rows, by_cols = puzzle.totals()
        if by_rows != by_cols:
            print(f"{puzzle.name}: unsolvable (rows fill {by_rows}, columns fill {by_cols})")
            return
        solver = Solver(puzzle)
        found = solver.run()
        st = solver.stats
        self.total_guesses += st.guesses
        if not found:
            print(f"{puzzle.name}: no solution after {st.guesses} guesses")
            return
        self.solved += 1
        verdict = "unique solution" if len(found) == 1 else "several solutions"
        print(f"{puzzle.name}: {verdict} (guesses {st.guesses}, depth {st.deepest})")
        for i, grid in enumerate(found, 1):
            if len(found) > 1:
                print(f" variant {i}:")
            print("\n".join(render(grid)))

    def cmd_line(self, args: list[str]) -> None:
        if len(args) < 2:
            raise PuzzleError("usage: line CLUE... PATTERN")
        *numbers, pattern = args
        line = tuple(Cell.from_glyph(ch) for ch in pattern)
        (clue,) = parse_clues(" ".join(numbers), len(line))
        try:
            result = solve_line(clue, line)
        except Contradiction:
            print(f"line {list(clue)} {pattern}: impossible")
            return
        gained = sum(a != b for a, b in zip(line, result))
        text = "".join(c.glyph for c in result)
        print(f"line {list(clue)} {pattern} -> {text} (+{gained})")

    def cmd_check(self, args: list[str]) -> None:
        picture = self.block_until_end()
        if len(args) != 1:
            raise PuzzleError("usage: check NAME")
        puzzle = self.lookup(args[0])
        if len(picture) != puzzle.height or any(len(p) != puzzle.width for p in picture):
            raise PuzzleError(f"picture for {puzzle.name} has the wrong shape")
        grid = [tuple(Cell.from_glyph(ch) for ch in row) for row in picture]
        wrong = [f"row {i}" for i, (row, clue) in enumerate(zip(grid, puzzle.rows), 1)
                 if runs(row) != clue]
        wrong += [f"column {i}" for i, (col, clue) in enumerate(zip(zip(*grid), puzzle.cols), 1)
                  if runs(col) != clue]
        if wrong:
            print(f"check {puzzle.name}: mismatch in {', '.join(wrong)}")
        else:
            print(f"check {puzzle.name}: correct")

    def cmd_make(self, args: list[str]) -> None:
        """Derive the clues of a drawing and store it as a new puzzle."""
        picture = self.block_until_end()
        if len(args) != 1:
            raise PuzzleError("usage: make NAME")
        if not picture or len({len(p) for p in picture}) != 1:
            raise PuzzleError("drawing rows must have equal length")
        grid = [tuple(Cell.from_glyph(ch) for ch in row) for row in picture]
        rows = tuple(runs(row) for row in grid)
        cols = tuple(runs(col) for col in zip(*grid))
        self.puzzles[args[0]] = Puzzle(args[0], rows, cols)
        for label, clues in (("rows", rows), ("cols", cols)):
            body = " / ".join(" ".join(map(str, c)) or "0" for c in clues)
            print(f"{args[0]} {label}: {body}")

    def cmd_stats(self, args: list[str]) -> None:
        print(f"puzzles {len(self.puzzles)}, solved {self.solved}, "
              f"guesses {self.total_guesses}, errors {self.errors}")
        for name in sorted(self.puzzles):
            p = self.puzzles[name]
            density = p.totals()[0] / (p.width * p.height)
            print(f"  {name:<8} {p.width:>2}x{p.height:<2} density {density:6.1%}")

    def run(self) -> None:
        while (item := self.next_line()) is not None:
            number, text = item
            word, *args = text.split()
            handler = getattr(self, f"cmd_{word}", None)
            try:
                if handler is None:
                    raise PuzzleError(f"unknown command {word!r}")
                handler(args)
            except PuzzleError as exc:
                self.errors += 1
                print(f"error (line {number}): {exc}")


if __name__ == "__main__":
    Workbench(sys.stdin.read().splitlines()).run()
