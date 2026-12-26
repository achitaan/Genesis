"""Work with braids: read commands from stdin, print results.

Layout: tokenizer, parser (syntax tree), expansion to letters, then one
section per group of commands, then the command dispatcher.

A braid is a string of letters.  Small letters are positive crossings.
"""
import re
import sys
from itertools import combinations
from math import gcd

MAX_LENGTH = 200
MAX_SWITCH_LENGTH = 30


class BraidError(Exception):
    """An error message to be printed for the current line."""


# ---------------------------------------------------------------- tokens

TOKEN_RE = re.compile(r"[a-gA-G1]|@[a-z]+|\^-?[0-9]+|[()\[\],=]")


class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column


def tokenize(line, start):
    tokens = []
    pos = start
    while pos < len(line):
        if line[pos] == " ":
            pos += 1
            continue
        match = TOKEN_RE.match(line, pos)
        if not match:
            raise BraidError(f"column {pos + 1}: unexpected character {line[pos]}")
        tokens.append(Token(match.group(), pos + 1))
        pos = match.end()
    return tokens


# ---------------------------------------------------------------- parser

class Parser:
    """Recursive descent parser.

    A braid is a list of (atom, exponent_token) pairs.  An atom is one of
    ("letter", c), ("empty",), ("name", token), ("group", braid),
    ("commutator", braid, braid).
    """

    def __init__(self, tokens, end_column):
        self.tokens = tokens
        self.pos = 0
        self.end_column = end_column

    def peek(self):
        return self.tokens[self.pos].text if self.pos < len(self.tokens) else None

    def fail(self):
        if self.pos < len(self.tokens):
            token = self.tokens[self.pos]
            raise BraidError(f"column {token.column}: unexpected {token.text}")
        raise BraidError(f"column {self.end_column}: unexpected end of line")

    def take(self):
        token = self.tokens[self.pos]
        self.pos += 1
        return token

    def expect(self, text):
        if self.peek() != text:
            self.fail()
        return self.take()

    def name(self):
        text = self.peek()
        if text is None or not text.startswith("@"):
            self.fail()
        return self.take().text

    def end(self):
        if self.pos < len(self.tokens):
            self.fail()

    @staticmethod
    def starts_item(text):
        return text is not None and (
            text[0] == "@" or text in ("1", "(", "[") or (len(text) == 1 and text.isalpha()))

    def braid(self):
        if not self.starts_item(self.peek()):
            self.fail()
        items = []
        while self.starts_item(self.peek()):
            items.append(self.item())
        return items

    def item(self):
        token = self.take()
        text = token.text
        if text == "1":
            atom = ("empty",)
        elif text.startswith("@"):
            atom = ("name", token)
        elif text == "(":
            atom = ("group", self.braid())
            self.expect(")")
        elif text == "[":
            first = self.braid()
            self.expect(",")
            second = self.braid()
            self.expect("]")
            atom = ("commutator", first, second)
        else:
            atom = ("letter", text)
        exponent = None
        if (self.peek() or "").startswith("^"):
            exponent = self.take()
        return atom, exponent


# ---------------------------------------------------------------- expansion

def check_references(line_tokens, definitions, skip):
    """Report the leftmost unknown name or bad exponent."""
    for token in line_tokens[skip:]:
        text = token.text
        if text.startswith("@") and text not in definitions:
            raise BraidError(f"column {token.column}: unknown braid {text}")
        if text.startswith("^") and not 1 <= abs(int(text[1:])) <= 20:
            raise BraidError(f"column {token.column}: {text} is out of range")


def length_of(braid, definitions):
    total = 0
    for atom, exponent in braid:
        kind = atom[0]
        if kind == "letter":
            size = 1
        elif kind == "empty":
            size = 0
        elif kind == "name":
            size = len(definitions[atom[1].text])
        elif kind == "group":
            size = length_of(atom[1], definitions)
        else:
            size = 2 * (length_of(atom[1], definitions) + length_of(atom[2], definitions))
        if exponent:
            size *= abs(int(exponent.text[1:]))
        total += size
    return total


def inverse(word):
    return word[::-1].swapcase()


def expand(braid, definitions):
    parts = []
    for atom, exponent in braid:
        kind = atom[0]
        if kind == "letter":
            word = atom[1]
        elif kind == "empty":
            word = ""
        elif kind == "name":
            word = definitions[atom[1].text]
        elif kind == "group":
            word = expand(atom[1], definitions)
        else:
            x = expand(atom[1], definitions)
            y = expand(atom[2], definitions)
            word = x + y + inverse(x) + inverse(y)
        if exponent:
            count = int(exponent.text[1:])
            word = (word if count > 0 else inverse(word)) * abs(count)
        parts.append(word)
    return "".join(parts)


# ---------------------------------------------------------------- basics

