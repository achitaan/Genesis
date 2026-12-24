"""Play and plan a game of falling blocks."""

import re
import sys
from collections import deque, namedtuple
from functools import lru_cache

EMPTY = "."


class CommandError(Exception):
    """An error that is reported for the line at fault."""


# ---------------------------------------------------------------- shapes

class Turn:
    """A shape as it lies in one of its four turns.

    Rows and columns of the box are counted from 0, the rows from the bottom.
    """

    def __init__(self, rows):
        self.rows = rows  # as written, the top one first
        self.height = len(rows)
        self.width = len(rows[0])
        self.cells = [(r, c) for r, row in enumerate(reversed(rows))
                      for c, char in enumerate(row) if char == "#"]
        columns = [[r for r, c in self.cells if c == column]
                   for column in range(self.width)]
        # For every column its lowest cell and the row above its highest one.
        self.profile = [(min(column), max(column) + 1) for column in columns]
        self.row_sizes = [row.count("#") for row in reversed(rows)]

    def clockwise(self):
        return Turn(tuple("".join(column) for column in zip(*reversed(self.rows))))


class Shape:
    def __init__(self, rows):
        turns = [Turn(tuple(rows))]
        while len(turns) < 4:
            turns.append(turns[-1].clockwise())
        self.turns = turns
        looks = [turn.rows for turn in turns]
        # For every turn the lowest turn that looks the same.
        self.lowest_alike = [looks.index(rows) for rows in looks]

    def different_turns(self):
        """The (number, turn) pairs without those that look like lower ones."""
        return [(number, turn) for number, turn in enumerate(self.turns)
                if self.lowest_alike[number] == number]


def check_shape(rows):
    left = [row[0] for row in rows]
    right = [row[-1] for row in rows]
    if any("#" not in edge for edge in (rows[0], rows[-1], left, right)):
        raise CommandError("shape has an empty edge")
    cells = {(r, c) for r, row in enumerate(rows)
             for c, char in enumerate(row) if char == "#"}
    waiting = [cells.pop()]
    while waiting:
        r, c = waiting.pop()
        for cell in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if cell in cells:
                cells.remove(cell)
                waiting.append(cell)
    if cells:
        raise CommandError("shape is in pieces")


FIRST_SHAPES = {
    "I": ["####"],
    "O": ["##", "##"],
    "T": [".#.", "###"],
    "S": [".##", "##."],
    "Z": ["##.", ".##"],
    "J": ["#..", "###"],
    "L": ["..#", "###"],
}


# ---------------------------------------------------------------- the grid
#
# A grid is a tuple of strings of equal length, the lowest row first.

def heights_of(grid):
    """For every column the number of its highest row that is not empty."""
    heights = [0] * len(grid[0])
    for number, row in enumerate(grid, 1):
        for column, char in enumerate(row):
            if char != EMPTY:
                heights[column] = number
    return heights


def count_filled(grid):
    return sum(len(row) - row.count(EMPTY) for row in grid)


def bumps_of(heights):
    return sum(abs(a - b) for a, b in zip(heights, heights[1:]))


def fits(grid, turn, bottom, left):
    if bottom < 0 or bottom + turn.height > len(grid):
        return False
    if left < 0 or left + turn.width > len(grid[0]):
        return False
    return all(grid[bottom + r][left + c] == EMPTY for r, c in turn.cells)


def landing_row(heights, turn, left):
    """The row of the box after a fall from high above the board."""
    return max(heights[left + c] - low
               for c, (low, _) in enumerate(turn.profile))


def with_shape(grid, letter, turn, bottom, left):
    rows = [list(row) for row in grid]
    for r, c in turn.cells:
        rows[bottom + r][left + c] = letter
    return tuple("".join(row) for row in rows)


def spread(cells, filled):
    """Extend cells sideways as far as the filled ones go (bit masks)."""
    while True:
        wider = (cells | cells << 1 | cells >> 1) & filled
        if wider == cells:
            return cells
        cells = wider


def resting_cells(masks):
    """The cells of all groups that rest, as one bit mask for every row.

    Cells directly above each other always belong to the same group, so that
    a group can only rest on row 1.
    """
    resting = [0] * len(masks)
    resting[0] = masks[0]
    waiting = [0]
    while waiting:
        row = waiting.pop()
        for other in (row - 1, row + 1):
            if 0 <= other < len(masks):
                seeds = resting[row] & masks[other] & ~resting[other]
                if seeds:
                    resting[other] = spread(resting[other] | seeds, masks[other])
                    waiting.append(other)
    return resting


