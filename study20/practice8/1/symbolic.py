"""Symbolic algebra on small expressions written in postfix notation.

Commands, one per line:

    def NAME POSTFIX...      build an expression, e.g. ``def f x 2 ^ 3 *``
    show NAME                print the expression in ordinary notation
    diff NAME VAR [AS]       differentiate, optionally storing the result
    eval NAME VAR=VALUE...   evaluate exactly with rational numbers
    same NAME NAME           compare two expressions structurally
"""

import sys
from abc import ABC, abstractmethod
from fractions import Fraction


class AlgebraError(Exception):
    """Raised for malformed input or impossible arithmetic."""


class Expr(ABC):
    """Immutable expression node.

    The operator methods build simplified trees, so the rest of the program
    can write ordinary arithmetic on expressions.
    """

    precedence = 10

    @property
    def children(self):
        """The direct subexpressions, as a tuple; leaves have none."""
        return ()

    @abstractmethod
    def diff(self, variable):
        """Return the derivative with respect to the named variable."""

    @abstractmethod
    def evaluate(self, env):
        """Return the value as a Fraction."""

    @property
    def size(self):
        return 1 + sum(child.size for child in self.children)

    @property
    def variables(self):
        names = set()
        for child in self.children:
            names |= child.variables
        return names

    def wrapped(self, minimum):
        """Text of this node, in parentheses if it binds too loosely."""
        text = str(self)
        return f"({text})" if self.precedence < minimum else text

    def __add__(self, other):
        if self == ZERO:
            return other
        if other == ZERO:
            return self
        if isinstance(self, Const) and isinstance(other, Const):
            return Const(self.value + other.value)
        if self == other:
            return TWO * self
        return Sum(self, other)

    def __neg__(self):
        return Const(-1) * self

    def __sub__(self, other):
        return ZERO if self == other else self + -other

    def __mul__(self, other):
        if ZERO in (self, other):
            return ZERO
        if self == ONE:
            return other
        if other == ONE:
            return self
        if isinstance(other, Const):
            if isinstance(self, Const):
                return Const(self.value * other.value)
            return other * self
        if isinstance(self, Const) and isinstance(other, Product):
            if isinstance(other.left, Const):
                return (self * other.left) * other.right
        return Product(self, other)

    def __truediv__(self, other):
        return self * other ** -1

    def __pow__(self, exponent):
        if exponent == 0:
            return ONE
        if exponent == 1:
            return self
        if isinstance(self, Const):
            if self.value == 0 and exponent < 0:
                raise AlgebraError("division by zero")
            return Const(self.value ** exponent)
        if isinstance(self, Power):
            return self.base ** (self.exponent * exponent)
        return Power(self, exponent)

    def __eq__(self, other):
        if not isinstance(other, Expr):
            return NotImplemented
        return type(self) is type(other) and self._key() == other._key()

    def __hash__(self):
        return hash((type(self).__name__, self._key()))

    def _key(self):
        return self.children


class Const(Expr):
    def __init__(self, value):
        self._value = Fraction(value)

    @property
    def value(self):
        return self._value

    @property
    def precedence(self):
        is_plain = self._value >= 0 and self._value.denominator == 1
        return 10 if is_plain else 2

    def diff(self, variable):
        return ZERO

    def evaluate(self, env):
        return self._value

    def _key(self):
        return self._value

    def __str__(self):
        return str(self._value)


class Var(Expr):
    def __init__(self, name):
        self.name = name

    @property
    def variables(self):
        return {self.name}

    def diff(self, variable):
        return ONE if self.name == variable else ZERO

    def evaluate(self, env):
        try:
            return env[self.name]
        except KeyError:
            raise AlgebraError(f"no value given for {self.name}") from None

    def _key(self):
        return self.name

    def __str__(self):
        return self.name


class Binary(Expr):
    """Shared plumbing for nodes with a left and a right operand."""

    def __init__(self, left, right):
        self.left = left
        self.right = right

    @property
    def children(self):
        return (self.left, self.right)


class Sum(Binary):
    precedence = 1

    def diff(self, variable):
        return self.left.diff(variable) + self.right.diff(variable)

    def evaluate(self, env):
        return self.left.evaluate(env) + self.right.evaluate(env)

    def __str__(self):
        right = str(self.right)
        if right.startswith("-"):
            return f"{self.left} - {right[1:]}"
        return f"{self.left} + {right}"


