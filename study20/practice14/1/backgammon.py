"""Backgammon referee: replays a match record and checks every play.

Input, one entry per line ('#' starts a comment):

    match 5                play to this many points (default 1)
    W 31: 8/5 6/5          White rolls 3 and 1 and moves
    B 64: 24/14*           one checker may use several dice; '*' marks a hit
    W 55: bar/20(2) 8/3    from the bar, twice; 6/off bears a checker off
    B 66: none             no legal play
    W double / B take / B drop
    W resign 2             1 single game, 2 gammon, 3 backgammon
    board                  draw the position
    plays W 31             count the legal plays
    setup W 6:5 5:3 / B 6:2 bar:1    continue from this position; the side
                           named first is to move, missing checkers are off

Points are numbered from the point of view of the player who moves.  An
illegal entry is reported and has no effect.
"""

import re
import sys
from dataclasses import dataclass, field
from typing import NamedTuple

OFF, BAR = 0, 25
CHECKERS = 15
START = {24: 2, 13: 5, 8: 3, 6: 5}
NAMES = {"W": "White", "B": "Black"}
WIN_WORDS = {1: "a single game", 2: "a gammon", 3: "a backgammon"}
MAX_CUBE = 1024


class RuleError(Exception):
    """An entry that the rules, or the notation, do not allow."""


def other(player: str) -> str:
    return "B" if player == "W" else "W"


class Position(NamedTuple):
    """Checkers per point, each side in its own numbering (0 off, 25 bar)."""

    mine: tuple[int, ...]
    theirs: tuple[int, ...]

    def flipped(self) -> "Position":
        return Position(self.theirs, self.mine)

    def blocked(self, point: int) -> bool:
        return point != OFF and self.theirs[BAR - point] >= 2

    def move(self, start: int, end: int) -> "Position":
        """Move one checker, hitting a lone opponent on the way in."""
        mine, theirs = list(self.mine), list(self.theirs)
        mine[start] -= 1
        mine[end] += 1
        if self.hits(end):
            theirs[BAR - end] = 0
            theirs[BAR] += 1
        return Position(tuple(mine), tuple(theirs))

    def hits(self, point: int) -> bool:
        return point != OFF and self.theirs[BAR - point] == 1

    def pips(self) -> int:
        return sum(point * count for point, count in enumerate(self.mine))

    def single_moves(self, die: int) -> list["Position"]:
        """Every position reached by playing one die with one checker."""
        if self.mine[BAR]:
            starts = [BAR]
        else:
            starts = [p for p in range(1, BAR) if self.mine[p]]
        highest = max(starts, default=0)
        results = []
        for start in starts:
            end = start - die
            if end <= OFF:
                # Bearing off needs everyone home, and a die that is too big
                # may only be used on the rearmost checker.
                if highest > 6 or (end < OFF and start != highest):
                    continue
                end = OFF
            if not self.blocked(end):
                results.append(self.move(start, end))
        return results

    def legal_results(self, dice: tuple[int, int]) -> set["Position"]:
        """All positions after a complete legal play; empty if there is none.

        As many dice as possible must be used, and if only one of two can be
        used, it must be the larger one when there is a choice.
        """
        first, second = dice
        if first == second:
            orders = [(first,) * 4]
        else:
            orders = [(first, second), (second, first)]

        best_depth, results = 0, set()
        for order in orders:
            depth, reached = self._play_out(order)
            if depth > best_depth:
                best_depth, results = depth, reached
            elif depth == best_depth:
                results |= reached
        if best_depth == 0:
            return set()
        if best_depth == 1 and first != second:
            with_larger = set(self.single_moves(max(dice)))
            return with_larger or results
        return results

    def _play_out(self, dice: tuple[int, ...]) -> tuple[int, set["Position"]]:
        """Play dice in this order until stuck: dice used, positions reached."""
        reached = {self}
        for used, die in enumerate(dice):
            following = {after for before in reached for after in before.single_moves(die)}
            if not following:
                return used, reached
            reached = following
        return len(dice), reached


def make_side(points: dict[int, int]) -> tuple[int, ...]:
    side = [points.get(p, 0) for p in range(BAR + 1)]
    side[OFF] = CHECKERS - sum(side[1:])
    return tuple(side)


def starting_position() -> Position:
    return Position(make_side(START), make_side(START))


# ------------------------------------------------------------- notation


def parse_point(text: str) -> int:
    if text in ("bar", "off"):
        return BAR if text == "bar" else OFF
    if text.isdecimal() and 1 <= int(text) <= 24:
        return int(text)
    raise RuleError(f"no such point {text!r}")


def parse_dice(text: str) -> tuple[int, int]:
    if not re.fullmatch(r"[1-6]{2}", text):
        raise RuleError(f"bad dice {text!r}")
    return int(text[0]), int(text[1])


