#!/usr/bin/env python3
"""Make and solve picture puzzles with up to four colours.

Reads commands from standard input and prints plain text.

A cell is held as a bit mask of the values it may still have: a single bit
for a known cell, UNKNOWN (all bits) for an unknown one. The bits follow the
ASCII order of the characters, which is also the order of solutions.

Layout:
    line solver   all ways to fill one row or column
    Puzzle        clues and cells of one puzzle
    reasoning     propagation, probing and the search for solutions
    commands      parsing of command lines and the output they produce
"""
import re
import sys
from functools import lru_cache

SYMBOLS = ".Xabc"                 # value n has the symbol SYMBOLS[n]
EMPTY = 0
UNKNOWN = (1 << len(SYMBOLS)) - 1
MAX_SIZE = 25


def bit_of(symbol):
    return 1 << SYMBOLS.index(symbol)


def is_known(mask):
    return mask & (mask - 1) == 0 and mask != 0


def symbol_of(mask):
    return SYMBOLS[mask.bit_length() - 1] if is_known(mask) else "?"


def symbols_of(masks):
    return "".join(map(symbol_of, masks))


# ---------------------------------------------------------------------------
# Line solver
# ---------------------------------------------------------------------------
# A clue is a tuple of items (length, colour value).

@lru_cache(maxsize=200000)
def solve_line(clue, cells):
    """Count the ways to fill `cells` according to `clue`.

    Returns (number of ways, mask of possible values for every cell).
    """
    size, blocks = len(cells), len(clue)

    # Where the next decision is after block j is placed at i, or None.
    def place(i, j):
        length, colour = clue[j]
        end = i + length
        if end > size:
            return None
        bit = 1 << colour
        for k in range(i, end):
            if not cells[k] & bit:
                return None
        if j + 1 < blocks and clue[j + 1][1] == colour:
            # A gap has to follow.
            if end == size or not cells[end] & 1:
                return None
            return end + 1
        return end

    # ways[i][j]: ways to fill cells i.. with blocks j..
    ways = [[0] * (blocks + 1) for _ in range(size + 1)]
    ways[size][blocks] = 1
    moves = [[None] * blocks for _ in range(size)]
    for i in range(size - 1, -1, -1):
        for j in range(blocks + 1):
            total = ways[i + 1][j] if cells[i] & 1 else 0
            if j < blocks:
                moves[i][j] = after = place(i, j)
                if after is not None:
                    total += ways[after][j + 1]
            ways[i][j] = total

    possible = [0] * size
    if ways[0][0]:
        reached = [[False] * (blocks + 1) for _ in range(size + 1)]
        reached[0][0] = True
        for i in range(size):
            for j in range(blocks + 1):
                if not reached[i][j]:
                    continue
                if cells[i] & 1 and ways[i + 1][j]:
                    possible[i] |= 1
                    reached[i + 1][j] = True
                after = moves[i][j] if j < blocks else None
                if after is not None and ways[after][j + 1]:
                    length, colour = clue[j]
                    for k in range(i, i + length):
                        possible[k] |= 1 << colour
                    if after > i + length:
                        possible[i + length] |= 1
                    reached[after][j + 1] = True
    return ways[0][0], tuple(possible)


def cells_needed(clue):
    gaps = sum(1 for a, b in zip(clue, clue[1:]) if a[1] == b[1])
    return sum(length for length, _ in clue) + gaps


def item_text(item):
    length, colour = item
    return "%d%s" % (length, SYMBOLS[colour] if colour > 1 else "")


def clue_text(clue):
    return " ".join(map(item_text, clue)) or "0"


def clue_of(masks):
    """The clue of a finished row or column."""
    items = []
    previous = EMPTY
    for mask in masks:
        value = mask.bit_length() - 1
        if value != EMPTY:
            if value == previous:
                items[-1] = (items[-1][0] + 1, value)
            else:
                items.append((1, value))
        previous = value
    return tuple(items)


# ---------------------------------------------------------------------------
# Puzzle
# ---------------------------------------------------------------------------

SIDES = ("row", "column")


