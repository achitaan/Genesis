"""Write texts in dots for the fingers, with signs, and read them again.

A cell is kept as it is written in the input, such as "125", and the empty
cell as "0".
"""

import re
import sys
from collections import Counter

LETTER_CELLS = dict(zip(
    "abcdefghijklmnopqrstuvwxyz",
    "1 12 14 145 15 124 1245 125 24 245 13 123 134 1345 135 1234 12345 1235 "
    "234 2345 136 1236 2456 1346 13456 1356".split()))
OTHER_CELLS = dict(zip(",;:.!?'-", "2 23 25 256 235 236 3 36".split()))
DIGIT_CELLS = dict(zip("1234567890", map(LETTER_CELLS.get, "abcdefghij")))
LETTER_OF_CELL = {cell: letter for letter, cell in LETTER_CELLS.items()}

EMPTY = "0"
NUMBER_MARK = ("#", ("3456",))
LETTER_MARK = ("/", ("56",))
CAPITAL_MARK = ("^", ("6",))
CAPITALS_BEGIN = ("^^", ("6", "6"))
CAPITALS_END = ("_", ("6", "3"))

DOT_ROWS = (("1", "4"), ("2", "5"), ("3", "6"))
SHORTEST_SIGN, LONGEST_SIGN = 2, 10


class CommandError(Exception):
    """An error in the input; its text is the message to print."""


# ------------------------------------------------------------------ signs

def kind_allows(kind, start, end, length):
    """May a sign of this kind stand at start:end of a run of this length?"""
    at_start, at_end = start == 0, end == length
    if kind == "word":
        return at_start and at_end
    if kind == "begin":
        return at_start and not at_end
    if kind == "end":
        return at_end and not at_start
    if kind == "middle":
        return not at_start and not at_end
    return True


class Sign:
    def __init__(self, text, kind, cells):
        self.text = text
        self.kind = kind
        self.cells = cells

    @property
    def label(self):
        return "(%s)" % self.text


class SignTable:
    """The signs in their order."""

    def __init__(self):
        self.signs = {}                     # (text, kind): sign
        self.by_text = {}                   # text: its signs in their order

    def __iter__(self):
        return iter(self.signs.values())

    def __contains__(self, key):
        return key in self.signs

    def put(self, text, kind, cells):
        if (text, kind) in self.signs:
            self.signs[text, kind].cells = cells
        else:
            sign = Sign(text, kind, cells)
            self.signs[text, kind] = sign
            self.by_text.setdefault(text, []).append(sign)

    def remove(self, text, kind):
        self.by_text[text].remove(self.signs.pop((text, kind)))

    def shortest(self, text, start, end, length):
        """The first one of the signs with the fewest cells that can stand
        for this text at start:end of a run, or None."""
        allowed = [sign for sign in self.by_text.get(text, ())
                   if kind_allows(sign.kind, start, end, length)]
        return min(allowed, key=lambda sign: len(sign.cells), default=None)


# ---------------------------------------------------------------- writing

class Group:
    """Letters that are divided into pieces together.

    The text is in small letters; it begins at start in a run of run_length.
    """

    def __init__(self, text, start, run_length):
        self.text = text
        self.start = start
        self.run_length = run_length

    @property
    def key(self):
        return self.text, self.start, self.run_length

    def options(self, signs):
        """For every place in the text the signs that can begin there, as
        (end, sign), the longest first; only the best one of each length."""
        result = []
        size = len(self.text)
        for begin in range(size):
            found = []
            last = min(size, begin + LONGEST_SIGN)
            for end in range(last, begin + SHORTEST_SIGN - 1, -1):
                sign = signs.shortest(self.text[begin:end], self.start + begin,
                                      self.start + end, self.run_length)
                if sign:
                    found.append((end, sign))
            result.append(found)
        return result

    def pieces(self, signs):
        """The best way to divide the group: a list of letters and signs."""
        size = len(self.text)
        costs = [0] * (size + 1)            # the fewest cells from here on
        choices = [None] * size             # (end, letter or sign)
        for begin, options in reversed(list(enumerate(self.options(signs)))):
            best = None
            for end, sign in options:
                cost = len(sign.cells) + costs[end]
                if best is None or cost < best:
                    best = cost
                    choices[begin] = end, sign
            alone = 1 + costs[begin + 1]
            if best is None or alone < best:
                best = alone
                choices[begin] = begin + 1, self.text[begin]
            costs[begin] = best
        result = []
        place = 0
        while place < size:
            place, piece = choices[place]
            result.append(piece)
        return result


