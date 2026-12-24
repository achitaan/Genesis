"""Referee recorded minesweeper games.

Input, one directive per line ('#' starts a comment):

    game NAME
    board ROWS            followed by ROWS lines of '.' and '*'
    random H W MINES SEED a generated board instead of 'board'
    open R C | flag R C | chord R C
    show

Coordinates are 1-based (row, column).
"""

import random
import sys
from dataclasses import dataclass, field
from enum import Enum

MAX_SIDE = 30


class MoveError(Exception):
    """A directive that cannot be applied; the game carries on."""


class State(Enum):
    PLAYING = "unfinished"
    WON = "won"
    LOST = "lost"


@dataclass
class Board:
    height: int
    width: int
    mines: frozenset
    opened: set = field(default_factory=set)
    flags: set = field(default_factory=set)
    state: State = State.PLAYING
    exploded: tuple | None = None

    def neighbours(self, cell):
        row, col = cell
        for r in range(max(0, row - 1), min(self.height, row + 2)):
            for c in range(max(0, col - 1), min(self.width, col + 2)):
                if (r, c) != cell:
                    yield r, c

    def adjacent_mines(self, cell):
        return sum(n in self.mines for n in self.neighbours(cell))

    @property
    def safe_cells(self):
        return self.height * self.width - len(self.mines)

    def _require_playing(self):
        if self.state is not State.PLAYING:
            raise MoveError(f"the game is already {self.state.value}")

    def toggle_flag(self, cell):
        self._require_playing()
        if cell in self.opened:
            raise MoveError("cannot flag an opened cell")
        self.flags ^= {cell}
        return "flagged" if cell in self.flags else "unflagged"

    def open(self, cell):
        self._require_playing()
        if cell in self.flags:
            raise MoveError("cell is flagged; unflag it first")
        if cell in self.opened:
            raise MoveError("cell is already open")
        return self._reveal([cell])

    def chord(self, cell):
        """Open all unflagged neighbours of a number whose flags are satisfied."""
        self._require_playing()
        if cell not in self.opened:
            raise MoveError("can only chord on an opened number")
        needed = self.adjacent_mines(cell)
        flagged = sum(n in self.flags for n in self.neighbours(cell))
        if needed == 0 or flagged != needed:
            raise MoveError(f"chord needs {needed} adjacent flags, found {flagged}")
        targets = [n for n in self.neighbours(cell)
                   if n not in self.flags and n not in self.opened]
        if not targets:
            raise MoveError("nothing left to open around that cell")
        return self._reveal(targets)

    def _reveal(self, targets):
        hit = next((t for t in targets if t in self.mines), None)
        if hit is not None:
            self.state, self.exploded = State.LOST, hit
            return f"BOOM at {hit[0] + 1},{hit[1] + 1}"
        before = len(self.opened)
        stack = list(targets)
        while stack:
            cell = stack.pop()
            if cell in self.opened or cell in self.flags:
                continue
            self.opened.add(cell)
            if self.adjacent_mines(cell) == 0:
                stack.extend(self.neighbours(cell))
        gained = len(self.opened) - before
        if len(self.opened) == self.safe_cells:
            self.state = State.WON
            return f"opened {gained}, board cleared"
        return f"opened {gained}"

    def symbol(self, cell):
        finished = self.state is not State.PLAYING
        if cell == self.exploded:
            return "X"
        if cell in self.flags:
            return "!" if finished and cell not in self.mines else "F"
        if cell in self.opened:
            count = self.adjacent_mines(cell)
            return str(count) if count else " "
        if finished and cell in self.mines:
            return "*"
        return "."

    def render(self):
        rule = "+" + "-" * self.width + "+"
        yield rule
        for r in range(self.height):
            yield "|" + "".join(self.symbol((r, c)) for c in range(self.width)) + "|"
        yield rule

    def three_bv(self):
        """Fewest left clicks that clear the board (the usual 3BV measure)."""
        cells = [(r, c) for r in range(self.height) for c in range(self.width)
                 if (r, c) not in self.mines]
        covered = set()
        clicks = 0
        for start in cells:
            if start in covered or self.adjacent_mines(start):
                continue
            clicks += 1
            covered.add(start)
            stack = [start]
            while stack:
                for n in self.neighbours(stack.pop()):
                    if n not in covered and n not in self.mines:
                        covered.add(n)
                        if not self.adjacent_mines(n):
                            stack.append(n)
        return clicks + sum(c not in covered for c in cells)

    def deductions(self):
        """Cells provably safe or mined from single-number and subset reasoning.

        Flags are ignored because the player may have placed them wrongly.
        """
        safe, mined = set(), set()
        while True:
            constraints = []
            for cell in sorted(self.opened):
                unknown = {n for n in self.neighbours(cell) if n not in self.opened}
                remaining = self.adjacent_mines(cell) - len(unknown & mined)
                unknown -= mined | safe
                if unknown:
                    constraints.append((frozenset(unknown), remaining))
            new_safe, new_mined = set(), set()
            for cells, count in constraints:
                if count == 0:
                    new_safe |= cells
                elif count == len(cells):
                    new_mined |= cells
                for other, other_count in constraints:
                    if cells < other:
                        rest = other - cells
                        if other_count == count:
                            new_safe |= rest
                        elif other_count - count == len(rest):
                            new_mined |= rest
            if new_safe <= safe and new_mined <= mined:
                return safe, mined
            safe |= new_safe
            mined |= new_mined


