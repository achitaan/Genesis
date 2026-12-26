"""A small spreadsheet engine driven by commands on standard input.

Layers, from the bottom up:
  * references and formulas: tokenizer, parser, reference rewriting
  * syntax tree nodes, which know how to evaluate themselves
  * Evaluator: finds cycles and computes cell values for one grid
  * Grid: an immutable grid of cell contents (so undo is just a stack)
  * Sheet and the command handlers
"""

import re
import sys
from collections import namedtuple

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_ROW = 99

REF_ERROR = "#REF!"
VALUE_ERROR = "#VALUE!"
DIV_ERROR = "#DIV/0!"
CYCLE_ERROR = "#CYCLE!"


class CommandError(Exception):
    """A command was rejected; the message is shown to the user."""


# --------------------------------------------------------------------------
# Values. A cell value is an int, a str, None (empty) or a CellError.

CellError = namedtuple("CellError", "code")


class EvaluationError(Exception):
    """Aborts the evaluation of a formula with the given error code."""

    def __init__(self, code):
        super().__init__(code)
        self.code = code


def to_number(value):
    """Convert an operand the way arithmetic does."""
    if value is None:
        return 0
    if isinstance(value, str):
        raise EvaluationError(VALUE_ERROR)
    return value


def display(value):
    if value is None:
        return ""
    if isinstance(value, CellError):
        return value.code
    return str(value)


# --------------------------------------------------------------------------
# References

class Ref(namedtuple("Ref", "col row col_fixed row_fixed")):
    """A cell reference in a formula; col is 0-25, row is 1-99."""

    __slots__ = ()
    PATTERN = re.compile(r"(\$?)([A-Z])(\$?)([1-9][0-9]?)")

    @classmethod
    def parse(cls, text):
        """Return the Ref written as text, or None."""
        match = cls.PATTERN.fullmatch(text)
        if not match:
            return None
        col_fixed, col, row_fixed, row = match.groups()
        return cls(COLUMNS.index(col), int(row), bool(col_fixed), bool(row_fixed))

    def __str__(self):
        return "%s%s%s%d" % ("$" if self.col_fixed else "", COLUMNS[self.col],
                             "$" if self.row_fixed else "", self.row)


def in_grid(col, row):
    return 0 <= col < len(COLUMNS) and 1 <= row <= MAX_ROW


def ordered(first, last):
    """True if last is neither left of nor above first."""
    return first.col <= last.col and first.row <= last.row


class Area(namedtuple("Area", "left top right bottom")):
    """A rectangular block of cells, corners included."""

    __slots__ = ()

    def cells(self):
        """Yield (col, row) row by row."""
        for row in range(self.top, self.bottom + 1):
            for col in range(self.left, self.right + 1):
                yield col, row


# --------------------------------------------------------------------------
# Reference adjustments. Each has single(ref) and span(first, last), which
# return the adjusted reference(s), or None where #REF! must take their place.

class CopyShift:
    """Moves the relative parts of references by an offset."""

    def __init__(self, cols, rows):
        self.cols = cols
        self.rows = rows

    def single(self, ref):
        col = ref.col if ref.col_fixed else ref.col + self.cols
        row = ref.row if ref.row_fixed else ref.row + self.rows
        return ref._replace(col=col, row=row) if in_grid(col, row) else None

    def span(self, first, last):
        first, last = self.single(first), self.single(last)
        if first is None or last is None or not ordered(first, last):
            return None
        return first, last


class RowInsertion:
    """Follows cells when an empty row is inserted before a row."""

    def __init__(self, row):
        self.row = row

    def single(self, ref):
        if ref.row < self.row:
            return ref
        return ref._replace(row=ref.row + 1) if ref.row < MAX_ROW else None

    def span(self, first, last):
        first = self.single(first)
        if first is None:
            return None
        return first, self.single(last) or last


class RowDeletion:
    """Follows cells when a row is removed."""

    def __init__(self, row):
        self.row = row

    def single(self, ref):
        if ref.row == self.row:
            return None
        return ref._replace(row=ref.row - 1) if ref.row > self.row else ref

    def span(self, first, last):
        if first.row == last.row == self.row:
            return None
        if first.row > self.row:
            first = first._replace(row=first.row - 1)
        if last.row >= self.row:
            last = last._replace(row=last.row - 1)
        return first, last


# --------------------------------------------------------------------------
# Syntax tree. evaluate(lookup) returns an int, str or None, or raises
# EvaluationError; lookup(col, row) does the same for another cell.

