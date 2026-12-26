"""Encrypt and decrypt texts with old ciphers, and break them.

Commands are read from standard input, one per line; the answers are printed.
Texts are strings of the letters A-Z. Every step of a cipher is an object with
the methods lock(text) and open(text), the second one taking back the first.
"""

import re
import sys
from collections import Counter
from itertools import permutations
from string import ascii_uppercase as ALPHABET

GROUPS_PER_LINE = 10
GROUP_LENGTH = 5
BAR_LENGTH = 20
REPEATS_SHOWN = 10
SOLUTIONS_SHOWN = 5
LONGEST_KEY = 20
LONGEST_COLUMNS_KEY = 5
UNIT = 10000            # coincidences are whole numbers of 1/UNIT


class CommandError(Exception):
    """A command failed; the text is the message to print."""


# ---------------------------------------------------------------- fields

def matching(pattern):
    def parse(text):
        if not re.fullmatch(pattern, text):
            raise ValueError(text)
        return text
    return parse


name = matching(r"[a-z][a-z0-9]{0,11}")
key = matching(r"[A-Z]{1,20}")
letter = matching(r"[A-Z]")
wheel_letters = matching(r"[A-Z]{1,5}")
any_word = matching(r".+")


def order(text):
    if sorted(text) != list(ALPHABET):
        raise ValueError(text)
    return text


