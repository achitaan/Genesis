"""Sokoban: load levels, play moves, undo them, and solve small levels.

A level is entered as 'level NAME', its rows, and 'end'. Symbols are the usual
ones: # wall, . goal, $ box, * box on goal, @ player, + player on goal, and
either a space or - for floor.
"""

import sys
from collections import deque
from dataclasses import dataclass

STEPS = {"u": (-1, 0), "d": (1, 0), "l": (0, -1), "r": (0, 1)}
SYMBOLS = set("#.$*@+- ")
SEARCH_LIMIT = 200_000

Cell = tuple[int, int]


class PuzzleError(Exception):
    pass


@dataclass(frozen=True)
class State:
    player: Cell
    boxes: frozenset[Cell]


@dataclass(frozen=True)
class Level:
    name: str
    walls: frozenset[Cell]
    goals: frozenset[Cell]
    start: State
    height: int
    width: int

    @classmethod
    def parse(cls, name: str, rows: list[str]) -> "Level":
        cells: dict[str, set[Cell]] = {symbol: set() for symbol in SYMBOLS}
        for r, row in enumerate(rows):
            for c, symbol in enumerate(row):
                if symbol not in SYMBOLS:
                    raise PuzzleError(f"unknown symbol '{symbol}' in row {r + 1}")
                cells[symbol].add((r, c))
        players = cells["@"] | cells["+"]
        boxes = cells["$"] | cells["*"]
        goals = cells["."] | cells["*"] | cells["+"]
        if len(players) != 1:
            raise PuzzleError(f"need exactly one player, found {len(players)}")
        if not boxes or len(boxes) != len(goals):
            raise PuzzleError(f"{len(boxes)} boxes do not match {len(goals)} goals")
        level = cls(name, frozenset(cells["#"]), frozenset(goals),
                    State(players.pop(), frozenset(boxes)),
                    len(rows), max(map(len, rows)))
        level.check_enclosed()
        return level

    def check_enclosed(self) -> None:
        """Flood fill from the player; escaping the grid means a missing wall."""
        seen = {self.start.player}
        pending = [self.start.player]
        while pending:
            r, c = pending.pop()
            if not (0 <= r < self.height and 0 <= c < self.width):
                raise PuzzleError("the level is not enclosed by walls")
            for dr, dc in STEPS.values():
                cell = (r + dr, c + dc)
                if cell not in seen and cell not in self.walls:
                    seen.add(cell)
                    pending.append(cell)

    def solved(self, state: State) -> bool:
        return state.boxes == self.goals

    def move(self, state: State, step: str) -> tuple[State, bool] | None:
        """Return the next state and whether a box moved, or None if blocked."""
        dr, dc = STEPS[step]
        r, c = state.player
        ahead, beyond = (r + dr, c + dc), (r + 2 * dr, c + 2 * dc)
        if ahead in self.walls:
            return None
        if ahead not in state.boxes:
            return State(ahead, state.boxes), False
        if beyond in self.walls or beyond in state.boxes:
            return None
        return State(ahead, state.boxes - {ahead} | {beyond}), True

    def cornered(self, box: Cell) -> bool:
        """A box in a corner that is not a goal can never move again."""
        r, c = box
        vertical = (r - 1, c) in self.walls or (r + 1, c) in self.walls
        horizontal = (r, c - 1) in self.walls or (r, c + 1) in self.walls
        return vertical and horizontal and box not in self.goals

    def draw(self, state: State) -> str:
        def symbol(cell: Cell) -> str:
            goal = cell in self.goals
            if cell in self.walls:
                return "#"
            if cell in state.boxes:
                return "*" if goal else "$"
            if cell == state.player:
                return "+" if goal else "@"
            return "." if goal else " "

        rows = ("".join(symbol((r, c)) for c in range(self.width))
                for r in range(self.height))
        return "\n".join(f"    {row.rstrip()}" for row in rows)


def solve(level: Level, start: State) -> str | None:
    """Breadth-first search for a shortest move sequence."""
    parents: dict[State, tuple[State, str] | None] = {start: None}
    queue = deque([start])
    while queue:
        state = queue.popleft()
        if level.solved(state):
            path = []
            while (link := parents[state]) is not None:
                state, step = link
                path.append(step)
            return "".join(reversed(path))
        for step in STEPS:
            outcome = level.move(state, step)
            if outcome is None or outcome[0] in parents:
                continue
            following, pushed = outcome
            if pushed and any(map(level.cornered, following.boxes - state.boxes)):
                continue
            parents[following] = (state, step)
            queue.append(following)
        if len(parents) > SEARCH_LIMIT:
            raise PuzzleError("too many positions to search")
    return None


