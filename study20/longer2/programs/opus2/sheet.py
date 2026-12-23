"""A small spreadsheet engine driven by commands on standard input.

Layers, from bottom to top:
  * references and formulas  - tokens, parser, reference adjustment
  * expression nodes         - evaluation of a parsed formula
  * Evaluator                - values of cells, including cycle detection
  * Sheet                    - cell contents, editing and undo
  * Interpreter              - command parsing and output
"""

import re
import sys
from dataclasses import dataclass, replace
from functools import cached_property

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_COL = len(COLUMNS)
MAX_ROW = 99

REF_ERROR = "#REF!"
VALUE_ERROR = "#VALUE!"
ZERO_DIVISION_ERROR = "#DIV/0!"
CYCLE_ERROR = "#CYCLE!"


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message."""


# --------------------------------------------------------------------------
# References and formulas
#
# A cell position is a (row, column) tuple, both counted from 1.
# --------------------------------------------------------------------------

def on_grid(row, col):
    return 1 <= row <= MAX_ROW and 1 <= col <= MAX_COL


def block_positions(first, last):
    """All positions of a block, row by row."""
    for row in range(first[0], last[0] + 1):
        for col in range(first[1], last[1] + 1):
            yield row, col


@dataclass(frozen=True)
class Ref:
    """A reference to one cell, such as A1 or $B$7."""
    row: int
    col: int
    row_fixed: bool = False
    col_fixed: bool = False

    @property
    def position(self):
        return self.row, self.col

    def positions(self):
        yield self.position

    def __str__(self):
        return "{}{}{}{}".format("$" if self.col_fixed else "",
                                 COLUMNS[self.col - 1],
                                 "$" if self.row_fixed else "", self.row)

    def shifted(self, rows, cols):
        """The reference after copying by an offset, or None if off grid."""
        row = self.row if self.row_fixed else self.row + rows
        col = self.col if self.col_fixed else self.col + cols
        return replace(self, row=row, col=col) if on_grid(row, col) else None

    def after_insert(self, new_row):
        if self.row < new_row:
            return self
        return replace(self, row=self.row + 1) if self.row < MAX_ROW else None

    def after_delete(self, old_row):
        if self.row == old_row:
            return None
        return replace(self, row=self.row - 1) if self.row > old_row else self


@dataclass(frozen=True)
class RangeRef:
    """A reference to a block of cells, such as A1:B$3."""
    first: Ref
    last: Ref

    def positions(self):
        return block_positions(self.first.position, self.last.position)

    def __str__(self):
        return f"{self.first}:{self.last}"

    @property
    def is_ordered(self):
        return self.first.row <= self.last.row and self.first.col <= self.last.col

    def shifted(self, rows, cols):
        first = self.first.shifted(rows, cols)
        last = self.last.shifted(rows, cols)
        if first is None or last is None:
            return None
        result = RangeRef(first, last)
        return result if result.is_ordered else None

    def after_insert(self, new_row):
        first = self.first.after_insert(new_row)
        if first is None:
            return None
        last = self.last.after_insert(new_row) or self.last  # stays on row 99
        return RangeRef(first, last)

    def after_delete(self, old_row):
        first, last = self.first, self.last
        if first.row == last.row == old_row:
            return None
        if first.row > old_row:
            first = replace(first, row=first.row - 1)
        if last.row >= old_row:
            last = replace(last, row=last.row - 1)
        return RangeRef(first, last)


class Formula:
    """A valid formula, kept as its tokens.

    References and ranges are Ref and RangeRef objects, all other tokens are
    strings. Adjusting references yields a new Formula.
    """

    def __init__(self, tokens):
        self.tokens = tokens

    @classmethod
    def from_text(cls, text):
        """Parse the text after the "="; raises CommandError if invalid."""
        formula = cls(tokenize(text))
        formula.expression  # parse now, to report syntax errors
        return formula

    @cached_property
    def expression(self):
        return Parser(self.tokens).parse()

    def __str__(self):
        return "=" + "".join(map(str, self.tokens))

    def precedents(self):
        """Positions of all cells referred to, possibly repeated."""
        for token in self.tokens:
            if not isinstance(token, str):
                yield from token.positions()

    def _adjusted(self, adjust):
        tokens = [token if isinstance(token, str) else adjust(token) or REF_ERROR
                  for token in self.tokens]
        return self if tokens == self.tokens else Formula(tokens)

    def shifted(self, rows, cols):
        return self._adjusted(lambda ref: ref.shifted(rows, cols))

    def after_insert(self, new_row):
        return self._adjusted(lambda ref: ref.after_insert(new_row))

    def after_delete(self, old_row):
        return self._adjusted(lambda ref: ref.after_delete(old_row))


TOKEN = re.compile(r"""
    (?P<space>\ +)
  | (?P<ref>(?P<col_fixed>\$?)(?P<col>[A-Z])(?P<row_fixed>\$?)(?P<row>[1-9][0-9]?))
  | (?P<other>[0-9]+ | "[^"]*" | \#REF! | IF | SUM | MIN | MAX | COUNT
            | <> | <= | >= | [=<>+\-*/(),:])
