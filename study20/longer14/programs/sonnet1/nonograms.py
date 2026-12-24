#!/usr/bin/env python3
"""Make and solve colour picture puzzles (nonograms).

Reads commands from stdin and prints the results. The file is organised as:
the line solver, the puzzle and the solving methods, and the command
interpreter.

A cell is one of the characters "." (empty), "X", "a", "b", "c" or "?". A clue
is a tuple of (length, colour) pairs; a line is (side, index), from 0.
"""
import re
import sys
from collections import deque
from functools import lru_cache
from itertools import islice

EMPTY = "."
UNKNOWN = "?"
COLOURS = "Xabc"
MAX_SIZE = 25
ROW, COLUMN = "row", "column"


# --- Solving one line --------------------------------------------------------

@lru_cache(maxsize=200_000)
def solve_line(clue, cells):
    """Return (number of ways, sure cells), sure cells None if there are none.

    cells is a string; the result has "?" where the ways differ.
    """
    length, items = len(cells), len(clue)

    def fits(i, value):
        return cells[i] == value or cells[i] == UNKNOWN

    def placement(j, i):
        """Where item j placed at i leads: (next position, separated)."""
        size, colour = clue[j]
        end = i + size
        if end > length or not all(fits(k, colour) for k in range(i, end)):
            return None
        if j + 1 < items and clue[j + 1][1] == colour:
            if end == length or not fits(end, EMPTY):
                return None
            return end + 1, True
        return end, False

    # ways[j][i]: ways to fill cells i.. with the items j..
    ways = [[0] * (length + 1) for _ in range(items + 1)]
    ways[items][length] = 1
    for j in range(items, -1, -1):
        for i in range(length - 1, -1, -1):
            total = ways[j][i + 1] if fits(i, EMPTY) else 0
            if j < items:
                placed = placement(j, i)
                if placed:
                    total += ways[j + 1][placed[0]]
            ways[j][i] = total
    if not ways[0][0]:
        return 0, None

    # Walk forward through the states that lie on a way and note the values.
    values = [set() for _ in range(length)]
    reached = {(0, 0)}
    for i in range(length):
        for j in range(items + 1):
            if (j, i) not in reached:
                continue
            if fits(i, EMPTY) and ways[j][i + 1]:
                values[i].add(EMPTY)
                reached.add((j, i + 1))
            placed = placement(j, i) if j < items else None
            if placed and ways[j + 1][placed[0]]:
                following, separated = placed
                size, colour = clue[j]
                for k in range(i, i + size):
                    values[k].add(colour)
                if separated:
                    values[i + size].add(EMPTY)
                reached.add((j + 1, following))
    sure = "".join(next(iter(v)) if len(v) == 1 else UNKNOWN for v in values)
    return ways[0][0], sure


def cells_needed(clue):
    gaps = sum(1 for a, b in zip(clue, clue[1:]) if a[1] == b[1])
    return sum(size for size, _ in clue) + gaps


def clue_of(cells):
    """The clue of a finished line."""
    return tuple((len(m.group()), m.group()[0])
                 for m in re.finditer(r"X+|a+|b+|c+", "".join(cells)))


def item_text(item):
    size, colour = item
    return f"{size}" if colour == "X" else f"{size}{colour}"


def item_texts(clue):
    return [item_text(item) for item in clue] or ["0"]


def clue_text(clue):
    return " ".join(item_texts(clue))


# --- The puzzle --------------------------------------------------------------

