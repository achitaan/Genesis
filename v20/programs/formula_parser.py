"""Pratt parser with dataclass AST and visitors."""
from __future__ import annotations
import sys
import math
from dataclasses import dataclass
from typing import Protocol, Iterator, Sequence, TypeAlias, Final, Literal, Self
Number: TypeAlias = "int | float"
@dataclass(frozen=True, slots=True)
class Num: value: float
@dataclass(frozen=True, slots=True)
class Var: name: str
@dataclass(frozen=True, slots=True)
class Unary: op: str; arg: Expr
@dataclass(frozen=True, slots=True)
class Binary: op: str; left: Expr; right: Expr
@dataclass(frozen=True, slots=True)
class Call: fn: str; args: tuple[Expr, ...]
Expr = Num | Var | Unary | Binary | Call
class ParseError(Exception):
    def __init__(self, msg: str, pos: int):
        super().__init__(msg)
        self.msg, self.pos = msg, pos
    def pretty(self, src: str) -> str: return f"{src}\n{' ' * self.pos}^ {self.msg}"
BINDING: Final[dict[str, tuple[int, int]]] = {"+": (1, 2), "-": (1, 2), "*": (3, 4), "/": (3, 4), "^": (8, 7)}
def tokens(src: str) -> Iterator[tuple[str, str, int]]:
    i = 0
    while i < len(src):
        c = src[i]
        if c.isspace(): i += 1
        elif c.isdigit() or c == ".":
            j = i
            while j < len(src) and (src[j].isdigit() or src[j] == "."): j += 1
            yield "num", src[i:j], i; i = j
        elif c.isalpha():
            j = i
            while j < len(src) and src[j].isalnum(): j += 1
            yield "id", src[i:j], i; i = j
        elif c in "+-*/^(),": yield "op", c, i; i += 1
        else: raise ParseError(f"unexpected {c!r}", i)
    yield "end", "", len(src)
class Parser:
    def __init__(self, src): self.toks = list(tokens(src)); self.i = 0
    def peek(self): return self.toks[self.i]
    def next(self): t = self.peek(); self.i += 1; return t
    def expect(self, text):
        k, t, p = self.next()
        if t != text: raise ParseError(f"expected {text!r}, found {t or 'end'!r}", p)
    def parse(self):
        e = self.expr(0)
        k, t, p = self.peek()
        if k != "end": raise ParseError(f"trailing {t!r}", p)
        return e
    def expr(self, least: int) -> Expr:
        match self.next():
            case ("num", t, p):
                try: left = Num(float(t))
                except ValueError: raise ParseError("bad number", p)
            case ("id", name, _) if self.peek()[1] == "(":
                self.next(); args = []
                if self.peek()[1] != ")":
                    args.append(self.expr(0))
                    while self.peek()[1] == ",": self.next(); args.append(self.expr(0))
                self.expect(")"); left = Call(name, tuple(args))
            case ("id", name, _): left = Var(name)
            case ("op", "-", _): left = Unary("-", self.expr(5))
            case ("op", "(", _): left = self.expr(0); self.expect(")")
            case (_, t, p): raise ParseError(f"unexpected {t or 'end'}", p)
        while True:
            _, op, _ = self.peek()
            if op not in BINDING or BINDING[op][0] < least: return left
            self.next(); left = Binary(op, left, self.expr(BINDING[op][1]))
def show(e: Expr) -> str:
    match e:
        case Num(v): return f"{v:g}"
        case Var(name=n): return n
        case Unary(op, a): return f"({op}{show(a)})"
        case Binary(op, a, b): return f"({show(a)} {op} {show(b)})"
        case Call(fn, args): return f"{fn}({', '.join(map(show, args))})"
def simplify(e: Expr) -> Expr:
    match e:
        case Binary("+", a, Num(0)) | Binary("+", Num(0), a): return simplify(a)
        case Binary("*", a, Num(1)) | Binary("*", Num(1), a): return simplify(a)
        case Binary("*", _, Num(0)) | Binary("*", Num(0), _): return Num(0.0)
        case Binary(op, a, b):
            x, y = simplify(a), simplify(b)
            if isinstance(x, Num) and isinstance(y, Num) and op in "+-*": return Num({"+": x.value + y.value, "-": x.value - y.value, "*": x.value * y.value}[op])
            return Binary(op, x, y) if (x, y) == (a, b) else simplify(Binary(op, x, y))
        case Unary("-", Num(v)): return Num(-v)
        case _: return e
def diff(e, v):
    match e:
        case Num(): return Num(0.0)
        case Var(n): return Num(float(n == v))
        case Unary(_, a): return Unary("-", diff(a, v))
        case Binary("+" | "-" as op, a, b): return Binary(op, diff(a, v), diff(b, v))
        case Binary("*", a, b): return Binary("+", Binary("*", diff(a, v), b), Binary("*", a, diff(b, v)))
        case Binary("^", a, Num(n)): return Binary("*", Binary("*", Num(n), Binary("^", a, Num(n - 1))), diff(a, v))
        case _: raise NotImplementedError(f"cannot differentiate {show(e)}")
FUNCS = {"sqrt": (1, math.sqrt), "max": (None, max), "hyp": (2, math.hypot)}
def evaluate(e, env):
    match e:
        case Num(value=v): return v
        case Var(n):
            if n in env: return env[n]
            raise NameError(f"unbound {n}")
        case Unary(_, a): return -evaluate(a, env)
        case Call(f, args):
            n, fn = FUNCS[f]
            if n is not None and n != len(args): raise TypeError(f"{f} wants {n}")
            return fn(*[evaluate(a, env) for a in args])
        case Binary(op, a, b):
            x, y = evaluate(a, env), evaluate(b, env)
            if op == "+": return x + y
            if op == "-": return x - y
            if op == "*": return x * y
            if op == "/": return x / y
            return x ** y
for src in ("1 + 2 * 3", "2 ^ 3 ^ 2", "-x ^ 2 + 0", "(x + 1) * (x - 1)", "sqrt(16) + max(1, x, 3)", "hyp(3, 4)", "1 +", "2 $ 3", "(1", "1.2.3", "y * 1", "sqrt(1, 2)", "1 / (x - 5)", "foo(1)"):
    try:
        e = Parser(src).parse(); s = simplify(e)
        print(f"{src:<24} {show(e):<30} {show(s):<20}", end=" ")
        print(round(evaluate(e, {"x": 5.0}), 4))
    except ParseError as err: print(err.pretty(src))
    except (NameError, TypeError, ZeroDivisionError) as err: print(type(err).__name__, err)
    except KeyError as err: print("no function", err)
for src in ("x ^ 3 + 2 * x", "x * x - 7", "sqrt(x)"):
    try: print(show(simplify(diff(Parser(src).parse(), "x"))))
    except NotImplementedError as err: print("!", err)
