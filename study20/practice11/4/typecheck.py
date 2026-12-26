"""Tokenizer, parser and static type checker for the toy language "Mini".

    fn add(a: int, b: int) -> int { return a + b; }
    let x: int = add(1, 2);
    while x > 0 { x = x - 1; }

Types are int, bool, str and unit. All diagnostics are collected and sorted.
"""
from __future__ import annotations

import re
import sys
from collections import ChainMap, Counter
from dataclasses import dataclass, field
from enum import Enum, auto
from typing import NamedTuple


class Type(Enum):
    INT = "int"
    BOOL = "bool"
    STR = "str"
    UNIT = "unit"
    ERROR = "<error>"

    def __str__(self) -> str:
        return self.value


class Kind(Enum):
    NUMBER = auto()
    STRING = auto()
    NAME = auto()
    KEYWORD = auto()
    SYMBOL = auto()
    END = auto()


class Token(NamedTuple):
    kind: Kind
    text: str
    line: int


KEYWORDS = frozenset("fn let if else while return true false".split())

LEXEMES = re.compile(r"""
    (?P<skip>    [ \t\r]+ | //[^\n]* )
  | (?P<newline> \n )
  | (?P<NUMBER>  \d+ )
  | (?P<STRING>  "[^"\n]*" )
  | (?P<NAME>    [A-Za-z_]\w* )
  | (?P<SYMBOL>  -> | == | != | <= | >= | && | \|\| | [-+*/%<>=!(){},:;] )
  | (?P<bad>     . )
""", re.VERBOSE)


@dataclass
class Diagnostics:
    items: list[tuple[int, str]] = field(default_factory=list)

    def add(self, line: int, message: str) -> None:
        self.items.append((line, message))


def tokenize(source: str, diagnostics: Diagnostics) -> list[Token]:
    tokens, line = [], 1
    for match in LEXEMES.finditer(source):
        group, text = match.lastgroup, match.group()
        if group == "newline":
            line += 1
        elif group == "bad":
            diagnostics.add(line, f"unexpected character {text!r}")
        elif group != "skip":
            kind = Kind.KEYWORD if text in KEYWORDS else Kind[group]
            tokens.append(Token(kind, text, line))
    tokens.append(Token(Kind.END, "<eof>", line))
    return tokens


# --- syntax tree: nodes are plain tuples tagged by their first element -------

class ParseError(Exception):
    def __init__(self, token: Token, message: str) -> None:
        super().__init__(message)
        self.line = token.line


PRECEDENCE = [("||",), ("&&",), ("==", "!="), ("<", "<=", ">", ">="),
              ("+", "-"), ("*", "/", "%")]


