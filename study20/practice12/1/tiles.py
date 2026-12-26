"""Sliding-tile puzzle workbench with undo, redo and an A* solver.

Commands (one per line, '#' starts a comment):

    board NAME ROWSxCOLS CELLS...   define a board; '.' or 0 is the gap
    use NAME                        switch to a board
    move DIRS                       slide tiles, e.g. "move ULDR"
    tap TILE                        slide the tile next to the gap
    undo [N] / redo [N]             step through the history
    shuffle SEED STEPS              apply a reproducible random walk
    hint                            show the best next move
    solve [LIMIT]                   solve optimally, visiting at most LIMIT nodes
    show / status / history / reset
"""

from __future__ import annotations

import heapq
import random
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum
from functools import cached_property
from itertools import count

DEFAULT_NODE_LIMIT = 50_000
MAX_SIDE = 6
MAX_SHUFFLE = 10_000


class PuzzleError(Exception):
    """A problem with user input that is reported and then skipped."""


class Direction(Enum):
    """Direction in which a tile travels; the gap travels the other way."""

    UP = ("U", 1, 0)
    DOWN = ("D", -1, 0)
    LEFT = ("L", 0, 1)
    RIGHT = ("R", 0, -1)

    def __init__(self, letter: str, gap_row: int, gap_col: int) -> None:
        self.letter = letter
        self.gap_row = gap_row
        self.gap_col = gap_col

    @property
    def opposite(self) -> Direction:
        return _OPPOSITES[self]

    @classmethod
    def from_letter(cls, letter: str) -> Direction:
        for direction in cls:
            if direction.letter == letter.upper():
                return direction
        raise PuzzleError(f"unknown direction {letter!r}")


_OPPOSITES = {
    Direction.UP: Direction.DOWN,
    Direction.DOWN: Direction.UP,
    Direction.LEFT: Direction.RIGHT,
    Direction.RIGHT: Direction.LEFT,
}


@dataclass(frozen=True)
class Board:
    """Immutable arrangement of tiles; 0 marks the gap."""

    rows: int
    cols: int
    cells: tuple[int, ...]

    @classmethod
    def parse(cls, size: str, tokens: list[str]) -> Board:
        try:
            rows, cols = (int(part) for part in size.lower().split("x"))
        except ValueError:
            raise PuzzleError(f"bad board size {size!r}, expected ROWSxCOLS") from None
        if not (2 <= rows <= MAX_SIDE and 2 <= cols <= MAX_SIDE):
            raise PuzzleError(f"board sides must be between 2 and {MAX_SIDE}")
        try:
            cells = tuple(0 if token == "." else int(token) for token in tokens)
        except ValueError:
            raise PuzzleError("cells must be numbers or '.'") from None
        if sorted(cells) != list(range(rows * cols)):
            raise PuzzleError(f"cells must be 1..{rows * cols - 1} and one gap, each once")
        return cls(rows, cols, cells)

    @cached_property
    def gap(self) -> int:
        return self.cells.index(0)

    @cached_property
    def goal(self) -> tuple[int, ...]:
        return (*range(1, self.rows * self.cols), 0)

    @property
    def is_solved(self) -> bool:
        return self.cells == self.goal

    @cached_property
    def is_solvable(self) -> bool:
        """Apply the standard inversion-parity test."""
        tiles = [cell for cell in self.cells if cell]
        inversions = sum(
            left > right
            for index, left in enumerate(tiles)
            for right in tiles[index + 1:]
        )
        if self.cols % 2:
            return inversions % 2 == 0
        rows_below_gap = self.rows - 1 - self.gap // self.cols
        return (inversions + rows_below_gap) % 2 == 0

    @cached_property
    def distance(self) -> int:
        """Manhattan distance to the goal, an admissible heuristic."""
        total = 0
        for index, tile in enumerate(self.cells):
            if tile:
                row, col = divmod(index, self.cols)
                goal_row, goal_col = divmod(tile - 1, self.cols)
                total += abs(row - goal_row) + abs(col - goal_col)
        return total

    def slide(self, direction: Direction) -> Board | None:
        """Return the board after a slide, or None if a wall is in the way."""
        row, col = divmod(self.gap, self.cols)
        row += direction.gap_row
        col += direction.gap_col
        if not (0 <= row < self.rows and 0 <= col < self.cols):
            return None
        source = row * self.cols + col
        cells = list(self.cells)
        cells[self.gap], cells[source] = cells[source], 0
        return Board(self.rows, self.cols, tuple(cells))

    def neighbours(self) -> Iterator[tuple[Direction, Board]]:
        for direction in Direction:
            if (board := self.slide(direction)) is not None:
                yield direction, board

    def render(self) -> str:
        width = len(str(self.rows * self.cols - 1))
        labels = [str(cell) if cell else "." for cell in self.cells]
        return "\n".join(
            "  " + " ".join(f"{label:>{width}}" for label in labels[at:at + self.cols])
            for at in range(0, len(labels), self.cols)
        )