def letter_run(run):
    """Divide a run of letters; yield (mark before, group, mark after)."""
    for match in re.finditer("[A-Z]{2,}|[A-Z][a-z]*|[a-z]+", run):
        text = match.group()
        before = after = None
        if len(text) > 1 and text.isupper():
            before = CAPITALS_BEGIN
            if match.end() < len(run):
                after = CAPITALS_END
        elif text[0].isupper():
            before = CAPITAL_MARK
        yield before, Group(text.lower(), match.start(), len(run)), after


def word_elements(word):
    """Divide a word into marks and characters, both as (label, cells), and
    groups that are still to be divided."""
    after_digits = False
    for run in re.findall("[a-zA-Z]+|[0-9]+|[^a-zA-Z0-9]", word):
        if run.isdigit():
            yield NUMBER_MARK
            for digit in run:
                yield digit, (DIGIT_CELLS[digit],)
        elif run.isalpha():
            if after_digits:
                yield LETTER_MARK
            for before, group, after in letter_run(run):
                if before:
                    yield before
                yield group
                if after:
                    yield after
        else:
            yield run, (OTHER_CELLS[run],)
        after_digits = run.isdigit()


def write_word(word, signs):
    """The cells of a word as a list of (label, cells)."""
    result = []
    for element in word_elements(word):
        if isinstance(element, Group):
            for piece in element.pieces(signs):
                if isinstance(piece, Sign):
                    result.append((piece.label, piece.cells))
                else:
                    result.append((piece, (LETTER_CELLS[piece],)))
        else:
            result.append(element)
    return result


def word_cells(word, signs):
    return [cell for _, cells in write_word(word, signs) for cell in cells]


def text_cells(words, signs):
    result = []
    for word in words:
        if result:
            result.append(EMPTY)
        result.extend(word_cells(word, signs))
    return result


# --------------------------------------------------------------- printing

def break_lines(words, width):
    """Put words, given as lists of cells, in lines of at most width cells."""
    lines = []
    for word in words:
        if lines and len(lines[-1]) + 1 + len(word) <= width:
            lines[-1] += [EMPTY] + word
        else:
            lines += [word[i:i + width] for i in range(0, len(word), width)]
    return lines


def mirror_line(line, width):
    """A line of cells as it is seen from behind."""
    exchange = str.maketrans("123456", "456123")
    filled = line + [EMPTY] * (width - len(line))
    return [cell.translate(exchange) for cell in reversed(filled)]


def dot_pictures(lines):
    result = []
    for line in lines:
        if result:
            result.append("--")
        for row in DOT_ROWS:
            result.append(" ".join(
                "".join("o" if dot in cell else "." for dot in row)
                for cell in line))
    return result


# ---------------------------------------------------------------- reading

class Reader:
    """Finds all ways to understand the cells of one word."""

    def __init__(self, cells, signs):
        self.length = len(cells)
        self.pieces = [[] for _ in cells]   # (end, text) for each start
        by_cells = {}
        for sign in signs:
            by_cells.setdefault(sign.cells, []).append(sign)
        for start, cell in enumerate(cells):
            if cell in LETTER_OF_CELL:
                self.pieces[start].append((start + 1, LETTER_OF_CELL[cell]))
            for end in range(start + 1, min(start + 3, self.length) + 1):
                for sign in by_cells.get(tuple(cells[start:end]), ()):
                    if kind_allows(sign.kind, start, end, self.length):
                        self.pieces[start].append((end, sign.text))

    def readings(self):
        """Return the number of ways and the first text (None if no way)."""
        counts = [0] * self.length + [1]
        texts = [None] * self.length + [""]
        for start in reversed(range(self.length)):
            possible = [(end, text) for end, text in self.pieces[start]
                        if counts[end]]
            if possible:
                counts[start] = sum(counts[end] for end, _ in possible)
                texts[start] = min(text + texts[end] for end, text in possible)
        return counts[0], texts[0]

    def readable_cells(self):
        """The greatest number of first cells that can be divided."""
        reached = {0}
        for start in range(self.length):
            if start in reached:
                reached.update(end for end, _ in self.pieces[start])
        return max(reached)


def split_cells(cells):
    """The words between the empty cells."""
    words = [[]]
    for cell in cells:
        if cell == EMPTY:
            words.append([])
        else:
            words[-1].append(cell)
    return [word for word in words if word]


