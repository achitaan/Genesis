"""A tiny combinator-calculus language with definitions and normal-order reduction.

Statements, one per line ('#' starts a comment):

    def NAME = TERM          define an abbreviation
    def NAME x y = TERM      define with parameters (compiled to S, K, I, B, C)
    eval TERM                reduce to normal form
    trace TERM               show every reduction step
    equal TERM == TERM       compare normal forms
    church TERM              read the result as a Church numeral
    limit N                  set the step budget

Application is left associative and written by juxtaposition: S K K x.
"""

from __future__ import annotations

import re
import sys
from dataclasses import dataclass

TOKEN = re.compile(r"\s*(?:(?P<name>[A-Za-z0-9_']+)|(?P<punct>==|[()=]))")
DEFAULT_LIMIT = 2000
MAX_SIZE = 4000
SHOWN_WIDTH = 72


class LangError(Exception):
    pass


@dataclass(frozen=True)
class Atom:
    name: str


@dataclass(frozen=True)
class App:
    fun: "Term"
    arg: "Term"


Term = Atom | App

# Each primitive: how many arguments it needs and what it rewrites to.
PRIMITIVES = {
    "I": (1, lambda x: x),
    "K": (2, lambda x, y: x),
    "S": (3, lambda x, y, z: App(App(x, z), App(y, z))),
    "B": (3, lambda x, y, z: App(x, App(y, z))),
    "C": (3, lambda x, y, z: App(App(x, z), y)),
    "W": (2, lambda x, y: App(App(x, y), y)),
}


def spine(term: Term) -> tuple[Term, list[Term]]:
    """Split a term into its head atom and the arguments applied to it."""
    args = []
    while isinstance(term, App):
        args.append(term.arg)
        term = term.fun
    args.reverse()
    return term, args


def apply_all(head: Term, args: list[Term]) -> Term:
    for arg in args:
        head = App(head, arg)
    return head


def size(term: Term) -> int:
    total, stack = 0, [term]
    while stack:
        node = stack.pop()
        total += 1
        if isinstance(node, App):
            stack += (node.fun, node.arg)
    return total


def show(term: Term) -> str:
    head, args = spine(term)
    parts = [head.name]
    for arg in args:
        text = show(arg)
        parts.append(f"({text})" if isinstance(arg, App) else text)
    return " ".join(parts)


def shorten(text: str) -> str:
    if len(text) <= SHOWN_WIDTH:
        return text
    return text[: SHOWN_WIDTH - 3] + "..."


def tokenize(source: str) -> list[str]:
    tokens, position = [], 0
    source = source.rstrip()
    while position < len(source):
        match = TOKEN.match(source, position)
        if not match:
            raise LangError(f"unexpected character {source[position:].strip()[0]!r}")
        tokens.append(match["name"] or match["punct"])
        position = match.end()
    return tokens


class Parser:
    def __init__(self, tokens: list[str]) -> None:
        self.tokens = tokens
        self.position = 0

    def peek(self) -> str | None:
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def term(self) -> Term:
        result = self.atom()
        while self.peek() not in (None, ")", "==", "="):
            result = App(result, self.atom())
        return result

    def atom(self) -> Term:
        token = self.peek()
        if token is None:
            raise LangError("unexpected end of term")
        self.position += 1
        if token == "(":
            inner = self.term()
            if self.peek() != ")":
                raise LangError("missing ')'")
            self.position += 1
            return inner
        if token in (")", "=", "=="):
            raise LangError(f"unexpected {token!r}")
        return Atom(token)

    def finish(self) -> None:
        if self.peek() is not None:
            raise LangError(f"trailing {self.peek()!r}")


def parse_term(tokens: list[str]) -> Term:
    parser = Parser(tokens)
    term = parser.term()
    parser.finish()
    return term


def occurs(name: str, term: Term) -> bool:
    match term:
        case Atom(other):
            return other == name
        case App(fun, arg):
            return occurs(name, fun) or occurs(name, arg)


def abstract(name: str, term: Term) -> Term:
    """Bracket abstraction: build T with `T name` reducing to `term`."""
    if not occurs(name, term):
        return App(Atom("K"), term)
    if term == Atom(name):
        return Atom("I")
    fun, arg = term.fun, term.arg
    in_fun, in_arg = occurs(name, fun), occurs(name, arg)
    if not in_fun and arg == Atom(name):
        return fun  # eta: no need to pass the argument through anything
    if not in_fun:
        return App(App(Atom("B"), fun), abstract(name, arg))
    if not in_arg:
        return App(App(Atom("C"), abstract(name, fun)), arg)
    return App(App(Atom("S"), abstract(name, fun)), abstract(name, arg))


