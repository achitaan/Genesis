"""Write texts in dots for the fingers, with signs that make them shorter,
and read them again."""

import re
import sys
from collections import Counter, namedtuple

LETTERS = dict(zip("abcdefghijklmnopqrstuvwxyz", (
    "1 12 14 145 15 124 1245 125 24 245 13 123 134 1345 135 1234 12345 1235 "
    "234 2345 136 1236 2456 1346 13456 1356").split()))
OTHERS = {",": "2", ";": "23", ":": "25", ".": "256",
          "!": "235", "?": "236", "'": "3", "-": "36"}
DIGITS = {digit: LETTERS[letter] for digit, letter in zip("1234567890", "abcdefghij")}

SPACE = "0"
NUMBER_MARK = "3456"
LETTER_MARK = "56"
CAPITAL_MARK = "6"
CAPITALS_END = ("6", "3")

MIN_SIGN, MAX_SIGN = 2, 10  # letters in the text of a sign


class CommandError(Exception):
    """An error that is reported for the line at fault."""


# ---------------------------------------------------------------- signs

Sign = namedtuple("Sign", "text kind cells")

# A part of a written word: what its cells stand for, and the cells.
Part = namedtuple("Part", "label cells sign")


def kind_allows(kind, at_start, at_end):
    """Whether a sign can stand at a place, which is described by whether it
    begins and whether it ends the run."""
    if kind == "any":
        return True
    return {"word": (True, True),
            "begin": (True, False),
            "end": (False, True),
            "middle": (False, False)}[kind] == (at_start, at_end)


class SignTable:
    """The signs, in the order in which they were first given."""

    def __init__(self):
        self.signs = {}  # (text, kind): Sign
        self.by_text = {}  # text: its signs, in order

    def __iter__(self):
        return iter(self.signs.values())

    def __contains__(self, key):
        return key in self.signs

    def give(self, sign):
        self.signs[sign.text, sign.kind] = sign
        self.index()

    def forget(self, text, kind):
        del self.signs[text, kind]
        self.index()

    def index(self):
        self.by_text = {}
        for sign in self:
            self.by_text.setdefault(sign.text, []).append(sign)

    def with_sign(self, sign):
        """A copy of the table with one more sign at the end."""
        table = SignTable()
        table.signs = dict(self.signs)
        table.give(sign)
        return table


# ---------------------------------------------------------------- writing

# The small letters of a group, and whether it begins and ends its run.
Group = namedtuple("Group", "letters starts_run ends_run")

LETTER_PART = {letter: Part(letter, (cell,), None) for letter, cell in LETTERS.items()}


def pieces_at(group, start, table):
    """The parts that can begin at a place of the group, with their ends:
    the longest first, those with the same letters in the order of the signs."""
    size = len(group.letters)
    for end in range(min(size, start + MAX_SIGN), start + MIN_SIGN - 1, -1):
        for sign in table.by_text.get(group.letters[start:end], ()):
            if kind_allows(sign.kind, group.starts_run and start == 0,
                           group.ends_run and end == size):
                yield end, Part("(%s)" % sign.text, sign.cells, sign)
    yield start + 1, LETTER_PART[group.letters[start]]


def divide(group, table):
    """The parts for a group: as few cells as possible, then the longest
    pieces first."""
    size = len(group.letters)
    # For every place the best way from there on: cells, first part, its end.
    best = [None] * size + [(0, None, size)]
    for start in range(size - 1, -1, -1):
        for end, part in pieces_at(group, start, table):
            cost = len(part.cells) + best[end][0]
            if best[start] is None or cost < best[start][0]:
                best[start] = cost, part, end
    parts = []
    place = 0
    while place < size:
        _, part, place = best[place]
        parts.append(part)
    return parts


def split_run(run):
    """The groups of a run of letters, each with its text as typed."""
    for match in re.finditer("[A-Z]{2,}|[A-Z][a-z]*|[a-z]+", run):
        yield match.group(), Group(match.group().lower(), match.start() == 0,
                                   match.end() == len(run))


def split_word(word):
    """The runs of letters, the runs of digits and the single other
    characters of a word."""
    return re.findall("[a-zA-Z]+|[0-9]+|[^a-zA-Z0-9]", word)


def write_run(run, table):
    parts = []
    for typed, group in split_run(run):
        several = typed[:2].isupper() and len(typed) > 1
        if several:
            parts.append(Part("^^", (CAPITAL_MARK, CAPITAL_MARK), None))
        elif typed[0].isupper():
            parts.append(Part("^", (CAPITAL_MARK,), None))
        parts.extend(divide(group, table))
        if several and not group.ends_run:
            # Only a small letter can follow several capitals.
            parts.append(Part("_", CAPITALS_END, None))
    return parts


