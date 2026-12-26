"""Symbolic mathematics session: simplify, differentiate, evaluate, expand.

Statements (one per line):

    f(x) := x^2 * sin(x)        define a function
    let a = 3/4                 bind a constant
    simplify EXPR
    diff EXPR wrt x [times N]
    eval EXPR at x=1, y=2
    taylor EXPR in x order N
    table f from A to B step S
"""

from __future__ import annotations

import math
import re
import sys
from dataclasses import dataclass
from fractions import Fraction
from typing import Iterator, NamedTuple


class MathError(Exception):
    pass


class Expr:
    """Immutable expression node with operator sugar."""

    def __add__(self, other: Expr) -> Expr:
        return add(self, other)

    def __mul__(self, other: Expr) -> Expr:
        return mul(self, other)

    def __pow__(self, other: Expr) -> Expr:
        return power(self, other)

    def __neg__(self) -> Expr:
        return mul(Num(Fraction(-1)), self)

    def __sub__(self, other: Expr) -> Expr:
        return self + -other

    def __truediv__(self, other: Expr) -> Expr:
        return self * power(other, Num(Fraction(-1)))


@dataclass(frozen=True)
class Num(Expr):
    value: Fraction


@dataclass(frozen=True)
class Var(Expr):
    name: str


@dataclass(frozen=True)
class Sum(Expr):
    terms: tuple[Expr, ...]


@dataclass(frozen=True)
class Prod(Expr):
    factors: tuple[Expr, ...]


@dataclass(frozen=True)
class Pow(Expr):
    base: Expr
    exp: Expr


@dataclass(frozen=True)
class Call(Expr):
    func: str
    arg: Expr


ZERO, ONE = Num(Fraction(0)), Num(Fraction(1))
FUNCTIONS = {
    "sin": math.sin, "cos": math.cos, "exp": math.exp,
    "ln": math.log, "sqrt": math.sqrt,
}


def num(value: int | Fraction) -> Num:
    return Num(Fraction(value))


# ---- canonicalising constructors -----------------------------------------

def split_coefficient(term: Expr) -> tuple[Fraction, Expr]:
    match term:
        case Num(v):
            return v, ONE
        case Prod((Num(v), *rest)):
            return v, rest[0] if len(rest) == 1 else Prod(tuple(rest))
    return Fraction(1), term


def add(*terms: Expr) -> Expr:
    collected: dict[Expr, Fraction] = {}
    stack = list(reversed(terms))
    while stack:
        term = stack.pop()
        if isinstance(term, Sum):
            stack.extend(reversed(term.terms))
            continue
        coeff, core = split_coefficient(term)
        collected[core] = collected.get(core, Fraction(0)) + coeff
    out = [mul(Num(c), core) for core, c in collected.items() if c]
    out.sort(key=lambda t: (-degree(t), isinstance(t, Num), to_text(split_coefficient(t)[1])))
    if not out:
        return ZERO
    return out[0] if len(out) == 1 else Sum(tuple(out))


def mul(*factors: Expr) -> Expr:
    coeff = Fraction(1)
    powers: dict[Expr, Expr] = {}
    stack = list(reversed(factors))
    while stack:
        f = stack.pop()
        match f:
            case Prod(inner):
                stack.extend(reversed(inner))
            case Num(v):
                coeff *= v
            case Pow(base, exp):
                powers[base] = add(powers.get(base, ZERO), exp)
            case _:
                powers[f] = add(powers.get(f, ZERO), ONE)
    if coeff == 0:
        return ZERO
    out: list[Expr] = []
    for base, exp in powers.items():
        item = power(base, exp)
        if isinstance(item, Num):
            coeff *= item.value
        else:
            out.append(item)
    out.sort(key=lambda e: (isinstance(e, Call), isinstance(e, Pow) and isinstance(e.base, Call),
                            to_text(e)))
    if not out:
        return Num(coeff)
    if coeff == 1:
        return out[0] if len(out) == 1 else Prod(tuple(out))
    if len(out) == 1 and isinstance(out[0], Sum):
        return add(*(mul(Num(coeff), t) for t in out[0].terms))
    return Prod((Num(coeff), *out))


