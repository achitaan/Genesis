#!/usr/bin/env python3
"""A small spreadsheet engine driven by commands read from stdin.

Layout:
  * references and formula tokens (lexing, shifting, row insert/delete)
  * the formula parser and its syntax tree
  * the sheet: cell storage, undo and evaluation
  * command handling and table rendering
"""
import re
import sys
from dataclasses import dataclass, replace

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_ROW = 99

CELL_PATTERN = r"[A-Z][1-9][0-9]?"
INTEGER_RE = re.compile(r"-?[0-9]+")
TOKEN_RE = re.compile(
    r"""(?P<space>\ +)
      | (?P<ref>\$?[A-Z]\$?[1-9][0-9]?)
      | (?P<number>[0-9]+)
      | (?P<string>"[^"]*")
      | (?P<symbol>\#REF!|COUNT|SUM|MIN|MAX|IF|<>|<=|>=|[=<>+\-*/(),:])
    """,
    re.VERBOSE,
)
REF_RE = re.compile(r"(\$?)([A-Z])(\$?)([0-9]+)")
COMPARISONS = ("=", "<>", "<", "<=", ">", ">=")
FUNCTIONS = ("SUM", "MIN", "MAX", "COUNT")
BROKEN_REF = "#REF!"


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


class FormulaError(CommandError):
    def __init__(self):
        super().__init__("bad formula")


# --------------------------------------------------------------------------
# References
# --------------------------------------------------------------------------

def on_grid(col, row):
    return 0 <= col < len(COLUMNS) and 1 <= row <= MAX_ROW


@dataclass(frozen=True)
class Ref:
    col: int
    row: int
    col_fixed: bool = False
    row_fixed: bool = False

    @classmethod
    def parse(cls, text):
        col_mark, letter, row_mark, row = REF_RE.fullmatch(text).groups()
        return cls(COLUMNS.index(letter), int(row), bool(col_mark), bool(row_mark))

    def __str__(self):
        return (("$" if self.col_fixed else "") + COLUMNS[self.col]
                + ("$" if self.row_fixed else "") + str(self.row))

    @property
    def key(self):
        return (self.row, self.col)

    def cells(self):
        yield self.key

    def shifted(self, d_col, d_row):
        col = self.col if self.col_fixed else self.col + d_col
        row = self.row if self.row_fixed else self.row + d_row
        return replace(self, col=col, row=row) if on_grid(col, row) else BROKEN_REF

    def after_insert(self, at):
        if self.row < at:
            return self
        return replace(self, row=self.row + 1) if self.row < MAX_ROW else BROKEN_REF

    def after_delete(self, at):
        if self.row == at:
            return BROKEN_REF
        return replace(self, row=self.row - 1) if self.row > at else self


@dataclass(frozen=True)
class Range:
    first: Ref
    last: Ref

    @property
    def ordered(self):
        return self.first.col <= self.last.col and self.first.row <= self.last.row

    def __str__(self):
        return f"{self.first}:{self.last}"

    def cells(self):
        """Cell keys in row-major order."""
        for row in range(self.first.row, self.last.row + 1):
            for col in range(self.first.col, self.last.col + 1):
                yield (row, col)

    def shifted(self, d_col, d_row):
        first = self.first.shifted(d_col, d_row)
        last = self.last.shifted(d_col, d_row)
        if BROKEN_REF in (first, last):
            return BROKEN_REF
        moved = Range(first, last)
        return moved if moved.ordered else BROKEN_REF

    def after_insert(self, at):
        first, last = self.first, self.last
        if first.row >= at:
            if first.row == MAX_ROW:
                return BROKEN_REF
            first = replace(first, row=first.row + 1)
        if last.row >= at:
            last = replace(last, row=min(last.row + 1, MAX_ROW))
        return Range(first, last)

    def after_delete(self, at):
        first, last = self.first, self.last
        if first.row == last.row == at:
            return BROKEN_REF
        if first.row > at:
            first = replace(first, row=first.row - 1)
        if last.row >= at:
            last = replace(last, row=last.row - 1)
        return Range(first, last)


# --------------------------------------------------------------------------
# Syntax tree
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Literal:
    value: object  # int or str


@dataclass(frozen=True)
class Broken:
    pass


@dataclass(frozen=True)
class Reference:
    target: object  # Ref, or Range (only as a function argument)


@dataclass(frozen=True)
class Group:
    inner: object


@dataclass(frozen=True)
class Negate:
    count: int
    operand: object


@dataclass(frozen=True)
class Chain:
    """Left-associative operators, kept flat so long chains do not recurse."""
    head: object
    tail: tuple  # of (operator, node)


