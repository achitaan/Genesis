"""Play and solve card games for one player (commands on stdin)."""

import re
import sys
from typing import NamedTuple, Optional

RANKS = "A23456789TJQK"
SUITS = "SHCD"                  # black and red in turn
CELL_NAMES = "abcd"
CELL_NAMES_SET = frozenset(CELL_NAMES)
MAX_POSITIONS = 1000            # solve gives up above this number


class CommandError(Exception):
    """A command that fails; the text is the message to print.

    line is the number of the line at fault, if it is not the command's own.
    """

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def parse_number(field, low, high):
    """The number, or None if the field is none or out of range."""
    if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    return None


# ---------------------------------------------------------------- cards
# A card is a whole number: 13 * suit + rank, both counted from 0.

def rank_of(card):
    return card % 13


def suit_of(card):
    return card // 13


def show_card(card):
    return RANKS[rank_of(card)] + SUITS[suit_of(card)]


def show_cards(cards):
    """The cards, with - for an empty place or if there are no places."""
    return " ".join("-" if c is None else show_card(c) for c in cards) or "-"


# ---------------------------------------------------------------- rules

# rule: (value if missing, allowed values as (low, high) or as words)
RULES = {
    "suits": (4, (1, 4)),
    "ranks": (13, (1, 13)),
    "columns": (7, (1, 10)),
    "deal": (28, (0, 52)),
    "cells": (0, (0, 4)),
    "draw": (1, (1, 5)),
    "redeals": (0, (0, 9)),
    "build": ("colour", ["colour", "suit", "any"]),
    "empty": ("any", ["any", "highest", "none"]),
    "group": ("any", ["any", "cells", "one"]),
}


class Rules:
    """The rules of a game; every rule is an attribute."""

    def __init__(self, given):
        for word, (default, _) in RULES.items():
            setattr(self, word, given.get(word, default))

    def deck(self):
        return [13 * suit + rank for suit in range(self.suits)
                for rank in range(self.ranks)]

    def fits(self, card, on):
        """Whether the card goes on the other one in a column."""
        if rank_of(card) != rank_of(on) - 1:
            return False
        if self.build == "colour":
            return (suit_of(card) - suit_of(on)) % 2 == 1
        return self.build == "any" or suit_of(card) == suit_of(on)

    def may_fill_empty(self, card):
        """Whether the card may go to an empty column."""
        return (self.empty == "any"
                or self.empty == "highest" and rank_of(card) == self.ranks - 1)

    def group_limit(self, position):
        """How many cards can move together, None if there is no limit."""
        if self.group == "one":
            return 1
        if self.group == "cells":
            return position.cells.count(None) + 1
        return None


def parse_rules(block):
    """Rules from the (line number, fields) of the lines in a block."""
    given = {}
    for number, (word, *fields) in block:
        if word not in RULES:
            raise CommandError(f"unknown rule {word}", number)
        if len(fields) != 1:
            raise CommandError("wrong number of fields", number)
        if word in given:
            raise CommandError(f"rule {word} is there twice", number)
        field = fields[0]
        allowed = RULES[word][1]
        if isinstance(allowed, tuple):
            value = parse_number(field, *allowed)
        else:
            value = field if field in allowed else None
        if value is None:
            raise CommandError(f"bad field {field}", number)
        given[word] = value
    rules = Rules(given)
    size = rules.suits * rules.ranks
    if rules.deal > size:
        raise CommandError(f"cannot deal {rules.deal} of {size} cards")
    return rules


# ---------------------------------------------------------------- positions

class Move(NamedTuple):
    """source is a column number, a cell letter, w, or draw (no target)."""
    source: object
    target: object = None       # a column number, cell or home
    count: int = 1

    def __str__(self):
        if self.source == "draw":
            return "draw"
        count = f" {self.count}" if self.count > 1 else ""
        return f"{self.source} {self.target}{count}"


DRAW = Move("draw")