def power(base: Expr, exp: Expr) -> Expr:
    match base, exp:
        case _, Num(v) if v == 0:
            return ONE
        case _, Num(v) if v == 1:
            return base
        case Num(b), Num(e) if e.denominator == 1:
            if b == 0 and e < 0:
                raise MathError("division by zero")
            if abs(e) > 200:
                raise MathError("exponent too large")
            return Num(b ** int(e))
        case Num(b), _ if b == 1:
            return ONE
        case Pow(inner, Num(a)), Num(e) if e.denominator == 1:
            return power(inner, Num(a * e))
        case Prod(fs), Num(e) if e.denominator == 1:
            return mul(*(power(f, exp) for f in fs))
    return Pow(base, exp)


def degree(e: Expr) -> Fraction:
    match e:
        case Var():
            return Fraction(1)
        case Pow(b, Num(n)):
            return degree(b) * n
        case Prod(fs):
            return sum((degree(f) for f in fs), Fraction(0))
    return Fraction(0)


# ---- printing -------------------------------------------------------------

def to_text(e: Expr, context: int = 0) -> str:
    """Precedence: 1 sum, 2 product, 3 power."""
    match e:
        case Num(v):
            text, level = str(v), 4 if v >= 0 and v.denominator == 1 else 1
        case Var(name):
            return name
        case Call(func, arg):
            return f"{func}({to_text(arg)})"
        case Sum(terms):
            text = to_text(terms[0], 1)
            for t in terms[1:]:
                piece = to_text(t, 1)
                text += f" - {piece[1:]}" if piece.startswith("-") else f" + {piece}"
            level = 1
        case Prod((Num(v), *rest)) if v < 0:
            shown = rest if v == -1 else [Num(-v), *rest]
            text, level = "-" + "*".join(to_text(f, 2) for f in shown), 1
        case Prod(factors):
            text, level = "*".join(to_text(f, 2) for f in factors), 2
        case Pow(base, exp):
            text, level = f"{to_text(base, 4)}^{to_text(exp, 4)}", 3
        case _:
            raise AssertionError(e)
    return f"({text})" if level < context else text


# ---- calculus -------------------------------------------------------------

def diff(e: Expr, x: str) -> Expr:
    match e:
        case Num():
            return ZERO
        case Var(name):
            return ONE if name == x else ZERO
        case Sum(terms):
            return add(*(diff(t, x) for t in terms))
        case Prod(fs):
            return add(*(mul(diff(f, x), *fs[:i], *fs[i + 1:]) for i, f in enumerate(fs)))
        case Pow(base, Num(n)):
            return mul(Num(n), power(base, Num(n - 1)), diff(base, x))
        case Pow(base, exp):
            # d(u^v) = u^v (v' ln u + v u'/u)
            inner = diff(exp, x) * Call("ln", base) + exp * diff(base, x) / base
            return e * inner
        case Call(func, arg):
            outer = {
                "sin": lambda: Call("cos", arg),
                "cos": lambda: -Call("sin", arg),
                "exp": lambda: e,
                "ln": lambda: power(arg, num(-1)),
                "sqrt": lambda: num(Fraction(1, 2)) / e,
            }[func]()
            return outer * diff(arg, x)
    raise AssertionError(e)


def substitute(e: Expr, env: dict[str, Expr]) -> Expr:
    match e:
        case Num():
            return e
        case Var(name):
            return env.get(name, e)
        case Sum(terms):
            return add(*(substitute(t, env) for t in terms))
        case Prod(fs):
            return mul(*(substitute(f, env) for f in fs))
        case Pow(b, x):
            return power(substitute(b, env), substitute(x, env))
        case Call(func, arg):
            inner = substitute(arg, env)
            match func, inner:
                case ("sin", Num(v)) | ("ln", Num(v)) if v == (func == "ln"):
                    return ZERO
                case ("cos" | "exp"), Num(v) if v == 0:
                    return ONE
            return Call(func, inner)
    raise AssertionError(e)


