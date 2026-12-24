"""Analyse and break classical ciphers in English messages.

The input holds messages, each introduced by a header line:

    == TITLE [| METHOD [KEY]]

METHOD is one of auto (the default), caesar, affine, vigenere or railfence.
With a key the message is simply deciphered; without one the key is searched
for by comparing letter frequencies with those of English.  Caesar keys are
a number, affine keys "a,b", Vigenere keys a word and rail fence keys the
number of rails.
"""

import math
import sys
import textwrap
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from string import ascii_uppercase as ALPHABET
from typing import NamedTuple

# Relative frequencies of the letters A to Z in English, in percent.
ENGLISH = dict(
    zip(
        ALPHABET,
        (
            8.17, 1.49, 2.78, 4.25, 12.70, 2.23, 2.02, 6.09, 6.97, 0.15,
            0.77, 4.03, 2.41, 6.75, 7.51, 1.93, 0.10, 5.99, 6.33, 9.06,
            2.76, 0.98, 2.36, 0.15, 1.97, 0.07,
        ),
    )
)  # fmt: skip

COMMON_PAIRS = frozenset(
    "TH HE IN ER AN RE ND AT ON NT HA ES ST EN ED TO IT OU EA HI IS OR TI AS "
    "TE ET NG OF AL DE SE LE SA SI AR VE RA LD UR".split()
)

MIN_LETTERS = 20
MAX_KEY_LENGTH = 12
MAX_RAILS = 10
# Fewest letters per key letter that still allow a guess.
MIN_COLUMN = 8


class CipherError(Exception):
    pass


class Message(NamedTuple):
    title: str
    method: str
    key: str | None
    text: str


class Solution(NamedTuple):
    method: str
    key: str
    text: str


# --- Letters ---------------------------------------------------------------


def letters_of(text: str) -> str:
    return "".join(c for c in text.upper() if c in ALPHABET)


def map_letters(text: str, substitute: Callable[[int, int], int]) -> str:
    """Replace letters, keeping case and everything else.

    ``substitute`` receives the letter's place among the letters of the text
    and its place in the alphabet, and returns the new place in the alphabet.
    """
    result = []
    index = 0
    for character in text:
        place = ALPHABET.find(character.upper())
        if place < 0:
            result.append(character)
            continue
        letter = ALPHABET[substitute(index, place) % 26]
        result.append(letter if character.isupper() else letter.lower())
        index += 1
    return "".join(result)


# --- Deciphering with a known key ------------------------------------------


def decipher_caesar(text: str, shift: int) -> str:
    return map_letters(text, lambda _, place: place - shift)


def decipher_affine(text: str, factor: int, offset: int) -> str:
    inverse = pow(factor, -1, 26)
    return map_letters(text, lambda _, place: inverse * (place - offset))


def decipher_vigenere(text: str, key: str) -> str:
    shifts = [ALPHABET.index(letter) for letter in key]
    return map_letters(text, lambda i, place: place - shifts[i % len(shifts)])


def decipher_railfence(text: str, rails: int) -> str:
    """Undo a zigzag transposition, which moves every character."""
    period = max(1, 2 * (rails - 1))

    def rail_of(index: int) -> int:
        phase = index % period
        return min(phase, period - phase)

    order = sorted(range(len(text)), key=rail_of)
    plain = [""] * len(text)
    for character, index in zip(text, order):
        plain[index] = character
    return "".join(plain)


# --- Statistics ------------------------------------------------------------


def coincidence(letters: str) -> float:
    """Return the chance that two letters drawn at random are equal.

    English text gives about 0.067, evenly mixed letters 0.038.
    """
    if len(letters) < 2:
        return 0.0
    pairs = sum(n * (n - 1) for n in Counter(letters).values())
    return pairs / (len(letters) * (len(letters) - 1))


def distance_from_english(letters: str) -> float:
    """Return the chi-squared statistic; smaller is more like English."""
    counts = Counter(letters)
    total = 0.0
    for letter, percent in ENGLISH.items():
        expected = len(letters) * percent / 100
        total += (counts[letter] - expected) ** 2 / expected
    return total


def common_pair_share(text: str) -> float:
    letters = letters_of(text)
    pairs = [a + b for a, b in zip(letters, letters[1:])]
    if not pairs:
        return 0.0
    return sum(pair in COMMON_PAIRS for pair in pairs) / len(pairs)


# --- Searching for keys ----------------------------------------------------


def best_shift(letters: str) -> int:
    return min(
        range(26),
        key=lambda shift: distance_from_english(decipher_caesar(letters, shift)),
    )


def break_caesar(text: str) -> Solution:
    shift = best_shift(letters_of(text))
    return Solution("caesar", str(shift), decipher_caesar(text, shift))


def break_affine(text: str) -> Solution:
    letters = letters_of(text)
    candidates = [
        (factor, offset)
        for factor in range(1, 26)
        if math.gcd(factor, 26) == 1
        for offset in range(26)
    ]
    factor, offset = min(
        candidates,
        key=lambda key: distance_from_english(decipher_affine(letters, *key)),
    )
    plain = decipher_affine(text, factor, offset)
    return Solution("affine", f"{factor},{offset}", plain)


