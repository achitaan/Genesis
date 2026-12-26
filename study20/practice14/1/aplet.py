"""Aplet: a small array language in the spirit of APL, typed in ASCII.

Every value is an array of numbers.  Functions take one or two arguments and
there is no precedence: the right argument of a function is everything to its
right, so 2 * 3 + 4 is 14.  Each input line is a statement.

    x <- 3 4 rho iota 12     assign (rho shapes, iota counts from 1)
    +/ x    +\\ x             reduce and scan along the last axis
    a o.* b                  outer product, a table of all pairs
    x[2;1 3]                 index, an empty place means everything
    mean <- {(+/ w) % rho w}    a function of w (right) and a (left)
    fact <- {w <= 1 : 1 ; w * self w - 1}    guards, and recursion by self

Negative literals are written _5.  '#' starts a comment.
"""

import math
import operator
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass
from functools import reduce
from itertools import accumulate, product

Number = int | float
MAX_ITEMS = 100_000
MAX_BITS = 2048
MAX_DIGITS = 300
MAX_CALLS = 200


class ApletError(Exception):
    """Any mistake in the program that is being run."""


@dataclass(frozen=True)
class Array:
    shape: tuple[int, ...]
    items: tuple[Number, ...]

    @property
    def rank(self) -> int:
        return len(self.shape)

    def rows(self) -> list[tuple[Number, ...]]:
        """The items cut along the last axis; a scalar is one row."""
        width = self.shape[-1] if self.shape else 1
        count = math.prod(self.shape[:-1])
        return [self.items[i * width:(i + 1) * width] for i in range(count)]


Function = Callable[[Array | None, Array], Array]


def scalar(value: Number) -> Array:
    return Array((), (value,))


def vector(values) -> Array:
    items = tuple(values)
    return Array((len(items),), items)


def as_count(value: Number) -> int:
    if value != int(value):
        raise ApletError(f"{format_number(value)} is not a whole number")
    return int(value)


# --------------------------------------------------- functions on single items


def divide(a: Number, b: Number) -> Number:
    if b == 0:
        raise ApletError("division by zero")
    if isinstance(a, int) and isinstance(b, int) and a % b == 0:
        return a // b
    return a / b


def power(a: Number, b: Number) -> Number:
    if a == 0 and b < 0:
        raise ApletError("division by zero")
    if a < 0 and b != int(b):
        raise ApletError("fractional power of a negative number")
    if isinstance(a, int) and isinstance(b, int) and abs(b) * a.bit_length() > 2 * MAX_BITS:
        raise ApletError("number too large")
    return a ** b


def residue(a: Number, b: Number) -> Number:
    """APL order: 3 | 7 is 1."""
    return b % a if a else b


SCALAR_DYADIC: dict[str, Callable[[Number, Number], Number]] = {
    "+": operator.add,
    "-": operator.sub,
    "*": operator.mul,
    "%": divide,
    "^": power,
    "|": residue,
    "max": max,
    "min": min,
    "<": lambda a, b: int(a < b),
    "<=": lambda a, b: int(a <= b),
    "=": lambda a, b: int(a == b),
    "~=": lambda a, b: int(a != b),
    ">=": lambda a, b: int(a >= b),
    ">": lambda a, b: int(a > b),
}

SCALAR_MONADIC: dict[str, Callable[[Number], Number]] = {
    "+": lambda x: x,
    "-": operator.neg,
    "*": lambda x: (x > 0) - (x < 0),
    "%": lambda x: divide(1, x),
    "|": abs,
    "~": lambda x: int(x == 0),
    "max": math.ceil,
    "min": math.floor,
}


def checked(value: Number) -> Number:
    """Keep numbers printable: no huge integers and no infinities."""
    if isinstance(value, int):
        if value.bit_length() > MAX_BITS:
            raise ApletError("number too large")
    elif not math.isfinite(value):
        raise ApletError("number too large")
    return value


def spread(name: str, left: Array, right: Array) -> Array:
    """Apply a scalar function item by item; single items are repeated."""
    function = SCALAR_DYADIC[name]
    if left.shape == right.shape:
        shape, pairs = left.shape, zip(left.items, right.items)
    elif len(left.items) == 1 and left.rank <= right.rank:
        shape, pairs = right.shape, ((left.items[0], b) for b in right.items)
    elif len(right.items) == 1:
        shape, pairs = left.shape, ((a, right.items[0]) for a in left.items)
    else:
        raise ApletError(f"shapes {describe(left)} and {describe(right)} do not fit {name}")
    return Array(shape, tuple(checked(function(a, b)) for a, b in pairs))


