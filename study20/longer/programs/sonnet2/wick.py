#!/usr/bin/env python3
"""wick: run or format programs written in a small scripting language.

Pipeline: tokenize -> parse (AST) -> either Interpreter or Formatter.
"""
import re
import sys
import threading
from dataclasses import dataclass

MAX_CALL_DEPTH = 100
KEYWORDS = frozenset(
    "let set fn if else while return print true false nil and or not".split())
COMPARISONS = ("==", "!=", "<", "<=", ">", ">=")


# ---------------------------------------------------------------- errors

class WickSyntaxError(Exception):
    def __init__(self, line, message):
        super().__init__(f"syntax error at line {line}: {message}")


class WickRuntimeError(Exception):
    def __init__(self, line, message):
        super().__init__(f"error at line {line}: {message}")


# ---------------------------------------------------------------- lexer

@dataclass(frozen=True)
class Token:
    kind: str  # "int", "string", "name", "keyword", "symbol" or "end"
    text: str
    line: int


TOKEN_PATTERN = re.compile(r"""
      (?P<space>[ \t\r\f\v]+|\#[^\n]*)
    | (?P<newline>\n)
    | (?P<int>[0-9]+)
    | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
    | (?P<string>"[^"\n]*")
    | (?P<symbol>==|!=|<=|>=|[-+*/%<>=(){}\[\],;])
""", re.VERBOSE)


def tokenize(source, first_line):
    tokens = []
    line = first_line
    position = 0
    while position < len(source):
        match = TOKEN_PATTERN.match(source, position)
        if match is None:
            char = source[position]
            if char == '"':
                raise WickSyntaxError(line, "unterminated string")
            raise WickSyntaxError(line, f"bad character {char}")
        kind, text = match.lastgroup, match.group()
        if kind == "newline":
            line += 1
        elif kind != "space":
            if kind == "name" and text in KEYWORDS:
                kind = "keyword"
            tokens.append(Token(kind, text, line))
        position = match.end()
    last_line = tokens[-1].line if tokens else first_line
    tokens.append(Token("end", "", last_line))
    return tokens


# ---------------------------------------------------------------- AST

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
    then_body: list
    else_body: object  # None, a list of statements, or a nested If
    line: int


@dataclass
class While:
    condition: object
    body: list
    line: int


@dataclass
class FunctionDecl:
    name: str
    function: FunctionExpr
    line: int


@dataclass
class ExprStatement:
    value: object


# ---------------------------------------------------------------- parser

