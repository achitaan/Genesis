"""Make and solve picture puzzles (nonograms) with up to four colours.

The file has four parts: single lines and their clues, the puzzle with its
cells, the solver, and the commands of the user.
"""

import re
import sys
from collections import deque
from functools import cache, lru_cache
from itertools import islice

MAX_SIZE = 25
UNKNOWN = "?"
EMPTY = "."
MAIN = "X"
COLOURS = "Xabc"
VALUES = EMPTY + COLOURS        # in ASCII order


# ------------------------------------------------------------ lines and clues
#
# A clue is a tuple of items (length, colour); it is () if all cells are empty.
# The cells of a line are given as a string.

def item_text(item):
    length, colour = item
    return f"{length}{'' if colour == MAIN else colour}"


def item_texts(clue):
    return [item_text(item) for item in clue] or ["0"]


def clue_text(clue):
    return " ".join(item_texts(clue))


def needs_gap(clue, index):
    """Must there be an empty cell between an item and the one before it?"""
    return index > 0 and clue[index - 1][1] == clue[index][1]


def cells_needed(clue):
    return (sum(length for length, _ in clue)
            + sum(needs_gap(clue, index) for index in range(len(clue))))


def clue_of(cells):
    """The clue that describes a finished line."""
    return tuple((len(match.group()), match.group()[0])
                 for match in re.finditer(r"X+|a+|b+|c+", cells))


def count_ways(clue, cells):
    """The number of ways to fill the unknown cells of a line."""
    size = len(cells)

    @cache
    def ways(index, position):
        """Ways to put the items from index on into the cells from position on."""
        if position == size:
            return int(index == len(clue))
        total = 0
        if cells[position] in (EMPTY, UNKNOWN):
            total += ways(index, position + 1)
        if index < len(clue):
            length, colour = clue[index]
            end = position + length
            if end <= size and all(cell in (colour, UNKNOWN)
                                   for cell in cells[position:end]):
                if index + 1 == len(clue) or not needs_gap(clue, index + 1):
                    total += ways(index + 1, end)
                elif end < size and cells[end] in (EMPTY, UNKNOWN):
                    total += ways(index + 1, end + 1)
        return total

    return ways(0, 0)


# For every value a table that turns the cells which can have it into 1.
CAN_HAVE = {value: str.maketrans({cell: "1" if cell in (value, UNKNOWN) else "0"
                                  for cell in VALUES + UNKNOWN})
            for value in VALUES}


def place_items(clue, allowed):
    """Push the items one after the other through a line, from its start.

    All sets of positions are numbers in which bit p stands for position p.
    `allowed` maps every value to the cells that can have it. Returns two lists:
    starts[i] are the positions where item i can begin, and reached[i] those
    in front of which exactly the first i items can lie, with all other cells
    there being empty; both regard only what is in front.
    """
    empty = allowed[EMPTY]

    def spread(positions):
        # Go on over any number of empty cells: the carry of the addition
        # runs through each group of them, up to the position behind it.
        return (((positions & empty) + empty) ^ empty) | positions

    starts = []
    reached = [spread(1)]
    for index, (length, colour) in enumerate(clue):
        begin = reached[-1]
        if needs_gap(clue, index):
            begin = spread((ends & empty) << 1)
        for offset in range(length):
            begin &= allowed[colour] >> offset
        starts.append(begin)
        ends = begin << length
        reached.append(spread(ends))
    return starts, reached


@lru_cache(maxsize=1 << 17)
def sure_cells(clue, cells):
    """The cells that are the same in all ways, ? for others; None if no way."""
    size = len(cells)
    values = {EMPTY, *(colour for _, colour in clue)}
    backwards = cells[::-1]
    starts, reached = place_items(
        clue, {v: int(backwards.translate(CAN_HAVE[v]), 2) for v in values})
    if not reached[-1] >> size & 1:
        return None
    # The same from the other end, with items and positions reversed.
    starts_back, reached_back = place_items(
        clue[::-1], {v: int(cells.translate(CAN_HAVE[v]), 2) for v in values})

    def mirrored(positions, last):
        """Turn every position p into last - p."""
        return int(f"{positions:0{last + 1}b}"[::-1], 2)

    possible = dict.fromkeys(values, 0)
    for begin, begin_back, (length, colour) in zip(starts, reversed(starts_back), clue):
        begin &= mirrored(begin_back, size - length)
        for offset in range(length):
            possible[colour] |= begin << offset
    can_be_empty = int(backwards.translate(CAN_HAVE[EMPTY]), 2)
    for before, behind in zip(reached, reversed(reached_back)):
        possible[EMPTY] |= before & mirrored(behind, size) >> 1 & can_be_empty

    result = []
    for position in range(size):
        options = [v for v in values if possible[v] >> position & 1]
        result.append(options[0] if len(options) == 1 else UNKNOWN)
    return "".join(result)