# --------------------------------------------------- functions on whole arrays


def describe(array: Array) -> str:
    return "x".join(map(str, array.shape)) or "scalar"


def iota(right: Array) -> Array:
    if len(right.items) != 1:
        raise ApletError("iota needs a single number")
    count = as_count(right.items[0])
    if not 0 <= count <= MAX_ITEMS:
        raise ApletError(f"iota cannot count to {count}")
    return vector(range(1, count + 1))


def reshape(left: Array, right: Array) -> Array:
    shape = tuple(as_count(n) for n in left.items)
    if any(n < 0 for n in shape) or math.prod(shape) > MAX_ITEMS:
        raise ApletError("impossible shape")
    size = math.prod(shape)
    if size and not right.items:
        raise ApletError("cannot fill a shape from nothing")
    repeats = size // len(right.items) + 1 if size else 0
    return Array(shape, (right.items * repeats)[:size])


def catenate(left: Array, right: Array) -> Array:
    """Join along the last axis."""
    if left.rank <= 1 and right.rank <= 1:
        return vector(left.items + right.items)
    if left.shape[:-1] != right.shape[:-1] or left.rank != right.rank:
        raise ApletError(f"cannot join shapes {describe(left)} and {describe(right)}")
    rows = [a + b for a, b in zip(left.rows(), right.rows())]
    shape = (*left.shape[:-1], left.shape[-1] + right.shape[-1])
    return Array(shape, tuple(x for row in rows for x in row))


def transpose(right: Array) -> Array:
    if right.rank < 2:
        return right
    if right.rank > 2:
        raise ApletError("flip works on tables only")
    items = tuple(x for column in zip(*right.rows()) for x in column)
    return Array(right.shape[::-1], items)


def compress(left: Array, right: Array) -> Array:
    """Repeat each item of the vector as often as the left side says."""
    counts = [as_count(n) for n in left.items]
    if right.rank > 1 or len(counts) != len(right.items):
        raise ApletError("pick needs two vectors of the same length")
    if any(n < 0 for n in counts) or sum(counts) > MAX_ITEMS:
        raise ApletError("bad counts for pick")
    return vector(x for n, x in zip(counts, right.items) for _ in range(n))


def grade(right: Array) -> Array:
    """The order of positions which sorts the vector."""
    if right.rank > 1:
        raise ApletError("grade needs a vector")
    return vector(sorted(range(1, len(right.items) + 1), key=lambda i: right.items[i - 1]))


ARRAY_MONADIC: dict[str, Callable[[Array], Array]] = {
    "iota": iota,
    "rho": lambda x: vector(x.shape),
    ",": lambda x: vector(x.items),
    "flip": transpose,
    "grade": grade,
}

ARRAY_DYADIC: dict[str, Callable[[Array, Array], Array]] = {
    "rho": reshape,
    ",": catenate,
    "pick": compress,
    "in": lambda a, b: Array(a.shape, tuple(int(x in b.items) for x in a.items)),
}

PRIMITIVES = SCALAR_DYADIC.keys() | SCALAR_MONADIC.keys() | ARRAY_MONADIC.keys() | ARRAY_DYADIC.keys()


def primitive(name: str) -> Function:
    def call(left: Array | None, right: Array) -> Array:
        if left is None:
            if name in SCALAR_MONADIC:
                function = SCALAR_MONADIC[name]
                return Array(right.shape, tuple(checked(function(x)) for x in right.items))
            if name in ARRAY_MONADIC:
                return ARRAY_MONADIC[name](right)
            raise ApletError(f"{name} needs a left argument")
        if name in SCALAR_DYADIC:
            return spread(name, left, right)
        if name in ARRAY_DYADIC:
            return ARRAY_DYADIC[name](left, right)
        raise ApletError(f"{name} takes no left argument")

    return call


# ------------------------------------------------- operators build functions


def reducer(function: Function) -> Function:
    def call(left: Array | None, right: Array) -> Array:
        if left is not None:
            raise ApletError("a reduction takes no left argument")
        if not right.items:
            raise ApletError("cannot reduce an empty array")
        # APL reduces from the right: -/ 1 2 3 is 1 - (2 - 3).
        results = [
            reduce(lambda acc, x: function(scalar(x), acc), row[-2::-1], scalar(row[-1]))
            for row in right.rows()
        ]
        return Array(right.shape[:-1], tuple(single(r) for r in results))

    return call