def index_of(letter):
    """Left place (from 0) of the crossing."""
    return ord(letter.lower()) - ord("a")


def writhe(word):
    return sum(1 if c.islower() else -1 for c in word)


def bottom_strands(n, word):
    """For every bottom place the top place of the strand arriving there."""
    places = list(range(n))
    for c in word:
        i = index_of(c)
        places[i], places[i + 1] = places[i + 1], places[i]
    return places


def ends(n, word):
    result = [0] * n
    for bottom, top in enumerate(bottom_strands(n, word)):
        result[top] = bottom
    return result


def cycles(permutation):
    seen = set()
    result = []
    for start in range(len(permutation)):
        if start in seen:
            continue
        cycle = []
        place = start
        while place not in seen:
            seen.add(place)
            cycle.append(place)
            place = permutation[place]
        result.append(cycle)
    return result


def free_reduce(word):
    stack = []
    for c in word:
        if stack and stack[-1] == c.swapcase():
            stack.pop()
        else:
            stack.append(c)
    return "".join(stack)


def info(n, word):
    final = ends(n, word)
    order = 1
    for cycle in cycles(final):
        order = order * len(cycle) // gcd(order, len(cycle))
    places = " ".join(str(p + 1) for p in final)
    return [f"{len(word)} crossings, writhe {writhe(word)}, ends {places}, order {order}"]


def draw(n, word):
    rows = []
    depth = [0] * n
    for c in word:
        i = index_of(c)
        row = max(depth[i], depth[i + 1])
        depth[i] = depth[i + 1] = row + 1
        if row == len(rows):
            rows.append({})
        rows[row][i] = "\\\\/" if c.islower() else "\\//"
    if not rows:
        rows.append({})
    lines = []
    for row in rows:
        chars = list(" ".join("|" * n))
        for i, picture in row.items():
            chars[2 * i:2 * i + 3] = picture
        lines.append("".join(chars).rstrip())
    return lines


def links(n, word):
    components = cycles(ends(n, word))
    component_of = {place: k for k, cycle in enumerate(components) for place in cycle}
    crossing_sum = {}
    places = list(range(n))
    for c in word:
        i = index_of(c)
        pair = tuple(sorted((component_of[places[i]], component_of[places[i + 1]])))
        crossing_sum[pair] = crossing_sum.get(pair, 0) + (1 if c.islower() else -1)
        places[i], places[i + 1] = places[i + 1], places[i]
    lines = []
    for k, cycle in enumerate(components):
        listed = " ".join(str(p + 1) for p in cycle)
        lines.append(f"component {k + 1}: places {listed}, writhe {crossing_sum.get((k, k), 0)}")
    for i, j in combinations(range(len(components)), 2):
        lines.append(f"linking {i + 1} {j + 1}: {crossing_sum.get((i, j), 0) // 2}")
    return lines


# ---------------------------------------------------------------- colourings

def count_solutions(matrix, modulus):
    """Number of x with matrix * x = 0 modulo modulus (square matrix)."""
    size = len(matrix)
    m = [[v % modulus for v in row] for row in matrix]
    count = 1
    for k in range(size):
        while True:
            entries = [(m[r][c], r, c) for r in range(k, size) for c in range(k, size) if m[r][c]]
            if not entries:
                return count * modulus ** (size - k)
            _, r, c = min(entries)
            m[k], m[r] = m[r], m[k]
            for row in m:
                row[k], row[c] = row[c], row[k]
            pivot = m[k][k]
            clean = True
            for r in range(k + 1, size):
                q = m[r][k] // pivot
                m[r] = [(a - q * b) % modulus for a, b in zip(m[r], m[k])]
                clean = clean and not m[r][k]
            for c in range(k + 1, size):
                q = m[k][c] // pivot
                for row in m:
                    row[c] = (row[c] - q * row[k]) % modulus
                clean = clean and not m[k][c]
            if clean:
                break
        count *= gcd(m[k][k], modulus)
    return count


def colourings(n, p, word):
    colours = [[int(i == j) for j in range(n)] for i in range(n)]
    for c in word:
        i = index_of(c)
        left, right = colours[i], colours[i + 1]
        if c.islower():
            changed = [(2 * t - u) % p for t, u in zip(left, right)]
            colours[i], colours[i + 1] = changed, left
        else:
            changed = [(2 * t - u) % p for t, u in zip(right, left)]
            colours[i], colours[i + 1] = right, changed
    matrix = [[colours[i][j] - int(i == j) for j in range(n)] for i in range(n)]
    return [f"{count_solutions(matrix, p)} colourings"]


# ---------------------------------------------------------------- normal form
#
# A simple braid is a tuple: for every bottom place the top place of the
# strand that arrives there.

def swapped(simple, i):
    result = list(simple)
    result[i], result[i + 1] = result[i + 1], result[i]
    return tuple(result)


