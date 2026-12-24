#!/usr/bin/env python3
"""TurtleScript: a tiny drawing language rendered as ASCII art.

The program is read from stdin.  A source file is split into independent
sections by lines containing only ``---``; each section is parsed and run on
its own, so an error in one does not hide the results of the others.
"""

from __future__ import annotations

import operator
import re
import sys
from dataclasses import dataclass, field

TOKEN_RE = re.compile(
    r"(?P<space>[ \t]+)|(?P<comment>#[^\n]*)|(?P<newline>\n)"
    r"|(?P<number>\d+)|(?P<name>[A-Za-z_]\w*)"
    r'|(?P<string>"[^"\n]*")'
    r"|(?P<op><=|>=|==|!=|[-+*/%<>()\[\]])"
    r"|(?P<bad>.)"
)

BINARY_OPS = {
    "==": (1, operator.eq), "!=": (1, operator.ne),
    "<": (1, operator.lt), ">": (1, operator.gt),
    "<=": (1, operator.le), ">=": (1, operator.ge),
    "+": (2, operator.add), "-": (2, operator.sub),
    "*": (3, operator.mul), "/": (3, operator.floordiv),
    "%": (3, operator.mod),
}

HEADINGS = ((0, -1), (1, 0), (0, 1), (-1, 0))  # north, east, south, west
MAX_STEPS = 5000
MAX_DEPTH = 40


class ScriptError(Exception):
    """A problem in the user's program, tagged with a source line."""

    def __init__(self, line: int, message: str):
        super().__init__(f"line {line}: {message}")


@dataclass(frozen=True)
class Token:
    kind: str
    text: str
    line: int


def tokenize(source: str, first_line: int) -> list[Token]:
    tokens = []
    line = first_line
    for match in TOKEN_RE.finditer(source):
        kind = match.lastgroup
        if kind == "newline":
            line += 1
        elif kind == "bad":
            raise ScriptError(line, f"unexpected character {match.group()!r}")
        elif kind not in ("space", "comment"):
            tokens.append(Token(kind, match.group(), line))
    tokens.append(Token("eof", "<end>", line))
    return tokens


@dataclass
class Procedure:
    name: str
    params: list[str]
    body: list


class Parser:
    """Recursive-descent parser producing nested tuples."""

    ARITY = {"forward": 1, "right": 1, "left": 1, "print": 1,
             "penup": 0, "pendown": 0}

    def __init__(self, tokens: list[Token]):
        self.tokens = tokens
        self.pos = 0
        self.procedures: dict[str, Procedure] = {}

    @property
    def current(self) -> Token:
        return self.tokens[self.pos]

    def advance(self) -> Token:
        token = self.current
        if token.kind != "eof":
            self.pos += 1
        return token

    def expect(self, text: str) -> Token:
        if self.current.text != text:
            raise ScriptError(self.current.line,
                              f"expected {text!r}, found {self.current.text!r}")
        return self.advance()

    def expect_name(self) -> str:
        if self.current.kind != "name":
            raise ScriptError(self.current.line,
                              f"expected a name, found {self.current.text!r}")
        return self.advance().text

    def parse_program(self) -> list:
        statements = []
        while self.current.kind != "eof":
            if self.current.text == "to":
                self.parse_procedure()
            else:
                statements.append(self.parse_statement())
        return statements

    def parse_procedure(self) -> None:
        start = self.advance()
        name = self.expect_name()
        params = []
        while self.current.kind == "name" and self.current.line == start.line:
            params.append(self.advance().text)
        # Register early so that the body may call itself.
        procedure = Procedure(name, params, [])
        self.procedures[name] = procedure
        while self.current.text != "end":
            if self.current.kind == "eof":
                raise ScriptError(start.line, f"'to {name}' has no 'end'")
            procedure.body.append(self.parse_statement())
        self.advance()

    def parse_block(self) -> list:
        opening = self.expect("[")
        body = []
        while self.current.text != "]":
            if self.current.kind == "eof":
                raise ScriptError(opening.line, "unclosed '['")
            body.append(self.parse_statement())
        self.advance()
        return body

    def parse_statement(self) -> tuple:
        token = self.current
        word = self.expect_name()
        line = token.line
        if word in self.ARITY:
            args = [self.parse_expression() for _ in range(self.ARITY[word])]
            return (word, line, *args)
        if word == "say":
            if self.current.kind != "string":
                raise ScriptError(line, "say needs a quoted string")
            return ("say", line, self.advance().text[1:-1])
        if word == "set":
            name = self.expect_name()
            return ("set", line, name, self.parse_expression())
        if word == "repeat":
            count = self.parse_expression()
            return ("repeat", line, count, self.parse_block())
        if word == "if":
            condition = self.parse_expression()
            then = self.parse_block()
            otherwise = []
            if self.current.text == "else":
                self.advance()
                otherwise = self.parse_block()
            return ("if", line, condition, then, otherwise)
        if word in self.procedures:
            procedure = self.procedures[word]
            args = [self.parse_expression() for _ in procedure.params]
            return ("call", line, word, args)
        raise ScriptError(line, f"unknown command {word!r}")

    def parse_expression(self, min_precedence: int = 1) -> tuple:
        left = self.parse_atom()
        while True:
            entry = BINARY_OPS.get(self.current.text)
            if entry is None or entry[0] < min_precedence:
                return left
            token = self.advance()
            right = self.parse_expression(entry[0] + 1)
            left = ("binary", token.line, token.text, left, right)

    def parse_atom(self) -> tuple:
        token = self.advance()
        if token.kind == "number":
            return ("number", token.line, int(token.text))
        if token.kind == "name":
            return ("var", token.line, token.text)
        if token.text == "-":
            return ("binary", token.line, "-", ("number", token.line, 0),
                    self.parse_atom())
        if token.text == "(":
            inner = self.parse_expression()
            self.expect(")")
            return inner
        raise ScriptError(token.line, f"expected a value, found {token.text!r}")


