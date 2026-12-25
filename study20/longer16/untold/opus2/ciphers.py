"""Encrypt and decrypt texts with old ciphers, and break them.

Commands are read from standard input, results and error messages are printed
to standard output.

The program has these parts, from the bottom up:
  fields        checking the fields of commands and steps
  steps         one class for every step of a cipher
  analysis      counting letters, coincidences, repeats and distances
  Language      what was learned about the language, and breaking ciphers
  words         finding known words behind encrypted ones
  Interpreter   the commands
"""

import heapq
import re
import sys
from collections import Counter
from dataclasses import dataclass
from itertools import permutations

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SIZE = len(ALPHABET)


class CommandError(Exception):
    """An error message for the user."""


def to_numbers(text):
    return [ord(letter) - ord("A") for letter in text]


def to_text(numbers):
    """Make a text of numbers, which may also be outside of 0 to 25."""
    return "".join([ALPHABET[number % SIZE] for number in numbers])


# ---------------------------------------------------------------- fields

def bad_field(word):
    return CommandError(f"bad field {word}")


def pattern_field(pattern):
    def check(word):
        if not re.fullmatch(pattern, word):
            raise bad_field(word)
        return word
    return check


name_field = pattern_field("[a-z][a-z0-9]{0,11}")
key_field = pattern_field("[A-Z]{1,20}")
letter_field = pattern_field("[A-Z]")
positions_field = pattern_field("[A-Z]{1,5}")


def any_field(word):
    return word


def order_field(word):
    if sorted(word) != list(ALPHABET):
        raise bad_field(word)
    return word


def number_field(low, high):
    def check(word):
        if not re.fullmatch("[0-9]+", word) or not low <= int(word) <= high:
            raise bad_field(word)
        return int(word)
    return check


def factor_field(word):
    factor = number_field(1, 25)(word)
    if factor not in AFFINE_FACTORS:
        raise bad_field(word)
    return factor


def check_fields(words, checks, repeat_last=False):
    """Check the words one by one and return their values.

    With repeat_last the last check is for one or more words.
    """
    if repeat_last:
        checks = checks + checks[-1:] * (len(words) - len(checks))
    if len(words) != len(checks):
        raise CommandError("wrong number of fields")
    return [check(word) for word, check in zip(words, checks)]


# ----------------------------------------------------------------- steps
#
# Every step has lock(text) and open(text). FIELDS are the checks for the
# fields behind its word, their values are given to the class.

SHIFTS = range(SIZE)
AFFINE_FACTORS = [factor for factor in range(1, SIZE, 2) if factor != 13]
TURN_SIZES = range(2, 21)
RAIL_COUNTS = range(2, 21)


class Affine:
    FIELDS = [factor_field, number_field(0, 25)]

    def __init__(self, factor, shift):
        self.factor = factor
        self.shift = shift
        self.inverse = pow(factor, -1, SIZE)

    def lock(self, text):
        return to_text(self.factor * number + self.shift
                       for number in to_numbers(text))

    def open(self, text):
        return to_text(self.inverse * (number - self.shift)
                       for number in to_numbers(text))


class Shift(Affine):
    FIELDS = [number_field(0, 25)]

    def __init__(self, shift):
        super().__init__(1, shift)


class Mirror(Affine):
    FIELDS = []

    def __init__(self):
        super().__init__(SIZE - 1, SIZE - 1)


def key_table(key, alphabet=ALPHABET):
    """The letters of the key, each one once, and then all others."""
    return "".join(dict.fromkeys(key + alphabet))


class Swap:
    FIELDS = [key_field]

    def __init__(self, key):
        table = key_table(key)
        self.to_locked = str.maketrans(ALPHABET, table)
        self.to_open = str.maketrans(table, ALPHABET)

    def lock(self, text):
        return text.translate(self.to_locked)

    def open(self, text):
        return text.translate(self.to_open)


class Vigenere:
    FIELDS = [key_field]

    def __init__(self, key):
        self.shifts = to_numbers(key)

    def move(self, text, direction):
        count = len(self.shifts)
        return to_text(number + direction * self.shifts[index % count]
                       for index, number in enumerate(to_numbers(text)))

    def lock(self, text):
        return self.move(text, 1)

    def open(self, text):
        return self.move(text, -1)


