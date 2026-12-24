"""Work with braids: draw, reduce, compare, normalise and close them.

Inside the program a crossing is a non-zero integer: +i stands for the small
letter of the places i and i + 1 (a = 1), -i for the capital.  A braid is a
tuple of crossings from the top to the bottom.  Permutations and places are
counted from 0, only the output counts them from 1.
"""

import re
import sys
from itertools import combinations
from math import gcd

MAX_CROSSINGS = 200
MAX_SWITCH_CROSSINGS = 30
MAX_POWER = 20


class CommandError(Exception):
    """An error in the input; its text is the message to print."""


# ---------------------------------------------------------------- letters

def letter_of(crossing):
    base = "a" if crossing > 0 else "A"
    return chr(ord(base) + abs(crossing) - 1)


def crossing_of(letter):
    if letter.islower():
        return ord(letter) - ord("a") + 1
    return -(ord(letter) - ord("A") + 1)


def letters_of(braid):
    return "".join(map(letter_of, braid)) or "-"


def inverse(braid):
    return tuple(-crossing for crossing in reversed(braid))


def writhe(braid):
    return sum(1 if crossing > 0 else -1 for crossing in braid)


# ----------------------------------------------------------------- tokens

TOKEN = re.compile(r"[a-gA-G]|1|@[a-z]+|\^-?[0-9]+|[()\[\],=]")


class Token:
    def __init__(self, text, column):
        self.text = text
        self.column = column

    @property
    def kind(self):
        """'letter', '@', '^', or the token itself for all others."""
        if self.text[0] in "@^":
            return self.text[0]
        return "letter" if self.text.isalpha() else self.text