def columns(letters: str, count: int) -> list[str]:
    return [letters[start::count] for start in range(count)]


def guess_vigenere_key(letters: str, length: int) -> str:
    """Solve every column as a Caesar cipher of its own."""
    return "".join(ALPHABET[best_shift(part)] for part in columns(letters, length))


def break_vigenere(text: str) -> Solution:
    """Try all key lengths; on equal results the shortest key wins."""
    letters = letters_of(text)
    longest = max(1, min(MAX_KEY_LENGTH, len(letters) // MIN_COLUMN))
    keys = [guess_vigenere_key(letters, n) for n in range(1, longest + 1)]
    key = max(
        keys, key=lambda key: common_pair_share(decipher_vigenere(letters, key))
    )
    return Solution("vigenere", key, decipher_vigenere(text, key))


def break_railfence(text: str) -> Solution:
    rails = max(
        range(2, MAX_RAILS + 1),
        key=lambda n: common_pair_share(decipher_railfence(text, n)),
    )
    return Solution("railfence", str(rails), decipher_railfence(text, rails))


BREAKERS: dict[str, Callable[[str], Solution]] = {
    "caesar": break_caesar,
    "affine": break_affine,
    "vigenere": break_vigenere,
    "railfence": break_railfence,
}


def solve_automatically(text: str) -> Solution:
    """Try the message as it is and every method; keep the best reading."""
    plain = Solution("none", "-", text)
    solutions = [plain, *(breaker(text) for breaker in BREAKERS.values())]
    # max() keeps the first of equals, so simpler ciphers win ties.
    return max(solutions, key=lambda solution: common_pair_share(solution.text))


# --- Keys given by the user ------------------------------------------------


def parse_whole_number(text: str) -> int:
    try:
        return int(text)
    except ValueError:
        raise CipherError(f"'{text}' is not a whole number") from None


def decipher_with_key(method: str, key: str, text: str) -> str:
    match method:
        case "caesar":
            return decipher_caesar(text, parse_whole_number(key))
        case "affine":
            numbers = [parse_whole_number(part) for part in key.split(",")]
            if len(numbers) != 2:
                raise CipherError("an affine key is two numbers, 'a,b'")
            factor, offset = numbers
            if math.gcd(factor, 26) != 1:
                raise CipherError(f"factor {factor} cannot be undone")
            return decipher_affine(text, factor, offset)
        case "vigenere":
            word = key.upper()
            if letters_of(word) != word:
                raise CipherError(f"key '{key}' must consist of letters")
            return decipher_vigenere(text, word)
        case "railfence":
            rails = parse_whole_number(key)
            if not 2 <= rails <= MAX_RAILS:
                raise CipherError(f"rails must be from 2 to {MAX_RAILS}")
            return decipher_railfence(text, rails)
        case "auto":
            raise CipherError("a key needs a method")
    raise CipherError(f"unknown method '{method}'")


def solve(message: Message) -> Solution:
    if message.key is not None:
        plain = decipher_with_key(message.method, message.key, message.text)
        return Solution(message.method, message.key, plain)
    if message.method != "auto" and message.method not in BREAKERS:
        raise CipherError(f"unknown method '{message.method}'")
    count = len(letters_of(message.text))
    if count < MIN_LETTERS:
        raise CipherError(f"{count} letters are too few to find a key")
    if message.method == "auto":
        return solve_automatically(message.text)
    return BREAKERS[message.method](message.text)


# --- Input and output ------------------------------------------------------


def parse_header(line: str) -> tuple[str, str, str | None]:
    title, _, settings = line.removeprefix("==").partition("|")
    method, _, key = settings.strip().partition(" ")
    return title.strip() or "untitled", method or "auto", key.strip() or None


def read_messages(lines: Iterable[str]) -> Iterator[Message]:
    header: tuple[str, str, str | None] | None = None
    body: list[str] = []
    for line in map(str.strip, lines):
        if line.startswith("=="):
            if header:
                yield Message(*header, " ".join(body))
            header = parse_header(line)
            body = []
        elif line and header:
            body.append(line)
        elif line:
            print(f"ignored before the first header: {line}")
    if header:
        yield Message(*header, " ".join(body))


def print_statistics(text: str) -> None:
    letters = letters_of(text)
    top = sorted(Counter(letters).items(), key=lambda item: (-item[1], item[0]))
    shares = " ".join(f"{a}:{100 * n / len(letters):.0f}%" for a, n in top[:6])
    print(f"letters: {len(letters)}, coincidence: {coincidence(letters):.4f}")
    print(f"most frequent: {shares}")


def report(message: Message) -> None:
    print(f"== {message.title}")
    if not letters_of(message.text):
        print("error: the message has no letters")
        return
    print_statistics(message.text)
    try:
        solution = solve(message)
    except CipherError as error:
        print(f"error: {error}")
        return
    print(f"cipher: {solution.method}, key: {solution.key}")
    if message.key is None and common_pair_share(solution.text) < 0.3:
        print("warning: the result does not look like English")
    print(textwrap.indent(textwrap.fill(solution.text, 68), "  "))


def main() -> None:
    for message in read_messages(sys.stdin):
        report(message)
        print()


if __name__ == "__main__":
    main()
