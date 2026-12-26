"""Turns the tokens of an expression into postfix code."""

from errors import SyntaxFault
from lexer import Cursor
from model import Op

# The two-sided operators, from the loosest binding to the tightest.
LEVELS = [["|"], ["^"], ["&"], ["==", "!=", "<", "<=", ">", ">="], ["+", "-"]]
COMPARISON_LEVEL = 3
MAX_NESTING = 200


class ExpressionParser:
    def __init__(self, cursor: Cursor):
        self.cursor = cursor
        self.code: list[Op] = []
        self.nesting = 0

    def parse(self) -> list[Op]:
        self.code = []
        self.conditional()
        return self.code

    def conditional(self) -> None:
        self.nesting += 1
        if self.nesting > MAX_NESTING:
            raise SyntaxFault()
        self.binary(0)
        if self.cursor.accept("?"):
            self.conditional()
            self.cursor.expect(":")
            self.conditional()
            self.code.append(Op("?"))
        self.nesting -= 1

    def binary(self, level: int) -> None:
        if level == len(LEVELS):
            self.unary()
            return
        self.binary(level + 1)
        while self.cursor.peek() in LEVELS[level]:
            symbol = self.cursor.peek()
            self.cursor.expect(symbol)
            self.binary(level + 1)
            self.code.append(Op(symbol))
            if level == COMPARISON_LEVEL:
                # A second comparison is left over and makes the line faulty.
                break

    def unary(self) -> None:
        inversions = 0
        while self.cursor.accept("~"):
            inversions += 1
        self.primary()
        for _ in range(inversions):
            self.code.append(Op("~"))

    def primary(self) -> None:
        if self.cursor.accept("("):
            self.conditional()
            self.cursor.expect(")")
        elif self.cursor.accept("{"):
            count = 1
            self.conditional()
            while self.cursor.accept(","):
                self.conditional()
                count += 1
            self.cursor.expect("}")
            join = Op("cat")
            join.count = count
            self.code.append(join)
        elif self.cursor.peek_kind() == "number":
            self.constant()
        else:
            self.signal()

    def constant(self) -> None:
        constant = Op("const")
        constant.value = self.cursor.number()
        constant.width = 1
        if self.cursor.accept("'"):
            constant.width = self.cursor.number()
        if constant.width < 1 or constant.width > 64 or constant.value >= (1 << constant.width):
            raise SyntaxFault()
        self.code.append(constant)

    def signal(self) -> None:
        signal = Op("signal")
        signal.name = self.cursor.name()
        if self.cursor.accept("."):
            signal.label = signal.name
            signal.name = self.cursor.name()
        if self.cursor.accept("["):
            signal.high = self.cursor.number()
            signal.low = signal.high
            if self.cursor.accept(":"):
                signal.low = self.cursor.number()
            self.cursor.expect("]")
        self.code.append(signal)