def let_groups_fall(grid):
    """Move the groups that do not rest down until all of them rest."""
    width = len(grid[0])
    rows = [list(row) for row in grid]
    masks = [sum(1 << c for c in range(width) if row[c] != EMPTY) for row in rows]
    while True:
        resting = resting_cells(masks)
        if resting == masks:
            return tuple("".join(row) for row in rows)
        falling = [mask & ~rest for mask, rest in zip(masks, resting)]
        # Row 1 always rests; going up, the target cells are already free.
        for r in range(1, len(rows)):
            if falling[r]:
                for c in range(width):
                    if falling[r] >> c & 1:
                        rows[r - 1][c] = rows[r][c]
                        rows[r][c] = EMPTY
        masks = [rest | above for rest, above in zip(resting, falling[1:] + [0])]


@lru_cache(maxsize=20000)
def clear_rows(grid, sticky):
    """Remove full rows, round by round; gives grid, rows and points."""
    blank = EMPTY * len(grid[0])
    removed = points = 0
    turn = 0
    while True:
        full = sum(EMPTY not in row for row in grid)
        if not full:
            return grid, removed, points
        turn += 1
        removed += full
        points += full * full * turn
        if sticky:
            grid = let_groups_fall(tuple(row if EMPTY in row else blank
                                         for row in grid))
        else:
            grid = tuple(row for row in grid if EMPTY in row) + (blank,) * full


# ---------------------------------------------------------------- the game

# What undo brings back: the grid and the sums since board or fill.
State = namedtuple("State", "grid pieces rows points")

# Where a shape is while it is played; top and left are those of its box.
Position = namedtuple("Position", "turn top left")


