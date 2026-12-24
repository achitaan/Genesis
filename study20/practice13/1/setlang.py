"""An interpreter for a small language of finite sets and relations.

Statements, one per line:

    let NAME = EXPRESSION
    print EXPRESSION
    assert EXPRESSION

Values are integers, symbols ('red), pairs, sets and truth values.

    {1, 2, 'x}   1..5   (1, 2)
    {x * x for x in 1..5 if x != 3}   {(x, y) for x in A for y in B}
    A | B   A & B   A - B   A * B (product)   + - * div mod on integers
    in   subset   =   !=   <   <=   and   or   not
    all x in A : TEST      any x in A : TEST
    size sum min max power dom ran inv closure (functions of one argument)
    R ; S (composition)    R[A] (image of A under R)
"""

import re
import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from itertools import combinations

type Value = int | bool | str | tuple[Value, Value] | frozenset[Value]
type Scope = dict[str, Value]
type Expression = Callable[[Scope], Value]

MAX_SIZE = 5000
MAX_POWER = 10

TOKEN_PATTERN = re.compile(
    r"\s*(?:(?P<number>\d+)|(?P<symbol>'[A-Za-z_]\w*)|(?P<word>[A-Za-z_]\w*)"
    r"|(?P<operator>\.\.|!=|<=|[-+*|&=<(){}\[\],;:]))"
)
KEYWORDS = frozenset(
    "let print assert for in if subset and or not all any div mod true false".split()
)


class LanguageError(Exception):
    """A syntax error or a failed evaluation."""


# --- Values ----------------------------------------------------------------


def type_name(value: Value) -> str:
    match value:
        case bool():
            return "truth value"
        case int():
            return "number"
        case str():
            return "symbol"
        case tuple():
            return "pair"
        case _:
            return "set"


def expect_number(value: Value) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise LanguageError(f"expected a number, found a {type_name(value)}")
    return value


def expect_truth(value: Value) -> bool:
    if not isinstance(value, bool):
        raise LanguageError(f"expected a truth value, found a {type_name(value)}")
    return value


def expect_set(value: Value) -> frozenset:
    if not isinstance(value, frozenset):
        raise LanguageError(f"expected a set, found a {type_name(value)}")
    if len(value) > MAX_SIZE:
        raise LanguageError(f"set has more than {MAX_SIZE} members")
    return value


def expect_relation(value: Value) -> frozenset:
    if not all(isinstance(member, tuple) for member in expect_set(value)):
        raise LanguageError("expected a set of pairs")
    return value


def expect_member(value: Value) -> Value:
    """Reject truth values, which Python would confuse with 0 and 1."""
    if isinstance(value, bool):
        raise LanguageError("a truth value cannot be part of a set or pair")
    return value


def sort_key(value: Value) -> tuple:
    """Order members of any type: by type first, then naturally."""
    match value:
        case int():
            return (0, value)
        case str():
            return (1, value)
        case (left, right):
            return (2, sort_key(left), sort_key(right))
        case _:
            return (3, len(value), sorted(map(sort_key, value)))


def ordered(value: Value) -> list[Value]:
    """List a set in a fixed order, so that results never depend on hashing."""
    return sorted(expect_set(value), key=sort_key)


def show(value: Value) -> str:
    match value:
        case bool():
            return "true" if value else "false"
        case int():
            return str(value)
        case str():
            return f"'{value}"
        case (left, right):
            return f"({show(left)}, {show(right)})"
        case _:
            return "{" + ", ".join(map(show, ordered(value))) + "}"


# --- Operations ------------------------------------------------------------


def product(left: frozenset, right: frozenset) -> frozenset:
    if len(left) * len(right) > MAX_SIZE:
        raise LanguageError(f"product has more than {MAX_SIZE} members")
    return frozenset((a, b) for a in left for b in right)


def compose(first: frozenset, second: frozenset) -> frozenset:
    return frozenset((a, d) for a, b in first for c, d in second if b == c)


def transitive_closure(relation: frozenset) -> frozenset:
    closure = relation
    while (larger := closure | compose(closure, relation)) != closure:
        closure = larger
    return closure


def power_set(members: frozenset) -> frozenset:
    if len(members) > MAX_POWER:
        raise LanguageError(f"power of a set with more than {MAX_POWER} members")
    return frozenset(
        frozenset(chosen)
        for size in range(len(members) + 1)
        for chosen in combinations(members, size)
    )


def extreme(choose: Callable, value: Value) -> int:
    numbers = [expect_number(member) for member in ordered(value)]
    if not numbers:
        raise LanguageError("the empty set has no minimum or maximum")
    return choose(numbers)


def divide(left: int, right: int) -> tuple[int, int]:
    if right == 0:
        raise LanguageError("division by zero")
    return divmod(left, right)