def write_word(word, table):
    """The parts of a word."""
    parts = []
    after_digits = False
    for section in split_word(word):
        if section[0].isalpha():
            if after_digits:
                parts.append(Part("/", (LETTER_MARK,), None))
            parts.extend(write_run(section, table))
        elif section[0].isdigit():
            parts.append(Part("#", (NUMBER_MARK,), None))
            parts.extend(Part(digit, (DIGITS[digit],), None) for digit in section)
        else:
            parts.append(Part(section, (OTHERS[section],), None))
        after_digits = section[0].isdigit()
    return parts


def word_cells(word, table):
    return [cell for part in write_word(word, table) for cell in part.cells]


def text_cells(words, table):
    cells = []
    for number, word in enumerate(words):
        if number:
            cells.append(SPACE)
        cells.extend(word_cells(word, table))
    return cells


# ---------------------------------------------------------------- pages

def break_lines(words, width, table):
    """The text as lines of cells."""
    lines = []
    for word in words:
        cells = word_cells(word, table)
        if lines and len(lines[-1]) + 1 + len(cells) <= width:
            lines[-1] += [SPACE] + cells
        else:
            lines.extend(cells[i:i + width] for i in range(0, len(cells), width))
    return lines


def show_dots(lines):
    output = []
    for number, line in enumerate(lines):
        if number:
            output.append("--")
        for row in ("14", "25", "36"):
            output.append(" ".join(
                "".join("o" if dot in cell else "." for dot in row) for cell in line))
    return output


def from_behind(line, width):
    """A line of cells as it is pricked from behind."""
    full = line + [SPACE] * (width - len(line))
    return [cell.translate(str.maketrans("123456", "456123"))
            for cell in reversed(full)]


# ---------------------------------------------------------------- reading

class Reader:
    """Finds the ways to divide the cells of words into pieces."""

    def __init__(self, table):
        self.by_cells = {}  # cells: the (text, kind) pairs they stand for
        for letter, cell in LETTERS.items():
            self.by_cells.setdefault((cell,), []).append((letter, "any"))
        for sign in table:
            self.by_cells.setdefault(sign.cells, []).append((sign.text, sign.kind))
        self.longest = max(map(len, self.by_cells))

    def pieces_at(self, cells, start):
        """The (text, end) pairs of all pieces that can begin at a place."""
        for end in range(start + 1, min(len(cells), start + self.longest) + 1):
            for text, kind in self.by_cells.get(cells[start:end], ()):
                if kind_allows(kind, start == 0, end == len(cells)):
                    yield text, end

    def read(self, cells):
        """The number of readings of a word and the first text, if any."""
        ways = [(0, None)] * len(cells) + [(1, "")]
        for start in range(len(cells) - 1, -1, -1):
            count = 0
            texts = []
            for text, end in self.pieces_at(cells, start):
                if ways[end][0]:
                    count += ways[end][0]
                    texts.append(text + ways[end][1])
            ways[start] = count, min(texts, default=None)
        return ways[0]

    def readable_part(self, cells):
        """The greatest number of cells at the beginning that can be read."""
        reached = {0}
        for start in range(len(cells)):
            if start in reached:
                reached.update(end for _, end in self.pieces_at(cells, start))
        return max(reached)


def split_cells(cells):
    """The words, as tuples of cells, between the empty cells."""
    words = [()]
    for cell in cells:
        if cell == SPACE:
            words.append(())
        else:
            words[-1] += (cell,)
    return [word for word in words if word]


def count_mistakes(written, right):
    """The least number of cells to add, remove or replace."""
    previous = list(range(len(right) + 1))
    for number, cell in enumerate(written, 1):
        current = [number]
        for place, other in enumerate(right):
            current.append(min(previous[place + 1] + 1, current[place] + 1,
                               previous[place] + (cell != other)))
        previous = current
    return previous[-1]


# ---------------------------------------------------------------- fields

KINDS = ("any", "word", "begin", "end", "middle")


def text_like(pattern):
    def read(field):
        return field if re.fullmatch(pattern, field) else None
    return read


