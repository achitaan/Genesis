"""Encrypt and decrypt texts with old ciphers, and break them."""
import sys

CAPITALS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
DIGIT_WORDS = ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]
KINDS = ["shift", "affine", "rails", "turn", "columns", "vigenere", "beaufort", "swap"]
AFFINE_FACTORS = [1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25]
FIELD_COUNTS = {
    "wheel": 3, "cipher": 1, "lock": 3, "open": 3, "print": 1, "same": 2,
    "list": 0, "count": 1, "index": 2, "repeats": 2, "slide": 2, "learn": 1,
    "forget": 0, "keys": 2, "break": 3, "words": 0,
    "steps": 1,
}
# The other number of fields that some commands can have.
LONG_COUNTS = {"lock": 5, "open": 5}
STEP_COUNTS = {
    "shift": 1, "affine": 2, "mirror": 0, "swap": 1, "vigenere": 1, "auto": 1,
    "turn": 1, "rails": 1, "columns": 1, "square": 1,
    "beaufort": 1, "use": 1,
}
J = 9
Q = 16
X = 23


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields

def read_name(field):
    if len(field) > 12 or field[0] not in SMALL:
        raise Failure(f"bad field {field}")
    for ch in field:
        if ch not in SMALL and ch not in DIGITS:
            raise Failure(f"bad field {field}")
    return field


def read_number(field, low, high):
    for ch in field:
        if ch not in DIGITS:
            raise Failure(f"bad field {field}")
    value = int(field)
    if value < low or value > high:
        raise Failure(f"bad field {field}")
    return value


def is_capitals(field, longest):
    if len(field) == 0 or len(field) > longest:
        return False
    for ch in field:
        if ch not in CAPITALS:
            return False
    return True


def numbers_of(text):
    return [ord(ch) - 65 for ch in text]


def letters_of(numbers):
    return "".join([CAPITALS[n] for n in numbers])


def read_key(field):
    if not is_capitals(field, 20):
        raise Failure(f"bad field {field}")
    return numbers_of(field)


# ---------------------------------------------------------------- steps

def mixed_alphabet(key):
    """The letters of the key, each once, then all other letters."""
    table = []
    for letter in key + list(range(26)):
        if letter not in table:
            table.append(letter)
    return table


def inverse_table(table):
    result = [0] * len(table)
    for i, letter in enumerate(table):
        result[letter] = i
    return result


def substitute(text, table):
    return [table[x] for x in text]


def permute(text, order, back):
    """Read the text in the given order of positions, or take this back."""
    if not back:
        return [text[i] for i in order]
    result = [0] * len(text)
    for k, i in enumerate(order):
        result[i] = text[k]
    return result


def turn_order(length, size):
    order = []
    for start in range(0, length, size):
        for i in range(min(start + size, length) - 1, start - 1, -1):
            order.append(i)
    return order


def rails_order(length, rails):
    period = 2 * rails - 2
    rows = [[] for _ in range(rails)]
    for i in range(length):
        row = i % period
        if row >= rails:
            row = period - row
        rows[row].append(i)
    order = []
    for places in rows:
        order.extend(places)
    return order


def columns_order(length, key):
    width = len(key)
    order = []
    for letter in range(26):
        for column in range(width):
            if key[column] == letter:
                order.extend(range(column, length, width))
    return order


def vigenere(text, key, back):
    sign = 1
    if back:
        sign = -1
    size = len(key)
    return [(x + sign * key[i % size]) % 26 for i, x in enumerate(text)]


def beaufort(text, key):
    """Take every letter from its key letter; doing it again takes it back."""
    size = len(key)
    return [(key[i % size] - x) % 26 for i, x in enumerate(text)]


def autokey(text, key, back):
    size = len(key)
    result = []
    for i, x in enumerate(text):
        if i < size:
            k = key[i]
        elif back:
            k = result[i - size]
        else:
            k = text[i - size]
        if back:
            result.append((x - k) % 26)
        else:
            result.append((x + k) % 26)
    return result


def square_table(key):
    cleaned = []
    for letter in key:
        if letter == J:
            letter = J - 1
        cleaned.append(letter)
    return [letter for letter in mixed_alphabet(cleaned) if letter != J]


