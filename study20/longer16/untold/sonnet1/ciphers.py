#!/usr/bin/env python3
"""Encrypt and decrypt texts with old ciphers, and break them.

Commands are read from stdin, results and errors are written to stdout.

Layout of this file:
    ciphers     the steps of a cipher, each with encrypt and decrypt
    analysis    coincidence, repeats and other statistics
    breaking    what is learned from texts, keys and break
    fitting     the fit command
    commands    checking fields, dispatching and printing
"""
import heapq
import re
import sys
from collections import Counter, namedtuple
from itertools import permutations

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}")
KEY_RE = re.compile(r"[A-Z]{1,20}")
NUMBER_RE = re.compile(r"[0-9]+")
AFFINE_FACTORS = [f for f in range(1, 26, 2) if f != 13]


class CommandError(Exception):
    pass


def to_numbers(text):
    return [ord(c) - 65 for c in text]


def to_text(numbers):
    return "".join(ALPHABET[n % 26] for n in numbers)


def unique_letters(letters):
    return "".join(dict.fromkeys(letters))


# ---------------------------------------------------------------- ciphers

def shift(text, amount):
    return to_text(x + amount for x in to_numbers(text))


def affine(text, factor, amount):
    return to_text(factor * x + amount for x in to_numbers(text))


def affine_back(text, factor, amount):
    inverse = pow(factor, -1, 26)
    return to_text(inverse * (x - amount) for x in to_numbers(text))


def mirror(text):
    return to_text(25 - x for x in to_numbers(text))


def swap_table(key):
    return unique_letters(key + ALPHABET)


def swap(text, key):
    return text.translate(str.maketrans(ALPHABET, swap_table(key)))


def swap_back(text, key):
    return text.translate(str.maketrans(swap_table(key), ALPHABET))


def vigenere(text, key, sign=1):
    shifts = to_numbers(key)
    return to_text(x + sign * shifts[i % len(shifts)]
                   for i, x in enumerate(to_numbers(text)))


def auto(text, key):
    return to_text(x + k for x, k in zip(to_numbers(text), to_numbers(key + text)))


def auto_back(text, key):
    stream = to_numbers(key)
    plain = []
    for i, x in enumerate(to_numbers(text)):
        plain.append((x - stream[i]) % 26)
        stream.append(plain[-1])
    return to_text(plain)


def turn(text, size):
    return "".join(text[i:i + size][::-1] for i in range(0, len(text), size))


def rails_order(length, rows):
    """The positions of the text in the order in which rails reads them."""
    cycle = 2 * rows - 2
    return sorted(range(length), key=lambda i: min(i % cycle, cycle - i % cycle))


def columns_order(length, key):
    columns = sorted(range(len(key)), key=lambda c: (key[c], c))
    return [i for c in columns for i in range(c, length, len(key))]


def transpose(text, order):
    return "".join(text[i] for i in order)


def transpose_back(text, order):
    result = [""] * len(text)
    for char, position in zip(text, order):
        result[position] = char
    return "".join(result)


def square_pairs(text):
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


def square(text, key, step):
    """The square cipher; step is 1 to encrypt and -1 to take it back."""
    table = unique_letters(key.replace("J", "I") + ALPHABET.replace("J", ""))
    result = []
    for a, b in square_pairs(text):
        row_a, col_a = divmod(table.index(a), 5)
        row_b, col_b = divmod(table.index(b), 5)
        if row_a == row_b:
            col_a, col_b = (col_a + step) % 5, (col_b + step) % 5
        elif col_a == col_b:
            row_a, row_b = (row_a + step) % 5, (row_b + step) % 5
        else:
            col_a, col_b = col_b, col_a
        result.append(table[5 * row_a + col_a] + table[5 * row_b + col_b])
    return "".join(result)


Wheel = namedtuple("Wheel", "order letter")


def wheels(text, starts, used, backwards=False):
    """Run the text through the wheels; used is a list of Wheel."""
    positions = to_numbers(starts)
    notches = [ord(w.letter) - 65 for w in used]
    tables = []
    for wheel in used:
        order = to_numbers(wheel.order)
        if backwards:
            inverse = [0] * 26
            for i, x in enumerate(order):
                inverse[x] = i
            order = inverse
        tables.append(order)
    path = range(len(used))
    if backwards:
        path = reversed(path)
    path = list(path)
    result = []
    for x in to_numbers(text):
        for i in path:
            x = (tables[i][(x + positions[i]) % 26] - positions[i]) % 26
        result.append(x)
        for i in range(len(used)):
            positions[i] = (positions[i] + 1) % 26
            if positions[i] != notches[i]:
                break
    return to_text(result)


