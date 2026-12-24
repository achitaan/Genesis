"""Cover a board with pieces, by hand or by backtracking search.

A shape is a tuple of equally long strings of "*" and ".". The search works on
bit masks in which bit r * width + c stands for the cell in row r, column c.
"""
import re
import sys
from dataclasses import dataclass
from typing import NamedTuple

MODE_SHAPES = {"fixed": 1, "turn": 4, "flip": 8}


class CommandError(Exception):
    """A command failed; it changes nothing."""


# --- pieces ----------------------------------------------------------------

@dataclass
class Piece:
    letter: str
    count: int
    cost: int
    shapes: list  # distinct orientations, shape 1 first
    order: int    # position among the piece definitions


def cells_of(shape):
    """The (row, column) pairs of a shape, in reading order."""
    return [(r, c) for r, row in enumerate(shape)
            for c, mark in enumerate(row) if mark == "*"]


def trim(rows):
    """Cut off empty rows and columns at the edges."""
    cells = cells_of(rows)
    top, bottom = min(r for r, _ in cells), max(r for r, _ in cells)
    left, right = min(c for _, c in cells), max(c for _, c in cells)
    return tuple(row[left:right + 1] for row in rows[top:bottom + 1])


def is_connected(shape):
    cells = set(cells_of(shape))
    reached, frontier = set(), [next(iter(cells))]
    while frontier:
        cell = frontier.pop()
        if cell in cells and cell not in reached:
            reached.add(cell)
            r, c = cell
            frontier += [(r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)]
    return reached == cells


def turn_clockwise(shape):
    return tuple("".join(column) for column in zip(*shape[::-1]))


def orientations(shape, mode):
    candidates = []
    for base in (shape, tuple(row[::-1] for row in shape)):
        for _ in range(4):
            candidates.append(base)
            base = turn_clockwise(base)
    # dict.fromkeys drops repeats and keeps the order
    return list(dict.fromkeys(candidates[:MODE_SHAPES[mode]]))


def valid_grid(rows, size, allowed):
    return (1 <= len(rows) <= size
            and 1 <= len(rows[0]) <= size
            and all(len(row) == len(rows[0]) and set(row) <= set(allowed)
                    for row in rows))


# --- board and search ------------------------------------------------------

class Placement(NamedTuple):
    piece: Piece
    number: int  # shape number, from 1
    row: int     # top left corner of the bounding rectangle, from 0
    column: int

    def cells(self):
        shape = self.piece.shapes[self.number - 1]
        return [(self.row + r, self.column + c) for r, c in cells_of(shape)]


class Board:
    def __init__(self, rows):
        self.rows = rows
        self.height, self.width = len(rows), len(rows[0])
        self.fixed = []  # pieces placed by hand, oldest first

    def grid(self, extra=()):
        grid = [list(row) for row in self.rows]
        for placement in [*self.fixed, *extra]:
            for r, c in placement.cells():
                grid[r][c] = placement.piece.letter
        return grid

    def drawing(self, extra=()):
        return ["".join(row) for row in self.grid(extra)]

    def fits(self, placement):
        grid = self.grid()
        return all(0 <= r < self.height and 0 <= c < self.width
                   and grid[r][c] == "." for r, c in placement.cells())

    def used(self, piece):
        return sum(p.piece is piece for p in self.fixed)

    def fixed_cost(self):
        return sum(p.piece.cost for p in self.fixed)


class Search:
    """Enumerate the coverings of a board in their defined order."""

    def __init__(self, board, pieces):
        self.left = [p.count - board.used(p) for p in pieces]
        cells = [mark for row in board.grid() for mark in row]
        self.full = (1 << len(cells)) - 1
        self.occupied = sum(1 << i for i, mark in enumerate(cells)
                            if mark != ".")
        self.options = self._options(board, pieces)
        self.added = []
        self.bound = None  # only coverings cheaper than this are wanted

    def _options(self, board, pieces):
        """For each cell, the placements whose first cell it is, in order."""
        options = [[] for _ in range(board.height * board.width)]
        for piece in pieces:
            for number, shape in enumerate(piece.shapes, 1):
                cells = cells_of(shape)
                first_column = cells[0][1]  # the first cell is in row 0
                for row in range(board.height - len(shape) + 1):
                    for column in range(board.width - len(shape[0]) + 1):
                        mask = sum(1 << ((row + r) * board.width + column + c)
                                   for r, c in cells)
                        if mask & self.occupied:
                            continue
                        first = row * board.width + column + first_column
                        options[first].append(
                            (mask, Placement(piece, number, row, column)))
        return options

    def coverings(self, cost=0):
        """Yield (added cost, added placements) for every covering."""
        if self.occupied == self.full:
            yield cost, list(self.added)
            return
        first_free = (~self.occupied & (self.occupied + 1)).bit_length() - 1
        for mask, placement in self.options[first_free]:
            piece = placement.piece
            if mask & self.occupied or not self.left[piece.order]:
                continue
            if self.bound is not None and cost + piece.cost >= self.bound:
                continue
            self.occupied |= mask
            self.left[piece.order] -= 1
            self.added.append(placement)
            yield from self.coverings(cost + piece.cost)
            self.added.pop()
            self.left[piece.order] += 1
            self.occupied &= ~mask

    def first(self):
        return next(self.coverings(), None)

    def cheapest(self):
        best = None
        for cost, added in self.coverings():
            if self.bound is None or cost < self.bound:
                best = cost, added
                self.bound = cost
        return best

    def count(self, limit):
        """The number of coverings, or None if there are more than limit."""
        found = 0
        for _ in self.coverings():
            found += 1
            if found > limit:
                return None
        return found


