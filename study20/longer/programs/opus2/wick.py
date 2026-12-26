"""Wick: runs or formats programs in a small scripting language.

The first line of stdin is the mode ("run" or "format"); the rest is source.
Pipeline: tokenize -> Parser -> syntax tree -> Interpreter or Formatter.
"""

import operator
import re
import sys
from dataclasses import dataclass

MAX_CALL_DEPTH = 100
FIRST_SOURCE_LINE = 2


class WickSyntaxError(Exception):
    def __init__(self, line, message):
        super().__init__(f"syntax error at line {line}: {message}")


class WickRuntimeError(Exception):
    def __init__(self, line, message):
        super().__init__(f"error at line {line}: {message}")


# --- Tokens ---------------------------------------------------------------

RESERVED = frozenset(
    "let set fn if else while return print true false nil and or not".split()
)

TOKEN_PATTERN = re.compile(
    r"""
      (?P<skip>[ \t\r\n\f\v]+|\#[^\n]*)
    | (?P<int>[0-9]+)
    | (?P<string>"[^"\n]*")
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<symbol>[=!<>]=|[-+*/%<>=(){}\[\],;])
    """,
    re.VERBOSE,
)

INT = "int"
STRING = "string"
NAME = "name"
END = "end of input"


@dataclass(frozen=True)
class Token:
    """`kind` is INT, STRING, NAME or END; otherwise it is the text itself."""

    kind: str
    text: str
    line: int


def tokenize(source, line):
    """Return the tokens of `source`, whose first line is numbered `line`."""
    tokens = []
    position = 0
    while position < len(source):
        match = TOKEN_PATTERN.match(source, position)
        if match is None:
            char = source[position]
            if char == '"':
                raise WickSyntaxError(line, "unterminated string")
            raise WickSyntaxError(line, f"bad character {char}")
        text = match.group()
        group = match.lastgroup
        if group == "skip":
            line += text.count("\n")
        elif group == "symbol" or text in RESERVED:
            tokens.append(Token(text, text, line))
        else:
            tokens.append(Token(group, text, line))
        position = match.end()
    tokens.append(Token(END, "", tokens[-1].line if tokens else line))
    return tokens


# --- Syntax tree ----------------------------------------------------------
# `line` is always the line that runtime errors of the node are reported at.
# A block is a plain list of statements.


@dataclass(slots=True)
class Literal:
    value: object


@dataclass(slots=True)
class Name:
    name: str
    line: int


@dataclass(slots=True)
class ListLiteral:
    items: list


@dataclass(slots=True)
class FunctionLiteral:
    params: list
    body: list


@dataclass(slots=True)
class Unary:
    op: str
    operand: object
    line: int


@dataclass(slots=True)
class Binary:
    op: str
    left: object
    right: object
    line: int


@dataclass(slots=True)
class Logical:
    op: str
    left: object
    right: object
    line: int


@dataclass(slots=True)
class Call:
    callee: object
    args: list
    line: int


@dataclass(slots=True)
class Index:
    target: object
    index: object
    line: int


@dataclass(slots=True)
class Let:
    name: str
    value: object
    line: int


@dataclass(slots=True)
class Set:
    name: str
    value: object
    line: int


@dataclass(slots=True)
class Print:
    values: list


@dataclass(slots=True)
class Return:
    value: object  # None for a bare "return;"


@dataclass(slots=True)
class Branch:
    condition: object
    body: list
    line: int


@dataclass(slots=True)
class If:
    branches: list  # the "if" and every "else if"
    otherwise: list | None


@dataclass(slots=True)
class While:
    condition: object
    body: list
    line: int


@dataclass(slots=True)
class FunctionDeclaration:
    name: str
    params: list
    body: list
    line: int


@dataclass(slots=True)
class ExpressionStatement:
    expression: object


# --- Parser ---------------------------------------------------------------