# ------------------------------------------------------------------ the puzzle

class Puzzle:
    """The clues and the cells; a clue list is None as long as it is missing."""

    def __init__(self, width, height, columns=None, rows=None, cells=None):
        self.width = width
        self.height = height
        self.columns = columns
        self.rows = rows
        self.cells = cells or [[UNKNOWN] * width for _ in range(height)]

    def copy(self):
        return Puzzle(self.width, self.height, self.columns, self.rows,
                      [row[:] for row in self.cells])

    def clear(self):
        self.cells = [[UNKNOWN] * self.width for _ in range(self.height)]

    # A line is named by a pair (side, index), with side "row" or "column"
    # and the index counted from 0.

    def lines(self):
        return ([("row", index) for index in range(self.height)]
                + [("column", index) for index in range(self.width)])

    def clue(self, line):
        side, index = line
        return self.rows[index] if side == "row" else self.columns[index]

    def line_cells(self, line):
        side, index = line
        if side == "row":
            return "".join(self.cells[index])
        return "".join([row[index] for row in self.cells])

    def sure(self, line):
        return sure_cells(self.clue(line), self.line_cells(line))

    def enter(self, line):
        """Write what is sure into a line.

        Returns the lines that cross it at the new cells, or None if there is
        no way for the line.
        """
        side, index = line
        before = self.line_cells(line)
        sure = sure_cells(self.clue(line), before)
        if sure is None:
            return None
        if sure == before:
            return []
        changed = [k for k, cell in enumerate(before) if cell != sure[k]]
        if side == "row":
            self.cells[index] = list(sure)
            return [("column", k) for k in changed]
        for k in changed:
            self.cells[k][index] = sure[k]
        return [("row", k) for k in changed]

    def values(self):
        """All values that a cell can have, in ASCII order."""
        used = {colour for clue in self.rows + self.columns for _, colour in clue}
        return [value for value in VALUES if value == EMPTY or value in used]

    def unknown_count(self):
        return sum(row.count(UNKNOWN) for row in self.cells)

    def first_unknown(self):
        """Row and column of the first unknown cell, or None."""
        for index, row in enumerate(self.cells):
            if UNKNOWN in row:
                return index, row.index(UNKNOWN)
        return None

    def picture(self):
        return ["".join(row) for row in self.cells]

    def turned(self):
        """The puzzle turned clockwise by a quarter."""
        return Puzzle(self.height, self.width,
                      columns=self.rows[::-1],
                      rows=[clue[::-1] for clue in self.columns],
                      cells=[list(row) for row in zip(*self.cells[::-1])])

    def mirrored(self):
        return Puzzle(self.width, self.height,
                      columns=self.columns[::-1],
                      rows=[clue[::-1] for clue in self.rows],
                      cells=[row[::-1] for row in self.cells])


def line_name(line):
    side, index = line
    return f"{side} {index + 1}"


# ------------------------------------------------------------------ the solver

def enter_in_rounds(puzzle):
    """Enter what is sure into all lines, round after round.

    Returns the number of new cells, the number of rounds with new cells, and
    the line for which there is no way, or None.
    """
    new_cells = rounds = 0
    while True:
        new_in_round = 0
        failed = None
        for line in puzzle.lines():
            crossing = puzzle.enter(line)
            if crossing is None:
                failed = line
                break
            new_in_round += len(crossing)
        new_cells += new_in_round
        rounds += new_in_round > 0
        if failed or not new_in_round:
            return new_cells, rounds, failed