@dataclass
class Turtle:
    x: int = 0
    y: int = 0
    heading: int = 1
    down: bool = True
    canvas: dict[tuple[int, int], str] = field(default_factory=dict)

    def turn(self, degrees: int, line: int) -> None:
        if degrees % 90:
            raise ScriptError(line, f"can only turn in steps of 90, not {degrees}")
        self.heading = (self.heading + degrees // 90) % 4

    def move(self, distance: int) -> None:
        dx, dy = HEADINGS[self.heading]
        if distance < 0:
            dx, dy, distance = -dx, -dy, -distance
        for _ in range(distance):
            if self.down:
                self.canvas[self.x, self.y] = "#"
            self.x += dx
            self.y += dy
        if self.down:
            self.canvas[self.x, self.y] = "#"

    def render(self) -> list[str]:
        if not self.canvas:
            return ["(blank canvas)"]
        xs = [x for x, _ in self.canvas]
        ys = [y for _, y in self.canvas]
        return [
            "".join(self.canvas.get((x, y), ".")
                    for x in range(min(xs), max(xs) + 1))
            for y in range(min(ys), max(ys) + 1)
        ]


class Interpreter:
    def __init__(self, procedures: dict[str, Procedure]):
        self.procedures = procedures
        self.turtle = Turtle()
        self.globals: dict[str, int] = {}
        self.output: list[str] = []
        self.steps = 0
        self.depth = 0

    def evaluate(self, node: tuple, scope: dict[str, int]) -> int:
        kind, line = node[0], node[1]
        if kind == "number":
            return node[2]
        if kind == "var":
            name = node[2]
            for table in (scope, self.globals):
                if name in table:
                    return table[name]
            raise ScriptError(line, f"undefined variable {name!r}")
        _, _, symbol, left, right = node
        a = self.evaluate(left, scope)
        b = self.evaluate(right, scope)
        if symbol in ("/", "%") and b == 0:
            raise ScriptError(line, "division by zero")
        return int(BINARY_OPS[symbol][1](a, b))

    def run(self, statements: list, scope: dict[str, int]) -> None:
        for statement in statements:
            self.steps += 1
            if self.steps > MAX_STEPS:
                raise ScriptError(statement[1], "step limit exceeded")
            getattr(self, f"do_{statement[0]}")(scope, *statement[1:])

    def do_forward(self, scope, line, expr):
        distance = self.evaluate(expr, scope)
        if abs(distance) > 200:
            raise ScriptError(line, f"distance {distance} is too large")
        self.turtle.move(distance)

    def do_right(self, scope, line, expr):
        self.turtle.turn(self.evaluate(expr, scope), line)

    def do_left(self, scope, line, expr):
        self.turtle.turn(-self.evaluate(expr, scope), line)

    def do_penup(self, scope, line):
        self.turtle.down = False

    def do_pendown(self, scope, line):
        self.turtle.down = True

    def do_print(self, scope, line, expr):
        self.output.append(str(self.evaluate(expr, scope)))

    def do_say(self, scope, line, text):
        self.output.append(text)

    def do_set(self, scope, line, name, expr):
        value = self.evaluate(expr, scope)
        target = scope if name in scope else self.globals
        target[name] = value

    def do_repeat(self, scope, line, count, body):
        for _ in range(self.evaluate(count, scope)):
            self.run(body, scope)

    def do_if(self, scope, line, condition, then, otherwise):
        self.run(then if self.evaluate(condition, scope) else otherwise, scope)

    def do_call(self, scope, line, name, args):
        procedure = self.procedures[name]
        values = [self.evaluate(arg, scope) for arg in args]
        if self.depth >= MAX_DEPTH:
            raise ScriptError(line, f"recursion too deep in {name!r}")
        self.depth += 1
        try:
            self.run(procedure.body, dict(zip(procedure.params, values)))
        finally:
            self.depth -= 1


def split_sections(source: str):
    """Yield (first_line_number, text) for each ``---`` separated section."""
    start, lines = 1, []
    for number, line in enumerate(source.splitlines(), 1):
        if line.strip() == "---":
            yield start, "\n".join(lines)
            start, lines = number + 1, []
        else:
            lines.append(line)
    yield start, "\n".join(lines)


def run_section(first_line: int, source: str) -> list[str]:
    interpreter = None
    try:
        parser = Parser(tokenize(source, first_line))
        program = parser.parse_program()
        interpreter = Interpreter(parser.procedures)
        interpreter.run(program, {})
    except ScriptError as error:
        partial = interpreter.output if interpreter else []
        return [*partial, f"error: {error}"]
    turtle = interpreter.turtle
    summary = f"turtle at ({turtle.x}, {turtle.y}) after {interpreter.steps} steps"
    return [*interpreter.output, *turtle.render(), summary]


def main() -> None:
    for index, (first_line, source) in enumerate(split_sections(sys.stdin.read()), 1):
        print(f"== section {index} ==")
        print("\n".join(run_section(first_line, source)))


if __name__ == "__main__":
    main()