FUNCTIONS: dict[str, Callable[[Value], Value]] = {
    "size": lambda v: len(expect_set(v)),
    "sum": lambda v: sum(map(expect_number, ordered(v))),
    "min": lambda v: extreme(min, v),
    "max": lambda v: extreme(max, v),
    "power": lambda v: power_set(expect_set(v)),
    "dom": lambda v: frozenset(a for a, _ in expect_relation(v)),
    "ran": lambda v: frozenset(b for _, b in expect_relation(v)),
    "inv": lambda v: frozenset((b, a) for a, b in expect_relation(v)),
    "closure": lambda v: transitive_closure(expect_relation(v)),
}


def subtract(left: Value, right: Value) -> Value:
    if isinstance(left, frozenset):
        return left - expect_set(right)
    return expect_number(left) - expect_number(right)


def multiply(left: Value, right: Value) -> Value:
    if isinstance(left, frozenset):
        return product(expect_set(left), expect_set(right))
    return expect_number(left) * expect_number(right)


def same(left: Value, right: Value) -> bool:
    return type_name(left) == type_name(right) and left == right


def make_range(left: Value, right: Value) -> frozenset:
    low, high = expect_number(left), expect_number(right)
    if high - low >= MAX_SIZE:
        raise LanguageError(f"range has more than {MAX_SIZE} members")
    return frozenset(range(low, high + 1))


BINARY: dict[str, Callable[[Value, Value], Value]] = {
    "=": same,
    "!=": lambda a, b: not same(a, b),
    "<": lambda a, b: expect_number(a) < expect_number(b),
    "<=": lambda a, b: expect_number(a) <= expect_number(b),
    "in": lambda a, b: expect_member(a) in expect_set(b),
    "subset": lambda a, b: expect_set(a) <= expect_set(b),
    ";": lambda a, b: compose(expect_relation(a), expect_relation(b)),
    "|": lambda a, b: expect_set(a) | expect_set(b),
    "&": lambda a, b: expect_set(a) & expect_set(b),
    "-": subtract,
    "+": lambda a, b: expect_number(a) + expect_number(b),
    "..": make_range,
    "*": multiply,
    "div": lambda a, b: divide(expect_number(a), expect_number(b))[0],
    "mod": lambda a, b: divide(expect_number(a), expect_number(b))[1],
}

# Binary operators from loosest to tightest; all associate to the left.
LEVELS = (
    ("=", "!=", "<", "<=", "in", "subset"),
    (";",),
    ("|", "&", "-", "+"),
    ("..",),
    ("*", "div", "mod"),
)


# --- Parsing ---------------------------------------------------------------


@dataclass(frozen=True)
class Token:
    kind: str
    text: str


END = Token("end", "end of line")


def tokenize(line: str) -> list[Token]:
    tokens = []
    position = 0
    line = line.rstrip()
    while position < len(line):
        match = TOKEN_PATTERN.match(line, position)
        if match is None:
            raise LanguageError(f"unexpected text '{line[position:].strip()}'")
        kind, text = match.lastgroup, match[match.lastgroup]
        tokens.append(Token("keyword" if text in KEYWORDS else kind, text))
        position = match.end()
    return tokens


