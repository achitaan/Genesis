#!/usr/bin/env python3
"""Solve Skyscraper puzzles by backtracking over row permutations.

Each puzzle on stdin is a block of lines separated by blank lines:

    size 4
    top    - - 2 -
    bottom - 3 - -
    left   - - - 1
    right  2 - - -
    given  0 0 3          (row, column, height; optional, repeatable)

A clue says how many buildings are visible looking into the grid from that
side; ``-`` means no clue.
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import islice, permutations
from typing import Iterator

SIDES = ("top", "bottom", "left", "right")
MIN_SIZE, MAX_SIZE = 2, 7
SOLUTION_LIMIT = 3

Row = tuple[int, ...]


class PuzzleError(ValueError):
    pass


@lru_cache(maxsize=None)
def visible(heights: Row) -> int:
    """Count the buildings seen from the start of the line."""
    count = tallest = 0
    for height in heights:
        if height > tallest:
            count, tallest = count + 1, height
    return count


@dataclass
class Puzzle:
    name: str
    size: int
    clues: dict[str, list[int | None]]
    givens: dict[tuple[int, int], int] = field(default_factory=dict)

    def line_ok(self, line: Row, start_side: str, end_side: str, index: int) -> bool:
        first = self.clues[start_side][index]
        last = self.clues[end_side][index]
        return ((first is None or visible(line) == first)
                and (last is None or visible(line[::-1]) == last))

    def row_candidates(self, row: int) -> list[Row]:
        fixed = {c: h for (r, c), h in self.givens.items() if r == row}
        return [
            perm for perm in permutations(range(1, self.size + 1))
            if all(perm[c] == h for c, h in fixed.items())
            and self.line_ok(perm, "left", "right", row)
        ]


@dataclass
class Stats:
    nodes: int = 0
    dead_ends: int = 0


def column_prefix_ok(puzzle: Puzzle, grid: list[Row], col: int) -> bool:
    """Can this partly filled column still satisfy its clues?"""
    prefix = tuple(row[col] for row in grid)
    if len(prefix) == puzzle.size:
        return puzzle.line_ok(prefix, "top", "bottom", col)
    top = puzzle.clues["top"][col]
    if top is None:
        return True
    seen = visible(prefix)
    if seen > top:
        return False
    # Every still-unused height above the current maximum may add at most one.
    remaining = puzzle.size - max(prefix)
    return seen + min(remaining, puzzle.size - len(prefix)) >= top


def search(puzzle: Puzzle, candidates: list[list[Row]], grid: list[Row],
           stats: Stats) -> Iterator[list[Row]]:
    if len(grid) == puzzle.size:
        yield list(grid)
        return
    progressed = False
    for row in candidates[len(grid)]:
        if any(row[c] == above[c] for above in grid for c in range(puzzle.size)):
            continue
        grid.append(row)
        if all(column_prefix_ok(puzzle, grid, c) for c in range(puzzle.size)):
            progressed = True
            stats.nodes += 1
            yield from search(puzzle, candidates, grid, stats)
        grid.pop()
    if not progressed:
        stats.dead_ends += 1


def solve(puzzle: Puzzle, stats: Stats) -> Iterator[list[Row]]:
    candidates = [puzzle.row_candidates(r) for r in range(puzzle.size)]
    if all(candidates):
        yield from search(puzzle, candidates, [], stats)


def parse_int(text: str, low: int, high: int, what: str) -> int:
    try:
        value = int(text)
    except ValueError:
        raise PuzzleError(f"{what} must be a number, got {text!r}") from None
    if not low <= value <= high:
        raise PuzzleError(f"{what} {value} is outside {low}..{high}")
    return value


def parse_puzzle(name: str, lines: list[tuple[int, list[str]]]) -> Puzzle:
    number, first = lines[0]
    if first[0] != "size" or len(first) != 2:
        raise PuzzleError(f"line {number}: puzzle must start with 'size N'")
    size = parse_int(first[1], MIN_SIZE, MAX_SIZE, f"line {number}: size")
    clues: dict[str, list[int | None]] = {}
    puzzle = Puzzle(name, size, clues)

    for number, (key, *args) in lines[1:]:
        where = f"line {number}:"
        if key in SIDES:
            if key in clues:
                raise PuzzleError(f"{where} duplicate {key!r} clues")
            if len(args) != size:
                raise PuzzleError(f"{where} expected {size} clues, got {len(args)}")
            clues[key] = [
                None if a == "-" else parse_int(a, 1, size, f"{where} clue")
                for a in args
            ]
        elif key == "given":
            if len(args) != 3:
                raise PuzzleError(f"{where} given needs row, column, height")
            row = parse_int(args[0], 0, size - 1, f"{where} row")
            col = parse_int(args[1], 0, size - 1, f"{where} column")
            height = parse_int(args[2], 1, size, f"{where} height")
            if puzzle.givens.setdefault((row, col), height) != height:
                raise PuzzleError(f"{where} conflicting given at ({row}, {col})")
        else:
            raise PuzzleError(f"{where} unknown keyword {key!r}")

    for side in SIDES:
        clues.setdefault(side, [None] * size)
    return puzzle


def read_blocks(text: str) -> Iterator[list[tuple[int, list[str]]]]:
    block: list[tuple[int, list[str]]] = []
    for number, line in enumerate(text.splitlines(), 1):
        words = line.split("#", 1)[0].split()
        if words:
            block.append((number, words))
        elif not line.strip() and block:
            yield block
            block = []
    if block:
        yield block


def format_grid(puzzle: Puzzle, grid: list[Row]) -> Iterator[str]:
    def clue(side: str, index: int) -> str:
        value = puzzle.clues[side][index]
        return " " if value is None else str(value)

    across = range(puzzle.size)
    yield ("    " + " ".join(clue("top", c) for c in across)).rstrip()
    yield "  +" + "-" * (2 * puzzle.size + 1) + "+"
    for r, row in enumerate(grid):
        cells = " ".join(map(str, row))
        yield f"{clue('left', r)} | {cells} | {clue('right', r)}".rstrip()
    yield "  +" + "-" * (2 * puzzle.size + 1) + "+"
    yield ("    " + " ".join(clue("bottom", c) for c in across)).rstrip()


def report(puzzle: Puzzle) -> Iterator[str]:
    stats = Stats()
    solutions = list(islice(solve(puzzle, stats), SOLUTION_LIMIT))
    if not solutions:
        yield "no solution"
    elif len(solutions) == 1:
        yield "unique solution"
    elif len(solutions) < SOLUTION_LIMIT:
        yield f"{len(solutions)} solutions"
    else:
        yield f"at least {SOLUTION_LIMIT} solutions, showing the first"
    if solutions:
        yield from format_grid(puzzle, solutions[0])
    if len(solutions) == 2:
        differing = [
            f"({r},{c})"
            for r, (a, b) in enumerate(zip(*solutions))
            for c, (x, y) in enumerate(zip(a, b))
            if x != y
        ]
        yield "solutions differ at " + " ".join(differing)
    yield f"explored {stats.nodes} nodes, {stats.dead_ends} dead ends"


def main() -> None:
    solved = failed = 0
    for index, block in enumerate(read_blocks(sys.stdin.read()), 1):
        name = f"puzzle {index}"
        print(f"== {name} ==")
        try:
            puzzle = parse_puzzle(name, block)
        except PuzzleError as error:
            failed += 1
            print(f"error: {error}")
            continue
        solved += 1
        for line in report(puzzle):
            print(line)
    print(f"{solved} puzzles searched, {failed} rejected")


if __name__ == "__main__":
    main()