@dataclass(frozen=True)
class If:
    condition: object
    then: object
    otherwise: object


@dataclass(frozen=True)
class Call:
    name: str
    args: tuple


# --------------------------------------------------------------------------
# Lexing and parsing
# --------------------------------------------------------------------------

def tokenize(source):
    """Split formula text into strings and Ref objects."""
    tokens, pos = [], 0
    while pos < len(source):
        match = TOKEN_RE.match(source, pos)
        if not match:
            raise FormulaError()
        if match.lastgroup == "ref":
            tokens.append(Ref.parse(match.group()))
        elif match.lastgroup != "space":
            tokens.append(match.group())
        pos = match.end()
    return tokens


class Parser:
    """Recursive descent parser.

    Besides the tree it produces the token list in which every "REF : REF"
    has been merged into one Range token, so that a formula can be rewritten
    token by token.
    """

    def __init__(self, tokens):
        self.tokens = tokens
        self.pos = 0
        self.output = []

    def parse(self):
        tree = self._expression()
        if self.pos != len(self.tokens):
            raise FormulaError()
        return tree

    def _peek(self, offset=0):
        index = self.pos + offset
        return self.tokens[index] if index < len(self.tokens) else None

    def _take(self):
        token = self._peek()
        if token is None:
            raise FormulaError()
        self.pos += 1
        self.output.append(token)
        return token

    def _expect(self, symbol):
        if self._take() != symbol:
            raise FormulaError()

    def _expression(self):
        left = self._sum()
        if self._peek() in COMPARISONS:
            operator = self._take()
            return Chain(left, ((operator, self._sum()),))
        return left

    def _sum(self):
        return self._chain(("+", "-"), self._term)

    def _term(self):
        return self._chain(("*", "/"), self._unary)

    def _chain(self, operators, operand):
        head, tail = operand(), []
        while self._peek() in operators:
            operator = self._take()
            tail.append((operator, operand()))
        return Chain(head, tuple(tail)) if tail else head

    def _unary(self):
        count = 0
        while self._peek() == "-":
            self._take()
            count += 1
        node = self._primary()
        return Negate(count, node) if count else node

    def _primary(self):
        token = self._take()
        if isinstance(token, Ref):
            return Reference(token)
        if isinstance(token, Range):
            # Only reachable when re-parsing rewritten tokens.
            return Reference(token)
        if token[0].isdigit():
            return Literal(int(token))
        if token[0] == '"':
            return Literal(token[1:-1])
        if token == BROKEN_REF:
            return Broken()
        if token == "(":
            inner = self._expression()
            self._expect(")")
            return Group(inner)
        if token == "IF":
            self._expect("(")
            condition = self._expression()
            self._expect(",")
            then = self._expression()
            self._expect(",")
            otherwise = self._expression()
            self._expect(")")
            return If(condition, then, otherwise)
        if token in FUNCTIONS:
            self._expect("(")
            args = [self._argument()]
            while self._peek() == ",":
                self._take()
                args.append(self._argument())
            self._expect(")")
            return Call(token, tuple(args))
        raise FormulaError()

    def _argument(self):
        first = self._peek()
        if isinstance(first, Range):
            return Reference(self._take())
        if isinstance(first, Ref) and self._peek(1) == ":":
            last = self._peek(2)
            if not isinstance(last, Ref) or not Range(first, last).ordered:
                raise FormulaError()
            self.pos += 3
            merged = Range(first, last)
            self.output.append(merged)
            return Reference(merged)
        return self._expression()


class Formula:
    """An immutable parsed formula."""

    def __init__(self, tokens):
        parser = Parser(tokens)
        self.tree = parser.parse()
        self.tokens = tuple(parser.output)
        self.references = tuple(
            t for t in self.tokens if isinstance(t, (Ref, Range)))

    def __str__(self):
        return "=" + "".join(map(str, self.tokens))

    def rewrite(self, transform):
        """A copy with every reference token replaced by transform(token)."""
        if not self.references:
            return self
        return Formula([transform(t) if isinstance(t, (Ref, Range)) else t
                        for t in self.tokens])


# --------------------------------------------------------------------------
# Values and evaluation
# --------------------------------------------------------------------------

@dataclass(frozen=True)
class Error:
    code: str

    def __str__(self):
        return self.code


CYCLE = Error("#CYCLE!")
VALUE = Error("#VALUE!")
DIV_ZERO = Error("#DIV/0!")
REF_ERROR = Error(BROKEN_REF)


class EvaluationFailure(Exception):
    def __init__(self, error):
        self.error = error


