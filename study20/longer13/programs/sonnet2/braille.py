"""Write texts in braille with contractions (SIGNs) and read them again.

A cell is a string of dot numbers, "0" for the empty cell.
"""
import re
import sys
from collections import Counter

LETTER_CELLS = dict(zip(
    "abcdefghijklmnopqrstuvwxyz",
    "1 12 14 145 15 124 1245 125 24 245 13 123 134 1345 135 1234 12345 1235 "
    "234 2345 136 1236 2456 1346 13456 1356".split()))
OTHER_CELLS = {",": "2", ";": "23", ":": "25", ".": "256",
               "!": "235", "?": "236", "'": "3", "-": "36"}
EMPTY = "0"
DIGIT_SIGN = "3456"
LETTER_SIGN = "56"
CAPITAL = "6"
END_CAPITALS = "3"
RUN_RE = re.compile(r"[A-Za-z]+|[0-9]+|.")


class BrailleError(Exception):
    """An error message to be printed for the current line."""


def kind_allows(kind, start, end, length):
    """Whether a piece [start, end) may stand in a run of this length."""
    if kind == "word":
        return start == 0 and end == length
    if kind == "begin":
        return start == 0 and end < length
    if kind == "end":
        return start > 0 and end == length
    if kind == "middle":
        return start > 0 and end < length
    return True


class Sign:
    def __init__(self, text, kind, cells):
        self.text = text
        self.kind = kind
        self.cells = cells


# ---------------------------------------------------------------- writing

def groups(run):
    """Split a run of letters: (start, end, cells before, cells after, mark)."""
    result = []
    for match in re.finditer(r"[A-Z]{2,}|[A-Z][a-z]*|[a-z]+", run):
        start, end = match.span()
        text = match.group()
        if len(text) >= 2 and text[1].isupper():
            small_follows = end < len(run) and run[end].islower()
            result.append((start, end, [CAPITAL, CAPITAL], [CAPITAL, END_CAPITALS]
                           if small_follows else []))
        elif text[0].isupper():
            result.append((start, end, [CAPITAL], []))
        else:
            result.append((start, end, [], []))
    return result


def divide(run, start, end, signs):
    """Best pieces for the group run[start:end]: list of (cells, label, sign)."""
    lower = run.lower()
    length = len(run)
    best = {end: (0, None)}  # position -> (cell count, (next, cells, label, sign))
    for i in range(end - 1, start - 1, -1):
        choice = None
        choice_key = None
        options = [(i + 1, [LETTER_CELLS[lower[i]]], lower[i], None, 0)]
        for order, sign in enumerate(signs):
            j = i + len(sign.text)
            if j <= end and lower.startswith(sign.text, i) and kind_allows(sign.kind, i, j, length):
                options.append((j, sign.cells, f"({sign.text})", sign, order))
        for j, cells, label, sign, order in options:
            key = (len(cells) + best[j][0], -j, order)
            if choice_key is None or key < choice_key:
                choice_key = key
                choice = (j, cells, label, sign)
        best[i] = (choice_key[0], choice)
    pieces = []
    i = start
    while i < end:
        i, cells, label, sign = best[i][1]
        pieces.append((cells, label, sign))
    return pieces


def write_word(word, signs):
    """Return (cells, labels for 'parts', signs used)."""
    cells, labels, used = [], [], []

    def emit(new_cells, label):
        cells.extend(new_cells)
        labels.append(label)

    after_digits = False
    for run in RUN_RE.findall(word):
        if run[0].isdigit():
            emit([DIGIT_SIGN], "#")
            for digit in run:
                emit([LETTER_CELLS["abcdefghij"[(int(digit) - 1) % 10]]], digit)
        elif run[0].isalpha():
            if after_digits:
                emit([LETTER_SIGN], "/")
            for start, end, before, after in groups(run):
                if len(before) == 2:
                    emit(before, "^^")
                elif before:
                    emit(before, "^")
                for piece_cells, label, sign in divide(run, start, end, signs):
                    emit(piece_cells, label)
                    if sign:
                        used.append(sign)
                if after:
                    emit(after, "_")
        else:
            emit([OTHER_CELLS[run]], run)
        after_digits = run[0].isdigit()
    return cells, labels, used


def write_text(words, signs):
    cells = []
    for index, word in enumerate(words):
        if index:
            cells.append(EMPTY)
        cells.extend(write_word(word, signs)[0])
    return cells


# ---------------------------------------------------------------- printing dots

