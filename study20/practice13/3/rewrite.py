"""A small term rewriting language.

Statements, one per line:
    rule NAME: PATTERN => REPLACEMENT [if CONDITION]
    eval TERM
    trace TERM
    rules

Terms are integers, symbols, ?variables and calls like f(x, g(y)).
Rewriting is innermost-first; rules are tried in the order they were given.
The calls add, sub, mul, div, mod, lt and eq are computed on integers.
"""

import re
import sys
from dataclasses import dataclass

TOKEN = re.compile(r"\s*(=>|-?\d+|\??[A-Za-z_]\w*|[(),:])")
STEP_LIMIT = 400
SIZE_LIMIT = 200

BUILTINS = {
    "add": lambda a, b: a + b,
    "sub": lambda a, b: a - b,
    "mul": lambda a, b: a * b,
    "div": lambda a, b: a // b,
    "mod": lambda a, b: a % b,
    "lt": lambda a, b: "true" if a < b else "false",
    "eq": lambda a, b: "true" if a == b else "false",
}


class RewriteError(Exception):
    pass


@dataclass(frozen=True)
class Var:
    name: str


@dataclass(frozen=True)
class Call:
    head: str
    args: tuple


# A term is an int, a str (symbol), a Var or a Call.


def show(term):
    if isinstance(term, Var):
        return "?" + term.name
    if isinstance(term, Call):
        return f"{term.head}({', '.join(map(show, term.args))})"
    return str(term)


def size(term):
    if isinstance(term, Call):
        return 1 + sum(map(size, term.args))
    return 1


def variables(term):
    if isinstance(term, Var):
        return {term.name}
    if isinstance(term, Call):
        return set().union(*map(variables, term.args)) if term.args else set()
    return set()


def tokenize(text):
    text = text.rstrip()
    tokens, position = [], 0
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise RewriteError(f"unexpected character {text[position:].strip()[0]!r}")
        tokens.append(match.group(1))
        position = match.end()
    return tokens


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def take(self, expected=None):
        token = self.peek()
        if token is None:
            raise RewriteError("unexpected end of line")
        if expected and token != expected:
            raise RewriteError(f"expected {expected!r}, found {token!r}")
        self.index += 1
        return token

    def term(self):
        token = self.take()
        if token.lstrip("-").isdigit():
            return int(token)
        if token.startswith("?"):
            return Var(token[1:])
        if not (token[0].isalpha() or token[0] == "_"):
            raise RewriteError(f"expected a term, found {token!r}")
        if self.peek() != "(":
            return token
        self.take("(")
        args = []
        while self.peek() != ")":
            args.append(self.term())
            if self.peek() != ")":
                self.take(",")
        self.take(")")
        return Call(token, tuple(args))

    def finish(self):
        if self.peek() is not None:
            raise RewriteError(f"unexpected {self.peek()!r}")


@dataclass
class Rule:
    name: str
    pattern: Call
    replacement: object
    condition: object = None
    uses: int = 0

    def __str__(self):
        text = f"{self.name}: {show(self.pattern)} => {show(self.replacement)}"
        if self.condition is not None:
            text += f" if {show(self.condition)}"
        return text


def match(pattern, term, bindings):
    """Extend bindings so that pattern equals term; report success."""
    if isinstance(pattern, Var):
        if pattern.name in bindings:
            return bindings[pattern.name] == term
        bindings[pattern.name] = term
        return True
    if isinstance(pattern, Call):
        return (isinstance(term, Call)
                and pattern.head == term.head
                and len(pattern.args) == len(term.args)
                and all(match(p, t, bindings) for p, t in zip(pattern.args, term.args)))
    return type(pattern) is type(term) and pattern == term


def substitute(term, bindings):
    if isinstance(term, Var):
        return bindings[term.name]
    if isinstance(term, Call):
        return Call(term.head, tuple(substitute(a, bindings) for a in term.args))
    return term


