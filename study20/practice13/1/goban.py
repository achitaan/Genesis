"""Referee games of Go: legality, captures, ko, and area scoring.

Input commands:

    size N [handicap H] [komi K]     start a game (N is 5, 7, 9, 13 or 19)
    B D4 / W C3                      a move by Black or White
    B pass / W pass                  two passes in a row end the game
    B resign
    undo                             take back the last move
    show                             print the board
    dead D4 E5 ...                   after the end: remove these groups
    score                            count the finished game
    groups                           list groups that can be captured next

Columns are letters without I and rows count from the bottom.
"""

import sys
from collections.abc import Iterator
from dataclasses import dataclass, field

BLACK = "B"
WHITE = "W"
EMPTY = "."
COLOUR_NAMES = {BLACK: "Black", WHITE: "White"}
STONES = {BLACK: "X", WHITE: "O", EMPTY: "."}

COLUMNS = "ABCDEFGHJKLMNOPQRST"
SIZES = (5, 7, 9, 13, 19)
DEFAULT_KOMI = 6.5

type Point = tuple[int, int]


class IllegalAction(Exception):
    """A command that the rules or the state of the game forbid."""


def opponent(colour: str) -> str:
    return WHITE if colour == BLACK else BLACK


def format_point(point: Point) -> str:
    column, row = point
    return f"{COLUMNS[column]}{row + 1}"


class Board:
    """An immutable position; playing returns a new board."""

    def __init__(self, size: int, stones: dict[Point, str] | None = None) -> None:
        self.size = size
        self.stones = stones or {}

    def __getitem__(self, point: Point) -> str:
        return self.stones.get(point, EMPTY)

    def __eq__(self, other: object) -> bool:
        return isinstance(other, Board) and self.stones == other.stones

    def points(self) -> Iterator[Point]:
        for row in range(self.size):
            for column in range(self.size):
                yield column, row

    def neighbours(self, point: Point) -> Iterator[Point]:
        column, row = point
        for x, y in (
            (column - 1, row),
            (column + 1, row),
            (column, row - 1),
            (column, row + 1),
        ):
            if 0 <= x < self.size and 0 <= y < self.size:
                yield x, y

    def region(self, start: Point) -> tuple[set[Point], set[Point]]:
        """Return the connected area of one colour and its border points."""
        colour = self[start]
        area = {start}
        border = set()
        pending = [start]
        while pending:
            for near in self.neighbours(pending.pop()):
                if self[near] != colour:
                    border.add(near)
                elif near not in area:
                    area.add(near)
                    pending.append(near)
        return area, border

    def regions(self, colours: str) -> Iterator[tuple[set[Point], set[Point]]]:
        """Yield every region whose colour is one of ``colours``."""
        seen: set[Point] = set()
        for point in self.points():
            if point not in seen and self[point] in colours:
                area, border = self.region(point)
                seen |= area
                yield area, border

    def liberties(self, point: Point) -> set[Point]:
        _, border = self.region(point)
        return {near for near in border if self[near] == EMPTY}

    def without(self, points: set[Point]) -> "Board":
        kept = {p: c for p, c in self.stones.items() if p not in points}
        return Board(self.size, kept)

    def play(self, colour: str, point: Point) -> tuple["Board", int]:
        """Place a stone; return the new board and the number captured."""
        if self[point] != EMPTY:
            raise IllegalAction(f"{format_point(point)} is occupied")
        board = Board(self.size, self.stones | {point: colour})
        captured: set[Point] = set()
        for near in self.neighbours(point):
            if board[near] == opponent(colour) and not board.liberties(near):
                captured |= board.region(near)[0]
        board = board.without(captured)
        if not board.liberties(point):
            raise IllegalAction(f"{format_point(point)} is suicide")
        return board, len(captured)

    def render(self) -> str:
        letters = " ".join(COLUMNS[: self.size])
        rows = [f"   {letters}"]
        for row in reversed(range(self.size)):
            cells = " ".join(STONES[self[x, row]] for x in range(self.size))
            rows.append(f"{row + 1:2} {cells}")
        return "\n".join(rows)


def handicap_points(size: int, count: int) -> list[Point]:
    """Return the traditional star points, in order of placement."""
    edge = 2 if size < 13 else 3
    far = size - 1 - edge
    corners = [(far, far), (edge, edge), (far, edge), (edge, far)]
    if size < 7 or not 2 <= count <= len(corners):
        raise IllegalAction(f"no handicap of {count} on size {size}")
    return corners[:count]


@dataclass(frozen=True)
class Position:
    """Everything needed to go back to an earlier moment."""

    board: Board
    to_move: str
    passes: int = 0
    captures: dict[str, int] = field(
        default_factory=lambda: {BLACK: 0, WHITE: 0}
    )


