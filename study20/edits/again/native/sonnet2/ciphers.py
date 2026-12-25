"""Encrypt and decrypt texts with old ciphers, and break them."""

import sys
from itertools import permutations

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SIZE = 26
SQUARE_SIDE = 5
MAX_NAME = 12
MAX_KEY = 20
MAX_COLUMNS_TRIED = 5
BAR_LENGTH = 20
GROUP_LENGTH = 5
GROUPS_IN_LINE = 10
SHOWN_REPEATS = 10
SHOWN_SOLUTIONS = 5
DIGIT_WORDS = ["ZERO", "ONE", "TWO", "THREE", "FOUR", "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]
FACTORS = [f for f in range(1, SIZE, 2) if f != 13]


class CommandError(Exception):
    """A command that cannot be done; the text is the message for the user."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- input


class Line:
    def __init__(self, number: int, words: list[str]) -> None:
        self.number = number
        self.words = words


def read_lines(text: str) -> list[Line]:
    """Return the lines that count, without blank ones and comments."""
    lines: list[Line] = []
    for number, raw in enumerate(text.split("\n"), 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(number, words))
    return lines


def is_number(text: str) -> bool:
    return text != "" and all("0" <= c <= "9" for c in text)


def is_name(text: str) -> bool:
    if not 1 <= len(text) <= MAX_NAME or not "a" <= text[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" for c in text)


def is_letters(text: str, most: int) -> bool:
    return 1 <= len(text) <= most and all("A" <= c <= "Z" for c in text)


class Field:
    """The form of one field; low and high are the limits of a number."""

    def __init__(self, sort: str, low: int = 0, high: int = 0) -> None:
        self.sort = sort
        self.low = low
        self.high = high

    def accepts(self, text: str) -> bool:
        if self.sort == "name":
            return is_name(text)
        if self.sort == "number":
            return is_number(text) and self.low <= int(text) <= self.high
        if self.sort == "factor":
            return is_number(text) and int(text) in FACTORS
        if self.sort == "letters":
            return is_letters(text, self.high)
        if self.sort == "order":
            return is_letters(text, SIZE) and len(set(text)) == SIZE
        if self.sort == "breakable":
            return text in BREAKABLE
        return True


class Form:
    """The fields of a command.

    The last one can be there several times, or more fields can follow, all of them or none.
    """

    def __init__(
        self, fields: list[Field], repeated: bool = False, optional: int = 0
    ) -> None:
        self.fields = fields
        self.repeated = repeated
        # How many of the fields at the end can be left out together.
        self.optional = optional

    def check(self, given: list[str]) -> None:
        count = len(self.fields)
        if self.repeated:
            fits = len(given) >= count
        else:
            fits = len(given) == count or len(given) == count - self.optional
        if not fits:
            raise CommandError("wrong number of fields")
        for i, text in enumerate(given):
            if not self.fields[min(i, count - 1)].accepts(text):
                raise CommandError(f"bad field {text}")


BREAKABLE = ["shift", "affine", "rails", "turn", "columns", "vigenere", "swap", "beaufort"]

NAME = Field("name")
ANY = Field("any")
KEY = Field("letters", high=MAX_KEY)
SHIFT = Field("number", 0, SIZE - 1)
KEY_LENGTH = Field("number", 1, MAX_KEY)
ROWS = Field("number", 2, 20)
POSITION = Field("number", 1, 9999)

COMMAND_FORMS = {
    "text": Form([NAME, ANY], repeated=True),
    "wheel": Form([NAME, Field("order"), Field("letters", high=1)]),
    "cipher": Form([NAME]),
    "lock": Form([NAME, NAME, NAME, POSITION, POSITION], optional=2),
    "open": Form([NAME, NAME, NAME, POSITION, POSITION], optional=2),
    "steps": Form([NAME]),
    "print": Form([NAME]),
    "same": Form([NAME, NAME]),
    "list": Form([]),
    "count": Form([NAME]),
    "index": Form([NAME, KEY_LENGTH]),
    "repeats": Form([NAME, Field("number", 3, 10)]),
    "slide": Form([NAME, NAME]),
    "learn": Form([NAME]),
    "forget": Form([]),
    "keys": Form([NAME, KEY_LENGTH]),
    "break": Form([NAME, Field("breakable"), NAME]),
    "words": Form([]),
    "fit": Form([KEY], repeated=True),
}

STEP_FORMS = {
    "shift": Form([SHIFT]),
    "affine": Form([Field("factor"), SHIFT]),
    "mirror": Form([]),
    "swap": Form([KEY]),
    "vigenere": Form([KEY]),
    "beaufort": Form([KEY]),
    "use": Form([NAME]),
    "auto": Form([KEY]),
    "turn": Form([ROWS]),
    "rails": Form([ROWS]),
    "columns": Form([KEY]),
    "square": Form([KEY]),
    "wheels": Form([Field("letters", high=5), NAME], repeated=True),
}


# ---------------------------------------------------------------- letters


def code(letter: str) -> int:
    return ord(letter) - ord("A")


def letter_of(number: int) -> str:
    """Return the letter for a number, also for one outside of 0 to 25."""
    return ALPHABET[number % SIZE]


def key_table(key: str) -> str:
    """Return the letters of the key, each one once, and then all others."""
    table = ""
    for letter in key + ALPHABET:
        if letter not in table:
            table += letter
    return table


def substitute(text: str, table: str) -> str:
    """Replace A by the first letter of the table, B by the second one and so on."""
    return "".join(table[code(letter)] for letter in text)


def inverse_table(table: str) -> str:
    return "".join(ALPHABET[table.index(letter)] for letter in ALPHABET)


# ---------------------------------------------------------------- steps of ciphers


class Step:
    """One step of a cipher: lock does it, open takes it back."""

    # The line of the step, as the command steps prints it.
    written = ""

    def lock(self, text: str) -> str:
        raise NotImplementedError

    def open(self, text: str) -> str:
        raise NotImplementedError

    def inside(self) -> list["Step"]:
        """Return the steps that this one is made of, if it uses a cipher."""
        return []


def lock_all(steps: list[Step], text: str) -> str:
    for step in steps:
        text = step.lock(text)
    return text


def open_all(steps: list[Step], text: str) -> str:
    for step in reversed(steps):
        text = step.open(text)
    return text


class Use(Step):
    """All steps of another cipher."""

    def __init__(self, steps: list[Step]) -> None:
        self.steps = steps

    def lock(self, text: str) -> str:
        return lock_all(self.steps, text)

    def open(self, text: str) -> str:
        return open_all(self.steps, text)

    def inside(self) -> list[Step]:
        return self.steps


def step_lines(steps: list[Step], indent: str) -> list[str]:
    lines: list[str] = []
    for step in steps:
        lines.append(indent + step.written)
        lines.extend(step_lines(step.inside(), indent + "  "))
    return lines


class Substitution(Step):
    """Replaces every letter with the help of one table."""

    def __init__(self, table: str) -> None:
        self.table = table
        self.inverse = inverse_table(table)

    def lock(self, text: str) -> str:
        return substitute(text, self.table)

    def open(self, text: str) -> str:
        return substitute(text, self.inverse)


def affine_step(factor: int, shift: int) -> Step:
    return Substitution("".join(letter_of(factor * i + shift) for i in range(SIZE)))


class Vigenere(Step):
    def __init__(self, key: str) -> None:
        self.key = [code(letter) for letter in key]

    def lock(self, text: str) -> str:
        key = self.key
        return "".join(letter_of(code(c) + key[i % len(key)]) for i, c in enumerate(text))

    def open(self, text: str) -> str:
        key = self.key
        return "".join(letter_of(code(c) - key[i % len(key)]) for i, c in enumerate(text))


class Beaufort(Step):
    """Makes K - L of every letter, which is its own way back."""

    def __init__(self, key: str) -> None:
        self.key = [code(letter) for letter in key]

    def lock(self, text: str) -> str:
        key = self.key
        return "".join(letter_of(key[i % len(key)] - code(c)) for i, c in enumerate(text))

    def open(self, text: str) -> str:
        return self.lock(text)


class AutoKey(Step):
    def __init__(self, key: str) -> None:
        self.key = [code(letter) for letter in key]

    def lock(self, text: str) -> str:
        stream = self.key + [code(letter) for letter in text]
        return "".join(letter_of(code(c) + stream[i]) for i, c in enumerate(text))

    def open(self, text: str) -> str:
        stream = list(self.key)
        result: list[str] = []
        for i, letter in enumerate(text):
            plain = letter_of(code(letter) - stream[i])
            stream.append(code(plain))
            result.append(plain)
        return "".join(result)


class Transposition(Step):
    """Puts the letters into another order."""

    def order(self, length: int) -> list[int]:
        """Return for every place of the result the place where its letter was."""
        raise NotImplementedError

    def lock(self, text: str) -> str:
        return "".join(text[place] for place in self.order(len(text)))

    def open(self, text: str) -> str:
        result = [""] * len(text)
        for i, place in enumerate(self.order(len(text))):
            result[place] = text[i]
        return "".join(result)


class Turn(Transposition):
    def __init__(self, size: int) -> None:
        self.size = size

    def order(self, length: int) -> list[int]:
        places: list[int] = []
        for start in range(0, length, self.size):
            places.extend(reversed(range(start, min(start + self.size, length))))
        return places


class Rails(Transposition):
    def __init__(self, rows: int) -> None:
        self.rows = rows

    def order(self, length: int) -> list[int]:
        rows: list[list[int]] = [[] for _ in range(self.rows)]
        period = 2 * (self.rows - 1)
        for place in range(length):
            down = place % period
            rows[min(down, period - down)].append(place)
        return [place for row in rows for place in row]


class Columns(Transposition):
    def __init__(self, key: str) -> None:
        self.width = len(key)
        self.columns = sorted(range(len(key)), key=lambda i: (key[i], i))

    def order(self, length: int) -> list[int]:
        places: list[int] = []
        for column in self.columns:
            places.extend(range(column, length, self.width))
        return places


class Square(Step):
    def __init__(self, key: str) -> None:
        self.table = key_table(key.replace("J", "I")).replace("J", "")

    def lock(self, text: str) -> str:
        return self.replace_pairs(text, 1)

    def open(self, text: str) -> str:
        return self.replace_pairs(text, SQUARE_SIDE - 1)

    def replace_pairs(self, text: str, move: int) -> str:
        text = text.replace("J", "I")
        result: list[str] = []
        place = 0
        while place < len(text):
            first = text[place]
            if place + 1 < len(text) and text[place + 1] != first:
                second = text[place + 1]
                place += 2
            else:
                second = "Q" if first == "X" else "X"
                place += 1
            result.append(self.replace_pair(first, second, move))
        return "".join(result)

    def replace_pair(self, first: str, second: str, move: int) -> str:
        row1, column1 = divmod(self.table.index(first), SQUARE_SIDE)
        row2, column2 = divmod(self.table.index(second), SQUARE_SIDE)
        if row1 == row2:
            column1 = (column1 + move) % SQUARE_SIDE
            column2 = (column2 + move) % SQUARE_SIDE
        elif column1 == column2:
            row1 = (row1 + move) % SQUARE_SIDE
            row2 = (row2 + move) % SQUARE_SIDE
        else:
            column1, column2 = column2, column1
        return self.table[row1 * SQUARE_SIDE + column1] + self.table[row2 * SQUARE_SIDE + column2]


class Wheel:
    def __init__(self, order: str, notch: str) -> None:
        self.order = order
        self.notch = notch
        self.forward = [code(letter) for letter in order]
        self.backward = [code(letter) for letter in inverse_table(order)]


class Wheels(Step):
    def __init__(self, letters: str, wheels: list[Wheel]) -> None:
        self.start = [code(letter) for letter in letters]
        self.wheels = wheels

    def lock(self, text: str) -> str:
        positions = list(self.start)
        result: list[str] = []
        for letter in text:
            x = code(letter)
            for wheel, position in zip(self.wheels, positions):
                x = (wheel.forward[(x + position) % SIZE] - position) % SIZE
            result.append(ALPHABET[x])
            self.advance(positions)
        return "".join(result)

    def open(self, text: str) -> str:
        positions = list(self.start)
        result: list[str] = []
        for letter in text:
            x = code(letter)
            for i in range(len(positions) - 1, -1, -1):
                x = (self.wheels[i].backward[(x + positions[i]) % SIZE] - positions[i]) % SIZE
            result.append(ALPHABET[x])
            self.advance(positions)
        return "".join(result)

    def advance(self, positions: list[int]) -> None:
        for i, wheel in enumerate(self.wheels):
            positions[i] = (positions[i] + 1) % SIZE
            if ALPHABET[positions[i]] != wheel.notch:
                return


def make_step(
    words: list[str], wheels: dict[str, Wheel], ciphers: dict[str, list[Step]]
) -> Step:
    """Make the step that a line of a cipher describes."""
    word = words[0]
    if word not in STEP_FORMS:
        raise CommandError(f"unknown step {word}")
    STEP_FORMS[word].check(words[1:])
    step = build_step(words, wheels, ciphers)
    step.written = " ".join(str(int(text)) if is_number(text) else text for text in words)
    return step


def build_step(
    words: list[str], wheels: dict[str, Wheel], ciphers: dict[str, list[Step]]
) -> Step:
    """Make the step for a line whose word and fields are correct."""
    word = words[0]
    if word == "beaufort":
        return Beaufort(words[1])
    if word == "use":
        if words[1] not in ciphers:
            raise CommandError(f"no cipher {words[1]}")
        return Use(ciphers[words[1]])
    if word == "shift":
        return affine_step(1, int(words[1]))
    if word == "affine":
        return affine_step(int(words[1]), int(words[2]))
    if word == "mirror":
        return affine_step(-1, SIZE - 1)
    if word == "swap":
        return Substitution(key_table(words[1]))
    if word == "vigenere":
        return Vigenere(words[1])
    if word == "auto":
        return AutoKey(words[1])
    if word == "turn":
        return Turn(int(words[1]))
    if word == "rails":
        return Rails(int(words[1]))
    if word == "columns":
        return Columns(words[1])
    if word == "square":
        return Square(words[1])
    letters = words[1]
    names = words[2:]
    for name in names:
        if name not in wheels:
            raise CommandError(f"no wheel {name}")
    if len(names) != len(letters):
        raise CommandError(f"{len(names)} wheels but {len(letters)} letters")
    return Wheels(letters, [wheels[name] for name in names])


# ---------------------------------------------------------------- statistics


def count_letters(text: str) -> list[int]:
    counts = [0] * SIZE
    for letter in text:
        counts[code(letter)] += 1
    return counts


def by_frequency(counts: list[int]) -> list[int]:
    """Return the codes of all letters, those with the highest counts first."""
    return sorted(range(SIZE), key=lambda i: (-counts[i], i))


def coincidence(text: str) -> int:
    """Return the coincidence of the letters in units of 0.0001."""
    length = len(text)
    if length < 2:
        return 0
    same = sum(count * (count - 1) for count in count_letters(text))
    return same * 10000 // (length * (length - 1))


def deal_out(text: str, groups: int) -> list[str]:
    return [text[i::groups] for i in range(groups)]


def find_repeats(text: str, length: int) -> list[tuple[str, list[int]]]:
    """Return the groups of letters that are there more than once, with their places."""
    places: dict[str, list[int]] = {}
    for i in range(len(text) - length + 1):
        places.setdefault(text[i : i + length], []).append(i + 1)
    repeats = [(group, found) for group, found in places.items() if len(found) > 1]
    repeats.sort(key=lambda repeat: (-len(repeat[1]), repeat[1][0]))
    return repeats


class Language:
    """What was learned about a language: how often letters and pairs of them occur."""

    def __init__(self) -> None:
        self.letters = [0] * SIZE
        self.pairs = [[0] * SIZE for _ in range(SIZE)]

    def is_empty(self) -> bool:
        return sum(self.letters) == 0

    def learn(self, text: str) -> None:
        codes = [code(letter) for letter in text]
        for x in codes:
            self.letters[x] += 1
        for x, y in zip(codes, codes[1:]):
            self.pairs[x][y] += 1

    def score(self, text: str) -> int:
        codes = [code(letter) for letter in text]
        return sum(self.pairs[x][y] for x, y in zip(codes, codes[1:]))

    def best_shift(self, text: str) -> int:
        counts = count_letters(text)
        best = 0
        best_score = -1
        for shift in range(SIZE):
            score = sum(counts[i] * self.letters[(i - shift) % SIZE] for i in range(SIZE))
            if score > best_score:
                best = shift
                best_score = score
        return best

    def find_key(self, text: str, length: int) -> str:
        """Return the most likely key of this length for vigenere."""
        return "".join(ALPHABET[self.best_shift(group)] for group in deal_out(text, length))

    def best_beaufort(self, text: str) -> int:
        """Return the letter of a beaufort key that explains these letters best."""
        counts = count_letters(text)
        best = 0
        best_score = -1
        for key in range(SIZE):
            score = sum(counts[i] * self.letters[(key - i) % SIZE] for i in range(SIZE))
            if score > best_score:
                best = key
                best_score = score
        return best

    def find_beaufort_key(self, text: str, length: int) -> str:
        """Return the most likely key of this length for beaufort."""
        groups = deal_out(text, length)
        return "".join(ALPHABET[self.best_beaufort(group)] for group in groups)


# ---------------------------------------------------------------- breaking


def candidates(kind: str, text: str, language: Language) -> list[list[str]]:
    """Return the fields of all steps of this kind that are to be tried."""
    if kind == "shift":
        return [[str(n)] for n in range(SIZE)]
    if kind == "affine":
        return [[str(f), str(n)] for f in FACTORS for n in range(SIZE)]
    if kind == "rails" or kind == "turn":
        return [[str(n)] for n in range(ROWS.low, ROWS.high + 1)]
    if kind == "columns":
        keys: list[list[str]] = []
        for length in range(1, MAX_COLUMNS_TRIED + 1):
            for letters in permutations(ALPHABET[:length]):
                keys.append(["".join(letters)])
        return keys
    longest = min(MAX_KEY, len(text))
    if kind == "beaufort":
        return [
            [language.find_beaufort_key(text, length)] for length in range(1, longest + 1)
        ]
    return [[language.find_key(text, length)] for length in range(1, longest + 1)]


class Solution:
    """A way to take a cipher back: the fields of its step, the text and its score."""

    def __init__(self, fields: list[str], text: str, score: int) -> None:
        self.fields = fields
        self.text = text
        self.score = score


def break_by_trying(kind: str, text: str, language: Language) -> Solution:
    best = Solution([], "", -1)
    for fields in candidates(kind, text, language):
        plain = make_step([kind] + fields, {}, {}).open(text)
        score = language.score(plain)
        if score > best.score:
            best = Solution(fields, plain, score)
    return best


def break_swap(text: str, language: Language) -> Solution:
    """Improve a first guess by exchanging two letters as long as this helps."""
    meaning = [0] * SIZE
    for x, y in zip(by_frequency(count_letters(text)), by_frequency(language.letters)):
        meaning[x] = y
    own = Language()
    own.learn(text)
    pairs = [(x, y, own.pairs[x][y]) for x in range(SIZE) for y in range(SIZE)]
    pairs = [pair for pair in pairs if pair[2] > 0]

    def score() -> int:
        return sum(language.pairs[meaning[x]][meaning[y]] * count for x, y, count in pairs)

    best = score()
    improved = True
    while improved:
        improved = False
        for i in range(SIZE):
            for j in range(i + 1, SIZE):
                meaning[i], meaning[j] = meaning[j], meaning[i]
                now = score()
                if now > best:
                    best = now
                    improved = True
                else:
                    meaning[i], meaning[j] = meaning[j], meaning[i]
    inverse = "".join(ALPHABET[x] for x in meaning)
    return Solution([inverse_table(inverse)], substitute(text, inverse), best)


class WordFitter:
    """Looks for known words that the keys can be, all encrypted with the same swap."""

    def __init__(self, keys: list[str]) -> None:
        self.keys = keys
        self.found = [""] * len(keys)
        self.count = 0
        self.first: list[str] = []

    def solve(self, words: list[str]) -> None:
        choices: dict[int, list[str]] = {}
        for i, key in enumerate(self.keys):
            choices[i] = [word for word in words if fits(key, word, {}, {})]
        self.search(choices, {}, {})

    def search(
        self, choices: dict[int, list[str]], meaning: dict[str, str], used: dict[str, str]
    ) -> None:
        """Choose words for the keys that are left, beginning with the one with fewest."""
        if not choices:
            self.add_solution(" ".join(self.found))
            return
        chosen = min(choices, key=lambda i: (len(choices[i]), i))
        key = self.keys[chosen]
        for word in choices[chosen]:
            self.found[chosen] = word
            new_meaning = dict(meaning)
            new_used = dict(used)
            for x, y in zip(key, word):
                new_meaning[x] = y
                new_used[y] = x
            rest: dict[int, list[str]] = {}
            for i, options in choices.items():
                if i != chosen:
                    rest[i] = [w for w in options if fits(self.keys[i], w, new_meaning, new_used)]
            if all(rest.values()):
                self.search(rest, new_meaning, new_used)

    def add_solution(self, line: str) -> None:
        self.count += 1
        self.first.append(line)
        self.first.sort()
        self.first = self.first[:SHOWN_SOLUTIONS]


def fits(key: str, word: str, meaning: dict[str, str], used: dict[str, str]) -> bool:
    """Tell if the key can be the word, if some letters have a meaning already."""
    if len(key) != len(word):
        return False
    own_meaning: dict[str, str] = {}
    own_used: dict[str, str] = {}
    for x, y in zip(key, word):
        if meaning.get(x, y) != y or used.get(y, x) != x:
            return False
        if own_meaning.setdefault(x, y) != y or own_used.setdefault(y, x) != x:
            return False
    return True


# ---------------------------------------------------------------- commands


class Workshop:
    """Keeps the texts, wheels and ciphers and carries out the commands."""

    def __init__(self, lines: list[Line]) -> None:
        self.lines = lines
        self.next_line = 0
        self.texts: dict[str, str] = {}
        self.wheels: dict[str, Wheel] = {}
        self.ciphers: dict[str, list[Step]] = {}
        self.language = Language()
        self.words: set[str] = set()
        self.handlers = {
            "text": self.add_text,
            "wheel": self.add_wheel,
            "lock": self.lock_text,
            "open": self.open_text,
            "steps": self.show_steps,
            "print": self.print_text,
            "same": self.compare,
            "list": self.show_list,
            "count": self.show_count,
            "index": self.show_index,
            "repeats": self.show_repeats,
            "slide": self.slide,
            "learn": self.learn,
            "forget": self.forget,
            "keys": self.show_key,
            "break": self.break_text,
            "fit": self.fit_words,
        }

    def run(self) -> None:
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            try:
                self.execute(line)
            except CommandError as error:
                print(f"line {line.number}: {error.message}")

    def execute(self, line: Line) -> None:
        command = line.words[0]
        fields = line.words[1:]
        if command not in COMMAND_FORMS:
            raise CommandError(f"unknown command {command}")
        if command == "cipher" or command == "words":
            block, finished = self.read_block()
            COMMAND_FORMS[command].check(fields)
            if not finished:
                raise CommandError(f"{command} without end")
            if command == "cipher":
                self.add_cipher(fields[0], block)
            else:
                self.add_words(block)
            return
        COMMAND_FORMS[command].check(fields)
        self.handlers[command](fields)

    def read_block(self) -> tuple[list[Line], bool]:
        """Take the lines up to the next end; also tell if there is one."""
        block: list[Line] = []
        while self.next_line < len(self.lines):
            line = self.lines[self.next_line]
            self.next_line += 1
            if line.words == ["end"]:
                return block, True
            block.append(line)
        return block, False

    def get_text(self, name: str) -> str:
        if name not in self.texts:
            raise CommandError(f"no text {name}")
        return self.texts[name]

    def get_cipher(self, name: str) -> list[Step]:
        if name not in self.ciphers:
            raise CommandError(f"no cipher {name}")
        return self.ciphers[name]

    def keep_text(self, name: str, text: str) -> None:
        self.texts[name] = text
        print(f"text {name}: {len(text)} letters")

    # Texts, wheels and ciphers

    def add_text(self, fields: list[str]) -> None:
        kept: list[str] = []
        for c in "".join(fields[1:]).upper():
            if "A" <= c <= "Z":
                kept.append(c)
            elif "0" <= c <= "9":
                kept.append(DIGIT_WORDS[int(c)])
        text = "".join(kept)
        if text == "":
            raise CommandError("no letters")
        self.keep_text(fields[0], text)

    def add_wheel(self, fields: list[str]) -> None:
        self.wheels[fields[0]] = Wheel(fields[1], fields[2])

    def add_cipher(self, name: str, block: list[Line]) -> None:
        if not block:
            raise CommandError("cipher has no steps")
        steps: list[Step] = []
        for line in block:
            try:
                steps.append(make_step(line.words, self.wheels, self.ciphers))
            except CommandError as error:
                print(f"line {line.number}: {error.message}")
        if len(steps) == len(block):
            self.ciphers[name] = steps

    def lock_text(self, fields: list[str]) -> None:
        self.apply_cipher(fields, True)

    def open_text(self, fields: list[str]) -> None:
        self.apply_cipher(fields, False)

    def apply_cipher(self, fields: list[str], locking: bool) -> None:
        """Lock or open a text, or only the part of it between two positions."""
        steps = self.get_cipher(fields[1])
        text = self.get_text(fields[2])
        first = 1
        last = len(text)
        if len(fields) > 3:
            first = int(fields[3])
            last = int(fields[4])
            if first > last:
                raise CommandError(f"{first} is after {last}")
            if last > len(text):
                raise CommandError(f"text {fields[2]} has only {len(text)} letters")
        part = text[first - 1 : last]
        result = lock_all(steps, part) if locking else open_all(steps, part)
        self.keep_text(fields[0], text[: first - 1] + result + text[last:])

    def show_steps(self, fields: list[str]) -> None:
        steps = self.get_cipher(fields[0])
        print(f"cipher {fields[0]}")
        for line in step_lines(steps, "  "):
            print(line)
        print("end")

    def print_text(self, fields: list[str]) -> None:
        text = self.get_text(fields[0])
        line_length = GROUP_LENGTH * GROUPS_IN_LINE
        for start in range(0, len(text), line_length):
            part = text[start : start + line_length]
            groups = [part[i : i + GROUP_LENGTH] for i in range(0, len(part), GROUP_LENGTH)]
            print(f"{start + 1:4d} {' '.join(groups)}")

    def compare(self, fields: list[str]) -> None:
        first = self.get_text(fields[0])
        second = self.get_text(fields[1])
        if first == second:
            print("same text")
            return
        same = sum(1 for x, y in zip(first, second) if x == y)
        print(f"{same} of {min(len(first), len(second))} letters are the same")

    def show_list(self, fields: list[str]) -> None:
        if not self.texts and not self.wheels and not self.ciphers:
            print("nothing here")
        for name in sorted(self.texts):
            print(f"text {name}: {len(self.texts[name])} letters")
        for name in sorted(self.wheels):
            wheel = self.wheels[name]
            print(f"wheel {name}: {wheel.order} {wheel.notch}")
        for name in sorted(self.ciphers):
            print(f"cipher {name}: {len(self.ciphers[name])} steps")

    # Statistics

    def show_count(self, fields: list[str]) -> None:
        text = self.get_text(fields[0])
        counts = count_letters(text)
        most = max(counts)
        for i in by_frequency(counts):
            if counts[i] > 0:
                tenths = counts[i] * 1000 // len(text)
                share = f"{tenths // 10}.{tenths % 10}"
                bar = "*" * ((counts[i] * BAR_LENGTH + most - 1) // most)
                print(f"{ALPHABET[i]} {counts[i]:5d} {share:>5}% {bar}")
        missing = "".join(letter for letter in ALPHABET if letter not in text)
        if missing != "":
            print(f"missing: {missing}")

    def show_index(self, fields: list[str]) -> None:
        text = self.get_text(fields[0])
        best = 0
        best_value = -1
        for length in range(1, int(fields[1]) + 1):
            value = sum(coincidence(group) for group in deal_out(text, length)) // length
            print(f"{length:2d} {value // 10000}.{value % 10000:04d}")
            if value > best_value:
                best = length
                best_value = value
        print(f"best {best}")

    def show_repeats(self, fields: list[str]) -> None:
        repeats = find_repeats(self.get_text(fields[0]), int(fields[1]))
        if not repeats:
            print("no repeats")
            return
        for group, places in repeats[:SHOWN_REPEATS]:
            print(f"{group} at {', '.join(str(place) for place in places)}")
        if len(repeats) > SHOWN_REPEATS:
            print(f"{len(repeats) - SHOWN_REPEATS} more")
        gaps: list[int] = []
        for _, places in repeats:
            gaps.extend(after - before for before, after in zip(places, places[1:]))
        divided = [(sum(1 for gap in gaps if gap % n == 0), n) for n in range(2, 21)]
        divided.sort(reverse=True)
        best = ", ".join(f"{n} divides {count}" for count, n in divided[:3])
        print(f"{len(gaps)} gaps, {best}")

    def slide(self, fields: list[str]) -> None:
        first = self.get_text(fields[0])
        second = self.get_text(fields[1])
        best = 0
        most = -1
        for distance in range(len(second)):
            equal = sum(1 for x, y in zip(first, second[distance:]) if x == y)
            if equal > most:
                best = distance
                most = equal
        print(f"{most} equal letters at distance {best}")

    # Breaking

    def learn(self, fields: list[str]) -> None:
        self.language.learn(self.get_text(fields[0]))

    def forget(self, fields: list[str]) -> None:
        self.language = Language()
        self.words = set()

    def check_learned(self) -> None:
        if self.language.is_empty():
            raise CommandError("nothing learned yet")

    def show_key(self, fields: list[str]) -> None:
        text = self.get_text(fields[0])
        length = int(fields[1])
        self.check_learned()
        if len(text) < length:
            raise CommandError(f"text {fields[0]} is too short")
        print(f"key {self.language.find_key(text, length)}")

    def break_text(self, fields: list[str]) -> None:
        text = self.get_text(fields[0])
        kind = fields[1]
        self.check_learned()
        if kind == "swap":
            solution = break_swap(text, self.language)
        else:
            solution = break_by_trying(kind, text, self.language)
        print(f"{kind} {' '.join(solution.fields)}, score {solution.score}")
        self.keep_text(fields[2], solution.text)

    # Words

    def add_words(self, block: list[Line]) -> None:
        correct = True
        for line in block:
            for word in line.words:
                if not is_letters(word, MAX_KEY):
                    print(f"line {line.number}: bad word {word}")
                    correct = False
                    break
        if not correct:
            return
        for line in block:
            self.words.update(line.words)
        print(f"{len(self.words)} words")

    def fit_words(self, fields: list[str]) -> None:
        if not self.words:
            raise CommandError("no words")
        fitter = WordFitter(fields)
        fitter.solve(sorted(self.words))
        for line in fitter.first:
            print(line)
        print(f"{fitter.count} solutions")


def main() -> None:
    Workshop(read_lines(sys.stdin.read())).run()


if __name__ == "__main__":
    main()
