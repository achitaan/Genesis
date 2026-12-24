"""Exact chances for throws of dice (reads commands from stdin)."""

import re
import sys
from fractions import Fraction
from itertools import accumulate
from math import comb, gcd
from typing import NamedTuple

MAX_VALUES = 2000
MAX_COMBINATIONS = 5000
MAX_EXPLOSIONS = 2
KEYWORDS = frozenset(
    "d reroll explode keep high low count max min if then else and or not given with".split())
COMPARISONS = ("<", "<=", "=", "<>", ">=", ">")
TOKEN_RE = re.compile(
    r"(?P<word>[a-z]+)|(?P<number>[0-9]+)|(?P<sign><>|<=|>=|[-+*/()\[\]{},=<>])|(?P<bad>[^ ])")


class CommandError(Exception):
    """An error message to print for the current line."""


# ---------------------------------------------------------------- distributions

class Dist:
    """A finite distribution: integer weights per value over their total."""

    def __init__(self, weights):
        if len(weights) > MAX_VALUES:
            raise CommandError("too many values")
        divisor = gcd(*weights.values())
        if divisor > 1:
            weights = {value: w // divisor for value, w in weights.items()}
        self.weights = weights
        self.total = sum(weights.values())

    @classmethod
    def point(cls, value):
        return cls({value: 1})

    def map(self, function):
        result = {}
        for value, weight in self.weights.items():
            key = function(value)
            result[key] = result.get(key, 0) + weight
        return Dist(result)

    def combine(self, other, operation):
        """The distribution of operation(x, y) for independent x and y."""
        result = {}
        for x, weight_x in self.weights.items():
            for y, weight_y in other.weights.items():
                key = operation(x, y)
                result[key] = result.get(key, 0) + weight_x * weight_y
            if len(result) > MAX_VALUES:
                raise CommandError("too many values")
        return Dist(result)

    def extreme(self, other, largest):
        """max (or min) of two independent results, in linear time after sorting."""
        values = sorted(self.weights.keys() | other.weights.keys(), reverse=not largest)
        ours = accumulate(self.weights.get(v, 0) for v in values)
        theirs = accumulate(other.weights.get(v, 0) for v in values)
        result, previous = {}, 0
        for value, a, b in zip(values, ours, theirs):
            if a * b != previous:
                result[value] = a * b - previous
                previous = a * b
        return Dist(result)

    def chance_compared(self, other, comparison):
        """The chance that `x comparison y` holds."""
        below = equal = 0
        others = sorted(other.weights.items())
        index = smaller = 0
        for value, weight in sorted(self.weights.items()):
            while index < len(others) and others[index][0] < value:
                smaller += others[index][1]
                index += 1
            same = other.weights.get(value, 0)
            below += weight * (other.total - smaller - same)  # x < y
            equal += weight * same
        everything = self.total * other.total
        above = everything - below - equal
        favourable = {"<": below, "<=": below + equal, "=": equal,
                      "<>": below + above, ">=": above + equal, ">": above}[comparison]
        return Fraction(favourable, everything)


def mix(parts):
    """Weighted mixture of (Fraction probability, Dist) pairs; probabilities need not sum to 1."""
    parts = [(p, d) for p, d in parts if p]
    scales = [p / d.total for p, d in parts]
    common = 1
    for scale in scales:
        common = common * scale.denominator // gcd(common, scale.denominator)
    result = {}
    for scale, (_, dist) in zip(scales, parts):
        factor = scale.numerator * (common // scale.denominator)
        for value, weight in dist.weights.items():
            result[value] = result.get(value, 0) + weight * factor
        if len(result) > MAX_VALUES:
            raise CommandError("too many values")
    return Dist(result)


# ---------------------------------------------------------------- dice pools

class Pool(NamedTuple):
    count: int
    faces: tuple
    reroll: object  # int or None
    explode: bool


def die_distribution(pool):
    size = len(pool.faces)
    base = {}
    for face in pool.faces:
        base[face] = base.get(face, 0) + 1
    if pool.reroll is not None:
        low = sum(n for face, n in base.items() if face <= pool.reroll)
        base = {face: n * (low + (size if face > pool.reroll else 0)) for face, n in base.items()}
    throw = Dist({face: n for face, n in base.items() if n})
    if not pool.explode:
        return throw
    highest = max(pool.faces)
    result = throw
    for _ in range(MAX_EXPLOSIONS):
        parts = []
        for face, weight in throw.weights.items():
            chance = Fraction(weight, throw.total)
            tail = result.map(lambda v: v + face) if face == highest else Dist.point(face)
            parts.append((chance, tail))
        result = mix(parts)
    return result


def pool_sum(pool, die):
    result = Dist.point(0)
    for _ in range(pool.count):
        result = result.combine(die, lambda a, b: a + b)
    return result


def pool_keep(pool, die, keep, highest):
    """Sum of the `keep` highest (or lowest) dice."""
    # state: (dice already assigned a value, sum of the kept ones) -> weight
    states = {(0, 0): 1}
    for value, weight in sorted(die.weights.items(), reverse=highest):
        following = dict(states)
        for (used, total), ways in states.items():
            free = pool.count - used
            for n in range(1, free + 1):
                kept = max(0, min(n, keep - used))
                key = (used + n, total + value * kept)
                following[key] = following.get(key, 0) + ways * comb(free, n) * weight ** n
        states = following
    return Dist({total: w for (used, total), w in states.items() if used == pool.count})


def pool_count(pool, die, comparison, number):
    chance = die.chance_compared(Dist.point(number), comparison)
    yes, no = chance.numerator, chance.denominator - chance.numerator
    weights = {k: comb(pool.count, k) * yes ** k * no ** (pool.count - k) for k in range(pool.count + 1)}
    return Dist({k: w for k, w in weights.items() if w})


# ---------------------------------------------------------------- syntax tree
# Each node has `uses`, the names it refers to, and evaluate(context).

class Node:
    uses = frozenset()

    def __init__(self, *children):
        self.children = children
        self.uses = frozenset().union(*(c.uses for c in children)) if children else frozenset()


class Constant(Node):
    """A number or a dice pool: its distribution is known once computed."""

    def __init__(self, compute):
        super().__init__()
        self.compute = compute
        self.value = None

    def evaluate(self, context):
        if self.value is None:
            self.value = self.compute()
        return self.value


class Name(Node):
    def __init__(self, name):
        super().__init__()
        self.name = name
        self.uses = frozenset([name])

    def evaluate(self, context):
        if self.name in context.bound:
            return Dist.point(context.bound[self.name])
        return context.defined[self.name]


class Negate(Node):
    def evaluate(self, context):
        return context.value(self.children[0]).map(lambda v: -v)


OPERATIONS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a // b if b else 0,
}


class Binary(Node):
    def __init__(self, sign, left, right):
        super().__init__(left, right)
        self.operation = OPERATIONS[sign]

    def evaluate(self, context):
        left, right = (context.value(c) for c in self.children)
        return left.combine(right, self.operation)


class Extreme(Node):
    """max or min of two results; longer lists are nested pairs."""

    def __init__(self, largest, left, right):
        super().__init__(left, right)
        self.largest = largest

    def evaluate(self, context):
        left, right = (context.value(c) for c in self.children)
        return left.extreme(right, self.largest)


class If(Node):
    def evaluate(self, context):
        condition, then, otherwise = self.children
        chance = context.value(condition)
        a, b = context.value(then), context.value(otherwise)
        return mix([(chance, a), (1 - chance, b)])


# Conditions evaluate to the Fraction chance that they hold.

class Compare(Node):
    def __init__(self, comparison, left, right):
        super().__init__(left, right)
        self.comparison = comparison

    def evaluate(self, context):
        left, right = (context.value(c) for c in self.children)
        return left.chance_compared(right, self.comparison)


class Not(Node):
    def evaluate(self, context):
        return 1 - context.value(self.children[0])


class And(Node):
    def evaluate(self, context):
        result = Fraction(1)
        for child in self.children:
            result *= context.value(child)
        return result


class Or(Node):
    def evaluate(self, context):
        none = Fraction(1)
        for child in self.children:
            none *= 1 - context.value(child)
        return 1 - none


class Context:
    """Evaluation for one combination of values of the names after "with"."""

    def __init__(self, defined, bound, cache):
        self.defined = defined
        self.bound = bound
        self.cache = cache

    def value(self, node):
        key = (node, tuple(sorted((n, self.bound[n]) for n in node.uses if n in self.bound)))
        if key not in self.cache:
            self.cache[key] = node.evaluate(self)
        return self.cache[key]


# ---------------------------------------------------------------- parsing

class Token(NamedTuple):
    kind: str
    text: str
    column: int


class Command(NamedTuple):
    verb: str
    name: object       # for define
    number: object     # for target
    exprs: list        # one or two expressions, or the condition of "chance"
    given: object
    bindings: list     # (name, expression) after "with"


class Parser:
    """Recursive descent; checks that need the whole line are collected in `errors`."""

    def __init__(self, line, start, defined):
        self.tokens = []
        for match in TOKEN_RE.finditer(line, start):
            if match.lastgroup == "bad":
                raise CommandError(f"column {match.start() + 1}: unexpected character {match.group()}")
            self.tokens.append(Token(match.lastgroup, match.group(), match.start() + 1))
        self.position = 0
        self.end_column = len(line.rstrip()) + 1
        self.defined = defined
        self.errors = []      # (column, message)
        self.references = []  # names used, as (token, index of the binding or None)
        self.binding = None

    # -- token handling

    def peek(self):
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def next_is(self, text):
        token = self.peek()
        return token is not None and token.text == text

    def take(self, text):
        if self.next_is(text):
            self.position += 1
            return True
        return False

    def fail(self):
        token = self.peek()
        if token is None:
            raise CommandError(f"column {self.end_column}: unexpected end of line")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def expect(self, text):
        if not self.take(text):
            self.fail()

    def advance(self):
        token = self.peek()
        self.position += 1
        return token

    def number(self, low=0, high=9999):
        token = self.peek()
        if token is None or token.kind != "number":
            self.fail()
        self.position += 1
        value = int(token.text)
        if not low <= value <= high:
            self.errors.append((token.column, f"column {token.column}: {token.text} is out of range"))
        return value

    def name(self):
        token = self.peek()
        if token is None or token.kind != "word" or token.text in KEYWORDS:
            self.fail()
        self.position += 1
        return token

    def comparison(self):
        token = self.peek()
        if token is None or token.text not in COMPARISONS:
            self.fail()
        self.position += 1
        return token.text

    # -- grammar

    def command(self, verb):
        name = number = None
        if verb == "define":
            name = self.name().text
            self.expect("=")
        elif verb == "target":
            number = self.number(1, 100)
        if verb == "chance":
            exprs = [self.condition()]
        else:
            exprs = [self.expression()]
        if verb == "versus":
            self.expect(",")
            exprs.append(self.expression())
        given = self.condition() if self.take("given") else None
        bindings, bound_names = [], []
        if self.take("with"):
            while True:
                token = self.name()
                if token.text in bound_names:
                    self.errors.append((token.column, f"column {token.column}: {token.text} is given twice"))
                self.expect("=")
                self.binding = len(bindings)
                bindings.append((token.text, self.expression()))
                bound_names.append(token.text)
                if not self.take(","):
                    break
        if self.peek() is not None:
            self.fail()
        self.check_names(bound_names)
        if self.errors:
            raise CommandError(min(self.errors)[1])
        return Command(verb, name, number, exprs, given, bindings)

    def check_names(self, bound_names):
        for token, binding in self.references:
            visible = bound_names if binding is None else bound_names[:binding]
            if token.text not in visible and token.text not in self.defined:
                self.errors.append((token.column, f"column {token.column}: unknown name {token.text}"))

    def condition(self):
        parts = [self.conjunction()]
        while self.take("or"):
            parts.append(self.conjunction())
        return parts[0] if len(parts) == 1 else Or(*parts)

    def conjunction(self):
        parts = [self.simple_condition()]
        while self.take("and"):
            parts.append(self.simple_condition())
        return parts[0] if len(parts) == 1 else And(*parts)

    def simple_condition(self):
        if self.take("not"):
            return Not(self.simple_condition())
        if self.take("["):
            inner = self.condition()
            self.expect("]")
            return inner
        left = self.sum()
        sign = self.comparison()
        return Compare(sign, left, self.sum())

    def expression(self):
        if not self.take("if"):
            return self.sum()
        condition = self.condition()
        self.expect("then")
        then = self.expression()
        self.expect("else")
        return If(condition, then, self.expression())

    def sum(self):
        node = self.product()
        while self.next_is("+") or self.next_is("-"):
            sign = self.advance().text
            node = Binary(sign, node, self.product())
        return node

    def product(self):
        node = self.factor()
        while self.next_is("*") or self.next_is("/"):
            sign = self.advance().text
            node = Binary(sign, node, self.factor())
        return node

    def factor(self):
        token = self.peek()
        if token is None:
            self.fail()
        if self.take("-"):
            return Negate(self.factor())
        if self.take("("):
            node = self.expression()
            self.expect(")")
            return node
        if token.text in ("max", "min"):
            return self.extreme(self.advance().text == "max")
        if token.text == "count":
            return self.count()
        following = self.tokens[self.position + 1] if self.position + 1 < len(self.tokens) else None
        if token.text == "d" or (token.kind == "number" and following and following.text == "d"):
            return self.pool_factor()
        if token.kind == "number":
            value = self.number()
            return Constant(lambda: Dist.point(value))
        reference = self.name()
        self.references.append((reference, self.binding))
        return Name(reference.text)

    def extreme(self, largest):
        self.expect("(")
        node = self.expression()
        self.expect(",")
        node = Extreme(largest, node, self.expression())
        while self.take(","):
            node = Extreme(largest, node, self.expression())
        self.expect(")")
        return node

    def pool(self):
        count = 1
        if self.peek() is not None and self.peek().kind == "number":
            count = self.number(1, 12)
        self.expect("d")
        if self.next_is("{"):
            column = self.advance().column
            faces = [self.number(0, 99)]
            while self.take(","):
                faces.append(self.number(0, 99))
            self.expect("}")
            if not 2 <= len(faces) <= 10:
                self.errors.append((column, f"column {column}: a die has 2 to 10 faces"))
        else:
            sides = self.number(2, 20)
            # Out-of-range sides are reported later; do not build huge tuples.
            faces = range(1, min(sides, 20) + 1)
        reroll = self.number() if self.take("reroll") else None
        explode = self.take("explode")
        return Pool(count, tuple(faces), reroll, explode)

    def pool_factor(self):
        pool = self.pool()
        if not self.take("keep"):
            return Constant(lambda: pool_sum(pool, die_distribution(pool)))
        if not (self.next_is("high") or self.next_is("low")):
            self.fail()
        highest = self.advance().text == "high"
        keep = self.number(1, pool.count)

        def compute():
            die = die_distribution(pool)
            pool_sum(pool, die)  # the pool is a part of its own and has its own limit
            return pool_keep(pool, die, keep, highest)
        return Constant(compute)

    def count(self):
        self.expect("count")
        self.expect("(")
        pool = self.pool()
        sign = self.comparison()
        number = self.number()
        self.expect(")")

        def compute():
            die = die_distribution(pool)
            pool_sum(pool, die)
            return pool_count(pool, die, sign, number)
        return Constant(compute)


# ---------------------------------------------------------------- evaluation and output

def combinations_of(command, defined, cache):
    """All value combinations of the "with" names, as (chance, bound values)."""
    combos = [(Fraction(1), {})]
    for name, expression in command.bindings:
        extended = []
        for chance, bound in combos:
            dist = Context(defined, bound, cache).value(expression)
            for value, weight in dist.weights.items():
                extended.append((chance * Fraction(weight, dist.total), {**bound, name: value}))
            if len(extended) > MAX_COMBINATIONS:
                raise CommandError("too many values")
        combos = extended
    return combos


def evaluate(command, defined):
    """Return (chance of the condition, list of (chance, values of the main parts))."""
    cache = {}
    cases = []
    for chance, bound in combinations_of(command, defined, cache):
        context = Context(defined, bound, cache)
        values = [context.value(e) for e in command.exprs]
        if command.given is not None:
            chance *= context.value(command.given)
        cases.append((chance, values))
    total = sum(chance for chance, _ in cases)
    return total, cases


def format_chance(chance):
    hundredths = (chance.numerator * 20000 + chance.denominator) // (2 * chance.denominator)
    return f"{hundredths // 100}.{hundredths % 100:02d}% {chance}"


def show_lines(dist):
    width = max(len(str(v)) for v in dist.weights)
    for value in sorted(dist.weights):
        chance = format_chance(Fraction(dist.weights[value], dist.total))
        percent, fraction = chance.split("% ")
        yield f"{value:>{width}}: {percent:>6}% {fraction}"


def stats_line(dist):
    values = sorted(dist.weights)
    mean = Fraction(sum(v * w for v, w in dist.weights.items()), dist.total)
    square = Fraction(sum(v * v * w for v, w in dist.weights.items()), dist.total)
    seen = 0
    for median in values:
        seen += dist.weights[median]
        if 2 * seen >= dist.total:
            break
    top = max(dist.weights.values())
    modes = " ".join(str(v) for v in values if dist.weights[v] == top)
    return (f"from {values[0]} to {values[-1]}, mean {mean}, variance {square - mean * mean}, "
            f"median {median}, most likely {modes}")


def target_line(dist, percent):
    seen = 0
    for value in sorted(dist.weights, reverse=True):
        seen += dist.weights[value]
        if 100 * seen >= percent * dist.total:
            break
    return f"{value} or more: {format_chance(Fraction(seen, dist.total))}"


def run_command(command, defined):
    """Return the output lines of a parsed command, updating `defined`."""
    total, cases = evaluate(command, defined)
    if command.verb in ("chance", "versus"):
        if not total:
            raise CommandError("the condition never holds")
        if command.verb == "chance":
            return [format_chance(sum(c * values[0] for c, values in cases) / total)]
        first = sum(c * values[0].chance_compared(values[1], ">") for c, values in cases if c) / total
        second = sum(c * values[0].chance_compared(values[1], "<") for c, values in cases if c) / total
        return [f"first {format_chance(first)}, second {format_chance(second)}, "
                f"equal {format_chance(1 - first - second)}"]
    if not total:
        raise CommandError("the condition never holds")
    dist = mix([(c / total, values[0]) for c, values in cases])
    if command.verb == "define":
        defined[command.name] = dist
        return []
    if command.verb == "show":
        return list(show_lines(dist))
    if command.verb == "stats":
        return [stats_line(dist)]
    return [target_line(dist, command.number)]


VERBS = ("define", "show", "stats", "chance", "versus", "target")


def run(lines):
    defined = {}
    for number, line in enumerate(lines, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            verb = words[0]
            if verb not in VERBS:
                raise CommandError(f"unknown command {verb}")
            start = line.index(verb) + len(verb)
            command = Parser(line, start, defined).command(verb)
            yield from run_command(command, defined)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    sys.setrecursionlimit(20_000)
    for line in run(sys.stdin.read().split("\n")):
        print(line)


if __name__ == "__main__":
    main()