def layout(words, width, signs):
    """Put the cells of the words into lines of at most width cells."""
    lines = []
    current = []
    for word in words:
        cells = write_word(word, signs)[0]
        if current and len(current) + 1 + len(cells) <= width:
            current += [EMPTY] + cells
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


def mirror(cell):
    if cell == EMPTY:
        return cell
    return "".join(sorted(str((int(d) + 2) % 6 + 1) for d in cell))


def dots(lines):
    output = []
    for index, line in enumerate(lines):
        if index:
            output.append("--")
        for row in (1, 2, 3):
            output.append(" ".join(
                ("o" if str(row) in cell else ".") + ("o" if str(row + 3) in cell else ".")
                for cell in line))
    return output


# ---------------------------------------------------------------- reading

def read_word(cells, signs):
    """(number of readings, first text, greatest readable prefix)."""
    length = len(cells)
    pieces = [([cell], letter, "any") for letter, cell in LETTER_CELLS.items()]
    pieces += [(sign.cells, sign.text, sign.kind) for sign in signs]
    steps = [[] for _ in range(length)]
    for start in range(length):
        for piece_cells, text, kind in pieces:
            end = start + len(piece_cells)
            if cells[start:end] == piece_cells and kind_allows(kind, start, end, length):
                steps[start].append((end, text))
    count = [0] * length + [1]
    first = [None] * length + [""]
    for start in range(length - 1, -1, -1):
        for end, text in steps[start]:
            if count[end]:
                count[start] += count[end]
                candidate = text + first[end]
                if first[start] is None or candidate < first[start]:
                    first[start] = candidate
    reached = {0}
    for start in range(length):
        if start in reached:
            reached.update(end for end, _ in steps[start])
    return count[0], first[0], max(reached)


def read_cells(cells, signs):
    words = [[]]
    for cell in cells:
        if cell == EMPTY:
            words.append([])
        else:
            words[-1].append(cell)
    words = [w for w in words if w]
    if not words:
        return ["no words"]
    output = []
    for number, word in enumerate(words, 1):
        count, first, prefix = read_word(word, signs)
        if count:
            output.append(f"word {number}: {count} readings, first {first}")
        else:
            output.append(f"word {number}: not readable, stuck after {prefix} cells")
    return output


def compare(written, right):
    if written == right:
        return "correct"
    previous = list(range(len(right) + 1))
    for i, a in enumerate(written, 1):
        current = [i]
        for j, b in enumerate(right, 1):
            current.append(min(previous[j] + 1, current[j - 1] + 1, previous[j - 1] + (a != b)))
        previous = current
    position = next((i for i, (a, b) in enumerate(zip(written, right)) if a != b),
                    min(len(written), len(right)))
    return f"{previous[-1]} mistakes, first at cell {position + 1}"


# ---------------------------------------------------------------- collection

class Collection:
    def __init__(self):
        self.texts = 0
        self.words = Counter()
        self.gaps = 0

    def add(self, words):
        self.texts += 1
        self.words.update(words)
        self.gaps += len(words) - 1

    def usage(self, signs):
        total = plain = self.gaps
        used = Counter()
        for word, times in self.words.items():
            cells, _, word_signs = write_word(word, signs)
            total += len(cells) * times
            plain += len(write_word(word, [])[0]) * times
            for sign in word_signs:
                used[sign] += times
        lines = [f"{self.texts} texts, {total} cells, {plain - total} saved"]
        lines += [f"{s.text} {s.kind}: {used[s]} times" for s in signs]
        return lines

    def suggest(self, size, cell_count, signs):
        taken = {s.text for s in signs if s.kind == "any"}
        where = {}  # candidate text -> words that have it inside a group
        for word in self.words:
            for run in re.findall(r"[A-Za-z]+", word):
                for start, end, _, _ in groups(run):
                    for i in range(start, end - size + 1):
                        text = run[i:i + size].lower()
                        if text not in taken:
                            where.setdefault(text, set()).add(word)
        costs = {word: len(write_word(word, signs)[0]) for word in self.words}
        now = self.gaps + sum(costs[w] * t for w, t in self.words.items())
        best = None
        for text in sorted(where):
            extended = signs + [Sign(text, "any", ["1"] * cell_count)]
            value = now - sum((costs[w] - len(write_word(w, extended)[0])) * self.words[w]
                              for w in where[text])
            if value < now and (best is None or value < best[0]):
                best = (value, text)
        if best is None:
            return ["nothing to suggest"]
        return [f"suggest {best[1]}: {best[0]} cells instead of {now}"]


