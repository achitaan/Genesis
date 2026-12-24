"""Hindley-Milner type inference for a small functional language.

Reads commands (assume, let, type, find) from standard input and prints the
results. Nothing is ever evaluated. The stages are: tokenize, parse into a
syntax tree, then infer types.
"""

import re
import sys
from collections import ChainMap
from dataclasses import dataclass


class CommandError(Exception):
    """A command failed; the message is printed after the line number."""


def column_error(column, message):
    return CommandError(f"column {column}: {message}")


# --- Tokens -----------------------------------------------------------------

KEYWORDS = frozenset("let rec in if then else case of true false".split())

TOKEN_PATTERN = re.compile(
    r"(?P<name>[a-z][a-z0-9]*)"
    r"|(?P<number>[0-9]+)"
    r'|(?P<text>"[^"]*")'
    r"|(?P<sign>->|::|==|&&|\|\||[\\.()\[\],:=+\-*<|])"
)


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "number", "text", "sign" or "keyword"
    value: str
    column: int


def tokenize(line, start):
    """Cut line[start:] into tokens; columns refer to the whole line."""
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
    return tokens


# --- Syntax tree ------------------------------------------------------------

@dataclass
class Node:
    column: int  # column of the first token, brackets included


@dataclass
class Literal(Node):
    type_name: str


@dataclass
class Name(Node):
    name: str


@dataclass
class Apply(Node):
    function: Node
    argument: Node


@dataclass
class Binary(Node):
    operator: str
    left: Node
    right: Node


@dataclass
class TupleExpr(Node):
    parts: list


@dataclass
class ListExpr(Node):
    elements: list


@dataclass
class Lambda(Node):
    parameters: list
    body: Node


@dataclass
class Let(Node):
    recursive: bool
    name: str
    value: Node
    body: Node


@dataclass
class If(Node):
    condition: Node
    then: Node
    otherwise: Node


@dataclass
class Case(Node):
    subject: Node
    empty_branch: Node
    head: str
    tail: str
    cons_branch: Node


# --- Types ------------------------------------------------------------------

class Var:
    """A type variable; `ref` is set once it has been replaced by a type."""

    __slots__ = ("ref",)

    def __init__(self):
        self.ref = None


@dataclass(frozen=True)
class Con:
    """A constructed type: int, bool, text, list, tuple or fun.

    Rigid variables (written by the user in `find`) are constructors whose
    name starts with an apostrophe.
    """

    name: str
    args: tuple = ()


INT, BOOL, TEXT = Con("int"), Con("bool"), Con("text")


def list_of(element):
    return Con("list", (element,))


def function(parameter, result):
    return Con("fun", (parameter, result))


def prune(t):
    """Follow replaced variables to the type they now stand for."""
    while isinstance(t, Var) and t.ref is not None:
        t = t.ref
    return t


def free_variables(t):
    """All variables occurring in t."""
    found, seen, stack = set(), set(), [t]
    while stack:
        current = prune(stack.pop())
        if id(current) in seen:
            continue
        seen.add(id(current))
        if isinstance(current, Var):
            found.add(current)
        else:
            stack.extend(current.args)
    return found


class Mismatch(Exception):
    pass


def _unify(a, b, trail, done):
    a, b = prune(a), prune(b)
    if a is b or (id(a), id(b)) in done:
        return
    if isinstance(b, Var) and not isinstance(a, Var):
        a, b = b, a
    if isinstance(a, Var):
        if a in free_variables(b):
            raise Mismatch
        a.ref = b
        trail.append(a)
        return
    if a.name != b.name or len(a.args) != len(b.args):
        raise Mismatch
    for left, right in zip(a.args, b.args):
        _unify(left, right, trail, done)
    done.add((id(a), id(b)))


def unify(a, b):
    """Make a and b equal, or change nothing and return False."""
    trail = []
    try:
        _unify(a, b, trail, set())
    except Mismatch:
        for variable in trail:
            variable.ref = None
        return False
    return True


def variable_name(index):
    round_number, letter = divmod(index, 26)
    return chr(ord("a") + letter) + (str(round_number) if round_number else "")


