"""Play and plan a game of falling blocks.

A set of cells of the board is one integer, a "mask", with one bit per cell.
Every row takes W + 1 bits; the additional bit at its right is always 0 on
the board, so that cells moved sideways never come into another row.  Rows and
columns are counted from 0 inside the program, only the input and the output
count them from 1.
"""

import re
import sys
from collections import deque


class CommandError(Exception):
    """An error in the input; its text is the message to print."""


# ----------------------------------------------------------------- shapes

class Turn:
    """A shape as it lies in one of its four turns."""

    def __init__(self, rows):
        self.rows = rows                    # the top one first
        self.height = len(rows)
        self.width = len(rows[0])
        self.cells = [(row, column)
                      for row, text in enumerate(reversed(rows))
                      for column, sign in enumerate(text) if sign == "#"]

    def clockwise(self):
        return Turn(tuple("".join(column)
                          for column in zip(*reversed(self.rows))))


def all_turns(rows):
    turns = [Turn(tuple(rows))]
    while len(turns) < 4:
        turns.append(turns[-1].clockwise())
    return turns


def different_turns(turns):
    """The numbers of the turns that look different from all lower ones."""
    looks = [turn.rows for turn in turns]
    return [number for number, look in enumerate(looks)
            if look not in looks[:number]]


def is_connected(cells):
    cells = set(cells)
    waiting = [cells.pop()]
    while waiting:
        row, column = waiting.pop()
        for near in ((row + 1, column), (row - 1, column),
                     (row, column + 1), (row, column - 1)):
            if near in cells:
                cells.remove(near)
                waiting.append(near)
    return not cells


FIRST_SHAPES = {
    "I": "####",
    "O": "## ##",
    "T": ".#. ###",
    "S": ".## ##.",
    "Z": "##. .##",
    "J": "#.. ###",
    "L": "..# ###",
}


# --------------------------------------------------------------- geometry

class Grid:
    """The size of a board and the rules for cells that move in it.

    A grid holds no cells itself: occupied cells are given to its methods as
    masks, so that the planner can try drops without changing the game.
    """

    def __init__(self, width, height, sticky):
        self.width = width
        self.height = height
        self.sticky = sticky
        self.stride = width + 1
        self.row_mask = (1 << width) - 1
        self.first_column = sum(1 << (row * self.stride)
                                for row in range(height))
        self.guards = self.first_column << width
        self.inner_borders = self.first_column * (self.row_mask >> 1)

    def cell(self, row, column):
        return 1 << (row * self.stride + column)

    def shape_mask(self, turn, row, column):
        """The cells of a shape whose box begins at this place."""
        mask = 0
        for shape_row, shape_column in turn.cells:
            mask |= self.cell(shape_row, shape_column)
        return mask << (row * self.stride + column)

    def fits(self, occupied, turn, row, column):
        return (0 <= row <= self.height - turn.height
                and 0 <= column <= self.width - turn.width
                and not self.shape_mask(turn, row, column) & occupied)

    def fall(self, occupied, mask, row):
        """Let a mask with its lowest cells in this row fall straight down.

        Return the mask and the row where it can fall no further.
        """
        while row > 0 and not (mask >> self.stride) & occupied:
            mask >>= self.stride
            row -= 1
        return mask, row

    def drop(self, occupied, mask, turn):
        """Drop a mask, given in row 0, from high above the board.

        Return the mask and the row where it lands, or None if it does not
        have room there.
        """
        mask, row = self.fall(occupied, mask << (self.height * self.stride),
                              self.height)
        if row + turn.height > self.height:
            return None
        return mask, row

    def full_rows(self, occupied):
        """The numbers of the full rows."""
        # Adding 1 to every row carries into its guard bit if it is full.
        carried = (occupied + self.first_column) & self.guards
        if not carried:
            return []
        return [row for row in range(self.height)
                if carried >> (row * self.stride + self.width) & 1]

    def clear(self, planes):
        """Remove full rows, round after round, and let the others come down.

        The planes are masks of different cells of the board; they are moved
        together.  Return the new planes, the number of rows and the points.
        """
        rows = points = 0
        round_number = 1
        full = self.full_rows(sum(planes))
        while full:
            rows += len(full)
            points += len(full) ** 2 * round_number
            if not self.sticky:
                return self.close_rows(planes, full), rows, points
            for row in full:
                kept = ~(self.row_mask << (row * self.stride))
                planes = [plane & kept for plane in planes]
            planes = self.settle(planes)
            round_number += 1
            full = self.full_rows(sum(planes))
        return planes, rows, points

    def close_rows(self, planes, removed):
        for row in reversed(removed):
            start = row * self.stride
            below = (1 << start) - 1
            planes = [plane & below
                      | (plane >> (start + self.stride)) << start
                      for plane in planes]
        return planes

    def settle(self, planes):
        """Move groups down until all of them rest.

        A cell directly above another one belongs to the same group, so a
        group can rest only by a cell of its own in the lowest row.
        """
        while True:
            occupied = sum(planes)
            floating = occupied & ~self.connected(
                occupied & self.row_mask, occupied)
            if not floating:
                return planes
            planes = [plane & ~floating
                      | (plane & floating) >> self.stride
                      for plane in planes]

    def connected(self, start, occupied):
        """All occupied cells that hang together with those of start."""
        found, grown = 0, start
        while grown != found:
            found = grown
            grown |= (found << 1 | found >> 1 | found << self.stride
                      | found >> self.stride) & occupied
        return found

    def measures(self, occupied):
        """The number of holes, the sum of the heights, and the bumps."""
        covered = self.covered(occupied)
        # In every row, a border between a covered and an uncovered cell adds
        # one to the difference of the heights of the two columns.
        borders = (covered ^ covered >> 1) & self.inner_borders
        return ((covered & ~occupied).bit_count(), covered.bit_count(),
                borders.bit_count())

    def covered(self, occupied):
        """All cells that are occupied or below an occupied one."""
        rows = 1
        while rows < self.height:
            occupied |= occupied >> (rows * self.stride)
            rows *= 2
        return occupied

    def heights(self, occupied):
        covered = self.covered(occupied)
        return [(covered >> column & self.first_column).bit_count()
                for column in range(self.width)]