class Literal:
    def __init__(self, value):
        self.value = value

    def evaluate(self, lookup):
        return self.value


class BrokenReference:
    def evaluate(self, lookup):
        raise EvaluationError(REF_ERROR)


class CellReference:
    def __init__(self, ref):
        self.ref = ref

    def evaluate(self, lookup):
        return lookup(self.ref.col, self.ref.row)


class Negation:
    def __init__(self, operand):
        self.operand = operand

    def evaluate(self, lookup):
        return -to_number(self.operand.evaluate(lookup))


def divide(left, right):
    if right == 0:
        raise EvaluationError(DIV_ERROR)
    return left // right


ARITHMETIC = {
    "+": lambda left, right: left + right,
    "-": lambda left, right: left - right,
    "*": lambda left, right: left * right,
    "/": divide,
}


class ArithmeticChain:
    """Left-associative operations of equal precedence, kept flat so that
    long sums do not nest."""

    def __init__(self, first, rest):
        self.first = first
        self.rest = rest  # list of (operator, node)

    def evaluate(self, lookup):
        result = self.first.evaluate(lookup)
        for operator, node in self.rest:
            operand = node.evaluate(lookup)
            result = ARITHMETIC[operator](to_number(result), to_number(operand))
        return result


COMPARISONS = {
    "=": lambda left, right: left == right,
    "<>": lambda left, right: left != right,
    "<": lambda left, right: left < right,
    "<=": lambda left, right: left <= right,
    ">": lambda left, right: left > right,
    ">=": lambda left, right: left >= right,
}


class Comparison:
    def __init__(self, operator, left, right):
        self.operator = operator
        self.left = left
        self.right = right

    def evaluate(self, lookup):
        left = self.left.evaluate(lookup)
        right = self.right.evaluate(lookup)
        if not (isinstance(left, str) and isinstance(right, str)):
            left, right = to_number(left), to_number(right)
        return int(COMPARISONS[self.operator](left, right))


class Conditional:
    def __init__(self, condition, if_true, if_false):
        self.condition = condition
        self.if_true = if_true
        self.if_false = if_false

    def evaluate(self, lookup):
        condition = to_number(self.condition.evaluate(lookup))
        return (self.if_true if condition else self.if_false).evaluate(lookup)


class AreaArgument:
    """A function argument that is exactly a reference or a range."""

    def __init__(self, area):
        self.area = area

    def numbers(self, lookup):
        for col, row in self.area.cells():
            value = lookup(col, row)
            if isinstance(value, int):
                yield value


class ScalarArgument:
    """Any other function argument."""

    def __init__(self, node):
        self.node = node

    def numbers(self, lookup):
        yield to_number(self.node.evaluate(lookup))


AGGREGATES = {
    "SUM": sum,
    "MIN": lambda numbers: min(numbers, default=0),
    "MAX": lambda numbers: max(numbers, default=0),
    "COUNT": len,
}


class Aggregate:
    def __init__(self, name, arguments):
        self.name = name
        self.arguments = arguments

    def evaluate(self, lookup):
        numbers = [number for argument in self.arguments
                   for number in argument.numbers(lookup)]
        return AGGREGATES[self.name](numbers)


# --------------------------------------------------------------------------
# Formulas

class FormulaSyntaxError(Exception):
    pass


TOKEN = re.compile(
    r' *("[^"]*"|#REF!|\$?[A-Z]\$?[1-9][0-9]?|IF|SUM|MIN|MAX|COUNT|[0-9]+'
    r'|<>|<=|>=|[-+*/=<>(),:])')


def tokenize(text):
    tokens = []
    position = 0
    text = text.rstrip(" ")
    while position < len(text):
        match = TOKEN.match(text, position)
        if not match:
            raise FormulaSyntaxError
        tokens.append(match.group(1))
        position = match.end()
    return tokens


