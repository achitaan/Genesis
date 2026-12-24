"""Dice notation calculator with exact probabilities.

Input, one command per line ('#' starts a comment):

    let NAME = EXPR       define a named roll (evaluated afresh at each use)
    stats EXPR            range, mean, standard deviation and most likely totals
    dist EXPR             table of every total with its exact chance
    odds EXPR OP EXPR     chance that a comparison holds; OP is < <= = != >= >
    seed N                restart the roller's number sequence
    roll [N x] EXPR       roll the dice, showing each die

Dice are written NdS, dS, Nd% or NdF, followed by any of

    rK      reroll a die once if it shows K or less
    !       a die showing its highest face is rolled again and added (max 3 times)
    khK klK dhK dlK       keep or drop the K highest or lowest dice

Expressions also have + - * / (rounding down), brackets, min(a, b) and max(a, b).
"""

import math
import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from fractions import Fraction

MAX_DICE = 60
MAX_SIDES = 1000
MAX_EXPLOSIONS = 3
MAX_OUTCOMES = 20_000
MAX_NESTING = 40
BAR_WIDTH = 30

Dist = dict[int, Fraction]


class DiceError(Exception):
    """A problem with the user's input, reported against its line."""


# --- expression tree ---------------------------------------------------------


@dataclass(frozen=True)
class Number:
    value: int


@dataclass(frozen=True)
class Name:
    text: str


@dataclass(frozen=True)
class Dice:
    count: int
    low: int
    high: int
    reroll: int | None = None
    explode: bool = False
    keep: int | None = None
    keep_high: bool = True

    @property
    def kept(self) -> int:
        return self.count if self.keep is None else self.keep


@dataclass(frozen=True)
class Binary:
    op: str
    left: "Expr"
    right: "Expr"


Expr = Number | Name | Dice | Binary


def divide(a: int, b: int) -> int:
    if b == 0:
        raise DiceError("division by zero is possible")
    return a // b


OPERATIONS: dict[str, Callable[[int, int], int]] = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": divide,
    "min": min,
    "max": max,
}

COMPARISONS: dict[str, Callable[[int, int], bool]] = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    "=": lambda a, b: a == b,
    "!=": lambda a, b: a != b,
    ">=": lambda a, b: a >= b,
    ">": lambda a, b: a > b,
}


# --- parsing -----------------------------------------------------------------

DICE_RE = re.compile(r"(\d*)d(\d+|%|F)((?:r\d+|!|[kd][hl]\d+)*)(?![A-Za-z0-9_])")
SUFFIX_RE = re.compile(r"r\d+|!|[kd][hl]\d+")
TOKEN_RE = re.compile(
    rf"\s*(?:(?P<dice>{DICE_RE.pattern})|(?P<number>\d+)(?![A-Za-z_])"
    r"|(?P<name>[A-Za-z_]\w*)|(?P<op>[-+*/(),]))"
)
NAME_RE = re.compile(r"[A-Za-z_]\w*")


def tokenize(text: str) -> list[tuple[str, str]]:
    tokens = []
    position = 0
    text = text.rstrip()
    while position < len(text):
        found = TOKEN_RE.match(text, position)
        if found is None:
            raise DiceError(f"cannot read '{text[position:].split()[0]}'")
        kind = found.lastgroup
        assert kind is not None
        tokens.append((kind, found[kind]))
        position = found.end()
    return tokens


