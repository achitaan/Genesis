"""Referee an 11 by 11 word game, driven by commands on standard input."""

import re
import sys
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import NamedTuple

SIZE = 11
RACK_SIZE = 7
MAX_WORDS = 60
FULL_RACK_BONUS = 20
BLANK = "?"
COLUMNS = "ABCDEFGHIJK"

LETTER_VALUES = {
    letter: value
    for letters, value in (
        ("aeioulnrst", 1),
        ("dg", 2),
        ("bcmp", 3),
        ("fhvwy", 4),
        ("k", 5),
        ("jx", 8),
        ("qz", 10),
    )
    for letter in letters
}


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


class Direction(NamedTuple):
    name: str
    row_step: int
    column_step: int

    @property
    def crossing(self) -> "Direction":
        return DOWN if self is ACROSS else ACROSS


ACROSS = Direction("across", 0, 1)
DOWN = Direction("down", 1, 0)


class Square(NamedTuple):
    row: int
    column: int

    def __str__(self) -> str:
        return f"{COLUMNS[self.column]}{self.row + 1}"

    def step(self, direction: Direction, distance: int = 1) -> "Square":
        return Square(
            self.row + distance * direction.row_step,
            self.column + distance * direction.column_step,
        )

    @property
    def on_board(self) -> bool:
        return 0 <= self.row < SIZE and 0 <= self.column < SIZE

    @property
    def multipliers(self) -> tuple[int, int]:
        """The letter and word multipliers of this square."""
        distances = sorted((abs(self.row - CENTRE.row), abs(self.column - CENTRE.column)))
        match distances:
            case [0, 4]:
                return 3, 1
            case [a, b] if a != b:
                return 1, 1
            case [1 | 2, _]:
                return 2, 1
            case [5, _]:
                return 1, 3
            case _:
                return 1, 2


CENTRE = Square(5, 5)

# Maps occupied squares to letters; a blank is stored as an uppercase letter.
type Tiles = dict[Square, str]


@dataclass(frozen=True)
class Play:
    """A valid lay: the new tiles, and the points of the main and cross words."""

    word: str
    tiles: Tiles
    words: list[tuple[str, int]]

    @property
    def bonus(self) -> int:
        return FULL_RACK_BONUS if len(self.tiles) == RACK_SIZE else 0

    @property
    def score(self) -> int:
        return sum(points for _, points in self.words) + self.bonus

    @property
    def rack_tiles(self) -> Counter[str]:
        """The tiles as they were on the rack."""
        return Counter(BLANK if t.isupper() else t for t in self.tiles.values())

    def describe(self, name: str) -> str:
        lines = [f"{name} scores {self.score}"]
        lines += [f"{word} {points}" for word, points in self.words]
        if self.bonus:
            lines.append(f"bonus {self.bonus}")
        return "\n".join(lines)


@dataclass
class Player:
    score: int = 0
    rack: Counter[str] = field(default_factory=Counter)

    @property
    def rack_text(self) -> str:
        tiles = sorted(self.rack.elements(), key=lambda tile: (tile == BLANK, tile))
        return "".join(tiles) or "-"

    def add_tiles(self, tiles: Counter[str]) -> None:
        if self.rack.total() + tiles.total() > RACK_SIZE:
            raise CommandError("rack full")
        self.rack += tiles

    def remove_tiles(self, tiles: Counter[str]) -> None:
        if not tiles <= self.rack:
            raise CommandError("rack lacks tiles")
        self.rack -= tiles


# Argument parsers


def parse_word(text: str) -> str:
    if not re.fullmatch(r"[a-z]{2,11}", text):
        raise CommandError("bad word")
    return text


def parse_name(text: str) -> str:
    if not re.fullmatch(r"[a-z]{1,8}", text):
        raise CommandError("bad name")
    return text


def parse_tiles(text: str) -> Counter[str]:
    if not re.fullmatch(r"[a-z?]{1,7}", text):
        raise CommandError("bad tiles")
    return Counter(text)


