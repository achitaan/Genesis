#!/usr/bin/env python3
"""Write and read texts in braille with shortening signs."""
import re
import sys
from collections import Counter

LETTER_CELLS = dict(zip(
    "abcdefghijklmnopqrstuvwxyz",
    "1 12 14 145 15 124 1245 125 24 245 13 123 134 1345 135 1234 12345 "
    "1235 234 2345 136 1236 2456 1346 13456 1356".split()))
OTHER_CELLS = {",": "2", ";": "23", ":": "25", ".": "256", "!": "235",
               "?": "236", "'": "3", "-": "36"}
DIGIT_CELLS = {digit: LETTER_CELLS[letter]
               for digit, letter in zip("1234567890", "abcdefghij")}
NUMBER_CELL = "3456"
LETTERS_AFTER_DIGITS = "56"
CAPITAL_CELL = "6"
CAPITALS_END = ("6", "3")
KINDS = ("any", "word", "begin", "end", "middle")

RUN = re.compile(r"[A-Za-z]+|[0-9]+|.")
GROUP = re.compile(r"[A-Z]{2,}|[A-Z][a-z]*|[a-z]+")


class CommandError(Exception):
    """An error message for the current input line."""


def allowed(kind, start, end, length):
    """May a sign of this kind cover [start, end) of a run of this length?"""
    first = start == 0
    last = end == length
    if kind == "any":
        return True
    if kind == "word":
        return first and last
    if kind == "begin":
        return first and not last
    if kind == "end":
        return last and not first
    return not first and not last


# ---------------------------------------------------------------- writing

class Writer:
    """Writes words with a given set of signs.

    signs maps (text, kind) to a tuple of cells, in the order of the signs.
    A piece is (text, sign key or None for a letter, cells).
    """

    def __init__(self, signs):
        self.by_text = {}
        for (text, kind), cells in signs.items():
            self.by_text.setdefault(text, []).append((kind, cells))
        self.lengths = sorted({len(text) for text in self.by_text},
                              reverse=True)

    def divide(self, run, start, end):
        """Best pieces for the group run[start:end] (run in small letters)."""
        size = len(run)
        cost = [0] * (end + 1)
        choice = [None] * (end + 1)
        for i in range(end - 1, start - 1, -1):
            best = None
            # Longest first, signs in their order: only fewer cells win.
            for length in self.lengths:
                stop = i + length
                if stop > end:
                    continue
                text = run[i:stop]
                for kind, cells in self.by_text.get(text, ()):
                    if allowed(kind, i, stop, size):
                        total = len(cells) + cost[stop]
                        if best is None or total < best[0]:
                            best = total, (text, (text, kind), cells)
            total = 1 + cost[i + 1]
            if best is None or total < best[0]:
                best = total, (run[i], None, (LETTER_CELLS[run[i]],))
            cost[i], choice[i] = best
        pieces = []
        i = start
        while i < end:
            pieces.append(choice[i])
            i += len(choice[i][0])
        return pieces

    def items(self, word):
        """(label, cells, piece) for everything that a word is written with."""
        result = []
        after_digits = False
        for run in RUN.findall(word):
            if run[0] in DIGIT_CELLS:
                result.append(("#", (NUMBER_CELL,), None))
                result += [(d, (DIGIT_CELLS[d],), None) for d in run]
                after_digits = True
                continue
            if run in OTHER_CELLS:
                result.append((run, (OTHER_CELLS[run],), None))
            else:
                if after_digits:
                    result.append(("/", (LETTERS_AFTER_DIGITS,), None))
                result += self.letter_items(run)
            after_digits = False
        return result

    def letter_items(self, run):
        lower = run.lower()
        result = []
        for group in GROUP.finditer(run):
            text = group.group()
            several = len(text) > 1 and text.isupper()
            if several:
                result.append(("^^", (CAPITAL_CELL, CAPITAL_CELL), None))
            elif text[0].isupper():
                result.append(("^", (CAPITAL_CELL,), None))
            for piece in self.divide(lower, group.start(), group.end()):
                label = f"({piece[0]})" if piece[1] else piece[0]
                result.append((label, piece[2], piece))
            if several and run[group.end():group.end() + 1].islower():
                result.append(("_", CAPITALS_END, None))
        return result

    def word_cells(self, word):
        return [cell for _, cells, _ in self.items(word) for cell in cells]

    def text_cells(self, words):
        result = []
        for word in words:
            if result:
                result.append("0")
            result += self.word_cells(word)
        return result