def settle(puzzle, lines):
    """Like enter_in_rounds, but look only at lines where something is new.

    The result is the same, whatever the order of the lines. Returns whether
    there is a way for all lines.
    """
    waiting = deque(lines)
    while waiting:
        crossing = puzzle.enter(waiting.popleft())
        if crossing is None:
            return False
        waiting.extend(line for line in crossing if line not in waiting)
    return True


def try_value(puzzle, row, column, value):
    """Return a settled copy of a settled puzzle with one more cell, or None."""
    trial = puzzle.copy()
    trial.cells[row][column] = value
    if settle(trial, [("row", row), ("column", column)]):
        return trial
    return None


def find_forced_cell(puzzle):
    """Try out the unknown cells one after the other.

    Returns row, column and the only possible value (or None if there is none)
    of the first cell with fewer than two possible values, or None.
    """
    # What is sure without a trial is so in every trial; it is entered once.
    settled = puzzle.copy()
    if not settle(settled, settled.lines()):
        first = puzzle.first_unknown()
        return first and (*first, None)
    values = puzzle.values()
    for row in range(puzzle.height):
        for column in range(puzzle.width):
            if puzzle.cells[row][column] != UNKNOWN:
                continue
            if settled.cells[row][column] != UNKNOWN:
                return row, column, settled.cells[row][column]
            possible = (value for value in values
                        if try_value(settled, row, column, value))
            found = list(islice(possible, 2))
            if len(found) < 2:
                return row, column, found[0] if found else None
    return None


def solutions(puzzle):
    """Yield all solutions as pictures, in ASCII order."""
    first = puzzle.copy()
    if not settle(first, first.lines()):
        return
    values = puzzle.values()
    # The stack holds what is still to try, the next one on top.
    stack = [(first, None)]
    while stack:
        current, choice = stack.pop()
        if choice:
            current = try_value(current, *choice)
            if current is None:
                continue
        cell = current.first_unknown()
        if cell is None:
            yield current.picture()
        else:
            stack.extend((current, (*cell, value)) for value in reversed(values))


# ----------------------------------------------------------- fields of commands

