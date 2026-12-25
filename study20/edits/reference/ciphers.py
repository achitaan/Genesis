"""Encrypt, decrypt and break old ciphers."""
import re
import sys

A = ord("A")
SIZE = 26
GROUPS = 10
DIGITS = "ZERO ONE TWO THREE FOUR FIVE SIX SEVEN EIGHT NINE".split()


class Problem(Exception):
    pass


def to_numbers(text):
    return [ord(c) - A for c in text.upper()]


def to_text(numbers):
    return "".join(chr(n + A) for n in numbers)


def join(items):
    return ", ".join(map(str, items))



# ------------------------------------------------------------- steps
def inverse(factor):
    """What takes back a multiplication by factor, or None."""
    for candidate in range(SIZE):
        if factor * candidate % SIZE == 1:
            return candidate
    return None


def swap(table, numbers, back):
    if back:
        other = [0] * SIZE
        for plain, secret in enumerate(table):
            other[secret] = plain
        table = other
    return [table[n] for n in numbers]


def key_alphabet(word, size=SIZE):
    """The letters of the word without repeats, then all others."""
    numbers = to_numbers(word) + list(range(SIZE))
    if size < SIZE:
        numbers = [8 if n == 9 else n for n in numbers]
    return list(dict.fromkeys(numbers))


def do_shift(numbers, back, amount):
    return swap([(n + amount) % SIZE for n in range(SIZE)], numbers, back)


def do_affine(numbers, back, factor, amount):
    return swap([(n * factor + amount) % SIZE for n in range(SIZE)], numbers, back)


def do_mirror(numbers, _):
    return [SIZE - 1 - n for n in numbers]


def do_swap(numbers, back, word):
    return swap(key_alphabet(word), numbers, back)


def do_vigenere(numbers, back, word):
    key = to_numbers(word)
    sign = -1 if back else 1
    return [(n + sign * key[k % len(key)]) % SIZE for k, n in enumerate(numbers)]


def do_beaufort(numbers, _, word):
    key = to_numbers(word)
    return [(key[k % len(key)] - n) % SIZE for k, n in enumerate(numbers)]


def do_auto(numbers, back, word):
    key = to_numbers(word)
    result = []
    for k, n in enumerate(numbers):
        result.append((n - key[k] if back else n + key[k]) % SIZE)
        key.append(result[-1] if back else n)
    return result


def arrange(numbers, places, back):
    """places: which place of the input every letter of the output has."""
    if not back:
        return [numbers[place] for place in places]
    result = [0] * len(numbers)
    for number, place in zip(numbers, places):
        result[place] = number
    return result


def do_rails(numbers, back, rails):
    period = 2 * rails - 2
    rows = [[] for _ in range(rails)]
    for k in range(len(numbers)):
        spot = k % period
        rows[min(spot, period - spot)].append(k)
    return arrange(numbers, [k for row in rows for k in row], back)


def do_columns(numbers, back, word):
    order = sorted(range(len(word)), key=lambda k: (word[k], k))
    places = [k for column in order for k in range(column, len(numbers), len(word))]
    return arrange(numbers, places, back)


def do_turn(numbers, _, size):
    result = []
    for begin in range(0, len(numbers), size):
        result += numbers[begin:begin + size][::-1]
    return result


def do_square(numbers, back, word):
    """Playfair, with J as I and X or Q as filling letters."""
    square = key_alphabet(word, 25)
    spots = {number: divmod(k, 5) for k, number in enumerate(square)}
    numbers = [8 if n == 9 else n for n in numbers]
    pairs, k = [], 0
    while k < len(numbers):
        first = numbers[k]
        filler = 16 if first == 23 else 23
        second = numbers[k + 1] if k + 1 < len(numbers) else filler
        if first == second:
            second = filler
            k += 1
        else:
            k += 2
        pairs.append((first, second))
    step = 4 if back else 1
    result = []
    for first, second in pairs:
        (row1, col1), (row2, col2) = spots[first], spots[second]
        if row1 == row2:
            col1, col2 = (col1 + step) % 5, (col2 + step) % 5
        elif col1 == col2:
            row1, row2 = (row1 + step) % 5, (row2 + step) % 5
        else:
            col1, col2 = col2, col1
        result += [square[5 * row1 + col1], square[5 * row2 + col2]]
    return result


class Wheel:
    def __init__(self, title, order, notch):
        self.title = title
        self.table = to_numbers(order)
        self.notch = to_numbers(notch)[0]
        self.order = order


