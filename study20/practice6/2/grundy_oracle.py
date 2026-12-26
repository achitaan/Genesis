"""Analyse impartial games through Sprague-Grundy theory.

Game definitions:
    subtract NAME k1,k2,...          take that many tokens from a heap
    octal NAME 0.d1d2d3...           an octal game code (digits 0-7)
    wythoff NAME                     two heaps: take from one, or equal from both
    chomp NAME                       positions are row lengths, e.g. 4,3,1
Queries:
    grundy NAME FIRST LAST           table of values and the detected period
    solve NAME:SIZE ...              who wins a sum of games, and how
    cold NAME LIMIT                  losing positions of a two-heap game
    play NAME:SIZE ...               perfect play until the game ends
    misere HEAP ...                  ordinary nim, last to move loses
"""

from __future__ import annotations

import sys
from abc import ABC, abstractmethod
from functools import cache, reduce
from itertools import count
from operator import xor
from typing import Hashable, Iterable, Iterator, Sequence

MAX_HEAP = 600
MAX_CHOMP = 24

Position = Hashable
Summand = tuple["Game", Position]


class OracleError(Exception):
    pass


def mex(values: Iterable[int]) -> int:
    present = set(values)
    return next(n for n in count() if n not in present)


def nim_sum(values: Iterable[int]) -> int:
    return reduce(xor, values, 0)


class Game(ABC):
    """An impartial game. A move turns one position into a tuple of
    independent positions of the same game."""

    def __init__(self, name: str) -> None:
        self.name = name
        self.grundy = cache(self._grundy)

    @abstractmethod
    def options(self, position: Position) -> Iterator[tuple[Position, ...]]:
        ...

    @abstractmethod
    def parse(self, text: str) -> Position:
        ...

    def show(self, position: Position) -> str:
        return str(position)

    def _grundy(self, position: Position) -> int:
        return mex(
            nim_sum(map(self.grundy, parts)) for parts in self.options(position)
        )


class HeapGame(Game):
    def parse(self, text: str) -> int:
        if not text.isdigit() or int(text) > MAX_HEAP:
            raise OracleError(f"heap size '{text}' must be 0 to {MAX_HEAP}")
        return int(text)

    def table(self, last: int) -> list[int]:
        # filling upward keeps the recursion shallow
        return [self.grundy(n) for n in range(last + 1)]

    def grundy_at(self, position: int) -> int:
        return self.table(position)[-1]


class Subtraction(HeapGame):
    def __init__(self, name: str, spec: str) -> None:
        super().__init__(name)
        try:
            self.moves = sorted({int(k) for k in spec.split(",")})
        except ValueError:
            raise OracleError(f"bad subtraction set '{spec}'") from None
        if self.moves[0] < 1:
            raise OracleError("subtractions must be positive")

    def options(self, position: int) -> Iterator[tuple[int, ...]]:
        for k in self.moves:
            if k <= position:
                yield (position - k,)