# ------------------------------------------------------------------- game

class Board:
    """A board with its letters, its counters and the landings to undo."""

    def __init__(self, width, height, sticky):
        self.grid = Grid(width, height, sticky)
        self.planes = {}                    # letter: mask of its cells
        self.restart()

    def restart(self):
        """Begin to count anew, with the cells as they are."""
        self.rows = 0
        self.points = 0
        self.history = []                   # (planes, rows, points) before

    @property
    def occupied(self):
        return sum(self.planes.values())

    def fill(self, row, text):
        kept = ~(self.grid.row_mask << (row * self.grid.stride))
        self.planes = {letter: plane & kept
                       for letter, plane in self.planes.items()}
        for column, letter in enumerate(text):
            if letter != ".":
                self.planes[letter] = (self.planes.get(letter, 0)
                                       | self.grid.cell(row, column))
        self.restart()

    def land(self, letter, mask):
        """Put a landed shape on the board; return (rows, points) for it."""
        self.history.append((self.planes, self.rows, self.points))
        planes = dict(self.planes)
        planes[letter] = planes.get(letter, 0) | mask
        cleared, rows, points = self.grid.clear(list(planes.values()))
        self.planes = dict(zip(planes, cleared))
        self.rows += rows
        self.points += points
        return rows, points

    def undo(self, count):
        self.planes, self.rows, self.points = self.history[-count]
        del self.history[-count:]

    def lines(self):
        """The rows as text from the highest one that is not empty."""
        height = max(self.grid.heights(self.occupied))
        result = []
        for row in reversed(range(height)):
            text = ["."] * self.grid.width
            for letter, plane in self.planes.items():
                for column in range(self.grid.width):
                    if plane & self.grid.cell(row, column):
                        text[column] = letter
            result.append("".join(text))
        return result


