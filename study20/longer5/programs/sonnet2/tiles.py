"""Referee an 11 by 11 word game, driven by commands on standard input."""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

SIZE = 11
COLUMNS = "ABCDEFGHIJK"
CENTRE = (5, 5)  # (column, row), zero-based
RACK_LIMIT = 7
DICTIONARY_LIMIT = 60
BONUS = 20
STEPS = {"across": (1, 0), "down": (0, 1)}
VALUES = {
    letter: value
    for value, letters in {1: "aeioulnrst", 2: "dg", 3: "bcmp", 4: "fhvwy",
                           5: "k", 8: "jx", 10: "qz"}.items()
    for letter in letters
}

type Square = tuple[int, int]


class CommandError(Exception):
    pass


@dataclass
class Player:
    score: int = 0
    rack: Counter = field(default_factory=Counter)

    def rack_text(self) -> str:
        return "".join(sorted(self.rack.elements(), key=lambda t: (t == "?", t))) or "-"


@dataclass
class Play:
    score: int
    words: list[tuple[str, int]]
    placed: dict[Square, str]  # new tiles; uppercase marks a blank
    used: Counter


def premiums(square: Square) -> tuple[int, int]:
    """The (letter, word) multipliers of a square."""
    dx, dy = (abs(a - b) for a, b in zip(square, CENTRE))
    if dx == dy:
        if dx in (1, 2):
            return 2, 1
        return 1, 3 if dx == 5 else 2
    return (3, 1) if {dx, dy} == {0, 4} else (1, 1)


def on_board(x: int, y: int) -> bool:
    return 0 <= x < SIZE and 0 <= y < SIZE


# Argument parsers

def parser(pattern: str, complaint: str):
    def parse(word: str) -> str:
        if not re.fullmatch(pattern, word):
            raise CommandError(complaint)
        return word
    return parse


parse_word = parser(r"[a-z]{2,11}", "bad word")
parse_name = parser(r"[a-z]{1,8}", "bad name")
parse_tiles = parser(r"[a-z?]{1,7}", "bad tiles")
parse_direction = parser(r"across|down", "bad direction")


def parse_square(word: str) -> Square:
    if match := re.fullmatch(r"([A-K])(1[01]|[1-9])", word):
        return COLUMNS.index(match[1]), int(match[2]) - 1
    raise CommandError("bad square")