class Position(NamedTuple):
    columns: tuple              # tuples of cards, the free one last
    cells: tuple                # cards or None
    stock: tuple                # the card to be drawn next is the last one
    waste: tuple                # the free card is the last one
    home: tuple                 # the number of cards for every suit
    redeals: int

    def cards_at(self, source):
        """The cards at a column, cell or the waste, the free one last."""
        if source == "w":
            return self.waste
        if isinstance(source, int):
            return self.columns[source - 1]
        card = self.cells[CELL_NAMES.index(source)]
        return () if card is None else (card,)

    def goes_home(self, card):
        return self.home[suit_of(card)] == rank_of(card)


def deal(rules, order):
    dealt = order[:rules.deal]
    return Position(
        columns=tuple(tuple(dealt[i::rules.columns])
                      for i in range(rules.columns)),
        cells=(None,) * rules.cells,
        stock=tuple(order[rules.deal:][::-1]),
        waste=(),
        home=(0,) * rules.suits,
        redeals=rules.redeals)


def is_solved(rules, position):
    return all(count == rules.ranks for count in position.home)


def can_draw(position):
    return bool(position.stock or position.waste and position.redeals)


def replaced(items, index, item):
    return items[:index] + (item,) + items[index + 1:]


def after_draw(rules, position):
    stock, waste = position.stock, position.waste
    if not stock:
        return position._replace(stock=waste[::-1], waste=(),
                                 redeals=position.redeals - 1)
    count = min(rules.draw, len(stock))
    return position._replace(stock=stock[:-count],
                             waste=waste + stock[-count:][::-1])


def after_move(rules, position, move):
    """The position after a move that is possible."""
    if move == DRAW:
        return after_draw(rules, position)
    source, target, count = move
    columns, cells, stock, waste, home, redeals = position
    there = position.cards_at(source)
    cards, rest = there[-count:], there[:-count]
    if source == "w":
        waste = rest
    elif isinstance(source, int):
        columns = replaced(columns, source - 1, rest)
    else:
        cells = replaced(cells, CELL_NAMES.index(source), None)
    if target == "home":
        suit = suit_of(cards[0])
        home = replaced(home, suit, home[suit] + 1)
    elif target == "cell":
        cells = replaced(cells, cells.index(None), cards[0])
    else:
        columns = replaced(columns, target - 1, columns[target - 1] + cards)
    return Position(columns, cells, stock, waste, home, redeals)


def longest_group(rules, position, cards):
    """How many of the last cards can move together."""
    limit = rules.group_limit(position) or len(cards)
    count = min(1, len(cards))
    while (count < min(limit, len(cards))
           and rules.fits(cards[-count], cards[-count - 1])):
        count += 1
    return count


def sources(position):
    """All places to move from, in the order of moves."""
    return [*range(1, len(position.columns) + 1),
            *CELL_NAMES[:len(position.cells)], "w"]


def possible_moves(rules, position):
    """All possible moves in their order."""
    for source in sources(position):
        cards = position.cards_at(source)
        if not cards:
            continue
        if position.goes_home(cards[-1]):
            yield Move(source, "home")
        longest = longest_group(rules, position, cards)
        for target, column in enumerate(position.columns, 1):
            if target == source:
                continue
            for count in range(1, longest + 1):
                first = cards[-count]
                if (rules.fits(first, column[-1]) if column
                        else rules.may_fill_empty(first)):
                    yield Move(source, target, count)
        if source not in CELL_NAMES_SET and None in position.cells:
            yield Move(source, "cell")
    if can_draw(position):
        yield DRAW


# ---------------------------------------------------------------- solver

def solve(rules, start):
    """The text that the command solve prints."""
    if is_solved(rules, start):
        return "already solved"
    parents = {start: None}     # position -> (position before, move)
    level = [start]
    done = 0                    # number of moves that lead to this level
    while level:
        if len(parents) > MAX_POSITIONS:
            return f"gave up at {done} moves"
        # The level is in the order of the first ways to its positions, so
        # the first way found to a new position is the one that counts.
        following = []
        for position in level:
            for move in possible_moves(rules, position):
                after = after_move(rules, position, move)
                if after in parents:
                    continue
                parents[after] = position, move
                if is_solved(rules, after):
                    way = way_to(parents, after)
                    return (f"{len(way)} moves: "
                            + ", ".join(map(str, way)))
                following.append(after)
        level = following
        done += 1
    return "cannot be solved"