def parse_square(text: str) -> Square:
    if not re.fullmatch(r"[A-K]([1-9]|1[01])", text):
        raise CommandError("bad square")
    return Square(int(text[1:]) - 1, COLUMNS.index(text[0]))


def parse_direction(text: str) -> Direction:
    for direction in (ACROSS, DOWN):
        if text == direction.name:
            return direction
    raise CommandError("bad direction")


def draw_tiles(rack: Counter[str], needed: dict[Square, str]) -> Tiles:
    """Take the needed letters from the rack in order, falling back on blanks."""
    left = rack.copy()
    drawn: Tiles = {}
    for square, letter in needed.items():
        if left[letter]:
            left[letter] -= 1
            drawn[square] = letter
        elif left[BLANK]:
            left[BLANK] -= 1
            drawn[square] = letter.upper()
        else:
            raise CommandError("rack lacks tiles")
    return drawn


def word_points(squares: list[Square], tiles: Tiles, new: Tiles) -> int:
    total = 0
    word_multiplier = 1
    for square in squares:
        value = LETTER_VALUES.get(tiles[square], 0)
        if square in new:
            for_letter, for_word = square.multipliers
            value *= for_letter
            word_multiplier *= for_word
        total += value
    return total * word_multiplier


def line_through(square: Square, direction: Direction, tiles: Tiles) -> list[Square]:
    """Return the unbroken run of occupied squares through the given one."""
    start = square
    while (before := start.step(direction, -1)) in tiles:
        start = before
    run = [start]
    while (after := run[-1].step(direction)) in tiles:
        run.append(after)
    return run


