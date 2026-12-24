"""Cover a board with pieces.

The board and sets of cells are bit masks (bit row * width + column), which
keeps the backtracking search over coverings fast.
"""

import re
import sys
from typing import NamedTuple

MODE_ORIENTATIONS = {"fixed": 1, "turn": 4, "flip": 8}
LETTER_PATTERN = re.compile(r"[A-Z]")


class MosaicError(Exception):
    """A rejected block or command."""


def number(text, low, high):
    """The value of a number in low..high, or None."""
    if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
        return int(text)
    return None


# -------------------------------------------------------------------- shapes

def turned(grid):
    """The grid turned clockwise by 90 degrees."""
    return tuple("".join(column) for column in zip(*grid[::-1]))


def mirrored(grid):
    return tuple(row[::-1] for row in grid)


def orientations(grid, mode):
    """The distinct shapes of a drawn grid, in their numbering order."""
    candidates = []
    for base in (grid, mirrored(grid)):
        for _ in range(4):
            candidates.append(base)
            base = turned(base)
    return list(dict.fromkeys(candidates[:MODE_ORIENTATIONS[mode]]))


def trimmed(grid):
    rows = [i for i, row in enumerate(grid) if "*" in row]
    columns = [j for j in range(len(grid[0])) if any(r[j] == "*" for r in grid)]
    return tuple(row[columns[0]:columns[-1] + 1]
                 for row in grid[rows[0]:rows[-1] + 1])


def shape_cells(grid):
    """(row, column) of every cell, in reading order."""
    return [(i, j) for i, row in enumerate(grid)
            for j, char in enumerate(row) if char == "*"]


def is_connected(grid):
    cells = set(shape_cells(grid))
    frontier = [cells.pop()]
    while frontier:
        i, j = frontier.pop()
        for neighbour in ((i - 1, j), (i + 1, j), (i, j - 1), (i, j + 1)):
            if neighbour in cells:
                cells.remove(neighbour)
                frontier.append(neighbour)
    return not cells


def is_grid(rows, size, characters):
    return (1 <= len(rows) <= size
            and 1 <= len(rows[0]) <= size
            and all(len(row) == len(rows[0]) for row in rows)
            and all(set(row) <= set(characters) for row in rows))


class Piece(NamedTuple):
    letter: str
    count: int
    cost: int
    shapes: list


class Placement(NamedTuple):
    piece: Piece
    shape: int      # number of the shape, from 1
    row: int        # top left corner of the bounding rectangle, from 0
    column: int
    mask: int


# --------------------------------------------------------------------- board

class Board:
    def __init__(self, rows):
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0])
        self.floor = 0      # mask of all cells that are not walls
        for i, row in enumerate(rows):
            for j, char in enumerate(row):
                if char == ".":
                    self.floor |= self.bit(i, j)
        self.placed = []    # placements made by hand

    def bit(self, row, column):
        return 1 << (row * self.width + column)

    def free_mask(self):
        free = self.floor
        for placement in self.placed:
            free &= ~placement.mask
        return free

    def placement(self, piece, shape, row, column):
        """The placement, or None if it leaves the board or hits a wall."""
        mask = 0
        for i, j in shape_cells(piece.shapes[shape - 1]):
            r, c = row + i, column + j
            if not (0 <= r < self.height and 0 <= c < self.width):
                return None
            mask |= self.bit(r, c)
        if mask & ~self.floor:
            return None
        return Placement(piece, shape, row, column, mask)

    def picture(self, placements):
        cells = [list(row) for row in self.rows]
        for placement in placements:
            grid = placement.piece.shapes[placement.shape - 1]
            for i, j in shape_cells(grid):
                cells[placement.row + i][placement.column + j] = \
                    placement.piece.letter
        return ["".join(row) for row in cells]


# -------------------------------------------------------------------- search

class Search:
    """Backtracking that always fills the first free cell.

    Choices are tried in piece order, then shape order, so coverings are found
    in the required order.
    """

    def __init__(self, board, pieces):
        self.free = board.free_mask()
        self.remaining = {p.letter: p.count for p in pieces}
        for placement in board.placed:
            self.remaining[placement.piece.letter] -= 1
        # candidates[bit] = placements whose first cell is that bit
        self.candidates = {}
        for row in range(board.height):
            for column in range(board.width):
                bit = board.bit(row, column)
                if self.free & bit:
                    self.candidates[bit] = list(
                        self._at_cell(board, pieces, row, column))

    def _at_cell(self, board, pieces, row, column):
        for piece in pieces:
            if self.remaining[piece.letter] <= 0:
                continue
            for shape, grid in enumerate(piece.shapes, 1):
                offset = grid[0].index("*")
                placement = board.placement(piece, shape, row, column - offset)
                if placement and placement.mask & self.free == placement.mask:
                    yield placement

    def _moves(self, free):
        for placement in self.candidates[free & -free]:
            if (placement.mask & free == placement.mask
                    and self.remaining[placement.piece.letter] > 0):
                yield placement

    def coverings(self):
        """Yield every covering as a list of placements."""
        chosen = []

        def visit(free):
            if not free:
                yield list(chosen)
                return
            for placement in self._moves(free):
                letter = placement.piece.letter
                self.remaining[letter] -= 1
                chosen.append(placement)
                yield from visit(free & ~placement.mask)
                chosen.pop()
                self.remaining[letter] += 1

        return visit(self.free)

    def cheapest(self):
        """The first covering of least cost, or None."""
        best_cost, best = None, None
        chosen = []

        def visit(free, cost):
            nonlocal best_cost, best
            if best_cost is not None and cost >= best_cost:
                return
            if not free:
                best_cost, best = cost, list(chosen)
                return
            for placement in self._moves(free):
                letter = placement.piece.letter
                self.remaining[letter] -= 1
                chosen.append(placement)
                visit(free & ~placement.mask, cost + placement.piece.cost)
                chosen.pop()
                self.remaining[letter] += 1

        visit(self.free, 0)
        return best