Step = namedtuple("Step", "name args")

ENCRYPT = {
    "shift": shift,
    "affine": affine,
    "mirror": mirror,
    "swap": swap,
    "vigenere": vigenere,
    "auto": auto,
    "turn": turn,
    "rails": lambda t, n: transpose(t, rails_order(len(t), n)),
    "columns": lambda t, key: transpose(t, columns_order(len(t), key)),
    "square": lambda t, key: square(t, key, 1),
    "wheels": wheels,
}

DECRYPT = {
    "shift": lambda t, n: shift(t, -n),
    "affine": affine_back,
    "mirror": mirror,
    "swap": swap_back,
    "vigenere": lambda t, key: vigenere(t, key, -1),
    "auto": auto_back,
    "turn": turn,
    "rails": lambda t, n: transpose_back(t, rails_order(len(t), n)),
    "columns": lambda t, key: transpose_back(t, columns_order(len(t), key)),
    "square": lambda t, key: square(t, key, -1),
    "wheels": lambda t, starts, used: wheels(t, starts, used, backwards=True),
}


# ---------------------------------------------------------------- analysis

def coincidence(letters):
    """In units of 0.0001, rounded down."""
    total = len(letters)
    if total < 2:
        return 0
    same = sum(c * (c - 1) for c in Counter(letters).values())
    return same * 10000 // (total * (total - 1))


def index_values(text, longest):
    return [sum(coincidence(text[i::p]) for i in range(p)) // p
            for p in range(1, longest + 1)]


def repeated_groups(text, size):
    """Groups at more than one place: (group, places), in the order to print."""
    places = {}
    for i in range(len(text) - size + 1):
        places.setdefault(text[i:i + size], []).append(i + 1)
    repeated = [(g, p) for g, p in places.items() if len(p) > 1]
    repeated.sort(key=lambda item: (-len(item[1]), item[1][0]))
    return repeated


def best_distance(first, second):
    """(equal letters, distance) for the best way to lay first over second."""
    best = (-1, 0)
    for distance in range(len(second)):
        equal = sum(a == b for a, b in zip(first, second[distance:]))
        if equal > best[0]:
            best = (equal, distance)
    return best


# ---------------------------------------------------------------- breaking

class Language:
    """What has been learned from texts."""

    def __init__(self):
        self.letters = Counter()
        self.pairs = Counter()
        self.learned = False

    def learn(self, text):
        self.letters.update(text)
        self.pairs.update(a + b for a, b in zip(text, text[1:]))
        self.learned = True

    def score(self, text):
        pairs = self.pairs
        return sum(pairs[text[i:i + 2]] for i in range(len(text) - 1))

    def best_shift(self, group):
        counts = [self.letters[c] for c in ALPHABET]
        present = Counter(to_numbers(group))
        # max keeps the first, and so the smallest, of equal shifts.
        return max(range(26), key=lambda n: sum(
            c * counts[(x - n) % 26] for x, c in present.items()))

    def vigenere_key(self, text, length):
        return to_text(self.best_shift(text[i::length]) for i in range(length))

    def candidates(self, kind, text):
        """The keys that break tries, each a tuple of the step's arguments."""
        if kind == "shift":
            return [(n,) for n in range(26)]
        if kind in ("rails", "turn"):
            return [(n,) for n in range(2, 21)]
        if kind == "affine":
            return [(f, n) for f in AFFINE_FACTORS for n in range(26)]
        if kind == "columns":
            return [("".join(key),) for length in range(1, 6)
                    for key in permutations(ALPHABET[:length])]
        return [(self.vigenere_key(text, length),)
                for length in range(1, min(20, len(text)) + 1)]

    def break_simple(self, kind, text):
        """(arguments, score, text) of the best key."""
        best = None
        for args in self.candidates(kind, text):
            plain = DECRYPT[kind](text, *args)
            score = self.score(plain)
            if best is None or score > best[1]:
                best = (args, score, plain)
        return best

    def break_swap(self, text):
        """(table, score, text), found by exchanging letters while it helps."""
        present = Counter(text)
        by_text = sorted(ALPHABET, key=lambda c: (-present[c], c))
        by_language = sorted(ALPHABET, key=lambda c: (-self.letters[c], c))
        meaning = dict(zip(by_text, by_language))
        bigrams = list(Counter(zip(text, text[1:])).items())
        pairs = self.pairs

        def total():
            return sum(n * pairs[meaning[a] + meaning[b]] for (a, b), n in bigrams)

        score = total()
        changed = True
        while changed:
            changed = False
            for i, a in enumerate(ALPHABET):
                for b in ALPHABET[i + 1:]:
                    if a not in present and b not in present:
                        continue  # cannot change the score
                    meaning[a], meaning[b] = meaning[b], meaning[a]
                    new_score = total()
                    if new_score > score:
                        score, changed = new_score, True
                    else:
                        meaning[a], meaning[b] = meaning[b], meaning[a]
        cipher_of = {plain: cipher for cipher, plain in meaning.items()}
        table = "".join(cipher_of[c] for c in ALPHABET)
        return table, score, "".join(meaning[c] for c in text)