class Parser:
    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.function_depth = 0

    # -- token helpers

    @property
    def current(self):
        return self.tokens[self.position]

    def at(self, *texts):
        token = self.current
        return token.kind in ("symbol", "keyword") and token.text in texts

    def advance(self):
        token = self.current
        self.position += 1
        return token

    def accept(self, text):
        if self.at(text):
            return self.advance()
        return None

    def fail(self, token=None):
        token = token or self.current
        if token.kind == "end":
            raise WickSyntaxError(token.line, "unexpected end of input")
        raise WickSyntaxError(token.line, f"unexpected {token.text}")

    def expect(self, text):
        if not self.at(text):
            self.fail()
        return self.advance()

    def expect_name(self):
        if self.current.kind != "name":
            self.fail()
        return self.advance()

    # -- statements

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
        if self.at("if"):
            return self.if_statement()
        if self.at("while"):
            line = self.advance().line
            condition = self.expression()
            return While(condition, self.block(), line)
        if self.at("fn") and self.tokens[self.position + 1].text != "(":
            self.advance()
            name = self.expect_name()
            return FunctionDecl(name.text, self.function_rest(), name.line)
        node = self.simple_statement()
        self.expect(";")
        return node

    def simple_statement(self):
        if self.at("let", "set"):
            node_type = Let if self.advance().text == "let" else Set
            name = self.expect_name()
            self.expect("=")
            return node_type(name.text, self.expression(), name.line)
        if self.accept("print"):
            return Print(self.comma_separated())
        if self.at("return"):
            if not self.function_depth:
                self.fail()
            self.advance()
            return Return(None if self.at(";") else self.expression())
        return ExprStatement(self.expression())

    def if_statement(self):
        line = self.expect("if").line
        condition = self.expression()
        then_body = self.block()
        else_body = None
        if self.accept("else"):
            else_body = self.if_statement() if self.at("if") else self.block()
        return If(condition, then_body, else_body, line)

    def function_rest(self):
        """Parse "(PARAMS) BLOCK"."""
        self.expect("(")
        params = []
        if not self.at(")"):
            while True:
                if self.current.kind == "name" and self.current.text in params:
                    self.fail()
                params.append(self.expect_name().text)
                if not self.accept(","):
                    break
        self.expect(")")
        self.function_depth += 1
        body = self.block()
        self.function_depth -= 1
        return FunctionExpr(params, body)

    # -- expressions, loosest binding first

    def comma_separated(self):
        items = [self.expression()]
        while self.accept(","):
            items.append(self.expression())
        return items

    def items_until(self, closer):
        items = [] if self.at(closer) else self.comma_separated()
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
            token = self.advance()
            return Unary("not", self.negation(), token.line)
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
            token = self.advance()
            return Unary("-", self.unary(), token.line)
        return self.postfix()

    def postfix(self):
        node = self.primary()
        while self.at("(", "["):
            token = self.advance()
            if token.text == "(":
                node = Call(node, self.items_until(")"), token.line)
            else:
                node = Index(node, self.expression(), token.line)
                self.expect("]")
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
        if self.at("true", "false", "nil"):
            self.advance()
            return Literal({"true": True, "false": False, "nil": None}[token.text])
        if self.accept("("):
            node = self.expression()
            self.expect(")")
            return node
        if self.accept("["):
            return ListExpr(self.items_until("]"))
        if self.accept("fn"):
            return self.function_rest()
        self.fail()


# ---------------------------------------------------------------- runtime

@dataclass(eq=False)
class Function:
    params: list
    body: list
    scope: "Scope"
    name: str = None


@dataclass(eq=False)
class Builtin:
    name: str
    arity: int
    implementation: object  # (line, args) -> value


class Scope:
    def __init__(self, parent=None):
        self.parent = parent
        self.values = {}

    def declare(self, name, value, line):
        if name in self.values:
            raise WickRuntimeError(line, f"duplicate name {name}")
        self.values[name] = value

    def owner(self, name, line):
        scope = self
        while scope is not None:
            if name in scope.values:
                return scope
            scope = scope.parent
        raise WickRuntimeError(line, f"unknown name {name}")


class ReturnSignal(Exception):
    def __init__(self, value):
        super().__init__()
        self.value = value


def to_text(value, quoted=False):
    if value is None:
        return "nil"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, int):
        return str(value)
    if isinstance(value, str):
        return f'"{value}"' if quoted else value
    if isinstance(value, list):
        return "[" + ", ".join([to_text(item, True) for item in value]) + "]"
    if isinstance(value, Builtin):
        return f"<builtin {value.name}>"
    return f"<fn {value.name}>" if value.name else "<fn>"


def equals(left, right):
    if type(left) is not type(right):
        return False
    if isinstance(left, list):
        if len(left) != len(right):
            return False
        # A plain loop: recursing through all()/map() would use the C stack.
        for first, second in zip(left, right):
            if not equals(first, second):
                return False
        return True
    return left == right  # functions compare by identity


def require(condition, line, message="type error"):
    if not condition:
        raise WickRuntimeError(line, message)


def apply_binary(op, left, right, line):
    """Apply any binary operator except the short-circuiting "and"/"or"."""
    if op == "==":
        return equals(left, right)
    if op == "!=":
        return not equals(left, right)
    kind = type(left)
    require(kind is type(right), line)
    if op == "+":
        require(kind in (int, str, list), line)
        return left + right
    if op in COMPARISONS:
        require(kind in (int, str), line)
        if op == "<":
            return left < right
        if op == "<=":
            return left <= right
        if op == ">":
            return left > right
        return left >= right
    require(kind is int, line)
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    require(right != 0, line, "division by zero")
    return left // right if op == "/" else left % right