def format_type(t, names):
    """Print a type; `names` keeps variable names across several types."""
    t = prune(t)
    if isinstance(t, Var):
        if t not in names:
            names[t] = variable_name(len(names))
        return names[t]
    if t.name == "list":
        return f"[{format_type(t.args[0], names)}]"
    if t.name == "tuple":
        return "(" + ", ".join(format_type(a, names) for a in t.args) + ")"
    if t.name == "fun":
        parameter, result = t.args
        left = format_type(parameter, names)
        parameter = prune(parameter)
        if isinstance(parameter, Con) and parameter.name == "fun":
            left = f"({left})"
        return f"{left} -> {format_type(result, names)}"
    return t.name.lstrip("'")


def mismatch(column, expected, actual):
    """The error for two types that cannot be made equal."""
    names = {}  # naming runs on from the first type to the second
    wanted = format_type(expected, names)
    found = format_type(actual, names)
    return column_error(column, f"expected {wanted}, found {found}")


@dataclass
class Scheme:
    """A type together with its general variables."""

    general: frozenset
    type: object

    def instantiate(self):
        if not self.general:
            return self.type
        copies = {v: Var() for v in self.general}
        cache = {}

        def copy(t):
            t = prune(t)
            if isinstance(t, Var):
                return copies.get(t, t)
            if id(t) not in cache:
                cache[id(t)] = Con(t.name, tuple(copy(a) for a in t.args))
            return cache[id(t)]

        return copy(self.type)


def monomorphic(t):
    return Scheme(frozenset(), t)


# --- Parser -----------------------------------------------------------------

class Parser:
    """Recursive descent parser over one command's tokens."""

    BASE_TYPES = {"int": INT, "bool": BOOL, "text": TEXT}

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def fail(self):
        token = self.peek()
        if token is None:
            raise CommandError("unexpected end of line")
        raise column_error(token.column, f"unexpected {token.value}")

    def at(self, value):
        token = self.peek()
        return (token is not None and token.kind in ("sign", "keyword")
                and token.value == value)

    def accept(self, value):
        if self.at(value):
            self.position += 1
            return True
        return False

    def expect(self, value):
        if not self.accept(value):
            self.fail()

    def take(self):
        token = self.peek()
        self.position += 1
        return token

    def name(self):
        token = self.peek()
        if token is None or token.kind != "name":
            self.fail()
        return self.take().value

    def finish(self, result):
        if self.peek() is not None:
            self.fail()
        return result

    def expression(self):
        token = self.peek()
        if token is None:
            self.fail()
        column = token.column
        if self.accept("\\"):
            parameters = [self.name()]
            while not self.accept("."):
                parameters.append(self.name())
            return Lambda(column, parameters, self.expression())
        if self.accept("let"):
            recursive = self.accept("rec")
            name = self.name()
            self.expect("=")
            value = self.expression()
            self.expect("in")
            return Let(column, recursive, name, value, self.expression())
        if self.accept("if"):
            condition = self.expression()
            self.expect("then")
            then = self.expression()
            self.expect("else")
            return If(column, condition, then, self.expression())
        if self.accept("case"):
            subject = self.expression()
            for word in ("of", "[", "]", "->"):
                self.expect(word)
            empty_branch = self.expression()
            self.expect("|")
            head = self.name()
            self.expect("::")
            tail = self.name()
            self.expect("->")
            return Case(column, subject, empty_branch, head, tail,
                        self.expression())
        return self.disjunction()

    def left_associative(self, operators, operand):
        node = operand()
        while any(self.at(op) for op in operators):
            operator = self.take().value
            node = Binary(node.column, operator, node, operand())
        return node

    def disjunction(self):
        return self.left_associative(("||",), self.conjunction)

    def conjunction(self):
        return self.left_associative(("&&",), self.comparison)

    def comparison(self):
        node = self.cons()
        if self.at("==") or self.at("<"):
            operator = self.take().value
            node = Binary(node.column, operator, node, self.cons())
        return node

    def cons(self):
        node = self.sum()
        if self.accept("::"):
            node = Binary(node.column, "::", node, self.cons())
        return node

    def sum(self):
        return self.left_associative(("+", "-"), self.product)

    def product(self):
        return self.left_associative(("*",), self.application)

    def starts_atom(self):
        token = self.peek()
        if token is None:
            return False
        if token.kind in ("name", "number", "text"):
            return True
        return token.value in ("true", "false", "(", "[")

    def application(self):
        node = self.atom()
        while self.starts_atom():
            node = Apply(node.column, node, self.atom())
        return node

    def atom(self):
        if not self.starts_atom():
            self.fail()
        token = self.take()
        column = token.column
        if token.kind == "number":
            return Literal(column, "int")
        if token.kind == "text":
            return Literal(column, "text")
        if token.kind == "name":
            return Name(column, token.value)
        if token.value in ("true", "false"):
            return Literal(column, "bool")
        if token.value == "(":
            parts = self.separated(self.expression, ")")
            if len(parts) == 1:
                parts[0].column = column
                return parts[0]
            return TupleExpr(column, parts)
        if self.accept("]"):
            return ListExpr(column, [])
        return ListExpr(column, self.separated(self.expression, "]"))

    def separated(self, item, closing):
        """One or more items with commas, followed by `closing`."""
        items = [item()]
        while self.accept(","):
            items.append(item())
        self.expect(closing)
        return items

    def type(self):
        left = self.type_atom()
        if self.accept("->"):
            return function(left, self.type())
        return left

    def type_atom(self):
        if self.accept("["):
            element = self.type()
            self.expect("]")
            return list_of(element)
        if self.accept("("):
            parts = self.separated(self.type, ")")
            return parts[0] if len(parts) == 1 else Con("tuple", tuple(parts))
        token = self.peek()
        if token is not None and token.kind == "name":
            if token.value in self.BASE_TYPES:
                self.position += 1
                return self.BASE_TYPES[token.value]
            if len(token.value) == 1:
                self.position += 1
                return Con("'" + token.value)
        self.fail()


