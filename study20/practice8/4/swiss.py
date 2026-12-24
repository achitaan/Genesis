#!/usr/bin/env python3
"""Run a Swiss-system tournament from a results log.

    player NAME RATING
    round                 pair the next round
    result BOARD 1-0|0-1|draw|forfeit-white|forfeit-black
    withdraw NAME
    standings
    crosstable
"""
from __future__ import annotations

import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from enum import Enum, auto
from fractions import Fraction
from functools import partial, wraps
from itertools import chain, groupby
from operator import attrgetter
from typing import NamedTuple, Protocol

HALF = Fraction(1, 2)
K_FACTOR = 20


class TournamentError(Exception):
    pass


class PairingImpossible(TournamentError):
    def __init__(self, round_no: int, stuck: list[str]) -> None:
        super().__init__(
            f"cannot pair round {round_no} without a rematch "
            f"({len(stuck)} players)")
        self.round_no = round_no
        self.stuck = stuck


class StateError(TournamentError):
    def __init__(self, action: str, reason: str) -> None:
        super().__init__(f"cannot {action}: {reason}")
        self.action = action


class Colour(Enum):
    WHITE = auto()
    BLACK = auto()

    @property
    def other(self) -> Colour:
        return Colour.BLACK if self is Colour.WHITE else Colour.WHITE


class Outcome(Enum):
    WHITE = ("1-0", Fraction(1), True)
    BLACK = ("0-1", Fraction(0), True)
    DRAW = ("draw", HALF, True)
    FORFEIT_WHITE = ("forfeit-white", Fraction(0), False)
    FORFEIT_BLACK = ("forfeit-black", Fraction(1), False)

    def __init__(self, label: str, white_score: Fraction, rated: bool) -> None:
        self.label = label
        self.white_score = white_score
        self.rated = rated

    @classmethod
    def parse(cls, text: str) -> Outcome:
        for outcome in cls:
            if outcome.label == text:
                return outcome
        raise TournamentError(f"unknown result {text!r}")


class Game(NamedTuple):
    opponent: str | None
    colour: Colour | None
    score: Fraction
    played: bool


@dataclass
class Player:
    name: str
    rating: int
    games: list[Game] = field(default_factory=list)
    active: bool = True

    @property
    def score(self) -> Fraction:
        return sum((g.score for g in self.games), Fraction(0))

    @property
    def opponents(self) -> set[str]:
        return {g.opponent for g in self.games if g.opponent}

    @property
    def balance(self) -> int:
        """Whites minus blacks over games actually played."""
        return sum(1 if g.colour is Colour.WHITE else -1
                   for g in self.games if g.played and g.colour)

    @property
    def had_bye(self) -> bool:
        return any(g.opponent is None for g in self.games)


@dataclass
class Board:
    white: str
    black: str
    outcome: Outcome | None = None


class Tiebreak(Protocol):
    label: str

    def __call__(self, player: Player,
                 field_: dict[str, Player]) -> Fraction: ...


def tiebreak(label: str) -> Callable[[Callable], Tiebreak]:
    def attach(func: Callable) -> Tiebreak:
        func.label = label
        return func
    return attach


@tiebreak("Buch")
def buchholz(player: Player, field_: dict[str, Player]) -> Fraction:
    return sum((field_[n].score for n in player.opponents), Fraction(0))


@tiebreak("SB")
def sonneborn(player: Player, field_: dict[str, Player]) -> Fraction:
    return sum((g.score * field_[g.opponent].score
                for g in player.games if g.opponent), Fraction(0))


@tiebreak("Wins")
def wins(player: Player, field_: dict[str, Player]) -> Fraction:
    return Fraction(sum(g.score == 1 and g.played for g in player.games))


TIEBREAKS: tuple[Tiebreak, ...] = (buchholz, sonneborn, wins)


def points(value: Fraction) -> str:
    whole, part = divmod(value, 1)
    if not part:
        return str(whole)
    frac = "½" if part == HALF else f" {part}"
    return f"{whole or ''}{frac}"


def expected(mine: int, theirs: int) -> float:
    return 1 / (1 + 10 ** ((theirs - mine) / 400))


def needs_no_pending(action: str):
    """Refuse to run a method while boards are still unreported."""
    def decorate(method):
        @wraps(method)
        def guard(self: Tournament, *args):
            if open_boards := [i for i, b in enumerate(self.boards, 1)
                               if b.outcome is None]:
                raise StateError(action, f"boards {open_boards} unfinished")
            return method(self, *args)
        return guard
    return decorate


