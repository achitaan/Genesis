"""wick: run or format programs written in a small scripting language.

The first line of stdin is the mode ("run" or "format"); the rest is source.
The pipeline is: tokenize -> Parser (syntax tree) -> Interpreter or Formatter.
"""

import re
import sys
import threading
from dataclasses import dataclass

MAX_CALL_DEPTH = 100
INDENT = "    "

# Deeply nested programs recurse deeply here too, so work in a roomy thread.
STACK_BYTES = 512 * 1024 * 1024
RECURSION_LIMIT = 1_000_000


class WickError(Exception):
    """A problem in the user's program, tied to a source line."""

    prefix = "error"

    def __init__(self, line, message):
        super().__init__(f"{self.prefix} at line {line}: {message}")


class WickSyntaxError(WickError):
    prefix = "syntax error"


class WickRuntimeError(WickError):
    prefix = "error"


# --------------------------------------------------------------------------
# Tokens

# Reserved words and symbols use their own text as their kind.
INTEGER = "INTEGER"
STRING = "STRING"
NAME = "NAME"
END = "END"

RESERVED = frozenset(
    "let set fn if else while return print true false nil and or not".split()
)

TOKEN_PATTERN = re.compile(
    r"""
      (?P<skip>    [ \t\r\f\v]+ | \#.* )
    | (?P<INTEGER> [0-9]+ )
    | (?P<STRING>  "[^"]*" )
    | (?P<NAME>    [A-Za-z_][A-Za-z0-9_]* )
    | (?P<symbol>  == | != | <= | >= | [-+*/%<>=(){}\[\],;] )
    """,
    re.VERBOSE,
)


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int


def tokenize(source_lines, first_line):
    """Return all tokens, followed by an END token on the last token's line."""
    tokens = []
    for number, text in enumerate(source_lines, first_line):
        position = 0
        while position < len(text):
            match = TOKEN_PATTERN.match(text, position)
            if match is None:
                if text[position] == '"':
                    raise WickSyntaxError(number, "unterminated string")
                raise WickSyntaxError(number, f"bad character {text[position]}")
            position = match.end()
            kind, lexeme = match.lastgroup, match.group()
            if kind == "skip":
                continue
            if kind == "symbol" or lexeme in RESERVED:
                kind = lexeme
            tokens.append(Token(kind, lexeme, number))
    tokens.append(Token(END, "", tokens[-1].line if tokens else first_line))
    return tokens


# --------------------------------------------------------------------------
# Syntax tree. `line` is always the line that runtime errors should report.


@dataclass(frozen=True, eq=False)
class Literal:
    value: object  # int, str, bool or None


@dataclass(frozen=True, eq=False)
class Variable:
    name: str
    line: int


@dataclass(frozen=True, eq=False)
class ListExpr:
    items: list


@dataclass(frozen=True, eq=False)
class FunctionExpr:
    params: list
    body: list


@dataclass(frozen=True, eq=False)
class Unary:
    operator: str  # "-" or "not"
    operand: object
    line: int


@dataclass(frozen=True, eq=False)
class Binary:
    operator: str
    left: object
    right: object
    line: int


@dataclass(frozen=True, eq=False)
class Logical:
    operator: str  # "and" or "or"
    left: object
    right: object
    line: int


@dataclass(frozen=True, eq=False)
class Call:
    callee: object
    arguments: list
    line: int


@dataclass(frozen=True, eq=False)
class Index:
    target: object
    index: object
    line: int


@dataclass(frozen=True, eq=False)
class Let:
    name: str
    value: object
    line: int


@dataclass(frozen=True, eq=False)
class Set:
    name: str
    value: object
    line: int


@dataclass(frozen=True, eq=False)
class Print:
    values: list


@dataclass(frozen=True, eq=False)
class Return:
    value: object  # an expression, or None for a bare return


@dataclass(frozen=True, eq=False)
class If:
    condition: object
    then_body: list
    else_body: object  # a list of statements, another If, or None
    line: int


@dataclass(frozen=True, eq=False)
class While:
    condition: object
    body: list
    line: int


@dataclass(frozen=True, eq=False)
class FunctionStatement:
    name: str
    function: FunctionExpr
    line: int


@dataclass(frozen=True, eq=False)
class ExpressionStatement:
    expression: object


# --------------------------------------------------------------------------
# Parser


