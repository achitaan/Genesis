"""Cover a board with pieces: place by hand, solve, optimise and count."""

import math
import re
import sys
from typing import NamedTuple

MAX_BOARD_SIDE = 12
MAX_PIECE_SIDE = 6
FREE, WALL = ".", "#"
CELL, NOTHING = "*", "."
# How many of the eight orientations a mode uses.
MODES = {"fixed": 1, "turn": 4, "flip": 8}


class MosaicError(Exception):
    """An error to be reported for the current command or block."""


# --- Pieces ---------------------------------------------------------------


class Shape:
    """One orientation of a piece, with its rows and its cells."""

    def __init__(self, rows):
        self.rows = rows
        self.cells = [(r, c) for r, row in enumerate(rows)
                      for c, char in enumerate(row) if char == CELL]


class Piece:
    def __init__(self, letter, count, cost, mode, rows):
        self.letter = letter
        self.count = count
        self.cost = cost
        self.shapes = [Shape(r) for r in orientations(trim(rows), mode)]


def trim(rows):
    """Cut off empty rows and columns at the edges."""
    used_rows = [r for r, row in enumerate(rows) if CELL in row]
    used_columns = [c for row in rows for c, char in enumerate(row)
                    if char == CELL]
    left, right = min(used_columns), max(used_columns) + 1
    return tuple(row[left:right]
                 for row in rows[used_rows[0]:used_rows[-1] + 1])


def turn_clockwise(rows):
    return tuple("".join(column) for column in zip(*reversed(rows)))


def orientations(rows, mode):
    """Return the different orientations of a drawn shape, in order."""
    found = []
    for start in rows, tuple(row[::-1] for row in rows):
        turned = start
        for _ in range(4):
            found.append(turned)
            turned = turn_clockwise(turned)
    return list(dict.fromkeys(found[:MODES[mode]]))


def is_connected(rows):
    remaining = set(Shape(rows).cells)
    pending = [remaining.pop()]
    while pending:
        r, c = pending.pop()
        for neighbour in (r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1):
            if neighbour in remaining:
                remaining.remove(neighbour)
                pending.append(neighbour)
    return not remaining


def is_grid(rows, max_side, characters):
    """Check for an even grid of 1 to max_side rows and columns."""
    return (1 <= len(rows) <= max_side
            and 1 <= len(rows[0]) <= max_side
            and all(len(row) == len(rows[0]) for row in rows)
            and set("".join(rows)) <= set(characters))


# --- Board ----------------------------------------------------------------


class Placement(NamedTuple):
    """A shape (numbered from 1) with its top left corner at row, column
    (counted from 0)."""

    piece: Piece
    shape_number: int
    row: int
    column: int

    def cells(self):
        shape = self.piece.shapes[self.shape_number - 1]
        return [(self.row + r, self.column + c) for r, c in shape.cells]

    def __str__(self):
        return (f"{self.piece.letter}{self.shape_number} "
                f"at {self.row + 1},{self.column + 1}")


class Board:
    def __init__(self, rows):
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0])
        self.free = {(r, c) for r, row in enumerate(rows)
                     for c, char in enumerate(row) if char == FREE}
        self.placements = []  # placed by hand, oldest first

    def fits(self, placement):
        return self.free.issuperset(placement.cells())

    def place(self, placement):
        self.free.difference_update(placement.cells())
        self.placements.append(placement)

    def undo(self):
        self.free.update(self.placements.pop().cells())

    def copies_left(self, piece):
        return piece.count - sum(p.piece is piece for p in self.placements)

    def cost(self, added=()):
        return sum(p.piece.cost for p in [*self.placements, *added])

    def picture(self, added=()):
        """Return the rows with all pieces, those in added included."""
        grid = [list(row) for row in self.rows]
        for placement in [*self.placements, *added]:
            for r, c in placement.cells():
                grid[r][c] = placement.piece.letter
        return ["".join(row) for row in grid]


# --- Search ---------------------------------------------------------------


class Candidate(NamedTuple):
    piece_index: int
    mask: int
    cost: int
    placement: Placement