# --- commands --------------------------------------------------------------

def is_letter(text):
    return re.fullmatch(r"[A-Z]", text) is not None


def in_range(low, high):
    def check(text):
        return (re.fullmatch(r"[0-9]+", text) is not None
                and low <= int(text) <= high)
    return check


# single-line command -> a check for each field
FIELDS = {
    "shapes": (is_letter,),
    "fix": (is_letter, in_range(1, 8), in_range(1, 12), in_range(1, 12)),
    "undo": (),
    "show": (),
    "solve": (),
    "best": (),
    "count": (in_range(1, 100000),),
}
BLOCKS = ("board", "piece")


class Workshop:
    def __init__(self):
        self.board = None
        self.pieces = {}  # letter -> Piece, in order of definition

    def define_board(self, header, rows, ended):
        if len(header) != 1:
            raise CommandError("bad header")
        if not ended:
            raise CommandError("missing end")
        if not valid_grid(rows, 12, ".#"):
            raise CommandError("bad board")
        self.board = Board(rows)

    def define_piece(self, header, rows, ended):
        if not (len(header) == 5 and is_letter(header[1])
                and in_range(1, 99)(header[2]) and in_range(0, 999)(header[3])
                and header[4] in MODE_SHAPES):
            raise CommandError("bad header")
        _, letter, count, cost, mode = header
        if not ended:
            raise CommandError("missing end")
        if not valid_grid(rows, 6, "*.") or not any("*" in r for r in rows):
            raise CommandError("bad shape")
        shape = trim(rows)
        if not is_connected(shape):
            raise CommandError("shape is not connected")
        if letter in self.pieces:
            raise CommandError(f"piece {letter} already exists")
        self.pieces[letter] = Piece(letter, int(count), int(cost),
                                    orientations(shape, mode),
                                    len(self.pieces))

    def execute(self, words):
        """Run a single-line command and return its output lines."""
        command, *fields = words
        if command not in FIELDS:
            raise CommandError(f"unknown command {command}")
        checks = FIELDS[command]
        if len(fields) != len(checks):
            raise CommandError("wrong number of fields")
        for text, check in zip(fields, checks):
            if not check(text):
                raise CommandError(f"bad field {text}")
        if command != "shapes" and self.board is None:
            raise CommandError("no board")
        return getattr(self, "_" + command)(*fields)

    def _piece(self, letter):
        if letter not in self.pieces:
            raise CommandError(f"unknown piece {letter}")
        return self.pieces[letter]

    def _search(self):
        return Search(self.board, list(self.pieces.values()))

    def _shapes(self, letter):
        lines = []
        for number, shape in enumerate(self._piece(letter).shapes, 1):
            lines += [f"{letter}{number}", *shape]
        return lines

    def _fix(self, letter, number, row, column):
        piece = self._piece(letter)
        number = int(number)
        if number > len(piece.shapes):
            raise CommandError(f"no shape {letter}{number}")
        if self.board.used(piece) >= piece.count:
            raise CommandError(f"no copies left of {letter}")
        placement = Placement(piece, number, int(row) - 1, int(column) - 1)
        if not self.board.fits(placement):
            raise CommandError("does not fit")
        self.board.fixed.append(placement)
        return []

    def _undo(self):
        if not self.board.fixed:
            raise CommandError("nothing to undo")
        self.board.fixed.pop()
        return []

    def _show(self):
        return [*self.board.drawing(), f"cost {self.board.fixed_cost()}"]

    def _solve(self):
        return self._solution(self._search().first())

    def _best(self):
        return self._solution(self._search().cheapest())

    def _solution(self, covering):
        if covering is None:
            return ["no solution"]
        cost, added = covering
        return [f"solution, cost {cost + self.board.fixed_cost()}",
                *self.board.drawing(added),
                *(f"{p.piece.letter}{p.number} at {p.row + 1},{p.column + 1}"
                  for p in added)]

    def _count(self, limit):
        found = self._search().count(int(limit))
        return [f"more than {int(limit)}" if found is None
                else f"count {found}"]


def main():
    workshop = Workshop()
    lines = ((number, text.strip(" \r")) for number, text
             in enumerate(sys.stdin.read().split("\n"), 1))
    lines = ((number, text) for number, text in lines if text)
    for number, text in lines:
        words = [w for w in text.split(" ") if w]
        try:
            if words[0] in BLOCKS:
                rows, ended = [], False
                for _, row in lines:  # consumes the block from the input
                    if row == "end":
                        ended = True
                        break
                    rows.append(row)
                define = (workshop.define_board if words[0] == "board"
                          else workshop.define_piece)
                define(words, tuple(rows), ended)
            else:
                for output in workshop.execute(words):
                    print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
