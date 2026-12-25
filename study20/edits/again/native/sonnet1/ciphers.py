"""Encrypt and decrypt texts with old ciphers, and break them."""

import sys

ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
SIZE = 26
DIGIT_WORDS = ["ZERO", "ONE", "TWO", "THREE", "FOUR",
               "FIVE", "SIX", "SEVEN", "EIGHT", "NINE"]
SQUARE_SIZE = 5

NAME_LENGTH = 12
KEY_LENGTH = 20
GROUP_LETTERS = 5
LINE_GROUPS = 10
LONGEST_BAR = 20
SHOWN_REPEATS = 10
SHOWN_SOLUTIONS = 5
LARGEST_DIVISOR = 20
LONGEST_COLUMNS_KEY = 5

# The fields of every command. "..." after the last one means one or more.
FORMS = {
    "text": "NAME WORD ...",
    "wheel": "NAME ORDER LETTER",
    "cipher": "NAME",
    "lock": "NAME CIPHER TEXT",
    "open": "NAME CIPHER TEXT",
    "print": "TEXT",
    "same": "TEXT TEXT",
    "list": "",
    "steps": "CIPHER",
    "count": "TEXT",
    "index": "TEXT LENGTH",
    "repeats": "TEXT PART",
    "slide": "TEXT TEXT",
    "learn": "TEXT",
    "forget": "",
    "keys": "TEXT LENGTH",
    "break": "TEXT KIND NAME",
    "words": "",
    "fit": "KEY ...",
}

# The fields of every step of a cipher.
STEP_FORMS = {
    "shift": "SHIFT",
    "affine": "FACTOR SHIFT",
    "mirror": "",
    "swap": "KEY",
    "vigenere": "KEY",
    "auto": "KEY",
    "turn": "WIDTH",
    "rails": "WIDTH",
    "columns": "KEY",
    "square": "KEY",
    "wheels": "LETTERS WHEEL ...",
    "beaufort": "KEY",
    "use": "CIPHER",
}

BLOCK_COMMANDS = ["cipher", "words"]
NAME_FIELDS = ["NAME", "TEXT", "CIPHER", "WHEEL"]
KINDS = ["shift", "affine", "rails", "turn", "columns", "vigenere", "swap", "beaufort"]
FACTORS = [1, 3, 5, 7, 9, 11, 15, 17, 19, 21, 23, 25]

NUMBER_FIELDS = {
    "LENGTH": (1, 20),
    "PART": (3, 10),
    "SHIFT": (0, 25),
    "FACTOR": (1, 25),
    "WIDTH": (2, 20),
    "FIRST": (1, 9999),
    "LAST": (1, 9999),
}


class CommandError(Exception):
    """A command cannot be done; the message says why."""


# ---------------------------------------------------------------- fields


def in_range(field: str, low: int, high: int) -> bool:
    if not field.isdigit():
        return False
    digits = field.lstrip("0")
    return len(digits) <= 9 and low <= int(field) <= high