""", re.VERBOSE)


def tokenize(text):
    tokens = []
    pos = 0
    while pos < len(text):
        match = TOKEN.match(text, pos)
        if not match:
            raise CommandError("bad formula")
        pos = match.end()
        if match["ref"]:
            tokens.append(Ref(int(match["row"]), COLUMNS.index(match["col"]) + 1,
                              bool(match["row_fixed"]), bool(match["col_fixed"])))
        elif match["other"]:
            tokens.append(match["other"])
    return join_ranges(tokens)


def join_ranges(tokens):
    """Replace each REF ":" REF by a single RangeRef token."""
    result = []
    for token in tokens:
        if (isinstance(token, Ref) and len(result) >= 2 and result[-1] == ":"
                and isinstance(result[-2], Ref)):
            token = RangeRef(result[-2], token)
            if not token.is_ordered:
                raise CommandError("bad formula")
            del result[-2:]
        result.append(token)
    return result


class Parser:
    """Recursive descent parser from formula tokens to expression nodes."""

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0

    def parse(self):
        expression = self._expr()
        if self._peek() is not None:
            raise CommandError("bad formula")
        return expression

    def _peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _next(self):
        token = self._peek()
        self.pos += 1
        return token

    def _expect(self, wanted):
        if self._next() != wanted:
            raise CommandError("bad formula")

    def _expr(self):
        left = self._sum()
        if self._peek() in COMPARISONS:
            operator = self._next()
            return Comparison(operator, left, self._sum())
        return left

    def _sum(self):
        return self._operator_chain(("+", "-"), self._term)

    def _term(self):
        return self._operator_chain(("*", "/"), self._unary)

    def _operator_chain(self, operators, parse_operand):
        first = parse_operand()
        rest = []
        while self._peek() in operators:
            operator = self._next()
            rest.append((operator, parse_operand()))
        return Arithmetic(first, rest) if rest else first

    def _unary(self):
        signs = 0
        while self._peek() == "-":
            self._next()
            signs += 1
        operand = self._primary()
        return Negation(signs, operand) if signs else operand

    def _primary(self):
        token = self._next()
        if isinstance(token, Ref):
            return CellNode(token)
        if not isinstance(token, str):  # end of input, or a misplaced range
            raise CommandError("bad formula")
        if token == REF_ERROR:
            return ErrorNode(token)
        if token[0] == '"':
            return Literal(token[1:-1])
        if token[0].isdigit():
            return Literal(int(token))
        if token == "(":
            return self._closing(Group(self._expr()))
        if token == "IF":
            return self._conditional()
        if token in AGGREGATES:
            return self._aggregate(token)
        raise CommandError("bad formula")

    def _closing(self, node):
        self._expect(")")
        return node

    def _conditional(self):
        self._expect("(")
        condition = self._expr()
        self._expect(",")
        if_true = self._expr()
        self._expect(",")
        return self._closing(Conditional(condition, if_true, self._expr()))

    def _aggregate(self, name):
        self._expect("(")
        arguments = [self._argument()]
        while self._peek() == ",":
            self._next()
            arguments.append(self._argument())
        return self._closing(Aggregate(name, arguments))

    def _argument(self):
        if isinstance(self._peek(), RangeRef):
            return RangeNode(self._next())
        return self._expr()


# --------------------------------------------------------------------------
# Expression nodes
#
# evaluate(lookup) returns an int, a str or None (empty), and raises
# EvaluationError for an error value. lookup(position) does the same.
# --------------------------------------------------------------------------

class EvaluationError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code


def to_number(value):
    if value is None:
        return 0
    if isinstance(value, str):
        raise EvaluationError(VALUE_ERROR)
    return value


def divide(left, right):
    if right == 0:
        raise EvaluationError(ZERO_DIVISION_ERROR)
    return left // right


ARITHMETIC = {
    "+": lambda left, right: left + right,
    "-": lambda left, right: left - right,
    "*": lambda left, right: left * right,
    "/": divide,
}

COMPARISONS = {
    "=": lambda left, right: left == right,
    "<>": lambda left, right: left != right,
    "<": lambda left, right: left < right,
    "<=": lambda left, right: left <= right,
    ">": lambda left, right: left > right,
    ">=": lambda left, right: left >= right,
}

AGGREGATES = {
    "SUM": sum,
    "MIN": lambda numbers: min(numbers, default=0),
    "MAX": lambda numbers: max(numbers, default=0),
    "COUNT": len,
}


@dataclass
class Literal:
    value: object

    def evaluate(self, lookup):
        return self.value


@dataclass
class ErrorNode:
    code: str

    def evaluate(self, lookup):
        raise EvaluationError(self.code)


@dataclass
class CellNode:
    ref: Ref

    def evaluate(self, lookup):
        return lookup(self.ref.position)


@dataclass
class RangeNode:
    """A range; only ever an argument of an Aggregate."""
    ref: RangeRef


@dataclass
class Group:
    """A parenthesized expression; keeps (A1) distinct from a plain A1."""
    inner: object

    def evaluate(self, lookup):
        return self.inner.evaluate(lookup)


@dataclass
class Negation:
    signs: int
    operand: object

    def evaluate(self, lookup):
        number = to_number(self.operand.evaluate(lookup))
        return -number if self.signs % 2 else number


@dataclass
class Arithmetic:
    """Left-associative operators of one precedence level.

    Kept flat so that long sums do not need deep recursion.
    """
    first: object
    rest: list

    def evaluate(self, lookup):
        result = self.first.evaluate(lookup)
        for operator, operand in self.rest:
            right = operand.evaluate(lookup)
            result = ARITHMETIC[operator](to_number(result), to_number(right))
        return result


@dataclass
class Comparison:
    operator: str
    left: object
    right: object

    def evaluate(self, lookup):
        left = self.left.evaluate(lookup)
        right = self.right.evaluate(lookup)
        if not (isinstance(left, str) and isinstance(right, str)):
            left, right = to_number(left), to_number(right)
        return int(COMPARISONS[self.operator](left, right))


@dataclass
class Conditional:
    condition: object
    if_true: object
    if_false: object

    def evaluate(self, lookup):
        chosen = to_number(self.condition.evaluate(lookup))
        return (self.if_true if chosen else self.if_false).evaluate(lookup)


@dataclass
class Aggregate:
    name: str
    arguments: list

    def evaluate(self, lookup):
        numbers = []
        for argument in self.arguments:
            if isinstance(argument, (CellNode, RangeNode)):
                values = map(lookup, argument.ref.positions())
                numbers.extend(v for v in values if isinstance(v, int))
            else:
                numbers.append(to_number(argument.evaluate(lookup)))
        return AGGREGATES[self.name](numbers)


# --------------------------------------------------------------------------
# Evaluator
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class ErrorValue:
    code: str

    def __str__(self):
        return self.code


class Evaluator:
    """Computes cell values on demand for one unchanging state of the cells."""

    def __init__(self, cells):
        self.cells = cells
        self.formula_values = {}

    def value(self, position):
        """The value: int, str, ErrorValue or None for empty."""
        content = self.cells.get(position)
        if not isinstance(content, Formula):
            return content
        if position not in self.formula_values:
            self._resolve(position)
        return self.formula_values[position]

    def _resolve(self, root):
        """Evaluate root and everything it needs.

        This is Tarjan's algorithm for strongly connected components with an
        explicit stack. Components are completed after all they depend on, so
        a cell outside any cycle can be evaluated right then.
        """
        order = {root: 0}   # position -> visiting number
        lowest = {root: 0}  # position -> lowest number known to be reachable
        component_stack = [root]
        self_referring = set()
        path = [(root, self._formula_precedents(root))]
        while path:
            position, precedents = path[-1]
            for precedent in precedents:
                if precedent in self.formula_values:
                    continue
                if precedent not in order:
                    order[precedent] = lowest[precedent] = len(order)
                    component_stack.append(precedent)
                    path.append((precedent, self._formula_precedents(precedent)))
                    break
                if precedent == position:
                    self_referring.add(position)
                lowest[position] = min(lowest[position], order[precedent])
            else:
                path.pop()
                if path:
                    parent = path[-1][0]
                    lowest[parent] = min(lowest[parent], lowest[position])
                if lowest[position] == order[position]:
                    start = component_stack.index(position)
                    component = component_stack[start:]
                    del component_stack[start:]
                    if len(component) > 1 or position in self_referring:
                        for member in component:
                            self.formula_values[member] = ErrorValue(CYCLE_ERROR)
                    else:
                        self.formula_values[position] = self._evaluate(position)

    def _formula_precedents(self, position):
        return (precedent for precedent in self.cells[position].precedents()
                if isinstance(self.cells.get(precedent), Formula))

    def _evaluate(self, position):
        try:
            value = self.cells[position].expression.evaluate(self._lookup)
        except EvaluationError as error:
            return ErrorValue(error.code)
        return 0 if value is None else value

    def _lookup(self, position):
        value = self.cells.get(position)
        if isinstance(value, Formula):
            value = self.formula_values[position]
            if isinstance(value, ErrorValue):
                raise EvaluationError(value.code)
        return value


# --------------------------------------------------------------------------
# Sheet
# --------------------------------------------------------------------------

class Sheet:
    """Cell contents (int, str or Formula; empty cells are absent) and undo."""

    def __init__(self):
        self.cells = {}
        self._undo_log = []  # per edit: {position: previous content or None}
        self._evaluator = Evaluator(self.cells)

    def content(self, position):
        return self.cells.get(position)

    def value(self, position):
        return self._evaluator.value(position)

    def set(self, position, content):
        self._edit({position: content})

    def clear(self, first, last):
        self._edit(dict.fromkeys(block_positions(first, last)))

    def copy(self, first, last, target):
        rows, cols = target[0] - first[0], target[1] - first[1]
        if not on_grid(last[0] + rows, last[1] + cols):
            raise CommandError("off grid")
        changes = {}
        for row, col in block_positions(first, last):
            content = self.cells.get((row, col))
            if isinstance(content, Formula):
                content = content.shifted(rows, cols)
            changes[row + rows, col + cols] = content
        self._edit(changes)

    def insert_row(self, new_row):
        if any(row == MAX_ROW for row, _ in self.cells):
            raise CommandError("off grid")
        self._replace_all({
            (row + (row >= new_row), col): content
            for (row, col), content in self.cells.items()
        }, lambda formula: formula.after_insert(new_row))

    def delete_row(self, old_row):
        self._replace_all({
            (row - (row > old_row), col): content
            for (row, col), content in self.cells.items() if row != old_row
        }, lambda formula: formula.after_delete(old_row))

    def undo(self):
        if not self._undo_log:
            raise CommandError("nothing to undo")
        self._apply(self._undo_log.pop())

    def _replace_all(self, cells, adjust):
        """Make cells the whole grid, with adjust applied to all formulas."""
        changes = dict.fromkeys(self.cells)
        for position, content in cells.items():
            changes[position] = (adjust(content) if isinstance(content, Formula)
                                 else content)
        self._edit(changes)

    def _edit(self, changes):
        self._undo_log.append({position: self.cells.get(position)
                               for position in changes})
        self._apply(changes)

    def _apply(self, changes):
        for position, content in changes.items():
            if content is None:
                self.cells.pop(position, None)
            else:
                self.cells[position] = content
        self._evaluator = Evaluator(self.cells)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

CELL = re.compile(r"([A-Z])([1-9][0-9]?)")
ROW = re.compile(r"[1-9][0-9]?")
INTEGER = re.compile(r"-?[0-9]+")


def parse_cell(word):
    match = CELL.fullmatch(word)
    if not match:
        raise CommandError("bad arguments")
    return int(match[2]), COLUMNS.index(match[1]) + 1


def parse_range(word):
    first_word, colon, last_word = word.partition(":")
    first = parse_cell(first_word)
    last = parse_cell(last_word) if colon else first
    if last[0] < first[0] or last[1] < first[1]:
        raise CommandError("bad arguments")
    return first, last


def parse_row(word):
    if not ROW.fullmatch(word):
        raise CommandError("bad arguments")
    return int(word)


def parse_content(text):
    if text.startswith("="):
        return Formula.from_text(text[1:])
    if INTEGER.fullmatch(text):
        return int(text)
    return text


def format_table(sheet, first, last):
    """The lines of the table that "show" prints."""
    row_numbers = range(first[0], last[0] + 1)
    columns = [["  "] + [f"{row:2}" for row in row_numbers]]
    for col in range(first[1], last[1] + 1):
        values = [sheet.value((row, col)) for row in row_numbers]
        texts = ["" if value is None else str(value) for value in values]
        width = max(1, max(map(len, texts)))
        columns.append([COLUMNS[col - 1].ljust(width)] + [
            text.rjust(width) if isinstance(value, int) else text.ljust(width)
            for value, text in zip(values, texts)])
    return [" | ".join(line).rstrip(" ") for line in zip(*columns)]


class Interpreter:
    """Runs command lines; each command returns the lines to print."""

    def __init__(self):
        self.sheet = Sheet()
        # name -> (method, number of words after the name)
        self.commands = {
            "set": (self._set, 2),
            "clear": (self._clear, 1),
            "copy": (self._copy, 2),
            "insert": (self._insert, 1),
            "delete": (self._delete, 1),
            "undo": (self._undo, 0),
            "formula": (self._formula, 1),
            "show": (self._show, 1),
        }

    def run(self, line):
        name, _, rest = line.partition(" ")
        if name not in self.commands:
            raise CommandError("unknown command")
        method, count = self.commands[name]
        # The content of "set" is the rest of the line, inner spaces included;
        # for re.split, maxsplit=0 means no limit.
        rest = rest.strip(" ")
        words = re.split(" +", rest, maxsplit=1 if name == "set" else 0) if rest else []
        if len(words) != count:
            raise CommandError("bad arguments")
        return method(*words) or []

    def _set(self, cell, content):
        self.sheet.set(parse_cell(cell), parse_content(content))

    def _clear(self, block):
        self.sheet.clear(*parse_range(block))

    def _copy(self, block, target):
        self.sheet.copy(*parse_range(block), parse_cell(target))

    def _insert(self, row):
        self.sheet.insert_row(parse_row(row))

    def _delete(self, row):
        self.sheet.delete_row(parse_row(row))

    def _undo(self):
        self.sheet.undo()

    def _formula(self, cell):
        content = self.sheet.content(parse_cell(cell))
        return [f"{cell}: {'(empty)' if content is None else content}"]

    def _show(self, block):
        return format_table(self.sheet, *parse_range(block))


def main():
    sys.set_int_max_str_digits(0)
    sys.setrecursionlimit(10000)
    interpreter = Interpreter()
    for number, line in enumerate(sys.stdin, 1):
        line = line.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = interpreter.run(line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
