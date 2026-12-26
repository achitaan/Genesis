#!/usr/bin/env python3
"""Command line tool for braids: reads commands on stdin, prints results.

Braid words are plain strings of the letters a-g / A-G, written out in full.
"""
import re
import sys
from math import gcd

MAX_LENGTH = 200
MAX_SWITCH_LENGTH = 30
MAX_POWER = 20

TOKEN = re.compile(r"[a-gA-G1()\[\],=]|@[a-z]+|\^-?[0-9]+")


class CommandError(Exception):
    """An error message for the current input line."""


# ---------------------------------------------------------------- parsing

def tokenize(line, start):
    """Cut line[start:] into (column, token) pairs."""
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(line, pos)
        if not match:
            raise CommandError(
                f"column {pos + 1}: unexpected character {line[pos]}")
        tokens.append((pos + 1, match.group()))
        pos = match.end()
    return tokens


def inverse(word):
    return word[::-1].swapcase()


class Parser:
    """Recursive descent parser.

    A braid value is its written out word, or None if it is longer than
    MAX_LENGTH.  Errors of meaning are collected, so that syntax errors come
    first and the leftmost error of meaning wins.
    """

    def __init__(self, tokens, end_column, names):
        self.tokens = tokens
        self.index = 0
        self.end_column = end_column
        self.names = names
        self.errors = []

    def peek(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index][1]
        return ""

    def fail(self):
        if self.index < len(self.tokens):
            column, token = self.tokens[self.index]
            raise CommandError(f"column {column}: unexpected {token}")
        raise CommandError(
            f"column {self.end_column}: unexpected end of line")

    def take(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def expect(self, wanted):
        if self.peek() != wanted:
            self.fail()
        self.take()

    def name(self):
        if not self.peek().startswith("@"):
            self.fail()
        return self.take()[1]

    @staticmethod
    def join(parts):
        if any(part is None for part in parts):
            return None
        word = "".join(parts)
        return word if len(word) <= MAX_LENGTH else None

    def braid(self):
        items = [self.item()]
        while self.starts_item(self.peek()):
            items.append(self.item())
        return self.join(items)

    @staticmethod
    def starts_item(token):
        return token != "" and token[0] not in ")],=^"

    def item(self):
        if not self.starts_item(self.peek()):
            self.fail()
        column, token = self.take()
        if token == "1":
            word = ""
        elif token == "(":
            word = self.braid()
            self.expect(")")
        elif token == "[":
            x = self.braid()
            self.expect(",")
            y = self.braid()
            self.expect("]")
            if x is None or y is None:
                word = None
            else:
                word = self.join([x, y, inverse(x), inverse(y)])
        elif token.startswith("@"):
            if token not in self.names:
                self.errors.append((column, f"unknown braid {token}"))
            word = self.names.get(token, "")
        else:
            word = token
        if self.peek().startswith("^"):
            word = self.power(word)
        return word

    def power(self, word):
        column, token = self.take()
        times = int(token.lstrip("^-"))
        if not 1 <= times <= MAX_POWER:
            self.errors.append((column, f"{token} is out of range"))
            return ""
        if word is None:
            return None
        if token[1] == "-":
            word = inverse(word)
        return self.join([word] * times)

    def finish(self, braids):
        if self.index < len(self.tokens):
            self.fail()
        if self.errors:
            column, message = min(self.errors)
            raise CommandError(f"column {column}: {message}")
        if any(word is None for word in braids):
            raise CommandError(
                f"braid longer than {MAX_LENGTH} crossings")


# ---------------------------------------------------------------- basics

def place(letter):
    """Index (from 0) of the left place of a crossing."""
    return ord(letter.lower()) - ord("a")


def arrangement(n, word):
    """For every bottom place, the top place of the strand arriving there."""
    order = list(range(n))
    for letter in word:
        i = place(letter)
        order[i], order[i + 1] = order[i + 1], order[i]
    return order


def ends(n, word):
    """For every top place, the bottom place of its strand."""
    result = [0] * n
    for bottom, top in enumerate(arrangement(n, word)):
        result[top] = bottom
    return result


def writhe(word):
    return sum(1 if letter.islower() else -1 for letter in word)


def cycles(perm):
    seen = set()
    for start in range(len(perm)):
        if start in seen:
            continue
        cycle = []
        current = start
        while current not in seen:
            seen.add(current)
            cycle.append(current)
            current = perm[current]
        yield cycle


def show_word(word):
    return word or "-"


# ---------------------------------------------------------------- commands

def info(n, word):
    final = ends(n, word)
    order = 1
    for cycle in cycles(final):
        order = order * len(cycle) // gcd(order, len(cycle))
    places = " ".join(str(p + 1) for p in final)
    return [f"{len(word)} crossings, writhe {writhe(word)}, "
            f"ends {places}, order {order}"]


def draw(n, word):
    rows = []
    depth = [0] * n
    for letter in word:
        i = place(letter)
        row = max(depth[i], depth[i + 1])
        depth[i] = depth[i + 1] = row + 1
        if row == len(rows):
            rows.append({})
        rows[row][i] = "\\\\/" if letter.islower() else "\\//"
    lines = []
    for crossings in rows or [{}]:
        chars = list(" ".join("|" * n))
        for i, picture in crossings.items():
            chars[2 * i:2 * i + 3] = picture
        lines.append("".join(chars).rstrip())
    return lines


def reduce_word(n, word):
    stack = []
    for letter in word:
        if stack and stack[-1] == letter.swapcase():
            stack.pop()
        else:
            stack.append(letter)
    return [show_word("".join(stack))]


def links(n, word):
    components = list(cycles(ends(n, word)))
    owner = {p: k for k, cycle in enumerate(components) for p in cycle}
    strands = [owner[p] for p in range(n)]
    totals = {}
    for letter in word:
        i = place(letter)
        pair = tuple(sorted((strands[i], strands[i + 1])))
        totals[pair] = totals.get(pair, 0) + writhe(letter)
        strands[i], strands[i + 1] = strands[i + 1], strands[i]
    lines = []
    for k, cycle in enumerate(components):
        places = " ".join(str(p + 1) for p in cycle)
        lines.append(f"component {k + 1}: places {places}, "
                     f"writhe {totals.get((k, k), 0)}")
    for i in range(len(components)):
        for j in range(i + 1, len(components)):
            lines.append(f"linking {i + 1} {j + 1}: "
                         f"{totals.get((i, j), 0) // 2}")
    return lines


def count_solutions(matrix, modulus):
    """Number of x modulo `modulus` with matrix * x = 0 (square matrix).

    Diagonalises the matrix with invertible row and column operations.
    """
    m = [[v % modulus for v in row] for row in matrix]
    size = len(m)
    count = 1
    for k in range(size):
        while True:
            entries = [(m[r][c], r, c) for r in range(k, size)
                       for c in range(k, size) if m[r][c]]
            if not entries:
                return count * modulus ** (size - k)
            value, r, c = min(entries)
            m[k], m[r] = m[r], m[k]
            for row in m:
                row[k], row[c] = row[c], row[k]
            for r in range(k + 1, size):
                q = m[r][k] // value
                m[r] = [(a - q * b) % modulus for a, b in zip(m[r], m[k])]
            for c in range(k + 1, size):
                q = m[k][c] // value
                for row in m:
                    row[c] = (row[c] - q * row[k]) % modulus
            if not any(m[k][k + 1:]) and \
                    not any(m[r][k] for r in range(k + 1, size)):
                break
        count *= gcd(m[k][k], modulus)
    return count


def colours(n, modulus, word):
    """Each place holds its colour as a linear form in the top colours."""
    state = [[int(i == j) for j in range(n)] for i in range(n)]
    for letter in word:
        i = place(letter)
        left, right = state[i], state[i + 1]
        over, under = (left, right) if letter.islower() else (right, left)
        changed = [(2 * t - u) % modulus for t, u in zip(over, under)]
        if letter.islower():
            state[i], state[i + 1] = changed, over
        else:
            state[i], state[i + 1] = over, changed
    matrix = [[v - (i == j) for j, v in enumerate(row)]
              for i, row in enumerate(state)]
    return [f"{count_solutions(matrix, modulus)} colourings"]


# ---------------------------------------------------------- normal form
# A simple braid is its arrangement (tuple: top place at every bottom place).

def swap_places(simple, i):
    """simple followed by the crossing i."""
    result = list(simple)
    result[i], result[i + 1] = result[i + 1], result[i]
    return tuple(result)


def remove_first(simple, i):
    """The rest of a simple braid that begins with the crossing i."""
    other = {i: i + 1, i + 1: i}
    return tuple(other.get(top, top) for top in simple)


def first_letters(simple):
    position = [0] * len(simple)
    for bottom, top in enumerate(simple):
        position[top] = bottom
    return [i for i in range(len(simple) - 1)
            if position[i] > position[i + 1]]


def left_weight(s, t):
    """Move crossings from t into s until the pair is left weighted."""
    moved = False
    while True:
        for i in first_letters(t):
            if s[i] < s[i + 1]:
                s = swap_places(s, i)
                t = remove_first(t, i)
                moved = True
                break
        else:
            return s, t, moved


def normal_form(n, word):
    """Return (number of half turns, tuple of simple parts)."""
    identity = tuple(range(n))
    half_turn = identity[::-1]
    power = 0
    parts = []
    for letter in word:
        i = place(letter)
        if letter.islower():
            factor = swap_places(identity, i)
        else:
            # x^-1 = D^-1 (D x^-1); D^-1 moves left and mirrors the parts.
            parts = [tuple(n - 1 - top for top in reversed(part))
                     for part in parts]
            power -= 1
            factor = swap_places(half_turn, i)
        parts.append(factor)
        changed = True
        while changed:
            changed = False
            for k in range(len(parts) - 2, -1, -1):
                parts[k], parts[k + 1], moved = left_weight(
                    parts[k], parts[k + 1])
                changed = changed or moved
            parts = [part for part in parts if part != identity]
        while parts and parts[0] == half_turn:
            parts.pop(0)
            power += 1
    return power, tuple(parts)


def simple_word(simple):
    """The first word in ASCII order for a simple braid."""
    letters = []
    while True:
        starts = first_letters(simple)
        if not starts:
            return "".join(letters)
        letters.append("abcdefg"[starts[0]])
        simple = remove_first(simple, starts[0])


def normal(n, word):
    power, parts = normal_form(n, word)
    text = " ".join(map(simple_word, parts)) or "-"
    return [f"half turns {power}, parts {text}"]


def same(n, first, second):
    if normal_form(n, first) == normal_form(n, second):
        return ["same"]
    if ends(n, first) != ends(n, second):
        return ["different ends"]
    if writhe(first) != writhe(second):
        return ["different writhe"]
    return ["different"]


# ---------------------------------------------------------------- polynomial

def make_hook(matching, n, i):
    """Put a hook below the tangle; return (matching, closed loop?)."""
    a, b = n + i, n + i + 1
    if matching[a] == b:
        return matching, True
    result = list(matching)
    x, y = matching[a], matching[b]
    result[x], result[y] = y, x
    result[a], result[b] = b, a
    return tuple(result), False


def closure_loops(matching, n):
    seen = set()
    loops = 0
    for start in range(2 * n):
        if start in seen:
            continue
        loops += 1
        point = start
        while point not in seen:
            seen.add(point)
            other = matching[point]
            seen.add(other)
            point = (other + n) % (2 * n)
    return loops


def bracket_terms(n, word):
    """Kauffman bracket of the closed braid as {exponent of A: coefficient}.

    A polynomial in q = A^2 is packed into one integer with `bits` bits per
    coefficient and an offset for negative powers.  Every crossing factor is
    multiplied by A, which is divided out at the end.
    """
    bits = len(word) * 2 + n + 8
    offset = len(word) + n + 2

    def times_loop(value):
        return -((value << bits) + (value >> bits))

    start = tuple(list(range(n, 2 * n)) + list(range(n)))
    states = {start: 1 << (bits * offset)}
    for letter in word:
        i = place(letter)
        small = letter.islower()
        following = {}
        for matching, value in states.items():
            straight = value << bits if small else value
            hook = value if small else value << bits
            following[matching] = following.get(matching, 0) + straight
            joined, loop = make_hook(matching, n, i)
            if loop:
                hook = times_loop(hook)
            following[joined] = following.get(joined, 0) + hook
        states = following

    total = 0
    for matching, value in states.items():
        for _ in range(closure_loops(matching, n) - 1):
            value = times_loop(value)
        total += value

    terms = {}
    mask = (1 << bits) - 1
    half = 1 << (bits - 1)
    power = 0
    while total:
        digit = total & mask
        if digit >= half:
            digit -= 1 << bits
        if digit:
            terms[2 * (power - offset) - len(word)] = digit
        total = (total - digit) >> bits
        power += 1
    return terms


def format_polynomial(terms):
    text = ""
    for exponent in sorted(terms, reverse=True):
        coefficient = terms[exponent]
        size = abs(coefficient)
        if exponent == 0:
            body = str(size)
        else:
            variable = "A" if exponent == 1 else f"A^{exponent}"
            body = ("" if size == 1 else str(size)) + variable
        if not text:
            text = ("-" if coefficient < 0 else "") + body
        else:
            text += (" - " if coefficient < 0 else " + ") + body
    return text or "0"


def poly(n, word):
    w = writhe(word)
    sign = -1 if w % 2 else 1
    terms = {exponent - 3 * w: sign * value
             for exponent, value in bracket_terms(n, word).items()}
    return [format_polynomial(terms)]


def switch(n, limit, word):
    if len(word) > MAX_SWITCH_LENGTH:
        raise CommandError(
            f"braid longer than {MAX_SWITCH_LENGTH} crossings")
    closes = ends(n, word) == list(range(n))

    def loose(changed):
        new = "".join(letter.swapcase() if k in changed else letter
                      for k, letter in enumerate(word))
        return closes and writhe(new) == 0 and \
            normal_form(n, new) == (0, ())

    if loose(()):
        return ["already loose"]
    indices = range(len(word))
    for i in indices:
        if loose((i,)):
            return [f"switch {i + 1}"]
    if limit == 2:
        for i in indices:
            for j in range(i + 1, len(word)):
                if loose((i, j)):
                    return [f"switch {i + 1} {j + 1}"]
    return [f"cannot be loosened with {limit}"]


# ---------------------------------------------------------------- driver

STRANDS = (2, 8)
# command: (ranges of the leading numbers, number of braids, function)
COMMANDS = {
    "define": ((), 1, None),
    "info": ((STRANDS,), 1, info),
    "draw": ((STRANDS,), 1, draw),
    "reduce": ((STRANDS,), 1, reduce_word),
    "links": ((STRANDS,), 1, links),
    "colours": ((STRANDS, (2, 60)), 1, colours),
    "normal": ((STRANDS,), 1, normal),
    "same": ((STRANDS,), 2, same),
    "poly": ((STRANDS,), 1, poly),
    "switch": ((STRANDS, (1, 2)), 1, switch),
}


def read_number(field, low, high):
    if re.fullmatch("[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    raise CommandError(f"bad number {field}")


def execute(line, names):
    """Run one command line and return its output lines."""
    words = list(re.finditer("[^ ]+", line))
    command = words[0].group()
    if command not in COMMANDS:
        raise CommandError(f"unknown command {command}")
    ranges, braid_count, function = COMMANDS[command]
    if len(words) - 1 < len(ranges):
        raise CommandError("wrong number of fields")
    numbers = [read_number(word.group(), *bounds)
               for word, bounds in zip(words[1:], ranges)]
    start = words[len(ranges)].end()
    parser = Parser(tokenize(line, start), len(line.rstrip(" ")) + 1, names)

    name = None
    if command == "define":
        name = parser.name()
        parser.expect("=")
    braids = [parser.braid()]
    if braid_count == 2:
        parser.expect(",")
        braids.append(parser.braid())
    parser.finish(braids)

    if command == "define":
        names[name] = braids[0]
        return []
    n = numbers[0]
    for word in braids:
        for letter in word:
            if place(letter) + 2 > n:
                raise CommandError(f"crossing {letter} needs "
                                   f"{place(letter) + 2} strands")
    return function(*numbers, *braids)


def main():
    names = {}
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            for output in execute(line, names):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
