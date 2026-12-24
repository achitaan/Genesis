"""Mancala board with several rule sets, move checking, undo and hints.

Input, one command per line ('#' starts a comment):

    new RULES [KEY=VALUE...]   start a game; RULES is kalah, oware or congkak
    move PIT...                play one or more moves, letters a, b, c...
    swap                       second player takes over the first move (pie rule)
    undo                       take back the last move or swap
    moves                      list the legal moves and what each would score
    hint [DEPTH]               search DEPTH moves ahead (default 4, at most 7)
    board                      draw the position
    setup SOUTH / NORTH [/ STORES] [/ TURN]
                               place seeds, pits a.. on both sides
    history                    list the moves played

Options shared by all rules: pits (3-9) and seeds (1-9). Kalah also has
empty=yes|no (capture the last seed even when the pit opposite is empty) and
pie=yes|no. Oware has slam=allow|cancel (whether a move may capture every seed
the opponent has).
"""

import inspect
import sys
from abc import ABC, abstractmethod
from collections import namedtuple

SIDES = ("South", "North")
LETTERS = "abcdefghi"

# pits holds one tuple per side in sowing order; turn is 0 or 1.
Position = namedtuple("Position", "pits stores turn")

# What a sowing did: the new position plus notes for the reader.
Outcome = namedtuple("Outcome", "position captured again")


class MancalaError(Exception):
    pass


def yes_no(text):
    try:
        return {"yes": True, "no": False}[text]
    except KeyError:
        raise MancalaError(f"expected yes or no, not '{text}'") from None


def between(low, high):
    def convert(text):
        if not text.isdecimal() or not low <= int(text) <= high:
            raise MancalaError(f"expected a number from {low} to {high}, not '{text}'")
        return int(text)

    return convert


def one_of(*choices):
    def convert(text):
        if text not in choices:
            raise MancalaError(f"expected {' or '.join(choices)}, not '{text}'")
        return text

    return convert


# --- rule sets ---------------------------------------------------------------


class Rules(ABC):
    """Base class: a rule set registers itself under its class name."""

    registry = {}
    options = {"pits": (6, between(3, 9)), "seeds": (4, between(1, 9))}

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        Rules.registry[cls.__name__.lower()] = cls
        cls.options = {**Rules.options, **cls.options}

    def __init__(self, settings):
        chosen = {name: default for name, (default, _) in self.options.items()}
        for name, text in settings:
            if name not in self.options:
                raise MancalaError(f"{self.name} has no option '{name}'")
            _, convert = self.options[name]
            chosen[name] = convert(text)
        self.settings = chosen
        self.pits = chosen["pits"]

    @property
    def name(self):
        return type(self).__name__.lower()

    def start(self):
        row = (self.settings["seeds"],) * self.pits
        return Position((row, row), (0, 0), 0)

    def legal(self, position):
        """Pits the player to move may sow from."""
        return [i for i, seeds in enumerate(position.pits[position.turn]) if seeds]

    def finished(self, position):
        return not self.legal(position)

    def settle(self, position):
        """Each side banks the seeds left in its own pits."""
        stores = tuple(
            store + sum(row) for store, row in zip(position.stores, position.pits)
        )
        empty = (0,) * self.pits
        return position._replace(pits=(empty, empty), stores=stores)

    @abstractmethod
    def sow(self, position, pit):
        """Play a legal pit and return an Outcome."""


class Board:
    """Mutable copy of a position used while seeds are being sown."""

    def __init__(self, position):
        self.pits = [list(row) for row in position.pits]
        self.stores = list(position.stores)
        self.turn = position.turn

    def lift(self, side, pit):
        seeds, self.pits[side][pit] = self.pits[side][pit], 0
        return seeds

    def freeze(self, turn):
        return Position(tuple(map(tuple, self.pits)), tuple(self.stores), turn)

    def track(self, side, pit, with_store):
        """Yield the (side, pit) places after a pit, for ever.

        The player's own store appears as pit None when with_store is set.
        """
        size = len(self.pits[0])
        while True:
            pit += 1
            if pit < size:
                yield side, pit
                continue
            if with_store and side == self.turn:
                yield side, None
            side, pit = 1 - side, -1

    def drop(self, side, pit):
        if pit is None:
            self.stores[side] += 1
        else:
            self.pits[side][pit] += 1


class Kalah(Rules):
    options = {"empty": (False, yes_no), "pie": (True, yes_no)}

    def sow(self, position, pit):
        board = Board(position)
        me = position.turn
        seeds = board.lift(me, pit)
        for side, place in board.track(me, pit, with_store=True):
            board.drop(side, place)
            seeds -= 1
            if not seeds:
                break
        captured = 0
        if place is not None and side == me and board.pits[me][place] == 1:
            opposite = self.pits - 1 - place
            if board.pits[1 - me][opposite] or self.settings["empty"]:
                captured = board.lift(1 - me, opposite) + board.lift(me, place)
                board.stores[me] += captured
        again = place is None
        return Outcome(board.freeze(me if again else 1 - me), captured, again)