def way_to(parents, position):
    way = []
    while parents[position]:
        position, move = parents[position]
        way.append(move)
    return way[::-1]


# ---------------------------------------------------------------- fields

def source_field(field):
    return (field if field in ("w", *CELL_NAMES)
            else parse_number(field, 1, 10))


def target_field(field):
    return field if field in ("cell", "home") else parse_number(field, 1, 10)


def number_field(low, high):
    return lambda field: parse_number(field, low, high)


class Command(NamedTuple):
    parsers: list               # one for each field
    optional: int = 0           # so many fields at the end may be missing
    needs_cards: bool = True


COMMANDS = {
    "shuffle": Command([number_field(0, 999999)], needs_cards=False),
    "cards": Command([str] * 99, optional=98, needs_cards=False),
    "show": Command([]),
    "move": Command([source_field, target_field, number_field(1, 52)],
                    optional=1),
    "draw": Command([]),
    "undo": Command([number_field(1, 999)]),
    "moves": Command([]),
    "auto": Command([]),
    "solve": Command([]),
    "history": Command([]),
}


def parse_fields(word, fields):
    if word not in COMMANDS:
        raise CommandError(f"unknown command {word}")
    command = COMMANDS[word]
    most = len(command.parsers)
    if not most - command.optional <= len(fields) <= most:
        raise CommandError("wrong number of fields")
    values = []
    for parse, field in zip(command.parsers, fields):
        value = parse(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    return values


# ---------------------------------------------------------------- the game

def list_moves(title, moves):
    return f"{title}: " + (", ".join(map(str, moves)) or "none")


class Game:
    """The rules and the table; every do_ method returns its output lines."""

    def __init__(self):
        self.rules: Optional[Rules] = None
        self.position: Optional[Position] = None
        self.done = []          # (position before, move)

    def start(self, rules):
        self.rules = rules
        self.position = None
        self.done = []

    def execute(self, fields):
        word, *rest = fields
        values = parse_fields(word, rest)
        if self.rules is None:
            raise CommandError("no game")
        if COMMANDS[word].needs_cards and self.position is None:
            raise CommandError("no cards")
        if word == "move":
            self.check_places(rest)
        return getattr(self, "do_" + word)(*values)

    def lay_out(self, order):
        self.position = deal(self.rules, order)
        self.done = []

    def perform(self, move):
        self.done.append((self.position, move))
        self.position = after_move(self.rules, self.position, move)

    def solved_line(self):
        if is_solved(self.rules, self.position):
            return [f"solved in {len(self.done)} moves"]
        return []

    # ---- cards on the table

    def do_shuffle(self, seed):
        order = self.rules.deck()
        x = seed
        for i in range(len(order), 1, -1):
            x = (x * 1103515245 + 12345) % 2147483648
            j = x // 65536 % i
            order[i - 1], order[j] = order[j], order[i - 1]
        self.lay_out(order)
        return []

    def do_cards(self, *fields):
        missing = {show_card(card): card for card in self.rules.deck()}
        names = set(missing)
        order = []
        for field in fields:
            if field not in names:
                raise CommandError(f"no card {field} in this game")
            if field not in missing:
                raise CommandError(f"{field} is there twice")
            order.append(missing.pop(field))
        if missing:
            raise CommandError(f"{len(missing)} cards are missing")
        self.lay_out(order)
        return []

    def do_show(self):
        position = self.position
        home = " ".join(SUITS[suit] + (RANKS[count - 1] if count else "-")
                        for suit, count in enumerate(position.home))
        lines = [f"home {home}"]
        if position.cells:
            lines.append(f"cells {show_cards(position.cells)}")
        lines.append(f"stock {len(position.stock)}, "
                     f"waste {show_cards(position.waste)}, "
                     f"redeals {position.redeals}")
        lines += [f"{number}: {show_cards(column)}"
                  for number, column in enumerate(position.columns, 1)]
        return lines

    # ---- moves

    def check_places(self, fields):
        """Check that the game has the column or cell of FROM and of TO."""
        places = sources(self.position) + ["cell", "home"]
        for parse, field in zip((source_field, target_field), fields):
            if parse(field) not in places:
                raise CommandError(f"there is no {field}")

    def do_move(self, source, target, count=1):
        self.check_move(source, target, count)
        self.perform(Move(source, target, count))
        return self.solved_line()

    def check_move(self, source, target, count):
        """Raise the first error of a move between places that exist."""
        position = self.position
        cards = position.cards_at(source)
        if not cards:
            raise CommandError(f"nothing at {source}")
        if len(cards) < count:
            raise CommandError(f"only {len(cards)} cards at {source}")
        if source == target:
            raise CommandError("same place")
        if target == "cell" and source in CELL_NAMES_SET:
            raise CommandError("already in a cell")
        if count > 1 and target in ("home", "cell"):
            raise CommandError("only one card can go there")
        self.check_group(cards[-count:])
        self.check_target(cards[-count], target)

    def check_group(self, group):
        for upper, lower in zip(group, group[1:]):
            if not self.rules.fits(lower, upper):
                raise CommandError(f"{show_card(upper)} and "
                                   f"{show_card(lower)} are not in sequence")
        limit = self.rules.group_limit(self.position)
        if limit is not None and len(group) > limit:
            raise CommandError(f"only {limit} cards can move together")

    def check_target(self, card, target):
        name = show_card(card)
        if target == "home":
            if not self.position.goes_home(card):
                raise CommandError(f"{name} cannot go home")
        elif target == "cell":
            if None not in self.position.cells:
                raise CommandError("no free cell")
        elif self.position.columns[target - 1]:
            last = self.position.columns[target - 1][-1]
            if not self.rules.fits(card, last):
                raise CommandError(f"{name} does not go on {show_card(last)}")
        elif not self.rules.may_fill_empty(card):
            raise CommandError(f"{name} cannot go to an empty column")

    def do_draw(self):
        if not self.position.stock and not self.position.waste:
            raise CommandError("no cards to draw")
        if not can_draw(self.position):
            raise CommandError("no redeals left")
        self.perform(DRAW)
        return []

    def do_undo(self, count):
        if count > len(self.done):
            raise CommandError(f"only {len(self.done)} moves to take back")
        self.position = self.done[-count][0]
        del self.done[-count:]
        return []

    def do_auto(self):
        made = []
        while True:
            move = next((m for m in possible_moves(self.rules, self.position)
                         if m.target == "home"), None)
            if move is None:
                break
            self.perform(move)
            made.append(move)
        return ([list_moves("auto", made)]
                + (self.solved_line() if made else []))

    # ---- questions

    def do_moves(self):
        return [list_moves("moves",
                           possible_moves(self.rules, self.position))]

    def do_solve(self):
        return [solve(self.rules, self.position)]

    def do_history(self):
        return [list_moves("history", [move for _, move in self.done])]


# ---------------------------------------------------------------- input

def read_block(lines, first_fields):
    """Take the lines of a block from the iterator and return its rules."""
    block = []
    ended = False
    for number, fields in lines:
        if fields == ["end"]:
            ended = True
            break
        block.append((number, fields))
    if len(first_fields) > 1:
        raise CommandError("wrong number of fields")
    if not ended:
        raise CommandError("missing end")
    return parse_rules(block)


def main():
    text = sys.stdin.read().split("\n")
    lines = iter([(number, line.split()) for number, line in enumerate(text, 1)
                  if line.strip() and not line.lstrip().startswith("#")])
    game = Game()
    for number, fields in lines:
        try:
            if fields[0] == "game":
                game.start(read_block(lines, fields))
                output = []
            else:
                output = game.execute(fields)
        except CommandError as error:
            output = [f"line {error.line or number}: {error}"]
        for line in output:
            print(line)


if __name__ == "__main__":
    main()