class Parser:
    """Recursive descent parser producing the syntax tree of a formula.

    The areas of all references met are collected in self.areas.
    """

    def __init__(self, tokens):
        self.tokens = tokens
        self.position = 0
        self.areas = []

    def parse(self):
        tree = self.expression()
        if self.peek() is not None:
            raise FormulaSyntaxError
        return tree

    def peek(self, ahead=0):
        index = self.position + ahead
        return self.tokens[index] if index < len(self.tokens) else None

    def take(self):
        token = self.peek()
        if token is None:
            raise FormulaSyntaxError
        self.position += 1
        return token

    def expect(self, wanted):
        if self.take() != wanted:
            raise FormulaSyntaxError

    def reference(self):
        ref = Ref.parse(self.take())
        if ref is None:
            raise FormulaSyntaxError
        return ref

    def add_area(self, first, last):
        area = Area(first.col, first.row, last.col, last.row)
        self.areas.append(area)
        return area

    def expression(self):
        left = self.sum()
        if self.peek() in COMPARISONS:
            operator = self.take()
            return Comparison(operator, left, self.sum())
        return left

    def sum(self):
        return self.chain(self.term, ("+", "-"))

    def term(self):
        return self.chain(self.unary, ("*", "/"))

    def chain(self, operand, operators):
        first = operand()
        rest = []
        while self.peek() in operators:
            operator = self.take()
            rest.append((operator, operand()))
        return ArithmeticChain(first, rest) if rest else first

    def unary(self):
        if self.peek() == "-":
            self.take()
            return Negation(self.unary())
        return self.primary()

    def primary(self):
        token = self.take()
        if token.isdigit():
            return Literal(int(token))
        if token.startswith('"'):
            return Literal(token[1:-1])
        if token == REF_ERROR:
            return BrokenReference()
        if token == "(":
            inner = self.expression()
            self.expect(")")
            return inner
        if token == "IF":
            return self.conditional()
        if token in AGGREGATES:
            return self.aggregate(token)
        ref = Ref.parse(token)
        if ref is None:
            raise FormulaSyntaxError
        self.add_area(ref, ref)
        return CellReference(ref)

    def conditional(self):
        self.expect("(")
        condition = self.expression()
        self.expect(",")
        if_true = self.expression()
        self.expect(",")
        if_false = self.expression()
        self.expect(")")
        return Conditional(condition, if_true, if_false)

    def aggregate(self, name):
        self.expect("(")
        arguments = [self.argument()]
        while self.peek() == ",":
            self.take()
            arguments.append(self.argument())
        self.expect(")")
        return Aggregate(name, arguments)

    def argument(self):
        if Ref.parse(self.peek() or ""):
            following = self.peek(1)
            if following == ":":
                first = self.reference()
                self.expect(":")
                last = self.reference()
                if not ordered(first, last):
                    raise FormulaSyntaxError
                return AreaArgument(self.add_area(first, last))
            if following in (",", ")"):
                ref = self.reference()
                return AreaArgument(self.add_area(ref, ref))
        return ScalarArgument(self.expression())


class Formula:
    """An immutable formula: its tokens and, built on demand, its tree."""

    def __init__(self, tokens):
        self.tokens = tokens
        self._parsed = None

    @classmethod
    def from_text(cls, text):
        """Parse the text after the "="; raise FormulaSyntaxError if bad."""
        formula = cls(tokenize(text))
        formula._parse()
        return formula

    def _parse(self):
        if self._parsed is None:
            parser = Parser(self.tokens)
            self._parsed = parser.parse(), parser.areas
        return self._parsed

    @property
    def tree(self):
        return self._parse()[0]

    @property
    def areas(self):
        """The areas of all references, also those in unused branches."""
        return self._parse()[1]

    def adjusted(self, adjustment):
        """Return the formula with its references passed through adjustment."""
        tokens = self.tokens
        result = []
        index = 0
        while index < len(tokens):
            ref = Ref.parse(tokens[index])
            if ref is None:
                result.append(tokens[index])
                index += 1
            elif index + 1 < len(tokens) and tokens[index + 1] == ":":
                span = adjustment.span(ref, Ref.parse(tokens[index + 2]))
                if span is None:
                    result.append(REF_ERROR)
                else:
                    result += [str(span[0]), ":", str(span[1])]
                index += 3
            else:
                moved = adjustment.single(ref)
                result.append(REF_ERROR if moved is None else str(moved))
                index += 1
        return self if result == tokens else Formula(result)

    def __str__(self):
        return "=" + "".join(self.tokens)


def adjust_content(content, adjustment):
    if isinstance(content, Formula):
        return content.adjusted(adjustment)
    return content


def parse_content(text):
    """Interpret the CONTENT operand of set."""
    if text.startswith("="):
        return Formula.from_text(text[1:])
    if re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    return text


# --------------------------------------------------------------------------
# Grid