class CoveringSearch:
    """Backtracking search for the coverings of a board, in their order.

    Sets of cells are integers in which bit row * width + column stands for a
    cell, so the first cell in reading order is the lowest bit.
    """

    def __init__(self, board, pieces):
        self.board = board
        self.free = self.mask(board.free)
        self.copies = [board.copies_left(piece) for piece in pieces]
        self.candidates = self.find_candidates(pieces)
        self.lower_bounds = self.find_lower_bounds(pieces)
        self.added = []
        self.cost_limit = math.inf  # only cheaper coverings are visited
        self.visit = None

    def mask(self, cells):
        return sum(1 << (r * self.board.width + c) for r, c in cells)

    def find_candidates(self, pieces):
        """Map the bit of each free cell to the placements that have it as
        their first cell, in the order in which they are to be tried."""
        candidates = {self.mask([cell]): [] for cell in self.board.free}
        for index, piece in enumerate(pieces):
            for number, shape in enumerate(piece.shapes, 1):
                first_row, first_column = shape.cells[0]
                for r, c in self.board.free:
                    placement = Placement(piece, number,
                                          r - first_row, c - first_column)
                    if self.board.fits(placement):
                        mask = self.mask(placement.cells())
                        candidates[mask & -mask].append(
                            Candidate(index, mask, piece.cost, placement))
        return candidates

    def find_lower_bounds(self, pieces):
        """For each number of free cells, a cost that covering them takes at
        least, from the piece that is cheapest for its size."""
        cheapest = min(((p.cost, len(p.shapes[0].cells)) for p in pieces),
                       key=lambda pair: pair[0] / pair[1], default=(0, 1))
        cost, size = cheapest
        return [-(-cells * cost // size)
                for cells in range(len(self.board.free) + 1)]

    def run(self, visit):
        """Call visit(added placements, their cost) for each covering, until
        it returns True."""
        self.visit = visit
        self.extend(self.free, 0)

    def extend(self, free, cost):
        """Try all ways to cover the free cells; return True to stop."""
        if cost + self.lower_bounds[free.bit_count()] >= self.cost_limit:
            return False
        if not free:
            return self.visit(list(self.added), cost)
        for index, mask, piece_cost, placement in self.candidates[free & -free]:
            if mask & ~free or not self.copies[index]:
                continue
            self.copies[index] -= 1
            self.added.append(placement)
            stop = self.extend(free ^ mask, cost + piece_cost)
            self.added.pop()
            self.copies[index] += 1
            if stop:
                return True
        return False


def first_covering(board, pieces):
    """Return the added placements of the first covering, or None."""
    result = None

    def visit(added, _cost):
        nonlocal result
        result = added
        return True

    CoveringSearch(board, pieces).run(visit)
    return result


def cheapest_covering(board, pieces):
    """Return the added placements of the first cheapest covering, or None."""
    search = CoveringSearch(board, pieces)
    result = None

    def visit(added, cost):
        nonlocal result
        result = added
        search.cost_limit = cost
        return False

    search.run(visit)
    return result


def count_coverings(board, pieces, limit):
    """Count the coverings, but stop as soon as there are more than limit."""
    count = 0

    def visit(_added, _cost):
        nonlocal count
        count += 1
        return count > limit

    CoveringSearch(board, pieces).run(visit)
    return count


# --- Fields ---------------------------------------------------------------
#
# A field reader turns a field into its value or raises ValueError.


def number(low, high):
    def read(field):
        if not re.fullmatch("[0-9]+", field):
            raise ValueError
        value = int(field)
        if not low <= value <= high:
            raise ValueError
        return value
    return read


def letter(field):
    if not re.fullmatch("[A-Z]", field):
        raise ValueError
    return field


def mode(field):
    if field not in MODES:
        raise ValueError
    return field


# --- Commands -------------------------------------------------------------


class Workshop:
    """The current board and the known pieces, and the commands."""

    # block: field readers of its header
    BLOCKS = {
        "board": [],
        "piece": [letter, number(1, 99), number(0, 999), mode],
    }

    def __init__(self):
        self.board = None
        self.pieces = {}
        side = number(1, MAX_BOARD_SIDE)
        # command: (field readers, whether it needs a board, handler)
        self.commands = {
            "shapes": ([letter], False, self.shapes),
            "fix": ([letter, number(1, 8), side, side], True, self.fix),
            "undo": ([], True, self.undo),
            "show": ([], True, self.show),
            "solve": ([], True, self.solve),
            "best": ([], True, self.best),
            "count": ([number(1, 100000)], True, self.count),
        }

    def define(self, header, rows, ended):
        """Carry out a block; ended tells whether it has its end line."""
        block, *fields = header
        readers = self.BLOCKS[block]
        try:
            if len(fields) != len(readers):
                raise ValueError
            values = [read(field) for read, field in zip(readers, fields)]
        except ValueError:
            raise MosaicError("bad header") from None
        if not ended:
            raise MosaicError("missing end")
        if block == "board":
            self.define_board(rows)
        else:
            self.define_piece(*values, rows)

    def define_board(self, rows):
        if not is_grid(rows, MAX_BOARD_SIDE, FREE + WALL):
            raise MosaicError("bad board")
        self.board = Board(rows)

    def define_piece(self, name, count, cost, mode_name, rows):
        if (not is_grid(rows, MAX_PIECE_SIDE, CELL + NOTHING)
                or CELL not in "".join(rows)):
            raise MosaicError("bad shape")
        if not is_connected(rows):
            raise MosaicError("shape is not connected")
        if name in self.pieces:
            raise MosaicError(f"piece {name} already exists")
        self.pieces[name] = Piece(name, count, cost, mode_name, rows)

    def execute(self, words):
        """Run a single-line command and return its output lines."""
        command, *fields = words
        if command not in self.commands:
            raise MosaicError(f"unknown command {command}")
        readers, needs_board, handler = self.commands[command]
        if len(fields) != len(readers):
            raise MosaicError("wrong number of fields")
        values = []
        for read, field in zip(readers, fields):
            try:
                values.append(read(field))
            except ValueError:
                raise MosaicError(f"bad field {field}") from None
        if needs_board and self.board is None:
            raise MosaicError("no board")
        return handler(*values) or []

    def shapes(self, name):
        lines = []
        for shape_number, shape in enumerate(self.piece(name).shapes, 1):
            lines.append(f"{name}{shape_number}")
            lines.extend(shape.rows)
        return lines

    def fix(self, name, shape_number, row, column):
        piece = self.piece(name)
        if shape_number > len(piece.shapes):
            raise MosaicError(f"no shape {name}{shape_number}")
        if not self.board.copies_left(piece):
            raise MosaicError(f"no copies left of {name}")
        placement = Placement(piece, shape_number, row - 1, column - 1)
        if not self.board.fits(placement):
            raise MosaicError("does not fit")
        self.board.place(placement)

    def undo(self):
        if not self.board.placements:
            raise MosaicError("nothing to undo")
        self.board.undo()

    def show(self):
        return [*self.board.picture(), f"cost {self.board.cost()}"]

    def solve(self):
        return self.solution(first_covering)

    def best(self):
        return self.solution(cheapest_covering)

    def solution(self, find):
        added = find(self.board, list(self.pieces.values()))
        if added is None:
            return ["no solution"]
        return [f"solution, cost {self.board.cost(added)}",
                *self.board.picture(added),
                *map(str, added)]

    def count(self, limit):
        count = count_coverings(self.board, list(self.pieces.values()), limit)
        return [f"more than {limit}" if count > limit else f"count {count}"]

    def piece(self, name):
        if name not in self.pieces:
            raise MosaicError(f"unknown piece {name}")
        return self.pieces[name]


def read_block(lines):
    """Take lines up to "end"; return the rows and whether there was an end."""
    rows = []
    for _, line in lines:
        if line == "end":
            return rows, True
        rows.append(line)
    return rows, False


def main():
    sys.set_int_max_str_digits(0)
    workshop = Workshop()
    stripped = (line.strip(" ") for line in sys.stdin.read().split("\n"))
    lines = ((n, line) for n, line in enumerate(stripped, 1) if line)
    for line_number, line in lines:
        words = [word for word in line.split(" ") if word]
        try:
            if words[0] in Workshop.BLOCKS:
                workshop.define(words, *read_block(lines))
            else:
                for output in workshop.execute(words):
                    print(output)
        except MosaicError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