def do_wheels(numbers, back, wheels, starts):
    places = to_numbers(starts)
    tables = []
    for wheel in wheels:
        ways = [0] * SIZE
        for plain, secret in enumerate(wheel.table):
            ways[secret] = plain
        tables.append(ways if back else wheel.table)
    order = list(range(len(wheels)))
    if back:
        order.reverse()
    result = []
    for n in numbers:
        for k in order:
            n = (tables[k][(n + places[k]) % SIZE] - places[k]) % SIZE
        result.append(n)
        for k, wheel in enumerate(wheels):
            places[k] = (places[k] + 1) % SIZE
            if places[k] != wheel.notch:
                break
    return result


class Cipher:
    """Steps: pairs of the word of a step and its values."""

    def __init__(self, title, steps):
        self.title, self.steps = title, steps

    def crypt(self, numbers, back):
        for word, values in reversed(self.steps) if back else self.steps:
            numbers = STEPS[word](numbers, back, *values)
        return numbers

    def listing(self, depth=1):
        lines = []
        for word, values in self.steps:
            inner = []
            if word == "use":
                values, inner = [values[0].title], values[0].listing(depth + 1)
            elif word == "wheels":
                values = [values[1]] + [wheel.title for wheel in values[0]]
            lines += ["  " * depth + " ".join([word] + list(map(str, values)))] + inner
        return lines


def do_use(numbers, back, cipher):
    return cipher.crypt(numbers, back)


STEPS = {"shift": do_shift, "affine": do_affine, "mirror": do_mirror, "swap": do_swap, "vigenere": do_vigenere, "auto": do_auto,
         "rails": do_rails, "columns": do_columns, "turn": do_turn, "square": do_square, "wheels": do_wheels,
         "beaufort": do_beaufort, "use": do_use}


# --------------------------------------------------------- statistics
def counts_of(numbers):
    counts = [0] * SIZE
    for n in numbers:
        counts[n] += 1
    return counts


def coincidence(numbers):
    """In ten-thousandths, rounded down."""
    pairs = sum(c * (c - 1) for c in counts_of(numbers))
    total = len(numbers) * (len(numbers) - 1)
    return 10000 * pairs // total if total else 0


def four_digits(value):
    return "%d.%04d" % divmod(value, 10000)


class Model:
    """What was learned about a language."""

    def __init__(self):
        self.letters = [0] * SIZE
        self.pairs = [[0] * SIZE for _ in range(SIZE)]

    def learn(self, numbers):
        for n in numbers:
            self.letters[n] += 1
        for a, b in zip(numbers, numbers[1:]):
            self.pairs[a][b] += 1

    def score(self, counts):
        return sum(a * b for a, b in zip(self.letters, counts))

    def pair_score(self, numbers):
        return sum(self.pairs[a][b] for a, b in zip(numbers, numbers[1:]))

    def best_shift(self, numbers):
        """The amount of a shift that explains the letters best."""
        counts = counts_of(numbers)
        return max(range(SIZE), key=lambda s: (self.score(counts[s:] + counts[:s]), -s))

    def best_mirror(self, numbers):
        """The letter of a beaufort key that explains the letters best."""
        counts = counts_of(numbers)
        return max(range(SIZE), key=lambda k: (self.score([counts[(k - n) % SIZE] for n in range(SIZE)]), -k))


# ----------------------------------------------------------- reading
def number(low, high):
    return lambda field: int(field) if re.fullmatch("[0-9]+", field) and low <= int(field) <= high else None


def name(field):
    return field if re.fullmatch("[a-z][a-z0-9]{0,11}", field) else None


def pattern(expression):
    return lambda field: field if re.fullmatch(expression, field) else None


def factor_of(field):
    value = number(1, 25)(field)
    return value if value and inverse(value) else None


def alphabet(field):
    return field if len(field) == SIZE and set(to_numbers(field)) == set(range(SIZE)) and field.isupper() else None