class Octal(HeapGame):
    """Digit d_k says what may remain after taking k tokens:
    1 = nothing, 2 = one heap, 4 = two heaps (added together)."""

    def __init__(self, name: str, code: str) -> None:
        super().__init__(name)
        whole, dot, digits = code.partition(".")
        if whole != "0" or not dot or not digits or set(digits) - set("01234567"):
            raise OracleError(f"bad octal code '{code}'")
        self.digits = [int(d) for d in digits]

    def options(self, position: int) -> Iterator[tuple[int, ...]]:
        for taken, digit in enumerate(self.digits, 1):
            rest = position - taken
            if rest < 0:
                break
            if digit & 1 and rest == 0:
                yield ()
            if digit & 2 and rest > 0:
                yield (rest,)
            if digit & 4:
                for left in range(1, rest // 2 + 1):
                    yield (left, rest - left)


class Wythoff(Game):
    def parse(self, text: str) -> tuple[int, int]:
        parts = text.split(",")
        if len(parts) != 2 or not all(p.isdigit() and int(p) <= 60 for p in parts):
            raise OracleError(f"'{text}' should be two heaps of at most 60, like 3,5")
        return int(parts[0]), int(parts[1])

    def options(self, position):
        a, b = position
        for k in range(1, a + 1):
            yield ((a - k, b),)
        for k in range(1, b + 1):
            yield ((a, b - k),)
        for k in range(1, min(a, b) + 1):
            yield ((a - k, b - k),)

    def show(self, position) -> str:
        return "{},{}".format(*position)


class Chomp(Game):
    """Eating square (r, c) removes it and everything below and right.
    The top left square is poisoned, so it is never offered as a move."""

    def parse(self, text: str) -> tuple[int, ...]:
        try:
            rows = tuple(int(p) for p in text.split(","))
        except ValueError:
            raise OracleError(f"bad chomp shape '{text}'") from None
        if any(r < 1 for r in rows) or list(rows) != sorted(rows, reverse=True):
            raise OracleError("rows must be positive and never grow")
        if sum(rows) > MAX_CHOMP:
            raise OracleError(f"at most {MAX_CHOMP} squares")
        return rows

    def options(self, position):
        for r, length in enumerate(position):
            for c in range(length):
                if r == c == 0:
                    continue
                cut = position[:r] + tuple(min(x, c) for x in position[r:])
                yield (tuple(x for x in cut if x),)

    def show(self, position) -> str:
        return ",".join(map(str, position))


def value_of(game: Game, position: Position) -> int:
    if isinstance(game, HeapGame):
        return game.grundy_at(position)
    return game.grundy(position)


def winning_moves(board: Sequence[Summand]) -> Iterator[tuple[int, tuple]]:
    total = nim_sum(value_of(g, p) for g, p in board)
    for index, (game, position) in enumerate(board):
        wanted = value_of(game, position) ^ total
        for parts in game.options(position):
            if nim_sum(value_of(game, q) for q in parts) == wanted:
                yield index, parts


def apply_move(board: list[Summand], index: int, parts: tuple) -> list[Summand]:
    game = board[index][0]
    return board[:index] + [(game, q) for q in parts] + board[index + 1:]


def describe(board: Sequence[Summand]) -> str:
    return " + ".join(f"{g.name}:{g.show(p)}" for g, p in board) or "nothing"


def find_period(values: Sequence[int]) -> tuple[int, int] | None:
    """Smallest (preperiod, period) that repeats at least three times."""
    size = len(values)
    for period in range(1, size // 3 + 1):
        start = size - period
        while start > 0 and values[start - 1] == values[start - 1 + period]:
            start -= 1
        if size - start >= 3 * period:
            return start, period
    return None


class Oracle:
    def __init__(self) -> None:
        self.games: dict[str, Game] = {}

    def lookup(self, name: str) -> Game:
        try:
            return self.games[name]
        except KeyError:
            raise OracleError(f"unknown game '{name}'") from None

    def board(self, specs: Sequence[str]) -> list[Summand]:
        if not specs:
            raise OracleError("give at least one NAME:SIZE")
        result = []
        for spec in specs:
            name, colon, size = spec.partition(":")
            if not colon:
                raise OracleError(f"'{spec}' should be NAME:SIZE")
            game = self.lookup(name)
            result.append((game, game.parse(size)))
        return result

    def define(self, kind: str, name: str, *spec: str) -> None:
        classes = {"subtract": Subtraction, "octal": Octal,
                   "wythoff": Wythoff, "chomp": Chomp}
        wanted = 1 if kind in ("subtract", "octal") else 0
        if len(spec) != wanted:
            raise OracleError(f"{kind} takes a name and {wanted} argument(s)")
        if name in self.games or ":" in name:
            raise OracleError(f"name '{name}' cannot be used")
        self.games[name] = classes[kind](name, *spec)
        print(f"defined {kind} game {name}")

    def grundy(self, name: str, first: str, last: str) -> None:
        game = self.lookup(name)
        if not isinstance(game, HeapGame):
            raise OracleError(f"{name} is not a single-heap game")
        low, high = game.parse(first), game.parse(last)
        if low > high:
            raise OracleError("empty range")
        values = game.table(high)
        shown = values[low:]
        for offset in range(0, len(shown), 20):
            row = " ".join(f"{v:>2}" for v in shown[offset:offset + 20])
            print(f"  {low + offset:>4}: {row}")
        found = find_period(values)
        if found:
            print(f"  period {found[1]} from n={found[0]}")
        else:
            print("  no period seen in this range")

    def solve(self, specs: Sequence[str]) -> None:
        board = self.board(specs)
        values = [value_of(g, p) for g, p in board]
        total = nim_sum(values)
        print(f"{describe(board)}: values {values}, nim-sum {total}")
        if not total:
            print("  the player to move loses")
            return
        replies = {describe(apply_move(board, i, parts))
                   for i, parts in winning_moves(board)}
        for reply in sorted(replies)[:4]:
            print(f"  winning move to {reply}")
        if len(replies) > 4:
            print(f"  ({len(replies) - 4} more)")

    def cold(self, name: str, limit: str) -> None:
        game = self.lookup(name)
        if not isinstance(game, Wythoff):
            raise OracleError("cold positions are listed for wythoff games only")
        top, _ = game.parse(f"{limit},0")
        pairs = [(a, b) for a in range(top + 1) for b in range(a, top + 1)
                 if game.grundy((a, b)) == 0]
        print(f"cold positions up to {top}: " + " ".join(f"({a},{b})" for a, b in pairs))

    def play(self, specs: Sequence[str]) -> None:
        """The winner plays the first winning move; the loser stalls by
        taking the option that leaves the most material."""
        board = self.board(specs)
        print(f"start {describe(board)}")
        for turn in range(200):
            mover = "AB"[turn % 2]
            choice = next(winning_moves(board), None)
            if choice is None:
                legal = [(i, parts) for i, (g, p) in enumerate(board)
                         for parts in g.options(p)]
                if not legal:
                    print(f"  {mover} cannot move; {'BA'[turn % 2]} wins")
                    return
                choice = max(legal, key=lambda m: weight(apply_move(board, *m)))
            board = apply_move(board, *choice)
            print(f"  {mover} -> {describe(board)}")
        print("  stopped after 200 moves")


def weight(board: Sequence[Summand]) -> int:
    return sum(p if isinstance(p, int) else sum(p) for _, p in board)


def misere(heaps: Sequence[str]) -> None:
    if not heaps or not all(h.isdigit() for h in heaps):
        raise OracleError("misere needs heap sizes")
    sizes = [int(h) for h in heaps]
    total = nim_sum(sizes)
    big = [i for i, h in enumerate(sizes) if h > 1]
    if not big:
        winning = sizes.count(1) % 2 == 0
    else:
        winning = total != 0
    if not winning:
        print(f"misere {sizes}: the player to move loses")
        return
    for index, heap in enumerate(sizes):
        for target in range(heap):
            after = sizes[:index] + [target] + sizes[index + 1:]
            ones_only = max(after) <= 1
            good = after.count(1) % 2 == 1 if ones_only else nim_sum(after) == 0
            if good:
                print(f"misere {sizes}: reduce heap {index + 1} to {target}")
                return
    print(f"misere {sizes}: no move is left, so the player to move has won")


def main() -> None:
    oracle = Oracle()
    for number, line in enumerate(sys.stdin, 1):
        match line.split("#")[0].split():
            case []:
                continue
            case words:
                pass
        try:
            match words:
                case [("subtract" | "octal" | "wythoff" | "chomp") as kind, name, *spec]:
                    oracle.define(kind, name, *spec)
                case ["grundy", name, first, last]:
                    oracle.grundy(name, first, last)
                case ["solve", *specs]:
                    oracle.solve(specs)
                case ["cold", name, limit]:
                    oracle.cold(name, limit)
                case ["play", *specs]:
                    oracle.play(specs)
                case ["misere", *heaps]:
                    misere(heaps)
                case _:
                    raise OracleError(f"cannot parse '{' '.join(words)}'")
        except OracleError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
