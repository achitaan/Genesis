"""Referee an 11 by 11 word game, driven by commands on standard input."""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import NamedTuple

SIZE = 11
RACK_SIZE = 7
MAX_WORDS = 60
FULL_RACK_BONUS = 20
BLANK = "?"

LETTER_VALUES = {
    letter: value
    for letters, value in {
        "aeioulnrst": 1, "dg": 2, "bcmp": 3, "fhvwy": 4, "k": 5, "jx": 8, "qz": 10,
    }.items()
    for letter in letters
}


class CommandError(Exception):
    """A command that fails; the message is what the user sees."""


class Square(NamedTuple):
    row: int  # both counted from 0
    column: int

    def step(self, direction: "Direction", distance: int = 1) -> "Square":
        return Square(self.row + direction.rows * distance, self.column + direction.columns * distance)

    def __str__(self) -> str:
        return f"{chr(ord('A') + self.column)}{self.row + 1}"


class Direction(NamedTuple):
    name: str
    rows: int
    columns: int


ACROSS = Direction("across", 0, 1)
DOWN = Direction("down", 1, 0)
CENTRE = Square(SIZE // 2, SIZE // 2)


def multipliers(square: Square) -> tuple[int, int]:
    """Return the letter and the word multiplier of a square."""
    distances = sorted((abs(square.row - CENTRE.row), abs(square.column - CENTRE.column)))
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


class Tile(NamedTuple):
    letter: str
    is_blank: bool = False

    @property
    def value(self) -> int:
        return 0 if self.is_blank else LETTER_VALUES[self.letter]

    @property
    def rack_symbol(self) -> str:
        return BLANK if self.is_blank else self.letter

    def __str__(self) -> str:
        return self.letter.upper() if self.is_blank else self.letter


type Board = dict[Square, Tile]


@dataclass
class Player:
    name: str
    score: int = 0
    rack: Counter[str] = field(default_factory=Counter)

    def rack_text(self) -> str:
        return "".join(sorted(self.rack.elements(), key=lambda c: (c == BLANK, c))) or "-"

    def receive(self, tiles: Counter[str]) -> None:
        if self.rack.total() + tiles.total() > RACK_SIZE:
            raise CommandError("rack full")
        self.rack += tiles


@dataclass
class Play:
    player: Player
    word: str
    new_tiles: Board
    word_scores: list[tuple[str, int]]  # the main word, then the cross words

    @property
    def bonus(self) -> int:
        return FULL_RACK_BONUS if len(self.new_tiles) == RACK_SIZE else 0

    @property
    def score(self) -> int:
        return self.bonus + sum(points for _, points in self.word_scores)

    def tiles_used(self) -> Counter[str]:
        return Counter(tile.rack_symbol for tile in self.new_tiles.values())

    def __str__(self) -> str:
        lines = [f"{self.player.name} scores {self.score}"]
        lines += [f"{word} {points}" for word, points in self.word_scores]
        if self.bonus:
            lines.append(f"bonus {self.bonus}")
        return "\n".join(lines)


class Game:
    def __init__(self) -> None:
        self.dictionary: set[str] = set()
        self.roster: dict[str, Player] = {}
        self.tiles: Board = {}
        self.history: list[Play] = []

    def word(self, word: str) -> str:
        if word in self.dictionary:
            raise CommandError("already allowed")
        if len(self.dictionary) == MAX_WORDS:
            raise CommandError("dictionary full")
        self.dictionary.add(word)
        return f"{word} allowed"

    def ban(self, word: str) -> str:
        self._require_allowed(word)
        self.dictionary.remove(word)
        return f"{word} banned"

    def player(self, name: str) -> str:
        if name in self.roster:
            raise CommandError("name taken")
        self.roster[name] = Player(name)
        return f"{name} joins"

    def give(self, name: str, tiles: Counter[str]) -> str:
        player = self._player(name)
        player.receive(tiles)
        return f"{name} {player.rack_text()}"

    def take(self, name: str, tiles: Counter[str]) -> str:
        player = self._player(name)
        if not tiles <= player.rack:
            raise CommandError("rack lacks tiles")
        player.rack -= tiles
        return f"{name} {player.rack_text()}"

    def lay(self, name: str, start: Square, direction: Direction, word: str) -> str:
        play = self._judge(self._player(name), start, direction, word)
        self.tiles |= play.new_tiles
        play.player.rack -= play.tiles_used()
        play.player.score += play.score
        self.history.append(play)
        return str(play)

    def try_(self, name: str, start: Square, direction: Direction, word: str) -> str:
        return str(self._judge(self._player(name), start, direction, word))

    def undo(self) -> str:
        if not self.history:
            raise CommandError("nothing to undo")
        play = self.history[-1]
        play.player.receive(play.tiles_used())
        play.player.score -= play.score
        for square in play.new_tiles:
            del self.tiles[square]
        self.history.pop()
        return f"undone {play.player.name} {play.word}"

    def best(self, name: str) -> str:
        player = self._player(name)
        moves = []
        for word in self.dictionary:
            for row in range(SIZE):
                for column in range(SIZE):
                    for direction in (ACROSS, DOWN):
                        start = Square(row, column)
                        try:
                            play = self._judge(player, start, direction, word)
                        except CommandError:
                            continue
                        moves.append((-play.score, len(play.new_tiles), word, start, direction))
        if not moves:
            return "no move"
        # "across" sorts before "down", and squares sort by row, then column.
        negated_score, _, word, start, direction = min(moves)
        return f"{name} {start} {direction.name} {word} {-negated_score}"

    def board(self) -> str:
        return "\n".join(
            "".join(str(self.tiles.get(Square(row, column), ".")) for column in range(SIZE))
            for row in range(SIZE)
        )

    def players(self) -> str:
        lines = [f"{p.name} {p.score} {p.rack_text()}" for p in self.roster.values()]
        return "\n".join(lines) or "none"

    def _player(self, name: str) -> Player:
        try:
            return self.roster[name]
        except KeyError:
            raise CommandError("unknown player") from None

    def _require_allowed(self, word: str) -> None:
        if word not in self.dictionary:
            raise CommandError("not allowed")

    def _judge(self, player: Player, start: Square, direction: Direction, word: str) -> Play:
        """Check a play against every rule and score it, changing nothing."""
        self._require_allowed(word)
        squares = [start.step(direction, i) for i in range(len(word))]
        if max(squares[-1]) >= SIZE:
            raise CommandError("off board")
        if start.step(direction, -1) in self.tiles or squares[-1].step(direction) in self.tiles:
            raise CommandError("word runs on")

        needed = {}
        for square, letter in zip(squares, word):
            if square not in self.tiles:
                needed[square] = letter
            elif self.tiles[square].letter != letter:
                raise CommandError("square taken")
        if not needed:
            raise CommandError("no new tile")
        if not self.tiles:
            if CENTRE not in needed:
                raise CommandError("must cover F6")
        elif len(needed) == len(word) and not any(map(self._has_neighbour, needed)):
            raise CommandError("not connected")

        new_tiles = self._from_rack(player, needed)
        after = self.tiles | new_tiles
        word_scores = [self._score(squares, after, new_tiles)]
        crossing = DOWN if direction == ACROSS else ACROSS
        for square in new_tiles:
            line = self._line_through(square, crossing, after)
            if len(line) < 2:
                continue
            cross_word, points = self._score(line, after, new_tiles)
            if cross_word not in self.dictionary:
                raise CommandError(f"bad cross word {cross_word}")
            word_scores.append((cross_word, points))
        return Play(player, word, new_tiles, word_scores)

    def _has_neighbour(self, square: Square) -> bool:
        return any(
            square.step(direction, distance) in self.tiles
            for direction in (ACROSS, DOWN)
            for distance in (-1, 1)
        )

    @staticmethod
    def _from_rack(player: Player, needed: dict[Square, str]) -> Board:
        """Choose a tile for each square, using blanks only for missing letters."""
        rack = player.rack.copy()
        chosen = {}
        for square, letter in needed.items():
            tile = Tile(letter, is_blank=not rack[letter])
            if not rack[tile.rack_symbol]:
                raise CommandError("rack lacks tiles")
            rack[tile.rack_symbol] -= 1
            chosen[square] = tile
        return chosen

    @staticmethod
    def _line_through(square: Square, direction: Direction, board: Board) -> list[Square]:
        while (previous := square.step(direction, -1)) in board:
            square = previous
        line = []
        while square in board:
            line.append(square)
            square = square.step(direction)
        return line

    @staticmethod
    def _score(line: list[Square], board: Board, new_tiles: Board) -> tuple[str, int]:
        """Return the word along a line and its points; only new tiles multiply."""
        points = 0
        word_factor = 1
        for square in line:
            letter_multiplier, word_multiplier = (
                multipliers(square) if square in new_tiles else (1, 1)
            )
            points += board[square].value * letter_multiplier
            word_factor *= word_multiplier
        return "".join(board[square].letter for square in line), points * word_factor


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
    return Square(int(text[1:]) - 1, ord(text[0]) - ord("A"))


def parse_direction(text: str) -> Direction:
    for direction in (ACROSS, DOWN):
        if text == direction.name:
            return direction
    raise CommandError("bad direction")


PLAY_PARSERS = (parse_name, parse_square, parse_direction, parse_word)

COMMANDS = {
    "word": (Game.word, (parse_word,)),
    "ban": (Game.ban, (parse_word,)),
    "player": (Game.player, (parse_name,)),
    "give": (Game.give, (parse_name, parse_tiles)),
    "take": (Game.take, (parse_name, parse_tiles)),
    "lay": (Game.lay, PLAY_PARSERS),
    "try": (Game.try_, PLAY_PARSERS),
    "undo": (Game.undo, ()),
    "best": (Game.best, (parse_name,)),
    "board": (Game.board, ()),
    "players": (Game.players, ()),
}


def execute(game: Game, command: str, words: list[str]) -> str:
    if command not in COMMANDS:
        raise CommandError("unknown command")
    action, parsers = COMMANDS[command]
    if len(words) != len(parsers):
        raise CommandError("wrong arguments")
    return action(game, *(parse(word) for parse, word in zip(parsers, words)))


def main() -> None:
    game = Game()
    for line in sys.stdin:
        if not (words := line.split()):
            continue
        try:
            print(execute(game, words[0], words[1:]))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
