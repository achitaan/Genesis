"""Work out exact chances for throws of dice, as told on standard input."""

import operator
import re
import sys
from bisect import bisect_left, bisect_right
from fractions import Fraction
from functools import cached_property, lru_cache
from itertools import accumulate
from math import comb, gcd, lcm

MAX_VALUES = 2000
MAX_COMBINATIONS = 5000
MAX_NUMBER = 9999
MAX_EXTRA_THROWS = 2

KEYWORDS = {
    "d", "reroll", "explode", "keep", "high", "low", "count", "max", "min", "if",
    "then", "else", "and", "or", "not", "given", "with",
}
COMPARISONS = {
    "<": operator.lt,
    "<=": operator.le,
    "=": operator.eq,
    "<>": operator.ne,
    ">=": operator.ge,
    ">": operator.gt,
}
TOKEN = re.compile(r"[a-z]+|[0-9]+|<>|<=|>=|[-+*/()\[\]{},=<>]")


class DiceError(Exception):
    """An error to report for the current line."""


# --- Distributions -----------------------------------------------------------


class Distribution:
    """The possible values of a result with their chances.

    `weights` maps each value to a positive integer; the chance of a value is
    its weight divided by `total`, the sum of all weights.
    """

    def __init__(self, weights):
        if len(weights) > MAX_VALUES:
            raise DiceError("too many values")
        self.weights = weights

    @classmethod
    def constant(cls, value):
        return cls({value: 1})

    @classmethod
    def mixture(cls, parts):
        """Mix pairs (weight, distribution); not all weights may be 0."""
        parts = [
            (Fraction(weight, part.total), part) for weight, part in parts if weight]
        scale = lcm(*(factor.denominator for factor, _ in parts))
        weights = {}
        for factor, part in parts:
            multiplier = factor.numerator * (scale // factor.denominator)
            for value, weight in part.weights.items():
                weights[value] = weights.get(value, 0) + weight * multiplier
        divisor = gcd(*weights.values())
        return cls({value: weight // divisor for value, weight in weights.items()})

    @cached_property
    def total(self):
        return sum(self.weights.values())

    @cached_property
    def values(self):
        return sorted(self.weights)

    @cached_property
    def running_totals(self):
        """running_totals[i] is the weight of the i lowest values."""
        ordered = (self.weights[value] for value in self.values)
        return list(accumulate(ordered, initial=0))

    def weight_up_to(self, value):
        return self.running_totals[bisect_right(self.values, value)]

    def weight_below(self, value):
        return self.running_totals[bisect_left(self.values, value)]

    def chance(self, value):
        return Fraction(self.weights[value], self.total)

    def negated(self):
        return Distribution({-value: weight for value, weight in self.weights.items()})

    def combined(self, other, operation):
        """The distribution of operation(self, other) for independent throws."""
        weights = {}
        other_items = list(other.weights.items())
        for value, weight in self.weights.items():
            for other_value, other_weight in other_items:
                result = operation(value, other_value)
                weights[result] = weights.get(result, 0) + weight * other_weight
            if len(weights) > MAX_VALUES:
                break  # the constructor refuses it
        return Distribution(weights)

    def highest(self, other):
        """The distribution of the greater one of two independent results."""
        weights = {}
        below = 0
        for value in sorted(self.weights.keys() | other.weights.keys()):
            up_to = self.weight_up_to(value) * other.weight_up_to(value)
            if up_to > below:
                weights[value] = up_to - below
            below = up_to
        return Distribution(weights)

    def lowest(self, other):
        return self.negated().highest(other.negated()).negated()

    def compared(self, other):
        """The chances that self is less than, equal to, greater than other."""
        less = equal = 0
        for value, weight in self.weights.items():
            up_to = other.weight_up_to(value)
            less += weight * (other.total - up_to)
            equal += weight * other.weights.get(value, 0)
        total = self.total * other.total
        return (Fraction(less, total), Fraction(equal, total),
                Fraction(total - less - equal, total))


def floor_divide(dividend, divisor):
    return dividend // divisor if divisor else 0


ARITHMETIC = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "/": floor_divide,
}


# --- Pools of dice -----------------------------------------------------------


@lru_cache(maxsize=None)
def die_distribution(faces, reroll, explode):
    """One die with everything that is added to it; `reroll` may be None."""
    throw = {}
    low_faces = sum(1 for face in faces if reroll is not None and face <= reroll)
    for face in faces:
        # A face counts if it is not rerolled, or as the result of a reroll.
        kept = 0 if reroll is not None and face <= reroll else len(faces)
        throw[face] = throw.get(face, 0) + kept + low_faces
    throw = {face: weight for face, weight in throw.items() if weight}
    result = single = Distribution(throw)
    if explode:
        top = max(faces)
        for _ in range(MAX_EXTRA_THROWS):
            # Built from the last added throw back to the first one.
            exploded = Distribution(
                {top + value: weight for value, weight in result.weights.items()})
            top_chance = Fraction(throw.get(top, 0), single.total)
            others = {face: weight for face, weight in throw.items() if face != top}
            parts = [(top_chance, exploded)]
            if others:
                parts.append((1 - top_chance, Distribution(others)))
            result = Distribution.mixture(parts)
    return result


@lru_cache(maxsize=None)
def sum_of_dice(die, count):
    result = die
    for _ in range(count - 1):
        result = result.combined(die, operator.add)
    return result


@lru_cache(maxsize=None)
def sum_of_kept_dice(die, count, kept, keep_high):
    """The sum of the `kept` highest (or lowest) ones of `count` dice."""
    if kept == count:
        return sum_of_dice(die, count)
    result = {}
    # Go through the values from the best one on and choose how many dice show
    # it.  partial[n] maps the sum of n < kept dice chosen so far to its weight.
    partial = [{} for _ in range(kept)]
    partial[0][0] = 1
    unseen_weight = die.total
    for value in reversed(die.values) if keep_high else die.values:
        weight = die.weights[value]
        unseen_weight -= weight
        following = [dict(sums) for sums in partial]
        for chosen, sums in enumerate(partial):
            remaining = count - chosen
            missing = kept - chosen
            for number in range(1, missing):
                factor = comb(remaining, number) * weight ** number
                target = following[chosen + number]
                for subtotal, ways in sums.items():
                    new = subtotal + number * value
                    target[new] = target.get(new, 0) + ways * factor
            # With enough dice chosen, all others show this value or worse ones.
            factor = sum(
                comb(remaining, number) * weight ** number
                * unseen_weight ** (remaining - number)
                for number in range(missing, remaining + 1))
            for subtotal, ways in sums.items():
                new = subtotal + missing * value
                result[new] = result.get(new, 0) + ways * factor
        partial = following
    return Distribution(result)


def count_of_dice(die, count, comparison, limit):
    """How many of `count` dice compare in this way with `limit`."""
    hit = sum(
        weight for value, weight in die.weights.items()
        if COMPARISONS[comparison](value, limit))
    miss = die.total - hit
    weights = {
        number: comb(count, number) * hit ** number * miss ** (count - number)
        for number in range(count + 1)
    }
    return Distribution({number: weight for number, weight in weights.items() if weight})


# --- Syntax tree -------------------------------------------------------------


class Node:
    """A part of a command.

    An expression is evaluated to a Distribution, a condition to the chance
    that it holds, for given values of the shared names (those after "with").
    """

    def __init__(self, *children):
        self.children = children
        self.results = {}

    @cached_property
    def shared_names(self):
        """The shared names that the result depends on."""
        names = set()
        for child in self.children:
            names.update(child.shared_names)
        return tuple(sorted(names))

    def evaluate(self, shared):
        key = tuple(shared[name] for name in self.shared_names)
        if key not in self.results:
            # Always evaluate all children: each may have too many values.
            self.results[key] = self.compute(
                shared, *(child.evaluate(shared) for child in self.children))
        return self.results[key]

    def compute(self, shared, *results):
        raise NotImplementedError


class Constant(Node):
    """A number or a pool, whose distribution never changes."""

    def __init__(self, make_distribution):
        super().__init__()
        self.make_distribution = make_distribution

    def compute(self, shared):
        return self.make_distribution()


class Name(Node):
    def __init__(self, name, column):
        super().__init__()
        self.name = name
        self.column = column
        self.definition = None  # stays None for a shared name

    @cached_property
    def shared_names(self):
        return () if self.definition else (self.name,)

    def compute(self, shared):
        return self.definition or Distribution.constant(shared[self.name])


class Negation(Node):
    def compute(self, shared, operand):
        return operand.negated()


class Arithmetic(Node):
    def __init__(self, sign, left, right):
        super().__init__(left, right)
        self.operation = ARITHMETIC[sign]

    def compute(self, shared, left, right):
        return left.combined(right, self.operation)


class Extreme(Node):
    def __init__(self, word, operands):
        super().__init__(*operands)
        self.select = Distribution.highest if word == "max" else Distribution.lowest

    def compute(self, shared, first, *others):
        for other in others:
            first = self.select(first, other)
        return first


class Choice(Node):
    def compute(self, shared, chance, chosen, otherwise):
        return Distribution.mixture([(chance, chosen), (1 - chance, otherwise)])


class Comparison(Node):
    def __init__(self, comparison, left, right):
        super().__init__(left, right)
        compare = COMPARISONS[comparison]
        self.accepted = [compare(order, 0) for order in (-1, 0, 1)]

    def compute(self, shared, left, right):
        chances = left.compared(right)
        return sum(
            (chance for chance, accepted in zip(chances, self.accepted) if accepted),
            Fraction(0))


class Not(Node):
    def compute(self, shared, chance):
        return 1 - chance


class And(Node):
    def compute(self, shared, left, right):
        return left * right


class Or(Node):
    def compute(self, shared, left, right):
        return 1 - (1 - left) * (1 - right)


# --- Parser ------------------------------------------------------------------


class Pool:
    def __init__(self, count, faces, reroll, explode):
        self.count = count
        self.faces = faces
        self.reroll = reroll
        self.explode = explode

    def die(self):
        return die_distribution(self.faces, self.reroll, self.explode)


class Tail:
    def __init__(self, condition, shared):
        self.condition = condition  # or None
        self.shared = shared  # list of pairs (name, expression)


class Parser:
    """Parses the rest of a command from index `start` of the line.

    Errors of meaning are collected, as they only count if the syntax is right
    and the one furthest to the left is wanted.
    """

    def __init__(self, line, start, definitions):
        self.definitions = definitions
        self.problems = []  # pairs (column, message)
        self.names = []  # Name nodes that are not yet resolved
        self.tokens = self._tokenize(line.rstrip(" "), start)
        self.position = 0

    @staticmethod
    def _tokenize(line, start):
        tokens = []
        index = start
        while index < len(line):
            if line[index] == " ":
                index += 1
                continue
            match = TOKEN.match(line, index)
            if not match:
                raise DiceError(
                    f"column {index + 1}: unexpected character {line[index]}")
            tokens.append((match.group(), index + 1))
            index = match.end()
        tokens.append(("", len(line) + 1))
        return tokens

    # Tokens

    def _peek(self):
        return self.tokens[self.position][0]

    def _column(self):
        return self.tokens[self.position][1]

    def _advance(self):
        text = self._peek()
        self.position += 1
        return text

    def _accept(self, *texts):
        """Return the next token if it is one of these, else None."""
        return self._advance() if self._peek() in texts else None

    def expect(self, *texts):
        return self._accept(*texts) or self._unexpected()

    def _unexpected(self):
        raise DiceError(
            f"column {self._column()}: unexpected {self._peek() or 'end of line'}")

    def _at_name(self):
        return self._peek().isalpha() and self._peek() not in KEYWORDS

    def number(self, low=0, high=MAX_NUMBER):
        if not self._peek().isdigit():
            self._unexpected()
        column = self._column()
        text = self._advance()
        if not low <= int(text) <= high:
            self._problem(column, f"{text} is out of range")
        return int(text)

    def new_name(self):
        """Parse a name that gets a meaning here."""
        return self._advance() if self._at_name() else self._unexpected()

    # Problems of meaning

    def _problem(self, column, message):
        self.problems.append((column, f"column {column}: {message}"))

    def _resolve_names(self, shared):
        for node in self.names:
            if node.name in shared:
                continue
            node.definition = self.definitions.get(node.name)
            if node.definition is None:
                self._problem(node.column, f"unknown name {node.name}")
        self.names = []

    # Grammar

    def tail(self):
        """Parse the TAIL and the end of the line, and report any problems."""
        condition = self.condition() if self._accept("given") else None
        main_names, self.names = self.names, []
        shared = []
        seen = set()
        if self._accept("with"):
            while True:
                column = self._column()
                name = self.new_name()
                self.expect("=")
                expression = self.expression()
                self._resolve_names(seen)
                if name in seen:
                    self._problem(column, f"{name} is given twice")
                seen.add(name)
                shared.append((name, expression))
                if not self._accept(","):
                    break
        if self._peek():
            self._unexpected()
        self.names = main_names
        self._resolve_names(seen)
        if self.problems:
            raise DiceError(min(self.problems)[1])
        return Tail(condition, shared)

    def expression(self):
        if not self._accept("if"):
            return self._sum()
        condition = self.condition()
        self.expect("then")
        chosen = self.expression()
        self.expect("else")
        return Choice(condition, chosen, self.expression())

    def _sum(self):
        left = self._product()
        while sign := self._accept("+", "-"):
            left = Arithmetic(sign, left, self._product())
        return left

    def _product(self):
        left = self._factor()
        while sign := self._accept("*", "/"):
            left = Arithmetic(sign, left, self._factor())
        return left

    def _factor(self):
        if self._accept("-"):
            return Negation(self._factor())
        if self._accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if word := self._accept("max", "min"):
            return self._extreme(word)
        if self._accept("count"):
            return self._count()
        if self._at_name():
            node = Name(self._peek(), self._column())
            self._advance()
            self.names.append(node)
            return node
        if self._peek().isdigit() and self.tokens[self.position + 1][0] != "d":
            value = self.number()
            return Constant(lambda: Distribution.constant(value))
        return self._pool_sum()

    def _extreme(self, word):
        self.expect("(")
        operands = [self.expression()]
        self.expect(",")
        operands.append(self.expression())
        while self._accept(","):
            operands.append(self.expression())
        self.expect(")")
        return Extreme(word, operands)

    def _count(self):
        self.expect("(")
        pool = self._pool()
        comparison = self.expect(*COMPARISONS)
        limit = self.number()
        self.expect(")")
        return Constant(
            lambda: count_of_dice(pool.die(), pool.count, comparison, limit))

    def _pool_sum(self):
        pool = self._pool()
        if not self._accept("keep"):
            return Constant(lambda: sum_of_dice(pool.die(), pool.count))
        keep_high = self.expect("high", "low") == "high"
        kept = self.number(1, pool.count)
        return Constant(
            lambda: sum_of_kept_dice(pool.die(), pool.count, kept, keep_high))

    def _pool(self):
        count = self.number(1, 12) if self._peek().isdigit() else 1
        self.expect("d")
        if self._peek() == "{":
            faces = self._faces()
        elif self._peek().isdigit():
            sides = self.number(2, 20)
            # A bad number is reported later; do not build a huge die for it.
            faces = tuple(range(1, sides + 1)) if 2 <= sides <= 20 else ()
        else:
            self._unexpected()
        reroll = self.number() if self._accept("reroll") else None
        explode = self._accept("explode") is not None
        return Pool(count, faces, reroll, explode)

    def _faces(self):
        column = self._column()
        self.expect("{")
        faces = [self.number(0, 99)]
        while self._accept(","):
            faces.append(self.number(0, 99))
        self.expect("}")
        if not 2 <= len(faces) <= 10:
            self._problem(column, "a die has 2 to 10 faces")
        return tuple(faces)

    def condition(self):
        left = self._conjunction()
        while self._accept("or"):
            left = Or(left, self._conjunction())
        return left

    def _conjunction(self):
        left = self._simple_condition()
        while self._accept("and"):
            left = And(left, self._simple_condition())
        return left

    def _simple_condition(self):
        if self._accept("not"):
            return Not(self._simple_condition())
        if self._accept("["):
            inner = self.condition()
            self.expect("]")
            return inner
        left = self._sum()
        comparison = self.expect(*COMPARISONS)
        return Comparison(comparison, left, self._sum())


# --- Evaluation of whole commands --------------------------------------------


def shared_combinations(shared):
    """Return pairs (chance, values by name) for the names after "with"."""
    combinations = [(Fraction(1), {})]
    for name, expression in shared:
        extended = []
        for chance, values in combinations:
            result = expression.evaluate(values)
            for value in result.values:
                extended.append((chance * result.chance(value), {**values, name: value}))
            if len(extended) > MAX_COMBINATIONS:
                raise DiceError("too many values")
        combinations = extended
    return combinations


def evaluate_cases(tail, *nodes):
    """Evaluate the nodes in all cases of the shared names.

    Returns a list of (chance, results of the nodes), where the chances are
    those under the condition of the tail and cases without a chance are left
    out.
    """
    cases = []
    for chance, values in shared_combinations(tail.shared):
        if tail.condition:
            chance *= tail.condition.evaluate(values)
        results = [node.evaluate(values) for node in nodes]
        if chance:
            cases.append((chance, results))
    total = sum(chance for chance, _ in cases)
    return [(chance / total, results) for chance, results in cases]


def require_cases(cases):
    if not cases:
        raise DiceError("the condition never holds")
    return cases


def whole_distribution(tail, expression):
    cases = require_cases(evaluate_cases(tail, expression))
    return Distribution.mixture([(chance, result) for chance, (result,) in cases])


# --- Commands ----------------------------------------------------------------


def percentage(chance):
    hundredths = (20000 * chance.numerator + chance.denominator) // (
        2 * chance.denominator)
    return f"{hundredths // 100}.{hundredths % 100:02d}"


def format_chance(chance):
    return f"{percentage(chance)}% {chance}"


class Calculator:
    """Remembers the defined names and carries out the commands."""

    def __init__(self):
        self.definitions = {}
        self.commands = {
            "define": self.define,
            "show": self.show,
            "stats": self.stats,
            "chance": self.chance,
            "versus": self.versus,
            "target": self.target,
        }

    def execute(self, line):
        """Carry out one command and return its output lines."""
        word = line.split()[0]
        if word not in self.commands:
            raise DiceError(f"unknown command {word}")
        start = line.index(word) + len(word)
        return self.commands[word](Parser(line, start, self.definitions))

    def define(self, parser):
        name = parser.new_name()
        parser.expect("=")
        expression = parser.expression()
        self.definitions[name] = whole_distribution(parser.tail(), expression)
        return []

    def show(self, parser):
        expression = parser.expression()
        result = whole_distribution(parser.tail(), expression)
        width = max(len(str(value)) for value in result.values)
        lines = []
        for value in result.values:
            chance = result.chance(value)
            lines.append(f"{value:>{width}}: {percentage(chance):>6}% {chance}")
        return lines

    def stats(self, parser):
        expression = parser.expression()
        result = whole_distribution(parser.tail(), expression)
        items = result.weights.items()
        mean = Fraction(sum(value * weight for value, weight in items), result.total)
        mean_square = Fraction(
            sum(value * value * weight for value, weight in items), result.total)
        median = next(
            value for value in result.values
            if 2 * result.weight_up_to(value) >= result.total)
        greatest = max(result.weights.values())
        likely = " ".join(
            str(value) for value in result.values if result.weights[value] == greatest)
        return [
            f"from {result.values[0]} to {result.values[-1]}, mean {mean}, "
            f"variance {mean_square - mean * mean}, median {median}, "
            f"most likely {likely}"
        ]

    def chance(self, parser):
        condition = parser.condition()
        cases = require_cases(evaluate_cases(parser.tail(), condition))
        return [format_chance(sum(chance * holds for chance, (holds,) in cases))]

    def versus(self, parser):
        first = parser.expression()
        parser.expect(",")
        second = parser.expression()
        cases = require_cases(evaluate_cases(parser.tail(), first, second))
        less = equal = greater = Fraction(0)
        for chance, (one, other) in cases:
            case_less, case_equal, case_greater = one.compared(other)
            less += chance * case_less
            equal += chance * case_equal
            greater += chance * case_greater
        return [
            f"first {format_chance(greater)}, second {format_chance(less)}, "
            f"equal {format_chance(equal)}"
        ]

    def target(self, parser):
        percent = parser.number(1, 100)
        expression = parser.expression()
        result = whole_distribution(parser.tail(), expression)
        for value in reversed(result.values):
            chance = Fraction(result.total - result.weight_below(value), result.total)
            if chance * 100 >= percent:
                return [f"{value} or more: {format_chance(chance)}"]
        raise AssertionError("the lowest value or more is always reached")


def main():
    sys.setrecursionlimit(20_000)  # expressions can be nested deeply
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)  # exact chances can have many digits
    calculator = Calculator()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        try:
            output = calculator.execute(line)
        except DiceError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