# ------------------------------------------------------------------ commands

def letter_field(text):
    return text if LETTER_PATTERN.fullmatch(text) else None


def number_field(low, high):
    return lambda text: number(text, low, high)


# command -> field parsers
FIELDS = {
    "shapes": [letter_field],
    "fix": [letter_field, number_field(1, 8), number_field(1, 12),
            number_field(1, 12)],
    "undo": [],
    "show": [],
    "solve": [],
    "best": [],
    "count": [number_field(1, 100000)],
}


class Workshop:
    def __init__(self):
        self.board = None
        self.pieces = {}    # in order of definition
        self.output = []

    # blocks

    def add_board(self, header, rows):
        if not is_grid(rows, 12, ".#"):
            raise MosaicError("bad board")
        self.board = Board(rows)

    def add_piece(self, header, rows):
        letter, count, cost, mode = header
        if not is_grid(rows, 6, "*.") or not any("*" in row for row in rows):
            raise MosaicError("bad shape")
        grid = trimmed(rows)
        if not is_connected(grid):
            raise MosaicError("shape is not connected")
        if letter in self.pieces:
            raise MosaicError(f"piece {letter} already exists")
        self.pieces[letter] = Piece(letter, number(count, 1, 99),
                                    number(cost, 0, 999),
                                    orientations(grid, mode))

    @staticmethod
    def header_is_good(command, header):
        if command == "board":
            return not header
        return (len(header) == 4
                and letter_field(header[0]) is not None
                and number(header[1], 1, 99) is not None
                and number(header[2], 0, 999) is not None
                and header[3] in MODE_ORIENTATIONS)

    def block(self, command, header, rows, ended):
        if not self.header_is_good(command, header):
            raise MosaicError("bad header")
        if not ended:
            raise MosaicError("missing end")
        add = self.add_board if command == "board" else self.add_piece
        add(header, rows)

    # single-line commands

    def command(self, command, args):
        if command not in FIELDS:
            raise MosaicError(f"unknown command {command}")
        if len(args) != len(FIELDS[command]):
            raise MosaicError("wrong number of fields")
        values = []
        for text, parse in zip(args, FIELDS[command]):
            value = parse(text)
            if value is None:
                raise MosaicError(f"bad field {text}")
            values.append(value)
        if command != "shapes" and self.board is None:
            raise MosaicError("no board")
        getattr(self, "do_" + command)(*values)

    def piece(self, letter):
        if letter not in self.pieces:
            raise MosaicError(f"unknown piece {letter}")
        return self.pieces[letter]

    def do_shapes(self, letter):
        for index, grid in enumerate(self.piece(letter).shapes, 1):
            self.output.append(f"{letter}{index}")
            self.output.extend(grid)

    def do_fix(self, letter, shape, row, column):
        piece = self.piece(letter)
        if shape > len(piece.shapes):
            raise MosaicError(f"no shape {letter}{shape}")
        used = sum(p.piece.letter == letter for p in self.board.placed)
        if used >= piece.count:
            raise MosaicError(f"no copies left of {letter}")
        placement = self.board.placement(piece, shape, row - 1, column - 1)
        if (placement is None
                or placement.mask & self.board.free_mask() != placement.mask):
            raise MosaicError("does not fit")
        self.board.placed.append(placement)

    def do_undo(self):
        if not self.board.placed:
            raise MosaicError("nothing to undo")
        self.board.placed.pop()

    def do_show(self):
        self.output.extend(self.board.picture(self.board.placed))
        cost = sum(p.piece.cost for p in self.board.placed)
        self.output.append(f"cost {cost}")

    def search(self):
        return Search(self.board, list(self.pieces.values()))

    def report_solution(self, added):
        if added is None:
            self.output.append("no solution")
            return
        everything = self.board.placed + added
        cost = sum(p.piece.cost for p in everything)
        self.output.append(f"solution, cost {cost}")
        self.output.extend(self.board.picture(everything))
        self.output.extend(
            f"{p.piece.letter}{p.shape} at {p.row + 1},{p.column + 1}"
            for p in added)

    def do_solve(self):
        self.report_solution(next(self.search().coverings(), None))

    def do_best(self):
        self.report_solution(self.search().cheapest())

    def do_count(self, limit):
        found = 0
        for _ in self.search().coverings():
            found += 1
            if found > limit:
                self.output.append(f"more than {limit}")
                return
        self.output.append(f"count {found}")


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    workshop = Workshop()
    lines = ((n, text.strip(" \r"))
             for n, text in enumerate(sys.stdin.read().split("\n"), 1))
    lines = ((n, text) for n, text in lines if text.strip())
    for line_number, text in lines:
        words = [w for w in text.split(" ") if w]
        try:
            if words[0] in ("board", "piece"):
                rows, ended = [], False
                for _, row in lines:    # consumes the block
                    if row == "end":
                        ended = True
                        break
                    rows.append(row)
                workshop.block(words[0], words[1:], rows, ended)
            else:
                workshop.command(words[0], words[1:])
        except MosaicError as error:
            workshop.output.append(f"line {line_number}: {error}")
        for out in workshop.output:
            print(out, flush=False)
        workshop.output.clear()


if __name__ == "__main__":
    main()