def parse_dice(text: str) -> Dice:
    """Turn one dice token such as '4d6r1!dl1' into a Dice node."""
    found = DICE_RE.fullmatch(text)
    assert found is not None
    count = int(found[1] or 1)
    match found[2]:
        case "%":
            low, high = 1, 100
        case "F":
            low, high = -1, 1
        case digits:
            low, high = 1, int(digits)
    if not 1 <= count <= MAX_DICE:
        raise DiceError(f"number of dice must be 1 to {MAX_DICE} in '{text}'")
    if not low < high <= MAX_SIDES:
        raise DiceError(f"a die needs 2 to {MAX_SIDES} sides in '{text}'")

    reroll: int | None = None
    keep: int | None = None
    explode = False
    keep_high = True
    for suffix in SUFFIX_RE.findall(found[3]):
        if suffix == "!":
            explode = True
        elif suffix[0] == "r":
            reroll = int(suffix[1:])
            if reroll >= high:
                raise DiceError(f"'{suffix}' would reroll every face in '{text}'")
        elif keep is not None:
            raise DiceError(f"only one keep or drop is allowed in '{text}'")
        else:
            amount = int(suffix[2:])
            keep = amount if suffix[0] == "k" else count - amount
            keep_high = suffix[:2] in ("kh", "dl")
            if not 1 <= keep <= count:
                raise DiceError(f"'{suffix}' does not fit {count} dice in '{text}'")
    return Dice(count, low, high, reroll, explode, keep, keep_high)


class Parser:
    """Recursive descent parser over the token list of one expression."""

    def __init__(self, text: str) -> None:
        self.tokens = tokenize(text)
        self.index = 0
        self.depth = 0

    def parse(self) -> Expr:
        expr = self.sum()
        if self.index < len(self.tokens):
            raise DiceError(f"unexpected '{self.tokens[self.index][1]}'")
        return expr

    def accept(self, *operators: str) -> str | None:
        if self.index < len(self.tokens):
            kind, text = self.tokens[self.index]
            if kind == "op" and text in operators:
                self.index += 1
                return text
        return None

    def expect(self, operator: str) -> None:
        if self.accept(operator) is None:
            raise DiceError(f"expected '{operator}'")

    def sum(self) -> Expr:
        left = self.product()
        while op := self.accept("+", "-"):
            left = Binary(op, left, self.product())
        return left

    def product(self) -> Expr:
        left = self.factor()
        while op := self.accept("*", "/"):
            left = Binary(op, left, self.factor())
        return left

    def factor(self) -> Expr:
        self.depth += 1
        if self.depth > MAX_NESTING:
            raise DiceError("expression is nested too deeply")
        try:
            if self.accept("-"):
                return Binary("-", Number(0), self.factor())
            if self.accept("("):
                inner = self.sum()
                self.expect(")")
                return inner
            return self.atom()
        finally:
            self.depth -= 1

    def atom(self) -> Expr:
        if self.index == len(self.tokens):
            raise DiceError("expression is incomplete")
        kind, text = self.tokens[self.index]
        self.index += 1
        match kind:
            case "number":
                return Number(int(text))
            case "dice":
                return parse_dice(text)
            case "name" if text in ("min", "max"):
                self.expect("(")
                left = self.sum()
                self.expect(",")
                right = self.sum()
                self.expect(")")
                return Binary(text, left, right)
            case "name":
                return Name(text)
        raise DiceError(f"unexpected '{text}'")


# --- exact distributions -----------------------------------------------------


def one_die(dice: Dice) -> Dist:
    """Distribution of a single die after rerolls and explosions."""
    faces = range(dice.low, dice.high + 1)
    chance = Fraction(1, len(faces))
    base = {face: chance for face in faces}
    if dice.reroll is not None:
        rerolled = chance * sum(1 for face in faces if face <= dice.reroll)
        base = {
            face: rerolled * chance + (chance if face > dice.reroll else 0)
            for face in faces
        }
    if not dice.explode:
        return base
    result = base
    for _ in range(MAX_EXPLOSIONS):
        extended = {face: p for face, p in base.items() if face != dice.high}
        for extra, p in result.items():
            total = dice.high + extra
            extended[total] = extended.get(total, Fraction(0)) + base[dice.high] * p
        result = extended
    return result