class Machine:
    def __init__(self) -> None:
        self.definitions: dict[str, Term] = {}
        self.limit = DEFAULT_LIMIT

    def step(self, term: Term) -> tuple[Term, str] | None:
        """Perform the leftmost-outermost reduction, or None if in normal form."""
        head, args = spine(term)
        name = head.name
        if name in PRIMITIVES:
            arity, rule = PRIMITIVES[name]
            if len(args) >= arity:
                return apply_all(rule(*args[:arity]), args[arity:]), name
        elif name in self.definitions:
            return apply_all(self.definitions[name], args), name
        for index, arg in enumerate(args):
            reduced = self.step(arg)
            if reduced is not None:
                args[index] = reduced[0]
                return apply_all(head, args), reduced[1]
        return None

    def reductions(self, term: Term):
        """Yield (rule, term) after each step, enforcing the budgets."""
        for _ in range(self.limit):
            result = self.step(term)
            if result is None:
                return
            term, rule = result
            if size(term) > MAX_SIZE:
                raise LangError(f"term grew beyond {MAX_SIZE} nodes")
            yield rule, term
        if self.step(term) is not None:
            raise LangError(f"no normal form within {self.limit} steps")

    def normalise(self, term: Term) -> tuple[Term, int]:
        steps = 0
        for _, term in self.reductions(term):
            steps += 1
        return term, steps

    def church_value(self, term: Term) -> int:
        """Apply a numeral to fresh symbols and count the resulting applications."""
        # '?' cannot be typed by the user, so these atoms can never collide.
        succ, zero = Atom("?f"), Atom("?x")
        result, _ = self.normalise(App(App(term, succ), zero))
        count = 0
        while isinstance(result, App) and result.fun == succ:
            count += 1
            result = result.arg
        if result != zero:
            raise LangError("result is not a Church numeral")
        return count

    def define(self, tokens: list[str]) -> str:
        if "=" not in tokens:
            raise LangError("definition needs '='")
        split = tokens.index("=")
        header, body = tokens[:split], tokens[split + 1 :]
        if not header:
            raise LangError("definition needs a name")
        name, *parameters = header
        if name in PRIMITIVES:
            raise LangError(f"{name} is built in")
        if name in self.definitions:
            raise LangError(f"{name} is already defined")
        if len(set(parameters)) != len(parameters):
            raise LangError("repeated parameter name")
        term = parse_term(body)
        if occurs(name, term):
            raise LangError(f"{name} refers to itself; use a fixed-point combinator")
        for parameter in reversed(parameters):
            term = abstract(parameter, term)
        self.definitions[name] = term
        return f"{name} := {shorten(show(term))}"

    def execute(self, line: str) -> list[str]:
        keyword, _, rest = line.partition(" ")
        tokens = tokenize(rest)
        match keyword:
            case "def":
                return [self.define(tokens)]
            case "eval":
                result, steps = self.normalise(parse_term(tokens))
                return [f"{rest.strip()}  ->  {shorten(show(result))}  [{steps} steps]"]
            case "trace":
                term = parse_term(tokens)
                output = [f"trace {show(term)}"]
                for number, (rule, term) in enumerate(self.reductions(term), 1):
                    output.append(f"  {number:>3} {rule:<6} {shorten(show(term))}")
                return output
            case "equal":
                if tokens.count("==") != 1:
                    raise LangError("equal needs exactly one '=='")
                split = tokens.index("==")
                left, _ = self.normalise(parse_term(tokens[:split]))
                right, _ = self.normalise(parse_term(tokens[split + 1 :]))
                if left == right:
                    return [f"{rest.strip()}: yes"]
                return [f"{rest.strip()}: no ({shorten(show(left))} vs {shorten(show(right))})"]
            case "church":
                value = self.church_value(parse_term(tokens))
                return [f"{rest.strip()} is the numeral {value}"]
            case "limit":
                if len(tokens) != 1 or not tokens[0].isdecimal() or int(tokens[0]) == 0:
                    raise LangError("limit needs a positive number")
                self.limit = int(tokens[0])
                return [f"step limit {self.limit}"]
        raise LangError(f"unknown statement {keyword!r}")


def main() -> None:
    machine = Machine()
    failures = 0
    for number, raw in enumerate(sys.stdin.read().splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        try:
            print("\n".join(machine.execute(line)))
        except RecursionError:
            failures += 1
            print(f"error on line {number}: term is nested too deeply")
        except LangError as error:
            failures += 1
            print(f"error on line {number}: {error}")
    print(f"-- {len(machine.definitions)} definitions, {failures} errors")


if __name__ == "__main__":
    main()
