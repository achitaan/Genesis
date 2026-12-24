"""Hindley-Milner type inference for a small functional language.

Each input line is a declaration `let [rec] name args = expr` or a bare
expression; both are answered with the inferred type.

    expr  ::= \\x y -> expr | let [rec] f x = expr in expr
            | if expr then expr else expr | operators | application
    atoms ::= integers, "strings", true, false, names, (a, b), [a, b], (e)
"""
from __future__ import annotations

import re
import sys
from collections import ChainMap
from dataclasses import dataclass, field
from itertools import count
from string import ascii_lowercase
from typing import NamedTuple, NoReturn


# ----- types -----

@dataclass(eq=False)
class Var:
    level: int
    link: Type | None = None


@dataclass(frozen=True)
class Con:
    name: str
    args: tuple[Type, ...] = ()


Type = Var | Con

INT, BOOL, STR = Con("int"), Con("bool"), Con("string")


def fn(*parts: Type) -> Type:
    *params, result = parts
    for param in reversed(params):
        result = Con("->", (param, result))
    return result


def list_of(item: Type) -> Type:
    return Con("list", (item,))


def prune(t: Type) -> Type:
    while isinstance(t, Var) and t.link is not None:
        t = t.link
    return t


def show(*types: Type) -> list[str]:
    """Format types together so that shared variables share a letter."""
    names: dict[Var, str] = {}

    def go(t: Type, tight: bool = False) -> str:
        match prune(t):
            case Var() as var:
                if var not in names:
                    n = len(names)
                    names[var] = "'" + ascii_lowercase[n % 26] + (str(n // 26) if n > 25 else "")
                return names[var]
            case Con("->", (a, b)):
                text = f"{go(a, True)} -> {go(b)}"
                return f"({text})" if tight else text
            case Con("*", args):
                return "(" + ", ".join(map(go, args)) + ")"
            case Con("list", (item,)):
                return f"[{go(item)}]"
            case Con(name):
                return name

    return [go(t) for t in types]


# ----- syntax -----

class LangError(Exception):
    pass


class Token(NamedTuple):
    kind: str
    text: str
    column: int


@dataclass
class Lit:
    type: Type


@dataclass
class Name:
    text: str
    column: int


@dataclass
class Lam:
    param: str
    body: Expr


@dataclass
class App:
    func: Expr
    arg: Expr


@dataclass
class Let:
    name: str
    value: Expr
    body: Expr | None
    recursive: bool


@dataclass
class If:
    test: Expr
    yes: Expr
    no: Expr


@dataclass
class Tuple_:
    items: list[Expr]


@dataclass
class List_:
    items: list[Expr]


Expr = Lit | Name | Lam | App | Let | If | Tuple_ | List_

KEYWORDS = {"let", "rec", "in", "if", "then", "else"}
LEXER = re.compile(r"""
    (?P<space>\s+|--.*)
  | (?P<int>\d+)
  | (?P<str>"[^"]*")
  | (?P<name>[a-z_]\w*'?)
  | (?P<op>->|::|\+\+|==|<=|&&|\|\||[-+*<=\\(),\[\]])
""", re.VERBOSE)


def tokenize(source: str) -> list[Token]:
    tokens = []
    position = 0
    while position < len(source):
        found = LEXER.match(source, position)
        if found is None:
            raise LangError(f"column {position + 1}: unexpected {source[position]!r}")
        kind = found.lastgroup or ""
        if kind != "space":
            if found.group() in KEYWORDS:
                kind = "keyword"
            tokens.append(Token(kind, found.group(), position + 1))
        position = found.end()
    tokens.append(Token("end", "end of line", len(source) + 1))
    return tokens


# operator -> (precedence, right associative)
OPERATORS = {
    "||": (1, True), "&&": (2, True), "==": (3, False), "<": (3, False), "<=": (3, False),
    "::": (4, True), "++": (4, True), "+": (5, False), "-": (5, False), "*": (6, False),
}


@dataclass
class Parser:
    tokens: list[Token]
    at: int = field(default=0)

    @property
    def now(self) -> Token:
        return self.tokens[self.at]

    def fail(self, wanted: str) -> NoReturn:
        raise LangError(f"column {self.now.column}: expected {wanted}, found {self.now.text}")

    def accept(self, *texts: str) -> bool:
        if self.now.kind != "str" and self.now.text in texts:
            self.at += 1
            return True
        return False

    def expect(self, text: str) -> None:
        if not self.accept(text):
            self.fail(repr(text))

    def name(self) -> str:
        if self.now.kind != "name":
            self.fail("a name")
        self.at += 1
        return self.tokens[self.at - 1].text

    def program(self) -> Expr:
        expr = self.binding(True) if self.accept("let") else self.expr()
        if self.now.kind != "end":
            self.fail("end of line")
        return expr

    def binding(self, top: bool) -> Expr:
        recursive = self.accept("rec")
        name = self.name()
        params = self.params("=")
        value = curry(params, self.expr())
        if top and self.now.kind == "end":
            return Let(name, value, None, recursive)
        self.expect("in")
        return Let(name, value, self.expr(), recursive)

    def params(self, stop: str) -> list[str]:
        names = []
        while not self.accept(stop):
            names.append(self.name())
        return names

    def expr(self) -> Expr:
        if self.accept("let"):
            return self.binding(False)
        if self.accept("\\"):
            first = self.name()
            return curry([first, *self.params("->")], self.expr())
        if self.accept("if"):
            test = self.expr()
            self.expect("then")
            yes = self.expr()
            self.expect("else")
            return If(test, yes, self.expr())
        return self.operation(1)

    def operation(self, floor: int) -> Expr:
        left = self.application()
        while self.now.kind == "op" and self.now.text in OPERATORS:
            token = self.now
            level, right_first = OPERATORS[token.text]
            if level < floor:
                break
            self.at += 1
            right = self.operation(level if right_first else level + 1)
            left = App(App(Name(token.text, token.column), left), right)
        return left

    def application(self) -> Expr:
        expr = self.atom()
        while self.now.kind in ("int", "str", "name") or self.now.text in ("(", "["):
            expr = App(expr, self.atom())
        return expr

    def atom(self) -> Expr:
        token = self.now
        self.at += 1
        match token:
            case Token("int"):
                return Lit(INT)
            case Token("str"):
                return Lit(STR)
            case Token("name", text, column):
                return Name(text, column)
            case Token("op", "("):
                items = self.items(")")
                return items[0] if len(items) == 1 else Tuple_(items)
            case Token("op", "["):
                return List_(self.items("]"))
        self.at -= 1
        self.fail("an expression")

    def items(self, close: str) -> list[Expr]:
        if self.accept(close):
            return []
        found = [self.expr()]
        while self.accept(","):
            found.append(self.expr())
        self.expect(close)
        return found


def curry(params: list[str], body: Expr) -> Expr:
    for param in reversed(params):
        body = Lam(param, body)
    return body


# ----- inference -----

GENERIC = sys.maxsize       # level of variables that are copied at every use


class Checker:
    def __init__(self) -> None:
        self.level = 0
        g, h = Var(GENERIC), Var(GENERIC)
        self.env: ChainMap[str, Type] = ChainMap({}, {
            "true": BOOL, "false": BOOL, "not": fn(BOOL, BOOL),
            "&&": fn(BOOL, BOOL, BOOL), "||": fn(BOOL, BOOL, BOOL),
            "+": fn(INT, INT, INT), "-": fn(INT, INT, INT), "*": fn(INT, INT, INT),
            "<": fn(INT, INT, BOOL), "<=": fn(INT, INT, BOOL), "==": fn(g, g, BOOL),
            "::": fn(g, list_of(g), list_of(g)),
            "++": fn(list_of(g), list_of(g), list_of(g)),
            "head": fn(list_of(g), g), "tail": fn(list_of(g), list_of(g)),
            "null": fn(list_of(g), BOOL), "length": fn(STR, INT),
            "fst": fn(Con("*", (g, h)), g), "snd": fn(Con("*", (g, h)), h),
        })

    def fresh(self) -> Var:
        return Var(self.level)

    def instantiate(self, t: Type) -> Type:
        copies: dict[Var, Var] = {}

        def go(t: Type) -> Type:
            t = prune(t)
            if isinstance(t, Con):
                return Con(t.name, tuple(map(go, t.args)))
            return copies.setdefault(t, self.fresh()) if t.level == GENERIC else t

        return go(t)

    def generalize(self, t: Type) -> None:
        t = prune(t)
        if isinstance(t, Con):
            for arg in t.args:
                self.generalize(arg)
        elif t.level > self.level:
            t.level = GENERIC

    def unify(self, a: Type, b: Type) -> bool:
        a, b = prune(a), prune(b)
        if a is b:
            return True
        if isinstance(a, Var):
            return self.bind(a, b)
        if isinstance(b, Var):
            return self.bind(b, a)
        return (a.name == b.name and len(a.args) == len(b.args)
                and all(self.unify(x, y) for x, y in zip(a.args, b.args)))

    def bind(self, var: Var, t: Type) -> bool:
        pending = [t]
        while pending:
            part = prune(pending.pop())
            if part is var:
                raise LangError(f"infinite type: {' = '.join(show(var, t))}")
            if isinstance(part, Var):
                part.level = min(part.level, var.level)
            else:
                pending.extend(part.args)
        var.link = t
        return True

    def demand(self, found: Type, wanted: Type, where: str) -> None:
        if not self.unify(found, wanted):
            left, right = show(found, wanted)
            raise LangError(f"{where}: {left} does not match {right}")

    def infer(self, expr: Expr, env: ChainMap[str, Type]) -> Type:
        match expr:
            case Lit(t):
                return t
            case Name(text, column):
                if text not in env:
                    raise LangError(f"column {column}: {text} is not defined")
                return self.instantiate(env[text])
            case Lam(param, body):
                var = self.fresh()
                return fn(var, self.infer(body, env.new_child({param: var})))
            case App(func, arg):
                func_type = prune(self.infer(func, env))
                arg_type = self.infer(arg, env)
                if isinstance(func_type, Con) and func_type.name != "->":
                    raise LangError(f"{show(func_type)[0]} is not a function")
                result = self.fresh()
                if isinstance(func_type, Con):
                    self.demand(arg_type, func_type.args[0], "argument")
                self.demand(func_type, fn(arg_type, result), "call")
                return result
            case Let(name, _, body):
                value = self.binding(expr, env)
                return value if body is None else self.infer(body, env.new_child({name: value}))
            case If(test, yes, no):
                self.demand(self.infer(test, env), BOOL, "condition")
                result = self.infer(yes, env)
                self.demand(self.infer(no, env), result, "else branch")
                return result
            case Tuple_(items):
                return Con("*", tuple(self.infer(item, env) for item in items))
            case List_(items):
                element = self.fresh()
                for item in items:
                    self.demand(self.infer(item, env), element, "list item")
                return list_of(element)

    def binding(self, let: Let, env: ChainMap[str, Type]) -> Type:
        self.level += 1
        try:
            if let.recursive:
                assumed = self.fresh()
                value = self.infer(let.value, env.new_child({let.name: assumed}))
                self.demand(value, assumed, f"recursive use of {let.name}")
            else:
                value = self.infer(let.value, env)
        finally:
            self.level -= 1
        self.generalize(value)
        return value


def main() -> None:
    checker = Checker()
    unnamed = count(1)
    for line in sys.stdin:
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        print(line)
        try:
            expr = Parser(tokenize(line)).program()
            inferred = checker.infer(expr, checker.env)
        except LangError as error:
            print(f"    error: {error}")
            continue
        except RecursionError:
            print("    error: expression is nested too deeply")
            continue
        if isinstance(expr, Let) and expr.body is None:
            name = expr.name
            checker.env[name] = inferred
        else:
            name = f"#{next(unnamed)}"
        print(f"    {name} : {show(inferred)[0]}")


if __name__ == "__main__":
    main()