def edit_distance(first, second):
    distances = list(range(len(second) + 1))
    for i, a in enumerate(first, 1):
        diagonal, distances[0] = distances[0], i
        for j, b in enumerate(second, 1):
            diagonal, distances[j] = distances[j], min(
                diagonal + (a != b), distances[j] + 1, distances[j - 1] + 1)
    return distances[-1]


def first_difference(first, second):
    """The first index where two different rows differ."""
    for index, (a, b) in enumerate(zip(first, second)):
        if a != b:
            return index
    return min(len(first), len(second))


# ------------------------------------------------------------- collection

class Collection:
    """The texts that were added.

    Only how often each word occurs matters for the commands.
    """

    def __init__(self):
        self.text_count = 0
        self.gaps = 0                       # empty cells between the words
        self.words = Counter()

    def add(self, words):
        self.text_count += 1
        self.gaps += len(words) - 1
        self.words.update(words)

    def total(self, signs):
        """The number of cells of all texts."""
        return self.gaps + sum(count * len(word_cells(word, signs))
                               for word, count in self.words.items())

    def sign_uses(self, signs):
        """How often every sign is used as a piece."""
        uses = Counter()
        for group, count in self.groups():
            for piece in group.pieces(signs):
                if isinstance(piece, Sign):
                    uses[piece] += count
        return uses

    def groups(self):
        """All different groups with their numbers."""
        counts = Counter()
        groups = {}
        for word, count in self.words.items():
            for element in word_elements(word):
                if isinstance(element, Group):
                    counts[element.key] += count
                    groups[element.key] = element
        return [(group, counts[key]) for key, group in groups.items()]


class GroupCosts:
    """The fewest cells for a group, also with one more sign to try."""

    def __init__(self, group, signs):
        self.text = group.text
        self.options = [[(end, len(sign.cells)) for end, sign in options]
                        for options in group.options(signs)]
        self.costs = [0] * (len(self.text) + 1)
        self.update(self.costs, len(self.text) - 1)

    def update(self, costs, last, new_text=None, new_cost=0):
        """Find the costs from the place last down to 0."""
        for begin in range(last, -1, -1):
            best = 1 + costs[begin + 1]
            for end, cost in self.options[begin]:
                best = min(best, cost + costs[end])
            if new_text and self.text.startswith(new_text, begin):
                best = min(best, new_cost + costs[begin + len(new_text)])
            costs[begin] = best

    def saved_by(self, new_text, new_cost):
        """The cells saved by one more sign, which may stand everywhere."""
        costs = self.costs[:]
        self.update(costs, self.text.rfind(new_text), new_text, new_cost)
        return self.costs[0] - costs[0]


def best_suggestion(collection, signs, length, cell_count):
    """Return (cells saved, text) of the best new sign, or None."""
    saved = Counter()
    for group, count in collection.groups():
        costs = GroupCosts(group, signs)
        text = group.text
        candidates = {text[i:i + length]
                      for i in range(len(text) - length + 1)}
        for candidate in candidates:
            if (candidate, "any") not in signs:
                saved[candidate] += count * costs.saved_by(candidate,
                                                           cell_count)
    if not saved:
        return None
    text = min(saved, key=lambda text: (-saved[text], text))
    return (saved[text], text) if saved[text] > 0 else None


# --------------------------------------------------------------- commands