class Auto:
    FIELDS = [key_field]

    def __init__(self, key):
        self.key = to_numbers(key)

    def lock(self, text):
        numbers = to_numbers(text)
        return to_text(number + shift for number, shift
                       in zip(numbers, self.key + numbers))

    def open(self, text):
        shifts = list(self.key)
        for index, number in enumerate(to_numbers(text)):
            shifts.append((number - shifts[index]) % SIZE)
        return to_text(shifts[len(self.key):])


class Rearrangement:
    """A step that only changes the places of the letters."""

    def reading_order(self, length):
        """The index in the open text for every letter of the locked one."""
        raise NotImplementedError

    def lock(self, text):
        return "".join([text[index]
                        for index in self.reading_order(len(text))])

    def open(self, text):
        result = [""] * len(text)
        for letter, index in zip(text, self.reading_order(len(text))):
            result[index] = letter
        return "".join(result)


class Turn(Rearrangement):
    FIELDS = [number_field(TURN_SIZES[0], TURN_SIZES[-1])]

    def __init__(self, size):
        self.size = size

    def reading_order(self, length):
        order = []
        for start in range(0, length, self.size):
            order += reversed(range(start, min(start + self.size, length)))
        return order


class Rails(Rearrangement):
    FIELDS = [number_field(RAIL_COUNTS[0], RAIL_COUNTS[-1])]

    def __init__(self, count):
        self.count = count

    def reading_order(self, length):
        rows = [[] for _ in range(self.count)]
        way_down = self.count - 1
        for index in range(length):
            # The place in one way down and up again.
            place = index % (2 * way_down)
            rows[min(place, 2 * way_down - place)].append(index)
        return [index for row in rows for index in row]


class Columns(Rearrangement):
    FIELDS = [key_field]

    def __init__(self, key):
        self.width = len(key)
        self.columns = sorted(range(len(key)), key=lambda i: key[i])

    def reading_order(self, length):
        return [index for column in self.columns
                for index in range(column, length, self.width)]


class Square:
    FIELDS = [key_field]
    WIDTH = 5

    def __init__(self, key):
        self.table = key_table(key.replace("J", "I"),
                               ALPHABET.replace("J", ""))

    @staticmethod
    def pairs(text):
        text = text.replace("J", "I")
        position = 0
        while position < len(text):
            first = text[position]
            second = text[position + 1:position + 2]
            if second and second != first:
                position += 2
            else:
                second = "Q" if first == "X" else "X"
                position += 1
            yield first, second

    def move(self, text, direction):
        width = self.WIDTH
        result = []
        for first, second in self.pairs(text):
            row1, column1 = divmod(self.table.index(first), width)
            row2, column2 = divmod(self.table.index(second), width)
            if row1 == row2:
                column1 = (column1 + direction) % width
                column2 = (column2 + direction) % width
            elif column1 == column2:
                row1 = (row1 + direction) % width
                row2 = (row2 + direction) % width
            else:
                column1, column2 = column2, column1
            result.append(self.table[row1 * width + column1])
            result.append(self.table[row2 * width + column2])
        return "".join(result)

    def lock(self, text):
        return self.move(text, 1)

    def open(self, text):
        return self.move(text, -1)


@dataclass
class Wheel:
    order: str
    notch: str      # the LETTER at which the next wheel moves


class Wheels:
    def __init__(self, letters, wheels):
        self.start = to_numbers(letters)
        self.notches = [ord(wheel.notch) - ord("A") for wheel in wheels]
        self.orders = [to_numbers(wheel.order) for wheel in wheels]
        self.inverse_orders = []
        for order in self.orders:
            inverse = [0] * SIZE
            for index, number in enumerate(order):
                inverse[number] = index
            self.inverse_orders.append(inverse)

    def advance(self, positions):
        for index, notch in enumerate(self.notches):
            positions[index] = (positions[index] + 1) % SIZE
            if positions[index] != notch:
                return

    def move(self, text, orders, way):
        """Send the text through the wheels, whose indexes are the way."""
        positions = list(self.start)
        result = []
        for number in to_numbers(text):
            for index in way:
                position = positions[index]
                number = orders[index][(number + position) % SIZE] - position
            result.append(number)
            self.advance(positions)
        return to_text(result)

    def lock(self, text):
        return self.move(text, self.orders, range(len(self.orders)))

    def open(self, text):
        return self.move(text, self.inverse_orders,
                         reversed_range(len(self.orders)))