class Parser:
    """Recursive descent parser that stops at the first impossible token."""

    COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")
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

    # Token helpers

    @property
    def current(self):
        return self.tokens[self.position]

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def at(self, *kinds):
        return self.current.kind in kinds

    def accept(self, kind):
        if self.at(kind):
            self.advance()
            return True
        return False

    def expect(self, kind):
        if not self.at(kind):
            self.fail()
        return self.advance()

    def fail(self):
        token = self.current
        if token.kind == END:
            raise WickSyntaxError(token.line, "unexpected end of input")
        raise WickSyntaxError(token.line, f"unexpected {token.text}")

    # Statements

    def program(self):
        statements = []
        while not self.at(END):
            statements.append(self.statement())
        return statements

    def block(self):
        self.expect("{")
        statements = []
        while not self.accept("}"):
            statements.append(self.statement())
        return statements

    def statement(self):
        parse = self.statement_parsers.get(self.current.kind)
        if parse is not None:
            return parse()
        if self.at("fn") and self.tokens[self.position + 1].kind != "(":
            return self.function_statement()
        expression = self.expression()
        self.expect(";")
        return ExpressionStatement(expression)

    def let_statement(self):
        return Let(*self.binding())

    def set_statement(self):
        return Set(*self.binding())

    def binding(self):
        """Parse `KEYWORD NAME = E;` into (name, value, line of the name)."""
        self.advance()
        name = self.expect(NAME)
        self.expect("=")
        value = self.expression()
        self.expect(";")
        return name.text, value, name.line

    def print_statement(self):
        self.advance()
        values = self.expressions()
        self.expect(";")
        return Print(values)

    def return_statement(self):
        if self.function_depth == 0:
            self.fail()
        self.advance()
        value = None if self.at(";") else self.expression()
        self.expect(";")
        return Return(value)

    def if_statement(self):
        line = self.advance().line
        condition = self.expression()
        then_body = self.block()
        else_body = None
        if self.accept("else"):
            else_body = self.if_statement() if self.at("if") else self.block()
        return If(condition, then_body, else_body, line)

    def while_statement(self):
        line = self.advance().line
        condition = self.expression()
        return While(condition, self.block(), line)

    def function_statement(self):
        self.advance()
        name = self.expect(NAME)
        return FunctionStatement(name.text, self.function_rest(), name.line)

    def function_rest(self):
        """Parse `(PARAMS) BLOCK`, the part shared by both function forms."""
        self.expect("(")
        params = []
        if not self.at(")"):
            params.append(self.parameter(params))
            while self.accept(","):
                params.append(self.parameter(params))
        self.expect(")")
        self.function_depth += 1
        body = self.block()
        self.function_depth -= 1
        return FunctionExpr(params, body)

    def parameter(self, earlier):
        if self.current.text in earlier:
            self.fail()
        return self.expect(NAME).text

    # Expressions, loosest binding first

    def expressions(self):
        """Parse one or more comma-separated expressions."""
        result = [self.expression()]
        while self.accept(","):
            result.append(self.expression())
        return result

    def expressions_until(self, closer):
        """Parse a possibly empty expression list and its closing token."""
        result = [] if self.at(closer) else self.expressions()
        self.expect(closer)
        return result

    def expression(self):
        return self.left_associative(Logical, ("or",), self.conjunction)

    def conjunction(self):
        return self.left_associative(Logical, ("and",), self.negation)

    def negation(self):
        if self.at("not"):
            line = self.advance().line
            return Unary("not", self.negation(), line)
        return self.comparison()

    def comparison(self):
        left = self.sum()
        if self.at(*self.COMPARISONS):
            operator = self.advance()
            return Binary(operator.text, left, self.sum(), operator.line)
        return left

    def sum(self):
        return self.left_associative(Binary, ("+", "-"), self.product)

    def product(self):
        return self.left_associative(Binary, ("*", "/", "%"), self.minus)

    def left_associative(self, node_type, operators, parse_operand):
        left = parse_operand()
        while self.at(*operators):
            operator = self.advance()
            left = node_type(operator.text, left, parse_operand(), operator.line)
        return left

    def minus(self):
        if self.at("-"):
            line = self.advance().line
            return Unary("-", self.minus(), line)
        return self.postfix()

    def postfix(self):
        result = self.primary()
        while self.at("(", "["):
            opener = self.advance()
            if opener.kind == "(":
                result = Call(result, self.expressions_until(")"), opener.line)
            else:
                index = self.expression()
                self.expect("]")
                result = Index(result, index, opener.line)
        return result

    def primary(self):
        token = self.current
        if token.kind == INTEGER:
            self.advance()
            return Literal(int(token.text))
        if token.kind == STRING:
            self.advance()
            return Literal(token.text[1:-1])
        if token.kind == NAME:
            self.advance()
            return Variable(token.text, token.line)
        if token.kind in self.CONSTANTS:
            self.advance()
            return Literal(self.CONSTANTS[token.kind])
        if self.accept("("):
            inner = self.expression()
            self.expect(")")
            return inner
        if self.accept("["):
            return ListExpr(self.expressions_until("]"))
        if self.accept("fn"):
            return self.function_rest()
        return self.fail()


