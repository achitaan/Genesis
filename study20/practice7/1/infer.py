"""Type inference (algorithm W with mutable type variables) for a mini ML.

Each input line is one of
    let name = expr          add a definition to the environment
    let rec name = expr      the same, with name visible in expr
    check expr : type        test that expr is at least as general as type
    expr                     print the type of an expression
Lines starting with -- are comments; an indented line continues the one above.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass, field
from functools import reduce
from itertools import count
from typing import NoReturn


# ------------------------------------------------------------------ types

@dataclass(eq=False)
class Var:
    """A unification variable; `ref` is filled in once it is solved."""

    level: int
    ref: Type | None = None


@dataclass(frozen=True)
class Con:
    name: str
    args: tuple[Type, ...] = ()


@dataclass(frozen=True)
class Bound:
    """A variable quantified by the enclosing scheme (always outermost)."""

    index: int


Type = Var | Con | Bound

INT, BOOL, STR = Con("int"), Con("bool"), Con("string")


def arrow(*parts: Type) -> Type:
    *front, result = parts
    for part in reversed(front):
        result = Con("->", (part, result))
    return result


def prune(ty: Type) -> Type:
    while isinstance(ty, Var) and ty.ref is not None:
        ty = ty.ref
    return ty


def show(ty: Type, names: dict[object, str] | None = None) -> str:
    names = {} if names is None else names

    def go(ty: Type, prec: int) -> str:
        ty = prune(ty)
        match ty:
            case Con("->", (left, right)):
                text = f"{go(left, 1)} -> {go(right, 0)}"
                return f"({text})" if prec > 0 else text
            case Con("*", args):
                return "(" + ", ".join(go(arg, 0) for arg in args) + ")"
            case Con("list", (item,)):
                return f"[{go(item, 0)}]"
            case Con(name):
                return name
        key = ty.index if isinstance(ty, Bound) else ty
        if key not in names:
            index = len(names)
            names[key] = "'" + chr(ord("a") + index % 26) + (str(index // 26) if index > 25 else "")
        return names[key]

    return go(ty, 0)


# ----------------------------------------------------------------- syntax

@dataclass(frozen=True)
class Name:
    id: str


@dataclass(frozen=True)
class Lit:
    type: Con


@dataclass(frozen=True)
class Lam:
    param: str
    body: Expr


@dataclass(frozen=True)
class App:
    func: Expr
    arg: Expr


@dataclass(frozen=True)
class Let:
    name: str
    recursive: bool
    value: Expr
    body: Expr


@dataclass(frozen=True)
class Tuple:
    items: tuple[Expr, ...]


Expr = Name | Lit | Lam | App | Let | Tuple


class LangError(Exception):
    pass


TOKEN = re.compile(r"""\s*(?:(?P<num>\d+)|(?P<str>"[^"]*")|(?P<tvar>'[a-z]\w*)|(?P<id>[A-Za-z_][\w']*)
                       |(?P<op>->|::|==|<=|&&|\|\||[-+*/<=\\()\[\],:|.]))""", re.X)
KEYWORDS = {"let", "rec", "in", "if", "then", "else", "fun", "check", "true", "false"}
BINARY = {"||": (1, 2), "&&": (2, 3), "==": (4, 5), "<": (4, 5), "<=": (4, 5),
          "::": (6, 5), "+": (7, 8), "-": (7, 8), "*": (9, 10), "/": (9, 10)}


@dataclass
class Parser:
    text: str
    tokens: list[tuple[str, str]] = field(default_factory=list)
    pos: int = 0

    def __post_init__(self) -> None:
        at, text = 0, self.text.rstrip()
        while at < len(text):
            match = TOKEN.match(text, at)
            if not match:
                raise LangError(f"syntax: unexpected {text[at:].strip()[0]!r}")
            kind, value = match.lastgroup or "", match[match.lastgroup or 0]
            self.tokens.append(("kw" if value in KEYWORDS else kind, value))
            at = match.end()
        self.tokens.append(("end", "end of input"))

    @property
    def kind(self) -> str:
        return self.tokens[self.pos][0]

    @property
    def value(self) -> str:
        return self.tokens[self.pos][1]

    def accept(self, value: str) -> bool:
        if self.value == value and self.kind in ("op", "kw"):
            self.pos += 1
            return True
        return False

    def fail(self, wanted: str) -> NoReturn:
        raise LangError(f"syntax: expected {wanted}, found {self.value}")

    def expect(self, value: str) -> None:
        if not self.accept(value):
            self.fail(value)

    def take(self, kind: str, wanted: str) -> str:
        if self.kind != kind:
            self.fail(wanted)
        self.pos += 1
        return self.tokens[self.pos - 1][1]

    def finish(self) -> None:
        if self.kind != "end":
            self.fail("end of input")

    def expr(self) -> Expr:
        if self.accept("\\") or self.accept("fun"):
            params = [self.take("id", "a parameter"), *self.params()]
            self.expect("->")
            return lambdas(params, self.expr())
        if self.accept("let"):
            name, recursive, value = self.binding()
            self.expect("in")
            return Let(name, recursive, value, self.expr())
        if self.accept("if"):
            test = self.expr()
            self.expect("then")
            then = self.expr()
            self.expect("else")
            return calls(Name("if"), test, then, self.expr())
        return self.binary(0)

    def binding(self) -> tuple[str, bool, Expr]:
        recursive = self.accept("rec")
        name, params = self.take("id", "a name"), self.params()
        self.expect("=")
        return name, recursive, lambdas(params, self.expr())

    def params(self) -> list[str]:
        found = []
        while self.kind == "id":
            found.append(self.take("id", "a parameter"))
        return found

    def binary(self, floor: int) -> Expr:
        left = self.application()
        while self.kind == "op" and self.value in BINARY and BINARY[self.value][0] >= floor:
            op = self.value
            self.pos += 1
            left = calls(Name(op), left, self.binary(BINARY[op][1]))
        return left

    def application(self) -> Expr:
        result = self.atom()
        while self.kind in ("num", "str", "id") or self.value in ("(", "[", "true", "false"):
            result = App(result, self.atom())
        return result

    def sequence(self, close: str) -> tuple[Expr, ...]:
        items: list[Expr] = []
        while not self.accept(close):
            if items:
                self.expect(",")
            items.append(self.expr())
        return tuple(items)

    def atom(self) -> Expr:
        kind, value = self.tokens[self.pos]
        self.pos += 1
        match kind, value:
            case "num", _:
                return Lit(INT)
            case "str", _:
                return Lit(STR)
            case "id", _:
                return Name(value)
            case "kw", "true" | "false":
                return Lit(BOOL)
            case "op", "(":
                items = self.sequence(")")
                return items[0] if len(items) == 1 else Tuple(items)
            case "op", "[":
                result: Expr = Name("[]")
                for item in reversed(self.sequence("]")):
                    result = calls(Name("::"), item, result)
                return result
        self.pos -= 1
        self.fail("an expression")

    def type(self, names: dict[str, Type]) -> Type:
        left = self.type_term(names)
        return arrow(left, self.type(names)) if self.accept("->") else left

    def type_term(self, names: dict[str, Type]) -> Type:
        if self.accept("["):
            item = self.type(names)
            self.expect("]")
            return Con("list", (item,))
        if self.accept("("):
            items = [self.type(names)] if not self.accept(")") else []
            while items and not self.accept(")"):
                self.expect(",")
                items.append(self.type(names))
            return items[0] if len(items) == 1 else Con("*", tuple(items))
        if self.kind == "tvar":
            name = self.take("tvar", "a type")
            # Written variables are constants here, so they match only themselves.
            return names.setdefault(name, Con(name))
        name = self.take("id", "a type")
        if name not in ("int", "bool", "string"):
            raise LangError(f"type: {name} is not a known type")
        return Con(name)


def calls(func: Expr, *args: Expr) -> Expr:
    return reduce(App, args, func)


def lambdas(params: list[str], body: Expr) -> Expr:
    for param in reversed(params):
        body = Lam(param, body)
    return body


# -------------------------------------------------------------- inference

class Checker:
    def __init__(self) -> None:
        self.level = 0
        a, items = Bound(0), Con("list", (Bound(0),))
        self.env: dict[str, Type] = {
            **{op: arrow(INT, INT, INT) for op in "+-*/"},
            **{op: arrow(BOOL, BOOL, BOOL) for op in ("&&", "||")},
            "==": arrow(a, a, BOOL), "<": arrow(INT, INT, BOOL), "<=": arrow(INT, INT, BOOL),
            "[]": items, "::": arrow(a, items, items), "if": arrow(BOOL, a, a, a), "null": arrow(items, BOOL),
            "head": arrow(items, a), "tail": arrow(items, items),
            "fst": arrow(Con("*", (a, Bound(1))), a), "snd": arrow(Con("*", (a, Bound(1))), Bound(1)),
        }

    def fresh(self) -> Var:
        return Var(self.level)

    def instantiate(self, ty: Type, table: dict[int, Type] | None = None) -> Type:
        table = {} if table is None else table
        ty = prune(ty)
        if isinstance(ty, Bound):
            return table.setdefault(ty.index, self.fresh())
        if isinstance(ty, Con) and ty.args:
            return Con(ty.name, tuple(self.instantiate(arg, table) for arg in ty.args))
        return ty

    def generalize(self, ty: Type) -> Type:
        """Quantify the variables created at a deeper level than the current."""
        numbers = count()
        seen: dict[Var, Bound] = {}

        def go(ty: Type) -> Type:
            ty = prune(ty)
            if isinstance(ty, Var) and ty.level > self.level:
                if ty not in seen:
                    seen[ty] = Bound(next(numbers))
                return seen[ty]
            return Con(ty.name, tuple(map(go, ty.args))) if isinstance(ty, Con) else ty

        return go(ty)

    def unify(self, left: Type, right: Type) -> None:
        def go(a: Type, b: Type) -> None:
            a, b = prune(a), prune(b)
            if a is b:
                return
            if isinstance(a, Var):
                self.occurs(a, b)
                a.ref = b
            elif isinstance(b, Var):
                go(b, a)
            elif isinstance(a, Con) and isinstance(b, Con) and (a.name, len(a.args)) == (b.name, len(b.args)):
                for x, y in zip(a.args, b.args):
                    go(x, y)
            else:
                raise LangError("mismatch")
        names: dict[object, str] = {}
        try:
            go(left, right)
        except LangError as exc:
            shown = f"{show(left, names)}  with  {show(right, names)}"
            raise LangError(f"type: cannot match {shown}"
                            + (" (infinite type)" if str(exc) == "infinite" else "")) from None

    def occurs(self, var: Var, ty: Type) -> None:
        ty = prune(ty)
        if ty is var:
            raise LangError("infinite")
        if isinstance(ty, Var):
            ty.level = min(ty.level, var.level)
        elif isinstance(ty, Con):
            for arg in ty.args:
                self.occurs(var, arg)

    def infer(self, expr: Expr, env: dict[str, Type]) -> Type:
        match expr:
            case Name(name):
                if name not in env:
                    raise LangError(f"scope: {name} is not defined")
                return self.instantiate(env[name])
            case Lit(ty):
                return ty
            case Lam(param, body):
                var = self.fresh()
                return arrow(var, self.infer(body, {**env, param: var}))
            case App(func, arg):
                func_type, arg_type, result = self.infer(func, env), self.infer(arg, env), self.fresh()
                self.unify(func_type, arrow(arg_type, result))
                return result
            case Let(name, recursive, value, body):
                return self.infer(body, {**env, name: self.binding(name, recursive, value, env)})
            case Tuple(items):
                return Con("*", tuple(self.infer(item, env) for item in items))

    def binding(self, name: str, recursive: bool, value: Expr, env: dict[str, Type]) -> Type:
        self.level += 1
        try:
            if recursive:
                var = self.fresh()
                self.unify(var, self.infer(value, {**env, name: var}))
                ty: Type = var
            else:
                ty = self.infer(value, env)
        finally:
            self.level -= 1
        return self.generalize(ty)

    # ---------------------------------------------------- one input line

    def statement(self, text: str) -> str:
        parser = Parser(text)
        if parser.accept("check"):
            expr = parser.expr()
            parser.expect(":")
            wanted = parser.type({})
            parser.finish()
            self.unify(self.instantiate(self.binding("it", False, expr, self.env)), wanted)
            return f"ok : {show(wanted)}"
        if parser.accept("let"):
            name, recursive, value = parser.binding()
            if not parser.accept("in"):
                parser.finish()
                self.env[name] = self.binding(name, recursive, value, self.env)
                return f"{name} : {show(self.env[name])}"
            expr = Let(name, recursive, value, parser.expr())
        else:
            expr = parser.expr()
        parser.finish()
        return f"- : {show(self.binding('it', False, expr, self.env))}"


def logical_lines(text: str) -> list[str]:
    found: list[str] = []
    for line in text.splitlines():
        if not line.strip() or line.lstrip().startswith("--"):
            continue
        if line[0].isspace() and found:
            found[-1] += " " + line.strip()
        else:
            found.append(line.strip())
    return found


def main() -> None:
    checker = Checker()
    for line in logical_lines(sys.stdin.read()):
        print(f"> {line}")
        try:
            print(f"  {checker.statement(line)}")
        except LangError as exc:
            print(f"  error: {exc}")


if __name__ == "__main__":
    main()