def builtin_len(line, args):
    require(type(args[0]) in (str, list), line)
    return len(args[0])


def builtin_str(line, args):
    return to_text(args[0])


def builtin_push(line, args):
    require(type(args[0]) is list, line)
    return args[0] + [args[1]]


BUILTINS = (
    Builtin("len", 1, builtin_len),
    Builtin("str", 1, builtin_str),
    Builtin("push", 2, builtin_push),
)


class Interpreter:
    def __init__(self):
        self.call_depth = 0

    def run(self, program):
        builtins = Scope()
        builtins.values.update({b.name: b for b in BUILTINS})
        self.execute_all(program, Scope(builtins))

    def execute_all(self, statements, scope):
        for statement in statements:
            self.execute(statement, scope)

    def execute(self, node, scope):
        getattr(self, "exec_" + type(node).__name__)(node, scope)

    def evaluate(self, node, scope):
        return getattr(self, "eval_" + type(node).__name__)(node, scope)

    def condition(self, node, scope, line):
        value = self.evaluate(node, scope)
        require(type(value) is bool, line)
        return value

    # -- statements

    def exec_Let(self, node, scope):
        scope.declare(node.name, self.evaluate(node.value, scope), node.line)

    def exec_Set(self, node, scope):
        value = self.evaluate(node.value, scope)
        scope.owner(node.name, node.line).values[node.name] = value

    def exec_Print(self, node, scope):
        values = [self.evaluate(value, scope) for value in node.values]
        print(" ".join(to_text(value) for value in values))

    def exec_Return(self, node, scope):
        value = None if node.value is None else self.evaluate(node.value, scope)
        raise ReturnSignal(value)

    def exec_If(self, node, scope):
        if self.condition(node.condition, scope, node.line):
            self.execute_all(node.then_body, Scope(scope))
        elif isinstance(node.else_body, If):
            self.exec_If(node.else_body, scope)
        elif node.else_body is not None:
            self.execute_all(node.else_body, Scope(scope))

    def exec_While(self, node, scope):
        while self.condition(node.condition, scope, node.line):
            self.execute_all(node.body, Scope(scope))

    def exec_FunctionDecl(self, node, scope):
        function = Function(node.function.params, node.function.body,
                            scope, node.name)
        scope.declare(node.name, function, node.line)

    def exec_ExprStatement(self, node, scope):
        self.evaluate(node.value, scope)

    # -- expressions

    def eval_Literal(self, node, scope):
        return node.value

    def eval_Name(self, node, scope):
        return scope.owner(node.name, node.line).values[node.name]

    def eval_ListExpr(self, node, scope):
        return [self.evaluate(item, scope) for item in node.items]

    def eval_FunctionExpr(self, node, scope):
        return Function(node.params, node.body, scope)

    def eval_Unary(self, node, scope):
        value = self.evaluate(node.operand, scope)
        if node.op == "not":
            require(type(value) is bool, node.line)
            return not value
        require(type(value) is int, node.line)
        return -value

    def eval_Binary(self, node, scope):
        if node.op in ("and", "or"):
            left = self.condition(node.left, scope, node.line)
            if left == (node.op == "or"):
                return left
            return self.condition(node.right, scope, node.line)
        left = self.evaluate(node.left, scope)
        right = self.evaluate(node.right, scope)
        return apply_binary(node.op, left, right, node.line)

    def eval_Index(self, node, scope):
        target = self.evaluate(node.target, scope)
        index = self.evaluate(node.index, scope)
        require(type(target) in (str, list) and type(index) is int, node.line)
        require(0 <= index < len(target), node.line, "index out of range")
        return target[index]

    def eval_Call(self, node, scope):
        callee = self.evaluate(node.callee, scope)
        args = [self.evaluate(arg, scope) for arg in node.args]
        require(isinstance(callee, (Function, Builtin)), node.line)
        arity = (callee.arity if isinstance(callee, Builtin)
                 else len(callee.params))
        require(len(args) == arity, node.line, "wrong argument count")
        if isinstance(callee, Builtin):
            return callee.implementation(node.line, args)
        require(self.call_depth < MAX_CALL_DEPTH, node.line,
                "call depth exceeded")
        local = Scope(callee.scope)
        local.values.update(zip(callee.params, args))
        self.call_depth += 1
        try:
            self.execute_all(callee.body, local)
        except ReturnSignal as signal:
            return signal.value
        finally:
            self.call_depth -= 1
        return None