# --- Inference --------------------------------------------------------------

class Inferrer:
    """Works out the type of one syntax tree."""

    def __init__(self, global_names):
        self.global_names = global_names
        # Types of the parameters, case names and let rec names in whose
        # scope we currently are; their variables must not become general.
        self.fixed_types = []

    def compare(self, node, env, expected):
        """Infer the type of node and make it equal to `expected`."""
        actual = self.infer(node, env)
        if not unify(expected, actual):
            raise mismatch(node.column, expected, actual)

    def infer_bound(self, node, env, bindings):
        """Infer node with extra monomorphic names (later ones win)."""
        outer_count = len(self.fixed_types)
        self.fixed_types.extend(t for _, t in bindings)
        inner = env.new_child({n: monomorphic(t) for n, t in bindings})
        result = self.infer(node, inner)
        del self.fixed_types[outer_count:]
        return result

    def generalize(self, t):
        fixed = set()
        for other in self.fixed_types:
            fixed |= free_variables(other)
        return Scheme(frozenset(free_variables(t) - fixed), t)

    def definition(self, recursive, name, value, env):
        """The general type of `name = value`."""
        if not recursive:
            return self.generalize(self.infer(value, env))
        own_type = Var()
        self.fixed_types.append(own_type)
        inner = env.new_child({name: monomorphic(own_type)})
        self.compare(value, inner, own_type)
        self.fixed_types.pop()
        return self.generalize(own_type)

    def infer(self, node, env):
        if isinstance(node, Literal):
            return Con(node.type_name)
        if isinstance(node, Name):
            scheme = env.get(node.name) or self.global_names.get(node.name)
            if scheme is None:
                raise column_error(node.column, f"unknown name {node.name}")
            return scheme.instantiate()
        if isinstance(node, Apply):
            return self.infer_apply(node, env)
        if isinstance(node, Binary):
            return self.infer_binary(node, env)
        if isinstance(node, TupleExpr):
            return Con("tuple", tuple(self.infer(p, env) for p in node.parts))
        if isinstance(node, ListExpr):
            if not node.elements:
                return list_of(Var())
            first = self.infer(node.elements[0], env)
            for element in node.elements[1:]:
                self.compare(element, env, first)
            return list_of(first)
        if isinstance(node, If):
            self.compare(node.condition, env, BOOL)
            result = self.infer(node.then, env)
            self.compare(node.otherwise, env, result)
            return result
        if isinstance(node, Lambda):
            bindings = [(p, Var()) for p in node.parameters]
            result = self.infer_bound(node.body, env, bindings)
            for _, parameter_type in reversed(bindings):
                result = function(parameter_type, result)
            return result
        if isinstance(node, Let):
            scheme = self.definition(node.recursive, node.name, node.value,
                                     env)
            return self.infer(node.body, env.new_child({node.name: scheme}))
        return self.infer_case(node, env)

    def infer_apply(self, node, env):
        function_type = prune(self.infer(node.function, env))
        if isinstance(function_type, Var):
            function_type.ref = function(Var(), Var())
            function_type = function_type.ref
        if function_type.name != "fun":
            shown = format_type(function_type, {})
            raise column_error(node.function.column,
                               f"{shown} is not a function")
        parameter, result = function_type.args
        self.compare(node.argument, env, parameter)
        return result

    def infer_binary(self, node, env):
        operator = node.operator
        if operator == "==":
            self.compare(node.right, env, self.infer(node.left, env))
            return BOOL
        if operator == "::":
            result = list_of(self.infer(node.left, env))
            self.compare(node.right, env, result)
            return result
        operand = BOOL if operator in ("&&", "||") else INT
        self.compare(node.left, env, operand)
        self.compare(node.right, env, operand)
        return INT if operator in ("+", "-", "*") else BOOL

    def infer_case(self, node, env):
        element = Var()
        self.compare(node.subject, env, list_of(element))
        result = self.infer(node.empty_branch, env)
        bindings = [(node.head, element), (node.tail, list_of(element))]
        branch_type = self.infer_bound(node.cons_branch, env, bindings)
        if not unify(result, branch_type):
            raise mismatch(node.cons_branch.column, result, branch_type)
        return result


