"""Work out exact chances for throws of dice; commands come from standard input."""

import operator
import re
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction
from itertools import accumulate
from math import comb, gcd, lcm

MAX_VALUES = 2000
MAX_COMBINATIONS = 5000
MAX_NUMBER = 9999
EXTRA_THROWS = 2  # the most throws that "explode" adds to a die

KEYWORDS = frozenset(
    "d reroll explode keep high low count max min if then else and or not given with".split()
)
TOKEN = re.compile(r"[a-z]+|[0-9]+|<>|<=|>=|[-+*/()\[\]{},=<>]")


class DiceError(Exception):
    """An error for the user."""


# ---------------------------------------------------------------- distributions


class Distribution:
    """Values with their chances, kept as whole weights without common factor."""

    def __init__(self, weights):
        if len(weights) > MAX_VALUES:
            raise DiceError("too many values")
        divisor = gcd(*weights.values())
        self.weights = {value: weight // divisor for value, weight in weights.items()}
        self.total = sum(self.weights.values())

    @classmethod
    def constant(cls, value):
        return cls({value: 1})

    def chances(self):
        """(value, chance) pairs, the lowest value first."""
        return [
            (value, Fraction(weight, self.total))
            for value, weight in sorted(self.weights.items())
        ]

    def map(self, function):
        weights = {}
        for value, weight in self.weights.items():
            result = function(value)
            weights[result] = weights.get(result, 0) + weight
        return Distribution(weights)

    def combine(self, other, function):
        """The distribution of function(a, b) for independent a and b."""
        weights = {}
        others = list(other.weights.items())
        for a, weight_a in self.weights.items():
            for b, weight_b in others:
                result = function(a, b)
                weights[result] = weights.get(result, 0) + weight_a * weight_b
            if len(weights) > MAX_VALUES:
                break  # hopeless already; the constructor complains
        return Distribution(weights)

    def compare(self, other):
        """The chances that this result is less than, equal to, greater than other."""
        values = sorted(other.weights)
        below = [0, *accumulate(other.weights[value] for value in values)]
        less = greater = 0
        for value, weight in self.weights.items():
            greater += weight * below[bisect_left(values, value)]
            less += weight * (other.total - below[bisect_right(values, value)])
        whole = self.total * other.total
        return (
            Fraction(less, whole),
            Fraction(whole - less - greater, whole),
            Fraction(greater, whole),
        )


class Mixture:
    """Collects distributions that apply with different (relative) chances."""

    def __init__(self):
        self._weights = {}
        self._denominator = 1

    def add(self, chance, distribution):
        if not chance:
            return
        denominator = chance.denominator * distribution.total
        common = lcm(self._denominator, denominator)
        if common != self._denominator:
            scale = common // self._denominator
            for value in self._weights:
                self._weights[value] *= scale
            self._denominator = common
        factor = chance.numerator * (common // denominator)
        weights = self._weights
        for value, weight in distribution.weights.items():
            weights[value] = weights.get(value, 0) + factor * weight
        if len(weights) > MAX_VALUES:
            raise DiceError("too many values")

    def distribution(self):
        return Distribution(self._weights)


# ---------------------------------------------------------------- expressions


def divide(a, b):
    return a // b if b else 0


OPERATORS = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": divide,
    "max": max,
    "min": min,
}

# comparison sign -> which of (less, equal, greater) fulfil it
COMPARISONS = {
    "<": (True, False, False),
    "<=": (True, True, False),
    "=": (False, True, False),
    "<>": (True, False, True),
    ">=": (False, True, True),
    ">": (False, False, True),
}


class Node:
    """A part of a command, evaluated for fixed values of the names after "with".

    evaluate() gives a Distribution for expressions and a Fraction, the chance
    that it holds, for conditions. All children are always evaluated, even where
    the result does not need them, since each may have too many values.
    """

    def __init__(self, *children):
        self.children = children
        # the names after "with" on which the result depends
        self.names = frozenset().union(*(child.names for child in children))
        self._cache = {}

    def evaluate(self, values):
        """`values` maps the names after "with" that are known so far."""
        if len(self.names) == len(values):
            return self._evaluate(values)  # each combination comes only once
        key = tuple(values[name] for name in self.names)
        if key not in self._cache:
            self._cache[key] = self._evaluate(values)
        return self._cache[key]

    def _evaluate(self, values):
        return self._compute(*(child.evaluate(values) for child in self.children))

    def _compute(self, *results):
        raise NotImplementedError


class Known(Node):
    """A number, a defined name or a throw of dice: a fixed distribution."""

    def __init__(self, distribution):
        super().__init__()
        self.distribution = distribution

    def _compute(self):
        return self.distribution


class GivenName(Node):
    """A name after "with"."""

    def __init__(self, name):
        super().__init__()
        self.name = name
        self.names = frozenset([name])

    def _evaluate(self, values):
        return Distribution.constant(values[self.name])


class Negation(Node):
    def _compute(self, operand):
        return operand.map(operator.neg)


class Operation(Node):
    def __init__(self, sign, left, right):
        super().__init__(left, right)
        self.function = OPERATORS[sign]

    def _compute(self, left, right):
        return left.combine(right, self.function)


class Choice(Node):
    """if ... then ... else ..."""

    def _compute(self, chance, then, otherwise):
        mixture = Mixture()
        mixture.add(chance, then)
        mixture.add(1 - chance, otherwise)
        return mixture.distribution()


class Comparison(Node):
    def __init__(self, sign, left, right):
        super().__init__(left, right)
        self.wanted = COMPARISONS[sign]

    def _compute(self, left, right):
        chances = left.compare(right)
        return sum(
            (chance for chance, wanted in zip(chances, self.wanted) if wanted),
            Fraction(0),
        )


class Not(Node):
    def _compute(self, chance):
        return 1 - chance


class And(Node):
    def _compute(self, left, right):
        return left * right


class Or(Node):
    def _compute(self, left, right):
        return left + right - left * right


# ---------------------------------------------------------------- dice


@dataclass(frozen=True)
class Pool:
    count: int
    faces: Sequence
    reroll: int | None
    explode: bool

    def die(self):
        """The result of a single die with its rerolls and added throws."""
        throw = Distribution({face: self.faces.count(face) for face in self.faces})
        if self.reroll is not None:
            mixture = Mixture()
            for face, chance in throw.chances():
                shown = Distribution.constant(face) if face > self.reroll else throw
                mixture.add(chance, shown)
            throw = mixture.distribution()
        result = throw
        if self.explode:
            for _ in range(EXTRA_THROWS):
                result = self._add_throw(throw, result)
        return result

    def _add_throw(self, throw, added):
        """A throw to which `added` is added if it shows the highest face."""
        highest = max(self.faces)
        chance = Fraction(throw.weights[highest], throw.total)
        lower = {v: w for v, w in throw.weights.items() if v != highest}
        mixture = Mixture()
        mixture.add(chance, added.map(lambda value: value + highest))
        if lower:
            mixture.add(1 - chance, Distribution(lower))
        return mixture.distribution()

    def sum(self):
        die = self.die()
        result = die
        for _ in range(self.count - 1):
            result = result.combine(die, operator.add)
        return result

    def keep(self, high, number):
        """The sum of the `number` highest (or lowest) dice."""
        die = self.die()
        # Go through the values from the best one on. States are
        # (dice placed so far, sum of the kept ones) -> weight.
        states = {(0, 0): 1}
        for value in sorted(die.weights, reverse=high):
            weight = die.weights[value]
            following = {}
            for (placed, total), ways in states.items():
                rest = self.count - placed
                for showing in range(rest + 1):
                    kept = min(showing, max(0, number - placed))
                    state = (placed + showing, total + kept * value)
                    following[state] = (
                        following.get(state, 0)
                        + ways * comb(rest, showing) * weight**showing
                    )
            states = following
        return Distribution(
            {
                total: ways
                for (placed, total), ways in states.items()
                if placed == self.count
            }
        )

    def count_dice(self, sign, number):
        """How many dice compare so with `number`."""
        chances = self.die().compare(Distribution.constant(number))
        hit = sum(chance for chance, wanted in zip(chances, COMPARISONS[sign]) if wanted)
        weights = {}
        for hits in range(self.count + 1):
            chance = comb(self.count, hits) * hit**hits * (1 - hit) ** (self.count - hits)
            if chance:
                weights[hits] = chance
        common = lcm(*(chance.denominator for chance in weights.values()))
        return Distribution({hits: int(w * common) for hits, w in weights.items()})


# ---------------------------------------------------------------- parsing


@dataclass(frozen=True)
class Token:
    text: str  # empty for the end of the line
    column: int

    @property
    def is_number(self):
        return self.text.isdigit()

    @property
    def is_name(self):
        return self.text.isalpha() and self.text not in KEYWORDS


def tokenize(text, start):
    text = text.rstrip()
    tokens = []
    position = start
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        match = TOKEN.match(text, position)
        if not match:
            raise DiceError(
                f"column {position + 1}: unexpected character {text[position]}"
            )
        tokens.append(Token(match.group(), position + 1))
        position = match.end()
    tokens.append(Token("", len(text) + 1))
    return tokens


class Parser:
    """Recursive descent parser for the part of a line behind the command word.

    The parse_ methods do not return nodes but functions without arguments that
    build them. This way names are looked up, and distributions computed, only
    when the whole line is known to be good. `scope` holds the names after
    "with" that count at the time of building.
    """

    def __init__(self, text, start, defined):
        self.tokens = tokenize(text, start)
        self.position = 0
        self.defined = defined
        self.errors = []  # (column, message)
        self.uses = []  # tokens of names used in the present expression(s)
        self.scope = set()

    # tokens

    @property
    def token(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.token
        self.position += 1
        return token

    def unexpected(self):
        if not self.token.text:
            raise DiceError(f"column {self.token.column}: unexpected end of line")
        raise DiceError(f"column {self.token.column}: unexpected {self.token.text}")

    def accept(self, *texts):
        """Take the next token if it is one of these."""
        return self.advance() if self.token.text in texts else None

    def expect(self, *texts):
        return self.accept(*texts) or self.unexpected()

    def number(self, low, high):
        if not self.token.is_number:
            self.unexpected()
        token = self.advance()
        self.check_range(token, low, high)
        return int(token.text)

    def check_range(self, token, low, high):
        if not low <= int(token.text) <= high:
            self.errors.append((token.column, f"{token.text} is out of range"))

    def name(self):
        if not self.token.is_name:
            self.unexpected()
        return self.advance()

    # expressions

    def expression(self):
        if not self.accept("if"):
            return self.sum()
        condition = self.condition()
        self.expect("then")
        then = self.expression()
        self.expect("else")
        otherwise = self.expression()
        return lambda: Choice(condition(), then(), otherwise())

    def sum(self):
        return self.chain(self.product, "+", "-")

    def product(self):
        return self.chain(self.factor, "*", "/")

    def chain(self, operand, *signs):
        """Operands with signs between them, grouped to the left."""
        first = operand()
        rest = []
        while sign := self.accept(*signs):
            rest.append((sign.text, operand()))
        return self.fold(first, rest)

    @staticmethod
    def fold(first, rest):
        def build():
            node = first()
            for sign, operand in rest:
                node = Operation(sign, node, operand())
            return node

        return build

    def factor(self):
        token = self.token
        if self.accept("-"):
            operand = self.factor()
            return lambda: Negation(operand())
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.accept("max", "min"):
            return self.extreme(token.text)
        if self.accept("count"):
            return self.dice_count()
        if token.text == "d" or (
            token.is_number and self.tokens[self.position + 1].text == "d"
        ):
            return self.dice()
        if token.is_number:
            value = self.number(0, MAX_NUMBER)
            return lambda: Known(Distribution.constant(value))
        name = self.name().text
        self.uses.append(token)
        return lambda: (
            GivenName(name) if name in self.scope else Known(self.defined[name])
        )

    def extreme(self, function):
        self.expect("(")
        first = self.expression()
        self.expect(",")
        rest = [(function, self.expression())]
        while self.accept(","):
            rest.append((function, self.expression()))
        self.expect(")")
        return self.fold(first, rest)

    def dice(self):
        pool = self.pool()
        if not self.accept("keep"):
            return lambda: Known(pool.sum())
        high = self.expect("high", "low").text == "high"
        number = self.number(1, pool.count)
        return lambda: Known(pool.keep(high, number))

    def dice_count(self):
        self.expect("(")
        pool = self.pool()
        sign = self.expect(*COMPARISONS).text
        number = self.number(0, MAX_NUMBER)
        self.expect(")")
        return lambda: Known(pool.count_dice(sign, number))

    def pool(self):
        count = self.number(1, 12) if self.token.is_number else 1
        self.expect("d")
        if brace := self.accept("{"):
            faces = [self.number(0, 99)]
            while self.accept(","):
                faces.append(self.number(0, 99))
            self.expect("}")
            if not 2 <= len(faces) <= 10:
                self.errors.append((brace.column, "a die has 2 to 10 faces"))
        else:
            faces = range(1, self.number(2, 20) + 1)
        reroll = self.number(0, MAX_NUMBER) if self.accept("reroll") else None
        explode = self.accept("explode") is not None
        return Pool(count, faces, reroll, explode)

    # conditions

    def condition(self):
        return self.junction(self.conjunction, "or", Or)

    def conjunction(self):
        return self.junction(self.condition_part, "and", And)

    def junction(self, operand, word, kind):
        operands = [operand()]
        while self.accept(word):
            operands.append(operand())

        def build():
            node = operands[0]()
            for following in operands[1:]:
                node = kind(node, following())
            return node

        return build

    def condition_part(self):
        if self.accept("not"):
            operand = self.condition_part()
            return lambda: Not(operand())
        if self.accept("["):
            inner = self.condition()
            self.expect("]")
            return inner
        left = self.sum()
        sign = self.expect(*COMPARISONS).text
        right = self.sum()
        return lambda: Comparison(sign, left(), right())

    # the end of the line

    def finish(self, *subjects):
        """Parse the TAIL, report errors and build the query with these subjects."""
        condition = self.condition() if self.accept("given") else None
        outer_uses, self.uses = self.uses, []
        bindings = []
        if self.accept("with"):
            bindings.append(self.binding(bindings))
            while self.accept(","):
                bindings.append(self.binding(bindings))
        if self.token.text:
            self.unexpected()
        self.check_names(outer_uses, {name for name, _ in bindings})
        if self.errors:
            column, message = min(self.errors)
            raise DiceError(f"column {column}: {message}")

        givens = []
        for name, expression in bindings:
            givens.append((name, expression()))
            self.scope.add(name)
        return Query(
            [subject() for subject in subjects],
            condition() if condition else None,
            givens,
        )

    def binding(self, earlier):
        """NAME = EXPR after "with"."""
        known = {name for name, _ in earlier}
        token = self.name()
        if token.text in known:
            self.errors.append((token.column, f"{token.text} is given twice"))
        self.expect("=")
        self.uses = []
        expression = self.expression()
        self.check_names(self.uses, known)
        return token.text, expression

    def check_names(self, uses, given):
        for token in uses:
            if token.text not in given and token.text not in self.defined:
                self.errors.append((token.column, f"unknown name {token.text}"))


# ---------------------------------------------------------------- queries


class Query:
    """The subjects of a command, evaluated under its TAIL."""

    def __init__(self, subjects, condition, givens):
        self.subjects = subjects
        self.condition = condition
        self.givens = givens  # (name, expression) pairs

    def cases(self):
        """Yield (relative chance, results of the subjects) for every combination.

        The chance is that of the combination and the condition together.
        """
        possible = False
        for values, chance in self._combinations():
            results = [subject.evaluate(values) for subject in self.subjects]
            if self.condition:
                chance *= self.condition.evaluate(values)
            if chance:
                possible = True
                yield chance, results
        if not possible:
            raise DiceError("the condition never holds")

    def _combinations(self):
        combinations = [({}, Fraction(1))]
        for name, expression in self.givens:
            extended = []
            for values, chance in combinations:
                for value, share in expression.evaluate(values).chances():
                    extended.append(({**values, name: value}, chance * share))
                if len(extended) > MAX_COMBINATIONS:
                    raise DiceError("too many values")
            combinations = extended
        return combinations

    def distribution(self):
        """The distribution of the only subject, an expression."""
        mixture = Mixture()
        for chance, (result,) in self.cases():
            mixture.add(chance, result)
        return mixture.distribution()

    def average(self, function):
        """The mean of function(*results), a tuple of chances, over all cases."""
        whole = 0
        sums = None
        for chance, results in self.cases():
            parts = [chance * part for part in function(*results)]
            sums = parts if sums is None else [a + b for a, b in zip(sums, parts)]
            whole += chance
        return [part / whole for part in sums]


# ---------------------------------------------------------------- commands


def format_percent(chance):
    hundredths = (chance.numerator * 20000 + chance.denominator) // (
        2 * chance.denominator
    )
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def format_chance(chance):
    return f"{format_percent(chance)}% {chance}"


class Table:
    """The defined names and the commands."""

    def __init__(self):
        self.defined = {}
        self.commands = {
            "define": self.define,
            "show": self.show,
            "stats": self.stats,
            "chance": self.chance,
            "versus": self.versus,
            "target": self.target,
        }

    def run(self, text):
        """Execute the whole input and yield the lines of the output."""
        for number, line in enumerate(text.split("\n"), 1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                yield from self._execute(words[0], line)
            except DiceError as error:
                yield f"line {number}: {error}"

    def _execute(self, word, line):
        if word not in self.commands:
            raise DiceError(f"unknown command {word}")
        start = line.index(word) + len(word)
        return self.commands[word](Parser(line, start, self.defined))

    def define(self, parser):
        name = parser.name().text
        parser.expect("=")
        self.defined[name] = parser.finish(parser.expression()).distribution()
        return []

    def show(self, parser):
        chances = parser.finish(parser.expression()).distribution().chances()
        width = max(len(str(value)) for value, _ in chances)
        return [
            f"{value:>{width}}: {format_percent(chance):>6}% {chance}"
            for value, chance in chances
        ]

    def stats(self, parser):
        chances = parser.finish(parser.expression()).distribution().chances()
        mean = sum(value * chance for value, chance in chances)
        variance = sum(value**2 * chance for value, chance in chances) - mean**2
        sums = accumulate(chance for _, chance in chances)
        median = next(
            value for (value, _), below in zip(chances, sums) if 2 * below >= 1
        )
        greatest = max(chance for _, chance in chances)
        likely = " ".join(str(value) for value, chance in chances if chance == greatest)
        return [
            f"from {chances[0][0]} to {chances[-1][0]}, mean {mean}, "
            f"variance {variance}, median {median}, most likely {likely}"
        ]

    def chance(self, parser):
        query = parser.finish(parser.condition())
        (chance,) = query.average(lambda holds: (holds,))
        return [format_chance(chance)]

    def versus(self, parser):
        first = parser.expression()
        parser.expect(",")
        query = parser.finish(first, parser.expression())
        less, equal, greater = query.average(Distribution.compare)
        return [
            f"first {format_chance(greater)}, second {format_chance(less)}, "
            f"equal {format_chance(equal)}"
        ]

    def target(self, parser):
        percent = parser.number(1, 100)
        chances = parser.finish(parser.expression()).distribution().chances()
        reached = Fraction(0)
        for value, chance in reversed(chances):
            reached += chance
            if reached * 100 >= percent:
                break
        return [f"{value} or more: {format_chance(reached)}"]


def main():
    sys.setrecursionlimit(20_000)  # a line can hold hundreds of brackets
    for line in Table().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