class Puzzle:
    def __init__(self, width, height, columns=None, rows=None, grid=None):
        self.width = width
        self.height = height
        self.columns = columns      # tuple of clues, or None
        self.rows = rows
        self.grid = grid or [[UNKNOWN] * width for _ in range(height)]

    def copy(self):
        return Puzzle(self.width, self.height, self.columns, self.rows,
                      [row[:] for row in self.grid])

    def clear(self):
        self.grid = [[UNKNOWN] * self.width for _ in range(self.height)]

    def values(self):
        """The values a cell can have, in ASCII order."""
        used = {colour for clue in self.columns + self.rows
                for _, colour in clue}
        return sorted(used | {EMPTY})

    def lines(self):
        yield from ((ROW, r) for r in range(self.height))
        yield from ((COLUMN, c) for c in range(self.width))

    def clue(self, side, index):
        return (self.rows if side == ROW else self.columns)[index]

    def cells(self, side, index, grid=None):
        grid = grid or self.grid
        if side == ROW:
            return "".join(grid[index])
        return "".join(row[index] for row in grid)

    def solve(self, side, index, grid=None):
        return solve_line(self.clue(side, index),
                          self.cells(side, index, grid))

    def unknown_cells(self, grid=None):
        for r, row in enumerate(grid or self.grid):
            for c, value in enumerate(row):
                if value == UNKNOWN:
                    yield r, c

    def unknown_count(self):
        return sum(1 for _ in self.unknown_cells())

    def write_sure(self, side, index, sure, grid=None):
        """Write what is sure; return the positions that are new."""
        grid = grid or self.grid
        new = []
        for k, value in enumerate(sure):
            r, c = (index, k) if side == ROW else (k, index)
            if value != UNKNOWN and grid[r][c] == UNKNOWN:
                grid[r][c] = value
                new.append(k)
        return new

    def propagate(self, grid, start):
        """Deduce all that single lines give, beginning with the lines start.

        Changes grid and returns False if some line has no way. The result
        does not depend on the order in which lines are looked at.
        """
        queue = deque(start)
        queued = set(queue)
        while queue:
            line = queue.popleft()
            queued.discard(line)
            side, index = line
            ways, sure = self.solve(side, index, grid)
            if not ways:
                return False
            across = COLUMN if side == ROW else ROW
            for k in self.write_sure(side, index, sure, grid):
                if (across, k) not in queued:
                    queued.add((across, k))
                    queue.append((across, k))
        return True

    def assume(self, grid, row, column, value):
        """A copy of the propagated grid with one more cell, or None."""
        trial = [line[:] for line in grid]
        trial[row][column] = value
        if self.propagate(trial, [(ROW, row), (COLUMN, column)]):
            return trial
        return None

    # --- Operations on the whole puzzle ---

    def do_lines(self):
        """Rows and columns in turns, as the command "lines" does.

        Returns (new cells, rounds with something new, failed line or None).
        """
        new = rounds = 0
        while True:
            before = new
            for side, index in self.lines():
                ways, sure = self.solve(side, index)
                if not ways:
                    return new, rounds + (new > before), (side, index)
                new += len(self.write_sure(side, index, sure))
            if new == before:
                return new, rounds, None
            rounds += 1

    def probe(self):
        """Try unknown cells until one has fewer than two possible values.

        Returns (row, column, possible values) or None.
        """
        base = [row[:] for row in self.grid]
        consistent = self.propagate(base, self.lines())
        values = self.values()
        for r, c in self.unknown_cells():
            possible = [
                v for v in values
                if consistent and base[r][c] in (UNKNOWN, v)
                and self.assume(base, r, c, v)
            ]
            if len(possible) < 2:
                if possible:
                    self.grid[r][c] = possible[0]
                return r, c, possible
        return None

    def solutions(self):
        """All solutions as grids, in ASCII order of their text."""
        # Both sets of clues must hold the same number of cells per colour.
        def totals(clues):
            result = dict.fromkeys(COLOURS, 0)
            for clue in clues:
                for size, colour in clue:
                    result[colour] += size
            return result

        if totals(self.rows) != totals(self.columns):
            return
        start = [row[:] for row in self.grid]
        if not self.propagate(start, self.lines()):
            return
        values = self.values()
        stack = [start]
        while stack:
            grid = stack.pop()
            cell = next(self.unknown_cells(grid), None)
            if cell is None:
                yield grid
                continue
            # Pushed in reverse, so that the smallest value comes out first.
            for value in reversed(values):
                trial = self.assume(grid, *cell, value)
                if trial:
                    stack.append(trial)

    def turned(self):
        """Turned clockwise by a quarter."""
        grid = [list(column) for column in zip(*self.grid[::-1])]
        columns = self.rows[::-1]
        rows = tuple(clue[::-1] for clue in self.columns)
        return Puzzle(self.height, self.width, columns, rows, grid)

    def mirrored(self):
        """Left and right exchanged."""
        return Puzzle(self.width, self.height, self.columns[::-1],
                      tuple(clue[::-1] for clue in self.rows),
                      [row[::-1] for row in self.grid])

    def picture(self):
        """The puzzle with its clues, as lines of text."""
        columns = [item_texts(clue) for clue in self.columns]
        rows = [clue_text(clue) for clue in self.rows]
        width = max(len(item) for items in columns for item in items)
        height = max(len(items) for items in columns)
        left = max(map(len, rows))

        def join(entries):
            return " ".join(entry.rjust(width) for entry in entries)

        padded = [[""] * (height - len(items)) + items for items in columns]
        lines = [" " * (left + 2) + join(entries) for entries in zip(*padded)]
        lines += [f"{clue.rjust(left)} |{join(cells)}"
                  for clue, cells in zip(rows, self.grid)]
        return [line.rstrip() for line in lines]


# --- Commands ----------------------------------------------------------------

class CommandError(Exception):
    pass


def number_field(low, high):
    def parse(word):
        if re.fullmatch(r"[0-9]+", word) and low <= int(word) <= high:
            return int(word)
        return None
    return parse


def choice_field(*choices):
    return lambda word: word if word in choices else None


size_field = number_field(1, MAX_SIZE)
side_field = choice_field(ROW, COLUMN)