def scanner(function: Function) -> Function:
    """Running totals; unlike APL these are always taken from the left."""

    def call(left: Array | None, right: Array) -> Array:
        if left is not None:
            raise ApletError("a scan takes no left argument")
        items = [
            x
            for row in right.rows()
            for x in accumulate(row, lambda a, b: single(function(scalar(a), scalar(b))))
        ]
        return Array(right.shape, tuple(items))

    return call


def outer(function: Function) -> Function:
    def call(left: Array | None, right: Array) -> Array:
        if left is None:
            raise ApletError("an outer product needs a left argument")
        if len(left.items) * len(right.items) > MAX_ITEMS:
            raise ApletError("outer product too large")
        items = (single(function(scalar(a), scalar(b))) for a, b in product(left.items, right.items))
        return Array(left.shape + right.shape, tuple(items))

    return call


def single(array: Array) -> Number:
    if len(array.items) != 1:
        raise ApletError("the function must give a single number here")
    return array.items[0]


# ------------------------------------------------------------ the interpreter

TOKEN = re.compile(r"\s*(?:(_?\d+(?:\.\d+)?)|([A-Za-z]\w*)|(<-|<=|>=|~=|[-+*%^|,<>=~/\\.()\[\]{};:]))")


def tokenize(text: str) -> list[str]:
    tokens, position = [], 0
    text = text.rstrip()
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise ApletError(f"unexpected {text[position:].strip()[0]!r}")
        tokens.append(match[0].strip())
        position = match.end()
    return tokens


def parse_number(token: str) -> Number:
    if len(token) > MAX_DIGITS:
        raise ApletError("number too large")
    text = token.replace("_", "-")
    return float(text) if "." in text else int(text)


