"""Cover a board with pieces.

Sets of board cells are integers used as bit masks: the cell in row r and
column c (from 0) is bit r * width + c, so the lowest bit comes first in
reading order.
"""
import re
import sys
from collections import Counter
from typing import NamedTuple

MAX_BOARD_SIZE = 12
MAX_PIECE_SIZE = 6
SHAPES_BY_MODE = {"fixed": 1, "turn": 4, "flip": 8}


class MosaicError(Exception):
    """An error in one command; the text is the message to print."""


# ---------------------------------------------------------------- pieces

def is_grid(rows, max_size, allowed):
    """Tell whether rows form a rectangle of allowed characters."""
    return (1 <= len(rows) <= max_size
            and 1 <= len(rows[0]) <= max_size
            and all(len(row) == len(rows[0]) and set(row) <= set(allowed)
                    for row in rows))


def shape_cells(rows):
    return [(r, c) for r, row in enumerate(rows)
            for c, char in enumerate(row) if char == "*"]


def is_connected(rows):
    remaining = set(shape_cells(rows))
    pending = [remaining.pop()]
    while pending:
        r, c = pending.pop()
        for cell in ((r - 1, c), (r + 1, c), (r, c - 1), (r, c + 1)):
            if cell in remaining:
                remaining.remove(cell)
                pending.append(cell)
    return not remaining


def trim(rows):
    """Cut off empty rows and columns at the edges."""
    cells = shape_cells(rows)
    used_rows = [r for r, _ in cells]
    used_columns = [c for _, c in cells]
    return tuple(row[min(used_columns):max(used_columns) + 1]
                 for row in rows[min(used_rows):max(used_rows) + 1])


def turn_clockwise(rows):
    return tuple("".join(column) for column in zip(*reversed(rows)))


def distinct_shapes(drawn, mode):
    variants = []
    for shape in (drawn, tuple(row[::-1] for row in drawn)):
        for _ in range(4):
            variants.append(shape)
            shape = turn_clockwise(shape)
    return list(dict.fromkeys(variants[:SHAPES_BY_MODE[mode]]))


class Piece:
    def __init__(self, letter, count, cost, mode, drawn):
        self.letter = letter
        self.count = count
        self.cost = cost
        self.shapes = distinct_shapes(trim(drawn), mode)


class Placement(NamedTuple):
    piece: Piece
    shape_number: int  # from 1
    row: int  # top left corner of the bounding rectangle, from 0
    column: int
    mask: int

    def describe(self):
        return (f"{self.piece.letter}{self.shape_number} "
                f"at {self.row + 1},{self.column + 1}")


# ---------------------------------------------------------------- board

class Board:
    def __init__(self, rows):
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0])
        self.free = sum(1 << self._bit(r, c) for r, row in enumerate(rows)
                        for c, char in enumerate(row) if char == ".")
        self.placed = []  # by hand, in order

    def _bit(self, row, column):
        return row * self.width + column

    def placement(self, piece, shape_number, row, column):
        """Return the placement, or None if it leaves the board or hits a wall
        or a placed piece."""
        shape = piece.shapes[shape_number - 1]
        if (row < 0 or column < 0 or row + len(shape) > self.height
                or column + len(shape[0]) > self.width):
            return None
        mask = sum(1 << self._bit(row + r, column + c) for r, c in shape_cells(shape))
        if mask & ~self.free:
            return None
        return Placement(piece, shape_number, row, column, mask)

    def place(self, placement):
        self.placed.append(placement)
        self.free &= ~placement.mask

    def undo(self):
        self.free |= self.placed.pop().mask

    def copies_left(self, piece):
        return piece.count - sum(placed.piece is piece for placed in self.placed)

    def cost(self, added=()):
        return sum(placement.piece.cost for placement in [*self.placed, *added])

    def render(self, added=()):
        cells = list("".join(self.rows))
        for placement in [*self.placed, *added]:
            for index in range(len(cells)):
                if placement.mask >> index & 1:
                    cells[index] = placement.piece.letter
        return ["".join(cells[start:start + self.width])
                for start in range(0, len(cells), self.width)]