FORMS = {
    "puzzle": [size_field, size_field], "picture": [], "clues": [],
    "show": [],
    "set": [size_field, size_field,
            choice_field(EMPTY, UNKNOWN, *COLOURS)],
    "clear": [], "undo": [number_field(1, 99)],
    "line": [side_field, size_field], "enter": [side_field, size_field],
    "lines": [], "probe": [], "solve": [], "check": [],
    "count": [number_field(1, 1000)], "solution": [number_field(1, 100)],
    "common": [number_field(2, 1000)], "turn": [], "mirror": [],
}
CLUE_COMMANDS = ("columns", "rows")
# Commands that count as a step, which undo can take back.
STEPS = {"set", "clear", "enter", "lines", "probe", "solve", "turn",
         "mirror"}


def parse_fields(command, fields):
    parsers = FORMS[command]
    if len(fields) != len(parsers):
        raise CommandError("wrong number of fields")
    values = []
    for field, parser in zip(fields, parsers):
        value = parser(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    return values


def parse_item(word):
    """(length, colour) of an ITEM, (0, colour) for "0", None if bad."""
    match = re.fullmatch(r"([0-9]+)([abc]?)", word)
    if not match:
        return None
    size, letter = int(match[1]), match[2]
    if size > MAX_SIZE or (size == 0 and letter):
        return None
    return size, letter or "X"


def parse_clues(text):
    """The clues of a columns or rows command, after the command word."""
    if not text.strip(" "):
        raise CommandError("wrong number of fields")
    parts = []
    for part in text.split(","):
        items = []
        for word in part.split():
            item = parse_item(word)
            if item is None:
                raise CommandError(f"bad field {word}")
            items.append(item)
        parts.append(items)
    clues = []
    for k, items in enumerate(parts, 1):
        if not items:
            raise CommandError(f"clue {k} is empty")
        if any(size == 0 for size, _ in items):
            if len(items) > 1:
                raise CommandError(f"clue {k} has a 0 too many")
            items = []
        clues.append(tuple(items))
    return tuple(clues)


class Interpreter:
    def __init__(self, text):
        self.source = enumerate(text.split("\n"), 1)
        self.puzzle = None
        self.history = []       # puzzles before each step
        self.out = []

    def next_line(self):
        """The next line that is not ignored, as (number, stripped text)."""
        for number, line in self.source:
            line = line.strip()
            if line and not line.startswith("#"):
                return number, line
        return None

    def read_block(self):
        block = []
        while (line := self.next_line()) is not None:
            if line[1] == "end":
                return block, True
            block.append(line)
        return block, False

    def error(self, number, message):
        self.out.append(f"line {number}: {message}")

    def run(self):
        while (line := self.next_line()) is not None:
            number, text = line
            command, *fields = text.split()
            block = self.read_block() if command == "picture" else None
            try:
                self.execute(command, fields, text[len(command):], block)
            except CommandError as error:
                self.error(number, str(error))
        return self.out

    def execute(self, command, fields, rest, block):
        if command in CLUE_COMMANDS:
            self.do_clues_given(command, parse_clues(rest))
            return
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        values = parse_fields(command, fields)
        handler = getattr(self, "do_" + command)
        if command == "picture":
            handler(*block)
            return
        if command != "puzzle":
            if self.puzzle is None:
                raise CommandError("no puzzle")
            if self.puzzle.columns is None or self.puzzle.rows is None:
                raise CommandError("clues are missing")
        if command in STEPS:
            before = self.puzzle.copy()
            handler(*values)
            self.history.append(before)
        else:
            handler(*values)

    def start(self, puzzle):
        self.puzzle = puzzle
        self.history = []

    def check_position(self, side, number):
        size = self.puzzle.height if side == ROW else self.puzzle.width
        if number > size:
            raise CommandError(f"no {side} {number}")

    # --- Making puzzles ---

    def do_puzzle(self, width, height):
        self.start(Puzzle(width, height))

    def do_clues_given(self, command, clues):
        puzzle = self.puzzle
        if puzzle is None:
            raise CommandError("no puzzle")
        if command == "columns":
            wanted, room = puzzle.width, puzzle.height
        else:
            wanted, room = puzzle.height, puzzle.width
        if len(clues) != wanted:
            raise CommandError(f"{len(clues)} clues instead of {wanted}")
        for k, clue in enumerate(clues, 1):
            if cells_needed(clue) > room:
                raise CommandError(
                    f"clue {k} needs {cells_needed(clue)} cells")
        puzzle = puzzle.copy()
        setattr(puzzle, command, clues)
        puzzle.clear()
        self.start(puzzle)

    def do_picture(self, block, ended):
        if not ended:
            raise CommandError("picture without end")
        if not block:
            raise CommandError("picture is empty")
        width = len(block[0][1])
        for number, row in block:
            if not re.fullmatch(r"[.Xabc]{1,25}", row):
                self.error(number, f"bad row {row}")
                return
            if len(row) != width:
                self.error(number, f"row has {len(row)} cells "
                                   f"instead of {width}")
                return
        if len(block) > MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} rows")
        rows = [row for _, row in block]
        self.start(Puzzle(width, len(rows),
                          tuple(clue_of(column) for column in zip(*rows)),
                          tuple(clue_of(row) for row in rows)))

    # --- Looking and writing ---

    def do_clues(self):
        for title, clues in (("columns", self.puzzle.columns),
                             ("rows", self.puzzle.rows)):
            self.out.append(f"{title} " + ", ".join(map(clue_text, clues)))

    def do_show(self):
        self.out.extend(self.puzzle.picture())

    def do_set(self, row, column, value):
        self.check_position(ROW, row)
        self.check_position(COLUMN, column)
        if value != UNKNOWN and value not in self.puzzle.values():
            raise CommandError(f"no {value} in this puzzle")
        self.puzzle.grid[row - 1][column - 1] = value

    def do_clear(self):
        self.puzzle.clear()

    def do_undo(self, count):
        if count > len(self.history):
            raise CommandError(
                f"only {len(self.history)} steps to take back")
        self.puzzle = self.history[-count]
        del self.history[-count:]

    def do_turn(self):
        self.puzzle = self.puzzle.turned()

    def do_mirror(self):
        self.puzzle = self.puzzle.mirrored()

    # --- Solving ---

    def do_line(self, side, number):
        self.check_position(side, number)
        puzzle = self.puzzle
        ways, sure = puzzle.solve(side, number - 1)
        text = (f"{side} {number}, {clue_text(puzzle.clue(side, number - 1))}: "
                f"{puzzle.cells(side, number - 1)}, {ways} ways")
        if ways:
            text += f", sure {sure}"
        self.out.append(text)

    def do_enter(self, side, number):
        self.check_position(side, number)
        ways, sure = self.puzzle.solve(side, number - 1)
        if not ways:
            raise CommandError(f"no way for {side} {number}")
        new = self.puzzle.write_sure(side, number - 1, sure)
        self.out.append(f"{len(new)} new cells")

    def do_lines(self):
        """Also returns whether every line still had a way."""
        new, rounds, failed = self.puzzle.do_lines()
        text = f"{new} new cells in {rounds} rounds"
        if failed:
            text += f", no way for {failed[0]} {failed[1] + 1}"
        self.out.append(text)
        return failed is None

    def do_probe(self):
        found = self.puzzle.probe()
        if found is None:
            self.out.append("trying shows nothing")
        else:
            self.report_probe(*found)

    def report_probe(self, row, column, possible):
        place = f"at row {row + 1}, column {column + 1}"
        if possible:
            self.out.append(f"only {possible[0]} is possible {place}")
        else:
            self.out.append(f"nothing is possible {place}")

    def do_solve(self):
        while True:
            if not self.do_lines():
                self.out.append("no solution")
                return
            if not self.puzzle.unknown_count():
                self.out.append("solved")
                return
            found = self.puzzle.probe()
            if found is None:
                self.out.append(
                    f"stuck with {self.puzzle.unknown_count()} unknown cells")
                return
            self.report_probe(*found)
            if not found[2]:
                self.out.append("no solution")
                return

    def do_check(self):
        bad = [f"{side} {index + 1}" for side, index in self.puzzle.lines()
               if not self.puzzle.solve(side, index)[0]]
        unknown = self.puzzle.unknown_count()
        if bad:
            self.out.append("no way for " + ", ".join(bad))
        elif unknown:
            self.out.append(f"{unknown} unknown cells")
        else:
            self.out.append("solved")

    def first_solutions(self, limit):
        return list(islice(self.puzzle.solutions(), limit))

    def do_count(self, limit):
        found = sum(1 for _ in islice(self.puzzle.solutions(), limit + 1))
        if found > limit:
            self.out.append(f"more than {limit} solutions")
        else:
            self.out.append(f"{found} solutions")

    def do_solution(self, number):
        found = self.first_solutions(number)
        if len(found) < number:
            raise CommandError(f"only {len(found)} solutions")
        self.out.extend("".join(row) for row in found[-1])

    def do_common(self, limit):
        found = self.first_solutions(limit + 1)
        if not found:
            raise CommandError("no solution")
        if len(found) > limit:
            raise CommandError(f"more than {limit} solutions")
        for rows in zip(*found):
            self.out.append("".join(
                values[0] if len(set(values)) == 1 else UNKNOWN
                for values in zip(*rows)))


def main():
    output = Interpreter(sys.stdin.read()).run()
    if output:
        print("\n".join(output))


if __name__ == "__main__":
    main()