class Game:
    def __init__(self, size: int, handicap: int, komi: float) -> None:
        board = Board(size)
        first = BLACK
        if handicap:
            stones = dict.fromkeys(handicap_points(size, handicap), BLACK)
            board = Board(size, stones)
            first = WHITE
        self.komi = komi
        self.history = [Position(board, first)]
        self.resigned: str | None = None
        self.dead: set[Point] = set()

    @property
    def position(self) -> Position:
        return self.history[-1]

    @property
    def is_over(self) -> bool:
        return self.resigned is not None or self.position.passes == 2

    def parse_point(self, text: str) -> Point:
        size = self.position.board.size
        column = COLUMNS[:size].find(text[0].upper())
        row = int(text[1:]) if text[1:].isdecimal() else 0
        if column < 0 or not 1 <= row <= size:
            raise IllegalAction(f"'{text}' is not on the board")
        return column, row - 1

    def move(self, colour: str, action: str) -> None:
        if self.is_over:
            raise IllegalAction("the game is over")
        if action == "resign":
            self.resigned = colour
            return
        position = self.position
        if colour != position.to_move:
            raise IllegalAction(f"it is {COLOUR_NAMES[position.to_move]}'s turn")
        following = opponent(colour)
        if action == "pass":
            self.history.append(
                Position(
                    position.board,
                    following,
                    position.passes + 1,
                    position.captures,
                )
            )
            return

        board, captured = position.board.play(colour, self.parse_point(action))
        # Positional superko: no earlier whole-board position may return.
        if any(board == earlier.board for earlier in self.history):
            raise IllegalAction(f"{action} repeats a position (ko)")
        captures = position.captures | {
            colour: position.captures[colour] + captured
        }
        self.history.append(Position(board, following, 0, captures))
        if captured:
            print(f"{COLOUR_NAMES[colour]} {action} captures {captured}")

    def undo(self) -> None:
        if self.resigned is not None:
            self.resigned = None
        elif len(self.history) > 1:
            self.history.pop()
        else:
            raise IllegalAction("there is nothing to undo")
        self.dead.clear()

    def mark_dead(self, names: list[str]) -> None:
        if self.position.passes != 2:
            raise IllegalAction("dead stones are marked after two passes")
        board = self.position.board
        marked: set[Point] = set()
        for name in names:
            point = self.parse_point(name)
            if board[point] == EMPTY:
                raise IllegalAction(f"there is no stone at {name}")
            marked |= board.region(point)[0]
        self.dead |= marked

    def score(self) -> str:
        """Count stones and surrounded points for both players."""
        if self.resigned is not None:
            winner = COLOUR_NAMES[opponent(self.resigned)]
            return f"{winner} wins by resignation"
        if not self.is_over:
            raise IllegalAction("the game is not over")

        board = self.position.board.without(self.dead)
        totals = {BLACK: 0.0, WHITE: self.komi}
        for colour in board.stones.values():
            totals[colour] += 1
        neutral = 0
        for area, border in board.regions(EMPTY):
            owners = {board[point] for point in border}
            if len(owners) == 1:
                totals[owners.pop()] += len(area)
            else:
                neutral += len(area)

        margin = totals[BLACK] - totals[WHITE]
        summary = (
            f"Black {totals[BLACK]:g}, White {totals[WHITE]:g}, neutral {neutral}"
        )
        if margin == 0:
            return f"{summary}: a draw"
        winner = COLOUR_NAMES[BLACK if margin > 0 else WHITE]
        return f"{summary}: {winner} wins by {abs(margin):g}"

    def show(self) -> None:
        position = self.position
        print(position.board.render())
        captures = position.captures
        print(f"captures: Black {captures[BLACK]}, White {captures[WHITE]}")

    def show_groups_in_atari(self) -> None:
        board = self.position.board
        found = False
        for area, border in board.regions(BLACK + WHITE):
            liberties = [point for point in border if board[point] == EMPTY]
            if len(liberties) != 1:
                continue
            found = True
            stone = min(area)
            print(
                f"{COLOUR_NAMES[board[stone]]} group at {format_point(stone)} "
                f"(size {len(area)}) can be taken at "
                f"{format_point(liberties[0])}"
            )
        if not found:
            print("no group is in danger")


# --- Commands --------------------------------------------------------------


def start_game(words: list[str]) -> Game:
    size_text, *options = words
    if not size_text.isdecimal() or int(size_text) not in SIZES:
        raise IllegalAction(f"unsupported board size '{size_text}'")
    handicap = 0
    komi = DEFAULT_KOMI
    if len(options) % 2:
        raise IllegalAction("every option needs a value")
    for name, value in zip(options[::2], options[1::2]):
        try:
            match name:
                case "handicap":
                    handicap = int(value)
                case "komi":
                    komi = float(value)
                case _:
                    raise IllegalAction(f"unknown option '{name}'")
        except ValueError:
            raise IllegalAction(f"bad {name} '{value}'") from None
    return Game(int(size_text), handicap, komi)


def execute(game: Game, words: list[str]) -> None:
    match words:
        case ["B" | "W" as colour, action]:
            game.move(colour, action)
        case ["undo"]:
            game.undo()
        case ["show"]:
            game.show()
        case ["groups"]:
            game.show_groups_in_atari()
        case ["dead", *names] if names:
            game.mark_dead(names)
        case ["score"]:
            print(game.score())
        case _:
            raise IllegalAction(f"unknown command '{' '.join(words)}'")


def main() -> None:
    game: Game | None = None
    for line_number, line in enumerate(sys.stdin, 1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            if words[0] == "size" and len(words) > 1:
                game = start_game(words[1:])
                print(f"new game: {' '.join(words)}")
            elif game is None:
                raise IllegalAction("no game has been started")
            else:
                execute(game, words)
        except IllegalAction as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