class Parser:
    """Recursive descent parser that fails at the first impossible token."""

    COMPARISONS = frozenset(["==", "!=", "<", "<=", ">", ">="])
    CONSTANTS = {"true": True, "false": False, "nil": None}

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.function_depth = 0
        self.statement_parsers = {
            "let": self.let_statement,
            "set": self.set_statement,
            "print": self.print_statement,
            "return": self.return_statement,
            "if": self.if_statement,
            "while": self.while_statement,
        }

    def parse_program(self):
        statements = []
        while self.current.kind != END:
            statements.append(self.statement())
        return statements

    # Token helpers

    @property
    def current(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def accept(self, kind):
        """Consume and return the current token if it has `kind`."""
        return self.advance() if self.current.kind == kind else None

    def expect(self, kind):
        if self.current.kind != kind:
            raise self.unexpected(self.current)
        return self.advance()

    @staticmethod
    def unexpected(token):
        if token.kind == END:
            return WickSyntaxError(token.line, "unexpected end of input")
        return WickSyntaxError(token.line, f"unexpected {token.text}")

    # Statements

    def statement(self):
        kind = self.current.kind
        if kind == "fn" and self.tokens[self.position + 1].kind != "(":
            return self.function_declaration()
        parse = self.statement_parsers.get(kind, self.expression_statement)
        return parse()

    def block(self):
        self.expect("{")
        statements = []
        while not self.accept("}"):
            statements.append(self.statement())
        return statements

    def let_statement(self):
        return self.binding(Let)

    def set_statement(self):
        return self.binding(Set)

    def binding(self, node_type):
        self.advance()
        name = self.expect(NAME)
        self.expect("=")
        value = self.expression()
        self.expect(";")
        return node_type(name.text, value, name.line)

    def print_statement(self):
        self.advance()
        values = self.expression_list()
        self.expect(";")
        return Print(values)

    def return_statement(self):
        keyword = self.advance()
        if self.function_depth == 0:
            raise self.unexpected(keyword)
        if self.accept(";"):
            return Return(None)
        value = self.expression()
        self.expect(";")
        return Return(value)

    def if_statement(self):
        branches = [self.conditional_branch()]
        while self.accept("else"):
            if self.current.kind != "if":
                return If(branches, self.block())
            branches.append(self.conditional_branch())
        return If(branches, None)

    def conditional_branch(self):
        keyword = self.expect("if")
        condition = self.expression()
        return Branch(condition, self.block(), keyword.line)

    def while_statement(self):
        keyword = self.advance()
        condition = self.expression()
        return While(condition, self.block(), keyword.line)

    def function_declaration(self):
        self.expect("fn")
        name = self.expect(NAME)
        params, body = self.function_rest()
        return FunctionDeclaration(name.text, params, body, name.line)

    def function_rest(self):
        """Parse "(PARAMS) BLOCK"."""
        self.expect("(")
        params = []
        if not self.accept(")"):
            params.append(self.expect(NAME).text)
            while self.accept(","):
                token = self.expect(NAME)
                if token.text in params:
                    raise self.unexpected(token)
                params.append(token.text)
            self.expect(")")
        self.function_depth += 1
        body = self.block()
        self.function_depth -= 1
        return params, body

    def expression_statement(self):
        expression = self.expression()
        self.expect(";")
        return ExpressionStatement(expression)

    # Expressions, loosest binding first

    def expression(self):
        return self.left_associative(Logical, ("or",), self.conjunction)

    def conjunction(self):
        return self.left_associative(Logical, ("and",), self.negation)

    def negation(self):
        operator_token = self.accept("not")
        if operator_token:
            return Unary("not", self.negation(), operator_token.line)
        return self.comparison()

    def comparison(self):
        left = self.sum()
        if self.current.kind not in self.COMPARISONS:
            return left
        operator_token = self.advance()
        return Binary(operator_token.kind, left, self.sum(), operator_token.line)

    def sum(self):
        return self.left_associative(Binary, ("+", "-"), self.product)

    def product(self):
        return self.left_associative(Binary, ("*", "/", "%"), self.minus)

    def left_associative(self, node_type, operators, parse_operand):
        left = parse_operand()
        while self.current.kind in operators:
            token = self.advance()
            left = node_type(token.kind, left, parse_operand(), token.line)
        return left

    def minus(self):
        operator_token = self.accept("-")
        if operator_token:
            return Unary("-", self.minus(), operator_token.line)
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while True:
            if token := self.accept("("):
                node = Call(node, self.expressions_until(")"), token.line)
            elif token := self.accept("["):
                index = self.expression()
                self.expect("]")
                node = Index(node, index, token.line)
            else:
                return node

    def primary(self):
        token = self.current
        if token.kind not in (INT, STRING, NAME, "(", "[", "fn", *self.CONSTANTS):
            raise self.unexpected(token)
        self.advance()
        if token.kind == INT:
            return Literal(int(token.text))
        if token.kind == STRING:
            return Literal(token.text[1:-1])
        if token.kind == NAME:
            return Name(token.text, token.line)
        if token.kind == "[":
            return ListLiteral(self.expressions_until("]"))
        if token.kind == "fn":
            return FunctionLiteral(*self.function_rest())
        if token.kind == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        return Literal(self.CONSTANTS[token.kind])

    def expression_list(self):
        items = [self.expression()]
        while self.accept(","):
            items.append(self.expression())
        return items

    def expressions_until(self, closer):
        """Parse a possibly empty expression list and its closing token."""
        if self.accept(closer):
            return []
        items = self.expression_list()
        self.expect(closer)
        return items


# --- Values ---------------------------------------------------------------
# Integers, strings, booleans, nil and lists are the Python int, str, bool,
# None and list. bool is a subclass of int, so kinds are compared with type().


@dataclass(eq=False, slots=True)
class Function:
    name: str | None
    params: list
    body: list
    scope: "Scope"


@dataclass(eq=False, slots=True)
class Builtin:
    name: str
    arity: int
    apply: object  # raises TypeError for arguments of the wrong kind


def values_equal(left, right):
    """Deep equality, iterative so that nesting depth does not matter."""
    pending = [(left, right)]
    while pending:
        a, b = pending.pop()
        if a is b:
            continue
        if type(a) is not type(b):
            return False
        if type(a) is list:
            if len(a) != len(b):
                return False
            pending.extend(zip(a, b))
        elif a != b:
            return False
    return True


def scalar_text(value):
    if value is None:
        return "nil"
    if type(value) is bool:
        return "true" if value else "false"
    if type(value) is Function:
        return "<fn>" if value.name is None else f"<fn {value.name}>"
    if type(value) is Builtin:
        return f"<builtin {value.name}>"
    return str(value)


def list_text(items):
    """Text of a list, iterative so that nesting depth does not matter."""
    parts = ["["]
    open_lists = [iter(items)]
    at_start = True
    while open_lists:
        for item in open_lists[-1]:
            if not at_start:
                parts.append(", ")
            at_start = False
            if type(item) is list:
                parts.append("[")
                open_lists.append(iter(item))
                at_start = True
                break
            parts.append(f'"{item}"' if type(item) is str else scalar_text(item))
        else:
            parts.append("]")
            open_lists.pop()
            at_start = False
    return "".join(parts)


def to_text(value):
    return list_text(value) if type(value) is list else scalar_text(value)


def builtin_len(value):
    if type(value) not in (list, str):
        raise TypeError
    return len(value)


def builtin_push(items, value):
    if type(items) is not list:
        raise TypeError
    return items + [value]


BUILTINS = (
    Builtin("len", 1, builtin_len),
    Builtin("str", 1, to_text),
    Builtin("push", 2, builtin_push),
)


# --- Interpreter ----------------------------------------------------------


class Scope:
    __slots__ = ("bindings", "parent")

    def __init__(self, parent=None, bindings=None):
        self.parent = parent
        self.bindings = {} if bindings is None else bindings

    def find(self, name):
        """Return the bindings of the nearest scope with `name`, or None."""
        scope = self
        while scope is not None:
            if name in scope.bindings:
                return scope.bindings
            scope = scope.parent
        return None


# What executing a statement gives unless it returned a value.
COMPLETED = object()


class Interpreter:
    ARITHMETIC = {
        "+": operator.add,
        "-": operator.sub,
        "*": operator.mul,
        "/": operator.floordiv,
        "%": operator.mod,
    }
    ORDERING = {
        "<": operator.lt,
        "<=": operator.le,
        ">": operator.gt,
        ">=": operator.ge,
    }

    def __init__(self, write_line):
        self.write_line = write_line
        self.call_depth = 0
        self.executors = {
            Let: self.execute_let,
            Set: self.execute_set,
            Print: self.execute_print,
            Return: self.execute_return,
            If: self.execute_if,
            While: self.execute_while,
            FunctionDeclaration: self.execute_function_declaration,
            ExpressionStatement: self.execute_expression,
        }
        self.evaluators = {
            Literal: self.evaluate_literal,
            Name: self.evaluate_name,
            ListLiteral: self.evaluate_list,
            FunctionLiteral: self.evaluate_function,
            Unary: self.evaluate_unary,
            Binary: self.evaluate_binary,
            Logical: self.evaluate_logical,
            Call: self.evaluate_call,
            Index: self.evaluate_index,
        }

    def run(self, program):
        builtins = Scope(bindings={builtin.name: builtin for builtin in BUILTINS})
        self.execute_all(program, Scope(builtins))

    # Statements: each returns COMPLETED or the value being returned.

    def execute_all(self, statements, scope):
        for statement in statements:
            result = self.executors[type(statement)](statement, scope)
            if result is not COMPLETED:
                return result
        return COMPLETED

    @staticmethod
    def bind(node, value, scope):
        if node.name in scope.bindings:
            raise WickRuntimeError(node.line, f"duplicate name {node.name}")
        scope.bindings[node.name] = value

    def execute_let(self, node, scope):
        self.bind(node, self.evaluate(node.value, scope), scope)
        return COMPLETED

    def execute_function_declaration(self, node, scope):
        self.bind(node, Function(node.name, node.params, node.body, scope), scope)
        return COMPLETED

    def execute_set(self, node, scope):
        value = self.evaluate(node.value, scope)
        self.lookup(node, scope)[node.name] = value
        return COMPLETED

    def execute_print(self, node, scope):
        values = [self.evaluate(value, scope) for value in node.values]
        self.write_line(" ".join([to_text(value) for value in values]))
        return COMPLETED

    def execute_return(self, node, scope):
        return None if node.value is None else self.evaluate(node.value, scope)

    def execute_if(self, node, scope):
        for branch in node.branches:
            if self.condition_holds(branch, scope):
                return self.execute_all(branch.body, Scope(scope))
        if node.otherwise is not None:
            return self.execute_all(node.otherwise, Scope(scope))
        return COMPLETED

    def execute_while(self, node, scope):
        while self.condition_holds(node, scope):
            result = self.execute_all(node.body, Scope(scope))
            if result is not COMPLETED:
                return result
        return COMPLETED

    def execute_expression(self, node, scope):
        self.evaluate(node.expression, scope)
        return COMPLETED

    def condition_holds(self, node, scope):
        return self.require_boolean(self.evaluate(node.condition, scope), node.line)

    # Expressions

    def evaluate(self, node, scope):
        return self.evaluators[type(node)](node, scope)

    @staticmethod
    def require_boolean(value, line):
        if type(value) is not bool:
            raise WickRuntimeError(line, "type error")
        return value

    @staticmethod
    def lookup(node, scope):
        """Return the bindings that hold the name of `node`."""
        bindings = scope.find(node.name)
        if bindings is None:
            raise WickRuntimeError(node.line, f"unknown name {node.name}")
        return bindings

    def evaluate_literal(self, node, scope):
        return node.value

    def evaluate_name(self, node, scope):
        return self.lookup(node, scope)[node.name]

    def evaluate_list(self, node, scope):
        return [self.evaluate(item, scope) for item in node.items]

    def evaluate_function(self, node, scope):
        return Function(None, node.params, node.body, scope)

    def evaluate_unary(self, node, scope):
        value = self.evaluate(node.operand, scope)
        if node.op == "not":
            return not self.require_boolean(value, node.line)
        if type(value) is not int:
            raise WickRuntimeError(node.line, "type error")
        return -value

    def evaluate_logical(self, node, scope):
        left = self.require_boolean(self.evaluate(node.left, scope), node.line)
        if left == (node.op == "or"):
            return left
        return self.require_boolean(self.evaluate(node.right, scope), node.line)

    def evaluate_binary(self, node, scope):
        left = self.evaluate(node.left, scope)
        right = self.evaluate(node.right, scope)
        op = node.op
        if op == "==":
            return values_equal(left, right)
        if op == "!=":
            return not values_equal(left, right)

        if op in self.ORDERING:
            function, allowed = self.ORDERING[op], (int, str)
        elif op == "+":
            function, allowed = self.ARITHMETIC[op], (int, str, list)
        else:
            function, allowed = self.ARITHMETIC[op], (int,)
        if type(left) is not type(right) or type(left) not in allowed:
            raise WickRuntimeError(node.line, "type error")
        if op in ("/", "%") and right == 0:
            raise WickRuntimeError(node.line, "division by zero")
        return function(left, right)

    def evaluate_index(self, node, scope):
        target = self.evaluate(node.target, scope)
        index = self.evaluate(node.index, scope)
        if type(target) not in (list, str) or type(index) is not int:
            raise WickRuntimeError(node.line, "type error")
        if not 0 <= index < len(target):
            raise WickRuntimeError(node.line, "index out of range")
        return target[index]

    def evaluate_call(self, node, scope):
        callee = self.evaluate(node.callee, scope)
        args = [self.evaluate(arg, scope) for arg in node.args]
        if type(callee) is Function:
            return self.call_function(callee, args, node.line)
        if type(callee) is Builtin:
            return self.call_builtin(callee, args, node.line)
        raise WickRuntimeError(node.line, "type error")

    def call_function(self, function, args, line):
        if len(args) != len(function.params):
            raise WickRuntimeError(line, "wrong argument count")
        if self.call_depth >= MAX_CALL_DEPTH:
            raise WickRuntimeError(line, "call depth exceeded")
        scope = Scope(function.scope, dict(zip(function.params, args)))
        self.call_depth += 1
        result = self.execute_all(function.body, scope)
        self.call_depth -= 1
        return None if result is COMPLETED else result

    @staticmethod
    def call_builtin(builtin, args, line):
        if len(args) != builtin.arity:
            raise WickRuntimeError(line, "wrong argument count")
        try:
            return builtin.apply(*args)
        except TypeError:
            raise WickRuntimeError(line, "type error") from None


# --- Formatter ------------------------------------------------------------


class Formatter:
    """Turns a syntax tree back into canonical source text.

    `level` is the block level of the statement being formatted. Statement
    methods return text without the first line's indentation.
    """

    INDENT = "    "

    def __init__(self):
        self.statement_formatters = {
            Let: lambda node, level: self.binding("let", node, level),
            Set: lambda node, level: self.binding("set", node, level),
            Print: lambda node, level: f"print {self.commas(node.values, level)};",
            Return: self.return_statement,
            If: self.if_statement,
            While: self.while_statement,
            FunctionDeclaration: self.function_declaration,
            ExpressionStatement: lambda node, level: (
                f"{self.expression(node.expression, level)};"
            ),
        }
        self.expression_formatters = {
            Literal: self.literal,
            Name: lambda node, level: node.name,
            ListLiteral: lambda node, level: f"[{self.commas(node.items, level)}]",
            FunctionLiteral: self.function_literal,
            Unary: self.unary,
            Binary: self.binary,
            Logical: self.binary,
            Call: self.call,
            Index: self.index,
        }

    def program(self, statements):
        return self.statements(statements, 0)

    def statements(self, statements, level):
        return "".join(
            [
                f"{self.INDENT * level}{self.statement(statement, level)}\n"
                for statement in statements
            ]
        )

    def block(self, statements, level):
        """Format a block belonging to a statement at `level`."""
        body = self.statements(statements, level + 1)
        return f"{{\n{body}{self.INDENT * level}}}"

    # Statements

    def statement(self, node, level):
        return self.statement_formatters[type(node)](node, level)

    def binding(self, keyword, node, level):
        return f"{keyword} {node.name} = {self.expression(node.value, level)};"

    def return_statement(self, node, level):
        if node.value is None:
            return "return;"
        return f"return {self.expression(node.value, level)};"

    def if_statement(self, node, level):
        parts = [
            f"if {self.expression(branch.condition, level)} "
            f"{self.block(branch.body, level)}"
            for branch in node.branches
        ]
        if node.otherwise is not None:
            parts.append(self.block(node.otherwise, level))
        return " else ".join(parts)

    def while_statement(self, node, level):
        condition = self.expression(node.condition, level)
        return f"while {condition} {self.block(node.body, level)}"

    def function_declaration(self, node, level):
        params = ", ".join(node.params)
        return f"fn {node.name}({params}) {self.block(node.body, level)}"

    # Expressions

    def expression(self, node, level):
        return self.expression_formatters[type(node)](node, level)

    def commas(self, nodes, level):
        return ", ".join([self.expression(node, level) for node in nodes])

    def literal(self, node, level):
        if type(node.value) is str:
            return f'"{node.value}"'
        return scalar_text(node.value)

    def function_literal(self, node, level):
        return f"fn({', '.join(node.params)}) {self.block(node.body, level)}"

    def unary(self, node, level):
        separator = " " if node.op == "not" else ""
        return f"({node.op}{separator}{self.expression(node.operand, level)})"

    def binary(self, node, level):
        left = self.expression(node.left, level)
        right = self.expression(node.right, level)
        return f"({left} {node.op} {right})"

    def call(self, node, level):
        callee = self.expression(node.callee, level)
        return f"{callee}({self.commas(node.args, level)})"

    def index(self, node, level):
        target = self.expression(node.target, level)
        return f"{target}[{self.expression(node.index, level)}]"


# --- Command line ---------------------------------------------------------


def run_program(program):
    interpreter = Interpreter(write_line=lambda text: sys.stdout.write(text + "\n"))
    interpreter.run(program)


def format_program(program):
    sys.stdout.write(Formatter().program(program))


MODES = {"run": run_program, "format": format_program}


def main():
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)  # integers are unbounded
    sys.setrecursionlimit(1_000_000)  # nesting in the source is unbounded

    mode, _, source = sys.stdin.read().partition("\n")
    action = MODES.get(mode.strip())
    if action is None:
        print("bad mode")
        return
    try:
        action(Parser(tokenize(source, FIRST_SOURCE_LINE)).parse_program())
    except (WickSyntaxError, WickRuntimeError) as error:
        print(error)


if __name__ == "__main__":
    main()