class Congkak(Rules):
    """Relay sowing: a last seed in an occupied pit is picked up and sown on."""

    options = {"pits": (7, between(3, 9)), "seeds": (7, between(1, 9))}

    def sow(self, position, pit):
        board = Board(position)
        me = position.turn
        seeds = board.lift(me, pit)
        for side, place in board.track(me, pit, with_store=True):
            board.drop(side, place)
            seeds -= 1
            if seeds:
                continue
            if place is None or board.pits[side][place] == 1:
                break
            seeds = board.lift(side, place)
        captured = 0
        if place is not None and side == me:
            opposite = self.pits - 1 - place
            if board.pits[1 - me][opposite]:
                captured = board.lift(1 - me, opposite) + board.lift(me, place)
                board.stores[me] += captured
        again = place is None
        return Outcome(board.freeze(me if again else 1 - me), captured, again)


class Oware(Rules):
    options = {"slam": ("cancel", one_of("allow", "cancel"))}

    def legal(self, position):
        """A player whose opponent has no seeds must give them some if possible."""
        me = position.turn
        choices = super().legal(position)
        if any(position.pits[1 - me]):
            return choices
        return [i for i in choices if i + position.pits[me][i] >= self.pits]

    def finished(self, position):
        seeds = sum(position.stores) + sum(map(sum, position.pits))
        return max(position.stores) * 2 > seeds or super().finished(position)

    def sow(self, position, pit):
        board = Board(position)
        me = position.turn
        seeds = board.lift(me, pit)
        for side, place in board.track(me, pit, with_store=False):
            if (side, place) == (me, pit):  # the starting pit is always skipped
                continue
            board.drop(side, place)
            seeds -= 1
            if not seeds:
                break
        captured = self.capture(board, place) if side != me else 0
        board.stores[me] += captured
        return Outcome(board.freeze(1 - me), captured, False)

    def capture(self, board, last):
        """Take twos and threes backwards from the last pit on the far side."""
        row = board.pits[1 - board.turn]
        first = last
        while first >= 0 and row[first] in (2, 3):
            first -= 1
        taken = sum(row[first + 1 : last + 1])
        if taken == sum(row) and self.settings["slam"] == "cancel":
            return 0
        row[first + 1 : last + 1] = [0] * (last - first)
        return taken


# --- search ------------------------------------------------------------------


def best_line(rules, position, depth, alpha=-999, beta=999):
    """Negamax with alpha-beta; returns (margin for the mover, moves)."""
    me = position.turn
    if rules.finished(position):
        position = rules.settle(position)
        depth = 0
    if depth == 0:
        return position.stores[me] - position.stores[1 - me], []
    best, line = -999, []
    for pit in rules.legal(position):
        after = rules.sow(position, pit).position
        if after.turn == me:
            margin, rest = best_line(rules, after, depth - 1, alpha, beta)
        else:
            margin, rest = best_line(rules, after, depth - 1, -beta, -alpha)
            margin = -margin
        if margin > best:
            best, line = margin, [LETTERS[pit], *rest]
        alpha = max(alpha, best)
        if alpha >= beta:
            break
    return best, line


# --- game and commands -------------------------------------------------------


def draw(position):
    south, north = position.pits
    letters = LETTERS[: len(south)]

    def cells(items):
        return " ".join(f"{item:>2}" for item in items)

    marks = ["<" if side == position.turn else " " for side in (0, 1)]
    yield f"       {cells(reversed(letters))}"
    yield f"  North {cells(reversed(north))} {marks[1]}".rstrip()
    yield f"  [{position.stores[1]:>2}]{' ' * (3 * len(south) + 1)}[{position.stores[0]:>2}]"
    yield f"  South {cells(south)} {marks[0]}".rstrip()
    yield f"       {cells(letters)}"