def pool(dice: Dice) -> Dist:
    """Distribution of the sum of the kept dice.

    Faces are handled from the end that is kept. Each state is the number of
    dice placed so far and their kept total; a face takes any number of the
    remaining dice, which can be chosen in C(remaining, taken) ways.
    """
    states: dict[tuple[int, int], Fraction] = {(0, 0): Fraction(1)}
    for face, chance in sorted(one_die(dice).items(), reverse=dice.keep_high):
        following: dict[tuple[int, int], Fraction] = defaultdict(Fraction)
        for (placed, total), weight in states.items():
            remaining = dice.count - placed
            for taken in range(remaining + 1):
                counted = min(taken, max(0, dice.kept - placed))
                ways = math.comb(remaining, taken) * chance**taken
                following[placed + taken, total + counted * face] += weight * ways
        if len(following) > MAX_OUTCOMES:
            raise DiceError("too many outcomes to work out exactly")
        states = following
    return {total: p for (placed, total), p in states.items() if placed == dice.count}


def convolve(dice: Dice) -> Dist:
    """Sum of all dice, by adding one die at a time."""
    die = one_die(dice)
    if len(die) * dice.count > MAX_OUTCOMES:
        raise DiceError("too many outcomes to work out exactly")
    total: Dist = {0: Fraction(1)}
    for _ in range(dice.count):
        total = combine(total, die, OPERATIONS["+"])
    return total


def combine(left: Dist, right: Dist, operation: Callable[[int, int], int]) -> Dist:
    if len(left) * len(right) > MAX_OUTCOMES * 50:
        raise DiceError("too many outcomes to work out exactly")
    result: Dist = defaultdict(Fraction)
    for a, p in left.items():
        for b, q in right.items():
            result[operation(a, b)] += p * q
    return dict(result)


# --- rolling -----------------------------------------------------------------


class Roller:
    """Small linear congruential generator, so results never vary by platform."""

    def __init__(self, seed: int) -> None:
        self.state = seed % 2**32

    def between(self, low: int, high: int) -> int:
        self.state = (self.state * 1_664_525 + 1_013_904_223) % 2**32
        return low + (self.state >> 8) % (high - low + 1)

    def die(self, dice: Dice) -> int:
        face = self.between(dice.low, dice.high)
        if dice.reroll is not None and face <= dice.reroll:
            face = self.between(dice.low, dice.high)
        total = face
        for _ in range(MAX_EXPLOSIONS):
            if not dice.explode or face != dice.high:
                break
            face = self.between(dice.low, dice.high)
            total += face
        return total

    def pool(self, dice: Dice) -> tuple[int, str]:
        """Roll a pool; dropped dice are shown in brackets."""
        rolls = [self.die(dice) for _ in range(dice.count)]
        ranking = sorted(range(dice.count), key=lambda i: rolls[i], reverse=dice.keep_high)
        kept = set(ranking[: dice.kept])
        shown = (str(roll) if i in kept else f"({roll})" for i, roll in enumerate(rolls))
        return sum(rolls[i] for i in kept), f"[{' '.join(shown)}]"


# --- the session -------------------------------------------------------------