class Parser:
    """Turns tokens into closures that evaluate the expression."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.position = 0

    @property
    def current(self) -> Token:
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return END

    def advance(self) -> Token:
        token = self.current
        self.position += 1
        return token

    def at(self, *texts: str) -> bool:
        return self.current.kind in ("operator", "keyword") and (
            self.current.text in texts
        )

    def accept(self, text: str) -> bool:
        found = self.at(text)
        if found:
            self.advance()
        return found

    def expect(self, text: str) -> None:
        if not self.accept(text):
            raise LanguageError(f"expected '{text}', found '{self.current.text}'")

    def expect_name(self) -> str:
        token = self.advance()
        if token.kind != "word":
            raise LanguageError(f"expected a name, found '{token.text}'")
        if token.text in FUNCTIONS:
            raise LanguageError(f"'{token.text}' is the name of a function")
        return token.text

    def finish(self) -> None:
        if self.current is not END:
            raise LanguageError(f"unexpected '{self.current.text}'")

    def expression(self) -> Expression:
        left = self.conjunction()
        while self.accept("or"):
            left = self.either(left, self.conjunction())
        return left

    def conjunction(self) -> Expression:
        left = self.negation()
        while self.accept("and"):
            left = self.both(left, self.negation())
        return left

    @staticmethod
    def either(left: Expression, right: Expression) -> Expression:
        return lambda s: expect_truth(left(s)) or expect_truth(right(s))

    @staticmethod
    def both(left: Expression, right: Expression) -> Expression:
        return lambda s: expect_truth(left(s)) and expect_truth(right(s))

    def negation(self) -> Expression:
        if self.accept("not"):
            operand = self.negation()
            return lambda scope: not expect_truth(operand(scope))
        if self.at("all", "any"):
            return self.quantifier()
        return self.binary(0)

    def quantifier(self) -> Expression:
        decide = all if self.advance().text == "all" else any
        name = self.expect_name()
        self.expect("in")
        source = self.binary(1)
        self.expect(":")
        test = self.expression()
        return lambda scope: decide(
            expect_truth(test(scope | {name: member}))
            for member in ordered(source(scope))
        )

    def binary(self, level: int) -> Expression:
        if level == len(LEVELS):
            return self.postfix()
        left = self.binary(level + 1)
        while self.at(*LEVELS[level]):
            operation = BINARY[self.advance().text]
            left = self.apply(operation, left, self.binary(level + 1))
        return left

    @staticmethod
    def apply(
        operation: Callable[[Value, Value], Value],
        left: Expression,
        right: Expression,
    ) -> Expression:
        return lambda scope: operation(left(scope), right(scope))

    def postfix(self) -> Expression:
        value = self.primary()
        while self.accept("["):
            value = self.apply(relation_image, value, self.expression())
            self.expect("]")
        return value

    def primary(self) -> Expression:
        token = self.advance()
        match token:
            case Token("number", text):
                number = int(text)
                return lambda scope: number
            case Token("symbol", text):
                return lambda scope: text[1:]
            case Token("keyword", "true" | "false" as text):
                return lambda scope: text == "true"
            case Token("word", name) if name in FUNCTIONS:
                self.expect("(")
                argument = self.expression()
                self.expect(")")
                return lambda scope: FUNCTIONS[name](argument(scope))
            case Token("word", name):
                return lambda scope: look_up(scope, name)
            case Token("operator", "-"):
                operand = self.postfix()
                return lambda scope: -expect_number(operand(scope))
            case Token("operator", "("):
                return self.parenthesis()
            case Token("operator", "{"):
                return self.braces()
        raise LanguageError(f"unexpected '{token.text}'")

    def parenthesis(self) -> Expression:
        first = self.expression()
        if self.accept(","):
            second = self.expression()
            self.expect(")")
            return lambda scope: (
                expect_member(first(scope)),
                expect_member(second(scope)),
            )
        self.expect(")")
        return first

    def braces(self) -> Expression:
        if self.accept("}"):
            return lambda scope: frozenset()
        first = self.expression()
        if self.at("for"):
            return self.comprehension(first)
        members = [first]
        while self.accept(","):
            members.append(self.expression())
        self.expect("}")
        return lambda scope: frozenset(
            expect_member(member(scope)) for member in members
        )

    def comprehension(self, result: Expression) -> Expression:
        sources: list[tuple[str, Expression]] = []
        while self.accept("for"):
            name = self.expect_name()
            self.expect("in")
            sources.append((name, self.binary(1)))
        condition = self.expression() if self.accept("if") else None
        self.expect("}")

        def scopes(scope: Scope, depth: int) -> Iterator[Scope]:
            if depth == len(sources):
                yield scope
                return
            name, source = sources[depth]
            for member in ordered(source(scope)):
                yield from scopes(scope | {name: member}, depth + 1)

        return lambda scope: frozenset(
            expect_member(result(inner))
            for inner in scopes(scope, 0)
            if condition is None or expect_truth(condition(inner))
        )


def relation_image(relation: Value, members: Value) -> frozenset:
    chosen = expect_set(members)
    return frozenset(b for a, b in expect_relation(relation) if a in chosen)


def look_up(scope: Scope, name: str) -> Value:
    if name not in scope:
        raise LanguageError(f"'{name}' is not defined")
    return scope[name]


# --- Running ---------------------------------------------------------------


def execute(line: str, scope: Scope) -> None:
    """Run one statement, adding definitions to the scope."""
    parser = Parser(tokenize(line))
    if parser.accept("let"):
        name = parser.expect_name()
        parser.expect("=")
        value = parser.expression()
        parser.finish()
        scope[name] = value(scope)
    elif parser.accept("print"):
        value = parser.expression()
        parser.finish()
        print(show(value(scope)))
    elif parser.accept("assert"):
        value = parser.expression()
        parser.finish()
        if not expect_truth(value(scope)):
            raise LanguageError("assertion failed")
    else:
        raise LanguageError("expected 'let', 'print' or 'assert'")


def main() -> None:
    scope: Scope = {}
    for line_number, raw_line in enumerate(sys.stdin, 1):
        line = raw_line.partition("#")[0]
        if not line.strip():
            continue
        try:
            execute(line, scope)
        except LanguageError as error:
            print(f"line {line_number}: {error}")


if __name__ == "__main__":
    main()