def evaluate(e: Expr) -> float:
    match e:
        case Num(v):
            return float(v)
        case Var(name):
            constants = {"pi": math.pi, "e": math.e}
            if name not in constants:
                raise MathError(f"unbound variable {name}")
            return constants[name]
        case Sum(terms):
            return math.fsum(map(evaluate, terms))
        case Prod(fs):
            return math.prod(map(evaluate, fs))
        case Pow(b, x):
            result = evaluate(b) ** evaluate(x)
            if isinstance(result, complex):
                raise MathError("complex result")
            return result
        case Call(func, arg):
            return FUNCTIONS[func](evaluate(arg))
    raise AssertionError(e)


# ---- parsing --------------------------------------------------------------

class Token(NamedTuple):
    kind: str
    text: str


TOKEN_RE = re.compile(r"\s*(?:(?P<num>\d+(?:\.\d+)?)|(?P<name>[A-Za-z_]\w*)|(?P<op>\S))")


def tokenize(source: str) -> Iterator[Token]:
    for m in TOKEN_RE.finditer(source.rstrip()):
        kind = m.lastgroup or "op"
        yield Token(kind, m[kind])
    yield Token("end", "")


class Parser:
    def __init__(self, source: str, functions: dict[str, tuple[str, Expr]]) -> None:
        self.tokens = list(tokenize(source))
        self.pos = 0
        self.functions = functions

    def peek(self) -> str:
        return self.tokens[self.pos].text

    def take(self, expected: str | None = None) -> Token:
        token = self.tokens[self.pos]
        if expected is not None and token.text != expected:
            raise MathError(f"expected {expected!r}, found {token.text or 'end of line'!r}")
        self.pos += 1
        return token

    def parse(self) -> Expr:
        result = self.expression()
        if self.tokens[self.pos].kind != "end":
            raise MathError(f"unexpected {self.peek()!r}")
        return result

    def expression(self) -> Expr:
        value = self.term()
        while self.peek() in ("+", "-"):
            if self.take().text == "+":
                value = value + self.term()
            else:
                value = value - self.term()
        return value

    def term(self) -> Expr:
        value = self.unary()
        while self.peek() in ("*", "/"):
            if self.take().text == "*":
                value = value * self.unary()
            else:
                value = value / self.unary()
        return value

    def unary(self) -> Expr:
        if self.peek() == "-":
            self.take()
            return -self.unary()
        base = self.atom()
        if self.peek() == "^":
            self.take()
            return power(base, self.unary())
        return base

    def atom(self) -> Expr:
        token = self.take()
        if token.kind == "num":
            return Num(Fraction(token.text))
        if token.text == "(":
            inner = self.expression()
            self.take(")")
            return inner
        if token.kind != "name":
            raise MathError(f"unexpected {token.text or 'end of line'!r}")
        if self.peek() != "(":
            return Var(token.text)
        self.take("(")
        arg = self.expression()
        self.take(")")
        if token.text in FUNCTIONS:
            return Call(token.text, arg)
        if token.text in self.functions:
            param, body = self.functions[token.text]
            return substitute(body, {param: arg})
        raise MathError(f"unknown function {token.text}")


# ---- session --------------------------------------------------------------