def number_from(low, high):
    def read(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return read


SIGN_TEXT = text_like("[a-z]{%d,%d}" % (MIN_SIGN, MAX_SIGN))
KIND = text_like("|".join(KINDS))
SIGN_CELL = text_like("(?=.)1?2?3?4?5?6?")
CELL = text_like("0|(?=.)1?2?3?4?5?6?")
WORD = text_like("[a-zA-Z0-9,;:.!?'-]+")
WIDTH = number_from(5, 40)


def read_fields(fields, readers):
    """The values of the fields; the last reader is for all further ones."""
    values = []
    for number, field in enumerate(fields):
        value = readers[min(number, len(readers) - 1)](field)
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    return values


# ---------------------------------------------------------------- commands

class Workshop:
    """The signs, the collection and the commands; every command returns
    the lines to print."""

    def __init__(self):
        self.table = SignTable()
        self.collection = []  # texts as lists of words

    def do_sign(self, text, kind, *cells):
        self.table.give(Sign(text, kind, cells))
        return []

    def do_forget(self, text, kind):
        if (text, kind) not in self.table:
            raise CommandError("no such sign")
        self.table.forget(text, kind)
        return []

    def do_signs(self):
        return ["%s %s %s" % (sign.text, sign.kind, " ".join(sign.cells))
                for sign in self.table] or ["no signs"]

    def do_cells(self, *words):
        cells = text_cells(words, self.table)
        return ["%d cells: %s" % (len(cells), " ".join(cells))]

    def do_parts(self, *words):
        return ["%s: %s" % (word, " ".join(
            part.label for part in write_word(word, self.table))) for word in words]

    def do_page(self, width, *words):
        return show_dots(break_lines(words, width, self.table))

    def do_slate(self, width, *words):
        return show_dots([from_behind(line, width)
                          for line in break_lines(words, width, self.table)])

    def do_read(self, *cells):
        reader = Reader(self.table)
        lines = []
        for number, word in enumerate(split_cells(cells), 1):
            count, first = reader.read(word)
            if count:
                result = "%d readings, first %s" % (count, first)
            else:
                result = ("not readable, stuck after %d cells"
                          % reader.readable_part(word))
            lines.append("word %d: %s" % (number, result))
        return lines or ["no words"]

    def do_check(self, *fields):
        border = fields.index("=")
        written = list(fields[:border])
        right = text_cells(fields[border + 1:], self.table)
        if written == right:
            return ["correct"]
        shorter = min(len(written), len(right))
        first = next((i for i in range(shorter) if written[i] != right[i]), shorter)
        return ["%d mistakes, first at cell %d"
                % (count_mistakes(written, right), first + 1)]

    def do_add(self, *words):
        self.collection.append(words)
        return []

    def total_cells(self, table):
        return sum(len(text_cells(words, table)) for words in self.collection)

    def do_usage(self):
        used = Counter(part.sign for words in self.collection for word in words
                       for part in write_word(word, self.table) if part.sign)
        cells = self.total_cells(self.table)
        saved = self.total_cells(SignTable()) - cells
        lines = ["%d texts, %d cells, %d saved" % (len(self.collection), cells, saved)]
        lines.extend("%s %s: %d times" % (sign.text, sign.kind, used[sign])
                     for sign in self.table)
        return lines

    def do_suggest(self, length, size):
        groups = Counter(group for words in self.collection for word in words
                         for section in split_word(word) if section[0].isalpha()
                         for _, group in split_run(section))
        costs = {group: self.group_cost(group, self.table) for group in groups}
        # Only the groups with the new text in them can become shorter.
        places = {}
        for group in groups:
            for start in range(len(group.letters) - length + 1):
                places.setdefault(group.letters[start:start + length], set()).add(group)
        best = None
        for text in sorted(places):
            if (text, "any") in self.table:
                continue
            table = self.table.with_sign(Sign(text, "any", ("1",) * size))
            gain = sum(groups[group] * (costs[group] - self.group_cost(group, table))
                       for group in places[text])
            if gain > 0 and (best is None or gain > best[0]):
                best = gain, text
        if best is None:
            return ["nothing to suggest"]
        now = self.total_cells(self.table)
        return ["suggest %s: %d cells instead of %d" % (best[1], now - best[0], now)]

    @staticmethod
    def group_cost(group, table):
        return sum(len(part.cells) for part in divide(group, table))


# The method, the readers of the fields, and the least and the greatest
# number of fields (None if there is no limit).
Command = namedtuple("Command", "run readers least most")

COMMANDS = {
    "sign": Command(Workshop.do_sign, [SIGN_TEXT, KIND, SIGN_CELL], 3, 5),
    "forget": Command(Workshop.do_forget, [SIGN_TEXT, KIND], 2, 2),
    "signs": Command(Workshop.do_signs, [], 0, 0),
    "cells": Command(Workshop.do_cells, [WORD], 1, None),
    "parts": Command(Workshop.do_parts, [WORD], 1, None),
    "page": Command(Workshop.do_page, [WIDTH, WORD], 2, None),
    "slate": Command(Workshop.do_slate, [WIDTH, WORD], 2, None),
    "read": Command(Workshop.do_read, [CELL], 1, None),
    "check": Command(Workshop.do_check, [CELL], 3, None),  # see execute
    "add": Command(Workshop.do_add, [WORD], 1, None),
    "usage": Command(Workshop.do_usage, [], 0, 0),
    "suggest": Command(Workshop.do_suggest, [number_from(2, 6), number_from(1, 3)], 2, 2),
}


def execute(line, workshop):
    """Run the command in the line and return the lines to print."""
    name, *fields = line.split()
    if name not in COMMANDS:
        raise CommandError("unknown command %s" % name)
    command = COMMANDS[name]
    readers = command.readers
    if len(fields) < command.least or (
            command.most is not None and len(fields) > command.most):
        raise CommandError("wrong number of fields")
    if name == "check":
        # The first "=" is the border between the cells and the words.
        if "=" not in fields[1:-1] or fields[0] == "=":
            raise CommandError("wrong number of fields")
        readers = [CELL] * fields.index("=") + [text_like("="), WORD]
    return command.run(workshop, *read_fields(fields, readers))


def main():
    workshop = Workshop()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, workshop)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