# --------------------------------------------------------------------------
# Values. Integers, strings, booleans, nil and lists are the Python int, str,
# bool, None and list; lists are never mutated once built.


class Closure:
    def __init__(self, name, function, scope):
        self.name = name  # None for anonymous functions
        self.params = function.params
        self.body = function.body
        self.scope = scope


class Builtin:
    def __init__(self, name, arity, apply):
        self.name = name
        self.arity = arity
        self.apply = apply  # raises TypeError for unsuitable arguments


def is_integer(value):
    return type(value) is int  # bool is a subclass of int, but not a number here


def both(kind, left, right):
    return type(left) is kind and type(right) is kind


def values_equal(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        if len(left) != len(right):
            return False
        # A plain loop: recursing through all() would hit C stack limits.
        for left_item, right_item in zip(left, right):
            if not values_equal(left_item, right_item):
                return False
        return True
    return left == right  # functions fall back to identity


def to_text(value):
    """The text print shows for a value."""
    return value if isinstance(value, str) else to_nested_text(value)


def to_nested_text(value):
    """The text shown for a value inside a list, and for literals in source."""
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, list):
        return "[" + ", ".join([to_nested_text(item) for item in value]) + "]"
    if isinstance(value, Closure):
        return "<fn>" if value.name is None else f"<fn {value.name}>"
    if isinstance(value, Builtin):
        return f"<builtin {value.name}>"
    return str(value)


def builtin_len(value):
    if not isinstance(value, (list, str)):
        raise TypeError
    return len(value)


def builtin_push(items, value):
    if not isinstance(items, list):
        raise TypeError
    return items + [value]


BUILTINS = (
    Builtin("len", 1, builtin_len),
    Builtin("str", 1, to_text),
    Builtin("push", 2, builtin_push),
)


# --------------------------------------------------------------------------
# Interpreter


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}

    def find(self, name, line):
        """Return the values of the nearest scope that binds the name."""
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope.values
            scope = scope.parent
        raise WickRuntimeError(line, f"unknown name {name}")

    def bind(self, name, value, line):
        if name in self.values:
            raise WickRuntimeError(line, f"duplicate name {name}")
        self.values[name] = value


class Returned:
    """Signals that a statement executed a return, carrying its value."""

    def __init__(self, value):
        self.value = value


INTEGER_OPERATIONS = {
    "+": lambda a, b: a + b,
    "-": lambda a, b: a - b,
    "*": lambda a, b: a * b,
    "/": lambda a, b: a // b,
    "%": lambda a, b: a % b,
}

ORDERINGS = {
    "<": lambda a, b: a < b,
    "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b,
    ">=": lambda a, b: a >= b,
}


def apply_binary(operator, left, right, line):
    if operator == "==":
        return values_equal(left, right)
    if operator == "!=":
        return not values_equal(left, right)
    if operator in ORDERINGS:
        if both(int, left, right) or both(str, left, right):
            return ORDERINGS[operator](left, right)
        raise WickRuntimeError(line, "type error")
    if operator == "+" and (both(str, left, right) or both(list, left, right)):
        return left + right
    if not both(int, left, right):
        raise WickRuntimeError(line, "type error")
    if operator in ("/", "%") and right == 0:
        raise WickRuntimeError(line, "division by zero")
    return INTEGER_OPERATIONS[operator](left, right)