class Session:
    def __init__(self) -> None:
        self.names: dict[str, Expr] = {}
        self.roller = Roller(1)

    def execute(self, line: str) -> Iterator[str]:
        command, _, rest = line.partition(" ")
        rest = rest.strip()
        match command:
            case "let":
                self.define(rest)
            case "seed":
                if not rest.isdecimal():
                    raise DiceError("seed needs a whole number")
                self.roller = Roller(int(rest))
            case "stats":
                yield from self.stats(rest)
            case "dist":
                yield from self.table(rest)
            case "odds":
                yield self.odds(rest)
            case "roll":
                yield from self.roll(rest)
            case _:
                raise DiceError(f"unknown command '{command}'")

    def parse(self, text: str) -> Expr:
        expr = Parser(text).parse()
        self.check_names(expr)
        return expr

    def check_names(self, expr: Expr) -> None:
        match expr:
            case Name(text) if text not in self.names:
                raise DiceError(f"'{text}' is not defined")
            case Binary(_, left, right):
                self.check_names(left)
                self.check_names(right)

    def define(self, text: str) -> None:
        name, equals, body = text.partition("=")
        name = name.strip()
        if not equals or not NAME_RE.fullmatch(name):
            raise DiceError("expected 'let NAME = EXPR'")
        if name in ("min", "max") or DICE_RE.fullmatch(name):
            raise DiceError(f"'{name}' cannot be used as a name")
        # Names are checked before the definition exists, so cycles cannot arise.
        if name in self.names:
            raise DiceError(f"'{name}' is already defined")
        self.names[name] = self.parse(body)

    def distribution(self, expr: Expr) -> Dist:
        match expr:
            case Number(value):
                return {value: Fraction(1)}
            case Name(text):
                return self.distribution(self.names[text])
            case Dice(keep=None):
                return convolve(expr)
            case Dice():
                return pool(expr)
            case Binary(op, left, right):
                a, b = self.distribution(left), self.distribution(right)
                return combine(a, b, OPERATIONS[op])

    def stats(self, text: str) -> Iterator[str]:
        dist = self.distribution(self.parse(text))
        mean = sum((v * p for v, p in dist.items()), Fraction(0))
        variance = sum((v * v * p for v, p in dist.items()), Fraction(0)) - mean**2
        best = max(dist.values())
        modes = sorted(v for v, p in dist.items() if p == best)
        yield text
        yield f"  range {min(dist)} to {max(dist)}"
        yield f"  mean {float(mean):.3f}, deviation {math.sqrt(variance):.3f}"
        listed = [*map(str, modes[:4]), *(["..."] if len(modes) > 4 else [])]
        yield f"  most likely {', '.join(listed)} at {float(best):.2%}"

    def table(self, text: str) -> Iterator[str]:
        dist = self.distribution(self.parse(text))
        if len(dist) > 40:
            raise DiceError(f"{len(dist)} different totals are too many for a table")
        best = max(dist.values())
        yield text
        for value, chance in sorted(dist.items()):
            bar = "#" * round(BAR_WIDTH * chance / best)
            yield f"  {value:>5} {float(chance):>8.3%} {bar}".rstrip()

    def odds(self, text: str) -> str:
        parts = re.split(r"(<=|>=|!=|<|>|=)", text)
        if len(parts) != 3:
            raise DiceError("odds needs exactly one comparison")
        left, op, right = parts
        holds = COMPARISONS[op]
        outcome = combine(
            self.distribution(self.parse(left)),
            self.distribution(self.parse(right)),
            lambda a, b: int(holds(a, b)),
        )
        chance = outcome.get(1, Fraction(0))
        exact = f" = {chance}" if chance.denominator < 100_000 else ""
        return f"{text}: {float(chance):.3%}{exact}"

    def roll(self, text: str) -> Iterator[str]:
        times = 1
        if repeated := re.match(r"(\d+)\s*x\s+", text):
            times = int(repeated[1])
            text = text[repeated.end() :]
        if not 1 <= times <= 20:
            raise DiceError("can only repeat a roll 1 to 20 times")
        expr = self.parse(text)
        for _ in range(times):
            total, shown = self.evaluate(expr)
            yield f"{text}: {shown} = {total}"

    def evaluate(self, expr: Expr) -> tuple[int, str]:
        """Roll an expression once, returning its total and the dice seen."""
        match expr:
            case Number(value):
                return value, str(value)
            case Name(text):
                total, shown = self.evaluate(self.names[text])
                return total, f"{text}{{{shown}}}"
            case Dice():
                return self.roller.pool(expr)
            case Binary(op, left, right):
                a, shown_a = self.evaluate(left)
                b, shown_b = self.evaluate(right)
                total = OPERATIONS[op](a, b)
                if op in ("min", "max"):
                    return total, f"{op}({shown_a}, {shown_b})"
                return total, f"({shown_a} {op} {shown_b})"


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            for output in session.execute(line):
                print(output)
        except DiceError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
