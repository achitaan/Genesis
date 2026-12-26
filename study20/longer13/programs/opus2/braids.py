"""Work with braids: describe, draw, reduce, compare and close them."""

import re
import sys
from collections import namedtuple
from itertools import combinations
from math import gcd

MAX_CROSSINGS = 200
MAX_SWITCH_CROSSINGS = 30
MAX_POWER = 20


class CommandError(Exception):
    """An error that is reported for the line at fault."""


# ---------------------------------------------------------------- letters
#
# A braid is held as the string of its letters ("word").

def place_of(letter):
    """The left place of a crossing, counted from 0."""
    return ord(letter.lower()) - ord("a")


def sign_of(letter):
    return 1 if letter.islower() else -1


def inverse(word):
    return word[::-1].swapcase()


def writhe(word):
    return sum(map(sign_of, word))


def free_reduce(word):
    left = []
    for letter in word:
        if left and left[-1] == letter.swapcase():
            left.pop()
        else:
            left.append(letter)
    return "".join(left)


# ---------------------------------------------------------------- parsing

Token = namedtuple("Token", "kind text column")

TOKEN_PATTERN = re.compile(
    r"(?P<letter>[a-gA-G])|(?P<one>1)|(?P<name>@[a-z]+)"
    r"|(?P<power>\^-?[0-9]+)|(?P<sign>[()\[\],=])")


def tokenize(line, start):
    """Cut line[start:] into tokens; the last one has the kind "end"."""
    end = len(line.rstrip(" "))
    tokens = []
    position = start
    while position < end:
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (position + 1, line[position]))
        kind = match.lastgroup
        text = match.group()
        tokens.append(Token(text if kind == "sign" else kind, text, position + 1))
        position = match.end()
    tokens.append(Token("end", "", end + 1))
    return tokens


class Parser:
    """Parses and writes out braids.

    Words are cut off just above MAX_CROSSINGS letters; as nothing in the
    syntax makes a braid shorter, such a word stays recognisable as too long.
    Errors in the meaning only count once the whole syntax is right, so the
    first one is remembered until finish().
    """

    ITEM_STARTS = {"letter", "one", "name", "(", "["}

    def __init__(self, tokens, definitions):
        self.tokens = tokens
        self.definitions = definitions
        self.index = 0
        self.problem = None

    def peek(self):
        return self.tokens[self.index].kind

    def take(self, *kinds):
        token = self.tokens[self.index]
        if token.kind not in kinds:
            what = "end of line" if token.kind == "end" else token.text
            raise CommandError("column %d: unexpected %s" % (token.column, what))
        self.index += 1
        return token

    def note(self, token, message):
        if self.problem is None:
            self.problem = "column %d: %s" % (token.column, message)

    def finish(self, words):
        self.take("end")
        if self.problem:
            raise CommandError(self.problem)
        if any(len(word) > MAX_CROSSINGS for word in words):
            raise CommandError("braid longer than %d crossings" % MAX_CROSSINGS)

    def braid(self):
        word = self.item()
        while self.peek() in self.ITEM_STARTS:
            word = self.cut(word + self.item())
        return word

    def item(self):
        word = self.base()
        if self.peek() == "power":
            token = self.take("power")
            power = int(token.text[1:])
            if not 1 <= abs(power) <= MAX_POWER:
                self.note(token, "%s is out of range" % token.text)
                power = 1
            word = self.cut((word if power > 0 else inverse(word)) * abs(power))
        return word

    def base(self):
        token = self.take(*self.ITEM_STARTS)
        if token.kind == "letter":
            return token.text
        if token.kind == "one":
            return ""
        if token.kind == "name":
            if token.text not in self.definitions:
                self.note(token, "unknown braid %s" % token.text)
            return self.definitions.get(token.text, "")
        first = self.braid()
        if token.kind == "(":
            self.take(")")
            return first
        self.take(",")
        second = self.braid()
        self.take("]")
        return self.cut(first + second + inverse(first) + inverse(second))

    @staticmethod
    def cut(word):
        return word[:MAX_CROSSINGS + 1]


# ---------------------------------------------------------------- strands

def arrangement(strands, word):
    """For every place at the bottom, the strand that arrives there."""
    order = list(range(strands))
    for letter in word:
        i = place_of(letter)
        order[i], order[i + 1] = order[i + 1], order[i]
    return order


def ends_of(strands, word):
    """For every strand, the place where it arrives."""
    ends = [0] * strands
    for place, strand in enumerate(arrangement(strands, word)):
        ends[strand] = place
    return ends


def cycles_of(ends):
    """The cycles, each from its lowest place on, in the order of these."""
    seen = set()
    cycles = []
    for start in range(len(ends)):
        cycle = []
        place = start
        while place not in seen:
            seen.add(place)
            cycle.append(place)
            place = ends[place]
        if cycle:
            cycles.append(cycle)
    return cycles