def make_pairs(text):
    letters = []
    for letter in text:
        if letter == J:
            letter = J - 1
        letters.append(letter)
    pairs = []
    i = 0
    while i < len(letters):
        first = letters[i]
        if i + 1 < len(letters) and letters[i + 1] != first:
            pairs.append((first, letters[i + 1]))
            i += 2
        else:
            filler = X
            if first == X:
                filler = Q
            pairs.append((first, filler))
            i += 1
    return pairs


def square(text, key, back):
    table = square_table(key)
    places = [0] * 26
    for i, letter in enumerate(table):
        places[letter] = i
    move = 1
    if back:
        move = 4
    result = []
    for first, second in make_pairs(text):
        row1 = places[first] // 5
        col1 = places[first] % 5
        row2 = places[second] // 5
        col2 = places[second] % 5
        if row1 == row2:
            col1 = (col1 + move) % 5
            col2 = (col2 + move) % 5
        elif col1 == col2:
            row1 = (row1 + move) % 5
            row2 = (row2 + move) % 5
        else:
            col1, col2 = col2, col1
        result.append(table[row1 * 5 + col1])
        result.append(table[row2 * 5 + col2])
    return result


class Wheel:
    def __init__(self, order, turnover):
        self.order = order
        self.turnover = turnover
        self.reverse = inverse_table(order)


def through_wheels(text, start, wheels, back):
    positions = list(start)
    count = len(wheels)
    result = []
    for letter in text:
        x = letter
        if back:
            for i in range(count - 1, -1, -1):
                p = positions[i]
                x = (wheels[i].reverse[(x + p) % 26] - p) % 26
        else:
            for i in range(count):
                p = positions[i]
                x = (wheels[i].order[(x + p) % 26] - p) % 26
        result.append(x)
        for i in range(count):
            positions[i] = (positions[i] + 1) % 26
            if positions[i] != wheels[i].turnover:
                break
    return result


class Step:
    def __init__(self, kind, args):
        self.kind = kind
        self.args = args
        self.key = []
        self.first = 0
        self.second = 0
        self.wheels = []
        self.steps = []

    def show(self):
        """The step as it is printed, without leading zeros."""
        fields = [self.kind]
        for arg in self.args:
            if arg[0] in DIGITS:
                fields.append(str(int(arg)))
            else:
                fields.append(arg)
        return " ".join(fields)

    def apply(self, text, back):
        kind = self.kind
        if kind == "shift":
            amount = self.first
            if back:
                amount = -amount
            return [(x + amount) % 26 for x in text]
        if kind == "affine":
            table = [(self.first * x + self.second) % 26 for x in range(26)]
            if back:
                table = inverse_table(table)
            return substitute(text, table)
        if kind == "mirror":
            return [25 - x for x in text]
        if kind == "swap":
            table = mixed_alphabet(self.key)
            if back:
                table = inverse_table(table)
            return substitute(text, table)
        if kind == "vigenere":
            return vigenere(text, self.key, back)
        if kind == "beaufort":
            return beaufort(text, self.key)
        if kind == "auto":
            return autokey(text, self.key, back)
        if kind == "turn":
            return permute(text, turn_order(len(text), self.first), back)
        if kind == "rails":
            return permute(text, rails_order(len(text), self.first), back)
        if kind == "columns":
            return permute(text, columns_order(len(text), self.key), back)
        if kind == "square":
            return square(text, self.key, back)
        if kind == "use":
            return apply_steps(self.steps, text, back)
        return through_wheels(text, self.key, self.wheels, back)


def apply_steps(steps, text, back):
    """Do all steps, or take them back from the last to the first one."""
    if back:
        for i in range(len(steps) - 1, -1, -1):
            text = steps[i].apply(text, True)
    else:
        for step in steps:
            text = step.apply(text, False)
    return text


def show_steps(steps, depth):
    """The lines for the steps, each use followed by the steps it stands for."""
    lines = []
    for step in steps:
        lines.append("  " * depth + step.show())
        lines.extend(show_steps(step.steps, depth + 1))
    return lines


# ---------------------------------------------------------------- analysis

def coincidence(text):
    """How likely two letters are the same, in units of 0.0001."""
    length = len(text)
    if length < 2:
        return 0
    counts = [0] * 26
    for x in text:
        counts[x] += 1
    total = 0
    for c in counts:
        total += c * (c - 1)
    return total * 10000 // (length * (length - 1))


def arrangements(letters):
    """All orders of the letters, in ASCII order if the letters are sorted."""
    if len(letters) == 0:
        return [[]]
    result = []
    for i, letter in enumerate(letters):
        for rest in arrangements(letters[:i] + letters[i + 1:]):
            result.append([letter] + rest)
    return result