def reversed_range(count):
    return range(count - 1, -1, -1)


STEPS = {"shift": Shift, "affine": Affine, "mirror": Mirror, "swap": Swap,
         "vigenere": Vigenere, "auto": Auto, "turn": Turn, "rails": Rails,
         "columns": Columns, "square": Square}


def parse_step(words, known_wheels):
    word, *fields = words
    if word == "wheels":
        letters, *names = check_fields(fields, [positions_field, name_field],
                                       repeat_last=True)
        for name in names:
            if name not in known_wheels:
                raise CommandError(f"no wheel {name}")
        if len(names) != len(letters):
            raise CommandError(
                f"{len(names)} wheels but {len(letters)} letters")
        return Wheels(letters, [known_wheels[name] for name in names])
    if word not in STEPS:
        raise CommandError(f"unknown step {word}")
    step_class = STEPS[word]
    return step_class(*check_fields(fields, step_class.FIELDS))


# -------------------------------------------------------------- analysis

def letters_by_count(counts):
    """All letters, the highest count first, then from A to Z."""
    return sorted(ALPHABET, key=lambda letter: (-counts[letter], letter))


def count_pairs(text):
    """Count the pairs of letters that stand next to each other."""
    return Counter(zip(text, text[1:]))


def deal_out(text, count):
    """Deal out the letters to so many groups, one after the other."""
    return [text[start::count] for start in range(count)]


def coincidence(letters):
    """The coincidence in units of 0.0001."""
    total = len(letters)
    if total < 2:
        return 0
    same = sum(count * (count - 1) for count in Counter(letters).values())
    return 10000 * same // (total * (total - 1))


def coincidence_for_length(text, length):
    return sum(coincidence(group) for group in deal_out(text, length)) // length


def find_repeats(text, length):
    """Return pairs (group, its places) for groups at more than one place."""
    places = {}
    for start in range(len(text) - length + 1):
        places.setdefault(text[start:start + length], []).append(start + 1)
    repeats = [item for item in places.items() if len(item[1]) > 1]
    return sorted(repeats, key=lambda item: (-len(item[1]), item[1][0]))


def count_equal(first, second):
    return sum(a == b for a, b in zip(first, second))


# -------------------------------------------------- breaking the ciphers