# ---------------------------------------------------------------- fitting

def pattern(word):
    """Which letters of the word are equal, as numbers by first occurrence."""
    seen = {}
    return tuple(seen.setdefault(c, len(seen)) for c in word)


def fit(keys, known_words, shown=5):
    """(first solutions in order, number of all solutions)."""
    by_pattern = {}
    for word in known_words:
        by_pattern.setdefault(pattern(word), []).append(word)
    unique = list(dict.fromkeys(keys))
    candidates = {key: sorted(by_pattern.get(pattern(key), [])) for key in unique}
    # Take keys with few candidates first, then those that share letters.
    order, covered, rest = [], set(), list(unique)
    while rest:
        key = min(rest, key=lambda k: (not covered & set(k), len(candidates[k]),
                                       -len(set(k) - covered)))
        rest.remove(key)
        order.append(key)
        covered |= set(key)

    meaning, used, chosen = {}, set(), {}
    best = []  # the smallest solutions so far, in order
    count = 0

    def search(depth):
        nonlocal count, best
        if depth == len(order):
            count += 1
            best = heapq.nsmallest(shown, best + [tuple(chosen[k] for k in keys)])
            return
        key = order[depth]
        for word in candidates[key]:
            added = []
            for cipher, plain in zip(key, word):
                if cipher in meaning:
                    if meaning[cipher] != plain:
                        break
                elif plain in used:
                    break
                else:
                    meaning[cipher] = plain
                    used.add(plain)
                    added.append(cipher)
            else:
                chosen[key] = word
                search(depth + 1)
            for cipher in added:
                used.discard(meaning.pop(cipher))

    search(0)
    return [" ".join(words) for words in best], count


# ---------------------------------------------------------------- commands

def name_field(field):
    return field if NAME_RE.fullmatch(field) else None


def key_field(field):
    return field if KEY_RE.fullmatch(field) else None


def number_field(low, high, allowed=None):
    def convert(field):
        if not NUMBER_RE.fullmatch(field):
            return None
        digits = field.lstrip("0") or "0"
        if len(digits) > 4 or not low <= int(digits) <= high:
            return None
        number = int(digits)
        return number if allowed is None or number in allowed else None
    return convert


def order_field(field):
    return field if len(field) == 26 and set(field) == set(ALPHABET) else None


def letter_field(field):
    return field if len(field) == 1 and field in ALPHABET else None


def starts_field(field):
    return field if len(field) <= 5 and KEY_RE.fullmatch(field) else None


def kind_field(field):
    kinds = ("shift", "affine", "rails", "turn", "columns", "vigenere", "swap")
    return field if field in kinds else None


def any_field(field):
    return field


Form = namedtuple("Form", "fields rest")  # rest: repeated any number of times, 1 or more


def form(*fields, rest=None):
    return Form(fields, rest)


COMMAND_FORMS = {
    "text": form(name_field, rest=any_field),
    "wheel": form(name_field, order_field, letter_field),
    "cipher": form(name_field),
    "lock": form(name_field, name_field, name_field),
    "open": form(name_field, name_field, name_field),
    "print": form(name_field),
    "same": form(name_field, name_field),
    "list": form(),
    "count": form(name_field),
    "index": form(name_field, number_field(1, 20)),
    "repeats": form(name_field, number_field(3, 10)),
    "slide": form(name_field, name_field),
    "learn": form(name_field),
    "forget": form(),
    "keys": form(name_field, number_field(1, 20)),
    "break": form(name_field, kind_field, name_field),
    "words": form(),
    "fit": form(rest=key_field),
}