class Parser:
    def __init__(self, tokens: list[Token], diagnostics: Diagnostics) -> None:
        self.tokens = tokens
        self.index = 0
        self.diagnostics = diagnostics

    @property
    def current(self) -> Token:
        return self.tokens[self.index]

    def advance(self) -> Token:
        token = self.current
        if token.kind is not Kind.END:
            self.index += 1
        return token

    def accept(self, text: str) -> bool:
        if self.current.text == text and self.current.kind is not Kind.STRING:
            self.advance()
            return True
        return False

    def expect(self, text: str) -> Token:
        token = self.current
        if not self.accept(text):
            raise ParseError(token, f"expected {text!r} before {token.text!r}")
        return token

    def name(self) -> Token:
        if self.current.kind is not Kind.NAME:
            raise ParseError(self.current, f"expected a name, got {self.current.text!r}")
        return self.advance()

    def type_name(self) -> Type:
        token = self.advance()
        if token.text in ("int", "bool", "str", "unit"):
            return Type(token.text)
        raise ParseError(token, f"unknown type {token.text!r}")

    def program(self) -> list[tuple]:
        statements = []
        while self.current.kind is not Kind.END:
            try:
                statements.append(self.statement())
            except ParseError as error:
                self.diagnostics.add(error.line, str(error))
                self.recover()
        return statements

    def recover(self) -> None:
        """Skip past the next ';' or '}' so one mistake yields one message."""
        while self.current.kind is not Kind.END:
            if self.advance().text in (";", "}"):
                return

    def block(self) -> list[tuple]:
        self.expect("{")
        body = []
        while not self.accept("}"):
            if self.current.kind is Kind.END:
                raise ParseError(self.current, "unclosed block")
            body.append(self.statement())
        return body

    def statement(self) -> tuple:
        token = self.current
        line = token.line
        match token.text:
            case "fn":
                self.advance()
                return self.function(line)
            case "let":
                self.advance()
                name = self.name().text
                declared = self.type_name() if self.accept(":") else None
                self.expect("=")
                value = self.expression()
                self.expect(";")
                return ("let", line, name, declared, value)
            case "if":
                self.advance()
                condition, then = self.expression(), self.block()
                otherwise = []
                if self.accept("else"):
                    otherwise = ([self.statement()] if self.current.text == "if"
                                 else self.block())
                return ("if", line, condition, then, otherwise)
            case "while":
                self.advance()
                return ("while", line, self.expression(), self.block())
            case "return":
                self.advance()
                value = None if self.current.text == ";" else self.expression()
                self.expect(";")
                return ("return", line, value)
        if token.kind is Kind.NAME and self.tokens[self.index + 1].text == "=":
            self.advance()
            self.advance()
            value = self.expression()
            self.expect(";")
            return ("assign", line, token.text, value)
        value = self.expression()
        self.expect(";")
        return ("expr", line, value)

    def function(self, line: int) -> tuple:
        name = self.name().text
        self.expect("(")
        params = []
        while not self.accept(")"):
            if params:
                self.expect(",")
            param = self.name().text
            self.expect(":")
            params.append((param, self.type_name()))
        result = self.type_name() if self.accept("->") else Type.UNIT
        return ("fn", line, name, params, result, self.block())

    def expression(self, level: int = 0) -> tuple:
        if level == len(PRECEDENCE):
            return self.unary()
        left = self.expression(level + 1)
        while self.current.text in PRECEDENCE[level] and self.current.kind is Kind.SYMBOL:
            operator = self.advance()
            right = self.expression(level + 1)
            left = ("binary", operator.line, operator.text, left, right)
        return left

    def unary(self) -> tuple:
        token = self.advance()
        match token:
            case Token(Kind.SYMBOL, "-" | "!"):
                return ("unary", token.line, token.text, self.unary())
            case Token(Kind.NUMBER):
                return ("literal", token.line, Type.INT)
            case Token(Kind.STRING):
                return ("literal", token.line, Type.STR)
            case Token(Kind.KEYWORD, "true" | "false"):
                return ("literal", token.line, Type.BOOL)
            case Token(Kind.SYMBOL, "("):
                inner = self.expression()
                self.expect(")")
                return inner
            case Token(Kind.NAME, name):
                if not self.accept("("):
                    return ("var", token.line, name)
                arguments = []
                while not self.accept(")"):
                    if arguments:
                        self.expect(",")
                    arguments.append(self.expression())
                return ("call", token.line, name, arguments)
        raise ParseError(token, f"unexpected {token.text!r} in expression")


class Signature(NamedTuple):
    params: tuple[Type, ...]
    result: Type


