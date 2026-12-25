"""Encrypt and decrypt texts with old ciphers, and break them."""

import re
import sys
from itertools import permutations

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
NAME_RE = re.compile(r"[a-z][a-z0-9]{0,11}\Z")
KEY_RE = re.compile(r"[A-Z]{1,20}\Z")
NUMBER_RE = re.compile(r"[0-9]+\Z")
ODD_FACTORS = (1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25)
BREAK_KINDS = ("shift", "affine", "rails", "turn", "columns", "vigenere", "beaufort", "swap")
DIGIT_WORDS = {
    "0": "ZERO", "1": "ONE", "2": "TWO", "3": "THREE", "4": "FOUR",
    "5": "FIVE", "6": "SIX", "7": "SEVEN", "8": "EIGHT", "9": "NINE",
}

COMMAND_FORMS = {
    "text": ("name", "word+"),
    "wheel": ("name", "order", "letter"),
    "cipher": ("name",),
    "lock": ("name", "name", "name"),
    "open": ("name", "name", "name"),
    "print": ("name",),
    "same": ("name", "name"),
    "list": (),
    "count": ("name",),
    "index": ("name", "n:1:20"),
    "repeats": ("name", "n:3:10"),
    "slide": ("name", "name"),
    "learn": ("name",),
    "forget": (),
    "keys": ("name", "n:1:20"),
    "break": ("name", "kind", "name"),
    "words": (),
    "fit": ("key+",),
    "steps": ("name",),
}

# lock and open for a part of a text.
PART_FORMS = ("name", "name", "name", "n:1:9999", "n:1:9999")

STEP_FORMS = {
    "shift": ("n:0:25",),
    "affine": ("factor", "n:0:25"),
    "mirror": (),
    "swap": ("key",),
    "vigenere": ("key",),
    "beaufort": ("key",),
    "auto": ("key",),
    "turn": ("n:2:20",),
    "rails": ("n:2:20",),
    "columns": ("key",),
    "square": ("key",),
    "wheels": ("letters", "name+"),
    "use": ("name",),
}


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def has_form(form, field):
    if form == "name":
        return NAME_RE.match(field) is not None
    if form == "key":
        return KEY_RE.match(field) is not None
    if form == "letters":
        return KEY_RE.match(field) is not None and len(field) <= 5
    if form == "letter":
        return len(field) == 1 and field in ALPHABET
    if form == "order":
        return "".join(sorted(field)) == ALPHABET
    if form == "factor":
        return NUMBER_RE.match(field) is not None and int(field) in ODD_FACTORS
    if form == "kind":
        return field in BREAK_KINDS
    if form == "word":
        return True
    _, low, high = form.split(":")
    return NUMBER_RE.match(field) is not None and int(low) <= int(field) <= int(high)


def check_fields(forms, fields):
    """Check the number and form of the fields. A form with + takes the rest."""
    repeated = len(forms) > 0 and forms[-1].endswith("+")
    if len(fields) < len(forms) or (not repeated and len(fields) != len(forms)):
        raise CommandError("wrong number of fields")
    for position, field in enumerate(fields):
        form = forms[min(position, len(forms) - 1)].rstrip("+")
        if not has_form(form, field):
            raise CommandError("bad field " + field)


def command_forms(command, count):
    """The forms of a command that was given with this number of fields."""
    if command in ("lock", "open") and count == len(PART_FORMS):
        return PART_FORMS
    return COMMAND_FORMS[command]


def letters_in(text):
    """The letters that are kept of a text, with words for the digits."""
    result = []
    for c in text.upper():
        if c in ALPHABET:
            result.append(c)
        elif c in DIGIT_WORDS:
            result.append(DIGIT_WORDS[c])
    return "".join(result)


def number_of(letter):
    return ord(letter) - 65


def letter_of(number):
    return ALPHABET[number % 26]


# ---------------------------------------------------------------- steps

def shift_text(text, amount):
    return "".join(letter_of(number_of(c) + amount) for c in text)


def affine_text(text, factor, amount, back):
    table = [letter_of(factor * x + amount) for x in range(26)]
    return substitute(text, "".join(table), back)