def as_number(value):
    if value is None:
        return 0
    if isinstance(value, str):
        raise EvaluationFailure(VALUE)
    return value


def apply_operator(operator, left, right):
    if operator in COMPARISONS:
        if not (isinstance(left, str) and isinstance(right, str)):
            left, right = as_number(left), as_number(right)
        return int({"=": left == right, "<>": left != right,
                    "<": left < right, "<=": left <= right,
                    ">": left > right, ">=": left >= right}[operator])
    left, right = as_number(left), as_number(right)
    if operator == "+":
        return left + right
    if operator == "-":
        return left - right
    if operator == "*":
        return left * right
    if right == 0:
        raise EvaluationFailure(DIV_ZERO)
    return left // right


AGGREGATES = {
    "SUM": sum,
    "MIN": lambda numbers: min(numbers, default=0),
    "MAX": lambda numbers: max(numbers, default=0),
    "COUNT": len,
}


class Evaluator:
    """Computes cell values, caching them until the sheet changes.

    Cells are visited with an iterative version of Tarjan's strongly connected
    components algorithm: reference chains may be thousands of cells long, and
    components are finished after everything they depend on.
    """

    def __init__(self, cells):
        self.cells = cells
        self.values = {}

    def value(self, key):
        content = self.cells.get(key)
        if not isinstance(content, Formula):
            return content
        if key not in self.values:
            self._solve(key)
        return self.values[key]

    def _dependencies(self, key):
        """Formula cells referenced anywhere in the formula at key."""
        found = set()
        for reference in self.cells[key].references:
            found.update(k for k in reference.cells()
                         if isinstance(self.cells.get(k), Formula))
        return found

    def _solve(self, root):
        index, low, stack, on_stack, work = {}, {}, [], set(), []

        def visit(key):
            index[key] = low[key] = len(index)
            stack.append(key)
            on_stack.add(key)
            dependencies = self._dependencies(key)
            work.append((key, iter(dependencies), key in dependencies))

        visit(root)
        while work:
            key, pending, self_loop = work[-1]
            for child in pending:
                if child in self.values:
                    continue
                if child not in index:
                    visit(child)
                    break
                if child in on_stack:
                    low[key] = min(low[key], index[child])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[key])
                if low[key] == index[key]:
                    component = []
                    while not component or component[-1] != key:
                        component.append(stack.pop())
                        on_stack.discard(component[-1])
                    if len(component) > 1 or self_loop:
                        self.values.update(dict.fromkeys(component, CYCLE))
                    else:
                        self.values[key] = self._compute(self.cells[key])

    def _compute(self, formula):
        try:
            result = self._eval(formula.tree)
        except EvaluationFailure as failure:
            return failure.error
        return 0 if result is None else result

    def _cell_operand(self, key):
        result = self.value(key)
        if isinstance(result, Error):
            raise EvaluationFailure(result)
        return result

    def _eval(self, node):
        if isinstance(node, Literal):
            return node.value
        if isinstance(node, Reference):
            return self._cell_operand(node.target.key)
        if isinstance(node, Group):
            return self._eval(node.inner)
        if isinstance(node, Negate):
            number = as_number(self._eval(node.operand))
            return -number if node.count % 2 else number
        if isinstance(node, Chain):
            result = self._eval(node.head)
            for operator, operand in node.tail:
                result = apply_operator(operator, result, self._eval(operand))
            return result
        if isinstance(node, If):
            chosen = (node.then if as_number(self._eval(node.condition))
                      else node.otherwise)
            return self._eval(chosen)
        if isinstance(node, Call):
            return self._call(node)
        raise EvaluationFailure(REF_ERROR)

    def _call(self, node):
        numbers = []
        for arg in node.args:
            if isinstance(arg, Reference):
                for key in arg.target.cells():
                    value = self._cell_operand(key)
                    if isinstance(value, int):
                        numbers.append(value)
            else:
                numbers.append(as_number(self._eval(arg)))
        return AGGREGATES[node.name](numbers)


# --------------------------------------------------------------------------
# The sheet
# --------------------------------------------------------------------------