class Puzzle:
    def __init__(self, width, height, columns=None, rows=None):
        self.width, self.height = width, height
        self.columns, self.rows = columns, rows     # lists of clues
        self.clear()

    def clear(self):
        self.grid = [UNKNOWN] * (self.width * self.height)  # row after row

    def copy(self):
        other = Puzzle(self.width, self.height, self.columns, self.rows)
        other.grid = list(self.grid)
        return other

    @property
    def has_clues(self):
        return self.columns is not None and self.rows is not None

    # -- lines: rows are numbered 0 .. height-1, columns follow them ---------

    def line_count(self):
        return self.height + self.width

    def line_number(self, side, index):
        return index if side == "row" else self.height + index

    def line_name(self, line):
        if line < self.height:
            return "row %d" % (line + 1)
        return "column %d" % (line - self.height + 1)

    def clue(self, line):
        if line < self.height:
            return self.rows[line]
        return self.columns[line - self.height]

    def span(self, line):
        """The slice of the grid that holds a line."""
        width = self.width
        if line < self.height:
            return slice(line * width, (line + 1) * width)
        return slice(line - self.height, width * self.height, width)

    def indices(self, line):
        return range(self.width * self.height)[self.span(line)]

    def lines_of(self, index):
        row, column = divmod(index, self.width)
        return row, self.height + column

    def cells(self, line, grid=None):
        grid = self.grid if grid is None else grid
        return tuple(grid[self.span(line)])

    def solve(self, line, grid=None):
        return solve_line(self.clue(line), self.cells(line, grid))

    # -- properties ----------------------------------------------------------

    def unknown_count(self):
        return sum(1 for mask in self.grid if not is_known(mask))

    def values(self):
        """All values the puzzle can have, ascending."""
        values = {EMPTY}
        for clue in self.columns + self.rows:
            values.update(colour for _, colour in clue)
        return sorted(values)

    def colour_totals_agree(self):
        def totals(clues):
            result = [0] * len(SYMBOLS)
            for clue in clues:
                for length, colour in clue:
                    result[colour] += length
            return result
        return totals(self.rows) == totals(self.columns)

    # -- turning -------------------------------------------------------------

    def turn(self):
        """Turn clockwise by a quarter."""
        old, width, height = self.grid, self.width, self.height
        self.grid = [old[(height - 1 - c) * width + r]
                     for r in range(width) for c in range(height)]
        self.columns, self.rows = (self.rows[::-1],
                                   [clue[::-1] for clue in self.columns])
        self.width, self.height = height, width

    def mirror(self):
        width = self.width
        self.grid = [self.grid[r * width + width - 1 - c]
                     for r in range(self.height) for c in range(width)]
        self.columns = self.columns[::-1]
        self.rows = [clue[::-1] for clue in self.rows]


# ---------------------------------------------------------------------------
# Reasoning
# ---------------------------------------------------------------------------

def propagate(puzzle, grid, dirty, singletons):
    """Work through the lines in `dirty` until nothing changes.

    With `singletons` a cell is only written once a single value is left,
    as the command `lines` does; otherwise its possibilities are narrowed.
    Changes `grid` and returns False if some line has no way.
    """
    pending = list(dict.fromkeys(dirty))
    queued = set(pending)
    while pending:
        line = pending.pop()
        queued.discard(line)
        cells = puzzle.cells(line, grid)
        ways, possible = solve_line(puzzle.clue(line), cells)
        if not ways:
            return False
        if possible == cells:
            continue
        for index, mask in zip(puzzle.indices(line), possible):
            new = grid[index] & mask
            if new == grid[index] or (singletons and not is_known(new)):
                continue
            grid[index] = new
            for other in puzzle.lines_of(index):
                if other != line and other not in queued:
                    queued.add(other)
                    pending.append(other)
    return True


def enter_line(puzzle, line):
    """Write what is sure; return the number of new cells, None if no way."""
    ways, possible = puzzle.solve(line)
    if not ways:
        return None
    new = 0
    for index, mask in zip(puzzle.indices(line), possible):
        if not is_known(puzzle.grid[index]) and is_known(mask):
            puzzle.grid[index] = mask
            new += 1
    return new


def solve_by_lines(puzzle):
    """Return (new cells, productive rounds, failing line or None)."""
    total = rounds = 0
    while True:
        in_round = 0
        for line in range(puzzle.line_count()):
            new = enter_line(puzzle, line)
            if new is None:
                return total, rounds + (in_round > 0), line
            total += new
            in_round += new
        if not in_round:
            return total, rounds, None
        rounds += 1