def tokenize(line, start):
    """Cut line[start:] into tokens; the line has no spaces at its end."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN.match(line, position)
        if not match:
            raise CommandError("column %d: unexpected character %s"
                               % (position + 1, line[position]))
        tokens.append(Token(match.group(), position + 1))
        position = match.end()
    return tokens


# ------------------------------------------------------------ expressions
# Every node knows its length before it is written out, so that braids that
# are far too long are never built.

class Fixed:
    """Crossings that are already known."""

    def __init__(self, braid):
        self.braid = braid
        self.length = len(braid)

    def expand(self):
        return self.braid


class Sequence:
    def __init__(self, items):
        self.items = items
        self.length = sum(item.length for item in items)

    def expand(self):
        return tuple(crossing for item in self.items
                     for crossing in item.expand())


class Power:
    def __init__(self, item, exponent):
        self.item = item
        self.exponent = exponent
        self.length = item.length * abs(exponent)

    def expand(self):
        braid = self.item.expand()
        if self.exponent < 0:
            braid = inverse(braid)
        return braid * abs(self.exponent)


class Commutator:
    def __init__(self, first, second):
        self.first = first
        self.second = second
        self.length = 2 * (first.length + second.length)

    def expand(self):
        x, y = self.first.expand(), self.second.expand()
        return x + y + inverse(x) + inverse(y)


class Parser:
    """Parses the tokens of one line.

    Unknown names and bad exponents do not stop the parser, as errors of the
    syntax come first; the leftmost one is kept in self.problem.
    """

    ITEM_STARTS = ("letter", "1", "@", "(", "[")

    def __init__(self, line, start, names):
        self.tokens = tokenize(line, start)
        self.end_column = len(line) + 1
        self.names = names
        self.position = 0
        self.problem = None

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position].kind
        return None

    def fail(self):
        if self.position < len(self.tokens):
            token = self.tokens[self.position]
            raise CommandError("column %d: unexpected %s"
                               % (token.column, token.text))
        raise CommandError("column %d: unexpected end of line"
                           % self.end_column)

    def take(self, *kinds):
        if self.peek() not in kinds:
            self.fail()
        token = self.tokens[self.position]
        self.position += 1
        return token

    def note_problem(self, token, message):
        if self.problem is None:
            self.problem = "column %d: %s" % (token.column, message)

    def braid(self):
        items = [self.item()]
        while self.peek() in self.ITEM_STARTS:
            items.append(self.item())
        return Sequence(items)

    def item(self):
        node = self.simple_item()
        if self.peek() == "^":
            node = Power(node, self.exponent(self.take("^")))
        return node

    def simple_item(self):
        token = self.take(*self.ITEM_STARTS)
        if token.kind == "letter":
            return Fixed((crossing_of(token.text),))
        if token.kind == "1":
            return Fixed(())
        if token.kind == "@":
            if token.text not in self.names:
                self.note_problem(token, "unknown braid " + token.text)
            return Fixed(self.names.get(token.text, ()))
        first = self.braid()
        if token.kind == "(":
            self.take(")")
            return first
        self.take(",")
        second = self.braid()
        self.take("]")
        return Commutator(first, second)

    def exponent(self, token):
        value = int(token.text[1:])
        if not 1 <= abs(value) <= MAX_POWER:
            self.note_problem(token, token.text + " is out of range")
        return value

    def finish(self, *nodes):
        """Check the end of the line and write out the braids."""
        if self.peek() is not None:
            self.fail()
        if self.problem:
            raise CommandError(self.problem)
        if any(node.length > MAX_CROSSINGS for node in nodes):
            raise CommandError("braid longer than %d crossings"
                               % MAX_CROSSINGS)
        return [node.expand() for node in nodes]


# ---------------------------------------------------- strands and components

def arrivals(n, braid):
    """For every top place the bottom place where its strand arrives."""
    strands = list(range(n))
    for crossing in braid:
        i = abs(crossing) - 1
        strands[i], strands[i + 1] = strands[i + 1], strands[i]
    ends = [0] * n
    for place, strand in enumerate(strands):
        ends[strand] = place
    return tuple(ends)


def cycles(ends):
    """The cycles of a permutation, each beginning with its lowest place."""
    seen = set()
    result = []
    for start in range(len(ends)):
        cycle = []
        place = start
        while place not in seen:
            seen.add(place)
            cycle.append(place)
            place = ends[place]
        if cycle:
            result.append(cycle)
    return result


def permutation_order(ends):
    order = 1
    for cycle in cycles(ends):
        order = order * len(cycle) // gcd(order, len(cycle))
    return order


def crossing_sums(n, braid, components):
    """Small letters minus capitals, for each pair of components (I <= J)."""
    component_of = {place: number
                    for number, places in enumerate(components)
                    for place in places}
    row = [component_of[place] for place in range(n)]
    sums = {(i, j): 0 for i in range(len(components))
            for j in range(i, len(components))}
    for crossing in braid:
        i = abs(crossing) - 1
        pair = (min(row[i], row[i + 1]), max(row[i], row[i + 1]))
        sums[pair] += 1 if crossing > 0 else -1
        row[i], row[i + 1] = row[i + 1], row[i]
    return sums


def count_kernel(matrix, modulus):
    """The number of vectors that a square matrix sends to 0 (mod modulus)."""
    rows = [[value % modulus for value in row] for row in matrix]
    count = 1
    while rows:
        pivots = [(value, r, c) for r, row in enumerate(rows)
                  for c, value in enumerate(row) if value]
        if not pivots:
            return count * modulus ** len(rows)
        pivot, r, c = min(pivots)
        for other, row in enumerate(rows):
            if other != r:
                factor = row[c] // pivot
                rows[other] = [(value - factor * above) % modulus
                               for value, above in zip(row, rows[r])]
        for column in range(len(rows)):
            if column != c:
                factor = rows[r][column] // pivot
                for row in rows:
                    row[column] = (row[column] - factor * row[c]) % modulus
        alone = (all(not row[c] for i, row in enumerate(rows) if i != r)
                 and all(not v for j, v in enumerate(rows[r]) if j != c))
        if alone:
            count *= gcd(pivot, modulus)
            rows = [row[:c] + row[c + 1:]
                    for i, row in enumerate(rows) if i != r]
    return count


def count_colourings(n, modulus, braid):
    # Every place holds its colour as a linear form in the top colours.
    colours = [[int(i == j) for j in range(n)] for i in range(n)]
    for crossing in braid:
        i = abs(crossing) - 1
        left, right = colours[i], colours[i + 1]
        over, under = (left, right) if crossing > 0 else (right, left)
        changed = [(2 * t - u) % modulus for t, u in zip(over, under)]
        colours[i:i + 2] = ([changed, over] if crossing > 0
                            else [over, changed])
    for i in range(n):
        colours[i][i] -= 1
    return count_kernel(colours, modulus)


# ------------------------------------------------------------- normal form
# A simple braid is kept as its permutation: entry i is the place where the
# strand from the top place i arrives.  It begins with the crossing i if the
# strands i and i + 1 cross, that is, if entry i is greater than entry i + 1.

def swap_places(simple, i):
    """The simple braid without / with the crossing i at its top."""
    return simple[:i] + (simple[i + 1], simple[i]) + simple[i + 2:]


def swap_values(simple, i):
    """The simple braid without / with the crossing i at its bottom."""
    exchange = {i: i + 1, i + 1: i}
    return tuple(exchange.get(value, value) for value in simple)


def greedy_pair(upper, lower):
    """Move as many crossings as possible from the top of lower to upper."""
    moved = True
    while moved:
        moved = False
        for i in range(len(upper) - 1):
            if (lower[i] > lower[i + 1]
                    and upper.index(i) < upper.index(i + 1)):
                upper = swap_values(upper, i)
                lower = swap_places(lower, i)
                moved = True
    return upper, lower


def normal_form(n, braid):
    """Return (number of half turns, tuple of simple braids)."""
    identity = tuple(range(n))
    half_turn = identity[::-1]

    # Replace every inverse crossing by an inverse half turn and a simple
    # braid.  Moving inverse half turns to the top mirrors all that they pass.
    simples = []
    capitals_below = 0
    for crossing in reversed(braid):
        i = abs(crossing) - 1
        mirrored = capitals_below % 2 == 1
        if crossing > 0:
            simple = swap_places(identity, i)
        else:
            simple = swap_values(half_turn, i)
            capitals_below += 1
        if mirrored:
            simple = tuple(n - 1 - value for value in reversed(simple))
        simples.append(simple)
    simples.reverse()

    half_turns = -capitals_below
    parts = []
    for simple in simples:
        parts.append(simple)
        for k in range(len(parts) - 1, 0, -1):
            pair = greedy_pair(parts[k - 1], parts[k])
            if pair == (parts[k - 1], parts[k]):
                break
            parts[k - 1:k + 1] = pair
        while parts and parts[-1] == identity:
            parts.pop()
        while parts and parts[0] == half_turn:
            parts.pop(0)
            half_turns += 1
    return half_turns, tuple(parts)


def first_word(simple):
    """The first one in ASCII order of the ways to write a simple braid."""
    word = []
    while True:
        for i in range(len(simple) - 1):
            if simple[i] > simple[i + 1]:
                word.append(i + 1)
                simple = swap_places(simple, i)
                break
        else:
            return letters_of(word)


def is_trivial(n, braid):
    return (writhe(braid) == 0
            and arrivals(n, braid) == tuple(range(n))
            and normal_form(n, braid) == (0, ()))


def find_switch(n, braid, most):
    """The first smallest set of crossings to change, or None."""
    for size in range(most + 1):
        for chosen in combinations(range(len(braid)), size):
            changed = list(braid)
            for index in chosen:
                changed[index] = -changed[index]
            if is_trivial(n, changed):
                return chosen
    return None


# -------------------------------------------------------------- polynomial
# While the crossings are replaced from the top to the bottom, the lines form
# a diagram: a pairing of the n top points (0 to n-1) and the n bottom points
# (n to 2n-1).  For every diagram the sum of its products is kept.
#
# Let t = A^4.  Taking out A^-3 for every small letter and A^-1 for every
# capital, a crossing changes the sum c of a diagram to
#     straight:                     t c  (small)    c  (capital)
#     hook that closes no loop:     A^2 c, for another diagram
#     hook that closes a loop:      -(t + 1) c, for the same diagram
# so a diagram whose lowest points are already hooked gets -c or -t c in all.
# The exponents of one diagram are all equal modulo 4; its sum is A^(2q) times
# a polynomial in t, q being 0 or 1.  The polynomial is packed into one
# integer, with a fixed number of bits for every coefficient.

class Diagrams:
    """The diagrams for n strands, numbered as they are found."""

    def __init__(self, n):
        self.n = n
        self.pairings = []
        self.parities = []
        self.numbers = {}
        self.hooks = {}
        self.identity = self.number(
            tuple(range(n, 2 * n)) + tuple(range(n)), 0)

    def number(self, pairing, parity):
        if pairing not in self.numbers:
            self.numbers[pairing] = len(self.pairings)
            self.pairings.append(pairing)
            self.parities.append(parity)
        return self.numbers[pairing]

    def hook(self, number, i):
        """The diagram after a hook at the places i and i + 1."""
        key = (number, i)
        if key not in self.hooks:
            pairing = list(self.pairings[number])
            left, right = self.n + i, self.n + i + 1
            above_left, above_right = pairing[left], pairing[right]
            if above_left == right:
                self.hooks[key] = number
            else:
                pairing[above_left] = above_right
                pairing[above_right] = above_left
                pairing[left], pairing[right] = right, left
                self.hooks[key] = self.number(
                    tuple(pairing), 1 - self.parities[number])
        return self.hooks[key]

    def closed_loops(self, number):
        pairing = self.pairings[number]
        seen = set()
        loops = 0
        for start in range(2 * self.n):
            if start in seen:
                continue
            loops += 1
            point = start
            while point not in seen:
                partner = pairing[point]
                seen.update((point, partner))
                point = (partner + self.n) % (2 * self.n)
        return loops


def unpack(packed, bits):
    """The signed coefficients of a packed polynomial, lowest first."""
    coefficients = []
    half, full = 1 << (bits - 1), 1 << bits
    while packed:
        value = packed & (full - 1)
        if value >= half:
            value -= full
        coefficients.append(value)
        packed = (packed - value) >> bits
    return coefficients


def bracket_sums(n, braid, bits):
    """The packed sum for every diagram, without the factors taken out."""
    diagrams = Diagrams(n)
    sums = {diagrams.identity: 1}
    for crossing in braid:
        i = abs(crossing) - 1
        straight_shift = bits if crossing > 0 else 0
        loop_shift = bits - straight_shift
        new_sums = {}
        for number, packed in sums.items():
            hooked = diagrams.hook(number, i)
            if hooked == number:
                term = -(packed << loop_shift)
            else:
                term = packed << straight_shift
                carried = packed << (bits * diagrams.parities[number])
                new_sums[hooked] = new_sums.get(hooked, 0) + carried
            new_sums[number] = new_sums.get(number, 0) + term
        sums = new_sums
    return diagrams, sums


def link_polynomial(n, braid):
    """The polynomial of the closed braid as {exponent: coefficient}."""
    bits = len(braid) + 2 * n + 4
    diagrams, sums = bracket_sums(n, braid, bits)
    by_loops = {}
    for number, packed in sums.items():
        key = (diagrams.closed_loops(number), diagrams.parities[number])
        by_loops[key] = by_loops.get(key, 0) + packed

    small = sum(crossing > 0 for crossing in braid)
    total_writhe = writhe(braid)
    offset = -3 * small - (len(braid) - small) - 3 * total_writhe
    result = {}
    for (loops, parity), packed in by_loops.items():
        terms = {offset + 2 * parity + 4 * k: value
                 for k, value in enumerate(unpack(packed, bits))}
        for _ in range(loops - 1):
            terms = times_loop(terms)
        for exponent, value in terms.items():
            result[exponent] = result.get(exponent, 0) + value
    sign = -1 if total_writhe % 2 else 1
    return {exponent: sign * value
            for exponent, value in result.items() if value}


def times_loop(terms):
    """Multiply by (- A^2 - A^-2)."""
    result = {}
    for exponent, value in terms.items():
        for changed in (exponent + 2, exponent - 2):
            result[changed] = result.get(changed, 0) - value
    return result


def format_polynomial(terms):
    text = ""
    for exponent in sorted(terms, reverse=True):
        value = terms[exponent]
        if text:
            text += " - " if value < 0 else " + "
        elif value < 0:
            text = "-"
        size = str(abs(value))
        if exponent == 0:
            text += size
        else:
            power = "A" if exponent == 1 else "A^%d" % exponent
            text += (size if size != "1" else "") + power
    return text or "0"


# ---------------------------------------------------------------- commands
# Every command gets its numbers and its braids and returns lines to print.

def command_info(n, braid):
    ends = arrivals(n, braid)
    return ["%d crossings, writhe %d, ends %s, order %d"
            % (len(braid), writhe(braid),
               " ".join(str(end + 1) for end in ends),
               permutation_order(ends))]


def command_draw(n, braid):
    rows = [{}]
    next_row = [0] * n
    for crossing in braid:
        i = abs(crossing) - 1
        row = max(next_row[i], next_row[i + 1])
        next_row[i] = next_row[i + 1] = row + 1
        if row == len(rows):
            rows.append({})
        rows[row][i] = "\\\\/" if crossing > 0 else "\\//"
    lines = []
    for crossings in rows:
        pieces = []
        place = 0
        while place < n:
            pieces.append(crossings.get(place, "|"))
            place += 2 if place in crossings else 1
        lines.append(" ".join(pieces))
    return lines


def command_reduce(_n, braid):
    left = []
    for crossing in braid:
        if left and left[-1] == -crossing:
            left.pop()
        else:
            left.append(crossing)
    return [letters_of(left)]


def command_links(n, braid):
    components = cycles(arrivals(n, braid))
    sums = crossing_sums(n, braid, components)
    lines = ["component %d: places %s, writhe %d"
             % (number + 1, " ".join(str(place + 1) for place in places),
                sums[number, number])
             for number, places in enumerate(components)]
    lines += ["linking %d %d: %d" % (i + 1, j + 1, sums[i, j] // 2)
              for i, j in combinations(range(len(components)), 2)]
    return lines


def command_colours(n, modulus, braid):
    return ["%d colourings" % count_colourings(n, modulus, braid)]


def command_normal(n, braid):
    half_turns, parts = normal_form(n, braid)
    return ["half turns %d, parts %s"
            % (half_turns, " ".join(map(first_word, parts)) or "-")]


def command_same(n, first, second):
    if arrivals(n, first) != arrivals(n, second):
        return ["different ends"]
    if writhe(first) != writhe(second):
        return ["different writhe"]
    if normal_form(n, first) != normal_form(n, second):
        return ["different"]
    return ["same"]


def command_poly(n, braid):
    return [format_polynomial(link_polynomial(n, braid))]


def command_switch(n, most, braid):
    if len(braid) > MAX_SWITCH_CROSSINGS:
        raise CommandError("braid longer than %d crossings"
                           % MAX_SWITCH_CROSSINGS)
    chosen = find_switch(n, braid, most)
    if chosen is None:
        return ["cannot be loosened with %d" % most]
    if not chosen:
        return ["already loose"]
    return ["switch " + " ".join(str(index + 1) for index in chosen)]


STRANDS = (2, 8)

# word: (function, ranges of the numbers, number of braids)
COMMANDS = {
    "info": (command_info, [STRANDS], 1),
    "draw": (command_draw, [STRANDS], 1),
    "reduce": (command_reduce, [STRANDS], 1),
    "links": (command_links, [STRANDS], 1),
    "colours": (command_colours, [STRANDS, (2, 60)], 1),
    "normal": (command_normal, [STRANDS], 1),
    "same": (command_same, [STRANDS], 2),
    "poly": (command_poly, [STRANDS], 1),
    "switch": (command_switch, [STRANDS, (1, 2)], 1),
}


def read_numbers(fields, ranges):
    """Read the leading number fields, given as matches."""
    if len(fields) < len(ranges):
        raise CommandError("wrong number of fields")
    numbers = []
    for field, (low, high) in zip(fields, ranges):
        text = field.group()
        if not re.fullmatch("[0-9]+", text) or not low <= int(text) <= high:
            raise CommandError("bad number " + text)
        numbers.append(int(text))
    return numbers


def check_strands(n, braids):
    for braid in braids:
        for crossing in braid:
            if abs(crossing) >= n:
                raise CommandError("crossing %s needs %d strands"
                                   % (letter_of(crossing), abs(crossing) + 1))


def define(line, start, names):
    parser = Parser(line, start, names)
    name = parser.take("@").text
    parser.take("=")
    names[name], = parser.finish(parser.braid())


def execute(line, names):
    """Do one command and return the lines to print."""
    word, *fields = re.finditer("[^ ]+", line)
    if word.group() == "define":
        define(line, word.end(), names)
        return []
    if word.group() not in COMMANDS:
        raise CommandError("unknown command " + word.group())
    function, ranges, braid_count = COMMANDS[word.group()]
    numbers = read_numbers(fields, ranges)
    parser = Parser(line, fields[len(ranges) - 1].end(), names)
    nodes = [parser.braid()]
    for _ in range(braid_count - 1):
        parser.take(",")
        nodes.append(parser.braid())
    braids = parser.finish(*nodes)
    check_strands(numbers[0], braids)
    return function(*numbers, *braids)


def main():
    sys.setrecursionlimit(10000)
    names = {}
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            output = execute(line, names)
        except CommandError as error:
            output = ["line %d: %s" % (number, error)]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
