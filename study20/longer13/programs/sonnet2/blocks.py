"""A game of falling blocks, driven by commands on stdin.

Rows are numbered from 0 (bottom) internally.  Occupancy of a row is a bit
mask (bit c = column c), which keeps planning and searching fast; the letters
are kept alongside only on the real board.
"""
import re
import sys
from collections import deque

START_SHAPES = {
    "I": ["####"],
    "O": ["##", "##"],
    "T": [".#.", "###"],
    "S": [".##", "##."],
    "Z": ["##.", ".##"],
    "J": ["#..", "###"],
    "L": ["..#", "###"],
}
KEY_ORDER = "dlrtu"


class GameError(Exception):
    """An error message to be printed for the current line."""


# ---------------------------------------------------------------- shapes

class Orientation:
    """A shape lying in one turn."""

    def __init__(self, rows):
        self.rows = rows
        self.height = len(rows)
        self.width = len(rows[0])
        # bottom row first
        self.masks = [sum(1 << c for c, ch in enumerate(row) if ch == "#")
                      for row in reversed(rows)]


def rotate(rows):
    return ["".join(column) for column in zip(*rows[::-1])]


class Shape:
    def __init__(self, rows):
        self.turns = [Orientation(rows)]
        for _ in range(3):
            self.turns.append(Orientation(rotate(self.turns[-1].rows)))

    def distinct_turns(self):
        """Turns that look different from all lower ones."""
        seen = []
        for turn, orientation in enumerate(self.turns):
            if orientation.rows not in seen:
                seen.append(orientation.rows)
                yield turn, orientation


def is_connected(rows):
    cells = {(r, c) for r, row in enumerate(rows) for c, ch in enumerate(row) if ch == "#"}
    stack = [cells.pop()]
    while stack:
        r, c = stack.pop()
        for neighbour in ((r + 1, c), (r - 1, c), (r, c + 1), (r, c - 1)):
            if neighbour in cells:
                cells.remove(neighbour)
                stack.append(neighbour)
    return not cells


# ---------------------------------------------------------------- physics

def fits(occupied, width, piece, row, col):
    """Whether the piece is inside the board and on empty cells."""
    height = len(occupied)
    if col < 0 or col + piece.width > width or row < 0 or row + piece.height > height:
        return False
    return not any(occupied[row + i] & (mask << col) for i, mask in enumerate(piece.masks))


def fall_from(occupied, piece, row, col):
    """Row where the piece comes to rest; cells above the board are empty."""
    height = len(occupied)
    masks = [mask << col for mask in piece.masks]
    while row > 0:
        below = row - 1
        if any(below + i < height and occupied[below + i] & mask
               for i, mask in enumerate(masks)):
            break
        row = below
    return row


def floating_cells(occupied):
    """Cells not connected to the bottom row (per row masks)."""
    height = len(occupied)
    rest = [0] * height
    rest[0] = occupied[0]
    changed = True
    while changed:
        changed = False
        for order in (range(1, height), range(height - 2, 0, -1)):
            for y in order:
                mask = occupied[y]
                new = rest[y] | (rest[y - 1] & mask)
                if y + 1 < height:
                    new |= rest[y + 1] & mask
                while True:
                    wider = new | (((new << 1) | (new >> 1)) & mask)
                    if wider == new:
                        break
                    new = wider
                if new != rest[y]:
                    rest[y] = new
                    changed = True
    return [o & ~r for o, r in zip(occupied, rest)]


def clear_rows(occupied, letters, width, sticky):
    """Remove full rows with all consequences, in place.

    letters may be None.  Returns (rows removed, points).
    """
    full = (1 << width) - 1
    height = len(occupied)
    removed = points = rounds = 0
    while True:
        rows = [y for y in range(height) if occupied[y] == full]
        if not rows:
            return removed, points
        rounds += 1
        removed += len(rows)
        points += len(rows) ** 2 * rounds
        if not sticky:
            for y in reversed(rows):
                del occupied[y]
                if letters is not None:
                    del letters[y]
            for _ in rows:
                occupied.append(0)
                if letters is not None:
                    letters.append(["."] * width)
            return removed, points
        for y in rows:
            occupied[y] = 0
            if letters is not None:
                letters[y] = ["."] * width
        settle(occupied, letters, width)