@dataclass(frozen=True)
class Solution:
    moves: tuple[Direction, ...]
    visited: int

    def __str__(self) -> str:
        return letters(self.moves) or "(none)"


def letters(moves: tuple[Direction, ...] | list[Direction]) -> str:
    return "".join(move.letter for move in moves)


def solve(start: Board, node_limit: int = DEFAULT_NODE_LIMIT) -> Solution:
    """Find a shortest solution with A*."""
    if not start.is_solvable:
        raise PuzzleError("this board cannot be solved")
    tie_breaker = count()
    frontier = [(start.distance, next(tie_breaker), 0, start)]
    parents: dict[Board, tuple[Board, Direction] | None] = {start: None}
    costs = {start: 0}
    visited = 0
    while frontier:
        _, _, cost, board = heapq.heappop(frontier)
        if cost > costs[board]:
            continue
        if board.is_solved:
            return Solution(_trace(parents, board), visited)
        visited += 1
        if visited > node_limit:
            raise PuzzleError(f"gave up after {node_limit} positions")
        for direction, neighbour in board.neighbours():
            new_cost = cost + 1
            if new_cost < costs.get(neighbour, sys.maxsize):
                costs[neighbour] = new_cost
                parents[neighbour] = (board, direction)
                priority = new_cost + neighbour.distance
                heapq.heappush(frontier, (priority, next(tie_breaker), new_cost, neighbour))
    raise PuzzleError("no solution found")


def _trace(
    parents: dict[Board, tuple[Board, Direction] | None], board: Board
) -> tuple[Direction, ...]:
    moves: list[Direction] = []
    while (step := parents[board]) is not None:
        board, direction = step
        moves.append(direction)
    return tuple(reversed(moves))


@dataclass
class Game:
    """A board being played, together with its undo and redo stacks."""

    name: str
    start: Board
    board: Board = field(init=False)
    done: list[Direction] = field(default_factory=list)
    undone: list[Direction] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.board = self.start

    def play(self, moves: list[Direction]) -> None:
        """Apply all the moves, or none of them if any is blocked."""
        board = self.board
        for number, move in enumerate(moves, start=1):
            following = board.slide(move)
            if following is None:
                raise PuzzleError(f"move {number} ({move.letter}) is blocked; nothing moved")
            board = following
        self.board = board
        self.done.extend(moves)
        self.undone.clear()

    def tap(self, tile: int) -> Direction:
        for direction, board in self.board.neighbours():
            if tile and board.cells[self.board.gap] == tile:
                self.play([direction])
                return direction
        raise PuzzleError(f"tile {tile} is not next to the gap")

    def undo(self, steps: int) -> int:
        return self._replay(self.done, self.undone, steps, lambda move: move.opposite)

    def redo(self, steps: int) -> int:
        return self._replay(self.undone, self.done, steps, lambda move: move)

    def _replay(
        self,
        source: list[Direction],
        target: list[Direction],
        steps: int,
        transform: Callable[[Direction], Direction],
    ) -> int:
        steps = min(steps, len(source))
        for _ in range(steps):
            move = source.pop()
            following = self.board.slide(transform(move))
            assert following is not None, "history is inconsistent with the board"
            self.board = following
            target.append(move)
        return steps

    def shuffle(self, seed: int, steps: int) -> None:
        rng = random.Random(seed)
        board, moves = self.board, []
        for _ in range(steps):
            options = [
                (move, following)
                for move, following in board.neighbours()
                if not moves or move is not moves[-1].opposite
            ]
            move, board = rng.choice(options)
            moves.append(move)
        self.play(moves)


