"""Run a Swiss-system tournament from a stream of arbiter instructions.

    player NAME RATING
    bye NAME              (requested half-point bye for the next round)
    pair                  make pairings for the next round
    result BOARD 1-0|0-1|=|+-|-+
    withdraw NAME
    standings
    crosstable
+- and -+ are forfeits: they score but are not rated and do not count as games.
"""

import re
import sys
from bisect import insort
from dataclasses import dataclass, field
from functools import cmp_to_key
from typing import NamedTuple, Optional, TextIO

K_FACTOR = 20
SCORES = {"1-0": (2, 0), "0-1": (0, 2), "=": (1, 1), "+-": (2, 0), "-+": (0, 2)}
NAME_PATTERN = re.compile(r"[A-Za-z][A-Za-z'_-]{0,15}")


class ArbiterError(Exception):
    pass


class Played(NamedTuple):
    opponent: Optional[str]
    colour: str  # "w", "b" or "-" when no game was played
    half_points: int


@dataclass(order=True)
class Player:
    sort_key: tuple = field(init=False, repr=False)
    name: str
    rating: int
    games: list = field(default_factory=list, compare=False)
    active: bool = True

    def __post_init__(self) -> None:
        self.sort_key = (-self.rating, self.name)

    @property
    def score(self) -> int:
        """In half points, so that everything stays an integer."""
        return sum(g.half_points for g in self.games)

    @property
    def opponents(self) -> set:
        return {g.opponent for g in self.games if g.opponent}

    @property
    def colour_balance(self) -> int:
        return sum({"w": 1, "b": -1, "-": 0}[g.colour] for g in self.games)

    def recent_colours(self) -> str:
        return "".join(g.colour for g in self.games if g.colour != "-")

    def due_colour(self) -> Optional[str]:
        history = self.recent_colours()
        if self.colour_balance > 0 or history.endswith("ww"):
            return "b"
        if self.colour_balance < 0 or history.endswith("bb"):
            return "w"
        if history:
            return "b" if history[-1] == "w" else "w"
        return None

    def had_bye(self) -> bool:
        return any(g.opponent is None and g.half_points == 2 for g in self.games)


@dataclass
class Board:
    white: Player
    black: Player
    outcome: Optional[str] = None


def points(half_points: int) -> str:
    whole, half = divmod(half_points, 2)
    return f"{whole}.5" if half else f"{whole}.0"


def expected(own: int, other: int) -> float:
    difference = max(-400, min(400, other - own))
    return 1 / (1 + 10 ** (difference / 400))


def can_meet(a: Player, b: Player) -> bool:
    if b.name in a.opponents:
        return False
    due_a, due_b = a.due_colour(), b.due_colour()
    strong_a = abs(a.colour_balance) >= 2
    strong_b = abs(b.colour_balance) >= 2
    return not (strong_a and strong_b and due_a == due_b)


def match_up(pool: list) -> Optional[list]:
    """Backtracking pairer: the top player takes the best legal partner,
    preferring the top half against the bottom half of the score group."""
    if not pool:
        return []
    first, rest = pool[0], pool[1:]
    group = [p for p in rest if p.score == first.score]
    half = len(group) // 2
    preferred = group[half:] + group[:half][::-1]
    others = [p for p in rest if p.score != first.score]
    for partner in preferred + others:
        if not can_meet(first, partner):
            continue
        remaining = [p for p in rest if p is not partner]
        tail = match_up(remaining)
        if tail is not None:
            return [(first, partner)] + tail
    return None


def assign_colours(a: Player, b: Player, board: int) -> Board:
    due_a, due_b = a.due_colour(), b.due_colour()
    if due_a is None and due_b is None:
        white = a if board % 2 == 1 else b
    elif due_a != due_b:
        white = a if due_a == "w" or due_b == "b" else b
    else:
        claim_a = (abs(a.colour_balance), a.score, a.rating)
        claim_b = (abs(b.colour_balance), b.score, b.rating)
        winner = a if claim_a >= claim_b else b
        loser = b if winner is a else a
        white = winner if due_a == "w" else loser
    return Board(white, b if white is a else a)