def settle(occupied, letters, width):
    """Let all groups that do not rest fall, one row at a time."""
    while True:
        floating = floating_cells(occupied)
        if not any(floating):
            return
        for y in range(1, len(occupied)):
            moving = floating[y]
            if not moving:
                continue
            occupied[y] &= ~moving
            occupied[y - 1] |= moving
            if letters is not None:
                for c in range(width):
                    if moving >> c & 1:
                        letters[y - 1][c] = letters[y][c]
                        letters[y][c] = "."


def place(occupied, piece, row, col):
    for i, mask in enumerate(piece.masks):
        occupied[row + i] |= mask << col


def column_heights(occupied, width):
    heights = [0] * width
    for y, mask in enumerate(occupied):
        for c in range(width):
            if mask >> c & 1:
                heights[c] = y + 1
    return heights


def measures(occupied, width):
    """(heights, holes, bumps) of a board."""
    heights = column_heights(occupied, width)
    holes = sum(heights) - sum(bin(mask).count("1") for mask in occupied)
    bumps = sum(abs(a - b) for a, b in zip(heights, heights[1:]))
    return heights, holes, bumps


# ---------------------------------------------------------------- board

class Board:
    def __init__(self, width, height, sticky):
        self.width = width
        self.height = height
        self.sticky = sticky
        self.letters = [["."] * width for _ in range(height)]
        self.occupied = [0] * height
        self.reset_counts()

    def reset_counts(self):
        self.pieces = self.rows = self.points = 0
        self.history = []

    def fill(self, row, text):
        self.letters[row] = list(text)
        self.occupied[row] = sum(1 << c for c, ch in enumerate(text) if ch != ".")
        self.reset_counts()

    def land(self, letter, piece, row, col):
        """Put the piece there; return (rows removed, points)."""
        self.history.append((list(self.occupied), [list(r) for r in self.letters],
                             self.pieces, self.rows, self.points))
        place(self.occupied, piece, row, col)
        for i, mask in enumerate(piece.masks):
            for c in range(piece.width):
                if mask >> c & 1:
                    self.letters[row + i][col + c] = letter
        removed, points = clear_rows(self.occupied, self.letters, self.width, self.sticky)
        self.pieces += 1
        self.rows += removed
        self.points += points
        return removed, points

    def undo(self, count):
        if count > len(self.history):
            raise GameError(f"only {len(self.history)} pieces to take back")
        state = self.history[-count]
        del self.history[-count:]
        self.occupied, self.letters, self.pieces, self.rows, self.points = state

    def spawn(self, shape):
        """The state (turn, row, col) in which a shape appears in play."""
        piece = shape.turns[0]
        state = (0, self.height - piece.height, (self.width - piece.width) // 2)
        if not fits(self.occupied, self.width, piece, state[1], state[2]):
            raise GameError("no room")
        return state

    def move(self, shape, state, key):
        """The state after a key, or None if nothing happens."""
        turn, row, col = state
        piece = shape.turns[turn]
        if key in "lrd":
            new_row = row - (key == "d")
            new_col = col + {"l": -1, "r": 1, "d": 0}[key]
            if fits(self.occupied, self.width, piece, new_row, new_col):
                return turn, new_row, new_col
            return None
        new_turn = (turn + (1 if key == "t" else -1)) % 4
        turned = shape.turns[new_turn]
        new_row = row + piece.height - turned.height
        for new_col in (col, col - 1, col + 1):
            if fits(self.occupied, self.width, turned, new_row, new_col):
                return new_turn, new_row, new_col
        return None

    def resting(self, shape, state):
        """Where the shape lands if it just falls from this state."""
        turn, row, col = state
        return turn, fall_from(self.occupied, shape.turns[turn], row, col), col

    def reachable(self, shape):
        """Breadth first search: yields (state, keys), shortest and first first."""
        start = self.spawn(shape)
        seen = {start}
        queue = deque([(start, "")])
        while queue:
            state, keys = queue.popleft()
            yield state, keys
            for key in KEY_ORDER:
                following = self.move(shape, state, key)
                if following and following not in seen:
                    seen.add(following)
                    queue.append((following, keys + key))


def landing_cells(shape, state):
    turn, row, col = state
    return tuple((row + i, mask << col) for i, mask in enumerate(shape.turns[turn].masks))


def best_plan(board, letters, shapes):
    """(value, [(turn, col)]) of the best way to drop the letters, or None."""
    best = None
    moves = []
    width, height = board.width, board.height

    def search(occupied, index, points):
        nonlocal best
        if index == len(letters):
            heights, holes, bumps = measures(occupied, width)
            value = 10 * points - 4 * holes - sum(heights) - bumps
            if best is None or value > best[0]:
                best = (value, list(moves))
            return
        for turn, piece in shapes[letters[index]].distinct_turns():
            for col in range(width - piece.width + 1):
                row = fall_from(occupied, piece, height, col)
                if row + piece.height > height:
                    continue
                following = list(occupied)
                place(following, piece, row, col)
                _, gained = clear_rows(following, None, width, board.sticky)
                moves.append((turn, col))
                search(following, index + 1, points + gained)
                moves.pop()

    search(board.occupied, 0, 0)
    return best


# ---------------------------------------------------------------- fields

def number_field(low, high):
    def check(text):
        return bool(re.fullmatch(r"[0-9]+", text)) and low <= int(text) <= high
    return check


def pattern_field(pattern):
    def check(text):
        return bool(re.fullmatch(pattern, text))
    return check


LETTER = pattern_field(r"[A-Z]")

FIELDS = {
    "board": [number_field(4, 12), number_field(4, 24), pattern_field(r"plain|sticky")],
    "fill": [number_field(1, 24), pattern_field(r"[.A-Z]+")],
    "turns": [LETTER],
    "drop": [LETTER, number_field(0, 3), number_field(1, 12)],
    "play": [LETTER, pattern_field(r"[dlrtu]+|-")],
    "show": [],
    "stats": [],
    "undo": [number_field(1, 99)],
    "plan": [pattern_field(r"[A-Z]{1,3}")],
    "places": [LETTER],
    "route": [LETTER, number_field(0, 3), number_field(1, 24), number_field(1, 12)],
}
SHAPE_USERS = {"drop", "play", "turns", "plan", "places", "route"}


def validate(command, fields):
    if command == "shape":
        if not 2 <= len(fields) <= 5:
            raise GameError("wrong number of fields")
        if not LETTER(fields[0]):
            raise GameError(f"bad field {fields[0]}")
        for row in fields[1:]:
            if not re.fullmatch(r"[#.]{1,4}", row) or len(row) != len(fields[1]):
                raise GameError(f"bad field {row}")
        return
    if command not in FIELDS:
        raise GameError(f"unknown command {command}")
    if len(fields) != len(FIELDS[command]):
        raise GameError("wrong number of fields")
    for text, check in zip(fields, FIELDS[command]):
        if not check(text):
            raise GameError(f"bad field {text}")


# ---------------------------------------------------------------- game

class Game:
    def __init__(self):
        self.board = None
        self.shapes = {letter: Shape(rows) for letter, rows in START_SHAPES.items()}

    def run(self, command, fields):
        validate(command, fields)
        if command not in ("board", "shape", "turns") and self.board is None:
            raise GameError("no board")
        if command in SHAPE_USERS:
            for letter in fields[0]:
                if letter not in self.shapes:
                    raise GameError(f"unknown shape {letter}")
        return getattr(self, "do_" + command)(*fields) or []

    def do_board(self, width, height, mode):
        self.board = Board(int(width), int(height), mode == "sticky")

    def do_fill(self, row, text):
        board = self.board
        number = int(row)
        if number > board.height:
            raise GameError(f"no row {number}")
        if len(text) != board.width:
            raise GameError(f"row needs {board.width} characters")
        if "." not in text:
            raise GameError("row would be full")
        board.fill(number - 1, text)

    def do_shape(self, letter, *rows):
        columns = ["".join(column) for column in zip(*rows)]
        if any("#" not in edge for edge in (rows[0], rows[-1], columns[0], columns[-1])):
            raise GameError("shape has an empty edge")
        if not is_connected(rows):
            raise GameError("shape is in pieces")
        self.shapes[letter] = Shape(list(rows))

    def do_turns(self, letter):
        lines = []
        for turn, orientation in self.shapes[letter].distinct_turns():
            lines.append(f"turn {turn}")
            lines.extend(orientation.rows)
        return lines

    def land(self, letter, state):
        turn, row, col = state
        removed, points = self.board.land(letter, self.shapes[letter].turns[turn], row, col)
        text = f"{letter} turn {turn} lands at row {row + 1}, column {col + 1}"
        if removed:
            text += f", {removed} rows, {points} points"
        return [text]

    def do_drop(self, letter, turn, column):
        board = self.board
        piece = self.shapes[letter].turns[int(turn)]
        col = int(column) - 1
        if col + piece.width > board.width:
            raise GameError(f"column {col + 1} does not fit")
        row = fall_from(board.occupied, piece, board.height, col)
        if row + piece.height > board.height:
            raise GameError("no room")
        return self.land(letter, (int(turn), row, col))

    def do_play(self, letter, keys):
        board = self.board
        shape = self.shapes[letter]
        state = board.spawn(shape)
        for key in keys.replace("-", ""):
            following = board.move(shape, state, key)
            if following:
                state = following
            elif key == "d":
                break
        return self.land(letter, board.resting(shape, state))

    def do_show(self):
        board = self.board
        used = [y for y, mask in enumerate(board.occupied) if mask]
        if not used:
            return ["empty board"]
        return ["|" + "".join(board.letters[y]) + "|" for y in range(used[-1], -1, -1)]

    def do_stats(self):
        board = self.board
        heights, holes, bumps = measures(board.occupied, board.width)
        return ["heights " + " ".join(map(str, heights)),
                f"holes {holes}, bumps {bumps}, pieces {board.pieces}, "
                f"rows {board.rows}, points {board.points}"]

    def do_undo(self, count):
        self.board.undo(int(count))

    def do_plan(self, letters):
        best = best_plan(self.board, letters, self.shapes)
        if best is None:
            raise GameError("no room")
        value, moves = best
        steps = ", ".join(f"{letter} {turn} {col + 1}"
                          for letter, (turn, col) in zip(letters, moves))
        return [f"plan: {steps}, value {value}"]

    def do_places(self, letter):
        board = self.board
        shape = self.shapes[letter]
        played = {landing_cells(shape, board.resting(shape, state))
                  for state, _ in board.reachable(shape)}
        dropped = set()
        for turn, piece in enumerate(shape.turns):
            for col in range(board.width - piece.width + 1):
                row = fall_from(board.occupied, piece, board.height, col)
                if row + piece.height <= board.height:
                    dropped.add(landing_cells(shape, (turn, row, col)))
        return [f"{len(played)} places, {len(played - dropped)} covered"]

    def do_route(self, letter, turn, row, column):
        board = self.board
        shape = self.shapes[letter]
        target = (int(turn), int(row) - 1, int(column) - 1)
        for state, keys in board.reachable(shape):
            if board.resting(shape, state) == target:
                return [f"keys {keys or '-'}"]
        raise GameError("cannot be reached")


def main():
    game = Game()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in game.run(words[0], words[1:]):
                print(output)
        except GameError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