def crossing_sums(strands, word, group_of):
    """Small letters minus capitals for every pair (I <= J) of groups."""
    sums = {}
    order = list(range(strands))
    for letter in word:
        i = place_of(letter)
        pair = tuple(sorted((group_of[order[i]], group_of[order[i + 1]])))
        sums[pair] = sums.get(pair, 0) + sign_of(letter)
        order[i], order[i + 1] = order[i + 1], order[i]
    return sums


# ---------------------------------------------------------------- colours

def count_kernel(matrix, modulus):
    """The number of solutions x of matrix * x = 0 modulo the modulus."""
    rows = [[value % modulus for value in row] for row in matrix]
    columns = len(matrix[0])
    count = 1
    done = 0
    while done < columns:
        # Make the matrix diagonal, always with the smallest entry as pivot.
        entries = [(rows[r][c], r, c) for r in range(done, len(rows))
                   for c in range(done, columns) if rows[r][c]]
        if not entries:
            return count * modulus ** (columns - done)
        pivot, r, c = min(entries)
        rows[done], rows[r] = rows[r], rows[done]
        for row in rows:
            row[done], row[c] = row[c], row[done]
        for r in range(done + 1, len(rows)):
            factor = rows[r][done] // pivot
            rows[r] = [(x - factor * y) % modulus
                       for x, y in zip(rows[r], rows[done])]
        for c in range(done + 1, columns):
            factor = rows[done][c] // pivot
            for row in rows:
                row[c] = (row[c] - factor * row[done]) % modulus
        column_clear = not any(rows[r][done] for r in range(done + 1, len(rows)))
        row_clear = not any(rows[done][done + 1:])
        if column_clear and row_clear:
            count *= gcd(pivot, modulus)
            done += 1
    return count


def count_colourings(strands, modulus, word):
    # Every colour is a linear combination of the colours at the top.
    colours = [[int(i == j) for j in range(strands)] for i in range(strands)]
    for letter in word:
        i = place_of(letter)
        left, right = colours[i], colours[i + 1]
        over, under = (left, right) if letter.islower() else (right, left)
        changed = [(2 * t - u) % modulus for t, u in zip(over, under)]
        if letter.islower():
            colours[i], colours[i + 1] = changed, over
        else:
            colours[i], colours[i + 1] = over, changed
    for i in range(strands):
        colours[i][i] -= 1
    return count_kernel(colours, modulus)


# ---------------------------------------------------------------- normal form
#
# A simple braid is held as its arrangement (see above) in a list: it can
# begin with the crossing i if strand i + 1 arrives left of strand i, and end
# with it if the strands that arrive at i and i + 1 are in the wrong order.

def shift_letters(first, second):
    """Move letters from the top of second to the bottom of first, as long
    as both stay simple; tells if there were any."""
    size = len(first)
    where = [0] * size
    for place, strand in enumerate(second):
        where[strand] = place
    moved = False
    i = 0
    while i < size - 1:
        if where[i] > where[i + 1] and first[i] < first[i + 1]:
            first[i], first[i + 1] = first[i + 1], first[i]
            where[i], where[i + 1] = where[i + 1], where[i]
            moved = True
            i = max(i - 1, 0)
        else:
            i += 1
    if moved:
        for strand, place in enumerate(where):
            second[place] = strand
    return moved


def turned_over(simple):
    """The simple braid with every crossing i mirrored to the other side."""
    last = len(simple) - 1
    return [last - strand for strand in reversed(simple)]


def normal_form(strands, word):
    """The number of half turns and the list of the simple parts."""
    trivial = list(range(strands))
    half_turn = trivial[::-1]
    turns = 0
    parts = []
    mirrored = False  # the parts are kept mirrored while this is true
    for letter in word:
        i = place_of(letter)
        if letter.islower():
            part = list(trivial)
        else:
            # x^-1 is an inverse half turn and then the half turn without
            # its last x; the inverse half turn passes all earlier parts.
            turns -= 1
            mirrored = not mirrored
            part = list(half_turn)
        part[i], part[i + 1] = part[i + 1], part[i]
        parts.append(turned_over(part) if mirrored else part)
        for k in range(len(parts) - 2, -1, -1):
            if not shift_letters(parts[k], parts[k + 1]):
                break
        while parts and parts[-1] == trivial:
            parts.pop()
        while parts and parts[0] == half_turn:
            # Nothing stands before it but half turns.
            parts.pop(0)
            turns += 1
    if mirrored:
        parts = [turned_over(part) for part in parts]
    return turns, parts