class Interpreter:
    """Evaluates tokens directly; there is no separate syntax tree.

    A line is read from left to right but its right part is evaluated first,
    which the recursion in `expression` provides.
    """

    active_calls = 0  # shared, since every call has its own interpreter

    def __init__(self, names: dict[str, Array | Function]) -> None:
        self.names = names
        self.tokens: list[str] = []
        self.position = 0

    def run(self, tokens: list[str]) -> Array | None:
        """Carry out one statement; assignments give None."""
        self.tokens, self.position = tokens, 0
        target = None
        if len(tokens) > 1 and tokens[1] == "<-":
            target = tokens[0]
            if not target[0].isalpha() or target in PRIMITIVES | {"o", "self"}:
                raise ApletError(f"cannot assign to {target}")
            self.position = 2
            if self.starts_function() and (function := self.function()) and self.peek() == "":
                self.names[target] = function
                return None
            self.position = 2
        value = self.expression()
        if self.peek():
            raise ApletError(f"unexpected {self.peek()!r}")
        if target is None:
            return value
        self.names[target] = value
        return None

    def peek(self, ahead: int = 0) -> str:
        place = self.position + ahead
        return self.tokens[place] if place < len(self.tokens) else ""

    def next(self) -> str:
        token = self.peek()
        self.position += 1
        return token

    def expect(self, wanted: str) -> None:
        if self.next() != wanted:
            raise ApletError(f"{wanted!r} expected")

    def starts_function(self) -> bool:
        token = self.peek()
        if token == "o" and self.peek(1) == ".":
            return True
        return token in PRIMITIVES or token == "{" or callable(self.names.get(token))

    def expression(self) -> Array:
        left = None if self.starts_function() else self.operand()
        if not self.starts_function():
            if left is None:
                raise ApletError("a value is missing")
            return left
        function = self.function()
        return function(left, self.expression())

    def function(self) -> Function:
        if self.peek() == "o" and self.peek(1) == ".":
            self.position += 2
            return outer(self.function())
        token = self.next()
        if token == "{":
            function = self.definition()
        elif token in PRIMITIVES:
            function = primitive(token)
        else:
            function = self.names.get(token)
            if not callable(function):
                raise ApletError(f"function expected, not {token!r}")
        while self.peek() in ("/", "\\"):
            function = reducer(function) if self.next() == "/" else scanner(function)
        return function

    def definition(self) -> Function:
        """Read a body up to its closing brace: statements split by ';'."""
        statements: list[list[str]] = [[]]
        nesting: list[str] = []
        while (token := self.next()) != "}" or nesting:
            if not token:
                raise ApletError("'}' expected")
            if token in "([{":
                nesting.append(token)
            elif token in ")]}" and nesting:
                nesting.pop()
            if token == ";" and not nesting:
                statements.append([])
            else:
                statements[-1].append(token)
        outer_names = self.names

        def call(left: Array | None, right: Array) -> Array:
            if Interpreter.active_calls >= MAX_CALLS:
                raise ApletError("calls are nested too deeply")
            names = {**outer_names, "w": right, "self": call}
            names.pop("a", None)
            if left is not None:
                names["a"] = left
            Interpreter.active_calls += 1
            try:
                return self.run_body(statements, names)
            finally:
                Interpreter.active_calls -= 1

        return call

    @staticmethod
    def run_body(statements: list[list[str]], names: dict[str, Array | Function]) -> Array:
        """The result is the first value that is not assigned or guarded away."""
        for statement in statements:
            interpreter = Interpreter(names)
            if (colon := find_guard(statement)) is not None:
                condition = interpreter.run(statement[:colon])
                if condition is None or not single(condition):
                    continue
                statement = statement[colon + 1:]
            result = interpreter.run(statement)
            if result is not None:
                return result
        raise ApletError("the function gives no result")

    def operand(self) -> Array:
        token = self.peek()
        if token == "(":
            self.next()
            value = self.expression()
            self.expect(")")
        elif token and token[0] in "_0123456789":
            numbers = []
            while self.peek()[:1].isdigit() or self.peek()[:1] == "_":
                numbers.append(parse_number(self.next()))
            value = vector(numbers) if len(numbers) > 1 else scalar(numbers[0])
        elif token and token[0].isalpha():
            self.next()
            if token not in self.names:
                raise ApletError(f"{token} has no value")
            value = self.names[token]
        else:
            raise ApletError(f"unexpected {token!r}" if token else "a value is missing")
        while self.peek() == "[":
            value = self.index(value)
        return value

    def index(self, value: Array) -> Array:
        self.expect("[")
        axes: list[Array | None] = []
        while True:
            axes.append(None if self.peek() in (";", "]") else self.expression())
            if self.peek() != ";":
                break
            self.next()
        self.expect("]")
        if len(axes) != value.rank:
            raise ApletError(f"{len(axes)} indexes for an array of rank {value.rank}")

        choices, shape = [], []
        for axis, size in zip(axes, value.shape):
            chosen = vector(range(1, size + 1)) if axis is None else axis
            places = [as_count(n) for n in chosen.items]
            for place in places:
                if not 1 <= place <= size:
                    raise ApletError(f"index {place} is outside 1 to {size}")
            choices.append(places)
            shape.extend(chosen.shape)
        if math.prod(map(len, choices)) > MAX_ITEMS:
            raise ApletError("too many items selected")
        items = []
        for places in product(*choices):
            offset = 0
            for place, size in zip(places, value.shape):
                offset = offset * size + place - 1
            items.append(value.items[offset])
        return Array(tuple(shape), tuple(items))


def find_guard(statement: list[str]) -> int | None:
    """The place of a ':' which is not inside an inner function."""
    level = 0
    for i, token in enumerate(statement):
        level += (token == "{") - (token == "}")
        if token == ":" and level == 0:
            return i
    return None


# ------------------------------------------------------------------ printing


def format_number(value: Number) -> str:
    text = f"{value:.6g}" if isinstance(value, float) else str(value)
    return text.replace("-", "_")


def format_array(array: Array) -> str:
    if not array.items:
        return f"(empty, shape {describe(array)})"
    texts = [format_number(x) for x in array.items]
    if array.rank <= 1:
        return " ".join(texts)
    width = max(map(len, texts))
    columns, rows = array.shape[-1], array.shape[-2]
    lines = []
    for start in range(0, len(texts), columns):
        if start and start % (columns * rows) == 0:
            lines.append("")  # between the tables of a higher array
        lines.append(" ".join(t.rjust(width) for t in texts[start:start + columns]))
    return "\n".join(lines)


def main() -> None:
    sys.setrecursionlimit(20_000)
    interpreter = Interpreter({})
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        print(f"> {line}")
        try:
            result = interpreter.run(tokenize(line))
            if result is not None:
                print(format_array(result))
        except ApletError as error:
            print(f"error in line {number}: {error}")
        except OverflowError:
            print(f"error in line {number}: number too large")


if __name__ == "__main__":
    main()
