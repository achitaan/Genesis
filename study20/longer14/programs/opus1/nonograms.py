"""Make and solve picture puzzles (nonograms) with up to four colours.

Commands are read from standard input, results are printed as plain text.

A cell is stored as a set of values, one bit for each: a known cell has one
bit, an unknown one all of them. The search for solutions also uses the sets
between these. The cells of a puzzle are one bytes object, row after row.

The file has four parts: clues and single lines, the Puzzle with the methods
that people use to solve it, the search for solutions, and the commands.
"""

import re
import sys
from collections import deque
from functools import lru_cache

VALUES = ".Xabc"  # in ASCII order
EMPTY = 1
UNKNOWN = (1 << len(VALUES)) - 1
BITS = {value: 1 << index for index, value in enumerate(VALUES)} | {"?": UNKNOWN}
SYMBOLS = {bit: value for value, bit in BITS.items()}
KNOWN = frozenset(SYMBOLS) - {UNKNOWN}
LARGEST = 25


class CommandError(Exception):
    """An error that is reported for a line of the input."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


def cells_text(cells):
    return "".join(SYMBOLS[cell] for cell in cells)


# ---------------------------------------------------------------------------
# Clues. A clue is a tuple of items (length, colour); it is () for "0".

def item_texts(clue):
    return [f"{length}{colour if colour != 'X' else ''}" for length, colour in clue] or ["0"]


def clue_text(clue):
    return " ".join(item_texts(clue))


def cells_needed(clue):
    gaps = sum(first[1] == second[1] for first, second in zip(clue, clue[1:]))
    return sum(length for length, _ in clue) + gaps


def clue_of(text):
    """The clue for a finished column or row."""
    return tuple((len(match.group()), match.group()[0])
                 for match in re.finditer(r"X+|a+|b+|c+", text))


class LineRule:
    """An automaton that accepts the lines which agree with a clue.

    State i means that the first i cells of the shortest possible line have
    been seen. In some states more empty cells can follow. For every line
    there is at most one way through the states, so that counting the ways
    through them counts the lines. Sets of states are stored as bits.
    """

    def __init__(self, clue):
        shortest = ""
        for length, colour in clue:
            if shortest.endswith(colour):
                shortest += "."
            shortest += colour * length
        self.size = len(shortest)
        # The states from which a value leads to the next state
        self.steps = [(bit, sum(1 << state for state, cell in enumerate(shortest) if cell == value))
                      for value, bit in zip(VALUES, map(BITS.get, VALUES)) if value in shortest]
        # The states that an empty cell does not change: not within an item,
        # and not where the next state needs just this empty cell
        self.loops = sum(1 << state for state in range(self.size + 1)
                         if state in (0, self.size)
                         or shortest[state] != "." and shortest[state] != shortest[state - 1])

    def count(self, cells):
        """The number of ways to fill the unknown cells."""
        ways = [1] + [0] * self.size
        for cell in cells:
            new = [0] * (self.size + 1)
            for state, number in enumerate(ways):
                if number:
                    if cell & EMPTY and self.loops >> state & 1:
                        new[state] += number
                    for bit, states in self.steps:
                        if cell & bit and states >> state & 1:
                            new[state + 1] += number
            ways = new
        return ways[self.size]


@lru_cache(maxsize=None)
def rule_for(clue):
    return LineRule(clue)


@lru_cache(maxsize=1 << 18)
def possible_values(rule, cells):
    """For every cell the set of the values that it has in the ways of this
    line, or None if there are no ways."""
    steps = rule.steps
    loops = rule.loops
    before = []  # for every cell the states in which one can come to it
    states = 1
    for cell in cells:
        before.append(states)
        new = states & loops if cell & EMPTY else 0
        for bit, starts in steps:
            if cell & bit:
                new |= (states & starts) << 1
        states = new
    states &= 1 << rule.size
    if not states:
        return None
    result = bytearray(len(cells))
    for index in range(len(cells) - 1, -1, -1):
        # states: those after this cell from which the end can be reached
        cell = cells[index]
        reached = before[index]
        values = new = 0
        if cell & EMPTY:
            new = reached & loops & states
            if new:
                values = EMPTY
        for bit, starts in steps:
            if cell & bit:
                used = reached & starts & states >> 1
                if used:
                    values |= bit
                    new |= used
        result[index] = values
        states = new
    return bytes(result)


# ---------------------------------------------------------------------------
# Puzzles

class Puzzle:
    """A puzzle with its clues, which are never changed, and its cells.

    Lines are numbered from 0: first all rows, then all columns.
    """

    def __init__(self, width, height, columns=None, rows=None, cells=None):
        self.width = width
        self.height = height
        self.columns = columns
        self.rows = rows
        self.cells = cells or bytes([UNKNOWN]) * (width * height)
        if self.complete:
            self.rules = [rule_for(clue) for clue in (*rows, *columns)]
            self.slices = ([slice(row * width, (row + 1) * width) for row in range(height)]
                           + [slice(column, None, width) for column in range(width)])
            colours = {colour for clue in (*rows, *columns) for _, colour in clue}
            self.values = [value for value in VALUES if value == "." or value in colours]

    @classmethod
    def from_picture(cls, rows):
        columns = tuple(clue_of("".join(column)) for column in zip(*rows))
        return cls(len(rows[0]), len(rows), columns, tuple(map(clue_of, rows)))

    @property
    def complete(self):
        """Are all clues there?"""
        return self.rows is not None and self.columns is not None

    @property
    def unknown_cells(self):
        return self.cells.count(UNKNOWN)

    def line_number(self, side, index):
        return index if side == "row" else self.height + index

    def line_name(self, line):
        if line < self.height:
            return f"row {line + 1}"
        return f"column {line - self.height + 1}"

    def picture(self, cells):
        """The rows of a picture as text."""
        return [cells_text(cells[line]) for line in self.slices[:self.height]]

    # Single cells and lines

    def set_cell(self, index, value):
        cells = bytearray(self.cells)
        cells[index] = BITS[value]
        self.cells = bytes(cells)

    def clear(self):
        self.cells = bytes([UNKNOWN]) * len(self.cells)

    def line_cells(self, line):
        return self.cells[self.slices[line]]

    def line_ways(self, line):
        return self.rules[line].count(self.line_cells(line))

    def sure_cells(self, line):
        """The cells of the line as far as they are sure, None without ways."""
        values = possible_values(self.rules[line], self.line_cells(line))
        if values is None:
            return None
        return bytes(value if value in KNOWN else UNKNOWN for value in values)

    def enter(self, line):
        """Write down what is sure. Return the number of new cells, or None if
        there is no way for the line."""
        sure = self.sure_cells(line)
        if sure is None:
            return None
        new = self.line_cells(line).count(UNKNOWN) - sure.count(UNKNOWN)
        if new:
            cells = bytearray(self.cells)
            cells[self.slices[line]] = sure
            self.cells = bytes(cells)
        return new

    def lines_without_way(self):
        return [line for line in range(len(self.rules))
                if possible_values(self.rules[line], self.line_cells(line)) is None]

    # Methods for the whole puzzle

    def enter_all(self):
        """Do the command lines. Return the number of new cells, the number of
        rounds, and the line without a way or None."""
        total = rounds = 0
        while True:
            round_total = 0
            failed = None
            for line in range(len(self.rules)):
                new = self.enter(line)
                if new is None:
                    failed = line
                    break
                round_total += new
            total += round_total
            rounds += round_total > 0
            if failed is not None or round_total == 0:
                return total, rounds, failed

    def probe(self):
        """Try out the unknown cells. Return the index of the first one with
        fewer than two possible values, and its possible value or None; or
        return None if there is no such cell.

        What is sure in the end does not depend on the order in which the
        lines are looked at. So all trials can begin with what is sure
        already, and only have to follow the changes from there. For the same
        reason, everything that is sure in a trial that went well would go
        well in a trial of its own.
        """
        if not self.unknown_cells:
            return None
        base = bytearray(self.cells)
        if not self.propagate(base, range(len(self.rules)), sure_only=True):
            return self.cells.index(UNKNOWN), None
        possible = [cell if cell in KNOWN else 0 for cell in base]
        for index, cell in enumerate(self.cells):
            if cell in KNOWN:
                continue
            if base[index] in KNOWN:
                return index, SYMBOLS[base[index]]
            for value in self.values:
                bit = BITS[value]
                if possible[index] & bit:
                    continue
                trial = base[:]
                trial[index] = bit
                if self.propagate(trial, self.lines_through(index), sure_only=True):
                    for other, result in enumerate(trial):
                        if result in KNOWN:
                            possible[other] |= result
            if possible[index] in KNOWN:
                return index, SYMBOLS[possible[index]]
            if not possible[index]:
                return index, None
        return None

    def lines_through(self, index):
        row, column = divmod(index, self.width)
        return row, self.height + column

    def propagate(self, cells, lines, sure_only=False):
        """Reduce the bytearray CELLS to what the clues allow, beginning with
        these lines and going on with those that cross a changed cell. Return
        False if a line has no way. With sure_only, a cell is changed only
        when a single value is left, as in the command lines."""
        height = self.height
        width = self.width
        queue = deque(lines)
        queued = set(queue)
        while queue:
            line = queue.popleft()
            queued.discard(line)
            place = self.slices[line]
            old = bytes(cells[place])
            new = possible_values(self.rules[line], old)
            if new is None:
                return False
            if new == old:
                continue
            for index, value in enumerate(new):
                if value == old[index] or sure_only and value not in KNOWN:
                    continue
                if line < height:
                    cells[line * width + index] = value
                    crossing = height + index
                else:
                    cells[index * width + line - height] = value
                    crossing = index
                if crossing not in queued:
                    queued.add(crossing)
                    queue.append(crossing)
        return True

    # Changed views

    def turned(self):
        """The puzzle turned clockwise by a quarter."""
        cells = b"".join(self.cells[column::self.width][::-1] for column in range(self.width))
        rows = tuple(clue[::-1] for clue in self.columns)
        return Puzzle(self.height, self.width, self.rows[::-1], rows, cells)

    def mirrored(self):
        """The puzzle with left and right exchanged."""
        cells = b"".join(self.cells[line][::-1] for line in self.slices[:self.height])
        rows = tuple(clue[::-1] for clue in self.rows)
        return Puzzle(self.width, self.height, self.columns[::-1], rows, cells)

    def show(self):
        """The lines of the command show."""
        columns = [item_texts(clue) for clue in self.columns]
        rows = [clue_text(clue) for clue in self.rows]
        cell_width = max(len(item) for column in columns for item in column)
        depth = max(map(len, columns))
        margin = max(map(len, rows))

        def join(texts):
            return " ".join(text.rjust(cell_width) for text in texts)

        columns = [[""] * (depth - len(column)) + column for column in columns]
        lines = [" " * (margin + 2) + join(texts) for texts in zip(*columns)]
        lines += [f"{clue.rjust(margin)} |{join(cells)}"
                  for clue, cells in zip(rows, self.picture(self.cells))]
        return [line.rstrip() for line in lines]


# ---------------------------------------------------------------------------
# Search for solutions

def split(puzzle, cells, index):
    """For every value that is left for a cell, what the others can be then."""
    for value in VALUES:
        bit = BITS[value]
        if cells[index] & bit:
            trial = cells[:]
            trial[index] = bit
            if puzzle.propagate(trial, puzzle.lines_through(index)):
                yield trial


def first_open(cells):
    """The index of the first cell with several values, or None."""
    return next((index for index, cell in enumerate(cells) if cell not in KNOWN), None)


def find_any(puzzle, cells):
    """Any solution within CELLS (already reduced by propagate), or None."""
    stack = [cells]
    while stack:
        cells = stack.pop()
        best = None
        for place in puzzle.slices:
            several = [cell.bit_count() for cell in cells[place] if cell not in KNOWN]
            if several and (best is None or sum(several) < best[0]):
                best = sum(several), place
        if best is None:
            return cells
        # Work on the line where the least is open, from its first open cell
        place = best[1]
        within = first_open(cells[place])
        start, _, step = place.indices(len(cells))
        stack.extend(split(puzzle, cells, start + within * step))
    return None


def solutions(puzzle):
    """Generate all solutions in ASCII order.

    The first open cell is tried with its values in order. To stay out of long
    searches through branches without any solution, every branch is entered
    only with a solution known to be in it, which find_any looks for in a
    better order.
    """
    cells = bytearray(puzzle.cells)
    if not puzzle.propagate(cells, range(len(puzzle.rules))):
        return
    stack = [(cells, None)]
    while stack:
        cells, known = stack.pop()
        if known is None:
            known = find_any(puzzle, cells)
            if known is None:
                continue
        index = first_open(cells)
        if index is None:
            yield bytes(cells)
            continue
        branches = [(branch, known if branch[index] == known[index] else None)
                    for branch in split(puzzle, cells, index)]
        stack.extend(reversed(branches))


def first_solutions(puzzle, limit):
    """A list of the first solutions, at most LIMIT."""
    return [solution for solution, _ in zip(solutions(puzzle), range(limit))]


# ---------------------------------------------------------------------------
# Fields of commands. A field type takes the text of a field, and returns its
# value or raises ValueError.

def number_field(low, high):
    def convert(text):
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return convert


def choice_field(*choices):
    def convert(text):
        if text not in choices:
            raise ValueError(text)
        return text
    return convert


def item_field(text):
    """An item of a clue, or 0 as the item (0, "X")."""
    match = re.fullmatch("([0-9]+)([abc]?)", text)
    if not match:
        raise ValueError(text)
    length, colour = int(match[1]), match[2]
    if length > LARGEST or length == 0 and colour:
        raise ValueError(text)
    return length, colour or "X"


size_field = number_field(1, LARGEST)
side_field = choice_field("row", "column")
value_field = choice_field(*BITS)


def convert_field(convert, text):
    try:
        return convert(text)
    except ValueError:
        raise CommandError(f"bad field {text}") from None


def convert_fields(types, fields):
    if len(fields) != len(types):
        raise CommandError("wrong number of fields")
    return [convert_field(convert, text) for convert, text in zip(types, fields)]


def read_clues(text):
    """Read the clues after the command word columns or rows."""
    if not text.strip():
        raise CommandError("wrong number of fields")
    clues = [tuple(convert_field(item_field, word) for word in part.split())
             for part in text.split(",")]
    for number, clue in enumerate(clues, 1):
        if not clue:
            raise CommandError(f"clue {number} is empty")
        if len(clue) > 1 and (0, "X") in clue:
            raise CommandError(f"clue {number} has a 0 too many")
    return tuple(() if clue == ((0, "X"),) else clue for clue in clues)


# ---------------------------------------------------------------------------
# Commands

class Interpreter:
    def __init__(self, text):
        lines = ((number, line.strip()) for number, line in enumerate(text.split("\n"), 1))
        self.lines = deque((number, line) for number, line in lines
                           if line and not line.startswith("#"))
        self.output = []
        self.puzzle = None
        self.history = []  # copies of the puzzle from before every step

    def run(self):
        while self.lines:
            number, line = self.lines.popleft()
            try:
                self.command(line)
            except CommandError as error:
                self.output.append(f"line {error.line or number}: {error.message}")
        return self.output

    def command(self, line):
        word, _, rest = line.partition(" ")
        if word == "columns" or word == "rows":
            self.give_clues(word, read_clues(rest))
        elif word == "picture":
            self.picture(rest.split())
        elif word == "puzzle":
            self.begin(Puzzle(*convert_fields([size_field, size_field], rest.split())))
        elif word in self.COMMANDS:
            types, action = self.COMMANDS[word]
            values = convert_fields(types, rest.split())
            self.check_puzzle()
            if not self.puzzle.complete:
                raise CommandError("clues are missing")
            action(self, *values)
        else:
            raise CommandError(f"unknown command {word}")

    # New puzzles and clues

    def begin(self, puzzle):
        self.puzzle = puzzle
        self.history = []

    def check_puzzle(self):
        if self.puzzle is None:
            raise CommandError("no puzzle")

    def give_clues(self, side, clues):
        self.check_puzzle()
        old = self.puzzle
        count, length = old.width, old.height
        if side == "rows":
            count, length = length, count
        if len(clues) != count:
            raise CommandError(f"{len(clues)} clues instead of {count}")
        for number, clue in enumerate(clues, 1):
            if cells_needed(clue) > length:
                raise CommandError(f"clue {number} needs {cells_needed(clue)} cells")
        columns, rows = (clues, old.rows) if side == "columns" else (old.columns, clues)
        self.begin(Puzzle(old.width, old.height, columns, rows))

    def picture(self, fields):
        rows = []
        complete = False
        while self.lines and not complete:
            number, line = self.lines.popleft()
            if line == "end":
                complete = True
            else:
                rows.append((number, line))
        convert_fields([], fields)
        if not complete:
            raise CommandError("picture without end")
        if not rows:
            raise CommandError("picture is empty")
        width = len(rows[0][1])
        for number, row in rows:
            if not re.fullmatch(f"[.Xabc]{{1,{LARGEST}}}", row):
                raise CommandError(f"bad row {row}", number)
            if len(row) != width:
                raise CommandError(f"row has {len(row)} cells instead of {width}", number)
        if len(rows) > LARGEST:
            raise CommandError(f"more than {LARGEST} rows")
        self.begin(Puzzle.from_picture([row for _, row in rows]))

    # Steps, which can be undone

    def remember(self):
        """Begin a step; to be called when no error is possible any more."""
        old = self.puzzle
        self.history.append((old, old.cells))

    def undo(self, count):
        if count > len(self.history):
            raise CommandError(f"only {len(self.history)} steps to take back")
        self.puzzle, self.puzzle.cells = self.history[-count]
        del self.history[-count:]

    def set(self, row, column, value):
        puzzle = self.puzzle
        self.check_line("row", row)
        self.check_line("column", column)
        if value != "?" and value not in puzzle.values:
            raise CommandError(f"no {value} in this puzzle")
        self.remember()
        puzzle.set_cell((row - 1) * puzzle.width + column - 1, value)

    def clear(self):
        self.remember()
        self.puzzle.clear()

    def enter(self, side, number):
        line = self.check_line(side, number)
        if self.puzzle.sure_cells(line) is None:
            raise CommandError(f"no way for {side} {number}")
        self.remember()
        self.output.append(f"{self.puzzle.enter(line)} new cells")

    def enter_all(self):
        self.remember()
        self.write_lines()

    def probe(self):
        self.remember()
        if self.write_probe() is None:
            self.output.append("trying shows nothing")

    def solve(self):
        self.remember()
        while True:
            if not self.write_lines():
                self.output.append("no solution")
                return
            if not self.puzzle.unknown_cells:
                self.output.append("solved")
                return
            success = self.write_probe()
            if success is None:
                self.output.append(f"stuck with {self.puzzle.unknown_cells} unknown cells")
                return
            if not success:
                self.output.append("no solution")
                return

    def write_lines(self):
        """Do and print lines; return whether there is a way for all."""
        total, rounds, failed = self.puzzle.enter_all()
        end = "" if failed is None else f", no way for {self.puzzle.line_name(failed)}"
        self.output.append(f"{total} new cells in {rounds} rounds{end}")
        return failed is None

    def write_probe(self):
        """Do probe and print what it finds. Return True if a cell was
        written, False if nothing is possible, None if it finds nothing."""
        found = self.puzzle.probe()
        if found is None:
            return None
        index, value = found
        row, column = divmod(index, self.puzzle.width)
        place = f"possible at row {row + 1}, column {column + 1}"
        if value is None:
            self.output.append(f"nothing is {place}")
            return False
        self.puzzle.set_cell(index, value)
        self.output.append(f"only {value} is {place}")
        return True

    def turn(self):
        self.remember()
        self.puzzle = self.puzzle.turned()

    def mirror(self):
        self.remember()
        self.puzzle = self.puzzle.mirrored()

    # Questions

    def check_line(self, side, number):
        """Return the line with this number, if the puzzle has it."""
        count = self.puzzle.height if side == "row" else self.puzzle.width
        if number > count:
            raise CommandError(f"no {side} {number}")
        return self.puzzle.line_number(side, number - 1)

    def clues(self):
        self.output.append("columns " + ", ".join(map(clue_text, self.puzzle.columns)))
        self.output.append("rows " + ", ".join(map(clue_text, self.puzzle.rows)))

    def show(self):
        self.output += self.puzzle.show()

    def line(self, side, number):
        puzzle = self.puzzle
        line = self.check_line(side, number)
        clue = (puzzle.rows if side == "row" else puzzle.columns)[number - 1]
        ways = puzzle.line_ways(line)
        text = f"{side} {number}, {clue_text(clue)}: {cells_text(puzzle.line_cells(line))}, {ways} ways"
        if ways:
            text += f", sure {cells_text(puzzle.sure_cells(line))}"
        self.output.append(text)

    def check(self):
        failed = self.puzzle.lines_without_way()
        if failed:
            self.output.append("no way for " + ", ".join(map(self.puzzle.line_name, failed)))
        elif self.puzzle.unknown_cells:
            self.output.append(f"{self.puzzle.unknown_cells} unknown cells")
        else:
            self.output.append("solved")

    def count(self, limit):
        count = len(first_solutions(self.puzzle, limit + 1))
        self.output.append(f"more than {limit} solutions" if count > limit
                           else f"{count} solutions")

    def solution(self, number):
        found = first_solutions(self.puzzle, number)
        if len(found) < number:
            raise CommandError(f"only {len(found)} solutions")
        self.output += self.puzzle.picture(found[-1])

    def common(self, limit):
        found = first_solutions(self.puzzle, limit + 1)
        if not found:
            raise CommandError("no solution")
        if len(found) > limit:
            raise CommandError(f"more than {limit} solutions")
        cells = bytes(values[0] if len(set(values)) == 1 else UNKNOWN for values in zip(*found))
        self.output += self.puzzle.picture(cells)

    # For every command that needs a puzzle with clues the types of its
    # fields, and what does it
    COMMANDS = {
        "clues": ([], clues),
        "show": ([], show),
        "set": ([size_field, size_field, value_field], set),
        "clear": ([], clear),
        "undo": ([number_field(1, 99)], undo),
        "line": ([side_field, size_field], line),
        "enter": ([side_field, size_field], enter),
        "lines": ([], enter_all),
        "probe": ([], probe),
        "solve": ([], solve),
        "check": ([], check),
        "count": ([number_field(1, 1000)], count),
        "solution": ([number_field(1, 100)], solution),
        "common": ([number_field(2, 1000)], common),
        "turn": ([], turn),
        "mirror": ([], mirror),
    }


def main():
    for line in Interpreter(sys.stdin.read()).run():
        print(line)


if __name__ == "__main__":
    main()