class Interpreter:
    """Walks the syntax tree.

    Statement handlers return None, or a Returned to unwind to the caller.
    """

    def __init__(self, write):
        self.write = write
        self.call_depth = 0
        self.evaluators = {
            Literal: self.eval_literal,
            Variable: self.eval_variable,
            ListExpr: self.eval_list,
            FunctionExpr: self.eval_function,
            Unary: self.eval_unary,
            Binary: self.eval_binary,
            Logical: self.eval_logical,
            Call: self.eval_call,
            Index: self.eval_index,
        }
        self.executors = {
            Let: self.exec_let,
            Set: self.exec_set,
            Print: self.exec_print,
            Return: self.exec_return,
            If: self.exec_if,
            While: self.exec_while,
            FunctionStatement: self.exec_function,
            ExpressionStatement: self.exec_expression,
        }

    def run(self, program):
        builtins = Scope()
        for builtin in BUILTINS:
            builtins.values[builtin.name] = builtin
        self.execute_all(program, Scope(builtins))

    # Statements

    def execute_all(self, statements, scope):
        for statement in statements:
            returned = self.executors[type(statement)](statement, scope)
            if returned is not None:
                return returned
        return None

    def exec_let(self, node, scope):
        scope.bind(node.name, self.evaluate(node.value, scope), node.line)

    def exec_set(self, node, scope):
        value = self.evaluate(node.value, scope)
        scope.find(node.name, node.line)[node.name] = value

    def exec_print(self, node, scope):
        values = [self.evaluate(value, scope) for value in node.values]
        self.write(" ".join(map(to_text, values)) + "\n")

    def exec_return(self, node, scope):
        if node.value is None:
            return Returned(None)
        return Returned(self.evaluate(node.value, scope))

    def exec_if(self, node, scope):
        while True:
            if self.evaluate_boolean(node.condition, scope, node.line):
                return self.execute_all(node.then_body, Scope(scope))
            if node.else_body is None:
                return None
            if not isinstance(node.else_body, If):
                return self.execute_all(node.else_body, Scope(scope))
            node = node.else_body

    def exec_while(self, node, scope):
        while self.evaluate_boolean(node.condition, scope, node.line):
            returned = self.execute_all(node.body, Scope(scope))
            if returned is not None:
                return returned
        return None

    def exec_function(self, node, scope):
        scope.bind(node.name, Closure(node.name, node.function, scope), node.line)

    def exec_expression(self, node, scope):
        self.evaluate(node.expression, scope)

    # Expressions

    def evaluate(self, node, scope):
        return self.evaluators[type(node)](node, scope)

    def evaluate_boolean(self, node, scope, line):
        value = self.evaluate(node, scope)
        if not isinstance(value, bool):
            raise WickRuntimeError(line, "type error")
        return value

    def eval_literal(self, node, scope):
        return node.value

    def eval_variable(self, node, scope):
        return scope.find(node.name, node.line)[node.name]

    def eval_list(self, node, scope):
        return [self.evaluate(item, scope) for item in node.items]

    def eval_function(self, node, scope):
        return Closure(None, node, scope)

    def eval_unary(self, node, scope):
        if node.operator == "not":
            return not self.evaluate_boolean(node.operand, scope, node.line)
        value = self.evaluate(node.operand, scope)
        if not is_integer(value):
            raise WickRuntimeError(node.line, "type error")
        return -value

    def eval_binary(self, node, scope):
        left = self.evaluate(node.left, scope)
        right = self.evaluate(node.right, scope)
        return apply_binary(node.operator, left, right, node.line)

    def eval_logical(self, node, scope):
        left = self.evaluate_boolean(node.left, scope, node.line)
        if left == (node.operator == "or"):
            return left
        return self.evaluate_boolean(node.right, scope, node.line)

    def eval_index(self, node, scope):
        target = self.evaluate(node.target, scope)
        index = self.evaluate(node.index, scope)
        if not isinstance(target, (list, str)) or not is_integer(index):
            raise WickRuntimeError(node.line, "type error")
        if not 0 <= index < len(target):
            raise WickRuntimeError(node.line, "index out of range")
        return target[index]

    def eval_call(self, node, scope):
        callee = self.evaluate(node.callee, scope)
        arguments = [self.evaluate(item, scope) for item in node.arguments]
        if isinstance(callee, Closure):
            return self.call_closure(callee, arguments, node.line)
        if isinstance(callee, Builtin):
            return self.call_builtin(callee, arguments, node.line)
        raise WickRuntimeError(node.line, "type error")

    def call_builtin(self, builtin, arguments, line):
        if len(arguments) != builtin.arity:
            raise WickRuntimeError(line, "wrong argument count")
        try:
            return builtin.apply(*arguments)
        except TypeError:
            raise WickRuntimeError(line, "type error") from None

    def call_closure(self, closure, arguments, line):
        if len(arguments) != len(closure.params):
            raise WickRuntimeError(line, "wrong argument count")
        if self.call_depth >= MAX_CALL_DEPTH:
            raise WickRuntimeError(line, "call depth exceeded")
        scope = Scope(closure.scope)
        scope.values.update(zip(closure.params, arguments))
        self.call_depth += 1
        returned = self.execute_all(closure.body, scope)
        self.call_depth -= 1
        return None if returned is None else returned.value