STEP_FORMS = {
    "shift": form(number_field(0, 25)),
    "affine": form(number_field(1, 25, AFFINE_FACTORS), number_field(0, 25)),
    "mirror": form(),
    "swap": form(key_field),
    "vigenere": form(key_field),
    "auto": form(key_field),
    "turn": form(number_field(2, 20)),
    "rails": form(number_field(2, 20)),
    "columns": form(key_field),
    "square": form(key_field),
    "wheels": form(starts_field, rest=name_field),
}


def convert_fields(shape, fields):
    fixed = len(shape.fields)
    if shape.rest is None:
        if len(fields) != fixed:
            raise CommandError("wrong number of fields")
        converters = shape.fields
    else:
        if len(fields) <= fixed:
            raise CommandError("wrong number of fields")
        converters = shape.fields + (shape.rest,) * (len(fields) - fixed)
    values = []
    for convert, field in zip(converters, fields):
        value = convert(field)
        if value is None:
            raise CommandError("bad field " + field)
        values.append(value)
    return values


class Interpreter:
    BLOCK_COMMANDS = ("cipher", "words")

    def __init__(self, source):
        self.lines = [(number, text) for number, text in enumerate(source.split("\n"), 1)
                      if text.strip(" ") and not text.lstrip(" ").startswith("#")]
        self.position = 0
        self.texts = {}
        self.wheels = {}
        self.ciphers = {}
        self.words = set()
        self.language = Language()

    @staticmethod
    def error(number, message):
        print("line %d: %s" % (number, message))

    def run(self):
        while self.position < len(self.lines):
            number, text = self.lines[self.position]
            self.position += 1
            command, *fields = text.split()
            if command not in COMMAND_FORMS:
                self.error(number, "unknown command " + command)
                continue
            block = None
            if command in self.BLOCK_COMMANDS:
                block, ended = self.take_block()
            try:
                values = convert_fields(COMMAND_FORMS[command], fields)
                if block is not None:
                    if not ended:
                        raise CommandError(command + " without end")
                    values.append(block)
                getattr(self, "command_" + command)(*values)
            except CommandError as error:
                self.error(number, str(error))

    def take_block(self):
        block = []
        while self.position < len(self.lines):
            number, text = self.lines[self.position]
            self.position += 1
            if text.strip(" ") == "end":
                return block, True
            block.append((number, text))
        return block, False

    def text(self, name):
        if name not in self.texts:
            raise CommandError("no text " + name)
        return self.texts[name]

    def keep(self, name, text):
        self.texts[name] = text
        print("text %s: %d letters" % (name, len(text)))

    def trained_text(self, name):
        text = self.text(name)
        if not self.language.learned:
            raise CommandError("nothing learned yet")
        return text

    def command_text(self, name, *words):
        letters = "".join(c for c in "".join(words).upper() if c in ALPHABET)
        if not letters:
            raise CommandError("no letters")
        self.keep(name, letters)

    def command_wheel(self, name, order, letter):
        self.wheels[name] = Wheel(order, letter)

    def command_cipher(self, name, block):
        if not block:
            raise CommandError("cipher has no steps")
        steps, failed = [], False
        for number, line in block:
            try:
                steps.append(self.read_step(line))
            except CommandError as error:
                self.error(number, str(error))
                failed = True
        if not failed:
            self.ciphers[name] = steps

    def read_step(self, line):
        word, *fields = line.split()
        if word not in STEP_FORMS:
            raise CommandError("unknown step " + word)
        args = convert_fields(STEP_FORMS[word], fields)
        if word == "wheels":
            starts, names = args[0], args[1:]
            for name in names:
                if name not in self.wheels:
                    raise CommandError("no wheel " + name)
            if len(names) != len(starts):
                raise CommandError("%d wheels but %d letters" % (len(names), len(starts)))
            args = [starts, [self.wheels[n] for n in names]]
        return Step(word, args)

    def apply_cipher(self, name, cipher_name, text_name, table, reverse):
        if cipher_name not in self.ciphers:
            raise CommandError("no cipher " + cipher_name)
        text = self.text(text_name)
        steps = self.ciphers[cipher_name]
        for step in reversed(steps) if reverse else steps:
            text = table[step.name](text, *step.args)
        self.keep(name, text)

    def command_lock(self, name, cipher_name, text_name):
        self.apply_cipher(name, cipher_name, text_name, ENCRYPT, False)

    def command_open(self, name, cipher_name, text_name):
        self.apply_cipher(name, cipher_name, text_name, DECRYPT, True)

    def command_print(self, name):
        text = self.text(name)
        for start in range(0, len(text), 50):
            line = text[start:start + 50]
            groups = " ".join(line[i:i + 5] for i in range(0, len(line), 5))
            print("%4d %s" % (start + 1, groups))

    def command_same(self, first_name, second_name):
        first, second = self.text(first_name), self.text(second_name)
        if first == second:
            print("same text")
        else:
            equal = sum(a == b for a, b in zip(first, second))
            print("%d of %d letters are the same" % (equal, min(len(first), len(second))))

    def command_list(self):
        lines = ["text %s: %d letters" % (n, len(t)) for n, t in sorted(self.texts.items())]
        lines += ["wheel %s: %s %s" % (n, w.order, w.letter)
                  for n, w in sorted(self.wheels.items())]
        lines += ["cipher %s: %d steps" % (n, len(s)) for n, s in sorted(self.ciphers.items())]
        print("\n".join(lines) if lines else "nothing here")

    def command_count(self, name):
        text = self.text(name)
        ordered = sorted(Counter(text).items(), key=lambda item: (-item[1], item[0]))
        most = ordered[0][1]
        for letter, count in ordered:
            share = count * 1000 // len(text)
            percent = "%d.%d" % divmod(share, 10)
            bar = "*" * ((20 * count + most - 1) // most)
            print("%s %5d %5s%% %s" % (letter, count, percent, bar))
        missing = "".join(c for c in ALPHABET if c not in text)
        if missing:
            print("missing: " + missing)

    def command_index(self, name, longest):
        values = index_values(self.text(name), longest)
        for period, value in enumerate(values, 1):
            print("%2d %d.%04d" % ((period,) + divmod(value, 10000)))
        print("best %d" % (values.index(max(values)) + 1))

    def command_repeats(self, name, size):
        groups = repeated_groups(self.text(name), size)
        if not groups:
            print("no repeats")
            return
        for group, places in groups[:10]:
            print("%s at %s" % (group, ", ".join(map(str, places))))
        if len(groups) > 10:
            print("%d more" % (len(groups) - 10))
        gaps = [b - a for _, places in groups for a, b in zip(places, places[1:])]
        divides = [(sum(1 for g in gaps if g % d == 0), d) for d in range(2, 21)]
        divides.sort(reverse=True)
        print("%d gaps, %s" % (len(gaps), ", ".join(
            "%d divides %d" % (d, count) for count, d in divides[:3])))

    def command_slide(self, first_name, second_name):
        first, second = self.text(first_name), self.text(second_name)
        print("%d equal letters at distance %d" % best_distance(first, second))

    def command_learn(self, name):
        self.language.learn(self.text(name))

    def command_forget(self):
        self.language = Language()
        self.words = set()

    def command_keys(self, name, length):
        text = self.trained_text(name)
        if len(text) < length:
            raise CommandError("text %s is too short" % name)
        print("key " + self.language.vigenere_key(text, length))

    def command_break(self, name, kind, result_name):
        text = self.trained_text(name)
        if kind == "swap":
            table, score, plain = self.language.break_swap(text)
            values = [table]
        else:
            values, score, plain = self.language.break_simple(kind, text)
        print("%s %s, score %d" % (kind, " ".join(map(str, values)), score))
        self.keep(result_name, plain)

    def command_words(self, block):
        found, failed = [], False
        for number, line in block:
            words = line.split()
            bad = next((w for w in words if not KEY_RE.fullmatch(w)), None)
            if bad is not None:
                self.error(number, "bad word " + bad)
                failed = True
            found.extend(words)
        if not failed:
            self.words.update(found)
            print("%d words" % len(self.words))

    def command_fit(self, *keys):
        if not self.words:
            raise CommandError("no words")
        solutions, count = fit(keys, self.words)
        for line in solutions:
            print(line)
        print("%d solutions" % count)


def main():
    Interpreter(sys.stdin.read()).run()


if __name__ == "__main__":
    main()