class Session:
    def __init__(self) -> None:
        self.functions: dict[str, tuple[str, Expr]] = {}
        self.constants: dict[str, Expr] = {}

    def read(self, source: str) -> Expr:
        return substitute(Parser(source, self.functions).parse(), self.constants)

    def bindings(self, source: str) -> dict[str, Expr]:
        env = {}
        for part in source.split(","):
            name, sep, value = part.partition("=")
            if not sep or not name.strip().isidentifier():
                raise MathError(f"bad binding {part.strip()!r}")
            env[name.strip()] = self.read(value)
        return env

    def handle(self, line: str) -> str:
        if m := re.fullmatch(r"(\w+)\((\w+)\)\s*:=\s*(.+)", line):
            name, param, source = m.groups()
            if name in FUNCTIONS:
                raise MathError(f"cannot redefine {name}")
            body = Parser(source, self.functions).parse()
            self.functions[name] = (param, body)
            return f"{name}({param}) = {to_text(body)}"
        if m := re.fullmatch(r"let\s+(\w+)\s*=\s*(.+)", line):
            self.constants[m[1]] = value = self.read(m[2])
            return f"{m[1]} = {to_text(value)}"
        if m := re.fullmatch(r"simplify\s+(.+)", line):
            return f"=> {to_text(self.read(m[1]))}"
        if m := re.fullmatch(r"diff\s+(.+?)\s+wrt\s+(\w+)(?:\s+times\s+(\d+))?", line):
            expr, var, count = self.read(m[1]), m[2], int(m[3] or 1)
            if count > 8:
                raise MathError("at most 8 derivatives")
            for _ in range(count):
                expr = diff(expr, var)
            order = "" if count == 1 else f"^{count}"
            return f"d{order}/d{var}{order} = {to_text(expr)}"
        if m := re.fullmatch(r"eval\s+(.+?)\s+at\s+(.+)", line):
            result = substitute(self.read(m[1]), self.bindings(m[2]))
            if isinstance(result, Num):
                return f"value = {result.value}"
            return f"value ~ {evaluate(result):.6g}"
        if m := re.fullmatch(r"taylor\s+(.+?)\s+in\s+(\w+)\s+order\s+(\d+)", line):
            return self.taylor(self.read(m[1]), m[2], int(m[3]))
        if m := re.fullmatch(r"table\s+(\w+)\s+from\s+(\S+)\s+to\s+(\S+)\s+step\s+(\S+)", line):
            return self.table(m[1], *(self.read(g) for g in m.groups()[1:]))
        raise MathError(f"cannot understand {line!r}")

    def taylor(self, expr: Expr, var: str, order: int) -> str:
        if order > 8:
            raise MathError("order is limited to 8")
        x = Var(var)
        terms: list[Expr] = []
        factorial = 1
        for k in range(order + 1):
            at_zero = substitute(expr, {var: ZERO})
            terms.append(mul(at_zero, num(Fraction(1, factorial)), power(x, num(k))))
            expr = diff(expr, var)
            factorial *= k + 1
        series = add(*terms)
        ascending = series.terms[::-1] if isinstance(series, Sum) else (series,)
        body = " + ".join(to_text(t, 1) for t in ascending).replace("+ -", "- ")
        return f"taylor: {body} + O({var}^{order + 1})"

    def table(self, name: str, start: Expr, stop: Expr, step: Expr) -> str:
        if name not in self.functions:
            raise MathError(f"unknown function {name}")
        if not all(isinstance(v, Num) for v in (start, stop, step)):
            raise MathError("table limits must be rational numbers")
        lo, hi, inc = start.value, stop.value, step.value
        if inc <= 0 or (hi - lo) / inc > 50:
            raise MathError("step must be positive and give at most 50 rows")
        param, body = self.functions[name]
        rows = [f"table {name}"]
        x = lo
        while x <= hi:
            try:
                y = substitute(body, {**self.constants, param: Num(x)})
                shown = str(y.value) if isinstance(y, Num) else f"{evaluate(y):.6f}"
            except (MathError, ValueError, ZeroDivisionError):
                shown = "undefined"
            rows.append(f"  {str(x):>6} | {shown}")
            x += inc
        return "\n".join(rows)


def main() -> None:
    session = Session()
    for number, raw in enumerate(sys.stdin, 1):
        line = raw.split("#")[0].strip()
        if not line:
            continue
        try:
            print(f"[{number}] {session.handle(line)}")
        except MathError as exc:
            print(f"[{number}] error: {exc}")
        except (ValueError, ZeroDivisionError, OverflowError) as exc:
            print(f"[{number}] domain error: {exc}")


if __name__ == "__main__":
    main()
