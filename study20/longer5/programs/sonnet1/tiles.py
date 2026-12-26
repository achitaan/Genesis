"""Referee an 11 by 11 word game, driven by commands on standard input."""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

SIZE = 11
CENTRE = (5, 5)  # (row, column) of F6
COLUMNS = "ABCDEFGHIJK"
RACK_LIMIT = 7
DICTIONARY_LIMIT = 60
BONUS = 20
BLANK = "?"
STEPS = {"across": (0, 1), "down": (1, 0)}
VALUES = {
    letter: value
    for value, letters in [(1, "aeioulnrst"), (2, "dg"), (3, "bcmp"),
                           (4, "fhvwy"), (5, "k"), (8, "jx"), (10, "qz")]
    for letter in letters
}

Square = tuple[int, int]  # (row, column), from 0


class CommandError(Exception):
    pass


@dataclass
class Player:
    score: int = 0
    rack: Counter = field(default_factory=Counter)


@dataclass
class Play:
    tiles: dict[Square, str]  # new tiles only; blanks are uppercase
    words: list[tuple[str, int]]  # main word first
    score: int

    def used(self) -> Counter:
        return Counter(BLANK if t.isupper() else t for t in self.tiles.values())


def premiums(square: Square) -> tuple[int, int]:
    """The (letter, word) multipliers of a square."""
    down, across = (abs(a - b) for a, b in zip(square, CENTRE))
    if down == across:
        if down in (1, 2):
            return 2, 1
        return 1, 3 if down == 5 else 2
    if {down, across} == {0, 4}:
        return 3, 1
    return 1, 1


def on_board(row: int, column: int) -> bool:
    return 0 <= row < SIZE and 0 <= column < SIZE


def score_word(letters: list[tuple[Square, str]], new: dict[Square, str]) -> int:
    total, multiplier = 0, 1
    for square, tile in letters:
        letter_factor, word_factor = premiums(square) if square in new else (1, 1)
        total += VALUES.get(tile, 0) * letter_factor  # blanks are worth 0
        multiplier *= word_factor
    return total * multiplier


def rack_text(rack: Counter) -> str:
    letters = sorted(rack.elements(), key=lambda t: (t == BLANK, t))
    return "".join(letters) or "-"


# Argument parsers

def matching(pattern: str, message: str):
    def parse(word: str) -> str:
        if re.fullmatch(pattern, word):
            return word
        raise CommandError(message)
    return parse


parse_word = matching(r"[a-z]{2,11}", "bad word")
parse_name = matching(r"[a-z]{1,8}", "bad name")
parse_tiles = matching(r"[a-z?]{1,7}", "bad tiles")
parse_direction = matching(r"across|down", "bad direction")


def parse_square(word: str) -> Square:
    if match := re.fullmatch(r"([A-K])(1[01]|[1-9])", word):
        return int(match[2]) - 1, COLUMNS.index(match[1])
    raise CommandError("bad square")