# --- Commands ---------------------------------------------------------------

def replace_rigid(t, variables):
    """Turn the user's type variables into real ones (for `assume`)."""
    if t.name.startswith("'"):
        return variables.setdefault(t.name, Var())
    return Con(t.name, tuple(replace_rigid(a, variables) for a in t.args))


def matches(pattern, target, substitution):
    """Can pattern's variables be replaced so that it equals target?"""
    pattern = prune(pattern)
    if isinstance(pattern, Var):
        if pattern not in substitution:
            substitution[pattern] = target
        return substitution[pattern] == target
    return (pattern.name == target.name
            and len(pattern.args) == len(target.args)
            and all(matches(p, t, substitution)
                    for p, t in zip(pattern.args, target.args)))


class Session:
    """The names that have a type, and the commands working on them."""

    def __init__(self):
        self.names = {}  # insertion order is the order `find` lists them in

    def run(self, line):
        """Execute one command and return the lines it prints."""
        word = line.split()[0]
        handler = {"assume": self.assume, "let": self.let,
                   "type": self.type_of, "find": self.find}.get(word)
        if handler is None:
            raise CommandError(f"unknown command {word}")
        start = line.index(word) + len(word)
        return handler(Parser(tokenize(line, start)))

    def assume(self, parser):
        name = parser.name()
        parser.expect(":")
        declared = replace_rigid(parser.finish(parser.type()), {})
        self.names[name] = Scheme(frozenset(free_variables(declared)),
                                  declared)
        return []

    def let(self, parser):
        recursive = parser.accept("rec")
        name = parser.name()
        parser.expect("=")
        value = parser.finish(parser.expression())
        scheme = Inferrer(self.names).definition(recursive, name, value,
                                                 ChainMap())
        self.names[name] = scheme
        return [f"{name} : {format_type(scheme.type, {})}"]

    def type_of(self, parser):
        expression = parser.finish(parser.expression())
        result = Inferrer(self.names).infer(expression, ChainMap())
        return [format_type(result, {})]

    def find(self, parser):
        wanted = parser.finish(parser.type())
        found = [f"{name} : {format_type(scheme.type, {})}"
                 for name, scheme in self.names.items()
                 if matches(scheme.type, wanted, {})]
        return found or ["nothing found"]


def main():
    sys.setrecursionlimit(20000)
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            for output in session.run(line):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