def parse_count(text: str, what: str, maximum: int = 10**9) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= maximum:
        raise PuzzleError(f"{what} must be a whole number from 1 to {maximum}")
    return int(text)


class Session:
    """Interprets commands and keeps the set of named games."""

    def __init__(self) -> None:
        self.games: dict[str, Game] = {}
        self.current: Game | None = None

    @property
    def game(self) -> Game:
        if self.current is None:
            raise PuzzleError("no board selected")
        return self.current

    def execute(self, line: str) -> str:
        command, *args = line.split()
        handler = getattr(self, f"do_{command.lower()}", None)
        if handler is None:
            raise PuzzleError(f"unknown command {command!r}")
        return handler(args)

    def do_board(self, args: list[str]) -> str:
        if len(args) < 3:
            raise PuzzleError("usage: board NAME ROWSxCOLS CELLS...")
        name, size, *cells = args
        self.current = self.games[name] = Game(name, Board.parse(size, cells))
        return f"board {name} ready\n{self.current.board.render()}"

    def do_use(self, args: list[str]) -> str:
        name = " ".join(args)
        if name not in self.games:
            raise PuzzleError(f"no board named {name!r}")
        self.current = self.games[name]
        return f"using {name}"

    def do_move(self, args: list[str]) -> str:
        moves = [Direction.from_letter(letter) for letter in "".join(args)]
        if not moves:
            raise PuzzleError("usage: move DIRS")
        self.game.play(moves)
        return self._after(f"moved {letters(moves)}")

    def do_tap(self, args: list[str]) -> str:
        tile = parse_count(" ".join(args), "tile")
        return self._after(f"tile {tile} slid {self.game.tap(tile).name.lower()}")

    def do_undo(self, args: list[str]) -> str:
        steps = self.game.undo(parse_count(args[0], "count") if args else 1)
        return self._after(f"undid {steps}") if steps else "nothing to undo"

    def do_redo(self, args: list[str]) -> str:
        steps = self.game.redo(parse_count(args[0], "count") if args else 1)
        return self._after(f"redid {steps}") if steps else "nothing to redo"

    def do_shuffle(self, args: list[str]) -> str:
        if len(args) != 2:
            raise PuzzleError("usage: shuffle SEED STEPS")
        seed = parse_count(args[0], "seed")
        steps = parse_count(args[1], "steps", MAX_SHUFFLE)
        self.game.shuffle(seed, steps)
        return self._after(f"shuffled {steps} steps with seed {seed}")

    def do_hint(self, _args: list[str]) -> str:
        solution = solve(self.game.board)
        if not solution.moves:
            return "already solved"
        return f"hint: {solution.moves[0].letter} ({len(solution.moves)} to go)"

    def do_solve(self, args: list[str]) -> str:
        limit = parse_count(args[0], "limit") if args else DEFAULT_NODE_LIMIT
        solution = solve(self.game.board, limit)
        self.game.play(list(solution.moves))
        summary = f"solution {solution}: {len(solution.moves)} moves, {solution.visited} visited"
        return self._after(summary)

    def do_show(self, _args: list[str]) -> str:
        return f"{self.game.name}:\n{self.game.board.render()}"

    def do_status(self, _args: list[str]) -> str:
        lines = []
        for name, game in sorted(self.games.items()):
            marker = "*" if game is self.current else " "
            if game.board.is_solved:
                state = "solved"
            else:
                state = "open" if game.board.is_solvable else "impossible"
            lines.append(
                f"{marker} {name:<8} {game.board.rows}x{game.board.cols} {state:<10} "
                f"moves={len(game.done)} redo={len(game.undone)} distance={game.board.distance}"
            )
        return "\n".join(lines) or "no boards"

    def do_history(self, _args: list[str]) -> str:
        done, undone = letters(self.game.done), letters(self.game.undone[::-1])
        return f"history: {done or '-'} | {undone or '-'}"

    def do_reset(self, _args: list[str]) -> str:
        self.current = self.games[self.game.name] = Game(self.game.name, self.game.start)
        return self._after("reset")

    def _after(self, message: str) -> str:
        suffix = "\n  solved!" if self.game.board.is_solved else ""
        return f"{message}\n{self.game.board.render()}{suffix}"


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            print(session.execute(line))
        except PuzzleError as error:
            print(f"line {number}: error: {error}")


if __name__ == "__main__":
    main()
