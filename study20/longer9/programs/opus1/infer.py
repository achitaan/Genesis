"""Type inference (Hindley-Milner) for a small functional language.

Reads commands from stdin, one per line, and prints the types they ask for.
The program is layered: tokens -> syntax trees -> types -> commands.
"""

import re
import sys
from dataclasses import dataclass, field, replace


class CommandError(Exception):
    """A user-visible error; the command that raised it changes nothing."""


def error_at(column, message):
    return CommandError(f"column {column}: {message}")


# --------------------------------------------------------------------------
# Tokens
# --------------------------------------------------------------------------

KEYWORDS = {"let", "rec", "in", "if", "then", "else", "case", "of", "true", "false"}

TOKEN_PATTERN = re.compile(
    r"""(?P<name>[a-z][a-z0-9]*)
      | (?P<number>[0-9]+)
      | (?P<text>"[^"]*")
      | (?P<sign>->|::|==|&&|\|\||[\\.()\[\],:=+\-*<|])""",
    re.VERBOSE,
)


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "number", "text", "sign", "keyword" or "end"
    text: str
    column: int

    def is_symbol(self, text):
        """True for the given sign or keyword."""
        return self.kind in ("sign", "keyword") and self.text == text


def tokenize(line, start):
    """Cut line[start:] into tokens, closed by one token of kind "end"."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_PATTERN.match(line, position)
        if match is None:
            raise error_at(position + 1, f"unexpected character {line[position]}")
        kind = "keyword" if match.group() in KEYWORDS else match.lastgroup
        tokens.append(Token(kind, match.group(), position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


# --------------------------------------------------------------------------
# Types
# --------------------------------------------------------------------------


class TypeVariable:
    """An unknown type; `value` is set once it is known."""

    __slots__ = ("value",)

    def __init__(self):
        self.value = None


@dataclass(frozen=True, eq=False, slots=True)
class TypeNode:
    """A type built by a constructor: int, bool, text, list, tuple or function."""

    constructor: str
    parts: tuple = ()


@dataclass(frozen=True, eq=False)
class Scheme:
    """A type in which some variables are general."""

    type: object
    general: frozenset = frozenset()


INT = TypeNode("int")
BOOL = TypeNode("bool")
TEXT = TypeNode("text")
BASIC_TYPES = {"int": INT, "bool": BOOL, "text": TEXT}


def list_of(element):
    return TypeNode("list", (element,))


def function(parameter, result):
    return TypeNode("function", (parameter, result))


def resolve(type_):
    """Follow known variables to the type they stand for."""
    while isinstance(type_, TypeVariable) and type_.value is not None:
        type_ = type_.value
    return type_


def free_variables(types):
    """The set of unknown variables in the given types.

    Types share parts, so each part is visited only once.
    """
    variables = set()
    seen = set()
    pending = list(types)
    while pending:
        type_ = resolve(pending.pop())
        if type_ in seen:
            continue
        seen.add(type_)
        if isinstance(type_, TypeVariable):
            variables.add(type_)
        else:
            pending.extend(type_.parts)
    return variables


def generalize(type_, fixed_types=()):
    """Make all variables general but those that occur in fixed_types."""
    return Scheme(type_, frozenset(free_variables([type_]) - free_variables(fixed_types)))


def instantiate(scheme):
    """The type of the scheme with new variables for its general ones."""
    if not scheme.general:
        return scheme.type
    copies = {variable: TypeVariable() for variable in scheme.general}

    def copy(type_):
        type_ = resolve(type_)
        if type_ in copies:
            return copies[type_]
        result = type_
        if isinstance(type_, TypeNode) and type_.parts:
            parts = tuple(copy(part) for part in type_.parts)
            if any(new is not old for new, old in zip(parts, type_.parts)):
                result = TypeNode(type_.constructor, parts)
        copies[type_] = result
        return result

    return copy(scheme.type)


def unify(left, right):
    """Make two types equal. On failure return False and leave both unchanged."""
    bound = []
    seen = set()

    def equate(a, b):
        a, b = resolve(a), resolve(b)
        if a is b or (a, b) in seen:
            return True
        if not isinstance(a, TypeVariable) and isinstance(b, TypeVariable):
            a, b = b, a
        if isinstance(a, TypeVariable):
            if a in free_variables([b]):
                return False
            a.value = b
            bound.append(a)
            return True
        seen.add((a, b))
        return (
            a.constructor == b.constructor
            and len(a.parts) == len(b.parts)
            and all(equate(x, y) for x, y in zip(a.parts, b.parts))
        )

    if equate(left, right):
        return True
    for variable in bound:
        variable.value = None
    return False


def matches(pattern, target):
    """Can the variables of pattern be replaced so that it becomes target?

    The variables of target stand only for themselves.
    """
    replacements = {}

    def same(a, b):
        a, b = resolve(a), resolve(b)
        if a is b:
            return True
        return (
            isinstance(a, TypeNode)
            and isinstance(b, TypeNode)
            and a.constructor == b.constructor
            and len(a.parts) == len(b.parts)
            and all(map(same, a.parts, b.parts))
        )

    def match(a, b):
        a, b = resolve(a), resolve(b)
        if isinstance(a, TypeVariable):
            return same(replacements.setdefault(a, b), b)
        return (
            isinstance(b, TypeNode)
            and a.constructor == b.constructor
            and len(a.parts) == len(b.parts)
            and all(map(match, a.parts, b.parts))
        )

    return match(pattern, target)


class TypePrinter:
    """Prints types; variables keep their names between calls."""

    def __init__(self):
        self._names = {}

    def format(self, type_):
        type_ = resolve(type_)
        if isinstance(type_, TypeVariable):
            return self._variable_name(type_)
        if type_.constructor == "list":
            return f"[{self.format(type_.parts[0])}]"
        if type_.constructor == "tuple":
            return f"({', '.join(map(self.format, type_.parts))})"
        if type_.constructor == "function":
            parameter, result = map(resolve, type_.parts)
            left = self.format(parameter)
            if isinstance(parameter, TypeNode) and parameter.constructor == "function":
                left = f"({left})"
            return f"{left} -> {self.format(result)}"
        return type_.constructor

    def _variable_name(self, variable):
        if variable not in self._names:
            round_, letter = divmod(len(self._names), 26)
            self._names[variable] = chr(ord("a") + letter) + (str(round_) if round_ else "")
        return self._names[variable]


# --------------------------------------------------------------------------
# Syntax trees
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Expr:
    column: int  # of the first token, an opening bracket included


@dataclass(frozen=True)
class Literal(Expr):
    type: TypeNode


@dataclass(frozen=True)
class Name(Expr):
    name: str


@dataclass(frozen=True)
class Apply(Expr):
    function: Expr
    argument: Expr


@dataclass(frozen=True)
class Operation(Expr):
    operator: str
    left: Expr
    right: Expr


@dataclass(frozen=True)
class TupleExpr(Expr):
    parts: list


@dataclass(frozen=True)
class ListExpr(Expr):
    elements: list


@dataclass(frozen=True)
class Lambda(Expr):
    parameters: list
    body: Expr


@dataclass(frozen=True)
class If(Expr):
    condition: Expr
    then: Expr
    otherwise: Expr


@dataclass(frozen=True)
class Case(Expr):
    subject: Expr
    if_empty: Expr
    head: str
    tail: str
    if_cons: Expr


@dataclass(frozen=True)
class Binding:
    """The part "NAME = EXPR" or "rec NAME = EXPR" of a let."""

    recursive: bool
    name: str
    value: Expr


@dataclass(frozen=True)
class Let(Expr):
    binding: Binding
    body: Expr


# --------------------------------------------------------------------------
# Parser
# --------------------------------------------------------------------------


class Parser:
    """Recursive descent parser.

    It never looks further than one token ahead and never goes back, so the
    token at which it fails is the first that cannot continue the command.
    """

    # Binary operators from the loosest to the tightest: (operators, grouping).
    LEVELS = [
        (("||",), "left"),
        (("&&",), "left"),
        (("==", "<"), "none"),
        (("::",), "right"),
        (("+", "-"), "left"),
        (("*",), "left"),
    ]

    def __init__(self, tokens):
        self._tokens = tokens
        self._index = 0

    # Helpers

    @property
    def _token(self):
        return self._tokens[self._index]

    def _advance(self):
        token = self._token
        self._index += 1
        return token

    def _unexpected(self):
        if self._token.kind == "end":
            return CommandError("unexpected end of line")
        return error_at(self._token.column, f"unexpected {self._token.text}")

    def _accept(self, symbol):
        """Skip the given sign or keyword if it comes next."""
        if self._token.is_symbol(symbol):
            self._index += 1
            return True
        return False

    def _expect(self, symbol):
        if not self._accept(symbol):
            raise self._unexpected()

    def _expect_name(self):
        if self._token.kind != "name":
            raise self._unexpected()
        return self._advance().text

    def _expect_end(self):
        if self._token.kind != "end":
            raise self._unexpected()

    # Whole commands (without their first word)

    def assumption(self):
        name = self._expect_name()
        self._expect(":")
        return name, self.whole_type()

    def whole_type(self):
        type_ = self._type({})
        self._expect_end()
        return type_

    def whole_binding(self):
        binding = self._binding()
        self._expect_end()
        return binding

    def whole_expression(self):
        expr = self._expression()
        self._expect_end()
        return expr

    # Types; `variables` maps the letters of one command to their variables

    def _type(self, variables):
        left = self._simple_type(variables)
        if self._accept("->"):
            return function(left, self._type(variables))
        return left

    def _simple_type(self, variables):
        if self._accept("["):
            element = self._type(variables)
            self._expect("]")
            return list_of(element)
        if self._accept("("):
            parts = [self._type(variables)]
            while self._accept(","):
                parts.append(self._type(variables))
            self._expect(")")
            return parts[0] if len(parts) == 1 else TypeNode("tuple", tuple(parts))
        if self._token.kind == "name":
            name = self._token.text
            if name in BASIC_TYPES:
                self._advance()
                return BASIC_TYPES[name]
            if len(name) == 1:
                self._advance()
                return variables.setdefault(name, TypeVariable())
        raise self._unexpected()

    # Expressions

    def _expression(self):
        column = self._token.column
        if self._accept("\\"):
            parameters = [self._expect_name()]
            while not self._accept("."):
                parameters.append(self._expect_name())
            return Lambda(column, parameters, self._expression())
        if self._accept("let"):
            binding = self._binding()
            self._expect("in")
            return Let(column, binding, self._expression())
        if self._accept("if"):
            condition = self._expression()
            self._expect("then")
            then = self._expression()
            self._expect("else")
            return If(column, condition, then, self._expression())
        if self._accept("case"):
            return self._case(column)
        return self._operation(0)

    def _binding(self):
        recursive = self._accept("rec")
        name = self._expect_name()
        self._expect("=")
        return Binding(recursive, name, self._expression())

    def _case(self, column):
        subject = self._expression()
        for symbol in ("of", "[", "]", "->"):
            self._expect(symbol)
        if_empty = self._expression()
        self._expect("|")
        head = self._expect_name()
        self._expect("::")
        tail = self._expect_name()
        self._expect("->")
        return Case(column, subject, if_empty, head, tail, self._expression())

    def _operation(self, level):
        if level == len(self.LEVELS):
            return self._application()
        operators, grouping = self.LEVELS[level]
        left = self._operation(level + 1)
        while any(map(self._token.is_symbol, operators)):
            operator = self._advance().text
            right = self._operation(level if grouping == "right" else level + 1)
            left = Operation(left.column, operator, left, right)
            if grouping != "left":
                break
        return left

    def _application(self):
        expr = self._atom()
        while self._at_atom():
            expr = Apply(expr.column, expr, self._atom())
        return expr

    def _at_atom(self):
        token = self._token
        return token.kind in ("name", "number", "text") or any(
            map(token.is_symbol, ("true", "false", "(", "["))
        )

    def _atom(self):
        if not self._at_atom():
            raise self._unexpected()
        token = self._advance()
        if token.kind == "name":
            return Name(token.column, token.text)
        if token.kind == "number":
            return Literal(token.column, INT)
        if token.kind == "text":
            return Literal(token.column, TEXT)
        if token.kind == "keyword":
            return Literal(token.column, BOOL)
        if token.text == "[":
            elements = []
            if not self._accept("]"):
                elements = self._expressions()
                self._expect("]")
            return ListExpr(token.column, elements)
        parts = self._expressions()
        self._expect(")")
        if len(parts) == 1:
            return replace(parts[0], column=token.column)
        return TupleExpr(token.column, parts)

    def _expressions(self):
        """One or more expressions with commas between them."""
        expressions = [self._expression()]
        while self._accept(","):
            expressions.append(self._expression())
        return expressions


# --------------------------------------------------------------------------
# Inference
# --------------------------------------------------------------------------


@dataclass(frozen=True)
class Scope:
    """The names known at one place inside an expression."""

    globals: dict
    locals: dict = field(default_factory=dict)
    # Types of all parameters, case names and let rec names around this place,
    # also of those hidden by another name: their variables are not general.
    fixed_types: tuple = ()

    def lookup(self, name):
        return self.locals.get(name) or self.globals.get(name)

    def with_fixed(self, name, type_):
        return Scope(
            self.globals,
            {**self.locals, name: Scheme(type_)},
            (*self.fixed_types, type_),
        )

    def with_scheme(self, name, scheme):
        return Scope(self.globals, {**self.locals, name: scheme}, self.fixed_types)


# Operators whose operands both have one known type: (operand, result).
SIMPLE_OPERATORS = {
    "+": (INT, INT),
    "-": (INT, INT),
    "*": (INT, INT),
    "<": (INT, BOOL),
    "&&": (BOOL, BOOL),
    "||": (BOOL, BOOL),
}


def compare(expr, expected, scope):
    """Work out the type of expr and make it equal to the expected type."""
    found = infer(expr, scope)
    if not unify(expected, found):
        printer = TypePrinter()
        raise error_at(
            expr.column,
            f"expected {printer.format(expected)}, found {printer.format(found)}",
        )


def infer(expr, scope):
    """The type of expr. The order of the steps decides which error is found."""
    match expr:
        case Literal():
            return expr.type
        case Name():
            scheme = scope.lookup(expr.name)
            if scheme is None:
                raise error_at(expr.column, f"unknown name {expr.name}")
            return instantiate(scheme)
        case Apply():
            return infer_application(expr, scope)
        case Operation():
            return infer_operation(expr, scope)
        case TupleExpr():
            return TypeNode("tuple", tuple(infer(part, scope) for part in expr.parts))
        case ListExpr():
            if not expr.elements:
                return list_of(TypeVariable())
            element = infer(expr.elements[0], scope)
            for other in expr.elements[1:]:
                compare(other, element, scope)
            return list_of(element)
        case If():
            compare(expr.condition, BOOL, scope)
            result = infer(expr.then, scope)
            compare(expr.otherwise, result, scope)
            return result
        case Lambda():
            parameters = [TypeVariable() for _ in expr.parameters]
            for name, parameter in zip(expr.parameters, parameters):
                scope = scope.with_fixed(name, parameter)
            result = infer(expr.body, scope)
            for parameter in reversed(parameters):
                result = function(parameter, result)
            return result
        case Case():
            element = TypeVariable()
            compare(expr.subject, list_of(element), scope)
            result = infer(expr.if_empty, scope)
            inner = scope.with_fixed(expr.head, element)
            inner = inner.with_fixed(expr.tail, list_of(element))
            compare(expr.if_cons, result, inner)
            return result
        case Let():
            scheme = infer_binding(expr.binding, scope)
            return infer(expr.body, scope.with_scheme(expr.binding.name, scheme))
    raise TypeError(f"not an expression: {expr!r}")


def infer_application(expr, scope):
    callee = resolve(infer(expr.function, scope))
    if isinstance(callee, TypeVariable):
        callee.value = function(TypeVariable(), TypeVariable())
        callee = callee.value
    if callee.constructor != "function":
        raise error_at(
            expr.function.column, f"{TypePrinter().format(callee)} is not a function"
        )
    parameter, result = callee.parts
    compare(expr.argument, parameter, scope)
    return result


def infer_operation(expr, scope):
    if expr.operator == "==":
        compare(expr.right, infer(expr.left, scope), scope)
        return BOOL
    if expr.operator == "::":
        result = list_of(infer(expr.left, scope))
        compare(expr.right, result, scope)
        return result
    operand, result = SIMPLE_OPERATORS[expr.operator]
    compare(expr.left, operand, scope)
    compare(expr.right, operand, scope)
    return result


def infer_binding(binding, scope):
    """The general type of the name that a let introduces."""
    if binding.recursive:
        type_ = TypeVariable()
        compare(binding.value, type_, scope.with_fixed(binding.name, type_))
    else:
        type_ = infer(binding.value, scope)
    return generalize(type_, scope.fixed_types)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------


class Session:
    """The named types, and the commands that work on them."""

    def __init__(self):
        self._schemes = {}  # keeps the order in which names first got a type
        self._commands = {
            "assume": self._assume,
            "let": self._let,
            "type": self._type,
            "find": self._find,
        }

    def execute(self, line):
        """Run the command on a line that is not blank; return its output lines."""
        start = len(line) - len(line.lstrip(" "))
        word = line[start:].split(" ", 1)[0]
        if word not in self._commands:
            raise CommandError(f"unknown command {word}")
        parser = Parser(tokenize(line, start + len(word)))
        return self._commands[word](parser)

    def _assume(self, parser):
        name, type_ = parser.assumption()
        self._schemes[name] = generalize(type_)
        return []

    def _let(self, parser):
        binding = parser.whole_binding()
        scheme = infer_binding(binding, Scope(self._schemes))
        self._schemes[binding.name] = scheme
        return [self._describe(binding.name)]

    def _type(self, parser):
        type_ = infer(parser.whole_expression(), Scope(self._schemes))
        return [TypePrinter().format(type_)]

    def _find(self, parser):
        target = parser.whole_type()
        found = [
            self._describe(name)
            for name, scheme in self._schemes.items()
            if matches(scheme.type, target)
        ]
        return found or ["nothing found"]

    def _describe(self, name):
        return f"{name} : {TypePrinter().format(self._schemes[name].type)}"


def main():
    # Long lines give deeply nested trees and types.
    sys.setrecursionlimit(100_000)
    session = Session()
    for number, line in enumerate(sys.stdin.read().split("\n"), start=1):
        line = line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        try:
            output = session.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