class Language:
    """What the language is like: how often letters and pairs occur."""

    def __init__(self):
        self.letters = Counter()
        self.pairs = Counter()

    def is_empty(self):
        return not self.letters

    def learn(self, text):
        self.letters.update(text)
        self.pairs.update(count_pairs(text))

    def score(self, text):
        return sum(count * self.pairs[pair]
                   for pair, count in count_pairs(text).items())

    def best_shift(self, letters):
        counts = Counter(to_numbers(letters))

        def shift_score(shift):
            return sum(count * self.letters[ALPHABET[(number - shift) % SIZE]]
                       for number, count in counts.items())
        # max returns the first one, here the smallest, of several equal ones.
        return max(SHIFTS, key=shift_score)

    def find_key(self, text, length):
        """Find the most likely key of this length for vigenere."""
        return to_text(self.best_shift(group)
                       for group in deal_out(text, length))

    def candidates(self, text, kind):
        """Give the values to be tried for a step, in the right order."""
        if kind == "shift":
            return [(shift,) for shift in SHIFTS]
        if kind == "rails":
            return [(count,) for count in RAIL_COUNTS]
        if kind == "turn":
            return [(size,) for size in TURN_SIZES]
        if kind == "affine":
            return [(factor, shift) for factor in AFFINE_FACTORS
                    for shift in SHIFTS]
        if kind == "columns":
            return [("".join(key),) for length in range(1, 6)
                    for key in permutations(ALPHABET[:length])]
        return [(self.find_key(text, length),)
                for length in range(1, min(20, len(text)) + 1)]

    def break_step(self, text, kind):
        """Return the values of the best step, its score and the open text."""
        if kind == "swap":
            return self.break_swap(text)
        best = None
        for values in self.candidates(text, kind):
            opened = STEPS[kind](*values).open(text)
            score = self.score(opened)
            if best is None or score > best[1]:
                best = values, score, opened
        return best

    def break_swap(self, text):
        # meaning[x] is what the letter x of the encrypted text stands for.
        meaning = dict(zip(letters_by_count(Counter(text)),
                           letters_by_count(self.letters)))
        pairs = list(count_pairs(text).items())

        def current_score():
            return sum([count * self.pairs[meaning[a], meaning[b]]
                        for (a, b), count in pairs])

        score = current_score()
        improved = True
        while improved:
            improved = False
            for index, a in enumerate(ALPHABET):
                for b in ALPHABET[index + 1:]:
                    meaning[a], meaning[b] = meaning[b], meaning[a]
                    new_score = current_score()
                    if new_score > score:
                        score = new_score
                        improved = True
                    else:
                        meaning[a], meaning[b] = meaning[b], meaning[a]
        table = "".join(sorted(ALPHABET, key=meaning.get))
        return (table,), score, "".join([meaning[x] for x in text])


# ----------------------------------------------------------------- words

def letter_pattern(word):
    """Equal for words that can be encrypted into each other."""
    return tuple(word.index(letter) for letter in word)


def fits(key, word, meaning):
    """Can the key stand for the word if these letters are known already?"""
    used = set(meaning.values())
    return all(meaning[a] == b if a in meaning else b not in used
               for a, b in zip(key, word))


def find_solutions(keys, known_words):
    """Give every way to put known words for the keys, in any order.

    Each solution is a dictionary from the keys to their words.
    """
    by_pattern = {}
    for word in known_words:
        by_pattern.setdefault(letter_pattern(word), []).append(word)
    candidates = {key: by_pattern.get(letter_pattern(key), [])
                  for key in keys}

    def search(candidates, meaning, solution):
        if not candidates:
            yield dict(solution)
            return
        # Going on with the key that has the fewest words left saves time.
        key = min(candidates, key=lambda key: len(candidates[key]))
        for word in candidates[key]:
            new_meaning = {**meaning, **dict(zip(key, word))}
            solution[key] = word
            remaining = {
                other: [candidate for candidate in words
                        if fits(other, candidate, new_meaning)]
                for other, words in candidates.items() if other != key}
            if all(remaining.values()):
                yield from search(remaining, new_meaning, solution)

    return search(candidates, {}, {})


# -------------------------------------------------------------- commands

@dataclass
class Line:
    number: int
    words: list


def read_lines(source):
    """Return all lines that are not to be ignored."""
    lines = []
    for number, raw in enumerate(source.split("\n"), 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(number, words))
    return lines


