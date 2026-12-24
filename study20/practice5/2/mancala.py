"""Kalah (mancala) with a small stable of computer players.

The board is a tuple of 14 counts: pits 0-5 and store 6 belong to South,
pits 7-12 and store 13 to North. Players refer to their own pits as 1-6,
counted in sowing direction. The last seed in your own store earns another
turn; the last seed in your own empty pit captures the pit opposite.
"""

import sys
from dataclasses import dataclass, field
from typing import NamedTuple, Protocol

PITS = 6
STORES = (6, 13)
NAMES = ("South", "North")
Board = tuple[int, ...]


class IllegalMove(Exception):
    pass


class Position(NamedTuple):
    board: Board
    turn: int  # 0 for South, 1 for North

    @classmethod
    def initial(cls, seeds: int) -> "Position":
        side = (seeds,) * PITS + (0,)
        return cls(side + side, 0)

    def pits(self, player: int) -> range:
        return range(player * 7, player * 7 + PITS)

    def moves(self) -> list[int]:
        """Pit numbers, 1 to 6, that the player to move may choose."""
        return [n for n, pit in enumerate(self.pits(self.turn), 1) if self.board[pit]]

    @property
    def over(self) -> bool:
        return not any(sum(self.board[i] for i in self.pits(p)) for p in (0, 1))

    @property
    def lead(self) -> int:
        """South's store minus North's."""
        return self.board[STORES[0]] - self.board[STORES[1]]


class Result(NamedTuple):
    position: Position
    captured: int
    again: bool


def play(position: Position, move: int) -> Result:
    board, turn = list(position.board), position.turn
    own_store, other_store = STORES[turn], STORES[1 - turn]
    pit = turn * 7 + move - 1
    if not 1 <= move <= PITS:
        raise IllegalMove(f"there is no pit {move}")
    if not board[pit]:
        raise IllegalMove(f"pit {move} is empty")

    seeds, board[pit] = board[pit], 0
    while seeds:
        pit = (pit + 1) % 14
        if pit != other_store:
            board[pit] += 1
            seeds -= 1

    captured = 0
    opposite = 12 - pit
    if pit in position.pits(turn) and board[pit] == 1 and board[opposite]:
        captured = board[opposite] + 1
        board[own_store] += captured
        board[pit] = board[opposite] = 0

    again = pit == own_store
    following = Position(tuple(board), turn if again else 1 - turn)
    return Result(sweep_if_finished(following), captured, again)


def sweep_if_finished(position: Position) -> Position:
    """When either side is empty the remaining seeds go to their owner."""
    board = list(position.board)
    if all(any(board[i] for i in position.pits(p)) for p in (0, 1)):
        return position
    for player in (0, 1):
        for pit in position.pits(player):
            board[STORES[player]] += board[pit]
            board[pit] = 0
    return position._replace(board=tuple(board))


# --- computer players -----------------------------------------------------


class Strategy(Protocol):
    def choose(self, position: Position) -> int: ...

    def __str__(self) -> str: ...


class Rightmost:
    """Always plays the pit nearest its store."""

    def choose(self, position: Position) -> int:
        return position.moves()[-1]

    def __str__(self) -> str:
        return "rightmost"


class Greedy:
    """Maximises the immediate gain, then prefers extra turns."""

    def choose(self, position: Position) -> int:
        store = STORES[position.turn]

        def appeal(move: int) -> tuple[int, bool, int]:
            result = play(position, move)
            return result.position.board[store], result.again, move

        return max(position.moves(), key=appeal)

    def __str__(self) -> str:
        return "greedy"


@dataclass(frozen=True)
class Minimax:
    """Alpha-beta search to a fixed depth."""

    depth: int

    def choose(self, position: Position) -> int:
        def score(move: int) -> int:
            value = self.value(play(position, move).position, self.depth - 1)
            return value if position.turn == 0 else -value

        return max(position.moves(), key=score)

    def value(self, position: Position, depth: int, low: int = -99, high: int = 99) -> int:
        if depth == 0 or position.over:
            return position.lead
        for move in position.moves():
            value = self.value(play(position, move).position, depth - 1, low, high)
            if position.turn == 0:
                low = max(low, value)
            else:
                high = min(high, value)
            if low >= high:
                break
        return low if position.turn == 0 else high

    def __str__(self) -> str:
        return f"minimax {self.depth}"


def make_strategy(words: list[str]) -> Strategy:
    match words:
        case ["rightmost"]:
            return Rightmost()
        case ["greedy"]:
            return Greedy()
        case ["minimax", depth] if depth.isdecimal() and 1 <= int(depth) <= 8:
            return Minimax(int(depth))
        case ["minimax", *_]:
            raise ValueError("minimax needs a depth from 1 to 8")
    raise ValueError(f"unknown player '{' '.join(words)}'")