# ---------------------------------------------------------------- pages

def layout(writer, width, words):
    """Lines of at most `width` cells."""
    lines = []
    current = []
    for word in words:
        cells = writer.word_cells(word)
        if current and len(current) + 1 + len(cells) <= width:
            current += ["0"] + cells
            continue
        if current:
            lines.append(current)
        while len(cells) > width:
            lines.append(cells[:width])
            cells = cells[width:]
        current = cells
    if current:
        lines.append(current)
    return lines


def dot_lines(lines):
    output = []
    for number, cells in enumerate(lines):
        if number:
            output.append("--")
        for dots in ("14", "25", "36"):
            output.append(" ".join(
                "".join("o" if d in cell else "." for d in dots)
                for cell in cells))
    return output


def mirror(cell):
    if cell == "0":
        return cell
    return "".join(sorted(cell.translate(str.maketrans("123456", "456123"))))


# ---------------------------------------------------------------- reading

def read_word(cells, pieces):
    """Count the readings of one word of cells and find the first text."""
    size = len(cells)
    ways = [0] * size + [1]
    first = [None] * size + [""]
    reachable = {0}
    steps = [[] for _ in range(size)]
    for start in range(size):
        for text, kind, sign_cells in pieces:
            end = start + len(sign_cells)
            if end <= size and tuple(cells[start:end]) == sign_cells \
                    and allowed(kind, start, end, size):
                steps[start].append((text, end))
        if start in reachable:
            reachable.update(end for _, end in steps[start])
    for start in range(size - 1, -1, -1):
        for text, end in steps[start]:
            if ways[end]:
                ways[start] += ways[end]
                candidate = text + first[end]
                if first[start] is None or candidate < first[start]:
                    first[start] = candidate
    if ways[0]:
        return f"{ways[0]} readings, first {first[0]}"
    return f"not readable, stuck after {max(reachable)} cells"


def split_words(cells):
    words = [[]]
    for cell in cells:
        if cell == "0":
            words.append([])
        else:
            words[-1].append(cell)
    return [word for word in words if word]


def compare(written, right):
    """(edit distance, first differing position from 1)."""
    row = list(range(len(right) + 1))
    for i, a in enumerate(written, 1):
        previous, row[0] = row[0], i
        for j, b in enumerate(right, 1):
            previous, row[j] = row[j], min(
                row[j] + 1, row[j - 1] + 1, previous + (a != b))
    position = 0
    while position < min(len(written), len(right)) \
            and written[position] == right[position]:
        position += 1
    return row[-1], position + 1


# ------------------------------------------------------------- suggestions

def suggest(signs, texts, length, cell_count):
    writer = Writer(signs)
    current = sum(len(writer.text_cells(words)) for words in texts)

    # Equal groups in equal places are divided in the same way.
    groups = Counter()
    for words in texts:
        for word in words:
            for run in RUN.findall(word):
                if run.isalpha():
                    for group in GROUP.finditer(run):
                        groups[run.lower(), group.start(), group.end()] += 1
    candidates = {}
    for key in groups:
        run, start, end = key
        for i in range(start, end - length + 1):
            text = run[i:i + length]
            if (text, "any") not in signs:
                candidates.setdefault(text, set()).add(key)

    def cost(a_writer, key):
        return sum(len(piece[2]) for piece in a_writer.divide(*key))

    old = {key: cost(writer, key) for key in groups}
    best = None
    for text in sorted(candidates):
        trial = dict(signs)
        trial[text, "any"] = ("1",) * cell_count
        trial_writer = Writer(trial)
        value = current + sum(
            (cost(trial_writer, key) - old[key]) * groups[key]
            for key in candidates[text])
        if value < current and (best is None or value < best[0]):
            best = value, text
    if best is None:
        return ["nothing to suggest"]
    return [f"suggest {best[1]}: {best[0]} cells instead of {current}"]


# ---------------------------------------------------------------- commands