class Game:
    def __init__(self) -> None:
        self.board: dict[Square, str] = {}
        self.dictionary: set[str] = set()
        self.players: dict[str, Player] = {}  # in joining order
        self.history: list[tuple[str, str, Play]] = []  # (name, word, play)

    def find(self, name: str) -> Player:
        if name not in self.players:
            raise CommandError("unknown player")
        return self.players[name]

    def run_through(self, square: Square, step: Square,
                    new: dict[Square, str]) -> list[tuple[Square, str]]:
        """The unbroken line of tiles through a square, new tiles included."""
        def tile(at: Square) -> str | None:
            return new.get(at) or self.board.get(at)

        (row, column), (dr, dc) = square, step
        while tile((row - dr, column - dc)):
            row, column = row - dr, column - dc
        letters = []
        while found := tile((row, column)):
            letters.append(((row, column), found))
            row, column = row + dr, column + dc
        return letters

    def evaluate(self, rack: Counter, start: Square, direction: str,
                 word: str) -> Play:
        """Check a lay and score it, without changing anything."""
        if word not in self.dictionary:
            raise CommandError("not allowed")
        (row, column), (dr, dc) = start, STEPS[direction]
        length = len(word)
        if not on_board(row + dr * (length - 1), column + dc * (length - 1)):
            raise CommandError("off board")
        before = row - dr, column - dc
        after = row + dr * length, column + dc * length
        if before in self.board or after in self.board:
            raise CommandError("word runs on")

        squares = [(row + dr * i, column + dc * i) for i in range(length)]
        missing = []
        for square, letter in zip(squares, word):
            if square not in self.board:
                missing.append((square, letter))
            elif self.board[square].lower() != letter:
                raise CommandError("square taken")
        if not missing:
            raise CommandError("no new tile")
        if not self.board:
            if CENTRE not in squares:
                raise CommandError("must cover F6")
        elif len(missing) == length and not any(
                (r + i, c + j) in self.board
                for (r, c), _ in missing
                for i, j in ((0, 1), (1, 0), (0, -1), (-1, 0))):
            raise CommandError("not connected")

        available = rack.copy()
        new: dict[Square, str] = {}
        for square, letter in missing:
            if available[letter]:
                available[letter] -= 1
                new[square] = letter
            elif available[BLANK]:
                available[BLANK] -= 1
                new[square] = letter.upper()
            else:
                raise CommandError("rack lacks tiles")

        main = [(s, new.get(s) or self.board[s]) for s in squares]
        words = [(word, score_word(main, new))]
        for square in new:
            cross = self.run_through(square, (dc, dr), new)
            if len(cross) < 2:
                continue
            text = "".join(tile for _, tile in cross).lower()
            if text not in self.dictionary:
                raise CommandError(f"bad cross word {text}")
            words.append((text, score_word(cross, new)))
        bonus = BONUS if len(new) == RACK_LIMIT else 0
        return Play(new, words, sum(points for _, points in words) + bonus)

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
        player = self.find(name)
        if player.rack.total() + len(tiles) > RACK_LIMIT:
            raise CommandError("rack full")
        player.rack.update(tiles)
        print(name, rack_text(player.rack))

    def take(self, name: str, tiles: str) -> None:
        player = self.find(name)
        wanted = Counter(tiles)
        if not wanted <= player.rack:
            raise CommandError("rack lacks tiles")
        player.rack -= wanted
        print(name, rack_text(player.rack))

    def attempt(self, name: str, start: Square, direction: str, word: str,
                *, commit: bool = False) -> None:
        player = self.find(name)
        play = self.evaluate(player.rack, start, direction, word)
        if commit:
            self.board.update(play.tiles)
            player.rack -= play.used()
            player.score += play.score
            self.history.append((name, word, play))
        print(f"{name} scores {play.score}")
        for text, points in play.words:
            print(text, points)
        if len(play.tiles) == RACK_LIMIT:
            print(f"bonus {BONUS}")

    def lay(self, name: str, start: Square, direction: str, word: str) -> None:
        self.attempt(name, start, direction, word, commit=True)

    def undo(self) -> None:
        if not self.history:
            raise CommandError("nothing to undo")
        name, word, play = self.history[-1]
        player = self.players[name]
        if player.rack.total() + len(play.tiles) > RACK_LIMIT:
            raise CommandError("rack full")
        self.history.pop()
        for square in play.tiles:
            del self.board[square]
        player.rack.update(play.used())
        player.score -= play.score
        print(f"undone {name} {word}")

    def best(self, name: str) -> None:
        rack = self.find(name).rack
        best = None
        for word in self.dictionary:
            for row in range(SIZE):
                for column in range(SIZE):
                    for direction in STEPS:  # across sorts before down
                        try:
                            play = self.evaluate(rack, (row, column), direction, word)
                        except CommandError:
                            continue
                        key = (-play.score, len(play.tiles), word, row, column,
                               direction)
                        if best is None or key < best:
                            best = key
        if best is None:
            print("no move")
            return
        score, _, word, row, column, direction = best
        print(name, f"{COLUMNS[column]}{row + 1}", direction, word, -score)

    def show_board(self) -> None:
        for row in range(SIZE):
            print("".join(self.board.get((row, c), ".") for c in range(SIZE)))

    def list_players(self) -> None:
        for name, player in self.players.items():
            print(name, player.score, rack_text(player.rack))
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
    "try": (Game.attempt, LAY_ARGUMENTS),
    "undo": (Game.undo, ()),
    "best": (Game.best, (parse_name,)),
    "board": (Game.show_board, ()),
    "players": (Game.list_players, ()),
}


def execute(game: Game, words: list[str]) -> None:
    command, *args = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[command]
    if len(args) != len(parsers):
        raise CommandError("wrong arguments")
    action(game, *[parse(arg) for parse, arg in zip(parsers, args)])


def main() -> None:
    game = Game()
    for line in sys.stdin:
        if words := [w for w in line.rstrip("\n").split(" ") if w]:
            try:
                execute(game, words)
            except CommandError as error:
                print(f"error: {error}")


if __name__ == "__main__":
    main()
