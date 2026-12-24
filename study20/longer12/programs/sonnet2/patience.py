#!/usr/bin/env python3
"""patience: play and solve card games for one player.

A card is the number suit * 13 + rank index. A Position is immutable, so it
can be kept for undo and used as a key when solving.
"""
import re
import sys
from collections import namedtuple

SUITS = "SHCD"
RANKS = "A23456789TJQK"
CELL_NAMES = "abcd"
SOLVE_LIMIT = 1000
DRAW = "draw"

Position = namedtuple("Position", "columns cells stock waste home redeals")

# rule -> (default, allowed words or (low, high))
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


class CommandError(Exception):
    """A command failed; the message is printed with the line number."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


def card_name(card):
    return RANKS[card % 13] + SUITS[card // 13]


def parse_number(field, low, high):
    if re.fullmatch(r"[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    return None


# A place is ("col", i), ("cell", i), ("waste", 0), ("home", 0) or, as a
# target only, ("cell", None) for the first empty cell.

def place_text(place):
    kind, index = place
    if kind == "col":
        return str(index + 1)
    if kind == "waste":
        return "w"
    if kind == "home":
        return "home"
    return "cell" if index is None else CELL_NAMES[index]


def move_text(move):
    if move == DRAW:
        return DRAW
    source, target, count = move
    text = "%s %s" % (place_text(source), place_text(target))
    return "%s %d" % (text, count) if count > 1 else text


class Game:
    """The rules of a game and what can be done with a Position."""

    def __init__(self, rules):
        self.__dict__.update(rules)
        self.deck = [s * 13 + r for s in range(self.suits)
                     for r in range(self.ranks)]

    # ----- setting up

    def shuffled(self, seed):
        order = list(self.deck)
        x = seed
        for i in range(len(order), 1, -1):
            x = (x * 1103515245 + 12345) % 2147483648
            j = x // 65536 % i
            order[i - 1], order[j] = order[j], order[i - 1]
        return order

    def dealt(self, order):
        n = self.columns
        table = order[:self.deal]
        return Position(
            columns=tuple(tuple(table[i::n]) for i in range(n)),
            cells=(None,) * self.cells,
            stock=tuple(order[self.deal:]),
            waste=(),
            home=(0,) * self.suits,
            redeals=self.redeals)

    # ----- looking

    def solved(self, position):
        return sum(position.home) == len(self.deck)

    def exists(self, place):
        kind, index = place
        if kind == "col":
            return index < self.columns
        if kind == "cell" and index is not None:
            return index < self.cells
        return True

    @staticmethod
    def cards_at(position, place):
        kind, index = place
        if kind == "col":
            return position.columns[index]
        if kind == "waste":
            return position.waste
        card = position.cells[index]
        return () if card is None else (card,)

    def fits(self, card, below):
        """Whether card may lie on the card below."""
        if card % 13 != below % 13 - 1:
            return False
        if self.build == "suit":
            return card // 13 == below // 13
        if self.build == "colour":
            return (card // 13) % 2 != (below // 13) % 2
        return True

    def move_error(self, position, source, target, count):
        """Why the move is impossible, or None. Both places exist."""
        cards = self.cards_at(position, source)
        if not cards:
            return "nothing at " + place_text(source)
        if count > len(cards):
            return "only %d cards at %s" % (len(cards), place_text(source))
        if source == target and source[0] == "col":
            return "same place"
        if source[0] == "cell" and target == ("cell", None):
            return "already in a cell"
        if count > 1 and target[0] in ("home", "cell"):
            return "only one card can go there"
        moved = cards[-count:]
        for below, card in zip(moved, moved[1:]):
            if not self.fits(card, below):
                return "%s and %s are not in sequence" % (card_name(below),
                                                          card_name(card))
        limit = None
        if self.group == "one":
            limit = 1
        elif self.group == "cells":
            limit = position.cells.count(None) + 1
        if limit is not None and count > limit:
            return "only %d cards can move together" % limit
        return self.target_error(position, target, moved[0])

    def target_error(self, position, target, card):
        kind, index = target
        if kind == "home":
            if position.home[card // 13] != card % 13:
                return card_name(card) + " cannot go home"
        elif kind == "cell":
            if None not in position.cells:
                return "no free cell"
        elif position.columns[index]:
            last = position.columns[index][-1]
            if not self.fits(card, last):
                return "%s does not go on %s" % (card_name(card),
                                                 card_name(last))
        elif (self.empty == "none"
              or (self.empty == "highest" and card % 13 != self.ranks - 1)):
            return card_name(card) + " cannot go to an empty column"
        return None

    def draw_error(self, position):
        if position.stock:
            return None
        if not position.waste:
            return "no cards to draw"
        return None if position.redeals else "no redeals left"

    # ----- doing

    def apply_move(self, position, source, target, count):
        """The position after a move that has no error."""
        moved = self.cards_at(position, source)[-count:]
        columns = list(position.columns)
        cells = list(position.cells)
        home = list(position.home)
        waste = position.waste
        kind, index = source
        if kind == "col":
            columns[index] = columns[index][:-count]
        elif kind == "waste":
            waste = waste[:-count]
        else:
            cells[index] = None
        kind, index = target
        if kind == "col":
            columns[index] += moved
        elif kind == "home":
            home[moved[0] // 13] += 1
        else:
            cells[cells.index(None)] = moved[0]
        return position._replace(columns=tuple(columns), cells=tuple(cells),
                                 waste=waste, home=tuple(home))

    def apply_draw(self, position):
        if position.stock:
            n = self.draw
            return position._replace(stock=position.stock[n:],
                                     waste=position.waste + position.stock[:n])
        return position._replace(stock=position.waste, waste=(),
                                 redeals=position.redeals - 1)

    def apply(self, position, move):
        if move == DRAW:
            return self.apply_draw(position)
        return self.apply_move(position, *move)

    # ----- listing

    def sources(self):
        return ([("col", i) for i in range(self.columns)]
                + [("cell", i) for i in range(self.cells)]
                + [("waste", 0)])

    def moves(self, position):
        """All possible moves, in their order."""
        targets = [("home", 0)] + [("col", i) for i in range(self.columns)]
        targets.append(("cell", None))
        moves = []
        for source in self.sources():
            cards = self.cards_at(position, source)
            if not cards:
                continue
            run = 1
            while run < len(cards) and self.fits(cards[-run], cards[-run - 1]):
                run += 1
            for target in targets:
                for count in range(1, run + 1):
                    if not self.move_error(position, source, target, count):
                        moves.append((source, target, count))
        if not self.draw_error(position):
            moves.append(DRAW)
        return moves

    def first_home_move(self, position):
        for source in self.sources():
            move = (source, ("home", 0), 1)
            if not self.move_error(position, *move):
                return move
        return None

    def solve(self, position):
        """Breadth first search; moves are tried in their order."""
        if self.solved(position):
            return "already solved"
        parents = {position: None}
        level = [position]
        depth = 0
        while True:
            if len(parents) > SOLVE_LIMIT:
                return "gave up at %d moves" % depth
            following = []
            for current in level:
                for move in self.moves(current):
                    child = self.apply(current, move)
                    if child in parents:
                        continue
                    parents[child] = (current, move)
                    if self.solved(child):
                        way = []
                        while parents[child]:
                            child, step = parents[child]
                            way.append(move_text(step))
                        return "%d moves: %s" % (len(way),
                                                 ", ".join(way[::-1]))
                    following.append(child)
            if not following:
                return "cannot be solved"
            level = following
            depth += 1


# ------------------------------------------------------------------ rules

def parse_block(number, header, lines, ended):
    """A Game from the block that begins at line number.

    lines holds (line number, words) pairs.
    """
    if len(header) > 1:
        raise CommandError("wrong number of fields", number)
    if not ended:
        raise CommandError("missing end", number)
    rules = {}
    for at, words in lines:
        rule = words[0]
        if rule not in RULES:
            raise CommandError("unknown rule " + rule, at)
        if len(words) != 2:
            raise CommandError("wrong number of fields", at)
        if rule in rules:
            raise CommandError("rule %s is there twice" % rule, at)
        allowed = RULES[rule][1]
        if isinstance(allowed, list):
            value = words[1] if words[1] in allowed else None
        else:
            value = parse_number(words[1], *allowed)
        if value is None:
            raise CommandError("bad field " + words[1], at)
        rules[rule] = value
    for rule, (default, _) in RULES.items():
        rules.setdefault(rule, default)
    game = Game(rules)
    if game.deal > len(game.deck):
        raise CommandError("cannot deal %d of %d cards"
                           % (game.deal, len(game.deck)), number)
    return game


# --------------------------------------------------------------- commands

def parse_place(field, target):
    index = parse_number(field, 1, 10)
    if index is not None:
        return ("col", index - 1)
    if target:
        return {"cell": ("cell", None), "home": ("home", 0)}.get(field)
    if field == "w":
        return ("waste", 0)
    if len(field) == 1 and field in CELL_NAMES:
        return ("cell", CELL_NAMES.index(field))
    return None


# command -> (least, most) number of fields
FIELD_COUNTS = {
    "shuffle": (1, 1), "cards": (1, 99), "show": (0, 0), "move": (2, 3),
    "draw": (0, 0), "undo": (1, 1), "moves": (0, 0), "auto": (0, 0),
    "solve": (0, 0), "history": (0, 0),
}


def parse_command(words):
    command, fields = words[0], words[1:]
    if command not in FIELD_COUNTS:
        raise CommandError("unknown command " + command)
    low, high = FIELD_COUNTS[command]
    if not low <= len(fields) <= high:
        raise CommandError("wrong number of fields")
    if command == "cards":
        return command, fields
    parsers = {
        "shuffle": [lambda f: parse_number(f, 0, 999999)],
        "undo": [lambda f: parse_number(f, 1, 999)],
        "move": [lambda f: parse_place(f, False),
                 lambda f: parse_place(f, True),
                 lambda f: parse_number(f, 1, 52)],
    }.get(command, [])
    values = []
    for field, parser in zip(fields, parsers):
        value = parser(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return command, values


class Table:
    """The current game, the cards on the table and the moves done."""

    def __init__(self):
        self.game = None
        self.position = None
        self.history = []           # (position before, move)

    def new_game(self, game):
        self.game = game
        self.position = None
        self.history = []

    def run(self, words):
        command, args = parse_command(words)
        if self.game is None:
            raise CommandError("no game")
        if command not in ("shuffle", "cards") and self.position is None:
            raise CommandError("no cards")
        if command == "move":
            return self.do_move(words[1:3], *args)
        return getattr(self, "do_" + command)(*args)

    def lay_out(self, order):
        self.position = self.game.dealt(order)
        self.history = []
        return []

    def do_shuffle(self, seed):
        return self.lay_out(self.game.shuffled(seed))

    def do_cards(self, *fields):
        names = {card_name(c): c for c in self.game.deck}
        order = []
        seen = set()
        for field in fields:
            if field not in names:
                raise CommandError("no card %s in this game" % field)
            if field in seen:
                raise CommandError(field + " is there twice")
            seen.add(field)
            order.append(names[field])
        if len(order) < len(names):
            raise CommandError("%d cards are missing"
                               % (len(names) - len(order)))
        return self.lay_out(order)

    def perform(self, move):
        self.history.append((self.position, move))
        self.position = self.game.apply(self.position, move)

    def solved_lines(self):
        if self.game.solved(self.position):
            return ["solved in %d moves" % len(self.history)]
        return []

    def do_move(self, typed, source, target, count=1):
        for field, place in zip(typed, (source, target)):
            if not self.game.exists(place):
                raise CommandError("there is no " + field)
        error = self.game.move_error(self.position, source, target, count)
        if error:
            raise CommandError(error)
        self.perform((source, target, count))
        return self.solved_lines()

    def do_draw(self):
        error = self.game.draw_error(self.position)
        if error:
            raise CommandError(error)
        self.perform(DRAW)
        return []

    def do_undo(self, count):
        if count > len(self.history):
            raise CommandError("only %d moves to take back"
                               % len(self.history))
        self.position = self.history[-count][0]
        del self.history[-count:]
        return []

    def do_auto(self):
        done = []
        while True:
            move = self.game.first_home_move(self.position)
            if move is None:
                break
            self.perform(move)
            done.append(move_text(move))
        lines = ["auto: " + (", ".join(done) or "none")]
        return lines + (self.solved_lines() if done else [])

    def do_show(self):
        position = self.position
        lines = ["home " + " ".join(
            SUITS[s] + (RANKS[n - 1] if n else "-")
            for s, n in enumerate(position.home))]
        if self.game.cells:
            lines.append("cells " + " ".join(
                "-" if c is None else card_name(c) for c in position.cells))
        lines.append("stock %d, waste %s, redeals %d" % (
            len(position.stock),
            " ".join(map(card_name, position.waste)) or "-",
            position.redeals))
        for i, column in enumerate(position.columns, 1):
            lines.append("%d: %s" % (
                i, " ".join(map(card_name, column)) or "-"))
        return lines

    def do_moves(self):
        moves = self.game.moves(self.position)
        return ["moves: " + (", ".join(map(move_text, moves)) or "none")]

    def do_history(self):
        done = ", ".join(move_text(move) for _, move in self.history)
        return ["history: " + (done or "none")]

    def do_solve(self):
        return [self.game.solve(self.position)]


def read_lines(text):
    """(line number, words) of all lines that are not ignored."""
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip()
        if line and not line.startswith("#"):
            yield number, line.split()


def main():
    table = Table()
    lines = read_lines(sys.stdin.read())
    for number, words in lines:
        try:
            if words[0] == "game":
                block = []
                ended = False
                for at, inner in lines:
                    if inner == ["end"]:
                        ended = True
                        break
                    block.append((at, inner))
                table.new_game(parse_block(number, words, block, ended))
            else:
                for text in table.run(words):
                    print(text)
        except CommandError as error:
            print("line %d: %s" % (error.line or number, error))


if __name__ == "__main__":
    main()
