#!/usr/bin/env python3
"""Encrypt and decrypt texts with old ciphers, and break them.

Sections: letters, cipher steps, analysis, breaking, the word solver and
the command interpreter.
"""
import itertools
import re
import string
import sys
from collections import Counter

ALPHABET = string.ascii_uppercase
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
KEY_RE = re.compile(r"[A-Z]{1,20}\Z")
AFFINE_FACTORS = [f for f in range(1, 26, 2) if f != 13]
KINDS = ("shift", "affine", "rails", "turn", "columns", "vigenere", "swap")


class Error(Exception):
    """An error message without its line number."""


def code(letter):
    return ord(letter) - 65


def letter(number):
    return ALPHABET[number % 26]


# ------------------------------------------------------------- cipher steps
# Every step has apply(text) and undo(text) on strings of capital letters.

class Substitution:
    """Each letter is replaced by the letter at its place in a table."""

    def __init__(self, table):
        self.forward = str.maketrans(ALPHABET, table)
        self.backward = str.maketrans(table, ALPHABET)

    def apply(self, text):
        return text.translate(self.forward)

    def undo(self, text):
        return text.translate(self.backward)


def shift(n):
    return Substitution("".join(letter(x + n) for x in range(26)))


def affine(f, n):
    return Substitution("".join(letter(f * x + n) for x in range(26)))


def mirror():
    return Substitution(ALPHABET[::-1])


def key_table(key):
    return "".join(dict.fromkeys(key + ALPHABET))


class Vigenere:
    def __init__(self, key):
        self.key = [code(c) for c in key]

    def _run(self, text, sign):
        return "".join(
            letter(code(c) + sign * self.key[i % len(self.key)])
            for i, c in enumerate(text))

    def apply(self, text):
        return self._run(text, 1)

    def undo(self, text):
        return self._run(text, -1)


class Autokey:
    def __init__(self, key):
        self.key = key

    def apply(self, text):
        stream = self.key + text
        return "".join(letter(code(c) + code(k))
                       for c, k in zip(text, stream))

    def undo(self, text):
        stream = list(self.key)
        for i, c in enumerate(text):
            stream.append(letter(code(c) - code(stream[i])))
        return "".join(stream[len(self.key):])


class Transposition:
    """A step that only reorders; order(n) lists the source positions."""

    def __init__(self, order):
        self.order = order

    def apply(self, text):
        return "".join(text[i] for i in self.order(len(text)))

    def undo(self, text):
        result = [""] * len(text)
        for c, i in zip(text, self.order(len(text))):
            result[i] = c
        return "".join(result)


def turn(n):
    def order(length):
        return [i for start in range(0, length, n)
                for i in reversed(range(start, min(start + n, length)))]
    return Transposition(order)


def rails(n):
    period = 2 * n - 2

    def row(i):
        return min(i % period, period - i % period)
    return Transposition(lambda length: sorted(range(length), key=row))


def columns(key):
    width = len(key)
    return Transposition(lambda length: sorted(
        range(length), key=lambda i: (key[i % width], i % width, i)))


class Square:
    def __init__(self, key):
        self.square = key_table(key.replace("J", "I")).replace("J", "")

    def _pairs(self, text):
        text = text.replace("J", "I")
        i = 0
        while i < len(text):
            first = text[i]
            if i + 1 < len(text) and text[i + 1] != first:
                yield first, text[i + 1]
                i += 2
            else:
                yield first, "Q" if first == "X" else "X"
                i += 1

    def _run(self, text, step):
        square = self.square
        result = []
        for a, b in self._pairs(text):
            row_a, col_a = divmod(square.index(a), 5)
            row_b, col_b = divmod(square.index(b), 5)
            if row_a == row_b:
                col_a, col_b = (col_a + step) % 5, (col_b + step) % 5
            elif col_a == col_b:
                row_a, row_b = (row_a + step) % 5, (row_b + step) % 5
            else:
                col_a, col_b = col_b, col_a
            result += [square[5 * row_a + col_a], square[5 * row_b + col_b]]
        return "".join(result)

    def apply(self, text):
        return self._run(text, 1)

    def undo(self, text):
        return self._run(text, -1)