class Engine:
    def __init__(self):
        self.rules = []
        self.steps = 0

    def add_rule(self, rule):
        if any(r.name == rule.name for r in self.rules):
            raise RewriteError(f"rule {rule.name} already defined")
        if not isinstance(rule.pattern, Call):
            raise RewriteError("a pattern must be a call")
        if rule.pattern.head in BUILTINS:
            raise RewriteError(f"cannot redefine builtin {rule.pattern.head}")
        needed = variables(rule.replacement) | variables(rule.condition)
        unbound = needed - variables(rule.pattern)
        if unbound:
            raise RewriteError(f"unbound variable ?{min(unbound)}")
        self.rules.append(rule)

    def count_step(self):
        self.steps += 1
        if self.steps > STEP_LIMIT:
            raise RewriteError(f"no normal form within {STEP_LIMIT} steps")

    def apply_builtin(self, term):
        if len(term.args) != 2 or not all(type(a) is int for a in term.args):
            return None
        try:
            result = BUILTINS[term.head](*term.args)
        except ZeroDivisionError:
            raise RewriteError(f"division by zero in {show(term)}") from None
        if isinstance(result, int) and abs(result) >= 10**30:
            raise RewriteError("number too large")
        return result

    def rewrite_root(self, term, depth):
        """Return (rule name, new term), or None if nothing applies."""
        if term.head in BUILTINS:
            result = self.apply_builtin(term)
            return None if result is None else (term.head, result)
        for rule in self.rules:
            bindings = {}
            if not match(rule.pattern, term, bindings):
                continue
            if rule.condition is not None:
                guard = substitute(rule.condition, bindings)
                if self.normalize(guard, None, depth + 1) != "true":
                    continue
            rule.uses += 1
            return rule.name, substitute(rule.replacement, bindings)
        return None

    def normalize(self, term, trace, depth=0):
        if depth > 80:
            raise RewriteError("term nests too deeply")
        while isinstance(term, Call):
            args = tuple(self.normalize(a, trace, depth + 1) for a in term.args)
            term = Call(term.head, args)
            if size(term) > SIZE_LIMIT:
                raise RewriteError("term grew too large")
            step = self.rewrite_root(term, depth)
            if step is None:
                break
            self.count_step()
            name, result = step
            if trace is not None:
                trace.append(f"  [{name}] {show(term)} -> {show(result)}")
            term = result
        return term


def statement(engine, keyword, rest):
    parser = Parser(tokenize(rest))
    if keyword == "rule":
        name = parser.take()
        parser.take(":")
        pattern = parser.term()
        parser.take("=>")
        replacement = parser.term()
        condition = None
        if parser.peek() == "if":
            parser.take()
            condition = parser.term()
        parser.finish()
        engine.add_rule(Rule(name, pattern, replacement, condition))
    elif keyword in ("eval", "trace"):
        term = parser.term()
        parser.finish()
        if variables(term):
            raise RewriteError("cannot evaluate a term with variables")
        engine.steps = 0
        trace = [] if keyword == "trace" else None
        result = engine.normalize(term, trace)
        if trace is not None:
            print(f"trace {show(term)}")
            for entry in trace:
                print(entry)
        print(f"{show(term)} = {show(result)}  ({engine.steps} steps)")
    elif keyword == "rules":
        parser.finish()
        for rule in engine.rules:
            print(f"  {rule}")
    else:
        raise RewriteError(f"unknown statement {keyword!r}")


def main():
    engine = Engine()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        line = line.split("#", 1)[0].strip()
        if not line:
            continue
        keyword, _, rest = line.partition(" ")
        try:
            statement(engine, keyword, rest)
        except RewriteError as exc:
            print(f"error (line {number}): {exc}")
    unused = [r.name for r in engine.rules if not r.uses]
    print(f"{len(engine.rules)} rules; never used: {', '.join(unused) or 'none'}")


if __name__ == "__main__":
    main()