class Sheet:
    """Cell contents keyed by (row, column), with undo.

    A content is an int, a str (text) or a Formula; empty cells are absent.
    Every change goes through _apply, which records how to reverse it.
    """

    def __init__(self):
        self.cells = {}
        self.history = []
        self.evaluator = Evaluator(self.cells)

    def set(self, key, content):
        self._apply({key: content})

    def clear(self, area):
        self._apply(dict.fromkeys(area.cells()))

    def copy(self, source, target):
        d_row = target.row - source.first.row
        d_col = target.col - source.first.col
        if not on_grid(source.last.col + d_col, source.last.row + d_row):
            raise CommandError("off grid")
        changes = {}
        for row, col in source.cells():
            content = self.cells.get((row, col))
            if isinstance(content, Formula):
                content = content.rewrite(lambda r: r.shifted(d_col, d_row))
            changes[(row + d_row, col + d_col)] = content
        self._apply(changes)

    def insert_row(self, at):
        if any(row == MAX_ROW for row, _ in self.cells):
            raise CommandError("off grid")
        self._move_rows(lambda row: row + 1 if row >= at else row,
                        lambda ref: ref.after_insert(at))

    def delete_row(self, at):
        self._move_rows(
            lambda row: None if row == at else row - 1 if row > at else row,
            lambda ref: ref.after_delete(at))

    def undo(self):
        if not self.history:
            raise CommandError("nothing to undo")
        self._write(self.history.pop())

    def _move_rows(self, new_row, adjust):
        moved = {}
        for (row, col), content in self.cells.items():
            if new_row(row) is None:
                continue
            if isinstance(content, Formula):
                content = content.rewrite(adjust)
            moved[(new_row(row), col)] = content
        changes = dict.fromkeys(self.cells)
        changes.update(moved)
        self._apply(changes)

    def _apply(self, changes):
        self.history.append({key: self.cells.get(key) for key in changes})
        self._write(changes)

    def _write(self, changes):
        for key, content in changes.items():
            if content is None:
                self.cells.pop(key, None)
            else:
                self.cells[key] = content
        self.evaluator.values.clear()


def render_table(sheet, area):
    columns = range(area.first.col, area.last.col + 1)
    rows = range(area.first.row, area.last.row + 1)
    grid = [[sheet.evaluator.value((row, col)) for col in columns]
            for row in rows]
    texts = [["" if v is None else str(v) for v in line] for line in grid]
    widths = [max(1, *(len(line[i]) for line in texts))
              for i in range(len(columns))]

    def join(label, fields):
        return " | ".join([label, *fields]).rstrip(" ")

    lines = [join("  ", [COLUMNS[c].ljust(w) for c, w in zip(columns, widths)])]
    for row, values, line in zip(rows, grid, texts):
        fields = [text.rjust(w) if isinstance(value, int) else text.ljust(w)
                  for value, text, w in zip(values, line, widths)]
        lines.append(join(str(row).rjust(2), fields))
    return lines


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def require(condition):
    if not condition:
        raise CommandError("bad arguments")


def parse_cell(word):
    require(re.fullmatch(CELL_PATTERN, word))
    return Ref.parse(word)


def parse_range(word):
    parts = word.split(":")
    require(len(parts) <= 2)
    area = Range(parse_cell(parts[0]), parse_cell(parts[-1]))
    require(area.ordered)
    return area


def parse_row(word):
    require(re.fullmatch(r"[1-9][0-9]?", word))
    return int(word)


def parse_content(text):
    if text.startswith("="):
        return Formula(tokenize(text[1:]))
    if INTEGER_RE.fullmatch(text):
        return int(text)
    return text


def do_set(sheet, rest):
    parts = re.split(" +", rest, maxsplit=1)
    require(len(parts) == 2)
    cell = parse_cell(parts[0])
    sheet.set(cell.key, parse_content(parts[1]))


def do_formula(sheet, cell):
    content = sheet.cells.get(cell.key)
    return [f"{cell}: {'(empty)' if content is None else content}"]


# name -> (operand parsers, action returning output lines or None)
COMMANDS = {
    "clear": ((parse_range,), Sheet.clear),
    "copy": ((parse_range, parse_cell), Sheet.copy),
    "insert": ((parse_row,), Sheet.insert_row),
    "delete": ((parse_row,), Sheet.delete_row),
    "undo": ((), Sheet.undo),
    "formula": ((parse_cell,), do_formula),
    "show": ((parse_range,), render_table),
}


def execute(sheet, line):
    """Run one stripped, non-empty command line and return its output."""
    name, _, rest = line.partition(" ")
    rest = rest.lstrip(" ")
    if name == "set":
        do_set(sheet, rest)
        return []
    if name not in COMMANDS:
        raise CommandError("unknown command")
    parsers, action = COMMANDS[name]
    words = [w for w in rest.split(" ") if w]
    require(len(words) == len(parsers))
    operands = [parse(word) for parse, word in zip(parsers, words)]
    return action(sheet, *operands) or []


def main():
    sheet = Sheet()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            output = execute(sheet, line)
        except CommandError as error:
            output = [f"line {number}: {error}"]
        for text in output:
            print(text)


if __name__ == "__main__":
    main()