def apply_notation(position: Position, text: str) -> Position:
    """Carry out moves such as '13/7*/5 8/4(2)' without judging the dice."""
    for word in text.split():
        match = re.fullmatch(r"([^()]+)(?:\(([1-4])\))?", word)
        if not match or "/" not in word:
            raise RuleError(f"cannot read the move {word!r}")
        path = match[1].split("/")
        for repetition in range(int(match[2] or 1)):
            position = apply_path(position, path, word, first=repetition == 0)
    return position


def apply_path(position: Position, path: list[str], word: str, first: bool) -> Position:
    here = parse_point(path[0])
    for step in path[1:]:
        there = parse_point(step.removesuffix("*"))
        if there >= here:
            raise RuleError(f"{word} goes backwards")
        if not position.mine[here]:
            raise RuleError(f"{word}: no checker on {path[0]}")
        if position.blocked(there):
            raise RuleError(f"{word}: point {there} is blocked")
        # With 8/4*(2) only the first checker can hit.
        if first and step.endswith("*") and not position.hits(there):
            raise RuleError(f"{word}: nothing to hit on {there}")
        position = position.move(here, there)
        here = there
    return position


# ------------------------------------------------------------- the match


@dataclass
class Game:
    position: Position = field(default_factory=starting_position)  # White's view
    turn: str | None = None  # anybody may make the opening roll
    cube: int = 1
    cube_owner: str | None = None
    double_offered: bool = False
    plays: int = 0

    def view(self, player: str) -> Position:
        return self.position if player == "W" else self.position.flipped()

    def store(self, player: str, position: Position) -> None:
        self.position = position if player == "W" else position.flipped()