class Grid:
    """Immutable cell contents: None, int, str or Formula.

    Rows are tuples shared between versions of the grid, so keeping every
    version for undo is cheap.
    """

    EMPTY_ROW = (None,) * len(COLUMNS)

    def __init__(self, rows=(EMPTY_ROW,) * MAX_ROW):
        self.rows = rows
        self._evaluator = None

    def content(self, col, row):
        return self.rows[row - 1][col]

    def with_cells(self, contents):
        """Return a grid with the {(col, row): content} changes applied."""
        changed_rows = {}
        for (col, row), content in contents.items():
            if row not in changed_rows:
                changed_rows[row] = list(self.rows[row - 1])
            changed_rows[row][col] = content
        rows = list(self.rows)
        for row, cells in changed_rows.items():
            rows[row - 1] = tuple(cells)
        return Grid(tuple(rows))

    def with_row_inserted(self, row):
        """The last row is dropped; the caller makes sure it is empty."""
        rows = self.rows[:row - 1] + (self.EMPTY_ROW,) + self.rows[row - 1:-1]
        return self._adjusted(rows, RowInsertion(row))

    def with_row_deleted(self, row):
        rows = self.rows[:row - 1] + self.rows[row:] + (self.EMPTY_ROW,)
        return self._adjusted(rows, RowDeletion(row))

    @staticmethod
    def _adjusted(rows, adjustment):
        return Grid(tuple(
            tuple(adjust_content(content, adjustment) for content in row)
            for row in rows))

    def value(self, col, row):
        if self._evaluator is None:
            self._evaluator = Evaluator(self)
        return self._evaluator.value(col, row)


class Evaluator:
    """Computes and remembers the values of one grid.

    Tarjan's algorithm, without recursion, visits the formulas a cell needs.
    It completes groups of mutually dependent cells after everything they
    refer to, so a group can be evaluated as soon as it is found.
    """

    def __init__(self, grid):
        self.grid = grid
        self.values = {}

    def value(self, col, row):
        content = self.grid.content(col, row)
        if not isinstance(content, Formula):
            return content
        cell = (col, row)
        if cell not in self.values:
            self._resolve(cell)
        return self.values[cell]

    def _dependencies(self, cell):
        """Yield the formula cells that a formula cell refers to."""
        rows = self.grid.rows
        for area in self.grid.content(*cell).areas:
            for col, row in area.cells():
                if isinstance(rows[row - 1][col], Formula):
                    yield col, row

    def _resolve(self, start):
        order = {start: 0}      # cell -> visiting number
        lowest = {start: 0}     # cell -> lowest number known to be reachable
        open_cells = [start]    # visited cells whose group is incomplete
        self_referring = set()
        path = [(start, self._dependencies(start))]
        while path:
            cell, dependencies = path[-1]
            for other in dependencies:
                if other == cell:
                    self_referring.add(cell)
                elif other in self.values:
                    continue
                elif other in order:
                    lowest[cell] = min(lowest[cell], order[other])
                else:
                    order[other] = lowest[other] = len(order)
                    open_cells.append(other)
                    path.append((other, self._dependencies(other)))
                    break
            else:
                path.pop()
                if path:
                    parent = path[-1][0]
                    lowest[parent] = min(lowest[parent], lowest[cell])
                if lowest[cell] == order[cell]:
                    self._complete_group(cell, open_cells, self_referring)

    def _complete_group(self, first, open_cells, self_referring):
        start = len(open_cells) - 1
        while open_cells[start] != first:
            start -= 1
        group = open_cells[start:]
        del open_cells[start:]
        if len(group) > 1 or first in self_referring:
            for cell in group:
                self.values[cell] = CellError(CYCLE_ERROR)
        else:
            self.values[first] = self._evaluate(first)

    def _evaluate(self, cell):
        try:
            result = self.grid.content(*cell).tree.evaluate(self._lookup)
        except EvaluationError as error:
            return CellError(error.code)
        return 0 if result is None else result

    def _lookup(self, col, row):
        content = self.grid.rows[row - 1][col]
        if not isinstance(content, Formula):
            return content
        value = self.values[col, row]
        if isinstance(value, CellError):
            raise EvaluationError(value.code)
        return value


# --------------------------------------------------------------------------
# Commands

def bad_arguments():
    return CommandError("bad arguments")