class Tournament:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.players: dict = {}
        self.seeding: list = []
        self.boards: list = []
        self.requested: set = set()
        self.round = 0

    def say(self, text: str) -> None:
        print(text, file=self.out)

    def find(self, name: str) -> Player:
        player = self.players.get(name.lower())
        if player is None:
            raise ArbiterError(f"no player named {name}")
        return player

    @property
    def open_boards(self) -> list:
        return [n for n, b in enumerate(self.boards, 1) if b.outcome is None]

    def do_player(self, name: str, rating: str) -> None:
        if not NAME_PATTERN.fullmatch(name):
            raise ArbiterError(f"bad name {name!r}")
        if name.lower() in self.players:
            raise ArbiterError(f"{name} is already entered")
        if not rating.isdigit() or not 100 <= int(rating) <= 3000:
            raise ArbiterError(f"rating {rating!r} is out of range")
        player = Player(name, int(rating))
        player.games = [Played(None, "-", 0)] * self.round
        self.players[name.lower()] = player
        insort(self.seeding, player)

    def do_bye(self, name: str) -> None:
        player = self.find(name)
        if self.open_boards:
            raise ArbiterError("byes must be requested between rounds")
        if not player.active:
            raise ArbiterError(f"{player.name} has withdrawn")
        self.requested.add(player.name)

    def do_withdraw(self, name: str) -> None:
        player = self.find(name)
        if not player.active:
            raise ArbiterError(f"{player.name} has already withdrawn")
        player.active = False
        self.requested.discard(player.name)
        self.say(f"{player.name} withdraws")

    def do_pair(self) -> None:
        if self.open_boards:
            waiting = ", ".join(map(str, self.open_boards))
            raise ArbiterError(f"boards still playing: {waiting}")
        pool = [p for p in self.seeding if p.active and p.name not in self.requested]
        if len(pool) < 2:
            raise ArbiterError("not enough players to pair")
        pool.sort(key=lambda p: (-p.score, p.sort_key))
        bye = None
        if len(pool) % 2:
            candidates = [p for p in reversed(pool) if not p.had_bye()]
            for candidate in candidates or pool[::-1]:
                pairs = match_up([p for p in pool if p is not candidate])
                if pairs is not None:
                    bye = candidate
                    break
        else:
            pairs = match_up(pool)
        if pairs is None:
            raise ArbiterError("no pairing without a rematch or colour clash")

        self.round += 1
        self.boards = [assign_colours(a, b, n) for n, (a, b) in enumerate(pairs, 1)]
        self.say(f"Round {self.round}")
        for number, board in enumerate(self.boards, 1):
            w, b = board.white, board.black
            self.say(
                f"  {number}. {w.name} ({points(w.score)}) - "
                f"{b.name} ({points(b.score)})"
            )
        if bye:
            bye.games.append(Played(None, "-", 2))
            self.say(f"  bye: {bye.name}")
        for player in self.seeding:
            if player.name in self.requested:
                player.games.append(Played(None, "-", 1))
                self.say(f"  half-point bye: {player.name}")
            elif not player.active:
                player.games.append(Played(None, "-", 0))
        self.requested.clear()

    def do_result(self, number: str, outcome: str) -> None:
        if not number.isdigit() or not 1 <= int(number) <= len(self.boards):
            raise ArbiterError(f"there is no board {number}")
        board = self.boards[int(number) - 1]
        if board.outcome:
            raise ArbiterError(f"board {number} already reported as {board.outcome}")
        if outcome not in SCORES:
            raise ArbiterError(f"unknown result {outcome!r}")
        board.outcome = outcome
        forfeit = outcome in ("+-", "-+")
        white, black = board.white, board.black
        white_score, black_score = SCORES[outcome]
        white.games.append(
            Played(None if forfeit else black.name, "-" if forfeit else "w", white_score))
        black.games.append(
            Played(None if forfeit else white.name, "-" if forfeit else "b", black_score))
        if not forfeit:
            change = round(K_FACTOR * (white_score / 2 - expected(white.rating, black.rating)))
            white.rating += change
            black.rating -= change
        if not self.open_boards:
            self.say(f"round {self.round} complete")

    def tiebreaks(self, player: Player) -> tuple:
        """Buchholz cut one, then Sonneborn-Berger (both in half points)."""
        faced = [(self.find(g.opponent), g.half_points)
                 for g in player.games if g.opponent]
        scores = sorted(other.score for other, _ in faced)
        buchholz = sum(scores[1:])
        berger = sum(other.score * got for other, got in faced)
        return buchholz, berger

    def ranking(self) -> list:
        def compare(a: Player, b: Player) -> int:
            for x, y in zip((a.score, *self.tiebreaks(a)), (b.score, *self.tiebreaks(b))):
                if x != y:
                    return y - x
            for game in a.games:
                if game.opponent == b.name and game.half_points != 1:
                    return 1 - game.half_points
            return -1 if a.sort_key < b.sort_key else 1

        return sorted(self.players.values(), key=cmp_to_key(compare))

    def do_standings(self) -> None:
        self.say(f"Standings after {self.round} round(s)")
        for place, p in enumerate(self.ranking(), 1):
            buchholz, berger = self.tiebreaks(p)
            mark = "" if p.active else " (withdrawn)"
            self.say(
                f"  {place:>2}. {p.name:<10}{points(p.score):>4}  "
                f"BH {points(buchholz):>5}  SB {berger / 4:>5.2f}  rating {p.rating}{mark}"
            )

    def do_crosstable(self) -> None:
        order = self.ranking()
        place = {p.name: n for n, p in enumerate(order, 1)}
        for p in order:
            cells = []
            for game in p.games:
                mark = "0=1"[game.half_points]
                if game.opponent:
                    cells.append(f"{mark}{game.colour}{place[game.opponent]:<2}")
                else:
                    cells.append(f"{mark}-- ")
            self.say(f"  {place[p.name]:>2} {p.name:<10} {' '.join(cells)}")


def main() -> None:
    event = Tournament(sys.stdout)
    for number, raw in enumerate(sys.stdin, 1):
        words = raw.split()
        if not words or words[0].startswith("#"):
            continue
        command, args = words[0], words[1:]
        handler = getattr(event, "do_" + command, None)
        try:
            if handler is None:
                raise ArbiterError(f"unknown instruction {command!r}")
            if handler.__code__.co_argcount != len(args) + 1:
                raise ArbiterError(f"wrong number of arguments for {command}")
            handler(*args)
        except ArbiterError as error:
            event.say(f"line {number}: {error}")


if __name__ == "__main__":
    main()