class Checker:
    def __init__(self, diagnostics: Diagnostics) -> None:
        self.diagnostics = diagnostics
        self.functions: dict[str, Signature] = {
            "print": Signature((Type.STR,), Type.UNIT),
            "str": Signature((Type.INT,), Type.STR),
            "len": Signature((Type.STR,), Type.INT),
        }
        self.scope: ChainMap[str, Type] = ChainMap()
        self.unused: Counter[tuple[int, str]] = Counter()
        self.declared_at: ChainMap[str, int] = ChainMap()
        self.returns: Type | None = None

    def report(self, line: int, message: str) -> None:
        self.diagnostics.add(line, message)

    def expect(self, line: int, actual: Type, wanted: Type, context: str) -> None:
        if Type.ERROR not in (actual, wanted) and actual is not wanted:
            self.report(line, f"{context}: expected {wanted}, got {actual}")

    def check(self, statements: list[tuple]) -> None:
        # Hoist signatures so functions may call each other in any order.
        for node in statements:
            if node[0] == "fn":
                _, line, name, params, result, _ = node
                if name in self.functions:
                    self.report(line, f"function {name!r} already defined")
                else:
                    self.functions[name] = Signature(tuple(t for _, t in params), result)
        for node in statements:
            self.statement(node)

    def declare(self, line: int, name: str, type_: Type) -> None:
        if name in self.scope.maps[0]:
            self.report(line, f"{name!r} is already declared in this scope")
        self.scope[name] = type_
        self.declared_at[name] = line
        self.unused[line, name] += 1

    def lookup(self, line: int, name: str) -> Type:
        if name not in self.scope:
            self.report(line, f"undefined variable {name!r}")
            return Type.ERROR
        return self.scope[name]

    def nested(self, body: list[tuple]) -> bool:
        """Check a block in a child scope; report whether it always returns."""
        self.scope = self.scope.new_child()
        self.declared_at = self.declared_at.new_child()
        returned = False
        for node in body:
            if returned:
                self.report(node[1], "unreachable statement")
                break
            returned = self.statement(node)
        self.scope = self.scope.parents
        self.declared_at = self.declared_at.parents
        return returned

    def statement(self, node: tuple) -> bool:
        match node:
            case ("let", line, name, declared, value):
                actual = self.infer(value)
                if declared:
                    self.expect(line, actual, declared, f"initialiser of {name!r}")
                elif actual is Type.UNIT:
                    self.report(line, f"cannot bind unit value to {name!r}")
                self.declare(line, name, declared or actual)
            case ("assign", line, name, value):
                wanted = Type.ERROR
                if name not in self.scope:
                    self.report(line, f"assignment to undeclared {name!r}")
                else:
                    wanted = self.scope[name]
                self.expect(line, self.infer(value), wanted, f"assignment to {name!r}")
            case ("if", line, condition, then, otherwise):
                self.expect(line, self.infer(condition), Type.BOOL, "if condition")
                first, second = self.nested(then), self.nested(otherwise)
                return first and second
            case ("while", line, condition, body):
                self.expect(line, self.infer(condition), Type.BOOL, "while condition")
                self.nested(body)
            case ("return", line, value):
                actual = self.infer(value) if value else Type.UNIT
                if self.returns is None:
                    self.report(line, "return outside function")
                else:
                    self.expect(line, actual, self.returns, "return value")
                return True
            case ("fn", line, name, params, result, body):
                if self.returns is not None:
                    self.report(line, "nested functions are not allowed")
                    return False
                outer = self.scope
                self.scope = outer.new_child()
                self.declared_at = self.declared_at.new_child()
                for param, type_ in params:
                    self.declare(line, param, type_)
                self.returns = result
                if not self.nested(body) and result is not Type.UNIT:
                    self.report(line, f"function {name!r} may finish without returning")
                self.returns = None
                self.scope = outer
                self.declared_at = self.declared_at.parents
            case ("expr", _, value):
                self.infer(value)
        return False

    def infer(self, node: tuple) -> Type:
        match node:
            case ("literal", _, type_):
                return type_
            case ("var", line, name):
                if name in self.declared_at:
                    self.unused.pop((self.declared_at[name], name), None)
                return self.lookup(line, name)
            case ("unary", line, operator, operand):
                wanted = Type.INT if operator == "-" else Type.BOOL
                self.expect(line, self.infer(operand), wanted, f"operand of {operator}")
                return wanted
            case ("binary", line, operator, left, right):
                return self.binary(line, operator, self.infer(left), self.infer(right))
            case ("call", line, name, arguments):
                actual = [self.infer(argument) for argument in arguments]
                if (signature := self.functions.get(name)) is None:
                    self.report(line, f"unknown function {name!r}")
                    return Type.ERROR
                if len(actual) != len(signature.params):
                    self.report(line, f"{name} takes {len(signature.params)} "
                                      f"argument(s), got {len(actual)}")
                for position, (got, want) in enumerate(zip(actual, signature.params), 1):
                    self.expect(line, got, want, f"argument {position} of {name}")
                return signature.result
        raise AssertionError(f"unhandled node {node[0]}")

    def binary(self, line: int, operator: str, left: Type, right: Type) -> Type:
        context = f"operands of {operator}"
        if operator in ("==", "!="):
            self.expect(line, right, left, context)
            return Type.BOOL
        if operator == "+" and left is Type.STR:
            self.expect(line, right, Type.STR, context)
            return Type.STR
        wanted = Type.BOOL if operator in ("&&", "||") else Type.INT
        self.expect(line, left, wanted, context)
        self.expect(line, right, wanted, context)
        comparison = operator in ("<", "<=", ">", ">=")
        return Type.BOOL if comparison else wanted


def main() -> None:
    diagnostics = Diagnostics()
    tokens = tokenize(sys.stdin.read(), diagnostics)
    checker = Checker(diagnostics)
    try:
        tree = Parser(tokens, diagnostics).program()
        checker.check(tree)
    except RecursionError:
        diagnostics.add(0, "program is nested too deeply")
        tree = []

    tally = Counter(token.kind.name.lower() for token in tokens[:-1])
    print("tokens:", ", ".join(f"{k}={v}" for k, v in sorted(tally.items())) or "none")
    print(f"top-level statements: {len(tree)}")
    for name, signature in sorted(checker.functions.items()):
        params = ", ".join(map(str, signature.params))
        print(f"  {name}({params}) -> {signature.result}")
    for line, name in sorted(checker.unused):
        print(f"line {line}: warning: {name!r} is never read")
    for line, message in sorted(diagnostics.items, key=lambda item: item[0]):
        print(f"line {line}: error: {message}")
    print("result:", f"{len(diagnostics.items)} error(s)" if diagnostics.items else "ok")


if __name__ == "__main__":
    main()