KEY = pattern("[A-Z]{1,20}")
COMMANDS = {
    "text": (name, None), "wheel": (name, alphabet, pattern("[A-Z]")), "cipher": (name,), "steps": (name,),
    "lock": (name, name, name, number(1, 9999), number(1, 9999)), "open": (name, name, name, number(1, 9999), number(1, 9999)), "print": (name,), "same": (name, name), "count": (name,), "index": (name, number(1, 20)),
    "repeats": (name, number(3, 10)), "forget": (), "learn": (name,), "keys": (name, number(1, 20)), "slide": (name, name),
    "break": (name, pattern("shift|affine|rails|turn|vigenere|beaufort|columns|swap"), name), "words": (), "fit": (None,),
    "list": (),
}
FORMS = {
    "shift": (number(0, 25),), "affine": (factor_of, number(0, 25)), "mirror": (), "swap": (KEY,), "vigenere": (KEY,), "auto": (KEY,),
    "rails": (number(2, 20),), "columns": (KEY,), "turn": (number(2, 20),), "square": (KEY,), "wheels": (pattern("[A-Z]{1,5}"), None),
    "beaufort": (KEY,), "use": (name,),
}


def read_fields(words, forms, what):
    """The values of the fields; None at the end of a form stands for one or more fields."""
    if words[0] not in forms:
        raise Problem("unknown %s %s" % (what, words[0]))
    form, fields = forms[words[0]], words[1:]
    many = bool(form) and form[-1] is None
    short = words[0] in ("lock", "open") and len(fields) == len(form) - 2
    if (len(fields) < len(form) and not short) or (len(fields) > len(form) and not many):
        raise Problem("wrong number of fields")
    values = []
    for k, field in enumerate(fields):
        read = form[k] if k < len(form) else None
        if read is None:
            read = {"text": lambda f: f, "fit": KEY, "wheels": name}[words[0]]
        value = read(field)
        if value is None:
            raise Problem("bad field " + field)
        values.append(value)
    return values