class Wheels:
    def __init__(self, starts, wheels):
        """wheels is a list of (order, notch letter)."""
        self.starts = [code(c) for c in starts]
        self.notches = [code(notch) for _, notch in wheels]
        self.forward = [[code(c) for c in order] for order, _ in wheels]
        self.backward = [[order.index(c) for c in ALPHABET]
                         for order, _ in wheels]

    def _run(self, text, tables, indexes):
        positions = list(self.starts)
        result = []
        for c in text:
            x = code(c)
            for w in indexes:
                p = positions[w]
                x = (tables[w][(x + p) % 26] - p) % 26
            result.append(ALPHABET[x])
            for w in range(len(positions)):
                positions[w] = (positions[w] + 1) % 26
                if positions[w] != self.notches[w]:
                    break
        return "".join(result)

    def apply(self, text):
        return self._run(text, self.forward, range(len(self.starts)))

    def undo(self, text):
        return self._run(text, self.backward,
                         range(len(self.starts) - 1, -1, -1))


# ----------------------------------------------------------------- analysis

def coincidence(text):
    """In units of 0.0001, rounded down."""
    length = len(text)
    if length < 2:
        return 0
    total = sum(c * (c - 1) for c in Counter(text).values())
    return total * 10000 // (length * (length - 1))