def probe(puzzle):
    """Try out unknown cells until one has fewer than two possible values.

    Returns (index, possible value masks) or None if there is no such cell.
    """
    base = list(puzzle.grid)
    base_works = propagate(puzzle, base, range(puzzle.line_count()), True)
    bits = [1 << value for value in puzzle.values()]
    # consistent[i] holds values of cell i seen in a successful trial; such a
    # value cannot fail when tried on its own.
    consistent = [0] * len(base)
    for index, mask in enumerate(puzzle.grid):
        if is_known(mask):
            continue
        possible = []
        for bit in bits:
            if not base_works or not base[index] & bit:
                continue
            if not (consistent[index] & bit or is_known(base[index])):
                trial = list(base)
                trial[index] = bit
                if not propagate(puzzle, trial, puzzle.lines_of(index), True):
                    continue
                for i, found in enumerate(trial):
                    if is_known(found):
                        consistent[i] |= found
            possible.append(bit)
            if len(possible) == 2:
                break
        if len(possible) < 2:
            return index, possible
    return None


def solutions(puzzle):
    """Yield all solutions as grids, in ASCII order of their text."""
    if not puzzle.colour_totals_agree():
        return
    start = list(puzzle.grid)
    if not propagate(puzzle, start, range(puzzle.line_count()), False):
        return
    stack = [(start, ())]
    while stack:
        grid, dirty = stack.pop()
        if not propagate(puzzle, grid, dirty, False):
            continue
        for index, mask in enumerate(grid):
            if not is_known(mask):
                break
        else:
            yield grid
            continue
        lines = puzzle.lines_of(index)
        # Pushed from the highest value down, so the lowest is tried first.
        for value in range(len(SYMBOLS) - 1, -1, -1):
            if mask & (1 << value):
                branch = list(grid)
                branch[index] = 1 << value
                stack.append((branch, lines))


def first_solutions(puzzle, count):
    found = []
    for grid in solutions(puzzle):
        found.append(grid)
        if len(found) == count:
            break
    return found


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

class CommandError(Exception):
    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line      # line at fault, if not that of the command