class Interpreter:
    BREAK_KINDS = ("shift", "affine", "rails", "turn", "columns", "vigenere",
                   "swap")

    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.output = []
        self.texts = {}
        self.wheels = {}
        self.ciphers = {}       # lists of steps
        self.language = Language()
        self.words = set()

        kind_field = pattern_field("|".join(self.BREAK_KINDS))
        # word: (checks for the fields, function)
        self.commands = {
            "wheel": ([name_field, order_field, letter_field], self.do_wheel),
            "lock": ([name_field] * 3, self.do_lock),
            "open": ([name_field] * 3, self.do_open),
            "print": ([name_field], self.do_print),
            "same": ([name_field] * 2, self.do_same),
            "list": ([], self.do_list),
            "count": ([name_field], self.do_count),
            "index": ([name_field, number_field(1, 20)], self.do_index),
            "repeats": ([name_field, number_field(3, 10)], self.do_repeats),
            "slide": ([name_field] * 2, self.do_slide),
            "learn": ([name_field], self.do_learn),
            "forget": ([], self.do_forget),
            "keys": ([name_field, number_field(1, 20)], self.do_keys),
            "break": ([name_field, kind_field, name_field], self.do_break),
        }
        # The same for commands whose last field can be repeated ...
        self.open_commands = {
            "text": ([name_field, any_field], self.do_text),
            "fit": ([key_field], self.do_fit),
        }
        # ... and for those that begin a block, which is the last argument.
        self.block_commands = {
            "cipher": ([name_field], self.do_cipher),
            "words": ([], self.do_words),
        }

    def run(self):
        while self.position < len(self.lines):
            line = self.lines[self.position]
            self.position += 1
            try:
                self.execute(line)
            except CommandError as error:
                self.report_error(line, error)
        return self.output

    def report_error(self, line, message):
        self.output.append(f"line {line.number}: {message}")

    def execute(self, line):
        word, *fields = line.words
        if word in self.commands:
            checks, function = self.commands[word]
            function(*check_fields(fields, checks))
        elif word in self.open_commands:
            checks, function = self.open_commands[word]
            function(*check_fields(fields, checks, repeat_last=True))
        elif word in self.block_commands:
            # The block is taken first: it is skipped if the fields are wrong.
            block = self.take_block()
            checks, function = self.block_commands[word]
            values = check_fields(fields, checks)
            if block is None:
                raise CommandError(f"{word} without end")
            function(*values, block)
        else:
            raise CommandError(f"unknown command {word}")

    def take_block(self):
        """Take the lines up to the next end; return None without an end."""
        start = self.position
        while self.position < len(self.lines):
            self.position += 1
            if self.lines[self.position - 1].words == ["end"]:
                return self.lines[start:self.position - 1]
        return None

    def find_text(self, name):
        if name not in self.texts:
            raise CommandError(f"no text {name}")
        return self.texts[name]

    def find_cipher(self, name):
        if name not in self.ciphers:
            raise CommandError(f"no cipher {name}")
        return self.ciphers[name]

    def keep_text(self, name, text):
        self.texts[name] = text
        self.output.append(f"text {name}: {len(text)} letters")

    # ---- texts, wheels and ciphers

    def do_text(self, name, *words):
        letters = re.sub("[^A-Z]", "", "".join(words).upper())
        if not letters:
            raise CommandError("no letters")
        self.keep_text(name, letters)

    def do_wheel(self, name, order, notch):
        self.wheels[name] = Wheel(order, notch)

    def do_cipher(self, name, block):
        if not block:
            raise CommandError("cipher has no steps")
        steps = []
        all_right = True
        for line in block:
            try:
                steps.append(parse_step(line.words, self.wheels))
            except CommandError as error:
                self.report_error(line, error)
                all_right = False
        if all_right:
            self.ciphers[name] = steps

    def do_lock(self, name, cipher_name, text_name):
        steps = self.find_cipher(cipher_name)
        text = self.find_text(text_name)
        for step in steps:
            text = step.lock(text)
        self.keep_text(name, text)

    def do_open(self, name, cipher_name, text_name):
        steps = self.find_cipher(cipher_name)
        text = self.find_text(text_name)
        for step in reversed(steps):
            text = step.open(text)
        self.keep_text(name, text)

    def do_print(self, name):
        text = self.find_text(name)
        for start in range(0, len(text), 50):
            groups = [text[place:place + 5]
                      for place in range(start, min(start + 50, len(text)), 5)]
            self.output.append(f"{start + 1:>4} {' '.join(groups)}")

    def do_same(self, name1, name2):
        text1, text2 = self.find_text(name1), self.find_text(name2)
        if text1 == text2:
            self.output.append("same text")
        else:
            self.output.append(f"{count_equal(text1, text2)} of "
                               f"{min(len(text1), len(text2))} "
                               "letters are the same")

    def do_list(self):
        for name, text in sorted(self.texts.items()):
            self.output.append(f"text {name}: {len(text)} letters")
        for name in sorted(self.wheels):
            wheel = self.wheels[name]
            self.output.append(f"wheel {name}: {wheel.order} {wheel.notch}")
        for name in sorted(self.ciphers):
            self.output.append(
                f"cipher {name}: {len(self.ciphers[name])} steps")
        if not (self.texts or self.wheels or self.ciphers):
            self.output.append("nothing here")

    # ---- analysis

    def do_count(self, name):
        text = self.find_text(name)
        counts = Counter(text)
        order = letters_by_count(counts)
        highest = counts[order[0]]
        for letter in order:
            count = counts[letter]
            if count:
                share = count * 1000 // len(text)
                share_text = f"{share // 10}.{share % 10}"
                bar = "*" * ((20 * count + highest - 1) // highest)
                self.output.append(
                    f"{letter} {count:>5} {share_text:>5}% {bar}")
        missing = [letter for letter in ALPHABET if not counts[letter]]
        if missing:
            self.output.append(f"missing: {''.join(missing)}")

    def do_index(self, name, highest_length):
        text = self.find_text(name)
        values = {length: coincidence_for_length(text, length)
                  for length in range(1, highest_length + 1)}
        for length, value in values.items():
            self.output.append(
                f"{length:>2} {value // 10000}.{value % 10000:04d}")
        self.output.append(f"best {max(values, key=values.get)}")

    def do_repeats(self, name, length):
        repeats = find_repeats(self.find_text(name), length)
        if not repeats:
            self.output.append("no repeats")
            return
        for group, places in repeats[:10]:
            self.output.append(f"{group} at {', '.join(map(str, places))}")
        if len(repeats) > 10:
            self.output.append(f"{len(repeats) - 10} more")
        gaps = [later - earlier for _, places in repeats
                for earlier, later in zip(places, places[1:])]
        divided = {number: sum(gap % number == 0 for gap in gaps)
                   for number in range(2, 21)}
        best = sorted(divided, key=lambda number: (-divided[number], -number))
        parts = [f"{len(gaps)} gaps"]
        parts += [f"{number} divides {divided[number]}" for number in best[:3]]
        self.output.append(", ".join(parts))

    def do_slide(self, name1, name2):
        text1, text2 = self.find_text(name1), self.find_text(name2)
        equal = [count_equal(text1, text2[distance:])
                 for distance in range(len(text2))]
        most = max(equal)
        self.output.append(
            f"{most} equal letters at distance {equal.index(most)}")

    # ---- breaking

    def do_learn(self, name):
        self.language.learn(self.find_text(name))

    def do_forget(self):
        self.language = Language()
        self.words = set()

    def find_text_to_break(self, name):
        text = self.find_text(name)
        if self.language.is_empty():
            raise CommandError("nothing learned yet")
        return text

    def do_keys(self, name, length):
        text = self.find_text_to_break(name)
        if len(text) < length:
            raise CommandError(f"text {name} is too short")
        self.output.append(f"key {self.language.find_key(text, length)}")

    def do_break(self, text_name, kind, new_name):
        text = self.find_text_to_break(text_name)
        values, score, opened = self.language.break_step(text, kind)
        step = " ".join([kind] + [str(value) for value in values])
        self.output.append(f"{step}, score {score}")
        self.keep_text(new_name, opened)

    # ---- words

    def do_words(self, block):
        new_words = set()
        all_right = True
        for line in block:
            try:
                for word in line.words:
                    if not re.fullmatch("[A-Z]{1,20}", word):
                        raise CommandError(f"bad word {word}")
                    new_words.add(word)
            except CommandError as error:
                self.report_error(line, error)
                all_right = False
        if all_right:
            self.words |= new_words
            self.output.append(f"{len(self.words)} words")

    def do_fit(self, *keys):
        if not self.words:
            raise CommandError("no words")
        count = 0

        def solution_lines():
            nonlocal count
            for solution in find_solutions(keys, self.words):
                count += 1
                yield " ".join([solution[key] for key in keys])

        self.output += heapq.nsmallest(5, solution_lines())
        self.output.append(f"{count} solutions")


def main():
    for text in Interpreter(read_lines(sys.stdin.read())).run():
        print(text)


if __name__ == "__main__":
    main()