def count_lines(text):
    counts = Counter(text)
    ordered = sorted(counts, key=lambda c: (-counts[c], c))
    top = counts[ordered[0]]
    for c in ordered:
        tenths = counts[c] * 1000 // len(text)
        share = "%d.%d" % divmod(tenths, 10)
        bar = "*" * ((20 * counts[c] + top - 1) // top)
        yield "%s %5d %5s%% %s" % (c, counts[c], share, bar)
    missing = "".join(c for c in ALPHABET if c not in counts)
    if missing:
        yield "missing: " + missing


def repeat_lines(text, size):
    places = {}
    for i in range(len(text) - size + 1):
        places.setdefault(text[i:i + size], []).append(i + 1)
    groups = sorted(((g, p) for g, p in places.items() if len(p) > 1),
                    key=lambda item: (-len(item[1]), item[1][0]))
    if not groups:
        yield "no repeats"
        return
    for group, found in groups[:10]:
        yield "%s at %s" % (group, ", ".join(map(str, found)))
    if len(groups) > 10:
        yield "%d more" % (len(groups) - 10)
    gaps = [b - a for _, found in groups for a, b in zip(found, found[1:])]
    divided = [(sum(gap % d == 0 for gap in gaps), d) for d in range(2, 21)]
    best = sorted(divided, reverse=True)[:3]
    yield "%d gaps, %s" % (len(gaps), ", ".join(
        "%d divides %d" % (d, count) for count, d in best))


def best_slide(first, second):
    """Return (equal letters, distance)."""
    scores = [(sum(a == b for a, b in zip(first, second[d:])), d)
              for d in range(len(second))]
    return max(scores, key=lambda item: (item[0], -item[1]))


# ----------------------------------------------------------------- breaking

class Language:
    """What was learned: counts of letters and of pairs of letters."""

    def __init__(self):
        self.letters = Counter()
        self.pairs = Counter()

    def learn(self, text):
        self.letters.update(text)
        self.pairs.update(map("".join, zip(text, text[1:])))

    def score(self, text):
        pairs = self.pairs
        return sum(pairs[a + b] for a, b in zip(text, text[1:]))

    def best_shift(self, text):
        counts = Counter(text)

        def score(n):
            return sum(count * self.letters[letter(code(c) - n)]
                       for c, count in counts.items())
        return max(range(26), key=score)  # max keeps the smallest

    def find_key(self, text, length):
        return "".join(letter(self.best_shift(text[i::length]))
                       for i in range(length))


def candidates(language, kind, text):
    """All (values, step) to try for one kind of cipher."""
    if kind == "shift":
        for n in range(26):
            yield str(n), shift(n)
    elif kind == "affine":
        for f in AFFINE_FACTORS:
            for n in range(26):
                yield "%d %d" % (f, n), affine(f, n)
    elif kind in ("rails", "turn"):
        make = rails if kind == "rails" else turn
        for n in range(2, 21):
            yield str(n), make(n)
    elif kind == "columns":
        for length in range(1, 6):
            for parts in itertools.permutations(ALPHABET[:length]):
                key = "".join(parts)
                yield key, columns(key)
    else:
        for length in range(1, min(20, len(text)) + 1):
            key = language.find_key(text, length)
            yield key, Vigenere(key)


def break_swap(language, text):
    """Return (table, plain text, score)."""
    counts = Counter(text)
    cipher_order = sorted(ALPHABET, key=lambda c: (-counts[c], c))
    plain_order = sorted(ALPHABET, key=lambda c: (-language.letters[c], c))
    meaning = [0] * 26  # meaning[cipher letter] = plain letter
    for c, p in zip(cipher_order, plain_order):
        meaning[code(c)] = code(p)
    learned = [[language.pairs[a + b] for b in ALPHABET] for a in ALPHABET]
    found = [(code(a), code(b), n)
             for (a, b), n in Counter(zip(text, text[1:])).items()]

    def score():
        return sum(n * learned[meaning[a]][meaning[b]] for a, b, n in found)

    best = score()
    changed = True
    while changed:
        changed = False
        for a, b in itertools.combinations(range(26), 2):
            meaning[a], meaning[b] = meaning[b], meaning[a]
            new = score()
            if new > best:
                best, changed = new, True
            else:
                meaning[a], meaning[b] = meaning[b], meaning[a]
    table = "".join(letter(meaning.index(p)) for p in range(26))
    return table, Substitution(table).undo(text), best


# -------------------------------------------------------------- word solver

class Solver:
    """All ways to read the keys as known words under one unknown swap."""

    def __init__(self, keys, words):
        self.keys = keys
        by_pattern = {}
        for word in sorted(words):
            by_pattern.setdefault(self.pattern(word), []).append(word)
        self.choices = [by_pattern.get(self.pattern(k), []) for k in keys]
        # The letters that still matter from each key on.
        self.later = [sorted(set("".join(keys[i:])))
                      for i in range(len(keys) + 1)]
        self.memo = {}

    @staticmethod
    def pattern(word):
        return tuple(word.index(c) for c in word)

    def extend(self, key, word, mapping):
        """The mapping with key -> word added, or None if impossible."""
        new = dict(mapping)
        used = set(mapping.values())
        for a, b in zip(key, word):
            if a in new:
                if new[a] != b:
                    return None
            elif b in used:
                return None
            else:
                new[a] = b
                used.add(b)
        return new

    def options(self, index, mapping):
        for word in self.choices[index]:
            new = self.extend(self.keys[index], word, mapping)
            if new is not None:
                yield word, new

    def count(self, index, mapping):
        if index == len(self.keys):
            return 1
        state = (index, tuple(mapping.get(c) for c in self.later[index]),
                 frozenset(mapping.values()))
        if state not in self.memo:
            self.memo[state] = sum(self.count(index + 1, new)
                                   for _, new in self.options(index, mapping))
        return self.memo[state]

    def solutions(self, index=0, mapping=None):
        """In ASCII order of the lines of words."""
        mapping = mapping or {}
        if index == len(self.keys):
            yield []
            return
        for word, new in self.options(index, mapping):
            if self.count(index + 1, new):
                for rest in self.solutions(index + 1, new):
                    yield [word] + rest


# -------------------------------------------------------------- field checks

def matching(pattern):
    def check(field):
        if not pattern.match(field):
            raise Error("bad field " + field)
        return field
    return check


def number(low, high):
    def check(field):
        if not re.match(r"[0-9]+\Z", field) or not low <= int(field) <= high:
            raise Error("bad field " + field)
        return int(field)
    return check


def anything(field):
    return field


def order_field(field):
    if sorted(field) != list(ALPHABET):
        raise Error("bad field " + field)
    return field


def kind_field(field):
    if field not in KINDS:
        raise Error("bad field " + field)
    return field


name = matching(NAME_RE)
key_field = matching(KEY_RE)
one_letter = matching(re.compile(r"[A-Z]\Z"))
start_letters = matching(re.compile(r"[A-Z]{1,5}\Z"))


def parse_fields(fields, checks, rest=None):
    """Check fields; rest is the check for one or more further fields."""
    enough = len(fields) > len(checks) if rest else len(fields) == len(checks)
    if not enough:
        raise Error("wrong number of fields")
    all_checks = checks + [rest] * (len(fields) - len(checks))
    return [check(field) for check, field in zip(all_checks, fields)]


# command -> (checks of the fields, check of further fields)
COMMANDS = {
    "text": ([name], anything),
    "wheel": ([name, order_field, one_letter], None),
    "cipher": ([name], None),
    "lock": ([name, name, name], None),
    "open": ([name, name, name], None),
    "print": ([name], None),
    "same": ([name, name], None),
    "list": ([], None),
    "count": ([name], None),
    "index": ([name, number(1, 20)], None),
    "repeats": ([name, number(3, 10)], None),
    "slide": ([name, name], None),
    "learn": ([name], None),
    "forget": ([], None),
    "keys": ([name, number(1, 20)], None),
    "break": ([name, kind_field, name], None),
    "words": ([], None),
    "fit": ([], key_field),
}

STEPS = {
    "shift": ([number(0, 25)], None, shift),
    "affine": ([None, number(0, 25)], None, affine),
    "mirror": ([], None, mirror),
    "swap": ([key_field], None, lambda key: Substitution(key_table(key))),
    "vigenere": ([key_field], None, Vigenere),
    "auto": ([key_field], None, Autokey),
    "turn": ([number(2, 20)], None, turn),
    "rails": ([number(2, 20)], None, rails),
    "columns": ([key_field], None, columns),
    "square": ([key_field], None, Square),
    "wheels": ([start_letters], name, None),
}


def factor(field):
    value = number(1, 25)(field)
    if value not in AFFINE_FACTORS:
        raise Error("bad field " + field)
    return value


STEPS["affine"][0][0] = factor


# -------------------------------------------------------------- interpreter

class Interpreter:
    BLOCKS = ("cipher", "words")

    def __init__(self):
        self.output = []
        self.texts = {}
        self.wheels = {}
        self.ciphers = {}
        self.language = Language()
        self.words = set()

    def error(self, line_number, message):
        self.output.append("line %d: %s" % (line_number, message))

    def run(self, source):
        lines = iter([
            (n, text.split()) for n, text
            in enumerate(source.split("\n"), 1)
            if text.strip() and not text.strip().startswith("#")
        ])
        for line_number, parts in lines:
            command, fields = parts[0], parts[1:]
            block, ended = [], True
            if command in self.BLOCKS:
                ended = False
                for entry in lines:
                    if entry[1] == ["end"]:
                        ended = True
                        break
                    block.append(entry)
            try:
                if command not in COMMANDS:
                    raise Error("unknown command " + command)
                args = parse_fields(fields, *COMMANDS[command])
                if command in self.BLOCKS:
                    if not ended:
                        raise Error(command + " without end")
                    args.append(block)
                getattr(self, "do_" + command)(*args)
            except Error as error:
                self.error(line_number, str(error))

    def text(self, text_name):
        if text_name not in self.texts:
            raise Error("no text " + text_name)
        return self.texts[text_name]

    def keep(self, text_name, text):
        self.texts[text_name] = text
        self.output.append("text %s: %d letters" % (text_name, len(text)))

    def require_learned(self):
        if not self.language.letters:
            raise Error("nothing learned yet")

    # --- definitions

    def do_text(self, text_name, *words):
        text = re.sub(r"[^A-Z]", "", " ".join(words).upper())
        if not text:
            raise Error("no letters")
        self.keep(text_name, text)

    def do_wheel(self, wheel_name, order, notch):
        self.wheels[wheel_name] = (order, notch)

    def do_cipher(self, cipher_name, block):
        if not block:
            raise Error("cipher has no steps")
        steps = []
        failed = False
        for line_number, parts in block:
            try:
                steps.append(self.make_step(parts[0], parts[1:]))
            except Error as error:
                self.error(line_number, str(error))
                failed = True
        if not failed:
            self.ciphers[cipher_name] = steps

    def make_step(self, word, fields):
        if word not in STEPS:
            raise Error("unknown step " + word)
        checks, rest, make = STEPS[word]
        args = parse_fields(fields, checks, rest)
        if word != "wheels":
            return make(*args)
        starts, names = args[0], args[1:]
        for wheel_name in names:
            if wheel_name not in self.wheels:
                raise Error("no wheel " + wheel_name)
        if len(starts) != len(names):
            raise Error("%d wheels but %d letters" % (len(names), len(starts)))
        return Wheels(starts, [self.wheels[n] for n in names])

    def do_words(self, block):
        found = []
        failed = False
        for line_number, parts in block:
            bad = next((w for w in parts if not KEY_RE.match(w)), None)
            if bad is None:
                found += parts
            else:
                self.error(line_number, "bad word " + bad)
                failed = True
        if not failed:
            self.words.update(found)
            self.output.append("%d words" % len(self.words))

    # --- using ciphers

    def cipher_and_text(self, cipher_name, text_name):
        if cipher_name not in self.ciphers:
            raise Error("no cipher " + cipher_name)
        return self.ciphers[cipher_name], self.text(text_name)

    def do_lock(self, new_name, cipher_name, text_name):
        steps, text = self.cipher_and_text(cipher_name, text_name)
        for step in steps:
            text = step.apply(text)
        self.keep(new_name, text)

    def do_open(self, new_name, cipher_name, text_name):
        steps, text = self.cipher_and_text(cipher_name, text_name)
        for step in reversed(steps):
            text = step.undo(text)
        self.keep(new_name, text)

    # --- looking at texts

    def do_print(self, text_name):
        text = self.text(text_name)
        for start in range(0, len(text), 50):
            line = text[start:start + 50]
            groups = [line[i:i + 5] for i in range(0, len(line), 5)]
            self.output.append("%4d %s" % (start + 1, " ".join(groups)))

    def do_same(self, first_name, second_name):
        first, second = self.text(first_name), self.text(second_name)
        if first == second:
            self.output.append("same text")
        else:
            equal = sum(a == b for a, b in zip(first, second))
            self.output.append("%d of %d letters are the same"
                               % (equal, min(len(first), len(second))))

    def do_list(self):
        lines = ["text %s: %d letters" % (n, len(t))
                 for n, t in sorted(self.texts.items())]
        lines += ["wheel %s: %s %s" % (n, *w)
                  for n, w in sorted(self.wheels.items())]
        lines += ["cipher %s: %d steps" % (n, len(c))
                  for n, c in sorted(self.ciphers.items())]
        self.output.extend(lines or ["nothing here"])

    def do_count(self, text_name):
        self.output.extend(count_lines(self.text(text_name)))

    def do_index(self, text_name, longest):
        text = self.text(text_name)
        values = []
        for period in range(1, longest + 1):
            total = sum(coincidence(text[i::period]) for i in range(period))
            values.append(total // period)
            self.output.append("%2d %d.%04d"
                               % (period, *divmod(values[-1], 10000)))
        self.output.append("best %d" % (values.index(max(values)) + 1))

    def do_repeats(self, text_name, size):
        self.output.extend(repeat_lines(self.text(text_name), size))

    def do_slide(self, first_name, second_name):
        first, second = self.text(first_name), self.text(second_name)
        self.output.append("%d equal letters at distance %d"
                           % best_slide(first, second))

    # --- learning and breaking

    def do_learn(self, text_name):
        self.language.learn(self.text(text_name))

    def do_forget(self):
        self.language = Language()
        self.words = set()

    def do_keys(self, text_name, length):
        text = self.text(text_name)
        self.require_learned()
        if len(text) < length:
            raise Error("text %s is too short" % text_name)
        self.output.append("key " + self.language.find_key(text, length))

    def do_break(self, text_name, kind, new_name):
        text = self.text(text_name)
        self.require_learned()
        if kind == "swap":
            values, plain, score = break_swap(self.language, text)
        else:
            score = -1
            for tried, step in candidates(self.language, kind, text):
                result = step.undo(text)
                result_score = self.language.score(result)
                if result_score > score:
                    values, plain, score = tried, result, result_score
        self.output.append("%s %s, score %d" % (kind, values, score))
        self.keep(new_name, plain)

    def do_fit(self, *keys):
        if not self.words:
            raise Error("no words")
        solver = Solver(keys, self.words)
        for words in itertools.islice(solver.solutions(), 5):
            self.output.append(" ".join(words))
        self.output.append("%d solutions" % solver.count(0, {}))


def main():
    sys.setrecursionlimit(10000)
    interpreter = Interpreter()
    interpreter.run(sys.stdin.read())
    for line in interpreter.output:
        print(line.rstrip(" "))


if __name__ == "__main__":
    main()