def simple_word(simple):
    """The first word, in ASCII order, for a simple braid."""
    where = [0] * len(simple)
    for place, strand in enumerate(simple):
        where[strand] = place
    letters = []
    i = 0
    while i < len(where) - 1:
        if where[i] > where[i + 1]:
            where[i], where[i + 1] = where[i + 1], where[i]
            letters.append(chr(ord("a") + i))
            i = 0
        else:
            i += 1
    return "".join(letters)


def is_trivial(strands, word):
    return normal_form(strands, word) == (0, [])


# ---------------------------------------------------------------- polynomial

def hook(pairing, a, b):
    """Put a hook under the points a and b; gives the new pairing and
    whether a loop was closed."""
    if pairing[a] == b:
        return pairing, True
    joined = list(pairing)
    p, q = pairing[a], pairing[b]
    joined[p], joined[q] = q, p
    joined[a], joined[b] = b, a
    return tuple(joined), False


def closed_loops(strands, pairing):
    """The number of loops if every bottom point is joined to its top one."""
    seen = set()
    loops = 0
    for start in range(2 * strands):
        if start in seen:
            continue
        loops += 1
        point = start
        while point not in seen:
            seen.add(point)
            other = pairing[point]
            seen.add(other)
            point = (other + strands) % (2 * strands)
    return loops


def closure_polynomial(strands, word):
    """The polynomial of the closed braid as {exponent: coefficient}.

    For every way in which the points at the top (0 to N - 1) and at the
    bottom (N to 2N - 1) can be joined, the sum of the products is kept. Such
    a sum is a polynomial in q = A^2 times a common power of A. It is packed
    into one integer, with q = 2^bits, which makes the additions fast.
    """
    # Every crossing makes the sum of all coefficients, taken without their
    # signs, at most three times as large, and every closing loop twice.
    bits = 2 * len(word) + strands + 2
    straight = tuple(range(strands, 2 * strands)) + tuple(range(strands))
    sums = {straight: 1}
    offset = 0
    hooks = {}
    for letter in word:
        i = strands + place_of(letter)
        small = letter.islower()
        # small:   A = A^-3 q^2, A^-1 = A^-3 q, with a loop -A^-3 (q^2 + 1)
        # capital: A^-1,         A = A^-1 q,    with a loop -A^-1 (q^2 + 1)
        offset -= 3 if small else 1
        straight_shift = 2 * bits if small else 0
        following = {}
        for pairing, value in sums.items():
            key = pairing, i
            if key not in hooks:
                hooks[key] = hook(pairing, i, i + 1)
            joined, loop = hooks[key]
            following[pairing] = (following.get(pairing, 0)
                                  + (value << straight_shift))
            if loop:
                following[joined] -= (value << 2 * bits) + value
            else:
                following[joined] = following.get(joined, 0) + (value << bits)
        sums = following

    # A loop factor is -A^-2 (q^2 + 1); make all have N - 1 factors A^-2.
    total = 0
    for pairing, value in sums.items():
        loops = closed_loops(strands, pairing) - 1
        for _ in range(loops):
            value = -((value << 2 * bits) + value)
        total += value << bits * (strands - 1 - loops)
    offset -= 2 * (strands - 1)

    turns = writhe(word)
    offset -= 3 * turns
    if turns % 2:
        total = -total
    return {offset + 2 * power: coefficient
            for power, coefficient in unpack(total, bits)}


def unpack(total, bits):
    """The (power, coefficient) pairs, without zeros, of a packed value."""
    size = total.bit_length() // bits + 2
    half = 1 << (bits - 1)
    bias = 0
    for _ in range(size):
        bias = (bias << bits) + half
    total += bias
    mask = (1 << bits) - 1
    for power in range(size):
        coefficient = ((total >> power * bits) & mask) - half
        if coefficient:
            yield power, coefficient


def format_polynomial(terms):
    text = ""
    for exponent in sorted(terms, reverse=True):
        coefficient = terms[exponent]
        size = abs(coefficient)
        if exponent == 0:
            term = str(size)
        else:
            term = "" if size == 1 else str(size)
            term += "A" if exponent == 1 else "A^%d" % exponent
        if text:
            text += " - " if coefficient < 0 else " + "
        elif coefficient < 0:
            text = "-"
        text += term
    return text or "0"


# ---------------------------------------------------------------- commands

def do_info(strands, word):
    ends = ends_of(strands, word)
    order = 1
    for cycle in cycles_of(ends):
        order = order * len(cycle) // gcd(order, len(cycle))
    return ["%d crossings, writhe %d, ends %s, order %d" % (
        len(word), writhe(word), " ".join(str(e + 1) for e in ends), order)]