class Game:
    def __init__(self, rules):
        self.rules = rules
        self.position = rules.start()
        self.past = []  # (notation, position before it)
        self.over = False

    def require_running(self):
        if self.over:
            raise MancalaError("the game is over")

    def pit_index(self, text):
        pit = LETTERS.find(text) if len(text) == 1 else -1
        if not 0 <= pit < self.rules.pits:
            raise MancalaError(f"there is no pit '{text}'")
        if pit not in self.rules.legal(self.position):
            empty = not self.position.pits[self.position.turn][pit]
            reason = "is empty" if empty else "would leave the opponent without seeds"
            raise MancalaError(f"{SIDES[self.position.turn]}'s pit {text} {reason}")
        return pit

    def move(self, text):
        self.require_running()
        mover = self.position.turn
        outcome = self.rules.sow(self.position, self.pit_index(text))
        self.past.append((text, self.position))
        self.position = outcome.position
        notes = []
        if outcome.captured:
            notes.append(f"captures {outcome.captured}")
        if outcome.again:
            notes.append("moves again")
        yield f"  {SIDES[mover]} plays {text}" + "".join(f", {note}" for note in notes)
        yield from self.check_end()

    def check_end(self):
        if not self.rules.finished(self.position):
            return
        self.over = True
        self.position = self.rules.settle(self.position)
        south, north = self.position.stores
        if south == north:
            yield f"  game over: drawn at {south} each"
        else:
            winner = SIDES[north > south]
            yield f"  game over: {winner} wins {max(south, north)} to {min(south, north)}"

    def swap(self):
        self.require_running()
        if not self.rules.settings.get("pie"):
            raise MancalaError("this game is played without the pie rule")
        if len(self.past) != 1 or self.position.turn != 1:
            raise MancalaError("swap is only allowed as the reply to the first move")
        before = self.position
        self.past.append(("swap", before))
        self.position = Position(before.pits[::-1], before.stores[::-1], 0)

    def undo(self):
        if not self.past:
            raise MancalaError("there is nothing to undo")
        notation, self.position = self.past.pop()
        self.over = False
        return notation


class Session:
    """Finds the method do_COMMAND for each line and prints what it yields."""

    def __init__(self):
        self.game = None

    def run(self, line):
        command, *args = line.split()
        method = getattr(self, f"do_{command}", None)
        if method is None:
            raise MancalaError(f"unknown command '{command}'")
        if self.game is None and command != "new":
            raise MancalaError("start a game with 'new' first")
        try:
            inspect.signature(method).bind(*args)
        except TypeError:
            raise MancalaError(f"wrong number of arguments for '{command}'") from None
        print(f"> {line}")
        for text in method(*args) or ():
            print(text)

    def do_new(self, name="", *settings):
        if name not in Rules.registry:
            raise MancalaError(f"rules must be one of {', '.join(sorted(Rules.registry))}")
        pairs = [setting.partition("=")[::2] for setting in settings]
        self.game = Game(Rules.registry[name](pairs))
        chosen = self.game.rules.settings.items()
        shown = {True: "yes", False: "no"}
        yield "  " + ", ".join(
            f"{key} {shown[value] if isinstance(value, bool) else value}"
            for key, value in sorted(chosen)
        )

    def do_move(self, *pits):
        if not pits:
            raise MancalaError("name at least one pit")
        for pit in pits:
            yield from self.game.move(pit)

    def do_swap(self):
        self.game.swap()
        yield "  sides swapped, South to move"

    def do_undo(self):
        yield f"  took back {self.game.undo()}"

    def do_moves(self):
        self.game.require_running()
        rules, position = self.game.rules, self.game.position
        me = position.turn
        for pit in rules.legal(position):
            outcome = rules.sow(position, pit)
            gain = outcome.position.stores[me] - position.stores[me]
            again = ", moves again" if outcome.again else ""
            yield f"  {LETTERS[pit]} ({position.pits[me][pit]}): +{gain}{again}"

    def do_hint(self, depth="4"):
        self.game.require_running()
        plies = between(1, 7)(depth)
        margin, line = best_line(self.game.rules, self.game.position, plies)
        mover = SIDES[self.game.position.turn]
        yield f"  {mover} should play {line[0]} (margin {margin:+d} after {' '.join(line)})"

    def do_board(self):
        yield from draw(self.game.position)

    def do_setup(self, *words):
        rows = [part.split() for part in " ".join(words).split("/")]
        if not 2 <= len(rows) <= 4:
            raise MancalaError("expected SOUTH / NORTH [/ STORES] [/ TURN]")
        south, north, stores, turn = rows + [["0", "0"], ["south"]][len(rows) - 2 :]
        size = self.game.rules.pits
        if len(south) != size or len(north) != size or len(stores) != 2:
            raise MancalaError(f"expected {size} pits a side and 2 stores")
        count = between(0, 200)
        side = one_of("south", "north")(" ".join(turn))
        position = Position(
            (tuple(map(count, south)), tuple(map(count, north))),
            tuple(map(count, stores)),
            int(side == "north"),
        )
        self.game = Game(self.game.rules)
        self.game.position = position
        yield from self.game.check_end()

    def do_history(self):
        moves = [f"{'SN'[before.turn]}:{text}" for text, before in self.game.past]
        yield "  " + (" ".join(moves) or "no moves yet")


def main():
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            session.run(line)
        except MancalaError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