class Match:
    def __init__(self) -> None:
        self.length = 1
        self.score = {"W": 0, "B": 0}
        self.game = Game()
        self.games_played = 0
        self.crawford_done = False
        self.crawford_now = False
        self.hits = {"W": 0, "B": 0}
        self.luck = {"W": [0, 0], "B": [0, 0]}  # pips rolled, number of rolls

    @property
    def winner(self) -> str | None:
        return next((p for p, points in self.score.items() if points >= self.length), None)

    def set_length(self, text: str) -> None:
        if self.games_played or self.game.plays:
            raise RuleError("the match has begun already")
        if not text.isdecimal() or not 1 <= int(text) <= 99:
            raise RuleError(f"bad match length {text!r}")
        self.length = int(text)
        print(f"match to {self.length}")

    def require_turn(self, player: str) -> None:
        if self.winner:
            raise RuleError("the match is over")
        if self.game.turn not in (None, player):
            raise RuleError(f"it is {NAMES[self.game.turn]}'s turn")

    def play(self, player: str, dice_text: str, moves: str) -> None:
        dice = parse_dice(dice_text)
        self.require_turn(player)
        game = self.game
        if game.double_offered:
            raise RuleError("the double must be answered first")
        if game.turn is None and dice[0] == dice[1]:
            raise RuleError("the opening roll cannot be a pair")

        before = game.view(player)
        legal = before.legal_results(dice)
        if moves == "none":
            if legal:
                raise RuleError(f"{NAMES[player]} can move with {dice_text}")
            after = before
        else:
            after = apply_notation(before, moves)
            if not legal:
                raise RuleError(f"no move is possible with {dice_text}")
            if after not in legal:
                raise RuleError(f"{moves} is not a legal way to play {dice_text}")

        hits = after.theirs[BAR] - before.theirs[BAR]
        self.hits[player] += hits
        self.luck[player][0] += sum(dice) * (2 if dice[0] == dice[1] else 1)
        self.luck[player][1] += 1
        game.store(player, after)
        game.plays += 1
        game.turn = other(player)
        note = f", {hits} hit" if hits else ""
        pips = f"pips {after.pips()}-{after.flipped().pips()}"
        print(f"{NAMES[player]} {dice_text}: {moves}  ({pips}{note})")
        if after.mine[OFF] == CHECKERS:
            self.finish_game(player, self.win_size(after))

    @staticmethod
    def win_size(position: Position) -> int:
        """1, 2 or 3 depending on how far the loser has come."""
        loser = position.theirs
        if loser[OFF]:
            return 1
        return 3 if any(loser[19:]) else 2

    def offer_double(self, player: str) -> None:
        self.require_turn(player)
        game = self.game
        if game.double_offered:
            raise RuleError("a double is waiting for an answer")
        if game.turn is None:
            raise RuleError("no doubling before the opening roll")
        if self.crawford_now:
            raise RuleError("no doubling in the Crawford game")
        if game.cube_owner == other(player):
            raise RuleError(f"{NAMES[other(player)]} owns the cube")
        if game.cube >= MAX_CUBE:
            raise RuleError("the cube cannot go higher")
        game.double_offered = True
        print(f"{NAMES[player]} doubles to {game.cube * 2}")

    def answer_double(self, player: str, accept: bool) -> None:
        game = self.game
        if not game.double_offered:
            raise RuleError("there is no double to answer")
        if player == game.turn:
            raise RuleError("the opponent must answer the double")
        game.double_offered = False
        if accept:
            game.cube *= 2
            game.cube_owner = player
            print(f"{NAMES[player]} takes, the cube is at {game.cube}")
        else:
            print(f"{NAMES[player]} drops")
            self.finish_game(other(player), 1)

    def resign(self, player: str, size: int) -> None:
        if self.winner:
            raise RuleError("the match is over")
        if size not in WIN_WORDS:
            raise RuleError("resign 1, 2 or 3")
        print(f"{NAMES[player]} resigns {WIN_WORDS[size]}")
        self.finish_game(other(player), size)

    def finish_game(self, player: str, size: int) -> None:
        points = size * self.game.cube
        self.score[player] += points
        self.games_played += 1
        print(
            f"== {NAMES[player]} wins {WIN_WORDS[size]}, {points} points;"
            f" White {self.score['W']} Black {self.score['B']} =="
        )
        self.game = Game()
        if self.winner:
            print(f"== {NAMES[self.winner]} wins the match ==")
            return
        # The game after someone comes within a point of victory is the
        # Crawford game; it happens once in a match.
        self.crawford_now = not self.crawford_done and self.length - 1 in self.score.values()
        if self.crawford_now:
            self.crawford_done = True
            print("the next game is the Crawford game")

    def setup(self, text: str) -> None:
        if self.winner:
            raise RuleError("the match is over")
        sides: dict[str, tuple[int, ...]] = {}
        for part in text.split("/"):
            player, *entries = part.split() or [""]
            if player not in NAMES or player in sides:
                raise RuleError("setup needs one part for W and one for B")
            points: dict[int, int] = {}
            for entry in entries:
                point, _, count = entry.partition(":")
                if not count.isdecimal() or point == "off":
                    raise RuleError(f"bad entry {entry!r}")
                points[parse_point(point)] = int(count)
            if not 1 <= sum(points.values()) <= CHECKERS:
                raise RuleError(f"{NAMES[player]} needs 1 to {CHECKERS} checkers on the board")
            sides[player] = make_side(points)
        if len(sides) != 2:
            raise RuleError("setup needs one part for W and one for B")
        if any(sides["W"][p] and sides["B"][BAR - p] for p in range(1, BAR)):
            raise RuleError("both players are on the same point")
        self.game.position = Position(sides["W"], sides["B"])
        self.game.turn = next(iter(sides))
        self.game.double_offered = False
        print(f"position set up, {NAMES[self.game.turn]} to move")

    def print_board(self) -> None:
        """Draw both halves, seen from White's side of the table."""
        white, black = self.game.position

        def cell(point: int) -> str:
            if white[point]:
                return f"W{white[point]}".rjust(4)
            if black[BAR - point]:
                return f"B{black[BAR - point]}".rjust(4)
            return "   ."

        for points in (range(13, 25), range(12, 0, -1)):
            numbers = [f"{p:4}" for p in points]
            cells = [cell(p) for p in points]
            for row in (numbers, cells):
                print("  " + "".join(row[:6]) + "  |" + "".join(row[6:]))
        for name, side in (("White", white), ("Black", black)):
            print(f"  {name}: bar {side[BAR]}, off {side[OFF]}")
        owner = NAMES[self.game.cube_owner] if self.game.cube_owner else "nobody"
        print(f"  cube {self.game.cube}, owned by {owner}")

    def print_plays(self, player: str, dice_text: str) -> None:
        results = self.game.view(player).legal_results(parse_dice(dice_text))
        hitting = sum(r.theirs[BAR] > self.game.view(player).theirs[BAR] for r in results)
        print(f"{NAMES[player]} {dice_text}: {len(results)} different plays, {hitting} hitting")

    def print_summary(self) -> None:
        print(f"\nfinal score: White {self.score['W']}, Black {self.score['B']}")
        for player, name in NAMES.items():
            pips, rolls = self.luck[player]
            average = f"{pips / rolls:.2f}" if rolls else "-"
            print(f"{name}: {rolls} rolls, average {average} pips, {self.hits[player]} hits")
        if not self.winner:
            print("the match is not finished")


def obey(match: Match, line: str) -> None:
    words = line.split()
    match words:
        case ["match", length]:
            match.set_length(length)
        case ["board"]:
            match.print_board()
        case ["plays", ("W" | "B") as player, dice]:
            match.print_plays(player, dice)
        case ["setup", *rest]:
            match.setup(" ".join(rest))
        case [("W" | "B") as player, "double"]:
            match.offer_double(player)
        case [("W" | "B") as player, ("take" | "drop") as answer]:
            match.answer_double(player, answer == "take")
        case [("W" | "B") as player, "resign", size] if size.isdecimal():
            match.resign(player, int(size))
        case [("W" | "B") as player, dice, _, *_] if dice.endswith(":"):
            match.play(player, dice[:-1], " ".join(words[2:]))
        case _:
            raise RuleError(f"cannot understand {line!r}")


def main() -> None:
    match = Match()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            obey(match, line)
        except RuleError as error:
            print(f"line {number}: {error}")
    match.print_summary()


if __name__ == "__main__":
    main()