class Tournament:
    def __init__(self) -> None:
        self.players: dict[str, Player] = {}
        self.boards: list[Board] = []
        self.round_no = 0

    def __iter__(self) -> Iterator[Player]:
        """Players in standing order."""
        def key(player: Player):
            breaks = tuple(-t(player, self.players) for t in TIEBREAKS)
            return (-player.score, *breaks, -player.rating, player.name)
        return iter(sorted(self.players.values(), key=key))

    def add(self, name: str, rating: str) -> None:
        if self.round_no:
            raise StateError("add player", "tournament already started")
        if name in self.players:
            raise TournamentError(f"{name} is already entered")
        self.players[name] = Player(name, int(rating))

    def withdraw(self, name: str) -> None:
        if name not in self.players:
            raise TournamentError(f"no player {name}")
        self.players[name].active = False
        print(f"{name} withdraws")

    def _match(self, queue: list[Player]) -> list[tuple[Player, Player]] | None:
        """Backtracking: pair the top player with the nearest legal one."""
        if not queue:
            return []
        first, *rest = queue
        group = [p for p in rest if p.score == first.score]
        lower = [p for p in rest if p.score != first.score]
        # Prefer the lower half of the same score group (Dutch style).
        middle = len(group) // 2
        for other in chain(group[middle:], group[:middle], lower):
            if other.name in first.opponents:
                continue
            remaining = [p for p in rest if p is not other]
            if (tail := self._match(remaining)) is not None:
                return [(first, other), *tail]
        return None

    @staticmethod
    def _colours(a: Player, b: Player, board: int) -> Board:
        if a.balance != b.balance:
            white, black = sorted((a, b), key=attrgetter("balance"))
        else:
            white, black = (a, b) if board % 2 else (b, a)
        return Board(white.name, black.name)

    @needs_no_pending("pair")
    def pair(self) -> None:
        pool = sorted((p for p in self.players.values() if p.active),
                      key=lambda p: (-p.score, -p.rating, p.name))
        if len(pool) < 2:
            raise StateError("pair", "need at least two active players")
        bye = None
        if len(pool) % 2:
            bye = next((p for p in reversed(pool) if not p.had_bye), pool[-1])
            pool.remove(bye)
        if (pairs := self._match(pool)) is None:
            raise PairingImpossible(self.round_no + 1, [p.name for p in pool])
        self.round_no += 1
        self.boards = [self._colours(a, b, i)
                       for i, (a, b) in enumerate(pairs, 1)]
        print(f"\nRound {self.round_no}")
        for number, board in enumerate(self.boards, 1):
            w, b = self.players[board.white], self.players[board.black]
            print(f"  {number}. {w.name:>8} ({points(w.score)}) - "
                  f"({points(b.score)}) {b.name:<8} "
                  f"E={expected(w.rating, b.rating):.2f}")
        if bye:
            bye.games.append(Game(None, None, Fraction(1), False))
            print(f"  bye: {bye.name}")

    def report(self, number: str, text: str) -> None:
        index = int(number) - 1
        if not 0 <= index < len(self.boards):
            raise TournamentError(f"no board {number}")
        board = self.boards[index]
        if board.outcome:
            raise StateError("record", f"board {number} already reported")
        board.outcome = outcome = Outcome.parse(text)
        sides = ((board.white, board.black, Colour.WHITE, outcome.white_score),
                 (board.black, board.white, Colour.BLACK,
                  1 - outcome.white_score))
        for name, opponent, colour, score in sides:
            self.players[name].games.append(
                Game(opponent, colour, score, outcome.rated))

    def performance(self, player: Player) -> tuple[float, int]:
        """Rating change and linear performance rating."""
        rated = [g for g in player.games if g.played and g.opponent]
        if not rated:
            return 0.0, player.rating
        ratings = [self.players[g.opponent].rating for g in rated]
        delta = sum(float(g.score) - expected(player.rating, r)
                    for g, r in zip(rated, ratings))
        margin = sum(2 * g.score - 1 for g in rated)
        perf = (sum(ratings) + 400 * margin) / len(rated)
        return K_FACTOR * delta, round(perf)

    def standings(self) -> None:
        heads = "".join(f"{t.label:>7}" for t in TIEBREAKS)
        print(f"\nStandings after round {self.round_no}")
        print(f"  # {'name':<9}{'pts':>4}{heads}{'+/-':>8}{'perf':>6}")
        for rank, player in enumerate(self, 1):
            breaks = "".join(
                f"{points(t(player, self.players)):>7}" for t in TIEBREAKS)
            change, perf = self.performance(player)
            out = "" if player.active else " (wd)"
            print(f"{rank:>3} {player.name:<9}{points(player.score):>4}"
                  f"{breaks}{change:>+8.1f}{perf:>6}{out}")
        for score, group in groupby(self, key=attrgetter("score")):
            names = [p.name for p in group]
            if len(names) > 1:
                print(f"  tied on {points(score)}: {', '.join(names)}")

    def crosstable(self) -> None:
        order = list(self)
        seat = {p.name: i for i, p in enumerate(order, 1)}
        print("\nCrosstable")
        for i, player in enumerate(order, 1):
            cells = []
            for game in player.games:
                if game.opponent is None:
                    cells.append(" bye")
                    continue
                mark = {Fraction(1): "+", HALF: "="}.get(game.score, "-")
                side = "w" if game.colour is Colour.WHITE else "b"
                if not game.played:
                    side = "f"
                cells.append(f"{mark}{seat[game.opponent]}{side}".rjust(4))
            print(f"{i:>3} {player.name:<9}{' '.join(cells)}")


def main() -> None:
    event = Tournament()
    commands: dict[str, Callable[..., None]] = {
        "player": event.add,
        "round": event.pair,
        "result": event.report,
        "withdraw": event.withdraw,
        "standings": event.standings,
        "crosstable": event.crosstable,
    }
    log = partial(print, "  !")
    for line_no, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not (words := line.partition("#")[0].split()):
            continue
        verb, *args = words
        if (action := commands.get(verb)) is None:
            log(f"line {line_no}: unknown command {verb}")
            continue
        try:
            action(*args)
        except PairingImpossible as exc:
            log(f"line {line_no}: {exc}: {', '.join(exc.stuck)}")
        except (TournamentError, ValueError) as exc:
            log(f"line {line_no}: {exc}")
        except TypeError:
            log(f"line {line_no}: wrong number of arguments for {verb}")


if __name__ == "__main__":
    main()
