"""Find the types of expressions in a small functional language.

Reads commands (assume, let, type, find) from stdin, one per line, and prints
the types, worked out in the way of Hindley and Milner.

The stages are: tokenize -> Parser -> syntax tree -> Inferer -> type.
"""

import re
import sys
from dataclasses import dataclass, field, replace

# Left-nested operator chains and nested bodies recurse once per level.
RECURSION_LIMIT = 50_000


class CommandError(Exception):
    """A command failed; the text is the message to print."""


# ---------------------------------------------------------------- tokens

KEYWORDS = {"let", "rec", "in", "if", "then", "else", "case", "of", "true", "false"}

TOKEN_PATTERN = re.compile(
    r"""(?P<name>[a-z][a-z0-9]*)
      | (?P<number>[0-9]+)
      | (?P<text>"[^"]*")
      | (?P<sign>->|::|==|&&|\|\||[\\.()\[\],:=+\-*<|])
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class Token:
    kind: str  # "name", "number", "text", "sign", "keyword" or "end"
    text: str
    column: int


def tokenize(line, start):
    """Cut line[start:] into tokens, followed by one token of kind "end"."""
    tokens = []
    position = start
    while position < len(line):
        if line[position] == " ":
            position += 1
            continue
        match = TOKEN_PATTERN.match(line, position)
        if not match:
            raise CommandError(
                f"column {position + 1}: unexpected character {line[position]}"
            )
        text = match.group()
        kind = "keyword" if text in KEYWORDS else match.lastgroup
        tokens.append(Token(kind, text, position + 1))
        position = match.end()
    tokens.append(Token("end", "", len(line) + 1))
    return tokens


# ----------------------------------------------------------------- types


class Variable:
    """A type variable; `value` is the type put in its place, if any."""

    __slots__ = ("value",)

    def __init__(self):
        self.value = None


@dataclass(frozen=True, eq=False, slots=True)
class Constructed:
    """A type built by a constructor: a basic type, list, tuple or function."""

    constructor: str
    arguments: tuple = ()


@dataclass(frozen=True, eq=False)
class Scheme:
    """A type together with those of its variables that are general."""

    general: frozenset
    type: object


INT = Constructed("int")
BOOL = Constructed("bool")
TEXT = Constructed("text")
BASIC_TYPES = {"int": INT, "bool": BOOL, "text": TEXT}


def list_of(element):
    return Constructed("list", (element,))


def tuple_of(parts):
    return Constructed("tuple", tuple(parts))


def function(parameter, result):
    return Constructed("->", (parameter, result))


def resolve(type_):
    """Follow replaced variables to the type that is known now."""
    while isinstance(type_, Variable) and type_.value is not None:
        type_ = type_.value
    return type_


def free_variables(types):
    """The set of all variables in the types.

    Types may share parts heavily, so every part is visited only once.
    """
    found = set()
    visited = set()
    pending = list(types)
    while pending:
        type_ = resolve(pending.pop())
        if isinstance(type_, Variable):
            found.add(type_)
        elif id(type_) not in visited:
            visited.add(id(type_))
            pending.extend(type_.arguments)
    return found


def generalize(type_, fixed_types=()):
    general = free_variables([type_]) - free_variables(fixed_types)
    return Scheme(frozenset(general), type_)


def instantiate(scheme):
    """The type of the scheme with new variables for the general ones."""
    if not scheme.general:
        return scheme.type
    fresh = {variable: Variable() for variable in scheme.general}
    copies = {}

    def copy(type_):
        type_ = resolve(type_)
        if isinstance(type_, Variable):
            return fresh.get(type_, type_)
        if id(type_) not in copies:
            arguments = tuple(copy(argument) for argument in type_.arguments)
            unchanged = all(a is b for a, b in zip(arguments, type_.arguments))
            copies[id(type_)] = (
                type_ if unchanged else Constructed(type_.constructor, arguments)
            )
        return copies[id(type_)]

    return copy(scheme.type)


def unify(first, second):
    """Make two types equal by replacing variables.

    Returns whether that was possible; if not, all variables are as before.
    """
    replaced = []
    done = set()

    def visit(left, right):
        left, right = resolve(left), resolve(right)
        if left is right or (id(left), id(right)) in done:
            return True
        if not isinstance(left, Variable) and isinstance(right, Variable):
            left, right = right, left
        if isinstance(left, Variable):
            if left in free_variables([right]):
                return False
            left.value = right
            replaced.append(left)
            return True
        if left.constructor != right.constructor or len(left.arguments) != len(
            right.arguments
        ):
            return False
        if not all(map(visit, left.arguments, right.arguments)):
            return False
        done.add((id(left), id(right)))
        return True

    if visit(first, second):
        return True
    for variable in replaced:
        variable.value = None
    return False


class TypePrinter:
    """Formats types; the naming of variables runs on from call to call."""

    def __init__(self):
        self._names = {}

    def format(self, type_):
        type_ = resolve(type_)
        if isinstance(type_, Variable):
            return self._variable_name(type_)
        if type_.constructor == "list":
            return f"[{self.format(type_.arguments[0])}]"
        if type_.constructor == "tuple":
            return f"({', '.join(map(self.format, type_.arguments))})"
        if type_.constructor == "->":
            parameter, result = map(resolve, type_.arguments)
            left = self.format(parameter)
            if isinstance(parameter, Constructed) and parameter.constructor == "->":
                left = f"({left})"
            return f"{left} -> {self.format(result)}"
        return type_.constructor

    def _variable_name(self, variable):
        if variable not in self._names:
            cycle, letter = divmod(len(self._names), 26)
            self._names[variable] = chr(ord("a") + letter) + (str(cycle) if cycle else "")
        return self._names[variable]


# ----------------------------------------------------------- syntax tree


@dataclass(frozen=True)
class Expression:
    column: int  # of the first token, a bracket around the expression included


@dataclass(frozen=True)
class Literal(Expression):
    type: Constructed


@dataclass(frozen=True)
class Name(Expression):
    name: str


@dataclass(frozen=True)
class Apply(Expression):
    function: Expression
    argument: Expression


@dataclass(frozen=True)
class Operation(Expression):
    operator: str
    left: Expression
    right: Expression


@dataclass(frozen=True)
class TupleOf(Expression):
    parts: list


@dataclass(frozen=True)
class ListOf(Expression):
    elements: list


@dataclass(frozen=True)
class Function(Expression):
    parameters: list
    body: Expression


@dataclass(frozen=True)
class If(Expression):
    condition: Expression
    then: Expression
    otherwise: Expression


@dataclass(frozen=True)
class Case(Expression):
    subject: Expression
    if_empty: Expression
    head: str
    tail: str
    if_filled: Expression


@dataclass(frozen=True)
class Definition:
    """The part "NAME = EXPR" of a let, with or without rec."""

    name: str
    recursive: bool
    value: Expression


@dataclass(frozen=True)
class Let(Expression):
    definition: Definition
    body: Expression


# ---------------------------------------------------------------- parser

# Operators from the loosest to the tightest, with the way they group.
OPERATOR_LEVELS = [
    ({"||"}, "left"),
    ({"&&"}, "left"),
    ({"==", "<"}, "none"),
    ({"::"}, "right"),
    ({"+", "-"}, "left"),
    ({"*"}, "left"),
]


class Parser:
    """Recursive descent over the tokens of one command.

    It never reads past a token that cannot continue a valid command, so the
    current token is the one to report when something else is needed.
    """

    def __init__(self, tokens):
        self._tokens = tokens
        self._position = 0

    # -- token handling

    @property
    def _current(self):
        return self._tokens[self._position]

    def _advance(self):
        token = self._current
        self._position += 1
        return token

    def _at(self, *texts):
        return self._current.kind in ("sign", "keyword") and self._current.text in texts

    def _accept(self, text):
        if self._at(text):
            self._advance()
            return True
        return False

    def _expect(self, text):
        if not self._accept(text):
            self._fail()

    def _expect_name(self):
        if self._current.kind != "name":
            self._fail()
        return self._advance().text

    def expect_end(self):
        if self._current.kind != "end":
            self._fail()

    def _fail(self):
        token = self._current
        if token.kind == "end":
            raise CommandError("unexpected end of line")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    # -- parts of commands

    def assumption(self):
        """NAME : TYPE"""
        name = self._expect_name()
        self._expect(":")
        return name, self.type({})

    def definition(self):
        """[rec] NAME = EXPR"""
        recursive = self._accept("rec")
        name = self._expect_name()
        self._expect("=")
        return Definition(name, recursive, self.expression())

    # -- types

    def type(self, variables):
        """TYPE; `variables` maps names of type variables to types.

        Names that it does not hold yet are added with a new variable.
        """
        left = self._type_atom(variables)
        if self._accept("->"):
            return function(left, self.type(variables))
        return left

    def _type_atom(self, variables):
        if self._accept("["):
            element = self.type(variables)
            self._expect("]")
            return list_of(element)
        if self._accept("("):
            parts = [self.type(variables)]
            while self._accept(","):
                parts.append(self.type(variables))
            self._expect(")")
            return parts[0] if len(parts) == 1 else tuple_of(parts)
        token = self._current
        if token.kind == "name" and token.text in BASIC_TYPES:
            return BASIC_TYPES[self._advance().text]
        if token.kind == "name" and len(token.text) == 1:
            return variables.setdefault(self._advance().text, Variable())
        self._fail()

    # -- expressions

    def expression(self):
        if self._at("\\"):
            return self._function()
        if self._at("let"):
            return self._let()
        if self._at("if"):
            return self._if()
        if self._at("case"):
            return self._case()
        return self._operation(0)

    def _function(self):
        column = self._advance().column
        parameters = [self._expect_name()]
        while self._current.kind == "name":
            parameters.append(self._advance().text)
        self._expect(".")
        return Function(column, parameters, self.expression())

    def _let(self):
        column = self._advance().column
        definition = self.definition()
        self._expect("in")
        return Let(column, definition, self.expression())

    def _if(self):
        column = self._advance().column
        condition = self.expression()
        self._expect("then")
        then = self.expression()
        self._expect("else")
        return If(column, condition, then, self.expression())

    def _case(self):
        column = self._advance().column
        subject = self.expression()
        for text in ("of", "[", "]", "->"):
            self._expect(text)
        if_empty = self.expression()
        self._expect("|")
        head = self._expect_name()
        self._expect("::")
        tail = self._expect_name()
        self._expect("->")
        return Case(column, subject, if_empty, head, tail, self.expression())

    def _operation(self, level):
        if level == len(OPERATOR_LEVELS):
            return self._application()
        operators, grouping = OPERATOR_LEVELS[level]
        left = self._operation(level + 1)
        while self._at(*operators):
            operator = self._advance().text
            right = self._operation(level if grouping == "right" else level + 1)
            left = Operation(left.column, operator, left, right)
            if grouping == "none":
                break
        return left

    def _application(self):
        result = self._atom()
        while self._at_atom():
            result = Apply(result.column, result, self._atom())
        return result

    def _at_atom(self):
        return self._current.kind in ("name", "number", "text") or self._at(
            "true", "false", "(", "["
        )

    def _atom(self):
        if not self._at_atom():
            self._fail()
        token = self._advance()
        if token.kind == "name":
            return Name(token.column, token.text)
        if token.kind == "number":
            return Literal(token.column, INT)
        if token.kind == "text":
            return Literal(token.column, TEXT)
        if token.text == "(":
            return self._rest_of_brackets(token.column)
        if token.text == "[":
            return self._rest_of_list(token.column)
        return Literal(token.column, BOOL)

    def _rest_of_brackets(self, column):
        parts = self._expressions()
        self._expect(")")
        if len(parts) == 1:
            return replace(parts[0], column=column)
        return TupleOf(column, parts)

    def _rest_of_list(self, column):
        if self._accept("]"):
            return ListOf(column, [])
        elements = self._expressions()
        self._expect("]")
        return ListOf(column, elements)

    def _expressions(self):
        """One or more expressions with commas between them."""
        expressions = [self.expression()]
        while self._accept(","):
            expressions.append(self.expression())
        return expressions


# ------------------------------------------------------------- inference

# Operators with fixed types: the type of both operands and of the result.
SIMPLE_OPERATORS = {
    "+": (INT, INT),
    "-": (INT, INT),
    "*": (INT, INT),
    "<": (INT, BOOL),
    "&&": (BOOL, BOOL),
    "||": (BOOL, BOOL),
}


@dataclass(frozen=True)
class Scope:
    """The names that can be used at some place in an expression."""

    schemes: dict
    # The types of all parameters, case names and let rec names around the
    # place, hidden ones included. Their variables must not become general.
    fixed_types: tuple = ()

    def with_fixed(self, name, type_):
        scheme = Scheme(frozenset(), type_)
        return Scope({**self.schemes, name: scheme}, (*self.fixed_types, type_))

    def with_scheme(self, name, scheme):
        return Scope({**self.schemes, name: scheme}, self.fixed_types)


def infer(expression, scope):
    """Work out the type of the expression."""
    match expression:
        case Literal(type=type_):
            return type_
        case Name(column, name):
            if name not in scope.schemes:
                raise CommandError(f"column {column}: unknown name {name}")
            return instantiate(scope.schemes[name])
        case Apply():
            return infer_application(expression, scope)
        case Operation():
            return infer_operation(expression, scope)
        case TupleOf(parts=parts):
            return tuple_of([infer(part, scope) for part in parts])
        case ListOf(elements=[]):
            return list_of(Variable())
        case ListOf(elements=[first, *others]):
            element_type = infer(first, scope)
            for other in others:
                compare(other, element_type, scope)
            return list_of(element_type)
        case If(_, condition, then, otherwise):
            compare(condition, BOOL, scope)
            result = infer(then, scope)
            compare(otherwise, result, scope)
            return result
        case Function(_, parameters, body):
            types = [Variable() for _ in parameters]
            for name, type_ in zip(parameters, types):
                scope = scope.with_fixed(name, type_)
            result = infer(body, scope)
            for type_ in reversed(types):
                result = function(type_, result)
            return result
        case Case():
            return infer_case(expression, scope)
        case Let(_, definition, body):
            scheme = infer_definition(definition, scope)
            return infer(body, scope.with_scheme(definition.name, scheme))
    raise TypeError(f"not an expression: {expression!r}")


def compare(expression, expected, scope):
    """Work out the type of the expression and make it equal to `expected`."""
    found = infer(expression, scope)
    if not unify(expected, found):
        printer = TypePrinter()
        raise CommandError(
            f"column {expression.column}: expected {printer.format(expected)}, "
            f"found {printer.format(found)}"
        )


def infer_application(expression, scope):
    type_ = resolve(infer(expression.function, scope))
    if isinstance(type_, Variable):
        type_.value = function(Variable(), Variable())
        type_ = type_.value
    if type_.constructor != "->":
        raise CommandError(
            f"column {expression.function.column}: "
            f"{TypePrinter().format(type_)} is not a function"
        )
    parameter, result = type_.arguments
    compare(expression.argument, parameter, scope)
    return result


def infer_operation(expression, scope):
    operator, left, right = expression.operator, expression.left, expression.right
    if operator == "==":
        compare(right, infer(left, scope), scope)
        return BOOL
    if operator == "::":
        result = list_of(infer(left, scope))
        compare(right, result, scope)
        return result
    operand_type, result = SIMPLE_OPERATORS[operator]
    compare(left, operand_type, scope)
    compare(right, operand_type, scope)
    return result


def infer_case(expression, scope):
    head_type = Variable()
    list_type = list_of(head_type)
    compare(expression.subject, list_type, scope)
    result = infer(expression.if_empty, scope)
    filled_scope = scope.with_fixed(expression.head, head_type).with_fixed(
        expression.tail, list_type
    )
    compare(expression.if_filled, result, filled_scope)
    return result


def infer_definition(definition, scope):
    """The general type that a let gives to its name."""
    if definition.recursive:
        type_ = Variable()
        compare(definition.value, type_, scope.with_fixed(definition.name, type_))
    else:
        type_ = infer(definition.value, scope)
    return generalize(type_, scope.fixed_types)


# -------------------------------------------------------------- commands


@dataclass
class Session:
    """The names known so far, in the order in which they first got a type."""

    schemes: dict = field(default_factory=dict)

    def execute(self, line):
        """Run the command in the line; returns the lines to print."""
        start = len(line) - len(line.lstrip(" "))
        word = line[start:].split(" ", 1)[0]
        commands = {
            "assume": self._assume,
            "let": self._let,
            "type": self._type,
            "find": self._find,
        }
        if word not in commands:
            raise CommandError(f"unknown command {word}")
        return commands[word](Parser(tokenize(line, start + len(word))))

    def _assume(self, parser):
        name, type_ = parser.assumption()
        parser.expect_end()
        self.schemes[name] = generalize(type_)
        return []

    def _let(self, parser):
        definition = parser.definition()
        parser.expect_end()
        scheme = infer_definition(definition, Scope(self.schemes))
        self.schemes[definition.name] = scheme
        return [self._describe(definition.name)]

    def _type(self, parser):
        expression = parser.expression()
        parser.expect_end()
        return [TypePrinter().format(infer(expression, Scope(self.schemes)))]

    def _find(self, parser):
        variables = {}
        wanted = parser.type(variables)
        parser.expect_end()
        # The variables asked for stand for themselves: turn each one into a
        # basic type of its own, which fits nothing else.
        for name, variable in variables.items():
            variable.value = Constructed(f"variable {name}")
        found = [
            self._describe(name)
            for name, scheme in self.schemes.items()
            if unify(instantiate(scheme), wanted)
        ]
        return found or ["nothing found"]

    def _describe(self, name):
        return f"{name} : {TypePrinter().format(self.schemes[name].type)}"


def main():
    sys.setrecursionlimit(RECURSION_LIMIT)
    session = Session()
    for number, line in enumerate(sys.stdin, start=1):
        line = line.rstrip("\n")
        if not line.strip(" ") or line.lstrip(" ").startswith("#"):
            continue
        try:
            output = session.execute(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