class Shell:
    def __init__(self, text):
        self.lines = [line.split() for line in text.split("\n")]
        self.out = []
        self.texts, self.wheels, self.ciphers = {}, {}, {}
        self.model = Model()
        self.words = []

    def say(self, text):
        self.out.append(text)

    def error(self, line, text):
        self.say("line %d: %s" % (line, text))

    def run(self):
        spot = 0
        while spot < len(self.lines):
            words, line = self.lines[spot], spot + 1
            spot += 1
            if not words or words[0][0] == "#":
                continue
            block, ended = [], words[0] not in ("cipher", "words")
            while spot < len(self.lines) and not ended:
                inner = self.lines[spot]
                spot += 1
                ended = inner == ["end"]
                if inner and inner[0][0] != "#" and not ended:
                    block.append((spot, inner))
            try:
                values = read_fields(words, COMMANDS, "command")
                if not ended:
                    raise Problem(words[0] + " without end")
                if words[0] in ("cipher", "words"):
                    values.append(block)
                getattr(self, "do_" + words[0])(*values)
            except Problem as problem:
                self.error(line, problem)

    def text(self, title):
        if title not in self.texts:
            raise Problem("no text " + title)
        return self.texts[title]

    def keep(self, title, numbers):
        self.texts[title] = numbers
        self.say("text %s: %d letters" % (title, len(numbers)))

    # ------------------------------------------------ texts and ciphers
    def do_text(self, title, *words):
        spoken = re.sub("[0-9]", lambda digit: DIGITS[int(digit.group())], "".join(words))
        letters = re.sub("[^A-Z]", "", spoken.upper())
        if not letters:
            raise Problem("no letters")
        self.keep(title, to_numbers(letters))

    def do_wheel(self, title, order, notch):
        self.wheels[title] = Wheel(title, order, notch)

    def do_cipher(self, title, block):
        if not block:
            raise Problem("cipher has no steps")
        before, steps = len(self.out), []
        for line, words in block:
            try:
                values = read_fields(words, FORMS, "step")
                if words[0] == "wheels":
                    values = [self.known_wheels(values[1:], values[0]), values[0]]
                elif words[0] == "use":
                    values = [self.cipher(values[0])]
                steps.append((words[0], values))
            except Problem as problem:
                self.error(line, problem)
        if len(self.out) == before:
            self.ciphers[title] = Cipher(title, steps)

    def known_wheels(self, titles, starts):
        for title in titles:
            if title not in self.wheels:
                raise Problem("no wheel " + title)
        if len(titles) != len(starts):
            raise Problem("%d wheels but %d letters" % (len(titles), len(starts)))
        return [self.wheels[title] for title in titles]

    def cipher(self, title):
        if title not in self.ciphers:
            raise Problem("no cipher " + title)
        return self.ciphers[title]

    def crypt(self, target, title, source, span, back):
        cipher, numbers = self.cipher(title), self.text(source)
        first, last = span or (1, len(numbers))
        if first > last:
            raise Problem("%d is after %d" % (first, last))
        if last > len(numbers):
            raise Problem("text %s has only %d letters" % (source, len(numbers)))
        self.keep(target, numbers[:first - 1] + cipher.crypt(numbers[first - 1:last], back) + numbers[last:])

    def do_lock(self, target, title, source, *span):
        self.crypt(target, title, source, span, False)

    def do_open(self, target, title, source, *span):
        self.crypt(target, title, source, span, True)

    def do_steps(self, title):
        self.out += ["cipher " + title] + self.cipher(title).listing() + ["end"]

    def do_print(self, title):
        text = to_text(self.text(title))
        groups = [text[k:k + 5] for k in range(0, len(text), 5)]
        for k in range(0, len(groups), GROUPS):
            self.say("%4d %s" % (5 * k + 1, " ".join(groups[k:k + GROUPS])))

    def do_same(self, one, two):
        a, b = self.text(one), self.text(two)
        equal = sum(x == y for x, y in zip(a, b))
        self.say("same text" if a == b else "%d of %d letters are the same" % (equal, min(len(a), len(b))))

    def do_list(self):
        for title in sorted(self.texts):
            self.say("text %s: %d letters" % (title, len(self.texts[title])))
        for title in sorted(self.wheels):
            wheel = self.wheels[title]
            self.say("wheel %s: %s %s" % (title, wheel.order, to_text([wheel.notch])))
        for title in sorted(self.ciphers):
            self.say("cipher %s: %d steps" % (title, len(self.ciphers[title].steps)))
        if not self.texts and not self.wheels and not self.ciphers:
            self.say("nothing here")

    # ------------------------------------------------------- statistics
    def do_count(self, title):
        numbers = self.text(title)
        counts = counts_of(numbers)
        most = max(counts)
        for n in sorted(range(SIZE), key=lambda n: (-counts[n], n)):
            if counts[n]:
                share = 1000 * counts[n] // len(numbers)
                self.say("%s %5d %3d.%d%% %s" % (chr(n + A), counts[n], share // 10, share % 10, "*" * -(-20 * counts[n] // most)))
        missing = [n for n in range(SIZE) if not counts[n]]
        if missing:
            self.say("missing: " + to_text(missing))

    def period_index(self, numbers, period):
        """The mean coincidence of the letters that have the same key letter."""
        return sum(coincidence(numbers[k::period]) for k in range(period)) // period

    def do_index(self, title, longest):
        numbers = self.text(title)
        values = [self.period_index(numbers, period) for period in range(1, longest + 1)]
        for period, value in enumerate(values, 1):
            self.say("%2d %s" % (period, four_digits(value)))
        self.say("best %d" % (values.index(max(values)) + 1))

    def do_repeats(self, title, size):
        text = to_text(self.text(title))
        places = {}
        for k in range(len(text) - size + 1):
            places.setdefault(text[k:k + size], []).append(k + 1)
        found = sorted(((part, spots) for part, spots in places.items() if len(spots) > 1), key=lambda p: (-len(p[1]), p[1][0]))
        gaps = [b - a for _, spots in found for a, b in zip(spots, spots[1:])]
        for part, spots in found[:10]:
            self.say("%s at %s" % (part, join(spots)))
        if len(found) > 10:
            self.say("%d more" % (len(found) - 10))
        if not found:
            self.say("no repeats")
            return
        fits = [(sum(gap % period == 0 for gap in gaps), period) for period in range(2, 21)]
        best = sorted(fits, key=lambda f: (-f[0], -f[1]))[:3]
        self.say("%d gaps, " % len(gaps) + join("%d divides %d" % (period, count) for count, period in best))

    # --------------------------------------------------------- breaking
    def do_learn(self, title):
        self.model.learn(self.text(title))

    def do_forget(self):
        self.model = Model()
        self.words = []

    def learned(self):
        if not any(self.model.letters):
            raise Problem("nothing learned yet")

    def do_keys(self, title, period):
        numbers = self.text(title)
        self.learned()
        if len(numbers) < period:
            raise Problem("text %s is too short" % title)
        self.say("key " + self.find_key(numbers, period))

    def find_key(self, numbers, period, best=None):
        best = best or self.model.best_shift
        return to_text(best(numbers[k::period]) for k in range(period))

    def do_slide(self, one, two):
        """Which distance between two texts gives the most equal letters."""
        a, b = self.text(one), self.text(two)
        best = max(range(len(b)), key=lambda d: (sum(x == y for x, y in zip(a, b[d:])), -d))
        self.say("%d equal letters at distance %d" % (sum(x == y for x, y in zip(a, b[best:])), best))

    def do_break(self, title, kind, target):
        numbers = self.text(title)
        self.learned()
        if kind == "swap":
            table, result = self.climb(numbers)
            self.say("swap %s, score %d" % (to_text(table), self.model.pair_score(result)))
        else:
            step = STEPS[kind]
            best = None
            for values in self.trials(kind, numbers):
                opened = step(numbers, True, *values)
                score = self.model.pair_score(opened)
                if best is None or score > best[0]:
                    best = (score, values, opened)
            score, values, result = best
            self.say("%s %s, score %d" % (kind, " ".join(map(str, values)), score))
        self.keep(target, result)

    def trials(self, kind, numbers):
        if kind == "shift":
            return [(n,) for n in range(SIZE)]
        if kind == "affine":
            return [(f, n) for f in range(1, SIZE, 2) if inverse(f) for n in range(SIZE)]
        if kind == "vigenere":
            return [(self.find_key(numbers, period),) for period in range(1, min(20, len(numbers)) + 1)]
        if kind == "beaufort":
            return [(self.find_key(numbers, period, self.model.best_mirror),) for period in range(1, min(20, len(numbers)) + 1)]
        if kind == "columns":
            return [("".join(chr(A + n) for n in order),) for size in range(1, 6) for order in self.orders(size)]
        return [(n,) for n in range(2, 21)]

    def orders(self, size):
        """All orders of the numbers below size, sorted."""
        if size == 0:
            return [()]
        return sorted(order[:k] + (size - 1,) + order[k:] for order in self.orders(size - 1) for k in range(size))

    def climb(self, numbers):
        """Improves a table of the plain letters until no exchange of two of them helps."""
        counts = counts_of(numbers)
        pairs = [[0] * SIZE for _ in range(SIZE)]
        for a, b in zip(numbers, numbers[1:]):
            pairs[a][b] += 1
        plain = [0] * SIZE
        usual = sorted(range(SIZE), key=lambda n: (-self.model.letters[n], n))
        for secret, n in zip(sorted(range(SIZE), key=lambda n: (-counts[n], n)), usual):
            plain[secret] = n

        def score():
            return sum(count * self.model.pairs[plain[a]][plain[b]] for a in range(SIZE) for b, count in enumerate(pairs[a]) if count)

        best, better = score(), True
        while better:
            better = False
            for a in range(SIZE):
                for b in range(a + 1, SIZE):
                    plain[a], plain[b] = plain[b], plain[a]
                    value = score()
                    if value > best:
                        best, better = value, True
                    else:
                        plain[a], plain[b] = plain[b], plain[a]
        table = [0] * SIZE
        for secret, n in enumerate(plain):
            table[n] = secret
        return table, [plain[n] for n in numbers]

    # ------------------------------------------------- puzzles of words
    def do_words(self, block):
        before, added = len(self.out), []
        for line, words in block:
            for word in words:
                if not KEY(word):
                    self.error(line, "bad word " + word)
                    break
                added.append(word)
        if len(self.out) == before:
            self.words = sorted(set(self.words + added))
            self.say("%d words" % len(self.words))

    def do_fit(self, *secrets):
        if not self.words:
            raise Problem("no words")
        shapes = {}
        for word in self.words:
            shapes.setdefault(self.shape(word), []).append(word)
        tasks = [(secret, shapes.get(self.shape(secret), [])) for secret in dict.fromkeys(secrets)]
        tasks.sort(key=lambda task: len(task[1]))
        solutions = sorted(" ".join(self.replace(secret, table) for secret in secrets) for table in self.fits(tasks, 0, {}, {}))
        for text in solutions[:5]:
            self.say(text)
        self.say("%d solutions" % len(solutions))

    @staticmethod
    def shape(word):
        return tuple(word.index(c) for c in word)

    @staticmethod
    def replace(secret, table):
        return "".join(table[c] for c in secret)

    def fits(self, tasks, spot, table, used):
        if spot == len(tasks):
            yield table
            return
        secret, candidates = tasks[spot]
        for word in candidates:
            if all(table.get(a, b) == b and used.get(b, a) == a for a, b in zip(secret, word)):
                yield from self.fits(tasks, spot + 1, {**table, **dict(zip(secret, word))}, {**used, **dict(zip(word, secret))})


def main():
    shell = Shell(sys.stdin.read())
    shell.run()
    if shell.out:
        print("\n".join(shell.out))


main()