@dataclass
class Game:
    level: Level
    history: list[State]
    pushes: list[bool]

    @classmethod
    def begin(cls, level: Level) -> "Game":
        return cls(level, [level.start], [])

    @property
    def state(self) -> State:
        return self.history[-1]

    def play(self, steps: str) -> str:
        for position, step in enumerate(steps, 1):
            outcome = self.level.move(self.state, step)
            if outcome is None:
                return f"blocked at move {position} ({step}); {position - 1} made"
            state, pushed = outcome
            self.history.append(state)
            self.pushes.append(pushed)
            if self.level.solved(state):
                return f"solved in {len(self.pushes)} moves, {sum(self.pushes)} pushes!"
        return f"{len(steps)} made"

    def undo(self, count: int) -> int:
        count = min(count, len(self.pushes))
        if count:
            del self.history[-count:]
            del self.pushes[-count:]
        return count

    def summary(self) -> str:
        placed = len(self.state.boxes & self.level.goals)
        return (f"{self.level.name}: {len(self.pushes)} moves, {sum(self.pushes)} pushes, "
                f"{placed}/{len(self.level.goals)} boxes home")


class Sokoban:
    def __init__(self) -> None:
        self.levels: dict[str, Level] = {}
        self.game: Game | None = None

    def current(self) -> Game:
        if self.game is None:
            raise PuzzleError("no level is being played (use 'start NAME')")
        return self.game

    def add_level(self, name: str, rows: list[str]) -> None:
        if not rows:
            raise PuzzleError(f"level {name} is empty")
        self.levels[name] = Level.parse(name, rows)
        print(f"level {name} loaded")

    def command(self, words: list[str]) -> None:
        match words:
            case ["start", name]:
                if name not in self.levels:
                    raise PuzzleError(f"no level named '{name}'")
                self.game = Game.begin(self.levels[name])
                print(f"playing {name}")
                self.show()
            case ["play", *groups] if groups:
                steps = "".join(groups).lower()
                if bad := sorted(set(steps) - set(STEPS)):
                    raise PuzzleError(f"moves are u, d, l and r, not '{''.join(bad)}'")
                game = self.current()
                if game.level.solved(game.state):
                    raise PuzzleError("the level is already solved; undo or restart")
                print(game.play(steps))
                self.show()
            case ["undo"] | ["undo", _]:
                count = words[1] if len(words) == 2 else "1"
                if not count.isdecimal() or count == "0":
                    raise PuzzleError(f"cannot undo '{count}' moves")
                print(f"undid {self.current().undo(int(count))}")
            case ["restart"]:
                self.game = Game.begin(self.current().level)
                print("back to the start")
            case ["show"]:
                self.show()
            case ["status"]:
                print(self.current().summary())
            case ["hint"]:
                self.hint()
            case ["levels"]:
                for level in self.levels.values():
                    print(f"{level.name}: {level.width}x{level.height}, "
                          f"{len(level.goals)} boxes")
            case [name, *_]:
                raise PuzzleError(f"cannot understand '{name}' here")

    def show(self) -> None:
        game = self.current()
        print(game.level.draw(game.state))

    def hint(self) -> None:
        game = self.current()
        answer = solve(game.level, game.state)
        if answer is None:
            print("this position cannot be solved")
        elif answer:
            print(f"solvable in {len(answer)}: {answer}")
        else:
            print("already solved")


def read_level(lines) -> list[str]:
    rows = []
    for _, line in lines:
        row = line.rstrip()
        if row == "end":
            return rows
        rows.append(row)
    raise PuzzleError("input ended inside a level")


def main() -> None:
    sokoban = Sokoban()
    lines = enumerate(sys.stdin, 1)
    for number, line in lines:
        words = line.split()
        if not words or words[0].startswith(";"):
            continue
        try:
            if words[0] == "level":
                rows = read_level(lines)
                if len(words) != 2:
                    raise PuzzleError("usage: level NAME")
                sokoban.add_level(words[1], rows)
            else:
                sokoban.command(words)
        except PuzzleError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