class Braille:
    def __init__(self):
        self.signs = {}          # (text, kind) -> cells, in sign order
        self.texts = []

    def writer(self):
        return Writer(self.signs)

    def do_sign(self, text, kind, *cells):
        self.signs[text, kind] = cells

    def do_forget(self, text, kind):
        if (text, kind) not in self.signs:
            raise CommandError("no such sign")
        del self.signs[text, kind]

    def do_signs(self):
        return [f"{text} {kind} {' '.join(cells)}"
                for (text, kind), cells in self.signs.items()] or ["no signs"]

    def do_cells(self, *words):
        cells = self.writer().text_cells(words)
        return [f"{len(cells)} cells: {' '.join(cells)}"]

    def do_parts(self, *words):
        writer = self.writer()
        return [f"{word}: " + " ".join(item[0] for item in writer.items(word))
                for word in words]

    def do_page(self, width, *words):
        return dot_lines(layout(self.writer(), width, words))

    def do_slate(self, width, *words):
        lines = []
        for line in layout(self.writer(), width, words):
            line = line + ["0"] * (width - len(line))
            lines.append([mirror(cell) for cell in reversed(line)])
        return dot_lines(lines)

    def do_read(self, *cells):
        pieces = [(letter, "any", (cell,))
                  for letter, cell in LETTER_CELLS.items()]
        pieces += [(text, kind, sign_cells)
                   for (text, kind), sign_cells in self.signs.items()]
        words = split_words(cells)
        return [f"word {number}: {read_word(word, pieces)}"
                for number, word in enumerate(words, 1)] or ["no words"]

    def do_check(self, *fields):
        border = fields.index("=")
        written = list(fields[:border])
        right = self.writer().text_cells(fields[border + 1:])
        if written == right:
            return ["correct"]
        mistakes, position = compare(written, right)
        return [f"{mistakes} mistakes, first at cell {position}"]

    def do_add(self, *words):
        self.texts.append(words)

    def do_usage(self):
        writer = self.writer()
        plain = Writer({})
        cells = unshortened = 0
        used = Counter()
        for words in self.texts:
            cells += len(writer.text_cells(words))
            unshortened += len(plain.text_cells(words))
            for word in words:
                used.update(piece[1] for _, _, piece in writer.items(word)
                            if piece and piece[1])
        lines = [f"{len(self.texts)} texts, {cells} cells, "
                 f"{unshortened - cells} saved"]
        lines += [f"{text} {kind}: {used[text, kind]} times"
                  for text, kind in self.signs]
        return lines

    def do_suggest(self, length, cell_count):
        return suggest(self.signs, self.texts, length, cell_count)


# ---------------------------------------------------------------- fields

def matching(pattern):
    regex = re.compile(pattern)

    def convert(field):
        return field if regex.fullmatch(field) else None
    return convert


def number_in(low, high):
    def convert(field):
        if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
            return int(field)
        return None
    return convert


TEXT = matching("[a-z]{2,10}")
KIND = matching("|".join(KINDS))
CELL = matching("0|(?=.)1?2?3?4?5?6?")
SIGN_CELL = matching("(?=.)1?2?3?4?5?6?")
WORD = matching(r"[A-Za-z0-9,;:.!?'\-]+")

# command: (converters of the fixed fields, converter of repeated fields,
#           smallest and greatest number of repeated fields)
MANY = 1000
COMMANDS = {
    "sign": ((TEXT, KIND), SIGN_CELL, 1, 3),
    "forget": ((TEXT, KIND), None, 0, 0),
    "signs": ((), None, 0, 0),
    "cells": ((), WORD, 1, MANY),
    "parts": ((), WORD, 1, MANY),
    "page": ((number_in(5, 40),), WORD, 1, MANY),
    "slate": ((number_in(5, 40),), WORD, 1, MANY),
    "read": ((), CELL, 1, MANY),
    "check": None,
    "add": ((), WORD, 1, MANY),
    "usage": ((), None, 0, 0),
    "suggest": ((number_in(2, 6), number_in(1, 3)), None, 0, 0),
}


def converters_for(command, fields):
    """The converter for every field, after checking their number."""
    if command == "check":
        border = fields.index("=") if "=" in fields else 0
        if not 0 < border < len(fields) - 1:
            raise CommandError("wrong number of fields")
        return ([CELL] * border + [matching("=")]
                + [WORD] * (len(fields) - border - 1))
    fixed, repeated, low, high = COMMANDS[command]
    extra = len(fields) - len(fixed)
    if not low <= extra <= high:
        raise CommandError("wrong number of fields")
    return list(fixed) + [repeated] * extra


def execute(braille, words):
    command, fields = words[0], words[1:]
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    values = []
    for field, convert in zip(fields, converters_for(command, fields)):
        value = convert(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    return getattr(braille, "do_" + command)(*values) or []


def main():
    braille = Braille()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [word for word in line.split(" ") if word]
        if not words or words[0].startswith("#"):
            continue
        try:
            for output in execute(braille, words):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