def parse_ints(words, count, what):
    if len(words) != count:
        raise MoveError(f"{what} expects {count} numbers")
    try:
        return [int(w) for w in words]
    except ValueError:
        raise MoveError(f"{what} expects whole numbers") from None


def check_size(height, width):
    if not (2 <= height <= MAX_SIDE and 2 <= width <= MAX_SIDE):
        raise MoveError(f"board sides must be between 2 and {MAX_SIDE}")


def explicit_board(rows):
    if not rows or any(len(r) != len(rows[0]) for r in rows):
        raise MoveError("board rows differ in length or are missing")
    if set("".join(rows)) - {".", "*"}:
        raise MoveError("board rows may contain only '.' and '*'")
    check_size(len(rows), len(rows[0]))
    mines = frozenset((r, c) for r, row in enumerate(rows)
                      for c, ch in enumerate(row) if ch == "*")
    if len(mines) == len(rows) * len(rows[0]):
        raise MoveError("board has no safe cell")
    return Board(len(rows), len(rows[0]), mines)


def random_board(words):
    height, width, count, seed = parse_ints(words, 4, "random")
    check_size(height, width)
    if not 0 < count < height * width:
        raise MoveError("mine count must leave at least one safe cell")
    cells = [(r, c) for r in range(height) for c in range(width)]
    return Board(height, width, frozenset(random.Random(seed).sample(cells, count)))


class Referee:
    def __init__(self):
        self.name = None
        self.board = None
        self.moves = 0
        self.rejected = 0
        self.results = []
        self.output = []

    def say(self, text):
        self.output.append(text)

    def finish_game(self):
        if self.name is None:
            return
        if self.board is None:
            self.say(f"  {self.name}: no board, game void")
        else:
            board = self.board
            self.results.append((self.name, board.state, self.moves, self.rejected,
                                 len(board.opened), board.safe_cells, board.three_bv()))
            self.say(f"  result: {board.state.value}")
            if board.state is State.PLAYING:
                self.hint()
            self.output.extend("  " + line for line in board.render())
        self.name = self.board = None

    def hint(self):
        safe, mined = self.board.deductions()

        def listing(cells):
            return " ".join(f"{r + 1},{c + 1}" for r, c in sorted(cells)[:8]) or "none"

        self.say(f"  provably safe: {listing(safe)}")
        self.say(f"  provably mined: {listing(mined)}")

    def start_game(self, words):
        self.finish_game()
        self.name = " ".join(words) or f"game-{len(self.results) + 1}"
        self.moves = self.rejected = 0
        self.say(f"game {self.name}")

    def install(self, board):
        if self.name is None:
            raise MoveError("no game is in progress")
        if self.board is not None:
            raise MoveError("this game already has a board")
        self.board = board
        self.say(f"  {board.height}x{board.width}, {len(board.mines)} mines")

    def move(self, verb, words):
        if self.board is None:
            raise MoveError("no board to play on")
        row, col = parse_ints(words, 2, verb)
        if not (1 <= row <= self.board.height and 1 <= col <= self.board.width):
            raise MoveError(f"{row},{col} is off the board")
        action = {"open": self.board.open, "flag": self.board.toggle_flag,
                  "chord": self.board.chord}[verb]
        outcome = action((row - 1, col - 1))
        self.moves += 1
        self.say(f"  {verb} {row},{col}: {outcome}")

    def run(self, lines):
        numbered = enumerate(lines, 1)
        for number, line in numbered:
            words = line.split("#", 1)[0].split()
            if not words:
                continue
            verb, args = words[0].lower(), words[1:]
            try:
                match verb:
                    case "game":
                        self.start_game(args)
                    case "board":
                        (count,) = parse_ints(args, 1, "board")
                        # Consume the rows even if the board turns out to be unusable.
                        rows = [next(numbered, (0, ""))[1].strip()
                                for _ in range(max(0, min(count, MAX_SIDE)))]
                        self.install(explicit_board(rows))
                    case "random":
                        self.install(random_board(args))
                    case "open" | "flag" | "chord":
                        self.move(verb, args)
                    case "show" | "hint":
                        if self.board is None:
                            raise MoveError("no board to show")
                        if verb == "hint":
                            self.hint()
                        else:
                            self.output.extend("  " + row for row in self.board.render())
                    case _:
                        raise MoveError(f"unknown directive {verb!r}")
            except MoveError as error:
                self.rejected += 1
                self.say(f"  line {number}: rejected: {error}")
        self.finish_game()

    def summary(self):
        yield ""
        yield f"{'game':<12}{'state':<12}{'moves':>6}{'bad':>5}{'cleared':>10}{'3BV':>5}"
        for name, state, moves, bad, opened, safe, bv in self.results:
            share = f"{100 * opened // safe}%"
            yield f"{name:<12}{state.value:<12}{moves:>6}{bad:>5}{share:>10}{bv:>5}"
        won = sum(r[1] is State.WON for r in self.results)
        yield f"won {won} of {len(self.results)}"


def main():
    referee = Referee()
    referee.run(sys.stdin.read().splitlines())
    print("\n".join([*referee.output, *referee.summary()]))


if __name__ == "__main__":
    main()