def number(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def affine_factor(text):
    factor = number(1, 25)(text)
    if factor not in AFFINE_FACTORS:
        raise ValueError(text)
    return factor


def choice(*words):
    def parse(text):
        if text not in words:
            raise ValueError(text)
        return text
    return parse


def parse_fields(words, parsers, rest=None):
    """Check the fields; `rest` is for one or more further ones, as a list."""
    fixed = len(parsers)
    if len(words) < fixed or (len(words) > fixed) != bool(rest):
        raise CommandError("wrong number of fields")
    values = []
    for parser, word in zip(parsers + (rest,) * (len(words) - fixed), words):
        try:
            values.append(parser(word))
        except ValueError:
            raise CommandError(f"bad field {word}") from None
    return values[:fixed] + [values[fixed:]] if rest else values


# ---------------------------------------------------------------- letters

AFFINE_FACTORS = [f for f in range(1, 26, 2) if f != 13]


def numbers(text):
    return [ord(c) - 65 for c in text]


def letters(values):
    return "".join([ALPHABET[value % 26] for value in values])


def key_table(word):
    """The letters of the word, each one once, then all others."""
    return "".join(dict.fromkeys(word + ALPHABET))


def split_groups(text, size):
    return [text[i:i + size] for i in range(0, len(text), size)]


# ---------------------------------------------------------------- steps

class Substitution:
    """Replaces every letter by the one at its place in a table."""

    def __init__(self, table):
        self.lock_table = str.maketrans(ALPHABET, table)
        self.open_table = str.maketrans(table, ALPHABET)

    def lock(self, text):
        return text.translate(self.lock_table)

    def open(self, text):
        return text.translate(self.open_table)


class Affine(Substitution):
    def __init__(self, factor, shift):
        super().__init__(letters(factor * x + shift for x in range(26)))


class Shift(Affine):
    def __init__(self, shift):
        super().__init__(1, shift)


class Mirror(Substitution):
    def __init__(self):
        super().__init__(ALPHABET[::-1])


class Swap(Substitution):
    def __init__(self, word):
        super().__init__(key_table(word))


class Vigenere:
    def __init__(self, word):
        self.shifts = numbers(word)

    def lock(self, text):
        return self._add(text, 1)

    def open(self, text):
        return self._add(text, -1)

    def _add(self, text, sign):
        shifts = self.shifts
        return letters(x + sign * shifts[i % len(shifts)]
                       for i, x in enumerate(numbers(text)))


class Auto:
    def __init__(self, word):
        self.start = numbers(word)

    def lock(self, text):
        plain = numbers(text)
        return letters(x + k for x, k in zip(plain, self.start + plain))

    def open(self, text):
        shifts = list(self.start)
        for i, x in enumerate(numbers(text)):
            shifts.append((x - shifts[i]) % 26)
        return letters(shifts[len(self.start):])


class Transposition:
    """Reads the letters in another order, which depends on the length."""

    def reading_order(self, length):
        raise NotImplementedError

    def lock(self, text):
        return "".join([text[i] for i in self.reading_order(len(text))])

    def open(self, text):
        result = [""] * len(text)
        for c, i in zip(text, self.reading_order(len(text))):
            result[i] = c
        return "".join(result)


class Turn(Transposition):
    def __init__(self, size):
        self.size = size

    def reading_order(self, length):
        groups = split_groups(range(length), self.size)
        return [i for group in groups for i in reversed(group)]


class Rails(Transposition):
    def __init__(self, rows):
        self.rows = rows

    def reading_order(self, length):
        period = 2 * (self.rows - 1)

        def row(i):
            return min(i % period, period - i % period)

        return sorted(range(length), key=row)


class Columns(Transposition):
    def __init__(self, word):
        self.word = word

    def reading_order(self, length):
        width = len(self.word)
        columns = sorted(range(width), key=self.word.__getitem__)
        return [i for column in columns for i in range(column, length, width)]


class Square:
    SIZE = 5

    def __init__(self, word):
        self.table = key_table(word.replace("J", "I")).replace("J", "")

    def lock(self, text):
        return self._replace(text, 1)

    def open(self, text):
        return self._replace(text, -1)

    @staticmethod
    def _pairs(text):
        position = 0
        while position < len(text):
            pair = text[position:position + 2]
            if len(pair) == 2 and pair[0] != pair[1]:
                position += 2
            else:
                pair = pair[0] + ("Q" if pair[0] == "X" else "X")
                position += 1
            yield pair

    def _replace(self, text, step):
        size = self.SIZE
        result = []
        for pair in self._pairs(text.replace("J", "I")):
            (row1, column1), (row2, column2) = (
                divmod(self.table.index(c), size) for c in pair)
            if row1 == row2:
                column1 = (column1 + step) % size
                column2 = (column2 + step) % size
            elif column1 == column2:
                row1 = (row1 + step) % size
                row2 = (row2 + step) % size
            else:
                column1, column2 = column2, column1
            result.append(self.table[row1 * size + column1])
            result.append(self.table[row2 * size + column2])
        return "".join(result)


class Wheel:
    def __init__(self, order_text, turn_letter):
        self.order_text = order_text
        self.turn_letter = turn_letter
        self.forward = numbers(order_text)
        self.backward = [self.forward.index(x) for x in range(26)]
        self.turn_position = ALPHABET.index(turn_letter)


class Wheels:
    def __init__(self, start, wheels):
        self.start = numbers(start)
        self.wheels = wheels

    def lock(self, text):
        return self._replace(text, [w.forward for w in self.wheels], 1)

    def open(self, text):
        return self._replace(text, [w.backward for w in self.wheels], -1)

    def _replace(self, text, tables, direction):
        positions = list(self.start)
        path = list(enumerate(tables))[::direction]
        result = []
        for x in numbers(text):
            for i, table in path:
                x = (table[(x + positions[i]) % 26] - positions[i]) % 26
            result.append(x)
            self._advance(positions)
        return letters(result)

    def _advance(self, positions):
        for i, wheel in enumerate(self.wheels):
            positions[i] = (positions[i] + 1) % 26
            if positions[i] != wheel.turn_position:
                break


# The class and the fields of every step; wheels are looked up separately.
STEPS = {
    "shift": (Shift, (number(0, 25),)),
    "affine": (Affine, (affine_factor, number(0, 25))),
    "mirror": (Mirror, ()),
    "swap": (Swap, (key,)),
    "vigenere": (Vigenere, (key,)),
    "auto": (Auto, (key,)),
    "turn": (Turn, (number(2, 20),)),
    "rails": (Rails, (number(2, 20),)),
    "columns": (Columns, (key,)),
    "square": (Square, (key,)),
}


def read_step(words, wheels):
    """Make a step from its line; `wheels` are the known ones by name."""
    word, *fields = words
    if word == "wheels":
        start, names = parse_fields(fields, (wheel_letters,), rest=name)
        for wheel_name in names:
            if wheel_name not in wheels:
                raise CommandError(f"no wheel {wheel_name}")
        if len(names) != len(start):
            raise CommandError(
                f"{len(names)} wheels but {len(start)} letters")
        return Wheels(start, [wheels[wheel_name] for wheel_name in names])
    if word not in STEPS:
        raise CommandError(f"unknown step {word}")
    step_class, parsers = STEPS[word]
    return step_class(*parse_fields(fields, parsers))


# ---------------------------------------------------------------- statistics

def coincidence(text):
    length = len(text)
    if length < 2:
        return 0
    same = sum(c * (c - 1) for c in Counter(text).values())
    return same * UNIT // (length * (length - 1))


def mean_coincidence(text, period):
    return sum(coincidence(text[i::period]) for i in range(period)) // period


def find_repeats(text, size):
    """All groups at more than one place: (group, places from 1), sorted."""
    places = {}
    for i in range(len(text) - size + 1):
        places.setdefault(text[i:i + size], []).append(i + 1)
    repeats = [item for item in places.items() if len(item[1]) > 1]
    repeats.sort(key=lambda item: (-len(item[1]), item[1][0]))
    return repeats


def best_distance(first, second):
    """The distance with the most equal letters, and how many there are."""
    counts = [sum(map(str.__eq__, first, second[distance:]))
              for distance in range(len(second))]
    most = max(counts)
    return most, counts.index(most)


def by_frequency(counts):
    """The alphabet, the letters with the highest counts first."""
    return sorted(ALPHABET, key=lambda c: (-counts[c], c))


# ---------------------------------------------------------------- breaking

class Language:
    """What was learned about the letters and pairs of a language."""

    def __init__(self):
        self.letters = Counter()
        self.pairs = Counter()

    def learn(self, text):
        self.letters.update(text)
        self.pairs.update(map("".join, zip(text, text[1:])))

    def score(self, text):
        pairs = self.pairs
        return sum([pairs[a + b] for a, b in zip(text, text[1:])])

    def best_shift(self, text):
        """The letter that stands for the best shift."""
        counts = Counter(text)

        def score(shift):
            return sum(n * self.letters[ALPHABET[(ord(c) - 65 - shift) % 26]]
                       for c, n in counts.items())

        return ALPHABET[max(range(26), key=score)]

    def find_key(self, text, length):
        return "".join(self.best_shift(text[i::length])
                       for i in range(length))


def candidate_values(kind, text, language):
    """The values to try for the step of this kind, in order."""
    if kind == "shift":
        return [(n,) for n in range(26)]
    if kind in ("rails", "turn"):
        return [(n,) for n in range(2, 21)]
    if kind == "affine":
        return [(f, n) for f in AFFINE_FACTORS for n in range(26)]
    if kind == "columns":
        return [("".join(word),) for size in range(1, LONGEST_COLUMNS_KEY + 1)
                for word in permutations(ALPHABET[:size])]
    longest = min(LONGEST_KEY, len(text))
    return [(language.find_key(text, n),) for n in range(1, longest + 1)]


def break_by_trying(kind, text, language):
    """The values, score and text of the best step of this kind."""
    step_class, _ = STEPS[kind]
    best = None
    for values in candidate_values(kind, text, language):
        opened = step_class(*values).open(text)
        score = language.score(opened)
        if best is None or score > best[1]:
            best = (values, score, opened)
    return best


def break_swap(text, language):
    """Improve a guess by exchanging letters; the result is as above."""
    meaning = dict(zip(by_frequency(Counter(text)),
                       by_frequency(language.letters)))
    text_pairs = list(Counter(zip(text, text[1:])).items())
    known = language.pairs

    def score_now():
        return sum([n * known[meaning[a] + meaning[b]]
                    for (a, b), n in text_pairs])

    score = score_now()
    improved = True
    while improved:
        improved = False
        for i, a in enumerate(ALPHABET):
            for b in ALPHABET[i + 1:]:
                meaning[a], meaning[b] = meaning[b], meaning[a]
                new_score = score_now()
                if new_score > score:
                    score = new_score
                    improved = True
                else:
                    meaning[a], meaning[b] = meaning[b], meaning[a]
    table = "".join(sorted(ALPHABET, key=meaning.get))
    return (table,), score, Swap(table).open(text)


class WordFitter:
    """Finds the known words for which some encrypted words can stand."""

    def __init__(self, keys, words):
        self.keys = keys
        self.words = words
        self.count = 0
        self.first_lines = []

    def solve(self):
        candidates = {word: [w for w in self.words if len(w) == len(word)]
                      for word in self.keys}
        self._search(candidates, {}, {})
        return self.count, self.first_lines

    @staticmethod
    def _fits(encrypted, word, meaning, used):
        """Can the word stand here, with what is known about the letters?

        `meaning` leads from encrypted to plain letters, `used` back.
        """
        new_meaning = {}
        new_used = {}
        for a, b in zip(encrypted, word):
            if (meaning.get(a) or new_meaning.setdefault(a, b)) != b:
                return False
            if (used.get(b) or new_used.setdefault(b, a)) != a:
                return False
        return True

    def _search(self, candidates, meaning, used, chosen=None):
        """Choose words for all keys in `candidates`, which are still open."""
        chosen = chosen or {}
        fitting = {}
        for encrypted, words in candidates.items():
            fitting[encrypted] = [
                w for w in words if self._fits(encrypted, w, meaning, used)]
            if not fitting[encrypted]:
                return
        encrypted = min(fitting, key=lambda k: len(fitting[k]))
        words = fitting.pop(encrypted)
        if not fitting:
            # Only this key was open, so every fitting word is a solution.
            self.count += len(words)
            for word in sorted(words)[:SOLUTIONS_SHOWN]:
                self._keep_line({**chosen, encrypted: word})
            return
        for word in words:
            self._search(fitting,
                         {**meaning, **dict(zip(encrypted, word))},
                         {**used, **dict(zip(word, encrypted))},
                         {**chosen, encrypted: word})

    def _keep_line(self, chosen):
        line = " ".join(chosen[word] for word in self.keys)
        self.first_lines = sorted(self.first_lines + [line])[:SOLUTIONS_SHOWN]


# ---------------------------------------------------------------- commands

class Console:
    """The commands; the ones with a block get its lines as last argument."""

    BLOCK_COMMANDS = ("cipher", "words")

    def __init__(self):
        self.output = []
        self.texts = {}
        self.wheels = {}
        self.ciphers = {}
        self.language = Language()
        self.words = set()
        kind = choice("shift", "affine", "rails", "turn", "columns",
                      "vigenere", "swap")
        # word -> handler, fields, and what all further fields are
        self.commands = {
            "text": (self.text, (name,), any_word),
            "wheel": (self.wheel, (name, order, letter), None),
            "cipher": (self.cipher, (name,), None),
            "lock": (self.lock, (name, name, name), None),
            "open": (self.open, (name, name, name), None),
            "print": (self.print_text, (name,), None),
            "same": (self.same, (name, name), None),
            "list": (self.list, (), None),
            "count": (self.count, (name,), None),
            "index": (self.index, (name, number(1, 20)), None),
            "repeats": (self.repeats, (name, number(3, 10)), None),
            "slide": (self.slide, (name, name), None),
            "learn": (self.learn, (name,), None),
            "forget": (self.forget, (), None),
            "keys": (self.keys, (name, number(1, 20)), None),
            "break": (self.break_text, (name, kind, name), None),
            "words": (self.add_words, (), None),
            "fit": (self.fit, (), key),
        }

    def _print(self, text):
        self.output.append(text)

    def _print_error(self, line_number, message):
        self._print(f"line {line_number}: {message}")

    # ---- reading the input

    def execute(self, text):
        """Do all commands of the text."""
        lines = [(line_number, line.split())
                 for line_number, line in enumerate(text.split("\n"), 1)]
        lines = [(line_number, words) for line_number, words in lines
                 if words and not words[0].startswith("#")]
        position = 0
        while position < len(lines):
            line_number, words = lines[position]
            position += 1
            block = None
            if words[0] in self.BLOCK_COMMANDS:
                start = position
                while position < len(lines) and lines[position][1] != ["end"]:
                    position += 1
                if position < len(lines):
                    block = lines[start:position]
                    position += 1
            try:
                self._do_command(words, block)
            except CommandError as error:
                self._print_error(line_number, error)

    def _do_command(self, words, block):
        word = words[0]
        if word not in self.commands:
            raise CommandError(f"unknown command {word}")
        handler, parsers, rest = self.commands[word]
        args = parse_fields(words[1:], parsers, rest)
        if word in self.BLOCK_COMMANDS:
            if block is None:
                raise CommandError(f"{word} without end")
            args.append(block)
        handler(*args)

    # ---- keeping things

    def _text(self, text_name):
        if text_name not in self.texts:
            raise CommandError(f"no text {text_name}")
        return self.texts[text_name]

    def _keep(self, text_name, text):
        self.texts[text_name] = text
        self._print(f"text {text_name}: {len(text)} letters")

    def text(self, text_name, words):
        text = re.sub(r"[^A-Z]", "", "".join(words).upper())
        if not text:
            raise CommandError("no letters")
        self._keep(text_name, text)

    def wheel(self, wheel_name, order_text, turn_letter):
        self.wheels[wheel_name] = Wheel(order_text, turn_letter)

    def cipher(self, cipher_name, block):
        if not block:
            raise CommandError("cipher has no steps")
        steps = []
        for line_number, words in block:
            try:
                steps.append(read_step(words, self.wheels))
            except CommandError as error:
                self._print_error(line_number, error)
        if len(steps) == len(block):
            self.ciphers[cipher_name] = steps

    def _cipher_and_text(self, cipher_name, text_name):
        if cipher_name not in self.ciphers:
            raise CommandError(f"no cipher {cipher_name}")
        return self.ciphers[cipher_name], self._text(text_name)

    def lock(self, new_name, cipher_name, text_name):
        steps, text = self._cipher_and_text(cipher_name, text_name)
        for step in steps:
            text = step.lock(text)
        self._keep(new_name, text)

    def open(self, new_name, cipher_name, text_name):
        steps, text = self._cipher_and_text(cipher_name, text_name)
        for step in reversed(steps):
            text = step.open(text)
        self._keep(new_name, text)

    # ---- looking at texts

    def print_text(self, text_name):
        groups = split_groups(self._text(text_name), GROUP_LENGTH)
        for i, line in enumerate(split_groups(groups, GROUPS_PER_LINE)):
            first = i * GROUPS_PER_LINE * GROUP_LENGTH + 1
            self._print(f"{first:4} {' '.join(line)}")

    def same(self, first_name, second_name):
        first = self._text(first_name)
        second = self._text(second_name)
        if first == second:
            self._print("same text")
            return
        equal = sum(a == b for a, b in zip(first, second))
        shorter = min(len(first), len(second))
        self._print(f"{equal} of {shorter} letters are the same")

    def list(self):
        for text_name, text in sorted(self.texts.items()):
            self._print(f"text {text_name}: {len(text)} letters")
        for wheel_name, wheel in sorted(self.wheels.items(),
                                        key=lambda item: item[0]):
            self._print(f"wheel {wheel_name}: {wheel.order_text} "
                        f"{wheel.turn_letter}")
        for cipher_name in sorted(self.ciphers):
            steps = self.ciphers[cipher_name]
            self._print(f"cipher {cipher_name}: {len(steps)} steps")
        if not (self.texts or self.wheels or self.ciphers):
            self._print("nothing here")

    def count(self, text_name):
        text = self._text(text_name)
        counts = Counter(text)
        ranking = [c for c in by_frequency(counts) if counts[c]]
        most = counts[ranking[0]]
        for c in ranking:
            n = counts[c]
            tenths = n * 1000 // len(text)
            share = f"{tenths // 10}.{tenths % 10}"
            bar = "*" * -(-n * BAR_LENGTH // most)
            self._print(f"{c} {n:5} {share:>5}% {bar}")
        missing = "".join(c for c in ALPHABET if not counts[c])
        if missing:
            self._print(f"missing: {missing}")

    def index(self, text_name, longest):
        text = self._text(text_name)
        values = [mean_coincidence(text, p) for p in range(1, longest + 1)]
        for period, value in enumerate(values, 1):
            self._print(f"{period:2} {value // UNIT}.{value % UNIT:04}")
        self._print(f"best {values.index(max(values)) + 1}")

    def repeats(self, text_name, size):
        repeats = find_repeats(self._text(text_name), size)
        if not repeats:
            self._print("no repeats")
            return
        for group, places in repeats[:REPEATS_SHOWN]:
            self._print(f"{group} at {', '.join(map(str, places))}")
        if len(repeats) > REPEATS_SHOWN:
            self._print(f"{len(repeats) - REPEATS_SHOWN} more")
        gaps = [b - a for _, places in repeats
                for a, b in zip(places, places[1:])]
        divided = {d: sum(gap % d == 0 for gap in gaps) for d in range(2, 21)}
        best = sorted(divided, key=lambda d: (-divided[d], -d))[:3]
        parts = [f"{d} divides {divided[d]}" for d in best]
        self._print(", ".join([f"{len(gaps)} gaps"] + parts))

    def slide(self, first_name, second_name):
        first = self._text(first_name)
        most, distance = best_distance(first, self._text(second_name))
        self._print(f"{most} equal letters at distance {distance}")

    # ---- breaking ciphers

    def learn(self, text_name):
        self.language.learn(self._text(text_name))

    def forget(self):
        self.language = Language()
        self.words = set()

    def _text_to_break(self, text_name):
        text = self._text(text_name)
        if not self.language.letters:
            raise CommandError("nothing learned yet")
        return text

    def keys(self, text_name, length):
        text = self._text_to_break(text_name)
        if len(text) < length:
            raise CommandError(f"text {text_name} is too short")
        self._print(f"key {self.language.find_key(text, length)}")

    def break_text(self, text_name, kind, new_name):
        text = self._text_to_break(text_name)
        if kind == "swap":
            values, score, opened = break_swap(text, self.language)
        else:
            values, score, opened = break_by_trying(kind, text, self.language)
        self._print(f"{kind} {' '.join(map(str, values))}, score {score}")
        self._keep(new_name, opened)

    def add_words(self, block):
        new_words = set()
        failed = False
        for line_number, words in block:
            for word in words:
                try:
                    new_words.add(key(word))
                except ValueError:
                    self._print_error(line_number, f"bad word {word}")
                    failed = True
                    break
        if not failed:
            self.words |= new_words
            self._print(f"{len(self.words)} words")

    def fit(self, keys):
        if not self.words:
            raise CommandError("no words")
        count, lines = WordFitter(keys, self.words).solve()
        for line in lines:
            self._print(line)
        self._print(f"{count} solutions")


def main():
    console = Console()
    console.execute(sys.stdin.read())
    for line in console.output:
        print(line)


if __name__ == "__main__":
    main()
