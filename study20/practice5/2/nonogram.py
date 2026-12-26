"""Nonogram (picross) workbench.

A puzzle is a pair of clue lists. Grids are tuples of strings using '#' for a
filled cell, '.' for an empty one and '?' for a cell that is not known yet.

Input is line based:
    puzzle NAME            start describing a puzzle
    rows 3, 1 1, 0         row clues, comma separated
    cols 2, 1, 2           column clues
    solve [NAME]           line logic first, guessing only when needed
    deduce [NAME]          line logic alone, to see how far it gets
    picture NAME           derive clues from the drawing that follows;
                           the drawing ends at a line with a single '='
    check NAME             compare the drawing that follows with the clues
    clues [NAME]           print the clues
Without NAME the most recent puzzle is used.
"""

import sys
from collections.abc import Iterator
from functools import lru_cache, reduce
from itertools import groupby

FILLED, EMPTY, UNKNOWN = "#", ".", "?"
MAX_SIZE = 30

Clue = tuple[int, ...]
Grid = tuple[str, ...]
Puzzle = tuple[tuple[Clue, ...], tuple[Clue, ...]]


class Contradiction(Exception):
    """The clues cannot be satisfied from the current grid."""


class InputError(Exception):
    """The user typed something that makes no sense."""


# --- lines ---------------------------------------------------------------


@lru_cache(maxsize=None)
def arrangements(clue: Clue, known: str) -> tuple[str, ...]:
    """All ways to lay out the runs of a clue that agree with the known cells."""
    if not clue:
        return () if FILLED in known else (EMPTY * len(known),)
    run, rest = clue[0], clue[1:]
    slack = len(known) - sum(clue) - len(rest)
    found = []
    for start in range(slack + 1):
        if FILLED in known[:start]:
            break
        end = start + run
        if EMPTY in known[start:end] or known[end:end + 1] == FILLED:
            continue
        gap = EMPTY if end < len(known) else ""
        head = EMPTY * start + FILLED * run + gap
        found += [head + tail for tail in arrangements(rest, known[len(head):])]
    return tuple(found)


def agree(first: str, second: str) -> str:
    return "".join(a if a == b else UNKNOWN for a, b in zip(first, second))


def tighten(clue: Clue, known: str) -> str:
    """Fill in every cell that has the same value in all arrangements."""
    options = arrangements(clue, known)
    if not options:
        raise Contradiction
    return reduce(agree, options)


def clue_of(line: str) -> Clue:
    return tuple(len(list(run)) for cell, run in groupby(line) if cell == FILLED)


# --- grids ---------------------------------------------------------------


def transpose(grid: Grid) -> Grid:
    return tuple(map("".join, zip(*grid)))


def deduce(puzzle: Puzzle, grid: Grid) -> Grid:
    """Alternate between rows and columns until nothing changes."""
    rows, cols = puzzle
    while True:
        by_rows = tuple(map(tighten, rows, grid))
        updated = transpose(tuple(map(tighten, cols, transpose(by_rows))))
        if updated == grid:
            return grid
        grid = updated


def replace_cell(grid: Grid, row: int, col: int, value: str) -> Grid:
    line = grid[row]
    return (*grid[:row], line[:col] + value + line[col + 1:], *grid[row + 1:])


def solutions(puzzle: Puzzle, grid: Grid) -> Iterator[Grid]:
    """Yield every complete grid, guessing at the first unknown cell."""
    try:
        grid = deduce(puzzle, grid)
    except Contradiction:
        return
    for row, line in enumerate(grid):
        if (col := line.find(UNKNOWN)) >= 0:
            for guess in (FILLED, EMPTY):
                yield from solutions(puzzle, replace_cell(grid, row, col, guess))
            return
    yield grid


def blank(puzzle: Puzzle) -> Grid:
    rows, cols = puzzle
    return (UNKNOWN * len(cols),) * len(rows)


def clues_of(grid: Grid) -> Puzzle:
    return tuple(map(clue_of, grid)), tuple(map(clue_of, transpose(grid)))


# --- presentation --------------------------------------------------------


def format_clue(clue: Clue) -> str:
    return " ".join(map(str, clue)) or "0"


def render(puzzle: Puzzle, grid: Grid) -> str:
    """Draw the grid with row clues on the left and column clues on top."""
    rows, cols = puzzle
    labels = [format_clue(clue) for clue in rows]
    margin = max(map(len, labels))
    columns = [[str(n) for n in clue or (0,)] for clue in cols]
    depth = max(map(len, columns))
    padded = [[""] * (depth - len(c)) + c for c in columns]
    cell = max(len(text) for column in padded for text in column) + 1
    header = [
        " " * margin + " |" + "".join(text.rjust(cell) for text in level)
        for level in zip(*padded)
    ]
    ruler = "-" * margin + "-+" + "-" * (cell * len(cols))
    body = [
        label.rjust(margin) + " |" + "".join(c.rjust(cell) for c in line)
        for label, line in zip(labels, grid)
    ]
    return "\n".join([*header, ruler, *body])


# --- input ---------------------------------------------------------------


def parse_clues(text: str) -> tuple[Clue, ...]:
    def parse_one(part: str) -> Clue:
        words = part.split()
        if not words or not all(word.isdecimal() for word in words):
            raise InputError(f"'{part.strip()}' is not a clue")
        numbers = tuple(map(int, words))
        if numbers == (0,):
            return ()
        if 0 in numbers:
            raise InputError(f"'{part.strip()}' mixes 0 with other runs")
        return numbers

    clues = tuple(map(parse_one, text.split(",")))
    if len(clues) > MAX_SIZE:
        raise InputError(f"at most {MAX_SIZE} lines are supported")
    return clues