def substitute(text, table, back):
    """Replace A by the first letter of the table, B by the second and so on."""
    if back:
        mapping = {table[i]: ALPHABET[i] for i in range(26)}
    else:
        mapping = {ALPHABET[i]: table[i] for i in range(26)}
    return "".join(mapping[c] for c in text)


def swap_table(key):
    letters = []
    for c in key + ALPHABET:
        if c not in letters:
            letters.append(c)
    return "".join(letters)


def vigenere_text(text, key, back):
    sign = -1 if back else 1
    shifts = [number_of(c) for c in key]
    result = []
    for position, c in enumerate(text):
        result.append(letter_of(number_of(c) + sign * shifts[position % len(shifts)]))
    return "".join(result)


def beaufort_text(text, key):
    """Take every letter from its letter of the key; the same takes it back."""
    numbers = [number_of(c) for c in key]
    result = []
    for position, c in enumerate(text):
        result.append(letter_of(numbers[position % len(numbers)] - number_of(c)))
    return "".join(result)


def auto_text(text, key, back):
    result = []
    for position, c in enumerate(text):
        if position < len(key):
            added = key[position]
        elif back:
            added = result[position - len(key)]
        else:
            added = text[position - len(key)]
        sign = -1 if back else 1
        result.append(letter_of(number_of(c) + sign * number_of(added)))
    return "".join(result)


def turn_order(length, size):
    order = []
    for start in range(0, length, size):
        order.extend(reversed(range(start, min(start + size, length))))
    return order


def rails_order(length, rows):
    cycle = 2 * (rows - 1)
    places = []
    for position in range(length):
        row = position % cycle
        if row >= rows:
            row = cycle - row
        places.append((row, position))
    places.sort()
    return [position for _, position in places]


def columns_order(length, key):
    columns = sorted((letter, column) for column, letter in enumerate(key))
    order = []
    for _, column in columns:
        order.extend(range(column, length, len(key)))
    return order


def move(text, order, back):
    """Take the letters in the given order, or put them back."""
    if not back:
        return "".join(text[position] for position in order)
    result = [""] * len(text)
    for index, position in enumerate(order):
        result[position] = text[index]
    return "".join(result)


def square_text(text, key, back):
    text = text.replace("J", "I")
    table = swap_table(key.replace("J", "I")).replace("J", "")
    step = -1 if back else 1
    result = []
    position = 0
    while position < len(text):
        first = text[position]
        if position + 1 < len(text) and text[position + 1] != first:
            second = text[position + 1]
            position += 2
        else:
            second = "Q" if first == "X" else "X"
            position += 1
        row_a, column_a = divmod(table.index(first), 5)
        row_b, column_b = divmod(table.index(second), 5)
        if row_a == row_b:
            column_a = (column_a + step) % 5
            column_b = (column_b + step) % 5
        elif column_a == column_b:
            row_a = (row_a + step) % 5
            row_b = (row_b + step) % 5
        else:
            column_a, column_b = column_b, column_a
        result.append(table[row_a * 5 + column_a])
        result.append(table[row_b * 5 + column_b])
    return "".join(result)


class Wheel:
    def __init__(self, name, order, letter):
        self.name = name
        self.order = order
        self.letter = letter
        self.forward = [number_of(c) for c in order]
        self.backward = [0] * 26
        for position, value in enumerate(self.forward):
            self.backward[value] = position


def wheels_text(text, letters, wheels, back):
    positions = [number_of(c) for c in letters]
    notches = [number_of(wheel.letter) for wheel in wheels]
    count = len(wheels)
    path = list(range(count))
    if back:
        path.reverse()
    result = []
    for c in text:
        x = number_of(c)
        for index in path:
            wheel = wheels[index]
            table = wheel.backward if back else wheel.forward
            position = positions[index]
            x = (table[(x + position) % 26] - position) % 26
        result.append(ALPHABET[x])
        for index in range(count):
            positions[index] = (positions[index] + 1) % 26
            if positions[index] != notches[index]:
                break
    return "".join(result)


