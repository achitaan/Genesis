"""Symbolic boolean simplifier.

Statements, one per line ('#' starts a comment):

    let NAME = EXPR        define a named formula, usable in later formulas
    simplify EXPR          minimal sum of products, with cost before and after
    steps EXPR             show the rewriting by algebraic laws
    table EXPR             truth table
    equal EXPR == EXPR     equivalence check with a counterexample
    solve EXPR             list satisfying assignments
    nnf EXPR               negation normal form
    eval EXPR with A=1 B=0

Operators, loosest first: <-> -> | ^ & ! ; constants 0 and 1.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from dataclasses import dataclass
from functools import reduce
from itertools import combinations, product

MAX_VARIABLES = 10
MAX_TABLE_VARIABLES = 5
TOKEN = re.compile(r"\s*(?:(<->|->|[|^&!()01])|([A-Za-z]\w*)|(\S))")


class LogicError(Exception):
    """A statement that is malformed or too large."""


# --------------------------------------------------------------- expressions


@dataclass(frozen=True)
class Const:
    value: bool

    def __str__(self) -> str:
        return str(int(self.value))


@dataclass(frozen=True)
class Var:
    name: str

    def __str__(self) -> str:
        return self.name


@dataclass(frozen=True)
class Not:
    inner: Expr

    def __str__(self) -> str:
        return f"!{wrap(self.inner, 5)}"


@dataclass(frozen=True)
class Binary:
    symbol: str
    left: Expr
    right: Expr

    def __str__(self) -> str:
        level = OPERATORS[self.symbol].level
        # Chained arrows are easy to misread, so their operands are always bracketed.
        minimum = level + 1 if self.symbol in ("->", "<->") else level
        return f"{wrap(self.left, minimum)} {self.symbol} {wrap(self.right, minimum)}"


Expr = Const | Var | Not | Binary


@dataclass(frozen=True)
class Operator:
    level: int
    apply: Callable[[bool, bool], bool]


OPERATORS = {
    "<->": Operator(0, lambda a, b: a == b),
    "->": Operator(1, lambda a, b: not a or b),
    "|": Operator(2, lambda a, b: a or b),
    "^": Operator(3, lambda a, b: a != b),
    "&": Operator(4, lambda a, b: a and b),
}
FALSE, TRUE = Const(False), Const(True)


def wrap(expr: Expr, minimum: int) -> str:
    if isinstance(expr, Binary) and OPERATORS[expr.symbol].level < minimum:
        return f"({expr})"
    return str(expr)


def variables(expr: Expr) -> set[str]:
    match expr:
        case Var(name):
            return {name}
        case Not(inner):
            return variables(inner)
        case Binary(_, left, right):
            return variables(left) | variables(right)
    return set()


def evaluate(expr: Expr, values: Mapping[str, bool]) -> bool:
    match expr:
        case Const(value):
            return value
        case Var(name):
            return values[name]
        case Not(inner):
            return not evaluate(inner, values)
        case Binary(symbol, left, right):
            return OPERATORS[symbol].apply(evaluate(left, values), evaluate(right, values))
    raise AssertionError(f"not an expression: {expr!r}")


def cost(expr: Expr) -> int:
    """Count literals and operators."""
    match expr:
        case Not(inner):
            return 1 + cost(inner)
        case Binary(_, left, right):
            return 1 + cost(left) + cost(right)
    return 1


class Parser:
    """Precedence-climbing parser; names of definitions are expanded."""

    def __init__(self, text: str, definitions: Mapping[str, Expr]) -> None:
        self.definitions = definitions
        self.tokens: list[str] = []
        for symbol, name, junk in TOKEN.findall(text):
            if junk:
                raise LogicError(f"unexpected character {junk!r}")
            self.tokens.append(symbol or name)
        self.tokens.reverse()

    def parse(self) -> Expr:
        expr = self.binary(0)
        if self.tokens:
            raise LogicError(f"unexpected {self.tokens[-1]!r}")
        return expr

    def binary(self, minimum: int) -> Expr:
        left = self.unary()
        while self.tokens and self.tokens[-1] in OPERATORS:
            symbol = self.tokens[-1]
            level = OPERATORS[symbol].level
            if level < minimum:
                break
            self.tokens.pop()
            # Implication associates to the right, everything else to the left.
            right = self.binary(level if symbol == "->" else level + 1)
            left = Binary(symbol, left, right)
        return left

    def unary(self) -> Expr:
        if not self.tokens:
            raise LogicError("formula ends too early")
        token = self.tokens.pop()
        if token == "!":
            return Not(self.unary())
        if token == "(":
            inner = self.binary(0)
            if not self.tokens or self.tokens.pop() != ")":
                raise LogicError("missing ')'")
            return inner
        if token in ("0", "1"):
            return Const(token == "1")
        if token in OPERATORS or token == ")":
            raise LogicError(f"unexpected {token!r}")
        return self.definitions.get(token, Var(token))


# ----------------------------------------------------------------- rewriting


def expand_derived(expr: Expr) -> Expr | None:
    match expr:
        case Binary("->", a, b):
            return Binary("|", Not(a), b)
        case Binary("<->", a, b):
            return Binary("|", Binary("&", a, b), Binary("&", Not(a), Not(b)))
        case Binary("^", a, b):
            return Binary("|", Binary("&", a, Not(b)), Binary("&", Not(a), b))
    return None


def push_negation(expr: Expr) -> Expr | None:
    match expr:
        case Not(Const(value)):
            return Const(not value)
        case Not(Not(inner)):
            return inner
        case Not(Binary("&", a, b)):
            return Binary("|", Not(a), Not(b))
        case Not(Binary("|", a, b)):
            return Binary("&", Not(a), Not(b))
    return None


def fold_constants(expr: Expr) -> Expr | None:
    match expr:
        case Binary("&", Const(value), other) | Binary("&", other, Const(value)):
            return other if value else FALSE
        case Binary("|", Const(value), other) | Binary("|", other, Const(value)):
            return TRUE if value else other
    return None


def merge_equal(expr: Expr) -> Expr | None:
    match expr:
        case Binary("&" | "|", a, b) if a == b:
            return a
        case Binary("&" | "|" as symbol, a, b) if a == Not(b) or b == Not(a):
            return Const(symbol == "|")
    return None


def absorb(expr: Expr) -> Expr | None:
    match expr:
        case Binary("&" | "|" as outer, a, Binary("&" | "|" as inner, b, c)) if outer != inner:
            return a if a in (b, c) else None
        case Binary("&" | "|" as outer, Binary("&" | "|" as inner, b, c), a) if outer != inner:
            return a if a in (b, c) else None
    return None


Law = Callable[[Expr], Expr | None]
NNF_LAWS: dict[str, Law] = {"definition": expand_derived, "de Morgan": push_negation}
ALL_LAWS: dict[str, Law] = {
    "constants": fold_constants,
    "idempotence/complement": merge_equal,
    "absorption": absorb,
    **NNF_LAWS,
}


def rewrite_once(expr: Expr, laws: Mapping[str, Law]) -> tuple[Expr, str] | None:
    """Apply the first law that fits, outermost position first."""
    for name, law in laws.items():
        if (result := law(expr)) is not None:
            return result, name
    match expr:
        case Not(inner):
            if step := rewrite_once(inner, laws):
                return Not(step[0]), step[1]
        case Binary(symbol, left, right):
            if step := rewrite_once(left, laws):
                return Binary(symbol, step[0], right), step[1]
            if step := rewrite_once(right, laws):
                return Binary(symbol, left, step[0]), step[1]
    return None


def rewrite(expr: Expr, laws: Mapping[str, Law]) -> Iterator[tuple[Expr, str]]:
    while step := rewrite_once(expr, laws):
        yield step
        expr = step[0]


# -------------------------------------------------------------- minimisation

Implicant = tuple[bool | None, ...]


def assignments(names: Iterable[str]) -> Iterator[dict[str, bool]]:
    ordered = sorted(names)
    if len(ordered) > MAX_VARIABLES:
        raise LogicError(f"more than {MAX_VARIABLES} variables")
    for values in product((False, True), repeat=len(ordered)):
        yield dict(zip(ordered, values))


def combine(a: Implicant, b: Implicant) -> Implicant | None:
    """Join two implicants that differ in exactly one decided variable."""
    different = [index for index, (x, y) in enumerate(zip(a, b)) if x != y]
    if len(different) != 1 or None in (a[different[0]], b[different[0]]):
        return None
    index = different[0]
    return (*a[:index], None, *a[index + 1:])


def covers(implicant: Implicant, minterm: Implicant) -> bool:
    return all(want is None or want == have for want, have in zip(implicant, minterm))


def sort_key(implicant: Implicant) -> tuple[int, list[int]]:
    ranks = {True: 0, False: 1, None: 2}
    literals = sum(value is not None for value in implicant)
    return literals, [ranks[value] for value in implicant]


def prime_implicants(minterms: set[Implicant]) -> list[Implicant]:
    primes: set[Implicant] = set()
    current = minterms
    while current:
        merged: set[Implicant] = set()
        used: set[Implicant] = set()
        for a, b in combinations(current, 2):
            if (joined := combine(a, b)) is not None:
                merged.add(joined)
                used |= {a, b}
        primes |= current - used
        current = merged
    return sorted(primes, key=sort_key)


def minimise(expr: Expr) -> Expr:
    """Quine-McCluskey: essential primes first, then a greedy cover."""
    names = sorted(variables(expr))
    minterms = {
        tuple(values.values()) for values in assignments(names) if evaluate(expr, values)
    }
    primes = prime_implicants(minterms)
    chosen: list[Implicant] = []
    for minterm in minterms:
        candidates = [prime for prime in primes if covers(prime, minterm)]
        if len(candidates) == 1 and candidates[0] not in chosen:
            chosen.append(candidates[0])
    uncovered = {m for m in minterms if not any(covers(prime, m) for prime in chosen)}
    while uncovered:
        best = max(primes, key=lambda prime: sum(covers(prime, m) for m in uncovered))
        chosen.append(best)
        uncovered = {m for m in uncovered if not covers(best, m)}
    terms = [implicant_expr(implicant, names) for implicant in sorted(chosen, key=sort_key)]
    return reduce(lambda a, b: Binary("|", a, b), terms) if terms else FALSE


def implicant_expr(implicant: Implicant, names: list[str]) -> Expr:
    literals: list[Expr] = [
        Var(name) if value else Not(Var(name))
        for name, value in zip(names, implicant)
        if value is not None
    ]
    return reduce(lambda a, b: Binary("&", a, b), literals) if literals else TRUE


# ---------------------------------------------------------------- statements


def format_values(values: Mapping[str, bool]) -> str:
    return " ".join(f"{name}={int(value)}" for name, value in values.items()) or "(no variables)"


class Interpreter:
    def __init__(self) -> None:
        self.definitions: dict[str, Expr] = {}

    def parse(self, text: str) -> Expr:
        return Parser(text, self.definitions).parse()

    def execute(self, line: str) -> Iterable[str]:
        command, _, rest = line.partition(" ")
        handler = getattr(self, f"run_{command}", None)
        if handler is None:
            raise LogicError(f"unknown statement {command!r}")
        return handler(rest)

    def run_let(self, rest: str) -> Iterator[str]:
        name, equals, body = (part.strip() for part in rest.partition("="))
        if not equals or not re.fullmatch(r"[A-Za-z]\w*", name):
            raise LogicError("usage: let NAME = EXPR")
        self.definitions[name] = self.parse(body)
        yield f"{name} = {self.definitions[name]}"

    def run_simplify(self, rest: str) -> Iterator[str]:
        expr = self.parse(rest)
        result = minimise(expr)
        verdict = {TRUE: "  (tautology)", FALSE: "  (contradiction)"}.get(result, "")
        yield f"{expr}  =>  {result}{verdict}  [cost {cost(expr)} -> {cost(result)}]"

    def run_steps(self, rest: str) -> Iterator[str]:
        expr = self.parse(rest)
        yield f"    {expr}"
        for result, law in rewrite(expr, ALL_LAWS):
            yield f"  = {result}    ({law})"

    def run_nnf(self, rest: str) -> Iterator[str]:
        expr = self.parse(rest)
        for expr, _ in rewrite(expr, NNF_LAWS):
            pass
        yield f"nnf: {expr}"

    def run_table(self, rest: str) -> Iterator[str]:
        expr = self.parse(rest)
        names = sorted(variables(expr))
        if len(names) > MAX_TABLE_VARIABLES:
            raise LogicError(f"tables are limited to {MAX_TABLE_VARIABLES} variables")
        yield " ".join([*names, "|", str(expr)])
        for values in assignments(names):
            cells = [f"{int(value):<{len(name)}}" for name, value in values.items()]
            yield " ".join([*cells, "|", str(int(evaluate(expr, values)))])

    def run_equal(self, rest: str) -> Iterator[str]:
        left_text, separator, right_text = rest.partition("==")
        if not separator:
            raise LogicError("usage: equal EXPR == EXPR")
        left, right = self.parse(left_text), self.parse(right_text)
        for values in assignments(variables(left) | variables(right)):
            if evaluate(left, values) != evaluate(right, values):
                yield f"different, e.g. {format_values(values)}"
                return
        yield "equivalent"

    def run_solve(self, rest: str) -> Iterator[str]:
        expr = self.parse(rest)
        found = [values for values in assignments(variables(expr)) if evaluate(expr, values)]
        yield f"{len(found)} of {2 ** len(variables(expr))} assignments"
        yield from (f"  {format_values(values)}" for values in found)

    def run_eval(self, rest: str) -> Iterator[str]:
        text, _, bindings = rest.partition(" with ")
        expr = self.parse(text)
        pairs = re.findall(r"(\w+)=([01])(?!\S)", bindings)
        if len(pairs) != len(bindings.split()):
            raise LogicError("bindings are written NAME=0 or NAME=1")
        values = {name: bit == "1" for name, bit in pairs}
        if missing := variables(expr) - values.keys():
            raise LogicError(f"no value for {', '.join(sorted(missing))}")
        yield f"{expr} = {int(evaluate(expr, values))}"


def main() -> None:
    interpreter = Interpreter()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            for output in interpreter.execute(line):
                print(output)
        except LogicError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