def is_name(field: str) -> bool:
    if len(field) > NAME_LENGTH or not "a" <= field[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" for c in field)


def is_capitals(field: str, most: int) -> bool:
    return len(field) <= most and all("A" <= c <= "Z" for c in field)


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        if not in_range(field, low, high):
            return False
        return sort != "FACTOR" or int(field) in FACTORS
    if sort == "KEY":
        return is_capitals(field, KEY_LENGTH)
    if sort == "LETTER":
        return is_capitals(field, 1)
    if sort == "LETTERS":
        return is_capitals(field, 5)
    if sort == "ORDER":
        return "".join(sorted(field)) == ALPHABET
    if sort == "KIND":
        return field in KINDS
    return True


def check_form(form: str, args: list[str]) -> None:
    """Check the number of the fields and then every single one."""
    sorts = form.split()
    if sorts and sorts[-1] == "...":
        sorts.pop()
        if len(args) < len(sorts):
            raise CommandError("wrong number of fields")
        while len(sorts) < len(args):
            sorts.append(sorts[-1])
    if len(args) != len(sorts):
        raise CommandError("wrong number of fields")
    for sort, field in zip(sorts, args):
        if not field_is_right(sort, field):
            raise CommandError(f"bad field {field}")


# ---------------------------------------------------------------- letters


def to_number(letter: str) -> int:
    return ord(letter) - ord("A")


def to_letter(number: int) -> str:
    return ALPHABET[number % SIZE]


def spell_digits(text: str) -> str:
    """Replace each digit by its word."""
    for digit, word in enumerate(DIGIT_WORDS):
        text = text.replace(str(digit), word)
    return text


def clean(text: str) -> str:
    """Return only the letters, all of them capital."""
    return "".join(c for c in text.upper() if "A" <= c <= "Z")


def swap_table(key: str) -> str:
    """Return the letters of the key, each one once, and then all others."""
    table = ""
    for letter in key + ALPHABET:
        if letter not in table:
            table += letter
    return table


def replace_letters(text: str, old: str, new: str) -> str:
    """Replace each letter of old by the one at its place in new."""
    table = {old[i]: new[i] for i in range(len(old))}
    return "".join(table[letter] for letter in text)


# ---------------------------------------------------------------- steps


class Wheel:
    def __init__(self, order: str, notch: str) -> None:
        self.order = order
        self.notch = notch


class Step:
    """One step of a cipher; a step uses only the fields that it needs."""

    def __init__(self, word: str) -> None:
        self.word = word
        self.number = 0
        self.factor = 1
        self.key = ""
        self.wheels: list[Wheel] = []
        self.wheel_names: list[str] = []
        # The steps of the cipher that a step use uses; its key is the name.
        self.steps: list[Step] = []

    def written(self) -> str:
        """Return the word of the step and its fields."""
        fields = [self.word]
        if self.word == "affine":
            fields.append(str(self.factor))
        if STEP_FORMS[self.word] in ("SHIFT", "WIDTH", "FACTOR SHIFT"):
            fields.append(str(self.number))
        elif self.key:
            fields.append(self.key)
        fields.extend(self.wheel_names)
        return " ".join(fields)

    def lock(self, text: str) -> str:
        if self.word in ("shift", "affine", "mirror", "swap"):
            return replace_letters(text, ALPHABET, self.table())
        if self.word == "vigenere":
            return add_key(text, self.key, 1)
        if self.word == "beaufort":
            return subtract_from_key(text, self.key)
        if self.word == "use":
            return lock_text(self.steps, text)
        if self.word == "auto":
            return add_key(text, self.key + text, 1)
        if self.word == "square":
            return use_square(text, self.key, 1)
        if self.word == "wheels":
            return use_wheels(text, self.key, self.wheels, True)
        return "".join(text[place] for place in self.places(len(text)))

    def open(self, text: str) -> str:
        if self.word in ("shift", "affine", "mirror", "swap"):
            return replace_letters(text, self.table(), ALPHABET)
        if self.word == "vigenere":
            return add_key(text, self.key, -1)
        if self.word == "beaufort":
            return subtract_from_key(text, self.key)
        if self.word == "use":
            return open_text(self.steps, text)
        if self.word == "auto":
            return open_auto(text, self.key)
        if self.word == "square":
            return use_square(text, self.key, -1)
        if self.word == "wheels":
            return use_wheels(text, self.key, self.wheels, False)
        letters = [""] * len(text)
        for letter, place in zip(text, self.places(len(text))):
            letters[place] = letter
        return "".join(letters)

    def table(self) -> str:
        """Return what replaces A, B and so on in a step that only replaces."""
        if self.word == "swap":
            return swap_table(self.key)
        if self.word == "mirror":
            return ALPHABET[::-1]
        return "".join(to_letter(self.factor * i + self.number) for i in range(SIZE))

    def places(self, length: int) -> list[int]:
        """Return the old places of the letters in a step that moves them."""
        if self.word == "turn":
            return turn_places(length, self.number)
        if self.word == "rails":
            return rails_places(length, self.number)
        return columns_places(length, self.key)


def lock_text(steps: list[Step], text: str) -> str:
    """Do all steps of a cipher."""
    for step in steps:
        text = step.lock(text)
    return text


def open_text(steps: list[Step], text: str) -> str:
    """Take back all steps of a cipher."""
    for step in reversed(steps):
        text = step.open(text)
    return text


def turn_places(length: int, width: int) -> list[int]:
    places: list[int] = []
    for start in range(0, length, width):
        end = min(start + width, length)
        places.extend(range(end - 1, start - 1, -1))
    return places


def rails_places(length: int, count: int) -> list[int]:
    rows: list[list[int]] = [[] for _ in range(count)]
    row = 0
    direction = 1
    for place in range(length):
        rows[row].append(place)
        if row + direction < 0 or row + direction >= count:
            direction = -direction
        row += direction
    return [place for row_places in rows for place in row_places]


def columns_places(length: int, key: str) -> list[int]:
    places: list[int] = []
    for column in sorted(range(len(key)), key=lambda i: (key[i], i)):
        places.extend(range(column, length, len(key)))
    return places


def add_key(text: str, key: str, sign: int) -> str:
    """Add the key, again and again, to the text, or subtract it."""
    letters: list[str] = []
    for i in range(len(text)):
        letters.append(to_letter(to_number(text[i]) + sign * to_number(key[i % len(key)])))
    return "".join(letters)


def subtract_from_key(text: str, key: str) -> str:
    """Do the step beaufort, which also takes itself back."""
    letters: list[str] = []
    for i in range(len(text)):
        letters.append(to_letter(to_number(key[i % len(key)]) - to_number(text[i])))
    return "".join(letters)


def open_auto(text: str, key: str) -> str:
    """Take back the step auto, where the key goes on with the result."""
    letters = list(key)
    for i in range(len(text)):
        letters.append(to_letter(to_number(text[i]) - to_number(letters[i])))
    return "".join(letters[len(key):])


def use_square(text: str, key: str, direction: int) -> str:
    """Do the step square, or take it back if the direction is -1."""
    square = swap_table(key.replace("J", "I")).replace("J", "")
    text = text.replace("J", "I")
    letters: list[str] = []
    position = 0
    while position < len(text):
        first = text[position]
        if position + 1 < len(text) and text[position + 1] != first:
            second = text[position + 1]
            position += 2
        else:
            second = "Q" if first == "X" else "X"
            position += 1
        row1, column1 = divmod(square.index(first), SQUARE_SIZE)
        row2, column2 = divmod(square.index(second), SQUARE_SIZE)
        if row1 == row2:
            column1 = (column1 + direction) % SQUARE_SIZE
            column2 = (column2 + direction) % SQUARE_SIZE
        elif column1 == column2:
            row1 = (row1 + direction) % SQUARE_SIZE
            row2 = (row2 + direction) % SQUARE_SIZE
        else:
            column1, column2 = column2, column1
        letters.append(square[row1 * SQUARE_SIZE + column1])
        letters.append(square[row2 * SQUARE_SIZE + column2])
    return "".join(letters)


def use_wheels(text: str, start: str, wheels: list[Wheel], locking: bool) -> str:
    """Send the text through the wheels, forwards to lock and backwards to open."""
    positions = [to_number(letter) for letter in start]
    path = list(range(len(wheels)))
    if not locking:
        path.reverse()
    letters: list[str] = []
    for letter in text:
        number = to_number(letter)
        for i in path:
            entry = (number + positions[i]) % SIZE
            if locking:
                entry = to_number(wheels[i].order[entry])
            else:
                entry = wheels[i].order.index(ALPHABET[entry])
            number = (entry - positions[i]) % SIZE
        letters.append(ALPHABET[number])
        for i in range(len(wheels)):
            positions[i] = (positions[i] + 1) % SIZE
            if ALPHABET[positions[i]] != wheels[i].notch:
                break
    return "".join(letters)


# ---------------------------------------------------------------- statistics


def count_letters(text: str) -> list[int]:
    return [text.count(letter) for letter in ALPHABET]


def deal_out(text: str, count: int) -> list[str]:
    """Deal the letters out to so many groups, one after the other."""
    return [text[i::count] for i in range(count)]


def coincidence(text: str) -> int:
    """Return how likely two letters are the same, in units of 0.0001."""
    if len(text) < 2:
        return 0
    pairs = sum(count * (count - 1) for count in count_letters(text))
    return pairs * 10000 // (len(text) * (len(text) - 1))


def by_frequency(counts: list[int]) -> list[int]:
    """Return the numbers of the letters, the most frequent ones first."""
    return sorted(range(SIZE), key=lambda i: (-counts[i], i))


def column_keys() -> list[str]:
    """Return the KEYs that break tries for columns, in their order."""
    keys: list[str] = []
    shorter = [""]
    for length in range(1, LONGEST_COLUMNS_KEY + 1):
        # Put the last letter into every place of all the shorter keys.
        letter = ALPHABET[length - 1]
        shorter = [key[:i] + letter + key[i:] for key in shorter for i in range(length)]
        keys.extend(sorted(shorter))
    return keys


class Language:
    """What was learned: how often there were letters and pairs of letters."""

    def __init__(self) -> None:
        self.is_known = False
        self.letters = [0] * SIZE
        self.pairs = [[0] * SIZE for _ in range(SIZE)]

    def learn(self, text: str) -> None:
        self.is_known = True
        numbers = [to_number(letter) for letter in text]
        for number in numbers:
            self.letters[number] += 1
        for i in range(len(numbers) - 1):
            self.pairs[numbers[i]][numbers[i + 1]] += 1

    def score(self, text: str) -> int:
        total = 0
        for i in range(len(text) - 1):
            total += self.pairs[to_number(text[i])][to_number(text[i + 1])]
        return total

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
        """Return the best KEY of this length for vigenere."""
        return "".join(ALPHABET[self.best_shift(part)] for part in deal_out(text, length))

    def best_beaufort_letter(self, text: str) -> str:
        """Return the letter of a beaufort KEY that explains the group best."""
        counts = count_letters(text)
        best = 0
        best_score = -1
        for key in range(SIZE):
            score = sum(counts[i] * self.letters[(key - i) % SIZE] for i in range(SIZE))
            if score > best_score:
                best = key
                best_score = score
        return ALPHABET[best]

    def find_beaufort_key(self, text: str, length: int) -> str:
        """Return the best KEY of this length for beaufort."""
        return "".join(self.best_beaufort_letter(part) for part in deal_out(text, length))

    def find_swap(self, text: str) -> str:
        """Return the table of the step swap that seems to have made the text."""
        # meaning[x] is the plain letter for which the encrypted letter x stands.
        meaning = [0] * SIZE
        for old, new in zip(by_frequency(count_letters(text)), by_frequency(self.letters)):
            meaning[old] = new
        numbers = [to_number(letter) for letter in text]
        score = self.score_with(numbers, meaning)
        changed = True
        while changed:
            changed = False
            for a in range(SIZE):
                for b in range(a + 1, SIZE):
                    meaning[a], meaning[b] = meaning[b], meaning[a]
                    new_score = self.score_with(numbers, meaning)
                    if new_score > score:
                        score = new_score
                        changed = True
                    else:
                        meaning[a], meaning[b] = meaning[b], meaning[a]
        return "".join(ALPHABET[meaning.index(i)] for i in range(SIZE))

    def score_with(self, numbers: list[int], meaning: list[int]) -> int:
        """Return the score of a text after replacing its letters."""
        total = 0
        previous = -1
        for number in numbers:
            letter = meaning[number]
            if previous >= 0:
                total += self.pairs[previous][letter]
            previous = letter
        return total


# ---------------------------------------------------------------- fitting


class Fitter:
    """Finds known words that can be what some KEYs were before one swap."""

    def __init__(self, keys: list[str], words: list[str]) -> None:
        self.keys = keys
        self.words = words
        self.solutions = 0
        self.shown: list[str] = []
        self.chosen: list[str] = []
        self.stands_for: dict[str, str] = {}

    def search(self) -> None:
        """Try all words for the next KEY that fit those chosen before."""
        if len(self.chosen) == len(self.keys):
            self.solutions += 1
            if len(self.shown) < SHOWN_SOLUTIONS:
                self.shown.append(" ".join(self.chosen))
            return
        key = self.keys[len(self.chosen)]
        for word in self.words:
            if len(word) != len(key):
                continue
            before = self.stands_for.copy()
            if self.add(key, word):
                self.chosen.append(word)
                self.search()
                self.chosen.pop()
            self.stands_for = before

    def add(self, key: str, word: str) -> bool:
        """Let the letters of the KEY stand for those of the word."""
        for secret, plain in zip(key, word):
            if secret in self.stands_for:
                if self.stands_for[secret] != plain:
                    return False
            elif plain in self.stands_for.values():
                return False
            else:
                self.stands_for[secret] = plain
        return True


# ---------------------------------------------------------------- commands


class Workshop:
    def __init__(self) -> None:
        self.texts: dict[str, str] = {}
        self.wheels: dict[str, Wheel] = {}
        self.ciphers: dict[str, list[Step]] = {}
        self.language = Language()
        self.words: set[str] = set()
        self.output: list[str] = []

    def say(self, text: str) -> None:
        self.output.append(text)

    def execute(self, words: list[str], block: list[tuple[int, str]], closed: bool) -> None:
        """Do a command; the block and closed are only for those with a block."""
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        form = FORMS[command]
        if command in ("lock", "open") and len(args) == 5:
            form += " FIRST LAST"
        check_form(form, args)
        if not closed:
            raise CommandError(f"{command} without end")
        if command in ("lock", "open") and args[1] not in self.ciphers:
            raise CommandError(f"no cipher {args[1]}")
        for sort, field in zip(FORMS[command].split(), args):
            if sort == "TEXT" and field not in self.texts:
                raise CommandError(f"no text {field}")
        if len(args) == 5 and command in ("lock", "open"):
            self.check_part(args[2], int(args[3]), int(args[4]))
        if command in ("keys", "break") and not self.language.is_known:
            raise CommandError("nothing learned yet")

        if command == "text":
            self.add_text(args[0], " ".join(args[1:]))
        elif command == "wheel":
            self.wheels[args[0]] = Wheel(args[1], args[2])
        elif command == "cipher":
            self.add_cipher(args[0], block)
        elif command in ("lock", "open"):
            self.use_cipher(command, args)
        elif command == "print":
            self.print_text(self.texts[args[0]])
        elif command == "same":
            self.compare(self.texts[args[0]], self.texts[args[1]])
        elif command == "list":
            self.show_list()
        elif command == "steps":
            self.show_cipher(args[0])
        elif command == "count":
            self.show_count(self.texts[args[0]])
        elif command == "index":
            self.show_index(self.texts[args[0]], int(args[1]))
        elif command == "repeats":
            self.show_repeats(self.texts[args[0]], int(args[1]))
        elif command == "slide":
            self.slide(self.texts[args[0]], self.texts[args[1]])
        elif command == "learn":
            self.language.learn(self.texts[args[0]])
        elif command == "forget":
            self.language = Language()
            self.words = set()
        elif command == "keys":
            self.show_key(args[0], int(args[1]))
        elif command == "break":
            self.break_text(self.texts[args[0]], args[1], args[2])
        elif command == "words":
            self.add_words(block)
        elif command == "fit":
            self.fit(args)

    # ------------------------------------------------------------ keeping

    def keep(self, name: str, text: str) -> None:
        self.texts[name] = text
        self.say(f"text {name}: {len(text)} letters")

    def add_text(self, name: str, words: str) -> None:
        text = clean(spell_digits(words))
        if not text:
            raise CommandError("no letters")
        self.keep(name, text)

    def check_part(self, name: str, first: int, last: int) -> None:
        if first > last:
            raise CommandError(f"{first} is after {last}")
        length = len(self.texts[name])
        if last > length:
            raise CommandError(f"text {name} has only {length} letters")

    def use_cipher(self, command: str, args: list[str]) -> None:
        """Do lock or open, for all of the text or for a part of it."""
        steps = self.ciphers[args[1]]
        text = self.texts[args[2]]
        first, last = 1, len(text)
        if len(args) == 5:
            first, last = int(args[3]), int(args[4])
        part = text[first - 1:last]
        part = lock_text(steps, part) if command == "lock" else open_text(steps, part)
        self.keep(args[0], text[:first - 1] + part + text[last:])

    def add_cipher(self, name: str, block: list[tuple[int, str]]) -> None:
        if not block:
            raise CommandError("cipher has no steps")
        steps: list[Step] = []
        for number, line in block:
            try:
                steps.append(self.read_step(line.split()))
            except CommandError as error:
                self.say(f"line {number}: {error}")
        if len(steps) == len(block):
            self.ciphers[name] = steps

    def read_step(self, words: list[str]) -> Step:
        if words[0] not in STEP_FORMS:
            raise CommandError(f"unknown step {words[0]}")
        step = Step(words[0])
        args = words[1:]
        form = STEP_FORMS[step.word]
        check_form(form, args)
        if step.word == "use":
            step.key = args[0]
            if step.key not in self.ciphers:
                raise CommandError(f"no cipher {step.key}")
            step.steps = self.ciphers[step.key]
        elif step.word == "wheels":
            step.key = args[0]
            for name in args[1:]:
                if name not in self.wheels:
                    raise CommandError(f"no wheel {name}")
                step.wheels.append(self.wheels[name])
                step.wheel_names.append(name)
            if len(step.wheels) != len(step.key):
                raise CommandError(f"{len(step.wheels)} wheels but {len(step.key)} letters")
        elif step.word == "affine":
            step.factor = int(args[0])
            step.number = int(args[1])
        elif form == "KEY":
            step.key = args[0]
        elif form != "":
            step.number = int(args[0])
        return step

    # ------------------------------------------------------------ showing

    def show_cipher(self, name: str) -> None:
        if name not in self.ciphers:
            raise CommandError(f"no cipher {name}")
        self.say(f"cipher {name}")
        self.show_steps(self.ciphers[name], "  ")
        self.say("end")

    def show_steps(self, steps: list[Step], indent: str) -> None:
        for step in steps:
            self.say(indent + step.written())
            self.show_steps(step.steps, indent + "  ")

    def print_text(self, text: str) -> None:
        width = GROUP_LETTERS * LINE_GROUPS
        for start in range(0, len(text), width):
            line = text[start:start + width]
            groups = [line[i:i + GROUP_LETTERS] for i in range(0, len(line), GROUP_LETTERS)]
            self.say(f"{start + 1:4d} " + " ".join(groups))

    def compare(self, first: str, second: str) -> None:
        if first == second:
            self.say("same text")
            return
        equal = sum(1 for a, b in zip(first, second) if a == b)
        self.say(f"{equal} of {min(len(first), len(second))} letters are the same")

    def show_list(self) -> None:
        if not self.texts and not self.wheels and not self.ciphers:
            self.say("nothing here")
        for name in sorted(self.texts):
            self.say(f"text {name}: {len(self.texts[name])} letters")
        for name in sorted(self.wheels):
            self.say(f"wheel {name}: {self.wheels[name].order} {self.wheels[name].notch}")
        for name in sorted(self.ciphers):
            self.say(f"cipher {name}: {len(self.ciphers[name])} steps")

    def show_count(self, text: str) -> None:
        counts = count_letters(text)
        highest = max(counts)
        for i in by_frequency(counts):
            if counts[i] > 0:
                share = counts[i] * 1000 // len(text)
                percent = f"{share // 10}.{share % 10}"
                bar = "*" * ((counts[i] * LONGEST_BAR + highest - 1) // highest)
                self.say(f"{ALPHABET[i]} {counts[i]:5d} {percent:>5}% {bar}")
        missing = "".join(letter for letter in ALPHABET if letter not in text)
        if missing:
            self.say(f"missing: {missing}")

    def show_index(self, text: str, longest: int) -> None:
        best = 0
        best_value = -1
        for length in range(1, longest + 1):
            value = sum(coincidence(part) for part in deal_out(text, length)) // length
            self.say(f"{length:2d} {value // 10000}.{value % 10000:04d}")
            if value > best_value:
                best = length
                best_value = value
        self.say(f"best {best}")

    def show_repeats(self, text: str, length: int) -> None:
        places: dict[str, list[int]] = {}
        for i in range(len(text) - length + 1):
            places.setdefault(text[i:i + length], []).append(i + 1)
        groups = [group for group in places if len(places[group]) > 1]
        if not groups:
            self.say("no repeats")
            return
        groups.sort(key=lambda group: (-len(places[group]), places[group][0]))
        for group in groups[:SHOWN_REPEATS]:
            self.say(f"{group} at " + ", ".join(str(place) for place in places[group]))
        if len(groups) > SHOWN_REPEATS:
            self.say(f"{len(groups) - SHOWN_REPEATS} more")

        gaps: list[int] = []
        for group in groups:
            found = places[group]
            for i in range(len(found) - 1):
                gaps.append(found[i + 1] - found[i])
        divided = [0] * (LARGEST_DIVISOR + 1)
        for divisor in range(2, LARGEST_DIVISOR + 1):
            divided[divisor] = len([gap for gap in gaps if gap % divisor == 0])
        ranking = sorted(range(2, LARGEST_DIVISOR + 1), key=lambda i: (-divided[i], -i))
        parts = [f"{divisor} divides {divided[divisor]}" for divisor in ranking[:3]]
        self.say(f"{len(gaps)} gaps, " + ", ".join(parts))

    def slide(self, first: str, second: str) -> None:
        best = 0
        best_equal = -1
        for distance in range(len(second)):
            equal = 0
            for i in range(min(len(first), len(second) - distance)):
                if first[i] == second[i + distance]:
                    equal += 1
            if equal > best_equal:
                best = distance
                best_equal = equal
        self.say(f"{best_equal} equal letters at distance {best}")

    # ------------------------------------------------------------ breaking

    def show_key(self, name: str, length: int) -> None:
        text = self.texts[name]
        if len(text) < length:
            raise CommandError(f"text {name} is too short")
        self.say(f"key {self.language.find_key(text, length)}")

    def break_text(self, text: str, kind: str, name: str) -> None:
        best_values = ""
        best_text = ""
        best_score = -1
        for step in self.steps_to_try(text, kind):
            result = step.open(text)
            score = self.language.score(result)
            if score > best_score:
                best_values = step.key if step.key else str(step.number)
                if kind == "affine":
                    best_values = f"{step.factor} {step.number}"
                best_text = result
                best_score = score
        self.say(f"{kind} {best_values}, score {best_score}")
        self.keep(name, best_text)

    def steps_to_try(self, text: str, kind: str) -> list[Step]:
        """Return the steps that may have made the text, in their order."""
        keys: list[str] = []
        first, last = 2, 20
        factors = [1]
        if kind == "swap":
            keys = [self.language.find_swap(text)]
        elif kind == "columns":
            keys = column_keys()
        elif kind == "vigenere":
            longest = min(KEY_LENGTH, len(text))
            keys = [self.language.find_key(text, i) for i in range(1, longest + 1)]
        elif kind == "beaufort":
            longest = min(KEY_LENGTH, len(text))
            keys = [self.language.find_beaufort_key(text, i) for i in range(1, longest + 1)]
        elif kind == "shift":
            first, last = 0, SIZE - 1
        elif kind == "affine":
            first, last = 0, SIZE - 1
            factors = FACTORS
        steps: list[Step] = []
        for key in keys:
            step = Step(kind)
            step.key = key
            steps.append(step)
        if not keys:
            for factor in factors:
                for number in range(first, last + 1):
                    step = Step(kind)
                    step.factor = factor
                    step.number = number
                    steps.append(step)
        return steps

    # ------------------------------------------------------------ words

    def add_words(self, block: list[tuple[int, str]]) -> None:
        new_words: list[str] = []
        all_right = True
        for number, line in block:
            for word in line.split():
                if not is_capitals(word, KEY_LENGTH):
                    self.say(f"line {number}: bad word {word}")
                    all_right = False
                    break
                new_words.append(word)
        if all_right:
            self.words.update(new_words)
            self.say(f"{len(self.words)} words")

    def fit(self, keys: list[str]) -> None:
        if not self.words:
            raise CommandError("no words")
        fitter = Fitter(keys, sorted(self.words))
        fitter.search()
        for line in fitter.shown:
            self.say(line)
        self.say(f"{fitter.solutions} solutions")


# ---------------------------------------------------------------- input


def is_ignored(line: str) -> bool:
    text = line.strip()
    return text == "" or text.startswith("#")


def main() -> None:
    workshop = Workshop()
    lines = sys.stdin.read().split("\n")
    position = 0
    while position < len(lines):
        words = lines[position].split()
        position += 1
        if is_ignored(lines[position - 1]):
            continue
        number = position
        block: list[tuple[int, str]] = []
        closed = words[0] not in BLOCK_COMMANDS
        while position < len(lines) and not closed:
            line = lines[position]
            position += 1
            if line.strip() == "end":
                closed = True
            elif not is_ignored(line):
                block.append((position, line))
        try:
            workshop.execute(words, block, closed)
        except CommandError as error:
            workshop.say(f"line {number}: {error}")
    for line in workshop.output:
        print(line)


main()
