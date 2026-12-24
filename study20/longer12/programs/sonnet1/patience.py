#!/usr/bin/env python3
"""Play and solve card games for one player.

A card is an int suit * 13 + rank.  A position is an immutable State, so that
the history and the search can share positions freely.
"""
import re
import sys
from collections import namedtuple

SUITS = "SHCD"
RANKS = "A23456789TJQK"
CELL_NAMES = "abcd"
SOLVE_LIMIT = 1000

State = namedtuple("State", "columns cells stock waste home redeals")


class Failure(Exception):
    """An error message to print for the current line."""


def card_name(card):
    return RANKS[card % 13] + SUITS[card // 13]


class Rules:
    DEFAULTS = {"suits": 4, "ranks": 13, "columns": 7, "deal": 28,
                "cells": 0, "draw": 1, "redeals": 0, "build": "colour",
                "empty": "any", "group": "any"}
    ALLOWED = {"suits": (1, 4), "ranks": (1, 13), "columns": (1, 10),
               "deal": (0, 52), "cells": (0, 4), "draw": (1, 5),
               "redeals": (0, 9), "build": ["colour", "suit", "any"],
               "empty": ["any", "highest", "none"],
               "group": ["any", "cells", "one"]}

    def __init__(self, values):
        self.__dict__.update(self.DEFAULTS)
        self.__dict__.update(values)

    def deck(self):
        return [s * 13 + r for s in range(self.suits)
                for r in range(self.ranks)]

    def fits(self, card, on):
        """Whether card fits on the card on."""
        if card % 13 != on % 13 - 1:
            return False
        if self.build == "colour":
            return (card // 13) % 2 != (on // 13) % 2
        return self.build == "any" or card // 13 == on // 13

    def deal_out(self, order):
        columns = [[] for _ in range(self.columns)]
        for i, card in enumerate(order[:self.deal]):
            columns[i % self.columns].append(card)
        return State(tuple(map(tuple, columns)), (None,) * self.cells,
                     tuple(order[self.deal:]), (), (0,) * self.suits,
                     self.redeals)

    def solved(self, state):
        return sum(state.home) == self.suits * self.ranks

    # ---- moves.  A place is ("col", i), ("cell", i), ("w",), ("home",)
    # or ("free",), the last one meaning "the first empty cell".

    def cards_at(self, state, place):
        if place[0] == "col":
            return state.columns[place[1]]
        if place[0] == "cell":
            card = state.cells[place[1]]
            return () if card is None else (card,)
        return state.waste

    def check(self, state, source, target, count, typed):
        """The reason why the move is not possible, or None."""
        cards = self.cards_at(state, source)
        if not cards:
            return "nothing at " + typed
        if count > len(cards):
            return "only %d cards at %s" % (len(cards), typed)
        if source[0] == "col" and source == target:
            return "same place"
        if source[0] == "cell" and target[0] == "free":
            return "already in a cell"
        if count > 1 and target[0] in ("home", "free"):
            return "only one card can go there"
        moved = cards[-count:]
        for below, card in zip(moved, moved[1:]):
            if not self.fits(card, below):
                return "%s and %s are not in sequence" % (card_name(below),
                                                          card_name(card))
        if self.group != "any":
            limit = 1 if self.group == "one" else state.cells.count(None) + 1
            if count > limit:
                return "only %d cards can move together" % limit
        first = moved[0]
        if target[0] == "home":
            if state.home[first // 13] != first % 13:
                return card_name(first) + " cannot go home"
        elif target[0] == "free":
            if None not in state.cells:
                return "no free cell"
        elif state.columns[target[1]]:
            last = state.columns[target[1]][-1]
            if not self.fits(first, last):
                return "%s does not go on %s" % (card_name(first),
                                                 card_name(last))
        elif (self.empty == "none" or self.empty == "highest"
              and first % 13 != self.ranks - 1):
            return card_name(first) + " cannot go to an empty column"
        return None

    def apply(self, state, source, target, count):
        """The position after a move that has passed check."""
        columns, cells = list(state.columns), list(state.cells)
        waste, home = state.waste, list(state.home)
        moved = self.cards_at(state, source)[-count:]
        if source[0] == "col":
            columns[source[1]] = columns[source[1]][:-count]
        elif source[0] == "cell":
            cells[source[1]] = None
        else:
            waste = waste[:-count]
        if target[0] == "col":
            columns[target[1]] += moved
        elif target[0] == "free":
            cells[cells.index(None)] = moved[0]
        else:
            home[moved[0] // 13] += 1
        return State(tuple(columns), tuple(cells), state.stock, waste,
                     tuple(home), state.redeals)

    def draw_cards(self, state):
        if not state.stock:
            if not state.waste:
                raise Failure("no cards to draw")
            if not state.redeals:
                raise Failure("no redeals left")
            return state._replace(stock=state.waste, waste=(),
                                  redeals=state.redeals - 1)
        return state._replace(stock=state.stock[self.draw:],
                              waste=state.waste + state.stock[:self.draw])

    def moves(self, state):
        """Yield (text, new position) for all possible moves, in order."""
        sources = ([("col", i) for i in range(self.columns)]
                   + [("cell", i) for i in range(self.cells)] + [("w",)])
        targets = ([("home",)] + [("col", i) for i in range(self.columns)]
                   + [("free",)])
        for source in sources:
            cards = self.cards_at(state, source)
            if not cards:
                continue
            run = 1
            while run < len(cards) and self.fits(cards[-run], cards[-run - 1]):
                run += 1
            for target in targets:
                for count in range(1, run + 1):
                    if not self.check(state, source, target, count, ""):
                        yield (move_text(source, target, count),
                               self.apply(state, source, target, count))
        if state.stock or state.waste and state.redeals:
            yield "draw", self.draw_cards(state)

    def solve(self, start):
        if self.solved(start):
            return "already solved"
        parents = {start: None}
        level, depth = [start], 0
        while level:
            depth += 1
            following = []
            for state in level:
                for text, new in self.moves(state):
                    if new in parents:
                        continue
                    parents[new] = state, text
                    following.append(new)
                    if self.solved(new):
                        path = []
                        while parents[new]:
                            new, step = parents[new]
                            path.append(step)
                        return "%d moves: %s" % (depth, ", ".join(path[::-1]))
            if len(parents) > SOLVE_LIMIT:
                return "gave up at %d moves" % depth
            level = following
        return "cannot be solved"


def place_text(place):
    if place[0] == "col":
        return str(place[1] + 1)
    if place[0] == "cell":
        return CELL_NAMES[place[1]]
    return {"w": "w", "home": "home", "free": "cell"}[place[0]]


def move_text(source, target, count):
    text = place_text(source) + " " + place_text(target)
    return text + (" %d" % count if count > 1 else "")


class Table:
    """The cards on the table and the moves that led there."""

    def __init__(self, rules, state):
        self.rules, self.state = rules, state
        self.history = []  # (move text, position before it)

    def perform(self, text, new):
        self.history.append((text, self.state))
        self.state = new

    def finished(self, was_solved):
        if not was_solved and self.rules.solved(self.state):
            return ["solved in %d moves" % len(self.history)]
        return []

    def place(self, field, typed):
        if field.isdigit():
            index = int(field) - 1
            if index >= self.rules.columns:
                raise Failure("there is no " + typed)
            return ("col", index)
        if field in CELL_NAMES:
            index = CELL_NAMES.index(field)
            if index >= self.rules.cells:
                raise Failure("there is no " + typed)
            return ("cell", index)
        return ({"w": "w", "home": "home", "cell": "free"}[field],)

    def move(self, source_field, target_field, count="1"):
        source = self.place(source_field, source_field)
        target = self.place(target_field, target_field)
        count = int(count)
        typed = (str(int(source_field)) if source_field.isdigit()
                 else source_field)
        reason = self.rules.check(self.state, source, target, count, typed)
        if reason:
            raise Failure(reason)
        was_solved = self.rules.solved(self.state)
        self.perform(move_text(source, target, count),
                     self.rules.apply(self.state, source, target, count))
        return self.finished(was_solved)

    def draw(self):
        self.perform("draw", self.rules.draw_cards(self.state))
        return []

    def undo(self, count):
        count = int(count)
        if count > len(self.history):
            raise Failure("only %d moves to take back" % len(self.history))
        self.state = self.history[-count][1]
        del self.history[-count:]
        return []

    def show(self):
        state = self.state
        lines = ["home " + " ".join(
            SUITS[s] + (RANKS[n - 1] if n else "-")
            for s, n in enumerate(state.home))]
        if state.cells:
            lines.append("cells " + " ".join(
                "-" if c is None else card_name(c) for c in state.cells))
        waste = " ".join(map(card_name, state.waste)) or "-"
        lines.append("stock %d, waste %s, redeals %d"
                     % (len(state.stock), waste, state.redeals))
        for i, column in enumerate(state.columns, 1):
            lines.append("%d: %s" % (i, " ".join(map(card_name, column))
                                     or "-"))
        return lines

    def moves(self):
        found = [text for text, _ in self.rules.moves(self.state)]
        return ["moves: " + (", ".join(found) or "none")]

    def auto(self):
        was_solved = self.rules.solved(self.state)
        done = []
        while True:
            for text, new in self.rules.moves(self.state):
                if text.endswith(" home"):
                    self.perform(text, new)
                    done.append(text)
                    break
            else:
                break
        return ["auto: " + (", ".join(done) or "none")] + self.finished(
            was_solved)

    def solve(self):
        return [self.rules.solve(self.state)]

    def show_history(self):
        return ["history: "
                + (", ".join(t for t, _ in self.history) or "none")]


# ---------------------------------------------------------------- input

def in_range(word, low, high):
    return bool(re.fullmatch("[0-9]+", word)) and low <= int(word) <= high


def is_source(word):
    return in_range(word, 1, 10) or word in ("a", "b", "c", "d", "w")


def is_target(word):
    return in_range(word, 1, 10) or word in ("cell", "home")


# command: (fewest fields, most fields, field checks)
COMMANDS = {
    "shuffle": (1, 1, [lambda w: in_range(w, 0, 999999)]),
    "cards": (1, 99, []),
    "show": (0, 0, []),
    "move": (2, 3, [is_source, is_target, lambda w: in_range(w, 1, 52)]),
    "draw": (0, 0, []),
    "undo": (1, 1, [lambda w: in_range(w, 1, 999)]),
    "moves": (0, 0, []),
    "auto": (0, 0, []),
    "solve": (0, 0, []),
    "history": (0, 0, []),
}


def shuffled(deck, seed):
    order = list(deck)
    x = seed
    for i in range(len(order), 1, -1):
        x = (x * 1103515245 + 12345) % 2147483648
        j = x // 65536 % i
        order[i - 1], order[j] = order[j], order[i - 1]
    return order


def given_order(deck, fields):
    names = {card_name(c): c for c in deck}
    order = []
    for field in fields:
        if field not in names:
            raise Failure("no card %s in this game" % field)
        if names[field] in order:
            raise Failure(field + " is there twice")
        order.append(names[field])
    if len(order) < len(deck):
        raise Failure("%d cards are missing" % (len(deck) - len(order)))
    return order


def read_rules(start, block, ended):
    """Rules from a block; start is (line number, words) of the game line."""
    number, words = start

    def fail(line, text):
        raise Failure("line %d: %s" % (line, text))

    if len(words) > 1:
        fail(number, "wrong number of fields")
    if not ended:
        fail(number, "missing end")
    values = {}
    for line, parts in block:
        rule = parts[0]
        if rule not in Rules.ALLOWED:
            fail(line, "unknown rule " + rule)
        if len(parts) != 2:
            fail(line, "wrong number of fields")
        if rule in values:
            fail(line, "rule %s is there twice" % rule)
        allowed, word = Rules.ALLOWED[rule], parts[1]
        if isinstance(allowed, list):
            if word not in allowed:
                fail(line, "bad field " + word)
            values[rule] = word
        else:
            if not in_range(word, *allowed):
                fail(line, "bad field " + word)
            values[rule] = int(word)
    rules = Rules(values)
    total = rules.suits * rules.ranks
    if rules.deal > total:
        fail(number, "cannot deal %d of %d cards" % (rules.deal, total))
    return rules


class Session:
    def __init__(self):
        self.rules = None
        self.table = None

    def set_rules(self, start, block, ended):
        self.rules = read_rules(start, block, ended)
        self.table = None

    def run(self, words):
        command, fields = words[0], words[1:]
        if command not in COMMANDS:
            raise Failure("unknown command " + command)
        fewest, most, checks = COMMANDS[command]
        if not fewest <= len(fields) <= most:
            raise Failure("wrong number of fields")
        for check, field in zip(checks, fields):
            if not check(field):
                raise Failure("bad field " + field)
        if self.rules is None:
            raise Failure("no game")
        if command in ("shuffle", "cards"):
            deck = self.rules.deck()
            order = (shuffled(deck, int(fields[0])) if command == "shuffle"
                     else given_order(deck, fields))
            self.table = Table(self.rules, self.rules.deal_out(order))
            return []
        if self.table is None:
            raise Failure("no cards")
        name = "show_history" if command == "history" else command
        return getattr(self.table, name)(*fields)


def main():
    session = Session()
    lines = []
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.rstrip("\r").split()
        if words and not words[0].startswith("#"):
            lines.append((number, words))
    index = 0
    while index < len(lines):
        number, words = lines[index]
        index += 1
        try:
            if words[0] == "game":
                block, ended = [], False
                while index < len(lines) and not ended:
                    if lines[index][1] == ["end"]:
                        ended = True
                    else:
                        block.append(lines[index])
                    index += 1
                try:
                    session.set_rules((number, words), block, ended)
                except Failure as error:
                    print(error)  # already names its line
                continue
            for out in session.run(words):
                print(out)
        except Failure as error:
            print("line %d: %s" % (number, error))


if __name__ == "__main__":
    main()