class Game:
    def __init__(self) -> None:
        self.allowed: set[str] = set()
        self.players_by_name: dict[str, Player] = {}
        self.tiles: Tiles = {}
        self.history: list[tuple[str, Play]] = []

    def _player(self, name: str) -> Player:
        try:
            return self.players_by_name[name]
        except KeyError:
            raise CommandError("unknown player") from None

    # Working out plays

    def _plan(
        self, rack: Counter[str], start: Square, direction: Direction, word: str
    ) -> Play:
        """Check a lay and score it, without changing anything."""
        if word not in self.allowed:
            raise CommandError("not allowed")
        squares = [start.step(direction, i) for i in range(len(word))]
        if not squares[-1].on_board:
            raise CommandError("off board")
        if start.step(direction, -1) in self.tiles or squares[-1].step(direction) in self.tiles:
            raise CommandError("word runs on")

        needed: dict[Square, str] = {}
        for square, letter in zip(squares, word):
            if square not in self.tiles:
                needed[square] = letter
            elif self.tiles[square].lower() != letter:
                raise CommandError("square taken")
        if not needed:
            raise CommandError("no new tile")
        self._check_connected(squares, needed)

        new = draw_tiles(rack, needed)
        combined = self.tiles | new
        words = [(word, word_points(squares, combined, new))]
        words += self._cross_words(new, combined, direction.crossing)
        return Play(word, new, words)

    def _check_connected(self, squares: list[Square], needed: dict[Square, str]) -> None:
        if not self.tiles:
            if CENTRE not in squares:
                raise CommandError("must cover F6")
            return
        reuses = len(needed) < len(squares)
        touches = any(
            square.step(direction, distance) in self.tiles
            for square in needed
            for direction in (ACROSS, DOWN)
            for distance in (-1, 1)
        )
        if not (reuses or touches):
            raise CommandError("not connected")

    def _cross_words(
        self, new: Tiles, combined: Tiles, direction: Direction
    ) -> Iterator[tuple[str, int]]:
        for square in new:
            run = line_through(square, direction, combined)
            if len(run) < 2:
                continue
            word = "".join(combined[s] for s in run).lower()
            if word not in self.allowed:
                raise CommandError(f"bad cross word {word}")
            yield word, word_points(run, combined, new)

    def _valid_plays(
        self, rack: Counter[str]
    ) -> Iterator[tuple[Play, Square, Direction]]:
        """Yield every play; order: word, then row, then column, then across first."""
        for word in sorted(self.allowed):
            for row in range(SIZE):
                for column in range(SIZE):
                    for direction in (ACROSS, DOWN):
                        start = Square(row, column)
                        try:
                            play = self._plan(rack, start, direction, word)
                        except CommandError:
                            continue
                        yield play, start, direction

    # Commands

    def word(self, word: str) -> str:
        if word in self.allowed:
            raise CommandError("already allowed")
        if len(self.allowed) == MAX_WORDS:
            raise CommandError("dictionary full")
        self.allowed.add(word)
        return f"{word} allowed"

    def ban(self, word: str) -> str:
        if word not in self.allowed:
            raise CommandError("not allowed")
        self.allowed.remove(word)
        return f"{word} banned"

    def player(self, name: str) -> str:
        if name in self.players_by_name:
            raise CommandError("name taken")
        self.players_by_name[name] = Player()
        return f"{name} joins"

    def give(self, name: str, tiles: Counter[str]) -> str:
        player = self._player(name)
        player.add_tiles(tiles)
        return f"{name} {player.rack_text}"

    def take(self, name: str, tiles: Counter[str]) -> str:
        player = self._player(name)
        player.remove_tiles(tiles)
        return f"{name} {player.rack_text}"

    def lay(self, name: str, start: Square, direction: Direction, word: str) -> str:
        player = self._player(name)
        play = self._plan(player.rack, start, direction, word)
        player.remove_tiles(play.rack_tiles)
        player.score += play.score
        self.tiles |= play.tiles
        self.history.append((name, play))
        return play.describe(name)

    def try_lay(self, name: str, start: Square, direction: Direction, word: str) -> str:
        rack = self._player(name).rack
        return self._plan(rack, start, direction, word).describe(name)

    def undo(self) -> str:
        if not self.history:
            raise CommandError("nothing to undo")
        name, play = self.history[-1]
        player = self._player(name)
        player.add_tiles(play.rack_tiles)
        player.score -= play.score
        for square in play.tiles:
            del self.tiles[square]
        self.history.pop()
        return f"undone {name} {play.word}"

    def best(self, name: str) -> str:
        rack = self._player(name).rack
        # max keeps the first of equals, so the order of plays settles later ties.
        best = max(
            self._valid_plays(rack),
            key=lambda found: (found[0].score, -len(found[0].tiles)),
            default=None,
        )
        if best is None:
            return "no move"
        play, start, direction = best
        return f"{name} {start} {direction.name} {play.word} {play.score}"

    def board(self) -> str:
        return "\n".join(
            "".join(self.tiles.get(Square(row, column), ".") for column in range(SIZE))
            for row in range(SIZE)
        )

    def players(self) -> str:
        lines = [
            f"{name} {player.score} {player.rack_text}"
            for name, player in self.players_by_name.items()
        ]
        return "\n".join(lines) or "none"


LAY_PARSERS = (parse_name, parse_square, parse_direction, parse_word)

COMMANDS = {
    "word": (Game.word, (parse_word,)),
    "ban": (Game.ban, (parse_word,)),
    "player": (Game.player, (parse_name,)),
    "give": (Game.give, (parse_name, parse_tiles)),
    "take": (Game.take, (parse_name, parse_tiles)),
    "lay": (Game.lay, LAY_PARSERS),
    "try": (Game.try_lay, LAY_PARSERS),
    "undo": (Game.undo, ()),
    "best": (Game.best, (parse_name,)),
    "board": (Game.board, ()),
    "players": (Game.players, ()),
}


def execute(game: Game, words: list[str]) -> str:
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[command]
    if len(arguments) != len(parsers):
        raise CommandError("wrong arguments")
    return action(game, *(parse(word) for parse, word in zip(parsers, arguments)))


def main() -> None:
    game = Game()
    for line in sys.stdin:
        words = [word for word in line.rstrip("\n").split(" ") if word]
        if not words:
            continue
        try:
            print(execute(game, words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