class Game:
    def __init__(self) -> None:
        self.dictionary: set[str] = set()
        self.players: dict[str, Player] = {}
        self.board: dict[Square, str] = {}
        self.history: list[tuple[str, str, Play]] = []

    def player(self, name: str) -> Player:
        if name not in self.players:
            raise CommandError("unknown player")
        return self.players[name]

    def evaluate(self, player: Player, start: Square, direction: str, word: str) -> Play:
        """Check and score a lay without changing anything."""
        board = self.board
        if word not in self.dictionary:
            raise CommandError("not allowed")
        dx, dy = STEPS[direction]
        x, y = start
        cells = [(x + i * dx, y + i * dy) for i in range(len(word))]
        if not on_board(*cells[-1]):
            raise CommandError("off board")
        if (x - dx, y - dy) in board or (x + len(word) * dx, y + len(word) * dy) in board:
            raise CommandError("word runs on")
        if any(c in board and board[c].lower() != letter for c, letter in zip(cells, word)):
            raise CommandError("square taken")
        new = [(c, letter) for c, letter in zip(cells, word) if c not in board]
        if not new:
            raise CommandError("no new tile")
        if not board:
            if CENTRE not in cells:
                raise CommandError("must cover F6")
        elif len(new) == len(word) and not any(
            (cx + i, cy + j) in board
            for (cx, cy), _ in new
            for i, j in ((1, 0), (-1, 0), (0, 1), (0, -1))
        ):
            raise CommandError("not connected")

        placed: dict[Square, str] = {}
        used: Counter = Counter()
        for cell, letter in new:
            if used[letter] < player.rack[letter]:
                used[letter] += 1
                placed[cell] = letter
            elif used["?"] < player.rack["?"]:
                used["?"] += 1
                placed[cell] = letter.upper()
            else:
                raise CommandError("rack lacks tiles")

        words = [(word, self.word_score(cells, placed))]
        for cell in placed:  # in order along the main word
            run = self.run_through(cell, dy, dx, placed)
            if len(run) > 1:
                cross = "".join((placed.get(c) or board[c]).lower() for c in run)
                if cross not in self.dictionary:
                    raise CommandError(f"bad cross word {cross}")
                words.append((cross, self.word_score(run, placed)))
        total = sum(score for _, score in words) + (BONUS if len(placed) == RACK_LIMIT else 0)
        return Play(total, words, placed, used)

    def run_through(self, cell: Square, dx: int, dy: int, placed: dict) -> list[Square]:
        """The unbroken line of tiles through a cell in the given direction."""
        def filled(c: Square) -> bool:
            return c in self.board or c in placed

        x, y = cell
        while filled((x - dx, y - dy)):
            x, y = x - dx, y - dy
        run = []
        while filled((x, y)):
            run.append((x, y))
            x, y = x + dx, y + dy
        return run

    def word_score(self, cells: list[Square], placed: dict[Square, str]) -> int:
        total, multiplier = 0, 1
        for cell in cells:
            tile = placed.get(cell) or self.board[cell]
            value = VALUES.get(tile, 0)  # blanks are uppercase, so worth nothing
            if cell in placed:
                letter_factor, word_factor = premiums(cell)
                value *= letter_factor
                multiplier *= word_factor
            total += value
        return total * multiplier

    @staticmethod
    def report(name: str, play: Play) -> None:
        print(f"{name} scores {play.score}")
        for word, score in play.words:
            print(word, score)
        if len(play.placed) == RACK_LIMIT:
            print(f"bonus {BONUS}")

    # Commands

    def allow(self, word: str) -> None:
        if word in self.dictionary:
            raise CommandError("already allowed")
        if len(self.dictionary) >= DICTIONARY_LIMIT:
            raise CommandError("dictionary full")
        self.dictionary.add(word)
        print(f"{word} allowed")

    def ban(self, word: str) -> None:
        if word not in self.dictionary:
            raise CommandError("not allowed")
        self.dictionary.remove(word)
        print(f"{word} banned")

    def join(self, name: str) -> None:
        if name in self.players:
            raise CommandError("name taken")
        self.players[name] = Player()
        print(f"{name} joins")

    def give(self, name: str, tiles: str) -> None:
        player = self.player(name)
        if player.rack.total() + len(tiles) > RACK_LIMIT:
            raise CommandError("rack full")
        player.rack.update(tiles)
        print(name, player.rack_text())

    def take(self, name: str, tiles: str) -> None:
        player = self.player(name)
        wanted = Counter(tiles)
        if not wanted <= player.rack:
            raise CommandError("rack lacks tiles")
        player.rack -= wanted
        print(name, player.rack_text())

    def lay(self, name: str, start: Square, direction: str, word: str) -> None:
        player = self.player(name)
        play = self.evaluate(player, start, direction, word)
        self.board.update(play.placed)
        player.rack -= play.used
        player.score += play.score
        self.history.append((name, word, play))
        self.report(name, play)

    def try_lay(self, name: str, start: Square, direction: str, word: str) -> None:
        self.report(name, self.evaluate(self.player(name), start, direction, word))

    def undo(self) -> None:
        if not self.history:
            raise CommandError("nothing to undo")
        name, word, play = self.history[-1]
        player = self.players[name]
        if player.rack.total() + play.used.total() > RACK_LIMIT:
            raise CommandError("rack full")
        self.history.pop()
        for cell in play.placed:
            del self.board[cell]
        player.rack += play.used
        player.score -= play.score
        print(f"undone {name} {word}")

    def best(self, name: str) -> None:
        player = self.player(name)
        best = None
        for word in self.dictionary:
            for row in range(SIZE):
                for column in range(SIZE):
                    for direction in STEPS:
                        try:
                            play = self.evaluate(player, (column, row), direction, word)
                        except CommandError:
                            continue
                        # Smallest key wins; "across" sorts before "down".
                        key = (-play.score, len(play.placed), word, row, column, direction)
                        if best is None or key < best:
                            best = key
        if best is None:
            print("no move")
        else:
            score, _, word, row, column, direction = best
            print(f"{name} {COLUMNS[column]}{row + 1} {direction} {word} {-score}")

    def show_board(self) -> None:
        for row in range(SIZE):
            print("".join(self.board.get((column, row), ".") for column in range(SIZE)))

    def show_players(self) -> None:
        for name, player in self.players.items():
            print(name, player.score, player.rack_text())
        if not self.players:
            print("none")


LAY_ARGUMENTS = (parse_name, parse_square, parse_direction, parse_word)
COMMANDS = {
    "word": (Game.allow, (parse_word,)),
    "ban": (Game.ban, (parse_word,)),
    "player": (Game.join, (parse_name,)),
    "give": (Game.give, (parse_name, parse_tiles)),
    "take": (Game.take, (parse_name, parse_tiles)),
    "lay": (Game.lay, LAY_ARGUMENTS),
    "try": (Game.try_lay, LAY_ARGUMENTS),
    "undo": (Game.undo, ()),
    "best": (Game.best, (parse_name,)),
    "board": (Game.show_board, ()),
    "players": (Game.show_players, ()),
}


def execute(game: Game, words: list[str]) -> None:
    command, *args = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    handler, parsers = COMMANDS[command]
    if len(args) != len(parsers):
        raise CommandError("wrong arguments")
    handler(game, *[parse(arg) for parse, arg in zip(parsers, args)])


def main() -> None:
    game = Game()
    for line in sys.stdin:
        if words := [word for word in line.rstrip("\r\n").split(" ") if word]:
            try:
                execute(game, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
