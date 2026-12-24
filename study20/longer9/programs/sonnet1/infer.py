#!/usr/bin/env python3
"""Hindley-Milner type inference for a small functional language.

The program reads commands from stdin (assume, let, type, find).  Each line is
tokenised, parsed into a small syntax tree and only then type checked, so that
lexical and syntax errors are always reported before type errors.
"""

import re
import sys
from dataclasses import dataclass


class LineError(Exception):
    """An error to be reported for the current input line."""


def column_error(column, message):
    return LineError(f"column {column}: {message}")


# ---------------------------------------------------------------- tokens

KEYWORDS = frozenset(
    ["let", "rec", "in", "if", "then", "else", "case", "of", "true", "false"])

TOKEN_PATTERN = re.compile(
    r"""(?P<name>[a-z][a-z0-9]*)
      | (?P<number>[0-9]+)
      | (?P<text>"[^"]*")
      | (?P<sign>->|::|==|&&|\|\||[\\.()\[\],:=+\-*<|])""",
    re.VERBOSE)


@dataclass(frozen=True)
class Token:
    kind: str       # "name", "number", "text", "sign", "keyword" or "end"
    value: str
    column: int


def tokenize(line, start):
    """Cut line[start:] into tokens, ending with an "end" token."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise column_error(position + 1,
                               f"unexpected character {line[position]}")
        kind, value = match.lastgroup, match.group()
        if kind == "name" and value in KEYWORDS:
            kind = "keyword"
        tokens.append(Token(kind, value, position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


# ---------------------------------------------------------------- types

GENERIC = -1    # level of a generalised ("for all") variable


class TypeVar:
    def __init__(self, level):
        self.level = level
        self.bound = None       # the type this variable stands for, if any


class TypeCon:
    """A type constructor: int, bool, text, list, tuple, -> or a rigid name."""

    def __init__(self, name, args=()):
        self.name = name
        self.args = tuple(args)


INT = TypeCon("int")
BOOL = TypeCon("bool")
TEXT = TypeCon("text")


def list_of(item):
    return TypeCon("list", [item])


def function(parameter, result):
    return TypeCon("->", [parameter, result])


def resolve(type_):
    while isinstance(type_, TypeVar) and type_.bound is not None:
        type_ = type_.bound
    return type_


def variables_of(type_):
    """All unbound variables in a type, each once (types may share parts)."""
    seen = set()
    stack = [type_]
    while stack:
        current = resolve(stack.pop())
        if current in seen:
            continue
        seen.add(current)
        if isinstance(current, TypeVar):
            yield current
        else:
            stack.extend(current.args)


class Mismatch(Exception):
    pass


def unify(left, right):
    """Make two types equal.  On failure nothing is changed."""
    bindings, lowered, done = [], [], set()

    def bind(variable, type_):
        inner = list(variables_of(type_))
        if variable in inner:
            raise Mismatch
        for other in inner:
            if other.level > variable.level:
                lowered.append((other, other.level))
                other.level = variable.level
        variable.bound = type_
        bindings.append(variable)

    def visit(a, b):
        a, b = resolve(a), resolve(b)
        if a is b or (a, b) in done:
            return
        if isinstance(a, TypeVar):
            bind(a, b)
        elif isinstance(b, TypeVar):
            bind(b, a)
        elif a.name != b.name or len(a.args) != len(b.args):
            raise Mismatch
        else:
            for x, y in zip(a.args, b.args):
                visit(x, y)
        done.add((a, b))

    try:
        visit(left, right)
    except Mismatch:
        for variable in bindings:
            variable.bound = None
        for variable, level in reversed(lowered):
            variable.level = level
        raise


def generalize(type_, level):
    for variable in variables_of(type_):
        if variable.level > level:
            variable.level = GENERIC


def instantiate(type_, level):
    """A copy of type_ with new variables for all its general variables."""
    copies = {}

    def copy(current):
        current = resolve(current)
        if current not in copies:
            if isinstance(current, TypeVar):
                copies[current] = (TypeVar(level) if current.level == GENERIC
                                   else current)
            else:
                copies[current] = TypeCon(current.name,
                                          [copy(a) for a in current.args])
        return copies[current]

    return copy(type_)


def variable_name(index):
    round_, letter = divmod(index, 26)
    return chr(ord("a") + letter) + (str(round_) if round_ else "")


def format_type(type_, names=None):
    """Text of a type; pass the same dict to share variable names."""
    names = {} if names is None else names

    def show(current):
        current = resolve(current)
        if isinstance(current, TypeVar):
            if current not in names:
                names[current] = variable_name(len(names))
            return names[current]
        if current.name == "list":
            return f"[{show(current.args[0])}]"
        if current.name == "tuple":
            return f"({', '.join(show(a) for a in current.args)})"
        if current.name == "->":
            parameter, result = current.args
            left = show(parameter)
            inner = resolve(parameter)
            if isinstance(inner, TypeCon) and inner.name == "->":
                left = f"({left})"
            return f"{left} -> {show(result)}"
        return current.name

    return show(type_)


def matches(pattern, target):
    """Whether replacing variables of pattern can give exactly target."""
    replaced = {}

    def same(a, b):
        return a.name == b.name and len(a.args) == len(b.args) and all(
            same(x, y) for x, y in zip(a.args, b.args))

    def match(p, t):
        p = resolve(p)
        if isinstance(p, TypeVar):
            if p in replaced:
                return same(replaced[p], t)
            replaced[p] = t
            return True
        return p.name == t.name and len(p.args) == len(t.args) and all(
            match(x, y) for x, y in zip(p.args, t.args))

    return match(pattern, target)


# ---------------------------------------------------------------- syntax

@dataclass
class Node:
    """An expression.  `column` is that of its first token, brackets included.

    kind / parts:
      literal (type,)            name (name,)          apply (function, arg)
      operator (sign, a, b)      tuple (items,)        list (items,)
      if (cond, then, else)      lambda (names, body)
      let (recursive, name, value, body)
      case (subject, empty, head, tail, nonempty)
    """
    kind: str
    column: int
    parts: tuple


class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.index = 0

    @property
    def token(self):
        return self.tokens[self.index]

    def fail(self):
        token = self.token
        if token.kind == "end":
            raise LineError("unexpected end of line")
        raise column_error(token.column, f"unexpected {token.value}")

    def advance(self):
        token = self.token
        self.index += 1
        return token

    def at(self, value):
        return self.token.kind in ("sign", "keyword") and self.token.value == value

    def accept(self, value):
        if self.at(value):
            self.advance()
            return True
        return False

    def expect(self, value):
        if not self.at(value):
            self.fail()
        return self.advance()

    def name(self):
        if self.token.kind != "name":
            self.fail()
        return self.advance().value

    def finish(self):
        if self.token.kind != "end":
            self.fail()

    # -- expressions

    def expression(self):
        column = self.token.column
        if self.accept("\\"):
            names = [self.name()]
            while self.token.kind == "name":
                names.append(self.name())
            self.expect(".")
            return Node("lambda", column, (names, self.expression()))
        if self.accept("let"):
            recursive = self.accept("rec")
            name = self.name()
            self.expect("=")
            value = self.expression()
            self.expect("in")
            return Node("let", column,
                        (recursive, name, value, self.expression()))
        if self.accept("if"):
            condition = self.expression()
            self.expect("then")
            then = self.expression()
            self.expect("else")
            return Node("if", column, (condition, then, self.expression()))
        if self.accept("case"):
            return self.case_expression(column)
        return self.disjunction()

    def case_expression(self, column):
        subject = self.expression()
        for sign in ("of", "[", "]", "->"):
            self.expect(sign)
        empty = self.expression()
        self.expect("|")
        head = self.name()
        self.expect("::")
        tail = self.name()
        self.expect("->")
        return Node("case", column,
                    (subject, empty, head, tail, self.expression()))

    def binary(self, sign, left, right):
        return Node("operator", left.column, (sign, left, right))

    def left_associative(self, signs, operand):
        result = operand()
        while any(self.at(sign) for sign in signs):
            sign = self.advance().value
            result = self.binary(sign, result, operand())
        return result

    def disjunction(self):
        return self.left_associative(["||"], self.conjunction)

    def conjunction(self):
        return self.left_associative(["&&"], self.comparison)

    def comparison(self):
        left = self.cons()
        if self.at("==") or self.at("<"):
            sign = self.advance().value
            return self.binary(sign, left, self.cons())
        return left

    def cons(self):
        left = self.sum()
        if self.accept("::"):
            return self.binary("::", left, self.cons())
        return left

    def sum(self):
        return self.left_associative(["+", "-"], self.product)

    def product(self):
        return self.left_associative(["*"], self.application)

    def starts_atom(self):
        return (self.token.kind in ("name", "number", "text")
                or any(self.at(v) for v in ("true", "false", "(", "[")))

    def application(self):
        result = self.atom()
        while self.starts_atom():
            result = Node("apply", result.column, (result, self.atom()))
        return result

    def atom(self):
        if not self.starts_atom():
            self.fail()
        token = self.advance()
        column = token.column
        if token.kind == "number":
            return Node("literal", column, (INT,))
        if token.kind == "text":
            return Node("literal", column, (TEXT,))
        if token.kind == "name":
            return Node("name", column, (token.value,))
        if token.value in ("true", "false"):
            return Node("literal", column, (BOOL,))
        if token.value == "(":
            items = self.separated(self.expression)
            self.expect(")")
            if len(items) > 1:
                return Node("tuple", column, (items,))
            items[0].column = column
            return items[0]
        items = [] if self.at("]") else self.separated(self.expression)
        self.expect("]")
        return Node("list", column, (items,))

    def separated(self, item):
        items = [item()]
        while self.accept(","):
            items.append(item())
        return items

    # -- types

    def type(self, variable):
        """Parse a type; `variable` turns a one-letter name into a type."""
        left = self.simple_type(variable)
        if self.accept("->"):
            return function(left, self.type(variable))
        return left

    def simple_type(self, variable):
        token = self.token
        if token.kind == "name":
            basic = {"int": INT, "bool": BOOL, "text": TEXT}.get(token.value)
            if basic is None and len(token.value) != 1:
                self.fail()
            self.advance()
            return basic or variable(token.value)
        if self.accept("["):
            item = self.type(variable)
            self.expect("]")
            return list_of(item)
        self.expect("(")
        items = self.separated(lambda: self.type(variable))
        self.expect(")")
        return TypeCon("tuple", items) if len(items) > 1 else items[0]


# ---------------------------------------------------------------- inference

class Inference:
    """Type checking of one expression against the global environment."""

    def __init__(self, globals_):
        self.globals = globals_

    def compare(self, node, expected, scope, level):
        """Work out the type of node and make it equal to `expected`."""
        found = self.infer(node, scope, level)
        try:
            unify(found, expected)
        except Mismatch:
            names = {}
            expected_text = format_type(expected, names)
            found_text = format_type(found, names)
            raise column_error(
                node.column,
                f"expected {expected_text}, found {found_text}") from None

    def infer(self, node, scope, level):
        return getattr(self, "infer_" + node.kind)(node, scope, level)

    def infer_literal(self, node, scope, level):
        return node.parts[0]

    def infer_name(self, node, scope, level):
        name = node.parts[0]
        type_ = scope.get(name) or self.globals.get(name)
        if type_ is None:
            raise column_error(node.column, f"unknown name {name}")
        return instantiate(type_, level)

    def infer_apply(self, node, scope, level):
        callee, argument = node.parts
        type_ = resolve(self.infer(callee, scope, level))
        if isinstance(type_, TypeVar):
            shape = function(TypeVar(type_.level), TypeVar(type_.level))
            type_.bound = shape
            type_ = shape
        if type_.name != "->":
            raise column_error(callee.column,
                               f"{format_type(type_)} is not a function")
        parameter, result = type_.args
        self.compare(argument, parameter, scope, level)
        return result

    def infer_operator(self, node, scope, level):
        sign, left, right = node.parts
        if sign == "==":
            self.compare(right, self.infer(left, scope, level), scope, level)
            return BOOL
        if sign == "::":
            result = list_of(self.infer(left, scope, level))
            self.compare(right, result, scope, level)
            return result
        operand = BOOL if sign in ("&&", "||") else INT
        self.compare(left, operand, scope, level)
        self.compare(right, operand, scope, level)
        return INT if sign in ("+", "-", "*") else BOOL

    def infer_tuple(self, node, scope, level):
        return TypeCon("tuple",
                       [self.infer(n, scope, level) for n in node.parts[0]])

    def infer_list(self, node, scope, level):
        items = node.parts[0]
        if not items:
            return list_of(TypeVar(level))
        first = self.infer(items[0], scope, level)
        for item in items[1:]:
            self.compare(item, first, scope, level)
        return list_of(first)

    def infer_if(self, node, scope, level):
        condition, then, otherwise = node.parts
        self.compare(condition, BOOL, scope, level)
        result = self.infer(then, scope, level)
        self.compare(otherwise, result, scope, level)
        return result

    def infer_lambda(self, node, scope, level):
        names, body = node.parts
        parameters = [TypeVar(level) for _ in names]
        inner = {**scope, **dict(zip(names, parameters))}
        result = self.infer(body, inner, level)
        for parameter in reversed(parameters):
            result = function(parameter, result)
        return result

    def infer_case(self, node, scope, level):
        subject, empty, head, tail, nonempty = node.parts
        item = TypeVar(level)
        self.compare(subject, list_of(item), scope, level)
        result = self.infer(empty, scope, level)
        inner = {**scope, head: item}
        inner[tail] = list_of(item)
        self.compare(nonempty, result, inner, level)
        return result

    def infer_let(self, node, scope, level):
        recursive, name, value, body = node.parts
        type_ = self.definition(recursive, name, value, scope, level)
        return self.infer(body, {**scope, name: type_}, level)

    def definition(self, recursive, name, value, scope, level):
        """The generalised type of `let [rec] name = value`."""
        if recursive:
            type_ = TypeVar(level + 1)
            self.compare(value, type_, {**scope, name: type_}, level + 1)
        else:
            type_ = self.infer(value, scope, level + 1)
        generalize(type_, level)
        return type_


# ---------------------------------------------------------------- commands

class Session:
    """The names defined so far and the commands working on them."""

    def __init__(self):
        self.names = {}     # keeps the order in which names first got a type

    def execute(self, line):
        """Run one command; return the output lines."""
        start = len(line) - len(line.lstrip(" "))
        command = line[start:].split(" ", 1)[0]
        handlers = {"assume": self.assume, "let": self.let,
                    "type": self.type_of, "find": self.find}
        if command not in handlers:
            raise LineError(f"unknown command {command}")
        parser = Parser(tokenize(line, start + len(command)))
        return handlers[command](parser)

    def assume(self, parser):
        name = parser.name()
        parser.expect(":")
        variables = {}
        type_ = parser.type(
            lambda v: variables.setdefault(v, TypeVar(GENERIC)))
        parser.finish()
        self.names[name] = type_
        return []

    def let(self, parser):
        recursive = parser.accept("rec")
        name = parser.name()
        parser.expect("=")
        value = parser.expression()
        parser.finish()
        type_ = Inference(self.names).definition(recursive, name, value, {}, 0)
        self.names[name] = type_
        return [f"{name} : {format_type(type_)}"]

    def type_of(self, parser):
        expression = parser.expression()
        parser.finish()
        return [format_type(Inference(self.names).infer(expression, {}, 0))]

    def find(self, parser):
        wanted = parser.type(lambda v: TypeCon("'" + v))
        parser.finish()
        found = [f"{name} : {format_type(type_)}"
                 for name, type_ in self.names.items()
                 if matches(type_, wanted)]
        return found or ["nothing found"]


def main():
    sys.setrecursionlimit(100_000)
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        line = line.rstrip(" ")
        stripped = line.lstrip(" ")
        if not stripped or stripped.startswith("#"):
            continue
        try:
            for output in session.execute(line):
                print(output)
        except LineError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