class Flight:
    """A shape that is moved by keys; a state is (turn, row, column)."""

    KEYS = "dlrtu"                          # in ASCII order

    def __init__(self, grid, occupied, turns):
        self.grid = grid
        self.occupied = occupied
        self.turns = turns
        self.start = (0, grid.height - turns[0].height,
                      (grid.width - turns[0].width) // 2)

    def fits(self, state):
        number, row, column = state
        return self.grid.fits(self.occupied, self.turns[number], row, column)

    def press(self, state, key):
        """The state after a key, or None if the shape lands by it."""
        number, row, column = state
        if key == "d":
            lower = (number, row - 1, column)
            return lower if self.fits(lower) else None
        if key in "lr":
            tries = [(number, row, column + (1 if key == "r" else -1))]
        else:
            turned = (number + (1 if key == "t" else -1)) % 4
            row += self.turns[number].height - self.turns[turned].height
            tries = [(turned, row, column + shift) for shift in (0, -1, 1)]
        for changed in tries:
            if self.fits(changed):
                return changed
        return state

    def mask(self, state):
        number, row, column = state
        return self.grid.shape_mask(self.turns[number], row, column)

    def landing(self, state):
        """The state in which the shape lands without any more keys."""
        number, row, column = state
        _, row = self.grid.fall(self.occupied, self.mask(state), row)
        return number, row, column

    def play(self, keys):
        """The state in which the shape lands after these keys."""
        state = self.start
        for key in keys:
            changed = self.press(state, key)
            if changed is None:
                break
            state = changed
        return self.landing(state)

    def reachable(self):
        """Yield (state, shortest keys) for all states that can be reached.

        They come in the order of the length of the keys, then in ASCII order.
        """
        seen = {self.start}
        waiting = deque([(self.start, "")])
        while waiting:
            state, keys = waiting.popleft()
            yield state, keys
            for key in self.KEYS:
                changed = self.press(state, key)
                if changed is not None and changed not in seen:
                    seen.add(changed)
                    waiting.append((changed, keys + key))


class Planner:
    """Looks for the best way to drop several shapes one after the other."""

    def __init__(self, grid, shapes, letters):
        self.grid = grid
        self.letters = letters
        self.known = {}
        self.choices = {letter: self.all_choices(shapes[letter])
                        for letter in letters}

    def all_choices(self, turns):
        """(turn number, column, turn, mask in row 0), the preferred first."""
        return [(number, column, turns[number],
                 self.grid.shape_mask(turns[number], 0, column))
                for number in different_turns(turns)
                for column in range(self.grid.width - turns[number].width + 1)]

    def best(self, occupied, step=0):
        """The best (value, list of (letter, turn, column)) from this step on.

        None if there is no room.
        """
        if step == len(self.letters):
            holes, heights, bumps = self.grid.measures(occupied)
            return -4 * holes - heights - bumps, ()
        key = (occupied, step)
        if key not in self.known:
            self.known[key] = self.search(occupied, step)
        return self.known[key]

    def search(self, occupied, step):
        best = None
        letter = self.letters[step]
        for number, column, turn, mask in self.choices[letter]:
            landed = self.grid.drop(occupied, mask, turn)
            if landed is None:
                continue
            (after,), _, points = self.grid.clear([occupied | landed[0]])
            rest = self.best(after, step + 1)
            if rest is None:
                continue
            value = 10 * points + rest[0]
            if best is None or value > best[0]:
                best = value, ((letter, number, column),) + rest[1]
        return best


# ----------------------------------------------------------------- fields

def number_field(low, high):
    def convert(text):
        if re.fullmatch("[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        return None
    return convert


def text_field(pattern):
    def convert(text):
        return text if re.fullmatch(pattern, text) else None
    return convert


LETTER = text_field("[A-Z]")
TURN = number_field(0, 3)
ROW = number_field(1, 24)
COLUMN = number_field(1, 12)
SHAPE_ROW = text_field("[#.]{1,4}")


def convert_fields(fields, converters):
    values = []
    for field, convert in zip(fields, converters):
        value = convert(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return values


# --------------------------------------------------------------- commands

class Game:
    """The state between the commands; every do_ method is one command and
    returns the lines to print."""

    def __init__(self):
        self.board = None
        self.shapes = {letter: all_turns(rows.split())
                       for letter, rows in FIRST_SHAPES.items()}

    # -- helpers

    def start_flight(self, letter):
        flight = Flight(self.board.grid, self.board.occupied,
                        self.shapes[letter])
        if not flight.fits(flight.start):
            raise CommandError("no room")
        return flight

    def land(self, letter, number, row, column, mask):
        text = "%s turn %d lands at row %d, column %d" % (
            letter, number, row + 1, column + 1)
        rows, points = self.board.land(letter, mask)
        if rows:
            text += ", %d rows, %d points" % (rows, points)
        return [text]

    # -- setting up

    def do_board(self, width, height, mode):
        self.board = Board(width, height, mode == "sticky")
        return []

    def do_fill(self, row, text):
        grid = self.board.grid
        if row > grid.height:
            raise CommandError("no row %d" % row)
        if len(text) != grid.width:
            raise CommandError("row needs %d characters" % grid.width)
        if "." not in text:
            raise CommandError("row would be full")
        self.board.fill(row - 1, text)
        return []

    def do_shape(self, letter, *rows):
        columns = ["".join(column) for column in zip(*rows)]
        edges = (rows[0], rows[-1], columns[0], columns[-1])
        if any("#" not in edge for edge in edges):
            raise CommandError("shape has an empty edge")
        turns = all_turns(rows)
        if not is_connected(turns[0].cells):
            raise CommandError("shape is in pieces")
        self.shapes[letter] = turns
        return []

    def do_turns(self, letter):
        turns = self.shapes[letter]
        lines = []
        for number in different_turns(turns):
            lines.append("turn %d" % number)
            lines.extend(turns[number].rows)
        return lines

    # -- playing

    def do_drop(self, letter, number, column):
        grid = self.board.grid
        turn = self.shapes[letter][number]
        if column - 1 + turn.width > grid.width:
            raise CommandError("column %d does not fit" % column)
        landed = grid.drop(self.board.occupied,
                           grid.shape_mask(turn, 0, column - 1), turn)
        if landed is None:
            raise CommandError("no room")
        mask, row = landed
        return self.land(letter, number, row, column - 1, mask)

    def do_play(self, letter, keys):
        flight = self.start_flight(letter)
        state = flight.play("" if keys == "-" else keys)
        return self.land(letter, *state, flight.mask(state))

    def do_undo(self, count):
        pieces = len(self.board.history)
        if count > pieces:
            raise CommandError("only %d pieces to take back" % pieces)
        self.board.undo(count)
        return []

    # -- looking

    def do_show(self):
        return ["|%s|" % line for line in self.board.lines()] or ["empty board"]

    def do_stats(self):
        board = self.board
        occupied = board.occupied
        holes, _, bumps = board.grid.measures(occupied)
        return ["heights " + " ".join(map(str, board.grid.heights(occupied))),
                "holes %d, bumps %d, pieces %d, rows %d, points %d"
                % (holes, bumps, len(board.history), board.rows,
                   board.points)]

    # -- planning

    def do_plan(self, letters):
        planner = Planner(self.board.grid, self.shapes, letters)
        best = planner.best(self.board.occupied)
        if best is None:
            raise CommandError("no room")
        value, way = best
        drops = ", ".join("%s %d %d" % (letter, number, column + 1)
                          for letter, number, column in way)
        return ["plan: %s, value %d" % (drops, value)]

    def do_places(self, letter):
        flight = self.start_flight(letter)
        played = {flight.mask(flight.landing(state))
                  for state, _ in flight.reachable()}
        planner = Planner(flight.grid, self.shapes, letter)
        landings = [flight.grid.drop(flight.occupied, mask, turn)
                    for _, _, turn, mask in planner.choices[letter]]
        dropped = {landed[0] for landed in landings if landed}
        return ["%d places, %d covered" % (len(played), len(played - dropped))]

    def do_route(self, letter, number, row, column):
        flight = self.start_flight(letter)
        target = (number, row - 1, column - 1)
        for state, keys in flight.reachable():
            if flight.landing(state) == target:
                return ["keys " + (keys or "-")]
        raise CommandError("cannot be reached")


# word: converters of the fields
COMMANDS = {
    "board": [number_field(4, 12), number_field(4, 24),
              text_field("plain|sticky")],
    "fill": [ROW, text_field("[.A-Z]+")],
    "shape": None,                          # see shape_converters
    "turns": [LETTER],
    "drop": [LETTER, TURN, COLUMN],
    "play": [LETTER, text_field("[dlrtu]+|-")],
    "show": [],
    "stats": [],
    "undo": [number_field(1, 99)],
    "plan": [text_field("[A-Z]{1,3}")],
    "places": [LETTER],
    "route": [LETTER, TURN, ROW, COLUMN],
}
WITHOUT_BOARD = {"board", "shape", "turns"}
NEEDS_SHAPES = {"drop", "play", "turns", "plan", "places", "route"}


def shape_converters(fields):
    """The converters for shape: all rows must be as long as the first one."""
    if not 2 <= len(fields) <= 5:
        raise CommandError("wrong number of fields")

    def other_row(text):
        return SHAPE_ROW(text) if len(text) == len(fields[1]) else None
    return [LETTER, SHAPE_ROW] + [other_row] * (len(fields) - 2)


def execute(line, game):
    """Do one command and return the lines to print."""
    word, *fields = line.split()
    if word not in COMMANDS:
        raise CommandError("unknown command " + word)
    converters = COMMANDS[word]
    if word == "shape":
        converters = shape_converters(fields)
    if len(fields) != len(converters):
        raise CommandError("wrong number of fields")
    values = convert_fields(fields, converters)
    if game.board is None and word not in WITHOUT_BOARD:
        raise CommandError("no board")
    if word in NEEDS_SHAPES:
        for letter in values[0]:
            if letter not in game.shapes:
                raise CommandError("unknown shape " + letter)
    return getattr(game, "do_" + word)(*values)


def main():
    game = Game()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = execute(line, game)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