# ---------------------------------------------------------------- formatter

class Formatter:
    INDENT = "    "

    def program(self, statements):
        return "".join(self.statement(s, 0) for s in statements)

    def block(self, statements, level):
        """Render "{ ... }" whose closing brace sits at the given level."""
        body = "".join(self.statement(s, level + 1) for s in statements)
        return "{\n" + body + self.INDENT * level + "}"

    def statement(self, node, level):
        render = getattr(self, "stmt_" + type(node).__name__)
        return self.INDENT * level + render(node, level) + "\n"

    def expression(self, node, level):
        return getattr(self, "expr_" + type(node).__name__)(node, level)

    def joined(self, nodes, level):
        return ", ".join(self.expression(n, level) for n in nodes)

    def function(self, name, node, level):
        head = f"fn {name}" if name else "fn"
        params = ", ".join(node.params)
        return f"{head}({params}) {self.block(node.body, level)}"

    def stmt_Let(self, node, level):
        return f"let {node.name} = {self.expression(node.value, level)};"

    def stmt_Set(self, node, level):
        return f"set {node.name} = {self.expression(node.value, level)};"

    def stmt_Print(self, node, level):
        return f"print {self.joined(node.values, level)};"

    def stmt_Return(self, node, level):
        if node.value is None:
            return "return;"
        return f"return {self.expression(node.value, level)};"

    def stmt_If(self, node, level):
        text = (f"if {self.expression(node.condition, level)} "
                f"{self.block(node.then_body, level)}")
        if isinstance(node.else_body, If):
            text += " else " + self.stmt_If(node.else_body, level)
        elif node.else_body is not None:
            text += " else " + self.block(node.else_body, level)
        return text

    def stmt_While(self, node, level):
        return (f"while {self.expression(node.condition, level)} "
                f"{self.block(node.body, level)}")

    def stmt_FunctionDecl(self, node, level):
        return self.function(node.name, node.function, level)

    def stmt_ExprStatement(self, node, level):
        return self.expression(node.value, level) + ";"

    def expr_Literal(self, node, level):
        return to_text(node.value, quoted=True)

    def expr_Name(self, node, level):
        return node.name

    def expr_ListExpr(self, node, level):
        return f"[{self.joined(node.items, level)}]"

    def expr_FunctionExpr(self, node, level):
        return self.function(None, node, level)

    def expr_Unary(self, node, level):
        space = " " if node.op == "not" else ""
        return f"({node.op}{space}{self.expression(node.operand, level)})"

    def expr_Binary(self, node, level):
        left = self.expression(node.left, level)
        right = self.expression(node.right, level)
        return f"({left} {node.op} {right})"

    def expr_Call(self, node, level):
        callee = self.expression(node.callee, level)
        return f"{callee}({self.joined(node.args, level)})"

    def expr_Index(self, node, level):
        target = self.expression(node.target, level)
        return f"{target}[{self.expression(node.index, level)}]"


# ---------------------------------------------------------------- entry point

def main():
    mode, _, source = sys.stdin.read().partition("\n")
    mode = mode.strip()
    if mode not in ("run", "format"):
        print("bad mode")
        return
    try:
        program = Parser(tokenize(source, first_line=2)).parse_program()
        if mode == "run":
            Interpreter().run(program)
        else:
            sys.stdout.write(Formatter().program(program))
    except (WickSyntaxError, WickRuntimeError) as error:
        print(error)


if __name__ == "__main__":
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    # The tree-walking passes recurse deeply, so use a large thread stack.
    sys.setrecursionlimit(200_000)
    threading.stack_size(512 * 1024 * 1024)
    worker = threading.Thread(target=main)
    worker.start()
    worker.join()