# --- the table ------------------------------------------------------------


@dataclass
class Match:
    position: Position
    past: list[tuple[Position, int]] = field(default_factory=list)

    def move(self, number: int) -> None:
        if self.position.over:
            raise IllegalMove("the game is over")
        result = play(self.position, number)
        name = NAMES[self.position.turn]
        self.past.append((self.position, number))
        self.position = result.position
        text = f"{name} plays {number}"
        if result.captured:
            text += f", capturing {result.captured}"
        if result.again and not self.position.over:
            text += ", and moves again"
        print(text)
        if self.position.over:
            self.announce()

    def announce(self) -> None:
        south, north = (self.position.board[store] for store in STORES)
        if south == north:
            print(f"game over: a draw at {south} each")
        else:
            winner = NAMES[0] if south > north else NAMES[1]
            print(f"game over: {winner} wins {max(south, north)} to {min(south, north)}")

    def undo(self) -> None:
        if not self.past:
            raise IllegalMove("nothing to undo")
        self.position, number = self.past.pop()
        print(f"took back {NAMES[self.position.turn]}'s {number}")

    def show(self) -> None:
        board = self.position.board
        north = " ".join(f"{n:>2}" for n in reversed(board[7:13]))
        south = " ".join(f"{n:>2}" for n in board[:6])
        print(f"      {north}")
        print(f"  {board[13]:>2}{' ' * 21}{board[6]:>2}")
        print(f"      {south}")
        if not self.position.over:
            print(f"  {NAMES[self.position.turn]} to move")

    def history(self) -> None:
        turns = [f"{NAMES[position.turn][0]}{move}" for position, move in self.past]
        print("moves:", " ".join(turns) or "none")


def auto_play(match: Match, players: list[Strategy], limit: int | None) -> None:
    made = 0
    while not match.position.over and (limit is None or made < limit):
        match.move(players[match.position.turn].choose(match.position))
        made += 1
    if not made:
        raise IllegalMove("the game is over")


def tournament(entries: list[Strategy], seeds: int) -> None:
    """Every pair plays twice, once from each side."""
    points = [0] * len(entries)
    for south, first in enumerate(entries):
        for north, second in enumerate(entries):
            if south == north:
                continue
            position = Position.initial(seeds)
            while not position.over:
                player = (first, second)[position.turn]
                position = play(position, player.choose(position)).position
            print(f"  {first} v {second}: {position.board[6]}-{position.board[13]}")
            points[south] += (position.lead > 0) * 2 + (position.lead == 0)
            points[north] += (position.lead < 0) * 2 + (position.lead == 0)
    for score, entry in sorted(zip(points, map(str, entries)), key=lambda p: (-p[0], p[1])):
        print(f"  {score:>2} points  {entry}")


def parse_count(text: str, low: int, high: int) -> int:
    if not text.isdecimal() or not low <= int(text) <= high:
        raise ValueError(f"expected a number from {low} to {high}, got '{text}'")
    return int(text)


def main() -> None:
    match_ = Match(Position.initial(4))
    players: list[Strategy] = [Greedy(), Greedy()]
    for number, line in enumerate(sys.stdin, 1):
        try:
            match line.split():
                case [] | ["--", *_]:
                    pass
                case ["new"]:
                    match_ = Match(Position.initial(4))
                    print("new game, 4 seeds per pit")
                case ["new", seeds]:
                    match_ = Match(Position.initial(parse_count(seeds, 1, 6)))
                    print(f"new game, {seeds} seeds per pit")
                case ["player", ("south" | "north") as side, *words]:
                    players[side == "north"] = make_strategy(words)
                    print(f"{side.capitalize()} is played by {' '.join(words)}")
                case ["move", *pits] if pits:
                    for pit in pits:
                        match_.move(parse_count(pit, 0, 99))
                case ["auto"]:
                    auto_play(match_, players, None)
                case ["auto", limit]:
                    auto_play(match_, players, parse_count(limit, 1, 500))
                case ["hint"]:
                    if match_.position.over:
                        raise IllegalMove("the game is over")
                    print(f"try pit {Minimax(6).choose(match_.position)}")
                case ["undo"]:
                    match_.undo()
                case ["show"]:
                    match_.show()
                case ["history"]:
                    match_.history()
                case ["tournament", seeds]:
                    print("tournament")
                    entries = [Rightmost(), Greedy(), Minimax(2), Minimax(4)]
                    tournament(entries, parse_count(seeds, 1, 6))
                case [command, *_]:
                    raise ValueError(f"cannot understand '{command}' command")
        except (IllegalMove, ValueError) as error:
            print(f"?? line {number}: {error}")


if __name__ == "__main__":
    main()
