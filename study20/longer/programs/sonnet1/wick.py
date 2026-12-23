#!/usr/bin/env python3
"""wick: a small scripting language with "run" and "format" modes.

The pipeline is: tokenize -> parse into an AST -> interpret or format.
"""

import re
import sys
import threading
from dataclasses import dataclass

MAX_CALL_DEPTH = 100

KEYWORDS = frozenset(
    "let set fn if else while return print true false nil and or not".split()
)
COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")

TOKEN_PATTERN = re.compile(
    r"""
    (?P<space>[ \t\r\f\v]+|\#[^\n]*)
  | (?P<newline>\n)
  | (?P<int>[0-9]+)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<string>"[^"\n]*")
  | (?P<symbol>==|!=|<=|>=|[-+*/%<>=(){}\[\],;])
    """,
    re.VERBOSE,
)


class ScriptError(Exception):
    """An error tied to a source line."""

    def __init__(self, line, message):
        super().__init__(line, message)
        self.line = line
        self.message = message


# ---------------------------------------------------------------- lexer

@dataclass(frozen=True)
class Token:
    kind: str  # "int", "name", "string", "keyword", "symbol" or "end"
    text: str
    line: int


def tokenize(source, first_line):
    tokens = []
    line = first_line
    position = 0
    while position < len(source):
        match = TOKEN_PATTERN.match(source, position)
        if match is None:
            char = source[position]
            if char == '"':
                raise ScriptError(line, "unterminated string")
            raise ScriptError(line, f"bad character {char}")
        kind, text = match.lastgroup, match.group()
        if kind == "newline":
            line += 1
        elif kind != "space":
            if kind == "name" and text in KEYWORDS:
                kind = "keyword"
            tokens.append(Token(kind, text, line))
        position = match.end()
    end_line = tokens[-1].line if tokens else first_line
    tokens.append(Token("end", "", end_line))
    return tokens


# ---------------------------------------------------------------- syntax tree

@dataclass
class Literal:
    value: object


@dataclass
class Name:
    name: str
    line: int


@dataclass
class ListExpr:
    items: list


@dataclass
class FunctionExpr:
    params: list
    body: list


@dataclass
class Unary:
    op: str
    operand: object
    line: int


@dataclass
class Binary:
    op: str
    left: object
    right: object
    line: int


@dataclass
class Call:
    callee: object
    args: list
    line: int


@dataclass
class Index:
    target: object
    index: object
    line: int


@dataclass
class Let:
    name: str
    value: object
    line: int


@dataclass
class Set:
    name: str
    value: object
    line: int


@dataclass
class Print:
    values: list


@dataclass
class Return:
    value: object  # None for a bare "return;"


@dataclass
class If:
    condition: object
    then: list
    otherwise: object  # None, a list of statements, or a chained If
    line: int


@dataclass
class While:
    condition: object
    body: list
    line: int


@dataclass
class FunctionDef:
    name: str
    function: FunctionExpr
    line: int


@dataclass
class ExprStatement:
    expr: object


# ---------------------------------------------------------------- parser