class Language:
    """What was learned about the language."""

    def __init__(self):
        self.counts = [0] * 26
        self.pairs = [0] * 676
        self.learned = False

    def learn(self, text):
        for i, x in enumerate(text):
            self.counts[x] += 1
            if i > 0:
                self.pairs[text[i - 1] * 26 + x] += 1
        self.learned = True

    def score(self, text):
        total = 0
        for i in range(1, len(text)):
            total += self.pairs[text[i - 1] * 26 + text[i]]
        return total

    def best_letter(self, group, sign):
        """The key letter that explains a group best.

        It stands for the plain letter sign * (letter - key letter), so that
        sign is 1 for vigenere and -1 for beaufort.
        """
        histogram = [0] * 26
        for x in group:
            histogram[x] += 1
        best = 0
        best_score = -1
        for key_letter in range(26):
            total = 0
            for letter in range(26):
                plain = sign * (letter - key_letter) % 26
                total += histogram[letter] * self.counts[plain]
            if total > best_score:
                best = key_letter
                best_score = total
        return best

    def find_key(self, text, length, sign):
        return [self.best_letter(text[i::length], sign) for i in range(length)]


class Guess:
    """The best text found by break so far."""

    def __init__(self, language):
        self.language = language
        self.score = -1
        self.text = []
        self.values = ""

    def offer(self, text, values):
        score = self.language.score(text)
        if score > self.score:
            self.score = score
            self.text = text
            self.values = values


def break_cipher(language, text, kind):
    guess = Guess(language)
    length = len(text)
    if kind == "shift":
        for n in range(26):
            guess.offer([(x - n) % 26 for x in text], str(n))
    elif kind == "rails":
        for n in range(2, 21):
            guess.offer(permute(text, rails_order(length, n), True), str(n))
    elif kind == "turn":
        for n in range(2, 21):
            guess.offer(permute(text, turn_order(length, n), True), str(n))
    elif kind == "affine":
        for factor in AFFINE_FACTORS:
            for n in range(26):
                table = inverse_table([(factor * x + n) % 26 for x in range(26)])
                guess.offer(substitute(text, table), f"{factor} {n}")
    elif kind == "columns":
        for width in range(1, 6):
            for key in arrangements(list(range(width))):
                order = columns_order(length, key)
                guess.offer(permute(text, order, True), letters_of(key))
    elif kind == "beaufort":
        for width in range(1, min(20, length) + 1):
            key = language.find_key(text, width, -1)
            guess.offer(beaufort(text, key), letters_of(key))
    else:
        for width in range(1, min(20, length) + 1):
            key = language.find_key(text, width, 1)
            guess.offer(vigenere(text, key, True), letters_of(key))
    return guess


def by_frequency(counts):
    return sorted(range(26), key=lambda letter: (-counts[letter], letter))