class Board:
    def __init__(self, width, height, sticky):
        self.width = width
        self.height = height
        self.sticky = sticky
        self.restart((EMPTY * width,) * height)

    def restart(self, grid):
        self.state = State(grid, 0, 0, 0)
        self.history = []

    @property
    def grid(self):
        return self.state.grid

    def land(self, letter, shape, number, bottom, left):
        """Put the shape on the board and return the line to print."""
        grid = with_shape(self.grid, letter, shape.turns[number], bottom, left)
        grid, rows, points = clear_rows(grid, self.sticky)
        old = self.state
        self.history.append(old)
        self.state = State(grid, old.pieces + 1, old.rows + rows,
                           old.points + points)
        text = "%s turn %d lands at row %d, column %d" % (
            letter, number, bottom + 1, left + 1)
        if rows:
            text += ", %d rows, %d points" % (rows, points)
        return text

    def undo(self, count):
        if count > len(self.history):
            raise CommandError("only %d pieces to take back" % len(self.history))
        self.state = self.history[-count]
        del self.history[-count:]

    # ------------------------------------------------ moving a shape

    def start(self, shape):
        """The position in which a played shape appears."""
        turn = shape.turns[0]
        position = Position(0, self.height, (self.width - turn.width) // 2)
        if not self.has_room(shape, position):
            raise CommandError("no room")
        return position

    def has_room(self, shape, position):
        turn = shape.turns[position.turn]
        return fits(self.grid, turn, position.top - turn.height, position.left)

    def move(self, shape, position, key):
        """The position after the key, or None if the shape cannot move."""
        number, top, left = position
        if key == "d":
            choices = [Position(number, top - 1, left)]
        elif key == "l":
            choices = [Position(number, top, left - 1)]
        elif key == "r":
            choices = [Position(number, top, left + 1)]
        else:
            number = (number + (1 if key == "t" else 3)) % 4
            choices = [Position(number, top, left + shift) for shift in (0, -1, 1)]
        for choice in choices:
            if self.has_room(shape, choice):
                return choice
        return None

    def fall(self, shape, position):
        """The position after falling straight down as far as possible."""
        while True:
            lower = self.move(shape, position, "d")
            if lower is None:
                return position
            position = lower

    def reachable(self, shape):
        """Yields every position that keys can reach with the fewest keys to
        it, and of these the first ones in ASCII order; the positions come
        in the order of the number of keys, then in ASCII order."""
        start = self.start(shape)
        seen = {start}
        waiting = deque([(start, "")])
        while waiting:
            position, keys = waiting.popleft()
            yield position, keys
            for key in "dlrtu":
                following = self.move(shape, position, key)
                if following is not None and following not in seen:
                    seen.add(following)
                    waiting.append((following, keys + key))


# ---------------------------------------------------------------- planning

class Planner:
    """Finds the best way to drop some shapes one after the other."""

    def __init__(self, board, shapes):
        self.board = board
        self.shapes = shapes
        self.known = {}

    def best(self, grid, index=0):
        """The greatest value from here on and its (turn, column) pairs, or
        None if there is no way."""
        key = grid, index
        if key not in self.known:
            self.known[key] = self.search(grid, index)
        return self.known[key]

    def search(self, grid, index):
        best = None
        heights = heights_of(grid)
        filled = count_filled(grid)
        last = index == len(self.shapes) - 1
        for number, turn in self.shapes[index].different_turns():
            for left in range(self.board.width - turn.width + 1):
                bottom = landing_row(heights, turn, left)
                if bottom + turn.height > self.board.height:
                    continue
                fills_row = any(grid[bottom + r].count(EMPTY) == size
                                for r, size in enumerate(turn.row_sizes))
                if last and not fills_row:
                    # By far the most frequent case: no need for the grid.
                    after = heights[:]
                    for c, (_, high) in enumerate(turn.profile, left):
                        after[c] = bottom + high
                    value = self.rate(after, filled + len(turn.cells))
                    moves = ()
                else:
                    result = self.drop(grid, index, turn, bottom, left)
                    if result is None:
                        continue
                    value, moves = result
                if best is None or value > best[0]:
                    best = value, ((number, left),) + moves
        return best

    def drop(self, grid, index, turn, bottom, left):
        # The letters have no influence on the value; one for all shapes
        # makes more of the grids equal.
        after = with_shape(grid, "X", turn, bottom, left)
        after, _, points = clear_rows(after, self.board.sticky)
        if index == len(self.shapes) - 1:
            return 10 * points + self.rate(heights_of(after), count_filled(after)), ()
        result = self.best(after, index + 1)
        if result is None:
            return None
        return 10 * points + result[0], result[1]

    @staticmethod
    def rate(heights, filled):
        total = sum(heights)
        return -4 * (total - filled) - total - bumps_of(heights)


# ---------------------------------------------------------------- fields

def number_from(low, high):
    def read(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return read


def text_like(pattern):
    def read(field):
        return field if re.fullmatch(pattern, field) else None
    return read


LETTER = text_like("[A-Z]")
TURN = number_from(0, 3)
ROW = number_from(1, 24)
COLUMN = number_from(1, 12)
SHAPE_ROW = text_like("[#.]{1,4}")


def read_fields(fields, readers):
    values = []
    for field, read in zip(fields, readers):
        value = read(field)
        if read is SHAPE_ROW and len(field) != len(fields[1]):
            value = None  # all rows are as long as the first one
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    return values


# ---------------------------------------------------------------- commands

class Game:
    """The board, the shapes and the commands; every command returns the
    lines to print."""

    def __init__(self):
        self.board = None
        self.shapes = {letter: Shape(rows) for letter, rows in FIRST_SHAPES.items()}

    def shape(self, letter):
        if letter not in self.shapes:
            raise CommandError("unknown shape %s" % letter)
        return self.shapes[letter]

    def do_board(self, width, height, mode):
        self.board = Board(width, height, mode == "sticky")
        return []

    def do_fill(self, number, text):
        board = self.board
        if number > board.height:
            raise CommandError("no row %d" % number)
        if len(text) != board.width:
            raise CommandError("row needs %d characters" % board.width)
        if EMPTY not in text:
            raise CommandError("row would be full")
        board.restart(board.grid[:number - 1] + (text,) + board.grid[number:])
        return []

    def do_shape(self, letter, *rows):
        check_shape(rows)
        self.shapes[letter] = Shape(rows)
        return []

    def do_turns(self, letter):
        lines = []
        for number, turn in self.shape(letter).different_turns():
            lines.append("turn %d" % number)
            lines.extend(turn.rows)
        return lines

    def do_drop(self, letter, number, column):
        shape = self.shape(letter)
        turn = shape.turns[number]
        board = self.board
        left = column - 1
        if left + turn.width > board.width:
            raise CommandError("column %d does not fit" % column)
        bottom = landing_row(heights_of(board.grid), turn, left)
        if bottom + turn.height > board.height:
            raise CommandError("no room")
        return [board.land(letter, shape, number, bottom, left)]

    def do_play(self, letter, keys):
        shape = self.shape(letter)
        board = self.board
        position = board.start(shape)
        for key in keys.strip("-"):
            following = board.move(shape, position, key)
            if following is not None:
                position = following
            elif key == "d":
                break
        number, top, left = board.fall(shape, position)
        bottom = top - shape.turns[number].height
        return [board.land(letter, shape, number, bottom, left)]

    def do_show(self):
        grid = self.board.grid
        highest = max(heights_of(grid))
        if not highest:
            return ["empty board"]
        return ["|%s|" % row for row in reversed(grid[:highest])]

    def do_stats(self):
        state = self.board.state
        heights = heights_of(state.grid)
        return ["heights " + " ".join(map(str, heights)),
                "holes %d, bumps %d, pieces %d, rows %d, points %d" % (
                    sum(heights) - count_filled(state.grid), bumps_of(heights),
                    state.pieces, state.rows, state.points)]

    def do_undo(self, count):
        self.board.undo(count)
        return []

    def do_plan(self, letters):
        shapes = [self.shape(letter) for letter in letters]
        result = Planner(self.board, shapes).best(self.board.grid)
        if result is None:
            raise CommandError("no room")
        value, moves = result
        drops = ["%s %d %d" % (letter, number, left + 1)
                 for letter, (number, left) in zip(letters, moves)]
        return ["plan: %s, value %d" % (", ".join(drops), value)]

    def do_places(self, letter):
        shape = self.shape(letter)
        board = self.board
        # Turns that look the same cover the same cells.
        landings = set()
        for position, _ in board.reachable(shape):
            if board.move(shape, position, "d") is None:
                number, top, left = position
                landings.add((shape.lowest_alike[number],
                              top - shape.turns[number].height, left))
        heights = heights_of(board.grid)
        covered = sum(landing_row(heights, shape.turns[number], left) != bottom
                      for number, bottom, left in landings)
        return ["%d places, %d covered" % (len(landings), covered)]

    def do_route(self, letter, number, row, column):
        shape = self.shape(letter)
        board = self.board
        goal = Position(number, row - 1 + shape.turns[number].height, column - 1)
        for position, keys in board.reachable(shape):
            if (position.turn == goal.turn and position.left == goal.left
                    and board.fall(shape, position) == goal):
                return ["keys %s" % (keys or "-")]
        raise CommandError("cannot be reached")


Command = namedtuple("Command", "run readers least needs_board")


def command(run, *readers, least=None, needs_board=True):
    return Command(run, readers, len(readers) if least is None else least,
                   needs_board)


COMMANDS = {
    "board": command(Game.do_board, number_from(4, 12), number_from(4, 24),
                     text_like("plain|sticky"), needs_board=False),
    "fill": command(Game.do_fill, ROW, text_like("[.A-Z]+")),
    "shape": command(Game.do_shape, LETTER, *[SHAPE_ROW] * 4, least=2,
                     needs_board=False),
    "turns": command(Game.do_turns, LETTER, needs_board=False),
    "drop": command(Game.do_drop, LETTER, TURN, COLUMN),
    "play": command(Game.do_play, LETTER, text_like("[dlrtu]+|-")),
    "show": command(Game.do_show),
    "stats": command(Game.do_stats),
    "undo": command(Game.do_undo, number_from(1, 99)),
    "plan": command(Game.do_plan, text_like("[A-Z]{1,3}")),
    "places": command(Game.do_places, LETTER),
    "route": command(Game.do_route, LETTER, TURN, ROW, COLUMN),
}


def execute(line, game):
    """Run the command in the line and return the lines to print."""
    word, *fields = line.split()
    if word not in COMMANDS:
        raise CommandError("unknown command %s" % word)
    chosen = COMMANDS[word]
    if not chosen.least <= len(fields) <= len(chosen.readers):
        raise CommandError("wrong number of fields")
    values = read_fields(fields, chosen.readers)
    if chosen.needs_board and game.board is None:
        raise CommandError("no board")
    return chosen.run(game, *values)


def main():
    game = Game()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, game)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