def starting_set(simple):
    position = [0] * len(simple)
    for bottom, top in enumerate(simple):
        position[top] = bottom
    return [i for i in range(len(simple) - 1) if position[i] > position[i + 1]]


def remove_front(simple, i):
    return tuple(i + 1 if t == i else i if t == i + 1 else t for t in simple)


def make_weighted(s, t):
    """Move crossings from t to s until the pair is left weighted."""
    changed = False
    while True:
        for i in starting_set(t):
            if s[i] < s[i + 1]:
                s = swapped(s, i)
                t = remove_front(t, i)
                changed = True
                break
        else:
            return s, t, changed


def normal_form(n, word):
    """Return (power of the half turn, list of simple braids)."""
    identity = tuple(range(n))
    half_turn = identity[::-1]
    inverses_right = 0
    factors = []
    for c in reversed(word):
        i = index_of(c)
        factor = swapped(identity if c.islower() else half_turn, i)
        if inverses_right % 2:
            factor = tuple(n - 1 - t for t in reversed(factor))
        factors.append(factor)
        if c.isupper():
            inverses_right += 1
    factors.reverse()

    result = []
    for factor in factors:
        result.append(factor)
        for j in range(len(result) - 1, 0, -1):
            result[j - 1], result[j], changed = make_weighted(result[j - 1], result[j])
            if not changed:
                break
        result = [f for f in result if f != identity]
    stable = False
    while not stable:
        stable = True
        for j in range(len(result) - 1):
            result[j], result[j + 1], changed = make_weighted(result[j], result[j + 1])
            stable = stable and not changed
        result = [f for f in result if f != identity]
    leading = 0
    while leading < len(result) and result[leading] == half_turn:
        leading += 1
    return leading - inverses_right, result[leading:]


def first_word(simple):
    """The first word in ASCII order for a simple braid."""
    letters = []
    while True:
        start = starting_set(simple)
        if not start:
            return "".join(letters)
        letters.append(chr(ord("a") + start[0]))
        simple = remove_front(simple, start[0])


def normal(n, word):
    power, parts = normal_form(n, word)
    listed = " ".join(first_word(p) for p in parts) or "-"
    return [f"half turns {power}, parts {listed}"]


def same(n, first, second):
    if normal_form(n, first) == normal_form(n, second):
        return ["same"]
    if ends(n, first) != ends(n, second):
        return ["different ends"]
    if writhe(first) != writhe(second):
        return ["different writhe"]
    return ["different"]


# ---------------------------------------------------------------- polynomial
#
# Temperley-Lieb states are planar matchings of 2n points (top places first,
# then the current bottom places).  A Laurent polynomial in x = A^2 is packed
# into one integer: the coefficient of x^e sits in slot e + offset.  The slots
# are wide enough for every coefficient that 200 crossings can give (< 3^208).

SLOT = 336


def times_power(poly, exponent):
    return poly << (exponent * SLOT) if exponent >= 0 else poly >> (-exponent * SLOT)


def times_loop(poly):
    """Multiply by the value of a loop, -x - 1/x."""
    return -(times_power(poly, 1) + times_power(poly, -1))


def add_hook(state, n, i):
    """Return (new state, whether a loop was closed)."""
    a, b = n + i, n + i + 1
    if state[a] == b:
        return state, True
    partner = list(state)
    x, y = state[a], state[b]
    partner[x], partner[y] = y, x
    partner[a], partner[b] = b, a
    return tuple(partner), False


def closed_loops(state, n):
    seen = set()
    loops = 0
    for start in range(2 * n):
        if start in seen:
            continue
        loops += 1
        point = start
        while point not in seen:
            other = state[point]
            seen.update((point, other))
            point = other + n if other < n else other - n
    return loops


def unpack(value, offset):
    """Return {exponent of x: coefficient}."""
    terms = {}
    mask = (1 << SLOT) - 1
    exponent = -offset
    while value:
        digit = value & mask
        if digit >> (SLOT - 1):
            digit -= 1 << SLOT
        if digit:
            terms[exponent] = digit
        value = (value - digit) >> SLOT
        exponent += 1
    return terms


def bracket(n, word):
    """The sum over all choices as {exponent of A: coefficient}.

    A crossing gives A^s * (straight + A^(-2s) * hook), with s = 1 for a small
    letter and -1 for a capital; the factors A^s add up to A^writhe.
    """
    offset = 2 * len(word) + 2 * n
    identity = tuple(list(range(n, 2 * n)) + list(range(n)))
    states = {identity: 1 << (offset * SLOT)}
    hooks = {}
    for c in word:
        i = index_of(c)
        shift = -1 if c.islower() else 1
        following = {}
        for state, poly in states.items():
            following[state] = following.get(state, 0) + poly
            key = (state, i)
            if key not in hooks:
                hooks[key] = add_hook(state, n, i)
            target, loop = hooks[key]
            value = times_power(poly, shift)
            if loop:
                value = times_loop(value)
            following[target] = following.get(target, 0) + value
        states = following
    total = 0
    for state, poly in states.items():
        for _ in range(closed_loops(state, n) - 1):
            poly = times_loop(poly)
        total += poly
    w = writhe(word)
    return {2 * e + w: c for e, c in unpack(total, offset).items()}