def number_field(low, high):
    def parse(text):
        if re.match(r"[0-9]+\Z", text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def choice_field(choices):
    return lambda text: text if text in choices else None


INDEX = number_field(1, MAX_SIZE)
SIDE = choice_field(SIDES)

# Field forms of all commands except `columns` and `rows`.
FORMS = {
    "puzzle": (INDEX, INDEX),
    "picture": (),
    "clues": (),
    "show": (),
    "set": (INDEX, INDEX, choice_field(tuple(SYMBOLS) + ("?",))),
    "clear": (),
    "undo": (number_field(1, 99),),
    "line": (SIDE, INDEX),
    "enter": (SIDE, INDEX),
    "lines": (),
    "probe": (),
    "solve": (),
    "check": (),
    "count": (number_field(1, 1000),),
    "solution": (number_field(1, 100),),
    "common": (number_field(2, 1000),),
    "turn": (),
    "mirror": (),
}

# Commands that can be taken back by `undo`.
STEPS = {"set", "clear", "enter", "lines", "probe", "solve", "turn", "mirror"}


def parse_clues(text):
    """Parse the text after `columns` or `rows` into a list of clues."""
    if not text.strip(" "):
        raise CommandError("wrong number of fields")
    groups = [part.split() for part in text.split(",")]
    for word in (w for group in groups for w in group):
        match = re.match(r"([0-9]+)([abc]?)\Z", word)
        if (not match or int(match.group(1)) > MAX_SIZE
                or (match.group(2) and int(match.group(1)) == 0)):
            raise CommandError("bad field %s" % word)
    clues = []
    for number, group in enumerate(groups, 1):
        if not group:
            raise CommandError("clue %d is empty" % number)
        items = []
        for word in group:
            digits = word.rstrip("abc")
            colour = SYMBOLS.index(word[len(digits):] or "X")
            items.append((int(digits), colour))
        if any(length == 0 for length, _ in items):
            if len(items) > 1:
                raise CommandError("clue %d has a 0 too many" % number)
            items = []
        clues.append(tuple(items))
    return clues


class Session:
    def __init__(self):
        self.output = []
        self.puzzle = None
        self.history = []

    def emit(self, line):
        self.output.append(line)

    def start(self, puzzle):
        """Take a new or newly clued puzzle; older steps are forgotten."""
        self.puzzle = puzzle
        self.history = []

    def execute(self, command, fields):
        """Execute a command other than `columns`, `rows` and `picture`."""
        parsers = FORMS[command]
        if len(fields) != len(parsers):
            raise CommandError("wrong number of fields")
        values = []
        for text, parser in zip(fields, parsers):
            value = parser(text)
            if value is None:
                raise CommandError("bad field %s" % text)
            values.append(value)
        if command != "puzzle":
            if self.puzzle is None:
                raise CommandError("no puzzle")
            if not self.puzzle.has_clues:
                raise CommandError("clues are missing")
        before = self.puzzle.copy() if command in STEPS else None
        getattr(self, "cmd_" + command)(*values)
        if before is not None:
            self.history.append(before)

    # -- making puzzles ------------------------------------------------------

    def cmd_puzzle(self, width, height):
        self.start(Puzzle(width, height))

    def clues_command(self, command, text):
        clues = parse_clues(text)
        puzzle = self.puzzle
        if puzzle is None:
            raise CommandError("no puzzle")
        count, room = puzzle.width, puzzle.height
        if command == "rows":
            count, room = room, count
        if len(clues) != count:
            raise CommandError("%d clues instead of %d" % (len(clues), count))
        for number, clue in enumerate(clues, 1):
            if cells_needed(clue) > room:
                raise CommandError("clue %d needs %d cells"
                                   % (number, cells_needed(clue)))
        updated = puzzle.copy()
        setattr(updated, command, clues)
        updated.clear()
        self.start(updated)

    def picture_command(self, number, fields, body, ended):
        """`body` is [(line number, stripped text)] of the block."""
        if fields:
            raise CommandError("wrong number of fields")
        if not ended:
            raise CommandError("picture without end")
        if not body:
            raise CommandError("picture is empty")
        width = len(body[0][1])
        for line, text in body:
            if not re.match(r"[.Xabc]{1,%d}\Z" % MAX_SIZE, text):
                raise CommandError("bad row %s" % text, line)
            if len(text) != width:
                raise CommandError("row has %d cells instead of %d"
                                   % (len(text), width), line)
        if len(body) > MAX_SIZE:
            raise CommandError("more than 25 rows")
        picture = [[bit_of(symbol) for symbol in text] for _, text in body]
        self.start(Puzzle(width, len(picture),
                          [clue_of(column) for column in zip(*picture)],
                          [clue_of(row) for row in picture]))

    # -- showing -------------------------------------------------------------

    def cmd_clues(self):
        self.emit("columns " + ", ".join(map(clue_text, self.puzzle.columns)))
        self.emit("rows " + ", ".join(map(clue_text, self.puzzle.rows)))

    def cmd_show(self):
        puzzle = self.puzzle
        columns = [clue_text(c).split() for c in puzzle.columns]
        rows = [clue_text(c) for c in puzzle.rows]
        width = max(len(item) for column in columns for item in column)
        height = max(map(len, columns))
        margin = max(map(len, rows))

        def emit(start, entries):
            text = " ".join(entry.rjust(width) for entry in entries)
            self.emit((start + text).rstrip())

        padded = [[""] * (height - len(c)) + c for c in columns]
        for level in range(height):
            emit(" " * (margin + 2), [column[level] for column in padded])
        for row, clue in enumerate(rows):
            emit(clue.rjust(margin) + " |",
                 [symbol_of(m) for m in puzzle.cells(row)])

    # -- changing cells ------------------------------------------------------

    def need_line(self, side, number):
        size = self.puzzle.height if side == "row" else self.puzzle.width
        if number > size:
            raise CommandError("no %s %d" % (side, number))
        return self.puzzle.line_number(side, number - 1)

    def cmd_set(self, row, column, symbol):
        self.need_line("row", row)
        self.need_line("column", column)
        puzzle = self.puzzle
        if symbol == "?":
            mask = UNKNOWN
        else:
            if SYMBOLS.index(symbol) not in puzzle.values():
                raise CommandError("no %s in this puzzle" % symbol)
            mask = bit_of(symbol)
        puzzle.grid[(row - 1) * puzzle.width + column - 1] = mask

    def cmd_clear(self):
        self.puzzle.clear()

    def cmd_undo(self, steps):
        if steps > len(self.history):
            raise CommandError("only %d steps to take back"
                               % len(self.history))
        self.puzzle = self.history[-steps]
        del self.history[-steps:]

    def cmd_turn(self):
        self.puzzle.turn()

    def cmd_mirror(self):
        self.puzzle.mirror()

    # -- solving -------------------------------------------------------------

    def cmd_line(self, side, number):
        line = self.need_line(side, number)
        ways, possible = self.puzzle.solve(line)
        text = "%s %d, %s: %s, %d ways" % (
            side, number, clue_text(self.puzzle.clue(line)),
            symbols_of(self.puzzle.cells(line)), ways)
        if ways:
            text += ", sure " + symbols_of(possible)
        self.emit(text)

    def cmd_enter(self, side, number):
        line = self.need_line(side, number)
        new = enter_line(self.puzzle, line)
        if new is None:
            raise CommandError("no way for %s %d" % (side, number))
        self.emit("%d new cells" % new)

    def cmd_lines(self):
        """Also used by `solve`; returns False if there is no way."""
        new, rounds, failed = solve_by_lines(self.puzzle)
        text = "%d new cells in %d rounds" % (new, rounds)
        if failed is not None:
            text += ", no way for " + self.puzzle.line_name(failed)
        self.emit(text)
        return failed is None

    def try_cells(self):
        """One probe. Returns the number of values of the cell found."""
        found = probe(self.puzzle)
        if found is None:
            return None
        index, possible = found
        row, column = divmod(index, self.puzzle.width)
        where = "at row %d, column %d" % (row + 1, column + 1)
        if possible:
            self.puzzle.grid[index] = possible[0]
            self.emit("only %s is possible %s"
                      % (symbol_of(possible[0]), where))
        else:
            self.emit("nothing is possible " + where)
        return len(possible)

    def cmd_probe(self):
        if self.try_cells() is None:
            self.emit("trying shows nothing")

    def cmd_solve(self):
        while True:
            if not self.cmd_lines():
                self.emit("no solution")
                return
            if not self.puzzle.unknown_count():
                self.emit("solved")
                return
            found = self.try_cells()
            if found == 0:
                self.emit("no solution")
                return
            if found is None:
                self.emit("stuck with %d unknown cells"
                          % self.puzzle.unknown_count())
                return

    def cmd_check(self):
        puzzle = self.puzzle
        failed = [puzzle.line_name(line)
                  for line in range(puzzle.line_count())
                  if not puzzle.solve(line)[0]]
        if failed:
            self.emit("no way for " + ", ".join(failed))
        elif puzzle.unknown_count():
            self.emit("%d unknown cells" % puzzle.unknown_count())
        else:
            self.emit("solved")

    def emit_grid(self, grid):
        width = self.puzzle.width
        for start in range(0, len(grid), width):
            self.emit(symbols_of(grid[start:start + width]))

    def cmd_count(self, limit):
        found = sum(1 for _ in zip(range(limit + 1), solutions(self.puzzle)))
        if found > limit:
            self.emit("more than %d solutions" % limit)
        else:
            self.emit("%d solutions" % found)

    def cmd_solution(self, number):
        found = first_solutions(self.puzzle, number)
        if len(found) < number:
            raise CommandError("only %d solutions" % len(found))
        self.emit_grid(found[-1])

    def cmd_common(self, limit):
        found = first_solutions(self.puzzle, limit + 1)
        if not found:
            raise CommandError("no solution")
        if len(found) > limit:
            raise CommandError("more than %d solutions" % limit)
        self.emit_grid([values[0] if len(set(values)) == 1 else UNKNOWN
                        for values in zip(*found)])


def is_ignored(text):
    return not text or text.startswith("#")


def run(source):
    """Execute all commands of the input and return the output lines."""
    session = Session()
    lines = [line.strip(" ") for line in source.split("\n")]
    index = 0
    while index < len(lines):
        text = lines[index]
        number = index + 1
        index += 1
        if is_ignored(text):
            continue
        command, *fields = text.split()
        try:
            if command == "picture":
                body, ended = [], False
                while index < len(lines) and not ended:
                    row = lines[index]
                    index += 1
                    if row == "end":
                        ended = True
                    elif not is_ignored(row):
                        body.append((index, row))
                session.picture_command(number, fields, body, ended)
            elif command in ("columns", "rows"):
                session.clues_command(command, text[len(command):])
            elif command in FORMS:
                session.execute(command, fields)
            else:
                raise CommandError("unknown command %s" % command)
        except CommandError as error:
            session.emit("line %d: %s" % (error.line or number, error))
    return session.output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