class Step:
    def __init__(self, kind):
        self.kind = kind
        self.key = ""
        self.factor = 1
        self.amount = 0
        self.wheels = []
        self.cipher = ""
        self.steps = []  # those of the cipher that a step use does

    def fields(self):
        """The fields as they are printed."""
        if self.kind in ("shift", "turn", "rails"):
            return [str(self.amount)]
        if self.kind == "affine":
            return [str(self.factor), str(self.amount)]
        if self.kind == "mirror":
            return []
        if self.kind == "wheels":
            return [self.key] + [wheel.name for wheel in self.wheels]
        if self.kind == "use":
            return [self.cipher]
        return [self.key]

    def apply(self, text, back):
        kind = self.kind
        if kind == "shift":
            return shift_text(text, -self.amount if back else self.amount)
        if kind == "affine":
            return affine_text(text, self.factor, self.amount, back)
        if kind == "mirror":
            return substitute(text, ALPHABET[::-1], back)
        if kind == "swap":
            return substitute(text, swap_table(self.key), back)
        if kind == "vigenere":
            return vigenere_text(text, self.key, back)
        if kind == "beaufort":
            return beaufort_text(text, self.key)
        if kind == "auto":
            return auto_text(text, self.key, back)
        if kind == "turn":
            return move(text, turn_order(len(text), self.amount), back)
        if kind == "rails":
            return move(text, rails_order(len(text), self.amount), back)
        if kind == "columns":
            return move(text, columns_order(len(text), self.key), back)
        if kind == "square":
            return square_text(text, self.key, back)
        if kind == "use":
            return apply_steps(self.steps, text, back)
        return wheels_text(text, self.key, self.wheels, back)


def apply_steps(steps, text, back):
    """Do all steps, or take them back from the last to the first one."""
    for step in steps[::-1] if back else steps:
        text = step.apply(text, back)
    return text


# ---------------------------------------------------------------- analysis

def coincidence(text):
    """The coincidence of the letters, in units of 0.0001."""
    length = len(text)
    if length < 2:
        return 0
    total = 0
    for letter in ALPHABET:
        count = text.count(letter)
        total += count * (count - 1)
    return total * 10000 // (length * (length - 1))


def by_frequency(counts):
    """The numbers of the letters, the most frequent ones first."""
    return sorted(range(26), key=lambda x: (-counts[x], x))


def letter_counts(text):
    return [text.count(letter) for letter in ALPHABET]


class Language:
    """What was learned about the language."""

    def __init__(self):
        self.letters = [0] * 26
        self.pairs = [[0] * 26 for _ in range(26)]
        self.learned = False

    def learn(self, text):
        self.learned = True
        for c in text:
            self.letters[number_of(c)] += 1
        for first, second in zip(text, text[1:]):
            self.pairs[number_of(first)][number_of(second)] += 1

    def score(self, text):
        numbers = [number_of(c) for c in text]
        total = 0
        for first, second in zip(numbers, numbers[1:]):
            total += self.pairs[first][second]
        return total

    def best_key_letter(self, kind, group):
        """The number of the key letter that explains a group best."""
        counts = letter_counts(group)
        best = 0
        best_score = -1
        for amount in range(26):
            score = 0
            for x in range(26):
                plain = amount - x if kind == "beaufort" else x - amount
                score += counts[x] * self.letters[plain % 26]
            if score > best_score:
                best = amount
                best_score = score
        return best

    def key_of_length(self, kind, text, length):
        """The best key for the kind vigenere or beaufort."""
        return "".join(ALPHABET[self.best_key_letter(kind, text[start::length])]
                       for start in range(length))

    def candidates(self, kind, text):
        """All steps that break tries for a kind, with their values as printed."""
        result = []
        if kind == "shift":
            for amount in range(26):
                step = Step(kind)
                step.amount = amount
                result.append((step, str(amount)))
        elif kind in ("rails", "turn"):
            for amount in range(2, 21):
                step = Step(kind)
                step.amount = amount
                result.append((step, str(amount)))
        elif kind == "affine":
            for factor in ODD_FACTORS:
                for amount in range(26):
                    step = Step(kind)
                    step.factor = factor
                    step.amount = amount
                    result.append((step, "%d %d" % (factor, amount)))
        elif kind == "columns":
            for length in range(1, 6):
                for letters in permutations(ALPHABET[:length]):
                    step = Step(kind)
                    step.key = "".join(letters)
                    result.append((step, step.key))
        else:
            for length in range(1, min(20, len(text)) + 1):
                step = Step(kind)
                step.key = self.key_of_length(kind, text, length)
                result.append((step, step.key))
        return result

    def break_step(self, kind, text):
        """The result of the best candidate, its values and its score."""
        best_text = ""
        best_values = ""
        best_score = -1
        for step, values in self.candidates(kind, text):
            opened = step.apply(text, True)
            score = self.score(opened)
            if score > best_score:
                best_text = opened
                best_values = values
                best_score = score
        return best_text, best_values, best_score

    def break_swap(self, text):
        numbers = [number_of(c) for c in text]
        meaning = [0] * 26
        for cipher, plain in zip(by_frequency(letter_counts(text)), by_frequency(self.letters)):
            meaning[cipher] = plain
        found = {}
        for pair in zip(numbers, numbers[1:]):
            found[pair] = found.get(pair, 0) + 1
        entries = [(first, second, count) for (first, second), count in found.items()]

        def total():
            score = 0
            for first, second, count in entries:
                score += count * self.pairs[meaning[first]][meaning[second]]
            return score

        best = total()
        changed = True
        while changed:
            changed = False
            for a in range(26):
                for b in range(a + 1, 26):
                    meaning[a], meaning[b] = meaning[b], meaning[a]
                    score = total()
                    if score > best:
                        best = score
                        changed = True
                    else:
                        meaning[a], meaning[b] = meaning[b], meaning[a]
        table = [""] * 26
        for cipher in range(26):
            table[meaning[cipher]] = ALPHABET[cipher]
        opened = "".join(ALPHABET[meaning[x]] for x in numbers)
        return opened, "".join(table), best