def validate(puzzle: Puzzle) -> None:
    rows, cols = puzzle
    for kind, clues, room in (("row", rows, len(cols)), ("column", cols, len(rows))):
        for number, clue in enumerate(clues, 1):
            if sum(clue) + len(clue) - 1 > room:
                raise InputError(f"{kind} {number} ({format_clue(clue)}) needs "
                                 f"more than {room} cells")
    filled_rows, filled_cols = sum(map(sum, rows)), sum(map(sum, cols))
    if filled_rows != filled_cols:
        raise InputError(f"rows fill {filled_rows} cells but columns fill {filled_cols}")


def read_drawing(lines: Iterator[tuple[int, str]]) -> Grid:
    drawing = []
    for _, line in lines:
        if line == "=":
            break
        drawing.append(line)
    if not drawing or not drawing[0]:
        raise InputError("the drawing is empty")
    if len(set(map(len, drawing))) != 1:
        raise InputError("the rows of the drawing differ in length")
    if set("".join(drawing)) - {FILLED, EMPTY}:
        raise InputError("a drawing may only contain '#' and '.'")
    if max(len(drawing), len(drawing[0])) > MAX_SIZE:
        raise InputError(f"drawings are limited to {MAX_SIZE} by {MAX_SIZE}")
    return tuple(drawing)


def report_solution(name: str, puzzle: Puzzle) -> Iterator[str]:
    found = solutions(puzzle, blank(puzzle))
    first = next(found, None)
    if first is None:
        yield f"{name} has no solution"
        return
    another = next(found, None)
    yield f"{name} has " + ("a unique solution" if another is None else "several solutions")
    yield render(puzzle, first)
    if another:
        yield "and for example"
        yield render(puzzle, another)


def report_deduction(name: str, puzzle: Puzzle) -> Iterator[str]:
    try:
        grid = deduce(puzzle, blank(puzzle))
    except Contradiction:
        yield f"{name} contradicts itself"
        return
    open_cells = "".join(grid).count(UNKNOWN)
    yield f"{name}: {open_cells} cells left open by line logic"
    yield render(puzzle, grid)


def report_check(name: str, puzzle: Puzzle, drawing: Grid) -> Iterator[str]:
    rows, cols = puzzle
    if (len(drawing), len(drawing[0])) != (len(rows), len(cols)):
        raise InputError(f"the drawing must have {len(rows)} rows and {len(cols)} columns")
    problems = [
        f"  {kind} {number} is {format_clue(actual)}, should be {format_clue(wanted)}"
        for kind, wants, has in zip(("row", "column"), puzzle, clues_of(drawing))
        for number, (wanted, actual) in enumerate(zip(wants, has), 1)
        if wanted != actual
    ]
    yield f"{name}: " + ("correct" if not problems else f"{len(problems)} lines are wrong")
    yield from problems


def respond(lines: Iterator[tuple[int, str]], puzzles: dict[str, dict[str, tuple]],
            command: str, argument: str) -> Iterator[str]:
    """Carry out one command. `puzzles` is ordered with the latest one last."""
    if command in ("puzzle", "picture") and len(argument.split()) != 1:
        raise InputError(f"'{command}' needs a one-word name")
    if command == "puzzle":
        puzzles.pop(argument, None)
        puzzles[argument] = {}
    elif command == "picture":
        rows, cols = clues_of(read_drawing(lines))
        puzzles.pop(argument, None)
        puzzles[argument] = {"rows": rows, "cols": cols}
        yield f"{argument}: clues taken from a {len(rows)} by {len(cols)} drawing"
    elif command in ("rows", "cols"):
        if not puzzles:
            raise InputError("start with 'puzzle NAME'")
        puzzles[next(reversed(puzzles))][command] = parse_clues(argument)
    elif command in ("solve", "deduce", "clues", "check"):
        # Read the drawing first so that a bad name does not leave it behind.
        drawing = read_drawing(lines) if command == "check" else None
        name = argument or next(reversed(puzzles), "")
        if name not in puzzles:
            raise InputError(f"no puzzle named '{name}'")
        entry = puzzles[name]
        if missing := [part for part in ("rows", "cols") if part not in entry]:
            raise InputError(f"{name} has no {' or '.join(missing)} yet")
        puzzle = entry["rows"], entry["cols"]
        if command == "clues":
            yield f"{name} rows: " + ", ".join(map(format_clue, puzzle[0]))
            yield f"{name} cols: " + ", ".join(map(format_clue, puzzle[1]))
            return
        validate(puzzle)
        if command == "solve":
            yield from report_solution(name, puzzle)
        elif command == "deduce":
            yield from report_deduction(name, puzzle)
        else:
            yield from report_check(name, puzzle, drawing)
    else:
        raise InputError(f"unknown command '{command}'")


def main() -> None:
    puzzles: dict[str, dict[str, tuple]] = {}
    lines = ((number, line.strip()) for number, line in enumerate(sys.stdin, 1))
    for number, line in lines:
        if not line:
            continue
        command, _, argument = line.partition(" ")
        try:
            for text in respond(lines, puzzles, command, argument.strip()):
                print(text)
        except InputError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