# ---------------------------------------------------------------- search

class CoveringSearch:
    """Backtracking search that always fills the first free cell.

    Iterating gives the coverings in order, each as a list of placements.
    Coverings are left out if the cost of their placements is not below
    cost_limit, which may be lowered during the iteration.
    """

    def __init__(self, board, pieces):
        self.cost_limit = None
        self._free = board.free
        self._copies = Counter({piece.letter: board.copies_left(piece) for piece in pieces})
        self._options = self._find_options(board, pieces)

    @staticmethod
    def _find_options(board, pieces):
        """For the bit of each free cell, list the placements that have it as
        their first cell, in the order in which they are to be tried."""
        options = {1 << index: [] for index in range(board.height * board.width)
                   if board.free >> index & 1}
        for piece in pieces:
            for number in range(1, len(piece.shapes) + 1):
                for row in range(board.height):
                    for column in range(board.width):
                        placement = board.placement(piece, number, row, column)
                        if placement:
                            first_cell = placement.mask & -placement.mask
                            options[first_cell].append(placement)
        return options

    def __iter__(self):
        if not self._free:
            yield []
            return
        free, cost = self._free, 0
        path = []
        untried = [iter(self._options[free & -free])]  # one per cell being filled
        while untried:
            for placement in untried[-1]:
                piece = placement.piece
                if (placement.mask & ~free or not self._copies[piece.letter]
                        or not self._is_affordable(cost + piece.cost)):
                    continue
                path.append(placement)
                if placement.mask == free:
                    yield list(path)
                    path.pop()
                    continue
                self._copies[piece.letter] -= 1
                free ^= placement.mask
                cost += piece.cost
                untried.append(iter(self._options[free & -free]))
                break
            else:
                untried.pop()
                if path:
                    placement = path.pop()
                    self._copies[placement.piece.letter] += 1
                    free ^= placement.mask
                    cost -= placement.piece.cost

    def _is_affordable(self, cost):
        return self.cost_limit is None or cost < self.cost_limit


def first_covering(board, pieces):
    return next(iter(CoveringSearch(board, pieces)), None)


def cheapest_covering(board, pieces):
    search = CoveringSearch(board, pieces)
    best = None
    for covering in search:
        best = covering
        search.cost_limit = sum(placement.piece.cost for placement in covering)
    return best


def count_coverings(board, pieces, maximum):
    """Count the coverings, stopping at maximum + 1."""
    count = 0
    for _ in CoveringSearch(board, pieces):
        count += 1
        if count > maximum:
            break
    return count


# ---------------------------------------------------------------- commands

def number_field(low, high):
    def parse(text):
        match = re.fullmatch(r"0*([0-9]{1,6})", text)
        if match and low <= int(match[1]) <= high:
            return int(match[1])
        raise ValueError(text)
    return parse


def letter_field(text):
    if not re.fullmatch("[A-Z]", text):
        raise ValueError(text)
    return text


def mode_field(text):
    if text not in SHAPES_BY_MODE:
        raise ValueError(text)
    return text