# ---------------------------------------------------------------- words

def fit_solutions(keys, words):
    """All lines of known words for the keys: the first five and their number."""
    choices = []
    for key in keys:
        pattern = [key.index(c) for c in key]
        choices.append([word for word in words
                        if len(word) == len(key) and [word.index(c) for c in word] == pattern])
    first = []
    chosen = []
    forward = {}
    used = set()

    def search(position):
        if position == len(keys):
            if len(first) < 5:
                first.append(" ".join(chosen))
            return 1
        count = 0
        key = keys[position]
        for word in choices[position]:
            added = []
            fits = True
            for cipher, plain in zip(key, word):
                if cipher in forward:
                    if forward[cipher] != plain:
                        fits = False
                        break
                elif plain in used:
                    fits = False
                    break
                else:
                    forward[cipher] = plain
                    used.add(plain)
                    added.append(cipher)
            if fits:
                chosen.append(word)
                count += search(position + 1)
                chosen.pop()
            for cipher in added:
                used.remove(forward[cipher])
                del forward[cipher]
        return count

    total = search(0)
    return first, total


# ---------------------------------------------------------------- commands

class Workshop:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.output = []
        self.texts = {}
        self.wheels = {}
        self.ciphers = {}
        self.language = Language()
        self.words = set()

    def say(self, message):
        self.output.append(message)

    def error(self, number, message):
        self.say("line %d: %s" % (number, message))

    def read_block(self):
        block = []
        while self.position < len(self.lines):
            number, words = self.lines[self.position]
            self.position += 1
            if words == ["end"]:
                return block, True
            block.append((number, words))
        return block, False

    def run(self):
        while self.position < len(self.lines):
            number, words = self.lines[self.position]
            self.position += 1
            command = words[0]
            fields = words[1:]
            try:
                if command == "cipher":
                    self.add_cipher(fields)
                elif command == "words":
                    self.add_words(fields)
                elif command not in COMMAND_FORMS:
                    raise CommandError("unknown command " + command)
                else:
                    check_fields(command_forms(command, len(fields)), fields)
                    self.execute(command, fields)
            except CommandError as error:
                self.error(number, error.message)

    def text(self, name):
        if name not in self.texts:
            raise CommandError("no text " + name)
        return self.texts[name]

    def cipher(self, name):
        if name not in self.ciphers:
            raise CommandError("no cipher " + name)
        return self.ciphers[name]

    def keep(self, name, letters):
        self.texts[name] = letters
        self.say("text %s: %d letters" % (name, len(letters)))

    def add_cipher(self, fields):
        block, ended = self.read_block()
        check_fields(COMMAND_FORMS["cipher"], fields)
        if not ended:
            raise CommandError("cipher without end")
        if not block:
            raise CommandError("cipher has no steps")
        steps = []
        failed = False
        for number, words in block:
            try:
                steps.append(self.read_step(words[0], words[1:]))
            except CommandError as error:
                failed = True
                self.error(number, error.message)
        if not failed:
            self.ciphers[fields[0]] = steps

    def read_step(self, kind, fields):
        if kind not in STEP_FORMS:
            raise CommandError("unknown step " + kind)
        check_fields(STEP_FORMS[kind], fields)
        step = Step(kind)
        if kind in ("shift", "turn", "rails"):
            step.amount = int(fields[0])
        elif kind == "affine":
            step.factor = int(fields[0])
            step.amount = int(fields[1])
        elif kind in ("swap", "vigenere", "beaufort", "auto", "columns", "square"):
            step.key = fields[0]
        elif kind == "use":
            step.cipher = fields[0]
            step.steps = self.cipher(step.cipher)
        elif kind == "wheels":
            step.key = fields[0]
            for name in fields[1:]:
                if name not in self.wheels:
                    raise CommandError("no wheel " + name)
                step.wheels.append(self.wheels[name])
            if len(step.wheels) != len(step.key):
                raise CommandError("%d wheels but %d letters"
                                   % (len(step.wheels), len(step.key)))
        return step

    def add_words(self, fields):
        block, ended = self.read_block()
        check_fields(COMMAND_FORMS["words"], fields)
        if not ended:
            raise CommandError("words without end")
        found = []
        failed = False
        for number, words in block:
            for word in words:
                if not KEY_RE.match(word):
                    failed = True
                    self.error(number, "bad word " + word)
                    break
                found.append(word)
        if not failed:
            self.words.update(found)
            self.say("%d words" % len(self.words))

    def lock_or_open(self, command, fields):
        name, cipher, source = fields[:3]
        steps = self.cipher(cipher)
        letters = self.text(source)
        first = 1
        last = len(letters)
        if len(fields) > 3:
            first = int(fields[3])
            last = int(fields[4])
        if first > last:
            raise CommandError("%d is after %d" % (first, last))
        if last > len(letters):
            raise CommandError("text %s has only %d letters" % (source, len(letters)))
        changed = apply_steps(steps, letters[first - 1:last], command == "open")
        self.keep(name, letters[:first - 1] + changed + letters[last:])

    def print_steps(self, steps, depth):
        for step in steps:
            self.say("  " * depth + " ".join([step.kind] + step.fields()))
            self.print_steps(step.steps, depth + 1)

    def print_cipher(self, name):
        steps = self.cipher(name)
        self.say("cipher " + name)
        self.print_steps(steps, 1)
        self.say("end")

    def print_text(self, letters):
        for start in range(0, len(letters), 50):
            line = letters[start:start + 50]
            groups = [line[i:i + 5] for i in range(0, len(line), 5)]
            self.say("%4d %s" % (start + 1, " ".join(groups)))

    def same(self, first, second):
        if first == second:
            self.say("same text")
            return
        equal = sum(1 for a, b in zip(first, second) if a == b)
        self.say("%d of %d letters are the same" % (equal, min(len(first), len(second))))

    def list_all(self):
        for name in sorted(self.texts):
            self.say("text %s: %d letters" % (name, len(self.texts[name])))
        for name in sorted(self.wheels):
            wheel = self.wheels[name]
            self.say("wheel %s: %s %s" % (name, wheel.order, wheel.letter))
        for name in sorted(self.ciphers):
            self.say("cipher %s: %d steps" % (name, len(self.ciphers[name])))
        if not self.texts and not self.wheels and not self.ciphers:
            self.say("nothing here")

    def count(self, letters):
        counts = letter_counts(letters)
        order = [x for x in by_frequency(counts) if counts[x] > 0]
        most = counts[order[0]]
        for x in order:
            tenths = counts[x] * 1000 // len(letters)
            share = "%d.%d" % (tenths // 10, tenths % 10)
            bar = "*" * ((20 * counts[x] + most - 1) // most)
            self.say("%s %5d %5s%% %s" % (ALPHABET[x], counts[x], share, bar))
        missing = "".join(ALPHABET[x] for x in range(26) if counts[x] == 0)
        if missing:
            self.say("missing: " + missing)

    def index(self, letters, longest):
        values = []
        for period in range(1, longest + 1):
            total = 0
            for start in range(period):
                total += coincidence(letters[start::period])
            value = total // period
            values.append(value)
            self.say("%2d %d.%04d" % (period, value // 10000, value % 10000))
        self.say("best %d" % (values.index(max(values)) + 1))

    def repeats(self, letters, size):
        places = {}
        for start in range(len(letters) - size + 1):
            places.setdefault(letters[start:start + size], []).append(start + 1)
        found = [(group, where) for group, where in places.items() if len(where) > 1]
        if not found:
            self.say("no repeats")
            return
        found.sort(key=lambda entry: (-len(entry[1]), entry[1][0]))
        for group, where in found[:10]:
            self.say("%s at %s" % (group, ", ".join(str(place) for place in where)))
        if len(found) > 10:
            self.say("%d more" % (len(found) - 10))
        gaps = []
        for _, where in found:
            for first, second in zip(where, where[1:]):
                gaps.append(second - first)
        divided = []
        for divisor in range(2, 21):
            count = sum(1 for gap in gaps if gap % divisor == 0)
            divided.append((count, divisor))
        divided.sort(reverse=True)
        best = ", ".join("%d divides %d" % (divisor, count) for count, divisor in divided[:3])
        self.say("%d gaps, %s" % (len(gaps), best))

    def slide(self, first, second):
        best = 0
        best_distance = 0
        for distance in range(len(second)):
            equal = sum(1 for a, b in zip(first, second[distance:]) if a == b)
            if equal > best:
                best = equal
                best_distance = distance
        self.say("%d equal letters at distance %d" % (best, best_distance))

    def learned_language(self):
        if not self.language.learned:
            raise CommandError("nothing learned yet")
        return self.language

    def find_keys(self, name, length):
        letters = self.text(name)
        language = self.learned_language()
        if len(letters) < length:
            raise CommandError("text %s is too short" % name)
        self.say("key " + language.key_of_length("vigenere", letters, length))

    def break_text(self, source, kind, name):
        letters = self.text(source)
        language = self.learned_language()
        if kind == "swap":
            opened, values, score = language.break_swap(letters)
        else:
            opened, values, score = language.break_step(kind, letters)
        self.say("%s %s, score %d" % (kind, values, score))
        self.keep(name, opened)

    def fit(self, keys):
        if not self.words:
            raise CommandError("no words")
        first, total = fit_solutions(keys, sorted(self.words))
        for line in first:
            self.say(line)
        self.say("%d solutions" % total)

    def execute(self, command, fields):
        if command == "text":
            letters = letters_in("".join(fields[1:]))
            if not letters:
                raise CommandError("no letters")
            self.keep(fields[0], letters)
        elif command == "wheel":
            self.wheels[fields[0]] = Wheel(fields[0], fields[1], fields[2])
        elif command in ("lock", "open"):
            self.lock_or_open(command, fields)
        elif command == "print":
            self.print_text(self.text(fields[0]))
        elif command == "same":
            first = self.text(fields[0])
            self.same(first, self.text(fields[1]))
        elif command == "list":
            self.list_all()
        elif command == "count":
            self.count(self.text(fields[0]))
        elif command == "index":
            self.index(self.text(fields[0]), int(fields[1]))
        elif command == "repeats":
            self.repeats(self.text(fields[0]), int(fields[1]))
        elif command == "slide":
            first = self.text(fields[0])
            self.slide(first, self.text(fields[1]))
        elif command == "learn":
            self.language.learn(self.text(fields[0]))
        elif command == "forget":
            self.language = Language()
            self.words = set()
        elif command == "keys":
            self.find_keys(fields[0], int(fields[1]))
        elif command == "break":
            self.break_text(fields[0], fields[1], fields[2])
        elif command == "steps":
            self.print_cipher(fields[0])
        else:
            self.fit(fields)


def main():
    lines = []
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if words and not words[0].startswith("#"):
            lines.append((number, words))
    workshop = Workshop(lines)
    workshop.run()
    for message in workshop.output:
        print(message)


if __name__ == "__main__":
    main()
