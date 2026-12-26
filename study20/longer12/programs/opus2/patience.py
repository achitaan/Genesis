"""Play and solve card games for one player.

Commands are read from stdin, one per line; results go to stdout.

Rules describe a game, a Position is what lies on the table (it is never
changed, moves make new ones), and a Table plays a game with its history.
"""

import re
import sys
from dataclasses import dataclass
from typing import NamedTuple, Optional

RANKS = "A23456789TJQK"
SUITS = "SHCD"
RED_SUITS = "HD"
CELL_NAMES = "abcd"
MAX_COLUMNS = 10
MAX_CARDS = 52
SEARCH_LIMIT = 1000     # positions that solve may look at


class CommandError(Exception):
    """A mistake in the input; the text is the message to print.

    line is the number of the line at fault if it is not the current one.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def parse_number(field, low, high):
    """The number in a field, or None if it is none or out of range."""
    if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    return None


# ---------------------------------------------------------------- the game

class Card(NamedTuple):
    rank: int       # from 1
    suit: str

    def is_red(self):
        return self.suit in RED_SUITS

    def __str__(self):
        return RANKS[self.rank - 1] + self.suit


@dataclass
class Rules:
    suits: int = 4
    ranks: int = 13
    columns: int = 7
    deal: int = 28
    cells: int = 0
    draw: int = 1
    redeals: int = 0
    build: str = "colour"
    empty: str = "any"
    group: str = "any"

    def suit_letters(self):
        return SUITS[:self.suits]

    def cards(self):
        """All cards of the game, by suit and rising rank."""
        return [Card(rank, suit) for suit in self.suit_letters()
                for rank in range(1, self.ranks + 1)]

    def fits(self, card, below):
        """Whether a card may lie on another one in a column."""
        if card.rank != below.rank - 1:
            return False
        if self.build == "colour":
            return card.is_red() != below.is_red()
        return self.build == "any" or card.suit == below.suit


# The values that a rule may have: a range of numbers or a list of words.
RULE_VALUES = {
    "suits": (1, 4),
    "ranks": (1, 13),
    "columns": (1, MAX_COLUMNS),
    "deal": (0, MAX_CARDS),
    "cells": (0, len(CELL_NAMES)),
    "draw": (1, 5),
    "redeals": (0, 9),
    "build": ["colour", "suit", "any"],
    "empty": ["any", "highest", "none"],
    "group": ["any", "cells", "one"],
}


def parse_rule_value(rule, field):
    allowed = RULE_VALUES[rule]
    if isinstance(allowed, tuple):
        value = parse_number(field, *allowed)
    else:
        value = field if field in allowed else None
    if value is None:
        raise CommandError(f"bad field {field}")
    return value


def parse_rules(lines):
    """Read the lines (number, words) of a block between game and end."""
    values = {}
    for number, (rule, *fields) in lines:
        try:
            if rule not in RULE_VALUES:
                raise CommandError(f"unknown rule {rule}")
            if len(fields) != 1:
                raise CommandError("wrong number of fields")
            if rule in values:
                raise CommandError(f"rule {rule} is there twice")
            values[rule] = parse_rule_value(rule, fields[0])
        except CommandError as error:
            raise CommandError(str(error), number) from None
    rules = Rules(**values)
    count = len(rules.cards())
    if rules.deal > count:
        raise CommandError(f"cannot deal {rules.deal} of {count} cards")
    return rules


# ---------------------------------------------------------------- moves

class Move(NamedTuple):
    """A move of cards, or a draw if source is "draw".

    source is a column number, the letter of a cell or "w"; target is a
    column number, "cell" or "home".
    """
    source: object
    target: object = None
    count: int = 1

    def __str__(self):
        if self.source == "draw":
            return "draw"
        text = f"{self.source} {self.target}"
        return f"{text} {self.count}" if self.count > 1 else text


DRAW = Move("draw")


def replaced(row, index, value):
    """A copy of a tuple with another value at one index."""
    return row[:index] + (value,) + row[index + 1:]


class Position(NamedTuple):
    """The cards on the table.  In every row the free card is the last one,
    but the next card of the stock is its first one."""
    columns: tuple      # tuples of cards
    cells: tuple        # cards or None
    stock: tuple
    waste: tuple
    home: tuple         # the number of cards at home for each suit
    redeals: int

    @classmethod
    def dealt(cls, rules, order):
        dealt = order[:rules.deal]
        return cls(columns=tuple(tuple(dealt[first::rules.columns])
                                 for first in range(rules.columns)),
                   cells=(None,) * rules.cells,
                   stock=tuple(order[rules.deal:]),
                   waste=(),
                   home=(0,) * rules.suits,
                   redeals=rules.redeals)

    def is_solved(self, rules):
        return all(count == rules.ranks for count in self.home)

    def cards_at(self, source):
        if source == "w":
            return self.waste
        if isinstance(source, int):
            return self.columns[source - 1]
        card = self.cells[CELL_NAMES.index(source)]
        return (card,) if card else ()

    def group_limit(self, rules):
        """How many cards can move together, None for no limit."""
        if rules.group == "any":
            return None
        return 1 if rules.group == "one" else self.cells.count(None) + 1

    def goes_home(self, card):
        return self.home[SUITS.index(card.suit)] == card.rank - 1

    # -- checking moves

    def check_move(self, rules, move):
        """Raise a CommandError if the move is not possible."""
        source, target, count = move
        cards = self.cards_at(source)
        if not cards:
            raise CommandError(f"nothing at {source}")
        if len(cards) < count:
            raise CommandError(f"only {len(cards)} cards at {source}")
        if source == target:
            raise CommandError("same place")
        if target == "cell" and str(source) in CELL_NAMES:
            raise CommandError("already in a cell")
        if count > 1 and target in ("home", "cell"):
            raise CommandError("only one card can go there")
        moved = cards[-count:]
        for below, card in zip(moved, moved[1:]):
            if not rules.fits(card, below):
                raise CommandError(f"{below} and {card} are not in sequence")
        limit = self.group_limit(rules)
        if limit is not None and count > limit:
            raise CommandError(f"only {limit} cards can move together")
        self.check_target(rules, moved[0], target)

    def check_target(self, rules, card, target):
        """Raise a CommandError if the card cannot be put on the target."""
        if target == "home":
            if not self.goes_home(card):
                raise CommandError(f"{card} cannot go home")
        elif target == "cell":
            if None not in self.cells:
                raise CommandError("no free cell")
        elif self.columns[target - 1]:
            below = self.columns[target - 1][-1]
            if not rules.fits(card, below):
                raise CommandError(f"{card} does not go on {below}")
        elif (rules.empty == "none"
              or rules.empty == "highest" and card.rank != rules.ranks):
            raise CommandError(f"{card} cannot go to an empty column")

    def check_draw(self):
        if not self.stock and not self.waste:
            raise CommandError("no cards to draw")
        if not self.stock and not self.redeals:
            raise CommandError("no redeals left")

    def longest_group(self, rules, source):
        """The greatest number of cards that can be taken from a source."""
        cards = self.cards_at(source)
        limit = self.group_limit(rules)
        if limit is None or limit > len(cards):
            limit = len(cards)
        count = min(1, limit)
        while count < limit and rules.fits(cards[-count], cards[-count - 1]):
            count += 1
        return count

    def possible_moves(self, rules):
        """Yield all possible moves in their order."""
        column_numbers = range(1, len(self.columns) + 1)
        for source in [*column_numbers, *CELL_NAMES[:len(self.cells)], "w"]:
            longest = self.longest_group(rules, source)
            for target in ["home", *column_numbers, "cell"]:
                for count in range(1, longest + 1):
                    move = Move(source, target, count)
                    try:
                        self.check_move(rules, move)
                    except CommandError:
                        continue
                    yield move
        try:
            self.check_draw()
        except CommandError:
            return
        yield DRAW

    # -- doing moves

    def after(self, rules, move):
        """The position after a possible move."""
        if move == DRAW:
            return self.after_draw(rules)
        moved = self.cards_at(move.source)[-move.count:]
        return self.taken(move.source, move.count).put(move.target, moved)

    def after_draw(self, rules):
        if not self.stock:
            return self._replace(stock=self.waste, waste=(),
                                 redeals=self.redeals - 1)
        return self._replace(stock=self.stock[rules.draw:],
                             waste=self.waste + self.stock[:rules.draw])

    def taken(self, source, count):
        if source == "w":
            return self._replace(waste=self.waste[:-count])
        if isinstance(source, int):
            rest = self.columns[source - 1][:-count]
            return self._replace(
                columns=replaced(self.columns, source - 1, rest))
        return self._replace(
            cells=replaced(self.cells, CELL_NAMES.index(source), None))

    def put(self, target, cards):
        if target == "home":
            index = SUITS.index(cards[0].suit)
            return self._replace(
                home=replaced(self.home, index, cards[0].rank))
        if target == "cell":
            return self._replace(cells=replaced(
                self.cells, self.cells.index(None), cards[0]))
        return self._replace(columns=replaced(
            self.columns, target - 1, self.columns[target - 1] + cards))

    # -- showing

    def lines(self, rules):
        home = [suit + (RANKS[count - 1] if count else "-")
                for suit, count in zip(rules.suit_letters(), self.home)]
        yield " ".join(["home", *home])
        if self.cells:
            yield " ".join(["cells", *(str(card or "-")
                                       for card in self.cells)])
        yield (f"stock {len(self.stock)}, waste {cards_text(self.waste)}, "
               f"redeals {self.redeals}")
        for number, column in enumerate(self.columns, 1):
            yield f"{number}: {cards_text(column)}"


def cards_text(cards):
    return " ".join(map(str, cards)) or "-"


def moves_text(moves):
    return ", ".join(map(str, moves)) or "none"


def solve(rules, start):
    """Look for the shortest solution; return the line to print.

    Positions are searched by the number of moves.  Each one keeps the first
    way that reaches it, which is the first one in the order of moves because
    positions and their moves are gone through in this order.
    """
    if start.is_solved(rules):
        return "already solved"
    reached = {start: None}     # position: (position before, move)
    newest = [start]
    length = 0
    while newest:
        length += 1
        following = []
        for position in newest:
            for move in position.possible_moves(rules):
                result = position.after(rules, move)
                if result in reached:
                    continue
                reached[result] = position, move
                if result.is_solved(rules):
                    way = way_to(result, reached)
                    return f"{length} moves: {moves_text(way)}"
                following.append(result)
        if len(reached) > SEARCH_LIMIT:
            return f"gave up at {length} moves"
        newest = following
    return "cannot be solved"


def way_to(position, reached):
    moves = []
    while reached[position] is not None:
        position, move = reached[position]
        moves.append(move)
    return moves[::-1]


# ---------------------------------------------------------------- playing

class Table:
    """A game that is being played."""

    def __init__(self, rules, order):
        self.rules = rules
        self.position = Position.dealt(rules, order)
        self.done = []      # (move, position before it)

    def play(self, move):
        """Do a move that is known to be possible."""
        self.done.append((move, self.position))
        self.position = self.position.after(self.rules, move)

    def solved_lines(self):
        """The message to print after a move, if it solved the game."""
        if self.position.is_solved(self.rules):
            return [f"solved in {len(self.done)} moves"]
        return []

    def move(self, source_field, target_field, count):
        source = self.find_place(source_field)
        target = self.find_place(target_field)
        move = Move(source, target, count)
        self.position.check_move(self.rules, move)
        self.play(move)
        return self.solved_lines()

    def find_place(self, field):
        """Turn a field for a place into the form used in a Move."""
        if field in ("w", "home", "cell"):
            return field
        if field in CELL_NAMES:
            exists = CELL_NAMES.index(field) < self.rules.cells
            place = field
        else:
            place = int(field)
            exists = place <= self.rules.columns
        if not exists:
            raise CommandError(f"there is no {field}")
        return place

    def draw(self):
        self.position.check_draw()
        self.play(DRAW)
        return []

    def undo(self, count):
        if count > len(self.done):
            raise CommandError(f"only {len(self.done)} moves to take back")
        self.position = self.done[-count][1]
        del self.done[-count:]
        return []

    def auto(self):
        moves = []
        while move := self.first_move_home():
            self.play(move)
            moves.append(move)
        lines = [f"auto: {moves_text(moves)}"]
        return lines + self.solved_lines() if moves else lines

    def first_move_home(self) -> Optional[Move]:
        for move in self.position.possible_moves(self.rules):
            if move.target == "home":
                return move
        return None

    def show(self):
        return list(self.position.lines(self.rules))

    def moves(self):
        moves = self.position.possible_moves(self.rules)
        return [f"moves: {moves_text(moves)}"]

    def solve(self):
        return [solve(self.rules, self.position)]

    def history(self):
        return [f"history: {moves_text(move for move, _ in self.done)}"]


# ---------------------------------------------------------------- commands

def shuffled(cards, seed):
    """The cards in the order that belongs to a seed."""
    order = list(cards)
    value = seed
    for size in range(len(order), 1, -1):
        value = (value * 1103515245 + 12345) % 2147483648
        other = value // 65536 % size
        order[size - 1], order[other] = order[other], order[size - 1]
    return order


def number_field(low, high):
    def parse(field):
        value = parse_number(field, low, high)
        if value is None:
            raise CommandError(f"bad field {field}")
        return value
    return parse


def place_field(*words):
    """A place, which stays as typed: a column number or one of the words."""
    def parse(field):
        if field not in words:
            number_field(1, MAX_COLUMNS)(field)
        return field
    return parse


class Player:
    """Carries out the commands."""

    # command: (fields, number of them that may be missing at the end)
    TABLE_COMMANDS = {
        "show": ([], 0),
        "move": ([place_field(*CELL_NAMES, "w"), place_field("cell", "home"),
                  number_field(1, MAX_CARDS)], 1),
        "draw": ([], 0),
        "undo": ([number_field(1, 999)], 0),
        "moves": ([], 0),
        "auto": ([], 0),
        "solve": ([], 0),
        "history": ([], 0),
    }
    MAX_CARD_FIELDS = 99

    def __init__(self):
        self.rules = None
        self.table = None

    def game(self, fields, lines, has_end):
        """Take over the rules of a block, if they are right."""
        if fields:
            raise CommandError("wrong number of fields")
        if not has_end:
            raise CommandError("missing end")
        self.rules = parse_rules(lines)
        self.table = None

    def run(self, words):
        """Carry out a command on a single line; return lines to print."""
        command, *fields = words
        if command == "shuffle":
            return self.shuffle(fields)
        if command == "cards":
            return self.cards(fields)
        if command not in self.TABLE_COMMANDS:
            raise CommandError(f"unknown command {command}")
        parsers, optional = self.TABLE_COMMANDS[command]
        if not len(parsers) - optional <= len(fields) <= len(parsers):
            raise CommandError("wrong number of fields")
        values = [parse(field) for parse, field in zip(parsers, fields)]
        if command == "move" and len(values) == 2:
            values.append(1)
        self.check_game()
        if self.table is None:
            raise CommandError("no cards")
        return getattr(self.table, command)(*values)

    def check_game(self):
        if self.rules is None:
            raise CommandError("no game")

    def shuffle(self, fields):
        if len(fields) != 1:
            raise CommandError("wrong number of fields")
        seed = number_field(0, 999999)(fields[0])
        self.check_game()
        self.table = Table(self.rules, shuffled(self.rules.cards(), seed))
        return []

    def cards(self, fields):
        if not 1 <= len(fields) <= self.MAX_CARD_FIELDS:
            raise CommandError("wrong number of fields")
        self.check_game()
        missing = {str(card): card for card in self.rules.cards()}
        known = set(missing)
        order = []
        for field in fields:
            if field not in known:
                raise CommandError(f"no card {field} in this game")
            if field not in missing:
                raise CommandError(f"{field} is there twice")
            order.append(missing.pop(field))
        if missing:
            raise CommandError(f"{len(missing)} cards are missing")
        self.table = Table(self.rules, order)
        return []


def read_lines(stream):
    """Yield (line number, words) for all lines that count."""
    for number, line in enumerate(stream, 1):
        words = line.split()
        if words and not words[0].startswith("#"):
            yield number, words


def read_block(lines):
    """Take the lines up to "end"; also tell whether there was one."""
    block = []
    for number, words in lines:
        if words == ["end"]:
            return block, True
        block.append((number, words))
    return block, False


def main():
    player = Player()
    lines = read_lines(sys.stdin)
    for number, words in lines:
        output = []
        try:
            if words[0] == "game":
                player.game(words[1:], *read_block(lines))
            else:
                output = player.run(words)
        except CommandError as error:
            output = [f"line {error.line or number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