# --------------------------------------------------------------------------
# Formatter


class Formatter:
    """Turns a syntax tree back into source in the canonical layout.

    `level` is the indentation level of the line the current statement is on.
    """

    def program(self, statements):
        return "".join(self.lines(statements, 0))

    def lines(self, statements, level):
        return [
            f"{INDENT * level}{self.statement(statement, level)}\n"
            for statement in statements
        ]

    def block(self, statements, level):
        body = "".join(self.lines(statements, level + 1))
        return f"{{\n{body}{INDENT * level}}}"

    def statement(self, node, level):
        match node:
            case Let(name, value):
                return f"let {name} = {self.expression(value, level)};"
            case Set(name, value):
                return f"set {name} = {self.expression(value, level)};"
            case Print(values):
                return f"print {self.expressions(values, level)};"
            case Return(None):
                return "return;"
            case Return(value):
                return f"return {self.expression(value, level)};"
            case If():
                return self.if_statement(node, level)
            case While(condition, body):
                header = self.expression(condition, level)
                return f"while {header} {self.block(body, level)}"
            case FunctionStatement(name, function):
                return f"fn {name}{self.function_rest(function, level)}"
            case ExpressionStatement(expression):
                return f"{self.expression(expression, level)};"
        raise AssertionError(f"unhandled statement {node!r}")

    def if_statement(self, node, level):
        parts = []
        while isinstance(node, If):
            condition = self.expression(node.condition, level)
            parts.append(f"if {condition} {self.block(node.then_body, level)}")
            node = node.else_body
        if node is not None:
            parts.append(self.block(node, level))
        return " else ".join(parts)

    def expressions(self, nodes, level):
        return ", ".join(self.expression(node, level) for node in nodes)

    def expression(self, node, level):
        match node:
            case Literal(value):
                return to_nested_text(value)
            case Variable(name):
                return name
            case ListExpr(items):
                return f"[{self.expressions(items, level)}]"
            case FunctionExpr():
                return f"fn{self.function_rest(node, level)}"
            case Unary(operator, operand):
                space = " " if operator == "not" else ""
                return f"({operator}{space}{self.expression(operand, level)})"
            case Binary(operator, left, right) | Logical(operator, left, right):
                left_text = self.expression(left, level)
                right_text = self.expression(right, level)
                return f"({left_text} {operator} {right_text})"
            case Call(callee, arguments):
                callee_text = self.expression(callee, level)
                return f"{callee_text}({self.expressions(arguments, level)})"
            case Index(target, index):
                target_text = self.expression(target, level)
                return f"{target_text}[{self.expression(index, level)}]"
        raise AssertionError(f"unhandled expression {node!r}")

    def function_rest(self, function, level):
        params = ", ".join(function.params)
        return f"({params}) {self.block(function.body, level)}"


# --------------------------------------------------------------------------


def main():
    mode, *source_lines = sys.stdin.read().split("\n")
    mode = mode.strip()
    if mode not in ("run", "format"):
        print("bad mode")
        return
    try:
        program = Parser(tokenize(source_lines, first_line=2)).program()
        if mode == "run":
            Interpreter(sys.stdout.write).run(program)
        else:
            sys.stdout.write(Formatter().program(program))
    except WickError as error:
        print(error)


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    sys.stdout.reconfigure(encoding="utf-8")
    sys.set_int_max_str_digits(0)  # integers are unbounded
    sys.setrecursionlimit(RECURSION_LIMIT)
    threading.stack_size(STACK_BYTES)
    worker = threading.Thread(target=main)
    worker.start()
    worker.join()