def parse_cell(word):
    """Parse a CELL operand into (col, row)."""
    match = re.fullmatch(r"([A-Z])([1-9][0-9]?)", word)
    if not match:
        raise bad_arguments()
    return COLUMNS.index(match.group(1)), int(match.group(2))


def parse_area(word):
    """Parse a RANGE operand into an Area."""
    first, colon, last = word.partition(":")
    left, top = parse_cell(first)
    right, bottom = parse_cell(last) if colon else (left, top)
    if right < left or bottom < top:
        raise bad_arguments()
    return Area(left, top, right, bottom)


def parse_row(word):
    if not re.fullmatch(r"[1-9][0-9]?", word):
        raise bad_arguments()
    return int(word)


class Sheet:
    """The current grid, its history and the commands working on them.

    Every command handler takes the text after the command word and returns
    the lines to print.
    """

    def __init__(self):
        self.grid = Grid()
        self.history = []
        self.commands = {
            "set": self.set,
            "clear": self.clear,
            "copy": self.copy,
            "insert": self.insert,
            "delete": self.delete,
            "undo": self.undo,
            "formula": self.formula,
            "show": self.show,
        }

    def execute(self, line):
        name, _, rest = line.partition(" ")
        handler = self.commands.get(name)
        if handler is None:
            raise CommandError("unknown command")
        return handler(rest.strip()) or []

    @staticmethod
    def _operands(text, count):
        words = text.split()
        if len(words) != count:
            raise bad_arguments()
        return words

    def _change(self, grid):
        self.history.append(self.grid)
        self.grid = grid

    def set(self, text):
        parts = text.split(None, 1)
        if len(parts) != 2:
            raise bad_arguments()
        cell = parse_cell(parts[0])
        try:
            content = parse_content(parts[1])
        except FormulaSyntaxError:
            raise CommandError("bad formula") from None
        self._change(self.grid.with_cells({cell: content}))

    def clear(self, text):
        word, = self._operands(text, 1)
        area = parse_area(word)
        self._change(self.grid.with_cells(dict.fromkeys(area.cells())))

    def copy(self, text):
        source, target = self._operands(text, 2)
        area = parse_area(source)
        col, row = parse_cell(target)
        cols, rows = col - area.left, row - area.top
        if not in_grid(area.right + cols, area.bottom + rows):
            raise CommandError("off grid")
        shift = CopyShift(cols, rows)
        self._change(self.grid.with_cells({
            (col + cols, row + rows):
                adjust_content(self.grid.content(col, row), shift)
            for col, row in area.cells()}))

    def insert(self, text):
        word, = self._operands(text, 1)
        row = parse_row(word)
        if self.grid.rows[-1] != Grid.EMPTY_ROW:
            raise CommandError("off grid")
        self._change(self.grid.with_row_inserted(row))

    def delete(self, text):
        word, = self._operands(text, 1)
        self._change(self.grid.with_row_deleted(parse_row(word)))

    def undo(self, text):
        self._operands(text, 0)
        if not self.history:
            raise CommandError("nothing to undo")
        self.grid = self.history.pop()

    def formula(self, text):
        word, = self._operands(text, 1)
        content = self.grid.content(*parse_cell(word))
        return ["%s: %s" % (word, "(empty)" if content is None else content)]

    def show(self, text):
        word, = self._operands(text, 1)
        area = parse_area(word)
        columns = [self._format_column(col, area)
                   for col in range(area.left, area.right + 1)]
        margin = ["  "] + ["%2d" % row
                           for row in range(area.top, area.bottom + 1)]
        return [" | ".join(cells).rstrip(" ")
                for cells in zip(margin, *columns)]

    def _format_column(self, col, area):
        """Return the padded header and values of one column of a table."""
        values = [self.grid.value(col, row)
                  for row in range(area.top, area.bottom + 1)]
        texts = [display(value) for value in values]
        width = max(1, max(map(len, texts)))
        return [COLUMNS[col].ljust(width)] + [
            text.rjust(width) if isinstance(value, int) else text.ljust(width)
            for value, text in zip(values, texts)]


def run(text):
    """Execute all commands in text and return the output lines."""
    sheet = Sheet()
    output = []
    for number, line in enumerate(text.split("\n"), 1):
        line = line.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            output += sheet.execute(line)
        except CommandError as error:
            output.append("line %d: %s" % (number, error))
    return output


def main():
    sys.setrecursionlimit(20000)
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.stdout.writelines(line + "\n" for line in run(sys.stdin.read()))


if __name__ == "__main__":
    main()