def break_swap(language, text):
    counts = [0] * 26
    for x in text:
        counts[x] += 1
    meaning = [0] * 26
    for cipher_letter, plain_letter in zip(by_frequency(counts), by_frequency(language.counts)):
        meaning[cipher_letter] = plain_letter
    bigrams = {}
    for i in range(1, len(text)):
        code = text[i - 1] * 26 + text[i]
        bigrams[code] = bigrams.get(code, 0) + 1
    found = [(code // 26, code % 26, n) for code, n in bigrams.items()]
    pairs = language.pairs

    def total():
        result = 0
        for first, second, n in found:
            result += n * pairs[meaning[first] * 26 + meaning[second]]
        return result

    score = total()
    changed = True
    while changed:
        changed = False
        for a in range(26):
            for b in range(a + 1, 26):
                meaning[a], meaning[b] = meaning[b], meaning[a]
                new_score = total()
                if new_score > score:
                    score = new_score
                    changed = True
                else:
                    meaning[a], meaning[b] = meaning[b], meaning[a]
    guess = Guess(language)
    guess.score = score
    guess.text = substitute(text, meaning)
    guess.values = letters_of(inverse_table(meaning))
    return guess


# ---------------------------------------------------------------- words

def fits(key, word, forward, backward):
    """Extend the mapping so that key stands for word; return the new letters."""
    added = []
    for k, w in zip(key, word):
        if k in forward:
            if forward[k] != w:
                break
        elif w in backward:
            break
        else:
            forward[k] = w
            backward[w] = k
            added.append(k)
    else:
        return True, added
    return False, added


def pattern(word):
    first = {}
    result = []
    for ch in word:
        if ch not in first:
            first[ch] = len(first)
        result.append(str(first[ch]))
    return ",".join(result)


class Search:
    def __init__(self, keys, candidates):
        self.keys = keys
        self.candidates = candidates
        self.forward = {}
        self.backward = {}
        self.chosen = []
        self.shown = []
        self.count = 0

    def run(self, index):
        if index == len(self.keys):
            self.count += 1
            if len(self.shown) < 5:
                self.shown.append(" ".join(self.chosen))
            return
        key = self.keys[index]
        for word in self.candidates[index]:
            good, added = fits(key, word, self.forward, self.backward)
            if good:
                self.chosen.append(word)
                self.run(index + 1)
                self.chosen.pop()
            for k in added:
                del self.backward[self.forward[k]]
                del self.forward[k]


# ---------------------------------------------------------------- program

class Program:
    def __init__(self, lines):
        self.lines = lines
        self.position = 0
        self.texts = {}
        self.wheels = {}
        self.wheel_texts = {}
        self.ciphers = {}
        self.language = Language()
        self.words = set()

    def run(self):
        while self.position < len(self.lines):
            words = self.lines[self.position].split()
            self.position += 1
            if len(words) == 0 or words[0].startswith("#"):
                continue
            number = self.position
            try:
                self.command(words[0], words[1:])
            except Failure as failure:
                print(f"line {number}: {failure.message}")

    def block(self):
        body = []
        while self.position < len(self.lines):
            words = self.lines[self.position].split()
            self.position += 1
            if len(words) == 1 and words[0] == "end":
                return body, True
            if len(words) > 0 and not words[0].startswith("#"):
                body.append((self.position, words))
        return body, False

    def command(self, word, args):
        if word == "text":
            if len(args) < 2:
                raise Failure("wrong number of fields")
            self.add_text(args)
            return
        if word == "fit":
            if len(args) == 0:
                raise Failure("wrong number of fields")
            self.fit(args)
            return
        if word not in FIELD_COUNTS:
            raise Failure(f"unknown command {word}")
        body = []
        ended = True
        if word == "cipher" or word == "words":
            body, ended = self.block()
        count = FIELD_COUNTS[word]
        if len(args) != count and len(args) != LONG_COUNTS.get(word, count):
            raise Failure("wrong number of fields")
        if word == "cipher":
            name = read_name(args[0])
            if not ended:
                raise Failure("cipher without end")
            self.add_cipher(name, body)
        elif word == "words":
            if not ended:
                raise Failure("words without end")
            self.add_words(body)
        elif word == "wheel":
            self.add_wheel(args)
        elif word == "lock" or word == "open":
            self.lock(args, word == "open")
        elif word == "steps":
            self.print_steps(read_name(args[0]))
        elif word == "print":
            self.print_text(self.find_text(read_name(args[0])))
        elif word == "same":
            self.same(args)
        elif word == "list":
            self.list_all()
        elif word == "count":
            self.count(self.find_text(read_name(args[0])))
        elif word == "index":
            name = read_name(args[0])
            longest = read_number(args[1], 1, 20)
            self.index(self.find_text(name), longest)
        elif word == "repeats":
            name = read_name(args[0])
            size = read_number(args[1], 3, 10)
            self.repeats(self.find_text(name), size)
        elif word == "slide":
            self.slide(args)
        elif word == "learn":
            self.language.learn(self.find_text(read_name(args[0])))
        elif word == "forget":
            self.language = Language()
            self.words = set()
        elif word == "keys":
            self.keys(args)
        else:
            self.break_text(args)

    def find_text(self, name):
        if name not in self.texts:
            raise Failure(f"no text {name}")
        return self.texts[name]

    def find_cipher(self, name):
        if name not in self.ciphers:
            raise Failure(f"no cipher {name}")
        return self.ciphers[name]

    def keep(self, name, text):
        self.texts[name] = text
        print(f"text {name}: {len(text)} letters")

    def add_text(self, args):
        name = read_name(args[0])
        letters = []
        for word in args[1:]:
            for ch in word.upper():
                if ch in CAPITALS:
                    letters.append(ord(ch) - 65)
                elif ch in DIGITS:
                    letters.extend(numbers_of(DIGIT_WORDS[int(ch)]))
        if len(letters) == 0:
            raise Failure("no letters")
        self.keep(name, letters)

    def add_wheel(self, args):
        name = read_name(args[0])
        order = args[1]
        if len(order) != 26 or not is_capitals(order, 26) or len(set(order)) != 26:
            raise Failure(f"bad field {order}")
        letter = args[2]
        if not is_capitals(letter, 1):
            raise Failure(f"bad field {letter}")
        self.wheels[name] = Wheel(numbers_of(order), ord(letter) - 65)
        self.wheel_texts[name] = order + " " + letter

    def parse_step(self, words):
        kind = words[0]
        args = words[1:]
        step = Step(kind, args)
        if kind == "wheels":
            if len(args) < 2:
                raise Failure("wrong number of fields")
            if not is_capitals(args[0], 5):
                raise Failure(f"bad field {args[0]}")
            names = [read_name(field) for field in args[1:]]
            for name in names:
                if name not in self.wheels:
                    raise Failure(f"no wheel {name}")
                step.wheels.append(self.wheels[name])
            step.key = numbers_of(args[0])
            if len(names) != len(step.key):
                raise Failure(f"{len(names)} wheels but {len(step.key)} letters")
            return step
        if kind not in STEP_COUNTS:
            raise Failure(f"unknown step {kind}")
        if len(args) != STEP_COUNTS[kind]:
            raise Failure("wrong number of fields")
        if kind == "shift":
            step.first = read_number(args[0], 0, 25)
        elif kind == "affine":
            step.first = read_number(args[0], 1, 25)
            if step.first not in AFFINE_FACTORS:
                raise Failure(f"bad field {args[0]}")
            step.second = read_number(args[1], 0, 25)
        elif kind == "turn" or kind == "rails":
            step.first = read_number(args[0], 2, 20)
        elif kind == "use":
            step.steps = self.find_cipher(read_name(args[0]))
        elif kind != "mirror":
            step.key = read_key(args[0])
        return step

    def add_cipher(self, name, body):
        if len(body) == 0:
            raise Failure("cipher has no steps")
        steps = []
        good = True
        for number, words in body:
            try:
                steps.append(self.parse_step(words))
            except Failure as failure:
                print(f"line {number}: {failure.message}")
                good = False
        if good:
            self.ciphers[name] = steps

    def lock(self, args, back):
        name = read_name(args[0])
        cipher = read_name(args[1])
        source = read_name(args[2])
        first = 1
        last = 0
        has_range = len(args) > 3
        if has_range:
            first = read_number(args[3], 1, 9999)
            last = read_number(args[4], 1, 9999)
        steps = self.find_cipher(cipher)
        text = self.find_text(source)
        if not has_range:
            last = len(text)
        elif first > last:
            raise Failure(f"{first} is after {last}")
        elif last > len(text):
            raise Failure(f"text {source} has only {len(text)} letters")
        changed = apply_steps(steps, text[first - 1:last], back)
        self.keep(name, text[:first - 1] + changed + text[last:])

    def print_steps(self, name):
        steps = self.find_cipher(name)
        print(f"cipher {name}")
        for line in show_steps(steps, 1):
            print(line)
        print("end")

    def print_text(self, text):
        letters = letters_of(text)
        for start in range(0, len(letters), 50):
            line = letters[start:start + 50]
            groups = [line[i:i + 5] for i in range(0, len(line), 5)]
            print(f"{start + 1:4d} " + " ".join(groups))

    def same(self, args):
        first_name = read_name(args[0])
        second_name = read_name(args[1])
        first = self.find_text(first_name)
        second = self.find_text(second_name)
        if first == second:
            print("same text")
            return
        shorter = min(len(first), len(second))
        matches = 0
        for i in range(shorter):
            if first[i] == second[i]:
                matches += 1
        print(f"{matches} of {shorter} letters are the same")

    def list_all(self):
        for name in sorted(self.texts):
            print(f"text {name}: {len(self.texts[name])} letters")
        for name in sorted(self.wheel_texts):
            print(f"wheel {name}: {self.wheel_texts[name]}")
        for name in sorted(self.ciphers):
            print(f"cipher {name}: {len(self.ciphers[name])} steps")
        if len(self.texts) + len(self.wheels) + len(self.ciphers) == 0:
            print("nothing here")

    def count(self, text):
        counts = [0] * 26
        for x in text:
            counts[x] += 1
        order = [letter for letter in by_frequency(counts) if counts[letter] > 0]
        most = counts[order[0]]
        for i, letter in enumerate(order):
            n = counts[letter]
            tenths = n * 1000 // len(text)
            percent = f"{tenths // 10}.{tenths % 10}"
            stars = 20
            if i > 0:
                stars = (20 * n + most - 1) // most
            bar = "*" * stars
            print(f"{CAPITALS[letter]} {n:5d} {percent:>5}% {bar}")
        missing = [letter for letter in range(26) if counts[letter] == 0]
        if len(missing) > 0:
            print("missing: " + letters_of(missing))

    def index(self, text, longest):
        best = 1
        best_value = -1
        for period in range(1, longest + 1):
            total = 0
            for start in range(period):
                total += coincidence(text[start::period])
            value = total // period
            print(f"{period:2d} {value // 10000}.{value % 10000:04d}")
            if value > best_value:
                best = period
                best_value = value
        print(f"best {best}")

    def repeats(self, text, size):
        letters = letters_of(text)
        places = {}
        for start in range(len(letters) - size + 1):
            group = letters[start:start + size]
            if group not in places:
                places[group] = []
            places[group].append(start + 1)
        found = [(group, at) for group, at in places.items() if len(at) > 1]
        if len(found) == 0:
            print("no repeats")
            return
        found.sort(key=lambda entry: (-len(entry[1]), entry[1][0]))
        for group, at in found[:10]:
            print(group + " at " + ", ".join([str(place) for place in at]))
        if len(found) > 10:
            print(f"{len(found) - 10} more")
        divides = [0] * 21
        gaps = 0
        for _, at in found:
            for i in range(1, len(at)):
                gap = at[i] - at[i - 1]
                gaps += 1
                for d in range(2, 21):
                    if gap % d == 0:
                        divides[d] += 1
        best = sorted(range(2, 21), key=lambda d: (-divides[d], -d))
        parts = [f"{d} divides {divides[d]}" for d in best[:3]]
        print(f"{gaps} gaps, " + ", ".join(parts))

    def slide(self, args):
        first_name = read_name(args[0])
        second_name = read_name(args[1])
        first = self.find_text(first_name)
        second = self.find_text(second_name)
        best = 0
        best_count = -1
        for distance in range(len(second)):
            equal = 0
            for k in range(min(len(first), len(second) - distance)):
                if first[k] == second[k + distance]:
                    equal += 1
            if equal > best_count:
                best = distance
                best_count = equal
        print(f"{best_count} equal letters at distance {best}")

    def keys(self, args):
        name = read_name(args[0])
        length = read_number(args[1], 1, 20)
        text = self.find_text(name)
        if not self.language.learned:
            raise Failure("nothing learned yet")
        if len(text) < length:
            raise Failure(f"text {name} is too short")
        print("key " + letters_of(self.language.find_key(text, length, 1)))

    def break_text(self, args):
        source = read_name(args[0])
        kind = args[1]
        if kind not in KINDS:
            raise Failure(f"bad field {kind}")
        name = read_name(args[2])
        text = self.find_text(source)
        if not self.language.learned:
            raise Failure("nothing learned yet")
        if kind == "swap":
            guess = break_swap(self.language, text)
        else:
            guess = break_cipher(self.language, text, kind)
        print(f"{kind} {guess.values}, score {guess.score}")
        self.keep(name, guess.text)

    def add_words(self, body):
        new_words = []
        good = True
        for number, words in body:
            for word in words:
                if not is_capitals(word, 20):
                    print(f"line {number}: bad word {word}")
                    good = False
                    break
                new_words.append(word)
        if good:
            for word in new_words:
                self.words.add(word)
            print(f"{len(self.words)} words")

    def fit(self, args):
        for field in args:
            read_key(field)
        if len(self.words) == 0:
            raise Failure("no words")
        by_pattern = {}
        for word in sorted(self.words):
            shape = pattern(word)
            if shape not in by_pattern:
                by_pattern[shape] = []
            by_pattern[shape].append(word)
        candidates = [by_pattern.get(pattern(key), []) for key in args]
        search = Search(args, candidates)
        search.run(0)
        for line in search.shown:
            print(line)
        print(f"{search.count} solutions")


def main():
    Program(sys.stdin.read().split("\n")).run()


main()