# ---------------------------------------------------------------- fields

def matches(pattern):
    compiled = re.compile(pattern)
    return lambda text: bool(compiled.fullmatch(text))


def number_in(low, high):
    return lambda text: bool(re.fullmatch(r"[0-9]+", text)) and low <= int(text) <= high


def is_cell(text):
    return bool(re.fullmatch(r"0|1?2?3?4?5?6?", text)) and text != ""


def is_sign_cell(text):
    return is_cell(text) and text != EMPTY


TEXT = matches(r"[a-z]{2,10}")
KIND = matches(r"any|word|begin|end|middle")
WORD = matches(r"[A-Za-z0-9,;:.!?'\-]+")
WIDTH = number_in(5, 40)

# command -> (checks of the leading fields, check of the rest, min rest, max rest)
FORMS = {
    "sign": ([TEXT, KIND], is_sign_cell, 1, 3),
    "forget": ([TEXT, KIND], None, 0, 0),
    "signs": ([], None, 0, 0),
    "cells": ([], WORD, 1, None),
    "parts": ([], WORD, 1, None),
    "page": ([WIDTH], WORD, 1, None),
    "slate": ([WIDTH], WORD, 1, None),
    "read": ([], is_cell, 1, None),
    "add": ([], WORD, 1, None),
    "usage": ([], None, 0, 0),
    "suggest": ([number_in(2, 6), number_in(1, 3)], None, 0, 0),
}


def checks_for(command, fields):
    """The check for every field, after testing the number of fields."""
    if command == "check":
        border = fields.index("=") if "=" in fields else None
        if border is None or border == 0 or border == len(fields) - 1:
            raise BrailleError("wrong number of fields")
        return [is_cell] * border + [lambda text: True] + [WORD] * (len(fields) - border - 1)
    if command not in FORMS:
        raise BrailleError(f"unknown command {command}")
    leading, rest, low, high = FORMS[command]
    extra = len(fields) - len(leading)
    if extra < low or (high is not None and extra > high):
        raise BrailleError("wrong number of fields")
    return leading + [rest] * extra


# ---------------------------------------------------------------- commands

class Braille:
    def __init__(self):
        self.signs = []
        self.collection = Collection()

    def find(self, text, kind):
        return next((s for s in self.signs if s.text == text and s.kind == kind), None)

    def run(self, command, fields):
        for text, check in zip(fields, checks_for(command, fields)):
            if not check(text):
                raise BrailleError(f"bad field {text}")
        return getattr(self, "do_" + command)(fields) or []

    def do_sign(self, fields):
        text, kind, cells = fields[0], fields[1], fields[2:]
        sign = self.find(text, kind)
        if sign:
            sign.cells = cells
        else:
            self.signs.append(Sign(text, kind, cells))

    def do_forget(self, fields):
        sign = self.find(*fields)
        if not sign:
            raise BrailleError("no such sign")
        self.signs.remove(sign)

    def do_signs(self, fields):
        return [" ".join([s.text, s.kind] + s.cells) for s in self.signs] or ["no signs"]

    def do_cells(self, words):
        cells = write_text(words, self.signs)
        return [f"{len(cells)} cells: {' '.join(cells)}"]

    def do_parts(self, words):
        return [f"{word}: {' '.join(write_word(word, self.signs)[1])}" for word in words]

    def do_page(self, fields):
        return dots(layout(fields[1:], int(fields[0]), self.signs))

    def do_slate(self, fields):
        width = int(fields[0])
        lines = layout(fields[1:], width, self.signs)
        return dots([[mirror(c) for c in reversed(line + [EMPTY] * (width - len(line)))]
                     for line in lines])

    def do_read(self, cells):
        return read_cells(cells, self.signs)

    def do_check(self, fields):
        border = fields.index("=")
        return [compare(fields[:border], write_text(fields[border + 1:], self.signs))]

    def do_add(self, words):
        self.collection.add(words)

    def do_usage(self, fields):
        return self.collection.usage(self.signs)

    def do_suggest(self, fields):
        return self.collection.suggest(int(fields[0]), int(fields[1]), self.signs)


def main():
    braille = Braille()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        fields = line.split()
        if not fields or fields[0].startswith("#"):
            continue
        try:
            for output in braille.run(fields[0], fields[1:]):
                print(output)
        except BrailleError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