class Parser:
    """Recursive descent parser; one method per precedence level."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.function_depth = 0

    @property
    def current(self):
        return self.tokens[self.position]

    def unexpected(self, token=None):
        token = token or self.current
        if token.kind == "end":
            return ScriptError(token.line, "unexpected end of input")
        return ScriptError(token.line, f"unexpected {token.text}")

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def at(self, *texts):
        # String tokens keep their quotes, so they never match these texts.
        return self.current.text in texts

    def accept(self, text):
        return self.advance() if self.at(text) else None

    def expect(self, text):
        if not self.at(text):
            raise self.unexpected()
        return self.advance()

    def expect_name(self):
        if self.current.kind != "name":
            raise self.unexpected()
        return self.advance()

    def parse_program(self):
        statements = []
        while self.current.kind != "end":
            statements.append(self.statement())
        return statements

    def block(self):
        self.expect("{")
        statements = []
        while not self.accept("}"):
            statements.append(self.statement())
        return statements

    def statement(self):
        if self.at("let", "set"):
            return self.binding()
        if self.at("print"):
            self.advance()
            values = self.comma_separated(self.expression)
            self.expect(";")
            return Print(values)
        if self.at("return"):
            return self.return_statement()
        if self.at("if"):
            return self.if_statement()
        if self.at("while"):
            line = self.advance().line
            condition = self.expression()
            return While(condition, self.block(), line)
        if self.at("fn") and self.tokens[self.position + 1].text != "(":
            self.advance()
            name = self.expect_name()
            return FunctionDef(name.text, self.function_rest(), name.line)
        expr = self.expression()
        self.expect(";")
        return ExprStatement(expr)

    def binding(self):
        node_type = Let if self.advance().text == "let" else Set
        name = self.expect_name()
        self.expect("=")
        value = self.expression()
        self.expect(";")
        return node_type(name.text, value, name.line)

    def return_statement(self):
        if self.function_depth == 0:
            raise self.unexpected()
        self.advance()
        value = None if self.at(";") else self.expression()
        self.expect(";")
        return Return(value)

    def if_statement(self):
        line = self.expect("if").line
        condition = self.expression()
        then = self.block()
        otherwise = None
        if self.accept("else"):
            otherwise = self.if_statement() if self.at("if") else self.block()
        return If(condition, then, otherwise, line)

    def function_rest(self):
        """Parse "(PARAMS) BLOCK"."""
        self.expect("(")
        params = []
        if not self.at(")"):
            while True:
                token = self.expect_name()
                if token.text in params:
                    raise self.unexpected(token)
                params.append(token.text)
                if not self.accept(","):
                    break
        self.expect(")")
        self.function_depth += 1
        body = self.block()
        self.function_depth -= 1
        return FunctionExpr(params, body)

    def comma_separated(self, parse_item):
        items = [parse_item()]
        while self.accept(","):
            items.append(parse_item())
        return items

    def items_until(self, closer):
        items = [] if self.at(closer) else self.comma_separated(self.expression)
        self.expect(closer)
        return items

    def left_associative(self, operators, operand):
        node = operand()
        while self.at(*operators):
            token = self.advance()
            node = Binary(token.text, node, operand(), token.line)
        return node

    def expression(self):
        return self.left_associative(("or",), self.conjunction)

    def conjunction(self):
        return self.left_associative(("and",), self.negation)

    def negation(self):
        if self.at("not"):
            line = self.advance().line
            return Unary("not", self.negation(), line)
        return self.comparison()

    def comparison(self):
        node = self.additive()
        if self.at(*COMPARISONS):
            token = self.advance()
            node = Binary(token.text, node, self.additive(), token.line)
        return node

    def additive(self):
        return self.left_associative(("+", "-"), self.multiplicative)

    def multiplicative(self):
        return self.left_associative(("*", "/", "%"), self.unary)

    def unary(self):
        if self.at("-"):
            line = self.advance().line
            return Unary("-", self.unary(), line)
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while self.at("(", "["):
            token = self.advance()
            if token.text == "(":
                node = Call(node, self.items_until(")"), token.line)
            else:
                index = self.expression()
                self.expect("]")
                node = Index(node, index, token.line)
        return node

    def primary(self):
        token = self.current
        if token.kind == "int":
            self.advance()
            return Literal(int(token.text))
        if token.kind == "string":
            self.advance()
            return Literal(token.text[1:-1])
        if token.kind == "name":
            self.advance()
            return Name(token.text, token.line)
        constants = {"true": True, "false": False, "nil": None}
        if token.text in constants:
            self.advance()
            return Literal(constants[token.text])
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.accept("["):
            return ListExpr(self.items_until("]"))
        if self.accept("fn"):
            return self.function_rest()
        raise self.unexpected()


# ---------------------------------------------------------------- formatter

class Formatter:
    INDENT = "    "

    def program(self, statements):
        return "".join(self.statement(s, 0) + "\n" for s in statements)

    def block(self, statements, level):
        """Return "{ ... }" whose closing brace sits at the given level."""
        lines = ["{"]
        lines += [self.statement(s, level + 1) for s in statements]
        lines.append(self.INDENT * level + "}")
        return "\n".join(lines)

    def statement(self, node, level):
        return self.INDENT * level + self.statement_body(node, level)

    def statement_body(self, node, level):
        def expr(child):
            return self.expression(child, level)

        match node:
            case Let(name, value):
                return f"let {name} = {expr(value)};"
            case Set(name, value):
                return f"set {name} = {expr(value)};"
            case Print(values):
                return f"print {', '.join(map(expr, values))};"
            case Return(None):
                return "return;"
            case Return(value):
                return f"return {expr(value)};"
            case If():
                return self.if_chain(node, level)
            case While(condition, body):
                return f"while {expr(condition)} {self.block(body, level)}"
            case FunctionDef(name, function):
                params = ", ".join(function.params)
                return f"fn {name}({params}) {self.block(function.body, level)}"
            case ExprStatement(value):
                return f"{expr(value)};"

    def if_chain(self, node, level):
        parts = []
        while isinstance(node, If):
            condition = self.expression(node.condition, level)
            parts.append(f"if {condition} {self.block(node.then, level)}")
            node = node.otherwise
        if node is not None:
            parts.append(self.block(node, level))
        return " else ".join(parts)

    def expression(self, node, level):
        def expr(child):
            return self.expression(child, level)

        match node:
            case Literal(value):
                if isinstance(value, str):
                    return f'"{value}"'
                return to_text(value)
            case Name(name):
                return name
            case ListExpr(items):
                return f"[{', '.join(map(expr, items))}]"
            case FunctionExpr(params, body):
                return f"fn({', '.join(params)}) {self.block(body, level)}"
            case Unary("not", operand):
                return f"(not {expr(operand)})"
            case Unary(op, operand):
                return f"({op}{expr(operand)})"
            case Binary(op, left, right):
                return f"({expr(left)} {op} {expr(right)})"
            case Call(callee, args):
                return f"{expr(callee)}({', '.join(map(expr, args))})"
            case Index(target, index):
                return f"{expr(target)}[{expr(index)}]"


# ---------------------------------------------------------------- values

@dataclass(eq=False)
class Function:
    name: object  # None for anonymous functions
    params: list
    body: list
    scope: "Scope"


@dataclass(eq=False)
class Builtin:
    name: str
    arity: int
    implementation: object  # returns NotImplemented for bad argument types


def builtin_len(value):
    return len(value) if isinstance(value, (list, str)) else NotImplemented


def builtin_push(items, value):
    return items + [value] if isinstance(items, list) else NotImplemented


def scalar_text(value):
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, Function):
        return f"<fn {value.name}>" if value.name else "<fn>"
    if isinstance(value, Builtin):
        return f"<builtin {value.name}>"
    return str(value)


def to_text(value):
    """Render a value; iterative so that deeply nested lists are safe."""
    if not isinstance(value, list):
        return scalar_text(value)
    pieces = []
    stack = [(False, value)]  # (is literal text, payload)
    while stack:
        is_text, item = stack.pop()
        if is_text:
            pieces.append(item)
        elif isinstance(item, list):
            parts = [(True, "[")]
            for position, element in enumerate(item):
                if position:
                    parts.append((True, ", "))
                parts.append((False, element))
            parts.append((True, "]"))
            stack.extend(reversed(parts))
        elif isinstance(item, str):
            pieces.append(f'"{item}"')
        else:
            pieces.append(scalar_text(item))
    return "".join(pieces)


def values_equal(left, right):
    pending = [(left, right)]
    while pending:
        a, b = pending.pop()
        if type(a) is not type(b):
            return False
        if isinstance(a, list):
            if len(a) != len(b):
                return False
            pending.extend(zip(a, b))
        elif a != b:  # functions compare by identity
            return False
    return True


# ---------------------------------------------------------------- interpreter

class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}

    def declare(self, name, value, line):
        if name in self.values:
            raise ScriptError(line, f"duplicate name {name}")
        self.values[name] = value

    def owner(self, name, line):
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope
            scope = scope.parent
        raise ScriptError(line, f"unknown name {name}")


class ReturnSignal(Exception):
    def __init__(self, value):
        super().__init__()
        self.value = value


class Interpreter:
    def __init__(self, out):
        self.out = out
        self.depth = 0

    def run(self, program):
        builtins = Scope()
        for builtin in (
            Builtin("len", 1, builtin_len),
            Builtin("str", 1, to_text),
            Builtin("push", 2, builtin_push),
        ):
            builtins.values[builtin.name] = builtin
        self.execute_all(program, Scope(builtins))

    def execute_all(self, statements, scope):
        for statement in statements:
            self.execute(statement, scope)

    def execute(self, node, scope):
        match node:
            case Let(name, value, line):
                scope.declare(name, self.evaluate(value, scope), line)
            case Set(name, value, line):
                result = self.evaluate(value, scope)
                scope.owner(name, line).values[name] = result
            case Print(values):
                results = [self.evaluate(v, scope) for v in values]
                self.out.write(" ".join(map(to_text, results)) + "\n")
            case Return(value):
                raise ReturnSignal(
                    None if value is None else self.evaluate(value, scope)
                )
            case If(condition, then, otherwise, line):
                if self.condition(condition, scope, line):
                    self.execute_all(then, Scope(scope))
                elif isinstance(otherwise, If):
                    self.execute(otherwise, scope)
                elif otherwise is not None:
                    self.execute_all(otherwise, Scope(scope))
            case While(condition, body, line):
                while self.condition(condition, scope, line):
                    self.execute_all(body, Scope(scope))
            case FunctionDef(name, function, line):
                value = Function(name, function.params, function.body, scope)
                scope.declare(name, value, line)
            case ExprStatement(value):
                self.evaluate(value, scope)

    def condition(self, node, scope, line):
        return self.boolean(self.evaluate(node, scope), line)

    @staticmethod
    def boolean(value, line):
        if not isinstance(value, bool):
            raise ScriptError(line, "type error")
        return value

    def evaluate(self, node, scope):
        match node:
            case Literal(value):
                return value
            case Name(name, line):
                return scope.owner(name, line).values[name]
            case ListExpr(items):
                return [self.evaluate(item, scope) for item in items]
            case FunctionExpr(params, body):
                return Function(None, params, body, scope)
            case Unary(op, operand, line):
                value = self.evaluate(operand, scope)
                if op == "not":
                    return not self.boolean(value, line)
                if type(value) is not int:
                    raise ScriptError(line, "type error")
                return -value
            case Binary("and" | "or" as op, left, right, line):
                value = self.boolean(self.evaluate(left, scope), line)
                if value == (op == "or"):
                    return value
                return self.boolean(self.evaluate(right, scope), line)
            case Binary(op, left, right, line):
                a = self.evaluate(left, scope)
                b = self.evaluate(right, scope)
                return self.binary(op, a, b, line)
            case Call(callee, args, line):
                function = self.evaluate(callee, scope)
                values = [self.evaluate(a, scope) for a in args]
                return self.call(function, values, line)
            case Index(target, index, line):
                container = self.evaluate(target, scope)
                position = self.evaluate(index, scope)
                if not isinstance(container, (list, str)) or type(position) is not int:
                    raise ScriptError(line, "type error")
                if not 0 <= position < len(container):
                    raise ScriptError(line, "index out of range")
                return container[position]

    @staticmethod
    def binary(op, a, b, line):
        if op == "==":
            return values_equal(a, b)
        if op == "!=":
            return not values_equal(a, b)

        same_type = type(a) is type(b)
        if op == "+":
            valid = same_type and type(a) in (int, str, list)
        elif op in COMPARISONS:
            valid = same_type and type(a) in (int, str)
        else:
            valid = same_type and type(a) is int
        if not valid:
            raise ScriptError(line, "type error")
        if op in ("/", "%") and b == 0:
            raise ScriptError(line, "division by zero")

        match op:
            case "+":
                return a + b
            case "-":
                return a - b
            case "*":
                return a * b
            case "/":
                return a // b
            case "%":
                return a % b
            case "<":
                return a < b
            case "<=":
                return a <= b
            case ">":
                return a > b
            case ">=":
                return a >= b

    def call(self, function, args, line):
        if isinstance(function, Builtin):
            if len(args) != function.arity:
                raise ScriptError(line, "wrong argument count")
            result = function.implementation(*args)
            if result is NotImplemented:
                raise ScriptError(line, "type error")
            return result
        if not isinstance(function, Function):
            raise ScriptError(line, "type error")
        if len(args) != len(function.params):
            raise ScriptError(line, "wrong argument count")
        if self.depth >= MAX_CALL_DEPTH:
            raise ScriptError(line, "call depth exceeded")

        scope = Scope(function.scope)
        scope.values.update(zip(function.params, args))
        self.depth += 1
        try:
            self.execute_all(function.body, scope)
        except ReturnSignal as signal:
            return signal.value
        finally:
            self.depth -= 1
        return None


# ---------------------------------------------------------------- entry point

def process(text, out):
    mode, _, source = text.partition("\n")
    mode = mode.strip()
    if mode not in ("run", "format"):
        out.write("bad mode\n")
        return
    try:
        program = Parser(tokenize(source, first_line=2)).parse_program()
    except ScriptError as error:
        out.write(f"syntax error at line {error.line}: {error.message}\n")
        return
    if mode == "format":
        out.write(Formatter().program(program))
        return
    try:
        Interpreter(out).run(program)
    except ScriptError as error:
        out.write(f"error at line {error.line}: {error.message}\n")


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    # Deeply nested source and 100 script calls need more than the default stack.
    sys.setrecursionlimit(100_000)
    threading.stack_size(256 * 1024 * 1024)
    worker = threading.Thread(target=process, args=(sys.stdin.read(), sys.stdout))
    worker.start()
    worker.join()


if __name__ == "__main__":
    main()