class Interpreter:
    BLOCKS = {
        "board": [],
        "piece": [letter_field, number_field(1, 99), number_field(0, 999), mode_field],
    }
    COMMANDS = {
        "shapes": [letter_field],
        "fix": [letter_field, number_field(1, 8), number_field(1, 12), number_field(1, 12)],
        "undo": [],
        "show": [],
        "solve": [],
        "best": [],
        "count": [number_field(1, 100000)],
    }

    def __init__(self):
        self.board = None
        self.pieces = {}  # by letter, in order of definition

    # Blocks

    def run_block(self, header, rows, ended):
        """Define a board or piece; rows are the lines before the end."""
        command, *words = header.split()
        parsers = self.BLOCKS[command]
        if len(words) != len(parsers):
            raise MosaicError("bad header")
        try:
            values = [parse(word) for parse, word in zip(parsers, words)]
        except ValueError:
            raise MosaicError("bad header") from None
        if not ended:
            raise MosaicError("missing end")
        if command == "board":
            self._define_board(rows)
        else:
            self._define_piece(rows, *values)

    def _define_board(self, rows):
        if not is_grid(rows, MAX_BOARD_SIZE, ".#"):
            raise MosaicError("bad board")
        self.board = Board(rows)

    def _define_piece(self, rows, letter, count, cost, mode):
        if not is_grid(rows, MAX_PIECE_SIZE, "*.") or not shape_cells(rows):
            raise MosaicError("bad shape")
        if not is_connected(rows):
            raise MosaicError("shape is not connected")
        if letter in self.pieces:
            raise MosaicError(f"piece {letter} already exists")
        self.pieces[letter] = Piece(letter, count, cost, mode, rows)

    # Single-line commands

    def run_command(self, line):
        """Execute a single-line command and return its output lines."""
        command, *words = line.split()
        if command not in self.COMMANDS:
            raise MosaicError(f"unknown command {command}")
        parsers = self.COMMANDS[command]
        if len(words) != len(parsers):
            raise MosaicError("wrong number of fields")
        values = []
        for parse, word in zip(parsers, words):
            try:
                values.append(parse(word))
            except ValueError:
                raise MosaicError(f"bad field {word}") from None
        if command != "shapes" and self.board is None:
            raise MosaicError("no board")
        return getattr(self, f"_run_{command}")(*values)

    def _piece(self, letter):
        if letter not in self.pieces:
            raise MosaicError(f"unknown piece {letter}")
        return self.pieces[letter]

    def _run_shapes(self, letter):
        output = []
        for number, shape in enumerate(self._piece(letter).shapes, 1):
            output += [f"{letter}{number}", *shape]
        return output

    def _run_fix(self, letter, shape_number, row, column):
        piece = self._piece(letter)
        if shape_number > len(piece.shapes):
            raise MosaicError(f"no shape {letter}{shape_number}")
        if not self.board.copies_left(piece):
            raise MosaicError(f"no copies left of {letter}")
        placement = self.board.placement(piece, shape_number, row - 1, column - 1)
        if placement is None:
            raise MosaicError("does not fit")
        self.board.place(placement)
        return []

    def _run_undo(self):
        if not self.board.placed:
            raise MosaicError("nothing to undo")
        self.board.undo()
        return []

    def _run_show(self):
        return [*self.board.render(), f"cost {self.board.cost()}"]

    def _run_solve(self):
        return self._solution_lines(first_covering(self.board, self.pieces.values()))

    def _run_best(self):
        return self._solution_lines(cheapest_covering(self.board, self.pieces.values()))

    def _solution_lines(self, covering):
        if covering is None:
            return ["no solution"]
        return [f"solution, cost {self.board.cost(covering)}",
                *self.board.render(covering),
                *(placement.describe() for placement in covering)]

    def _run_count(self, maximum):
        count = count_coverings(self.board, self.pieces.values(), maximum)
        return [f"more than {maximum}" if count > maximum else f"count {count}"]


def run(text):
    """Execute the whole input and yield the output lines."""
    interpreter = Interpreter()
    lines = ((number, line.strip()) for number, line in enumerate(text.split("\n"), 1)
             if line.strip())
    for number, line in lines:
        try:
            if line.split()[0] in Interpreter.BLOCKS:
                rows, ended = read_block(lines)
                interpreter.run_block(line, rows, ended)
            else:
                yield from interpreter.run_command(line)
        except MosaicError as error:
            yield f"line {number}: {error}"


def read_block(lines):
    """Consume lines up to "end"; return them and whether the end was found."""
    rows = []
    for _, line in lines:
        if line == "end":
            return rows, True
        rows.append(line)
    return rows, False


def main():
    for output in run(sys.stdin.read()):
        print(output)


if __name__ == "__main__":
    main()