class CommandError(Exception):
    """An error; `line` is its line number if it is not that of the command."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def number(low, high):
    """Return a parser for numbers from low to high."""
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise CommandError(f"bad field {text}")
        return int(text)
    return parse


def one_of(*words):
    def parse(text):
        if text not in words:
            raise CommandError(f"bad field {text}")
        return text
    return parse


size = number(1, MAX_SIZE)
side_name = one_of("row", "column")


def parse_item(word):
    """An item, or None for the word 0."""
    match = re.fullmatch(r"([0-9]+)([abc]?)", word)
    if match:
        length, colour = int(match[1]), match[2]
        if 1 <= length <= MAX_SIZE:
            return length, colour or MAIN
        if length == 0 and not colour:
            return None
    raise CommandError(f"bad field {word}")


def parse_clues(text):
    """Parse clues with commas between them."""
    parts = [[parse_item(word) for word in part.split()]
             for part in text.split(",")]
    for index, items in enumerate(parts, 1):
        if not items:
            raise CommandError(f"clue {index} is empty")
        if None in items and len(items) > 1:
            raise CommandError(f"clue {index} has a 0 too many")
    return [() if items == [None] else tuple(items) for items in parts]


# --------------------------------------------------------------------- commands

class Session:
    """Carries out the commands and collects the output."""

    def __init__(self, text):
        self.lines = [(line_number, line.strip(" "))
                      for line_number, line in enumerate(text.split("\n"), 1)
                      if line.strip(" ") and not line.lstrip(" ").startswith("#")]
        self.next_line = 0
        self.output = []
        self.puzzle = None
        self.history = []       # the puzzle before every step
        # For every command that needs a puzzle with clues its handler, the
        # forms of its fields, and whether it is a step that undo takes back.
        self.commands = {
            "clues": (self.show_clues, [], False),
            "show": (self.show, [], False),
            "set": (self.set_cell, [size, size, one_of(*VALUES, UNKNOWN)], True),
            "clear": (self.clear, [], True),
            "undo": (self.undo, [number(1, 99)], False),
            "line": (self.show_line, [side_name, size], False),
            "enter": (self.enter, [side_name, size], True),
            "lines": (self.enter_lines, [], True),
            "probe": (self.probe, [], True),
            "solve": (self.solve, [], True),
            "check": (self.check, [], False),
            "count": (self.count, [number(1, 1000)], False),
            "solution": (self.show_solution, [number(1, 100)], False),
            "common": (self.show_common, [number(2, 1000)], False),
            "turn": (self.turn, [], True),
            "mirror": (self.mirror, [], True),
        }

    def print(self, line):
        self.output.append(line)

    def run(self):
        while self.next_line < len(self.lines):
            line_number, line = self.lines[self.next_line]
            self.next_line += 1
            word, _, rest = line.partition(" ")
            try:
                self.command(word, rest)
            except CommandError as error:
                self.print(f"line {error.line or line_number}: {error}")

    def command(self, word, rest):
        fields = rest.split()
        if word == "picture":
            self.read_picture(fields)
        elif word == "puzzle":
            width, height = self.parse_fields(fields, [size, size])
            self.start(Puzzle(width, height))
        elif word in ("columns", "rows"):
            self.set_clues(word, rest)
        elif word in self.commands:
            handler, parsers, is_step = self.commands[word]
            values = self.parse_fields(fields, parsers)
            self.need_puzzle()
            if self.puzzle.columns is None or self.puzzle.rows is None:
                raise CommandError("clues are missing")
            before = self.puzzle.copy() if is_step else None
            handler(*values)
            if is_step:
                self.history.append(before)
        else:
            raise CommandError(f"unknown command {word}")

    @staticmethod
    def parse_fields(fields, parsers):
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        return [parse(text) for parse, text in zip(parsers, fields)]

    def need_puzzle(self):
        if self.puzzle is None:
            raise CommandError("no puzzle")

    def find_line(self, side, line_number):
        """Return the line with this number, counted from 1."""
        puzzle = self.puzzle
        if line_number > (puzzle.height if side == "row" else puzzle.width):
            raise CommandError(f"no {side} {line_number}")
        return side, line_number - 1

    # Making puzzles

    def start(self, puzzle):
        self.puzzle = puzzle
        self.history = []

    def set_clues(self, word, rest):
        if not rest:
            raise CommandError("wrong number of fields")
        clues = parse_clues(rest)
        self.need_puzzle()
        old = self.puzzle
        count, length = old.width, old.height
        if word == "rows":
            count, length = length, count
        if len(clues) != count:
            raise CommandError(f"{len(clues)} clues instead of {count}")
        for index, clue in enumerate(clues, 1):
            if cells_needed(clue) > length:
                raise CommandError(f"clue {index} needs {cells_needed(clue)} cells")
        given = {"columns": old.columns, "rows": old.rows, word: clues}
        self.start(Puzzle(old.width, old.height, **given))

    def read_block(self):
        """Return the lines up to "end", or None if it is missing."""
        block = []
        while self.next_line < len(self.lines):
            line_number, line = self.lines[self.next_line]
            self.next_line += 1
            if line == "end":
                return block
            block.append((line_number, line))
        return None

    def read_picture(self, fields):
        block = self.read_block()
        self.parse_fields(fields, [])
        if block is None:
            raise CommandError("picture without end")
        if not block:
            raise CommandError("picture is empty")
        width = len(block[0][1])
        for line_number, row in block:
            if not re.fullmatch(r"[.Xabc]{1,%d}" % MAX_SIZE, row):
                raise CommandError(f"bad row {row}", line_number)
            if len(row) != width:
                raise CommandError(
                    f"row has {len(row)} cells instead of {width}", line_number)
        if len(block) > MAX_SIZE:
            raise CommandError(f"more than {MAX_SIZE} rows")
        rows = [row for _, row in block]
        self.start(Puzzle(width, len(rows),
                          columns=[clue_of("".join(cells)) for cells in zip(*rows)],
                          rows=[clue_of(row) for row in rows]))

    # Looking at the puzzle

    def show_clues(self):
        self.print(f"columns {', '.join(map(clue_text, self.puzzle.columns))}")
        self.print(f"rows {', '.join(map(clue_text, self.puzzle.rows))}")

    def show(self):
        columns = [item_texts(clue) for clue in self.puzzle.columns]
        rows = [clue_text(clue) for clue in self.puzzle.rows]
        cell_width = max(len(text) for column in columns for text in column)
        head_height = max(map(len, columns))
        head_width = max(map(len, rows))

        def table_line(head, texts):
            cells = " ".join(text.rjust(cell_width) for text in texts)
            self.print(f"{head}{cells}".rstrip())

        padded = [[""] * (head_height - len(column)) + column for column in columns]
        for texts in zip(*padded):
            table_line(" " * (head_width + 2), texts)
        for clue, cells in zip(rows, self.puzzle.cells):
            table_line(f"{clue.rjust(head_width)} |", cells)

    def show_line(self, side, line_number):
        line = self.find_line(side, line_number)
        clue, cells = self.puzzle.clue(line), self.puzzle.line_cells(line)
        ways = count_ways(clue, cells)
        sure = f", sure {self.puzzle.sure(line)}" if ways else ""
        self.print(f"{line_name(line)}, {clue_text(clue)}: {cells}, {ways} ways{sure}")

    def check(self):
        failed = [line_name(line) for line in self.puzzle.lines()
                  if self.puzzle.sure(line) is None]
        unknown = self.puzzle.unknown_count()
        if failed:
            self.print(f"no way for {', '.join(failed)}")
        elif unknown:
            self.print(f"{unknown} unknown cells")
        else:
            self.print("solved")

    # Steps

    def set_cell(self, row, column, value):
        self.find_line("row", row)
        self.find_line("column", column)
        if value != UNKNOWN and value not in self.puzzle.values():
            raise CommandError(f"no {value} in this puzzle")
        self.puzzle.cells[row - 1][column - 1] = value

    def clear(self):
        self.puzzle.clear()

    def turn(self):
        self.puzzle = self.puzzle.turned()

    def mirror(self):
        self.puzzle = self.puzzle.mirrored()

    def undo(self, count):
        if count > len(self.history):
            raise CommandError(f"only {len(self.history)} steps to take back")
        self.puzzle = self.history[-count]
        del self.history[-count:]

    def enter(self, side, line_number):
        line = self.find_line(side, line_number)
        crossing = self.puzzle.enter(line)
        if crossing is None:
            raise CommandError(f"no way for {line_name(line)}")
        self.print(f"{len(crossing)} new cells")

    def enter_lines(self):
        """Do the command lines; return whether there was a way for all lines."""
        new_cells, rounds, failed = enter_in_rounds(self.puzzle)
        failure = f", no way for {line_name(failed)}" if failed else ""
        self.print(f"{new_cells} new cells in {rounds} rounds{failure}")
        return failed is None

    def probe(self):
        forced = find_forced_cell(self.puzzle)
        if forced:
            self.use_forced_cell(*forced)
        else:
            self.print("trying shows nothing")

    def use_forced_cell(self, row, column, value):
        """Write the only possible value; return False if there is none."""
        if value is not None:
            self.puzzle.cells[row][column] = value
        self.print(f"{'only ' + value if value else 'nothing'} is possible "
                   f"at row {row + 1}, column {column + 1}")
        return value is not None

    def solve(self):
        while self.enter_lines():
            unknown = self.puzzle.unknown_count()
            if not unknown:
                self.print("solved")
                return
            forced = find_forced_cell(self.puzzle)
            if forced is None:
                self.print(f"stuck with {unknown} unknown cells")
                return
            if not self.use_forced_cell(*forced):
                break
        self.print("no solution")

    # Solutions

    def count(self, limit):
        found = sum(1 for _ in islice(solutions(self.puzzle), limit + 1))
        if found > limit:
            self.print(f"more than {limit} solutions")
        else:
            self.print(f"{found} solutions")

    def show_solution(self, wanted):
        found = list(islice(solutions(self.puzzle), wanted))
        if len(found) < wanted:
            raise CommandError(f"only {len(found)} solutions")
        self.output.extend(found[-1])

    def show_common(self, limit):
        found = list(islice(solutions(self.puzzle), limit + 1))
        if not found:
            raise CommandError("no solution")
        if len(found) > limit:
            raise CommandError(f"more than {limit} solutions")
        for rows in zip(*found):
            self.print("".join(cells[0] if len(set(cells)) == 1 else UNKNOWN
                               for cells in zip(*rows)))


def main():
    session = Session(sys.stdin.read())
    session.run()
    for line in session.output:
        print(line)


if __name__ == "__main__":
    main()