def format_polynomial(terms):
    text = ""
    for exponent in sorted(terms, reverse=True):
        coefficient = terms[exponent]
        size = abs(coefficient)
        if exponent == 0:
            body = str(size)
        else:
            power = "A" if exponent == 1 else f"A^{exponent}"
            body = power if size == 1 else f"{size}{power}"
        if text:
            text += (" - " if coefficient < 0 else " + ") + body
        else:
            text = ("-" if coefficient < 0 else "") + body
    return text or "0"


def polynomial(n, word):
    w = writhe(word)
    sign = -1 if w % 2 else 1
    terms = {e - 3 * w: sign * c for e, c in bracket(n, word).items()}
    return [format_polynomial(terms)]


# ---------------------------------------------------------------- switching

def is_trivial(n, word):
    power, parts = normal_form(n, free_reduce(word))
    return power == 0 and not parts


def switch(n, k, word):
    if len(word) > MAX_SWITCH_LENGTH:
        raise BraidError(f"braid longer than {MAX_SWITCH_LENGTH} crossings")
    if ends(n, word) == list(range(n)):
        for count in range(k + 1):
            for chosen in combinations(range(len(word)), count):
                changed = list(word)
                for index in chosen:
                    changed[index] = changed[index].swapcase()
                if writhe(changed) == 0 and is_trivial(n, "".join(changed)):
                    if not chosen:
                        return ["already loose"]
                    return ["switch " + " ".join(str(i + 1) for i in chosen)]
    return [f"cannot be loosened with {k}"]


# ---------------------------------------------------------------- commands

# command -> ranges of its numeric fields
NUMBER_FIELDS = {
    "define": [],
    "info": [(2, 8)],
    "draw": [(2, 8)],
    "reduce": [(2, 8)],
    "links": [(2, 8)],
    "colours": [(2, 8), (2, 60)],
    "normal": [(2, 8)],
    "same": [(2, 8)],
    "poly": [(2, 8)],
    "switch": [(2, 8), (1, 2)],
}

SINGLE_BRAID_COMMANDS = {
    "info": info,
    "draw": draw,
    "reduce": lambda n, word: [free_reduce(word) or "-"],
    "links": links,
    "normal": normal,
    "poly": polynomial,
}


def read_numbers(line, start, ranges):
    """Read the numeric fields; return them and the position after them."""
    fields = list(re.compile(r"[^ ]+").finditer(line, start))[:len(ranges)]
    if len(fields) < len(ranges):
        raise BraidError("wrong number of fields")
    numbers = []
    for match, (low, high) in zip(fields, ranges):
        text = match.group()
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise BraidError(f"bad number {text}")
        numbers.append(int(text))
    return numbers, fields[-1].end() if fields else start


def check_strands(n, words):
    for word in words:
        for c in word:
            if index_of(c) + 2 > n:
                raise BraidError(f"crossing {c} needs {index_of(c) + 2} strands")


def run_line(line, definitions):
    stripped = line.strip(" ")
    command = stripped.split(" ", 1)[0]
    if command not in NUMBER_FIELDS:
        raise BraidError(f"unknown command {command}")
    start = len(line) - len(line.lstrip(" ")) + len(command)
    numbers, start = read_numbers(line, start, NUMBER_FIELDS[command])
    tokens = tokenize(line, start)
    parser = Parser(tokens, len(line.rstrip(" ")) + 1)

    name = None
    if command == "define":
        name = parser.name()
        parser.expect("=")
    trees = [parser.braid()]
    if command == "same":
        parser.expect(",")
        trees.append(parser.braid())
    parser.end()

    check_references(tokens, definitions, 2 if command == "define" else 0)
    for tree in trees:
        if length_of(tree, definitions) > MAX_LENGTH:
            raise BraidError(f"braid longer than {MAX_LENGTH} crossings")
    words = [expand(tree, definitions) for tree in trees]
    if command == "define":
        definitions[name] = words[0]
        return []

    n = numbers[0]
    check_strands(n, words)
    if command == "same":
        return same(n, *words)
    if command == "colours":
        return colourings(n, numbers[1], words[0])
    if command == "switch":
        return switch(n, numbers[1], words[0])
    return SINGLE_BRAID_COMMANDS[command](n, words[0])


def main():
    definitions = {}
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        stripped = line.strip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            for output in run_line(line, definitions):
                print(output)
        except BraidError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