def do_draw(strands, word):
    rows = []
    used = [0] * strands  # for every place, the number of rows used up
    for letter in word:
        i = place_of(letter)
        row = max(used[i], used[i + 1])
        used[i] = used[i + 1] = row + 1
        if row == len(rows):
            rows.append({})
        rows[row][i] = "\\\\/" if letter.islower() else "\\//"
    lines = []
    for row in rows or [{}]:
        cells = []
        place = 0
        while place < strands:
            cells.append(row.get(place, "|"))
            place += 2 if place in row else 1
        lines.append(" ".join(cells))
    return lines


def do_reduce(strands, word):
    return [free_reduce(word) or "-"]


def do_links(strands, word):
    components = cycles_of(ends_of(strands, word))
    component_of = {place: number for number, places in enumerate(components)
                    for place in places}
    sums = crossing_sums(strands, word, component_of)
    lines = ["component %d: places %s, writhe %d" % (
        number + 1, " ".join(str(p + 1) for p in places),
        sums.get((number, number), 0))
        for number, places in enumerate(components)]
    for pair in combinations(range(len(components)), 2):
        lines.append("linking %d %d: %d" % (
            pair[0] + 1, pair[1] + 1, sums.get(pair, 0) // 2))
    return lines


def do_colours(strands, modulus, word):
    return ["%d colourings" % count_colourings(strands, modulus, word)]


def do_normal(strands, word):
    turns, parts = normal_form(strands, word)
    return ["half turns %d, parts %s" % (
        turns, " ".join(map(simple_word, parts)) or "-")]


def do_same(strands, first, second):
    if ends_of(strands, first) != ends_of(strands, second):
        return ["different ends"]
    if writhe(first) != writhe(second):
        return ["different writhe"]
    if normal_form(strands, first) != normal_form(strands, second):
        return ["different"]
    return ["same"]


def do_poly(strands, word):
    return [format_polynomial(closure_polynomial(strands, word))]


def do_switch(strands, limit, word):
    if len(word) > MAX_SWITCH_CROSSINGS:
        raise CommandError("braid longer than %d crossings" % MAX_SWITCH_CROSSINGS)
    failure = ["cannot be loosened with %d" % limit]
    straight = list(range(strands))
    if arrangement(strands, word) != straight:
        return failure  # switching does not change the ends
    for count in range(limit + 1):
        for chosen in combinations(range(len(word)), count):
            letters = list(word)
            for index in chosen:
                letters[index] = letters[index].swapcase()
            # The quick test first: any two strands must be unlinked.
            if (not any(crossing_sums(strands, letters, straight).values())
                    and is_trivial(strands, letters)):
                if not chosen:
                    return ["already loose"]
                return ["switch " + " ".join(str(i + 1) for i in chosen)]
    return failure


Command = namedtuple("Command", "ranges braids run")

STRANDS = (2, 8)

COMMANDS = {
    "info": Command([STRANDS], 1, do_info),
    "draw": Command([STRANDS], 1, do_draw),
    "reduce": Command([STRANDS], 1, do_reduce),
    "links": Command([STRANDS], 1, do_links),
    "colours": Command([STRANDS, (2, 60)], 1, do_colours),
    "normal": Command([STRANDS], 1, do_normal),
    "same": Command([STRANDS], 2, do_same),
    "poly": Command([STRANDS], 1, do_poly),
    "switch": Command([STRANDS, (1, 2)], 1, do_switch),
}


def define(line, start, definitions):
    parser = Parser(tokenize(line, start), definitions)
    name = parser.take("name").text
    parser.take("=")
    word = parser.braid()
    parser.finish([word])
    definitions[name] = word


def read_numbers(fields, ranges):
    """The numbers at the start of the fields, which are regex matches."""
    if len(fields) < len(ranges):
        raise CommandError("wrong number of fields")
    numbers = []
    for field, (low, high) in zip(fields, ranges):
        text = field.group()
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise CommandError("bad number %s" % text)
        numbers.append(int(text))
    return numbers


def check_strands(strands, words):
    for letter in "".join(words):
        needed = place_of(letter) + 2
        if needed > strands:
            raise CommandError("crossing %s needs %d strands" % (letter, needed))


def execute(line, definitions):
    """Run the command in the line and return the lines to print."""
    word, *fields = re.finditer("[^ ]+", line)
    if word.group() == "define":
        define(line, word.end(), definitions)
        return []
    command = COMMANDS.get(word.group())
    if command is None:
        raise CommandError("unknown command %s" % word.group())
    numbers = read_numbers(fields, command.ranges)
    start = fields[len(numbers) - 1].end()
    parser = Parser(tokenize(line, start), definitions)
    words = [parser.braid()]
    while len(words) < command.braids:
        parser.take(",")
        words.append(parser.braid())
    parser.finish(words)
    check_strands(numbers[0], words)
    return command.run(*numbers, *words)


def main():
    sys.setrecursionlimit(10000)
    definitions = {}
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, definitions)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