class Desk:
    """The state between the commands; every do_ method is one command and
    returns the lines to print."""

    def __init__(self):
        self.signs = SignTable()
        self.collection = Collection()

    # -- signs

    def do_sign(self, text, kind, *cells):
        self.signs.put(text, kind, cells)
        return []

    def do_forget(self, text, kind):
        if (text, kind) not in self.signs:
            raise CommandError("no such sign")
        self.signs.remove(text, kind)
        return []

    def do_signs(self):
        return ["%s %s %s" % (sign.text, sign.kind, " ".join(sign.cells))
                for sign in self.signs] or ["no signs"]

    # -- writing

    def do_cells(self, *words):
        cells = text_cells(words, self.signs)
        return ["%d cells: %s" % (len(cells), " ".join(cells))]

    def do_parts(self, *words):
        return ["%s: %s" % (word, " ".join(
                    label for label, _ in write_word(word, self.signs)))
                for word in words]

    def page_lines(self, width, words):
        return break_lines([word_cells(word, self.signs) for word in words],
                           width)

    def do_page(self, width, *words):
        return dot_pictures(self.page_lines(width, words))

    def do_slate(self, width, *words):
        return dot_pictures([mirror_line(line, width)
                             for line in self.page_lines(width, words)])

    # -- reading

    def do_read(self, *cells):
        lines = []
        for number, word in enumerate(split_cells(cells), 1):
            reader = Reader(word, self.signs)
            count, text = reader.readings()
            if count:
                lines.append("word %d: %d readings, first %s"
                             % (number, count, text))
            else:
                lines.append("word %d: not readable, stuck after %d cells"
                             % (number, reader.readable_cells()))
        return lines or ["no words"]

    def do_check(self, *fields):
        border = fields.index("=")
        written = list(fields[:border])
        right = text_cells(fields[border + 1:], self.signs)
        if written == right:
            return ["correct"]
        return ["%d mistakes, first at cell %d"
                % (edit_distance(written, right),
                   first_difference(written, right) + 1)]

    # -- the collection

    def do_add(self, *words):
        self.collection.add(words)
        return []

    def do_usage(self):
        total = self.collection.total(self.signs)
        without_signs = self.collection.total(SignTable())
        uses = self.collection.sign_uses(self.signs)
        return (["%d texts, %d cells, %d saved"
                 % (self.collection.text_count, total, without_signs - total)]
                + ["%s %s: %d times" % (sign.text, sign.kind, uses[sign])
                   for sign in self.signs])

    def do_suggest(self, length, cell_count):
        best = best_suggestion(self.collection, self.signs, length, cell_count)
        if best is None:
            return ["nothing to suggest"]
        saved, text = best
        total = self.collection.total(self.signs)
        return ["suggest %s: %d cells instead of %d"
                % (text, total - saved, total)]


# ----------------------------------------------------------------- fields

def number_field(low, high):
    def convert(text):
        if re.fullmatch("[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        return None
    return convert


def text_field(pattern):
    def convert(text):
        return text if re.fullmatch(pattern, text) else None
    return convert


TEXT = text_field("[a-z]{%d,%d}" % (SHORTEST_SIGN, LONGEST_SIGN))
KIND = text_field("any|word|begin|end|middle")
SIGN_CELL = text_field("(?=.)1?2?3?4?5?6?")
CELL = text_field("0|(?=.)1?2?3?4?5?6?")
WORD = text_field("[a-zA-Z0-9,;:.!?'-]+")
WIDTH = number_field(5, 40)
BORDER = text_field("=")

# word: (converters of the first fields, converter of all further fields or
# None, the least and the greatest number of further fields)
ANY_NUMBER = float("inf")
COMMANDS = {
    "sign": ([TEXT, KIND], SIGN_CELL, 1, 3),
    "forget": ([TEXT, KIND], None, 0, 0),
    "signs": ([], None, 0, 0),
    "cells": ([], WORD, 1, ANY_NUMBER),
    "parts": ([], WORD, 1, ANY_NUMBER),
    "page": ([WIDTH], WORD, 1, ANY_NUMBER),
    "slate": ([WIDTH], WORD, 1, ANY_NUMBER),
    "read": ([], CELL, 1, ANY_NUMBER),
    "check": None,                          # see check_converters
    "add": ([], WORD, 1, ANY_NUMBER),
    "usage": ([], None, 0, 0),
    "suggest": ([number_field(2, 6), number_field(1, 3)], None, 0, 0),
}


def check_converters(fields):
    """One converter for every field of check, or None."""
    border = fields.index("=") if "=" in fields else 0
    words = len(fields) - border - 1
    if border == 0 or words == 0:
        return None
    return [CELL] * border + [BORDER] + [WORD] * words


def field_converters(command, fields):
    """One converter for every field, or None if their number is wrong."""
    if command == "check":
        return check_converters(fields)
    first, further, least, most = COMMANDS[command]
    count = len(fields) - len(first)
    if not least <= count <= most:
        return None
    return first + [further] * count


def execute(line, desk):
    """Do one command and return the lines to print."""
    command, *fields = line.split()
    if command not in COMMANDS:
        raise CommandError("unknown command " + command)
    converters = field_converters(command, fields)
    if converters is None:
        raise CommandError("wrong number of fields")
    values = []
    for field, convert in zip(fields, converters):
        value = convert(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return getattr(desk, "do_" + command)(*values)


def main():
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = execute(line, desk)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