class Product(Binary):
    precedence = 2

    def diff(self, variable):
        d_left, d_right = self.left.diff(variable), self.right.diff(variable)
        return d_left * self.right + self.left * d_right

    def evaluate(self, env):
        return self.left.evaluate(env) * self.right.evaluate(env)

    def __str__(self):
        if self.left == Const(-1):
            return f"-{self.right.wrapped(3)}"
        return f"{self.left.wrapped(2)}*{self.right.wrapped(3)}"


class Power(Expr):
    precedence = 3

    def __init__(self, base, exponent):
        self.base = base
        self.exponent = exponent

    @property
    def children(self):
        return (self.base,)

    def diff(self, variable):
        outer = Const(self.exponent) * self.base ** (self.exponent - 1)
        return outer * self.base.diff(variable)

    def evaluate(self, env):
        base = self.base.evaluate(env)
        if base == 0 and self.exponent < 0:
            raise AlgebraError("division by zero")
        return base ** self.exponent

    def _key(self):
        return (self.base, self.exponent)

    def __str__(self):
        return f"{self.base.wrapped(4)}^{self.exponent}"


ZERO = Const(0)
ONE = Const(1)
TWO = Const(2)


def parse_number(text):
    try:
        return Fraction(text)
    except (ValueError, ZeroDivisionError):
        raise AlgebraError(f"bad number {text!r}") from None


def raise_to(base, exponent):
    if not isinstance(exponent, Const) or exponent.value.denominator != 1:
        raise AlgebraError("exponent must be a whole number")
    if abs(exponent.value) > 50:
        raise AlgebraError("exponent is too large")
    return base ** int(exponent.value)


OPERATORS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a / b,
    "^": raise_to,
}


class Workspace:
    """Named expressions plus the commands that work on them."""

    def __init__(self):
        self._expressions = {}
        self.commands_run = 0

    def __getitem__(self, name):
        if name not in self._expressions:
            raise AlgebraError(f"{name} is not defined")
        return self._expressions[name]

    def build(self, words):
        stack = []
        for word in words:
            if word in OPERATORS:
                if len(stack) < 2:
                    raise AlgebraError(f"operator {word} needs two operands")
                right = stack.pop()
                stack.append(OPERATORS[word](stack.pop(), right))
            elif word in self._expressions:
                stack.append(self._expressions[word])
            elif word.isalpha():
                stack.append(Var(word))
            else:
                stack.append(Const(parse_number(word)))
        if len(stack) != 1:
            raise AlgebraError(f"expected one result, got {len(stack)}")
        return stack[0]

    def execute(self, words):
        """Run one command and return the line to print."""
        match words:
            case ["def", name, *postfix]:
                self._expressions[name] = self.build(postfix)
                return f"{name} = {self[name]}"
            case ["show", name]:
                expr = self[name]
                names = ", ".join(sorted(expr.variables)) or "none"
                return f"{name}: {expr} [size {expr.size}, variables {names}]"
            case ["diff", name, variable, *rest] if len(rest) <= 1:
                result = self[name].diff(variable)
                for target in rest:
                    self._expressions[target] = result
                return f"d{name}/d{variable} = {result}"
            case ["eval", name, *bindings]:
                return f"{name} -> {self[name].evaluate(parse_env(bindings))}"
            case ["same", first, second]:
                answer = "yes" if self[first] == self[second] else "no"
                return f"{first} == {second}: {answer}"
        raise AlgebraError(f"cannot understand {' '.join(words)!r}")


def parse_env(bindings):
    env = {}
    for binding in bindings:
        name, separator, value = binding.partition("=")
        if not separator:
            raise AlgebraError(f"expected VAR=VALUE, got {binding!r}")
        env[name] = parse_number(value)
    return env


def main():
    workspace = Workspace()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words:
            continue
        try:
            print(workspace.execute(words))
            workspace.commands_run += 1
        except AlgebraError as error:
            print(f"error: {error}")
    print(f"{workspace.commands_run} commands succeeded")


if __name__ == "__main__":
    main()
