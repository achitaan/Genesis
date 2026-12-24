#!/usr/bin/env python3
"""Exact chances for throws of dice, for commands read from standard input."""
import operator
import re
import sys
from fractions import Fraction
from itertools import accumulate
from math import comb, gcd, lcm

MAX_VALUES = 2000
MAX_COMBINATIONS = 5000

KEYWORDS = frozenset(
    "d reroll explode keep high low count max min if then else and or not "
    "given with".split())
COMPARISONS = {
    "<": operator.lt, "<=": operator.le, "=": operator.eq,
    "<>": operator.ne, ">=": operator.ge, ">": operator.gt,
}
TOKEN_RE = re.compile(r"[a-z]+|[0-9]+|<>|<=|>=|[-+*/()\[\]{},=<>]")


class CommandError(Exception):
    """A command failed; the message is printed with its line number."""


def too_many_values():
    return CommandError("too many values")


# ---------------------------------------------------------------- distributions

class Dist:
    """A finite distribution: integer weights over their common total.

    Truth values are distributions over 0 and 1.
    """

    def __init__(self, weights):
        divisor = gcd(*weights.values())
        if divisor > 1:
            weights = {v: w // divisor for v, w in weights.items()}
        self.weights = weights
        self.total = sum(weights.values())

    @classmethod
    def constant(cls, value):
        return cls({value: 1})

    def map(self, function):
        out = {}
        for value, weight in self.weights.items():
            key = function(value)
            out[key] = out.get(key, 0) + weight
        return Dist(out)

    def combine(self, other, function):
        """The distribution of function(x, y) for independent x and y."""
        out = {}
        for x, wx in self.weights.items():
            for y, wy in other.weights.items():
                key = function(x, y)
                out[key] = out.get(key, 0) + wx * wy
            if len(out) > MAX_VALUES:
                raise too_many_values()
        return Dist(out)

    def compare(self, other):
        """Weights (less, equal, greater) out of self.total * other.total."""
        values = sorted(other.weights)
        below = dict(zip(
            values, accumulate((other.weights[v] for v in values), initial=0)))
        less = equal = greater = 0
        index = 0
        smaller = 0  # weight of the other values below x
        for x in sorted(self.weights):
            while index < len(values) and values[index] < x:
                smaller = below[values[index]] + other.weights[values[index]]
                index += 1
            same = other.weights.get(x, 0)
            weight = self.weights[x]
            greater += weight * smaller
            equal += weight * same
            less += weight * (other.total - smaller - same)
        return less, equal, greater

    def chance_true(self):
        return Fraction(self.weights.get(1, 0), self.total)


def boolean(true_weight, total):
    weights = {1: true_weight, 0: total - true_weight}
    return Dist({v: w for v, w in weights.items() if w})


def divide(x, y):
    return x // y if y else 0


ARITHMETIC = {
    "+": operator.add, "-": operator.sub, "*": operator.mul, "/": divide,
    "max": max, "min": min, "and": min, "or": max,
}


# ---------------------------------------------------------------- syntax tree

class Node:
    """A part of a command.

    `uses` holds the with-names the value depends on, which lets the evaluator
    share results between combinations that agree on those names.
    """

    children = ()

    def __init__(self):
        self.uses = frozenset().union(*(c.uses for c in self.children))

    def evaluate(self, context):
        key = (self, tuple(context.bound[n] for n in sorted(self.uses)))
        if key not in context.cache:
            result = self.compute(context)
            if len(result.weights) > MAX_VALUES:
                raise too_many_values()
            context.cache[key] = result
        return context.cache[key]

    def compute(self, context):
        raise NotImplementedError


class Number(Node):
    def __init__(self, value):
        super().__init__()
        self.value = value

    def compute(self, context):
        return Dist.constant(self.value)


class Name(Node):
    def __init__(self, name, is_with):
        super().__init__()
        self.name = name
        if is_with:
            self.uses = frozenset([name])

    def compute(self, context):
        if self.name in self.uses:
            return Dist.constant(context.bound[self.name])
        return context.defined[self.name]


class Negate(Node):
    def __init__(self, operand, function=operator.neg):
        self.children = (operand,)
        self.function = function
        super().__init__()

    def compute(self, context):
        return self.children[0].evaluate(context).map(self.function)


class Binary(Node):
    def __init__(self, symbol, left, right):
        self.children = (left, right)
        self.function = ARITHMETIC[symbol]
        super().__init__()

    def compute(self, context):
        left, right = (c.evaluate(context) for c in self.children)
        return left.combine(right, self.function)


class Comparison(Node):
    def __init__(self, symbol, left, right):
        self.children = (left, right)
        self.symbol = symbol
        super().__init__()

    def compute(self, context):
        left, right = (c.evaluate(context) for c in self.children)
        less, equal, greater = left.compare(right)
        holds = COMPARISONS[self.symbol]
        # -1, 0 and 1 stand for "less", "equal" and "greater".
        true_weight = sum(
            weight for sign, weight in ((-1, less), (0, equal), (1, greater))
            if holds(sign, 0))
        return boolean(true_weight, left.total * right.total)


class Versus(Node):
    """1 if the first result is greater, -1 if the second is, 0 if equal."""

    def __init__(self, first, second):
        self.children = (first, second)
        super().__init__()

    def compute(self, context):
        first, second = (c.evaluate(context) for c in self.children)
        less, equal, greater = first.compare(second)
        weights = {-1: less, 0: equal, 1: greater}
        return Dist({v: w for v, w in weights.items() if w})


class Conditional(Node):
    def __init__(self, condition, then, otherwise):
        self.children = (condition, then, otherwise)
        super().__init__()

    def compute(self, context):
        condition, then, otherwise = (
            c.evaluate(context) for c in self.children)
        chance = condition.chance_true()
        yes = chance.numerator * otherwise.total
        no = (chance.denominator - chance.numerator) * then.total
        out = {}
        for branch, factor in ((then, yes), (otherwise, no)):
            if factor:
                for value, weight in branch.weights.items():
                    out[value] = out.get(value, 0) + weight * factor
        return Dist(out)


class Pool(Node):
    """COUNT dice, summed, or with `keep` or `count` applied to them."""

    def __init__(self, count, faces, reroll, explode):
        super().__init__()
        self.count = count
        self.faces = faces
        self.reroll = reroll
        self.explode = explode
        self.keep = None  # ("high" or "low", N)
        self.test = None  # (comparison symbol, NUMBER) for count(...)

    def die(self):
        """The distribution of one die, rerolls and explosions included."""
        throw = {}
        for face in self.faces:
            throw[face] = throw.get(face, 0) + 1
        if self.reroll is not None:
            sides = len(self.faces)
            again = sum(w for v, w in throw.items() if v <= self.reroll)
            throw = {
                v: w * again + (w * sides if v > self.reroll else 0)
                for v, w in throw.items()}
            throw = {v: w for v, w in throw.items() if w}
        if not self.explode:
            return Dist(throw)
        top = max(self.faces)
        top_weight = throw.get(top, 0)
        total = sum(throw.values())
        out = {}
        for added in range(3):
            for value, weight in throw.items():
                # Before the third throw, the highest face means "go on".
                if value == top and added < 2:
                    continue
                key = added * top + value
                out[key] = out.get(key, 0) + (
                    top_weight ** added * weight * total ** (2 - added))
        return Dist(out)

    def compute(self, context):
        die = self.die()
        if self.test:
            return self._successes(die)
        if self.keep:
            return self._kept(die)
        result = die
        for _ in range(self.count - 1):
            result = result.combine(die, operator.add)
        return result

    def _successes(self, die):
        symbol, number = self.test
        good = sum(w for v, w in die.weights.items()
                   if COMPARISONS[symbol](v, number))
        bad = die.total - good
        weights = {
            k: comb(self.count, k) * good ** k * bad ** (self.count - k)
            for k in range(self.count + 1)}
        return Dist({k: w for k, w in weights.items() if w})

    def _kept(self, die):
        """Sum of the highest (or lowest) N dice.

        Goes through the face values from the kept end, deciding how many dice
        show each one; a state is (dice decided, sum of the kept ones).
        """
        side, keep = self.keep
        states = {(0, 0): 1}
        for value in sorted(die.weights, reverse=side == "high"):
            weight = die.weights[value]
            following = {}
            for (used, total), ways in states.items():
                rest = self.count - used
                for shown in range(rest + 1):
                    kept = min(shown, max(0, keep - used))
                    key = (used + shown, total + value * kept)
                    following[key] = following.get(key, 0) + (
                        ways * comb(rest, shown) * weight ** shown)
            states = following
        return Dist({total: ways for (used, total), ways in states.items()
                     if used == self.count})


# ---------------------------------------------------------------- parsing

class Parser:
    """Parses the part of a line after the command word.

    Errors that are not about syntax are collected with their columns; the
    leftmost one is raised once the line has been parsed.
    """

    def __init__(self, line, start, defined):
        self.defined = defined
        self.end_column = len(line.rstrip(" ")) + 1
        self.tokens = []
        pos = start
        while pos < len(line):
            if line[pos] == " ":
                pos += 1
                continue
            match = TOKEN_RE.match(line, pos)
            if not match:
                raise CommandError(
                    f"column {pos + 1}: unexpected character {line[pos]}")
            self.tokens.append((match.group(), pos + 1))
            pos = match.end()
        self.index = 0
        self.problems = []  # (column, message)
        self.withs = []  # (name, node)
        self.with_names = self._scan_with_names()
        self.visible = set(self.with_names)

    def _scan_with_names(self):
        """Names bound after "with", needed before the body is parsed."""
        texts = [text for text, _ in self.tokens]
        if "with" not in texts:
            return []
        names = []
        depth = 0
        start = texts.index("with") + 1
        for i in range(start, len(texts) - 1):
            if texts[i] in ("(", "[", "{"):
                depth += 1
            elif texts[i] in (")", "]", "}"):
                depth -= 1
            elif (depth == 0 and texts[i + 1] == "="
                  and (i == start or texts[i - 1] == ",")
                  and is_name(texts[i])):
                names.append(texts[i])
        return names

    # -- token helpers

    def peek(self, offset=0):
        i = self.index + offset
        return self.tokens[i][0] if i < len(self.tokens) else ""

    def take(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def accept(self, text):
        if self.peek() != text:
            return False
        self.index += 1
        return True

    def fail(self):
        if self.index >= len(self.tokens):
            raise CommandError(
                f"column {self.end_column}: unexpected end of line")
        text, column = self.tokens[self.index]
        raise CommandError(f"column {column}: unexpected {text}")

    def expect(self, text):
        if not self.accept(text):
            self.fail()

    def number(self, low=0, high=9999):
        if not self.peek().isdigit():
            self.fail()
        text, column = self.take()
        value = int(text)
        if not low <= value <= high:
            self.problems.append((column, f"{text} is out of range"))
        return value

    def name(self):
        if not is_name(self.peek()):
            self.fail()
        return self.take()

    # -- grammar

    def tail(self):
        """Parse the TAIL, require the end of the line, report problems.

        Returns the condition after "given", or None.
        """
        condition = self.condition() if self.accept("given") else None
        if self.accept("with"):
            used = set()
            while True:
                name, column = self.name()
                if name in used:
                    self.problems.append((column, f"{name} is given twice"))
                self.expect("=")
                self.visible = set(used)
                self.withs.append((name, self.expression()))
                used.add(name)
                if not self.accept(","):
                    break
        if self.index < len(self.tokens):
            self.fail()
        if self.problems:
            column, message = min(self.problems)
            raise CommandError(f"column {column}: {message}")
        return condition

    def expression(self):
        if not self.accept("if"):
            return self.sum()
        condition = self.condition()
        self.expect("then")
        then = self.expression()
        self.expect("else")
        return Conditional(condition, then, self.expression())

    def sum(self):
        node = self.product()
        while self.peek() in ("+", "-"):
            symbol = self.take()[0]
            node = Binary(symbol, node, self.product())
        return node

    def product(self):
        node = self.factor()
        while self.peek() in ("*", "/"):
            symbol = self.take()[0]
            node = Binary(symbol, node, self.factor())
        return node

    def factor(self):
        token = self.peek()
        if self.accept("-"):
            return Negate(self.factor())
        if token == "d" or (token.isdigit() and self.peek(1) == "d"):
            pool = self.pool()
            if self.accept("keep"):
                if self.peek() not in ("high", "low"):
                    self.fail()
                side = self.take()[0]
                pool.keep = (side, self.number(1, pool.count))
            return pool
        if token.isdigit():
            return Number(self.number())
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if token in ("max", "min"):
            self.take()
            self.expect("(")
            node = self.expression()
            self.expect(",")
            node = Binary(token, node, self.expression())
            while self.accept(","):
                node = Binary(token, node, self.expression())
            self.expect(")")
            return node
        if self.accept("count"):
            self.expect("(")
            pool = self.pool()
            if self.peek() not in COMPARISONS:
                self.fail()
            symbol = self.take()[0]
            pool.test = (symbol, self.number())
            self.expect(")")
            return pool
        name, column = self.name()
        is_with = name in self.visible
        if not is_with and name not in self.defined:
            self.problems.append((column, f"unknown name {name}"))
        return Name(name, is_with)

    def pool(self):
        count = self.number(1, 12) if self.peek().isdigit() else 1
        self.expect("d")
        if self.peek() == "{":
            column = self.take()[1]
            faces = [self.number(0, 99)]
            while self.accept(","):
                faces.append(self.number(0, 99))
            self.expect("}")
            if not 2 <= len(faces) <= 10:
                self.problems.append((column, "a die has 2 to 10 faces"))
        else:
            sides = self.number(2, 20)
            faces = range(1, min(sides, 20) + 1)
        reroll = self.number() if self.accept("reroll") else None
        return Pool(count, faces, reroll, self.accept("explode"))

    def condition(self):
        node = self.conjunction()
        while self.accept("or"):
            node = Binary("or", node, self.conjunction())
        return node

    def conjunction(self):
        node = self.negation()
        while self.accept("and"):
            node = Binary("and", node, self.negation())
        return node

    def negation(self):
        if self.accept("not"):
            return Negate(self.negation(), lambda value: 1 - value)
        if self.accept("["):
            node = self.condition()
            self.expect("]")
            return node
        left = self.sum()
        if self.peek() not in COMPARISONS:
            self.fail()
        symbol = self.take()[0]
        return Comparison(symbol, left, self.sum())


def is_name(text):
    return text.isalpha() and text not in KEYWORDS


# ---------------------------------------------------------------- evaluation

class Context:
    """State for evaluating the parts of one command."""

    def __init__(self, defined):
        self.defined = defined
        self.bound = {}  # values of the with-names
        self.cache = {}


def solve(result, condition, withs, defined):
    """The distribution of `result` over all cases where `condition` holds."""
    context = Context(defined)
    combinations = [({}, Fraction(1))]
    for name, node in withs:
        extended = []
        for bound, chance in combinations:
            context.bound = bound
            dist = node.evaluate(context)
            if len(extended) + len(dist.weights) > MAX_COMBINATIONS:
                raise too_many_values()
            extended.extend(
                ({**bound, name: value}, chance * Fraction(w, dist.total))
                for value, w in dist.weights.items())
        combinations = extended

    # Weights are collected per denominator and only then brought together.
    by_denominator = {}
    for bound, chance in combinations:
        context.bound = bound
        dist = result.evaluate(context)
        if condition is not None:
            chance *= condition.evaluate(context).chance_true()
        if not chance:
            continue
        bucket = by_denominator.setdefault(chance.denominator * dist.total, {})
        for value, weight in dist.weights.items():
            bucket[value] = bucket.get(value, 0) + weight * chance.numerator
    if not by_denominator:
        raise CommandError("the condition never holds")
    common = lcm(*by_denominator)
    out = {}
    for denominator, bucket in by_denominator.items():
        for value, weight in bucket.items():
            out[value] = out.get(value, 0) + weight * (common // denominator)
        if len(out) > MAX_VALUES:
            raise too_many_values()
    return Dist(out)


# ---------------------------------------------------------------- output

def percentage(chance):
    hundredths = ((chance.numerator * 20000 + chance.denominator)
                  // (2 * chance.denominator))
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def chance_text(chance):
    return f"{percentage(chance)}% {chance}"


def chance_of(dist, value):
    return Fraction(dist.weights.get(value, 0), dist.total)


def show_lines(dist):
    width = max(len(str(v)) for v in dist.weights)
    for value in sorted(dist.weights):
        chance = chance_of(dist, value)
        print(f"{value:>{width}}: {percentage(chance):>6}% {chance}")


def stats_line(dist):
    values = sorted(dist.weights)
    mean = Fraction(sum(v * w for v, w in dist.weights.items()), dist.total)
    square = Fraction(
        sum(v * v * w for v, w in dist.weights.items()), dist.total)
    running = accumulate(dist.weights[v] for v in values)
    median = next(v for v, r in zip(values, running) if 2 * r >= dist.total)
    top = max(dist.weights.values())
    likely = " ".join(str(v) for v in values if dist.weights[v] == top)
    print(f"from {values[0]} to {values[-1]}, mean {mean}, "
          f"variance {square - mean * mean}, median {median}, "
          f"most likely {likely}")


def target_line(dist, percent):
    at_least = 0
    for value in sorted(dist.weights, reverse=True):
        at_least += dist.weights[value]
        if at_least * 100 >= percent * dist.total:
            break
    print(f"{value} or more: {chance_text(Fraction(at_least, dist.total))}")


# ---------------------------------------------------------------- commands

def run_command(line, defined):
    word = line.split()[0]
    if word not in ("define", "show", "stats", "chance", "versus", "target"):
        raise CommandError(f"unknown command {word}")
    start = len(line) - len(line.lstrip(" ")) + len(word)
    parser = Parser(line, start, defined)

    if word == "define":
        name = parser.name()[0]
        parser.expect("=")
        result = parser.expression()
    elif word == "chance":
        result = parser.condition()
    elif word == "versus":
        first = parser.expression()
        parser.expect(",")
        result = Versus(first, parser.expression())
    else:
        if word == "target":
            percent = parser.number(1, 100)
        result = parser.expression()
    condition = parser.tail()
    dist = solve(result, condition, parser.withs, defined)

    if word == "define":
        defined[name] = dist
    elif word == "show":
        show_lines(dist)
    elif word == "stats":
        stats_line(dist)
    elif word == "chance":
        print(chance_text(chance_of(dist, 1)))
    elif word == "versus":
        print(f"first {chance_text(chance_of(dist, 1))}, "
              f"second {chance_text(chance_of(dist, -1))}, "
              f"equal {chance_text(chance_of(dist, 0))}")
    else:
        target_line(dist, percent)


def main():
    sys.setrecursionlimit(20000)
    # Exact results can have very many digits.
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    defined = {}
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        text = line.strip(" ")
        if not text or text.startswith("#"):
            continue
        try:
            run_command(line, defined)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
