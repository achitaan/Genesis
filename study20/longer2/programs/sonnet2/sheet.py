#!/usr/bin/env python3
"""A small spreadsheet engine driven by commands on stdin.

Layout:
  references and formula AST  -- immutable nodes that can render and relocate
  parser                      -- text to AST
  evaluation                  -- cycle detection and value computation
  Sheet                       -- cell storage, editing and undo
  Interpreter                 -- the command language
"""
import re
import sys
from dataclasses import dataclass

COLUMNS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
MAX_ROW = 99


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


@dataclass(frozen=True)
class Error:
    """An error value held by a cell."""
    code: str


REF_ERROR = Error("#REF!")
VALUE_ERROR = Error("#VALUE!")
DIV_ERROR = Error("#DIV/0!")
CYCLE_ERROR = Error("#CYCLE!")


def on_grid(col, row):
    return 0 <= col < len(COLUMNS) and 1 <= row <= MAX_ROW


# ---------------------------------------------------------------- formula AST
#
# Every node offers:
#   text()          the formula tokens joined without spaces
#   evaluate(look)  its value; look((col, row)) returns a cell's value
#   references()    every Ref and Range below it, used or not
#   relocate(move)  a copy with each Ref and Range replaced by move(it)
#
# Operator chains are kept flat so that long formulas do not recurse deeply.

class Node:
    def references(self):
        for child in self.children():
            yield from child.references()

    def children(self):
        return ()

    def relocate(self, move):
        return self


@dataclass(frozen=True)
class Literal(Node):
    """A number, a quoted text or #REF!, remembered as typed."""
    source: str
    value: object

    def text(self):
        return self.source

    def evaluate(self, look):
        return self.value


BROKEN = Literal("#REF!", REF_ERROR)


@dataclass(frozen=True)
class Ref(Node):
    col: int
    row: int
    fixed_col: bool = False
    fixed_row: bool = False

    def text(self):
        return ("$" if self.fixed_col else "") + COLUMNS[self.col] \
            + ("$" if self.fixed_row else "") + str(self.row)

    def evaluate(self, look):
        return look((self.col, self.row))

    def references(self):
        yield self

    def relocate(self, move):
        return move(self)

    def cells(self):
        yield (self.col, self.row)

    def shifted(self, dcol, drow):
        """The reference as seen after copying; None if it leaves the grid."""
        col = self.col if self.fixed_col else self.col + dcol
        row = self.row if self.fixed_row else self.row + drow
        if not on_grid(col, row):
            return None
        return Ref(col, row, self.fixed_col, self.fixed_row)

    def with_row(self, row):
        return Ref(self.col, row, self.fixed_col, self.fixed_row)


@dataclass(frozen=True)
class Range(Node):
    start: Ref
    end: Ref

    def text(self):
        return self.start.text() + ":" + self.end.text()

    def references(self):
        yield self

    def relocate(self, move):
        return move(self)

    def cells(self):
        """All positions, row by row."""
        for row in range(self.start.row, self.end.row + 1):
            for col in range(self.start.col, self.end.col + 1):
                yield (col, row)

    def ordered(self):
        return self.start.col <= self.end.col and self.start.row <= self.end.row


@dataclass(frozen=True)
class Group(Node):
    inner: Node

    def text(self):
        return "(" + self.inner.text() + ")"

    def evaluate(self, look):
        return self.inner.evaluate(look)

    def children(self):
        return (self.inner,)

    def relocate(self, move):
        return Group(self.inner.relocate(move))


def as_number(value):
    """Convert a value as arithmetic does: a number or an Error."""
    if value is None:
        return 0
    if isinstance(value, str):
        return VALUE_ERROR
    return value


@dataclass(frozen=True)
class Negate(Node):
    count: int
    operand: Node

    def text(self):
        return "-" * self.count + self.operand.text()

    def evaluate(self, look):
        number = as_number(self.operand.evaluate(look))
        if isinstance(number, Error):
            return number
        return -number if self.count % 2 else number

    def children(self):
        return (self.operand,)

    def relocate(self, move):
        return Negate(self.count, self.operand.relocate(move))


def arithmetic(op, left, right):
    left, right = as_number(left), as_number(right)
    for value in (left, right):
        if isinstance(value, Error):
            return value
    if op == "+":
        return left + right
    if op == "-":
        return left - right
    if op == "*":
        return left * right
    return left // right if right else DIV_ERROR


COMPARISONS = {
    "=": lambda a, b: a == b, "<>": lambda a, b: a != b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
}


def compare(op, left, right):
    left = 0 if left is None else left
    right = 0 if right is None else right
    if isinstance(left, str) != isinstance(right, str):
        return VALUE_ERROR
    return int(COMPARISONS[op](left, right))


@dataclass(frozen=True)
class Chain(Node):
    """first op operand op operand ..., applied from the left."""
    first: Node
    rest: tuple  # of (operator, Node)

    def text(self):
        return self.first.text() + "".join(op + node.text() for op, node in self.rest)

    def evaluate(self, look):
        result = self.first.evaluate(look)
        for op, node in self.rest:
            if isinstance(result, Error):
                break
            right = node.evaluate(look)
            if isinstance(right, Error):
                return right
            apply = compare if op in COMPARISONS else arithmetic
            result = apply(op, result, right)
        return result

    def children(self):
        return (self.first,) + tuple(node for _, node in self.rest)

    def relocate(self, move):
        return Chain(self.first.relocate(move),
                     tuple((op, node.relocate(move)) for op, node in self.rest))


@dataclass(frozen=True)
class If(Node):
    condition: Node
    then: Node
    otherwise: Node

    def text(self):
        return "IF(" + ",".join(n.text() for n in self.children()) + ")"

    def evaluate(self, look):
        test = as_number(self.condition.evaluate(look))
        if isinstance(test, Error):
            return test
        return (self.then if test else self.otherwise).evaluate(look)

    def children(self):
        return (self.condition, self.then, self.otherwise)

    def relocate(self, move):
        return If(*(n.relocate(move) for n in self.children()))


AGGREGATES = {
    "SUM": sum,
    "MIN": lambda numbers: min(numbers, default=0),
    "MAX": lambda numbers: max(numbers, default=0),
    "COUNT": len,
}


@dataclass(frozen=True)
class Call(Node):
    name: str
    args: tuple

    def text(self):
        return self.name + "(" + ",".join(a.text() for a in self.args) + ")"

    def evaluate(self, look):
        numbers = []
        for arg in self.args:
            if isinstance(arg, (Ref, Range)):
                for position in arg.cells():
                    value = look(position)
                    if isinstance(value, Error):
                        return value
                    if isinstance(value, int):
                        numbers.append(value)
            else:
                value = as_number(arg.evaluate(look))
                if isinstance(value, Error):
                    return value
                numbers.append(value)
        return AGGREGATES[self.name](numbers)

    def children(self):
        return self.args

    def relocate(self, move):
        return Call(self.name, tuple(a.relocate(move) for a in self.args))


# --------------------------------------------------------------------- parser

TOKEN = re.compile(r"""\ *(?:
      (?P<ref>\$?[A-Z]\$?[1-9][0-9]?)
    | (?P<number>[0-9]+)
    | (?P<string>"[^"]*")
    | (?P<symbol>\#REF!|<>|<=|>=|IF|SUM|MIN|MAX|COUNT|[-+*/=<>(),:])
    )""", re.VERBOSE)


def tokenize(source):
    tokens, position = [], 0
    source = source.rstrip(" ")
    while position < len(source):
        match = TOKEN.match(source, position)
        if not match:
            raise CommandError("bad formula")
        tokens.append((match.lastgroup, match.group(match.lastgroup)))
        position = match.end()
    return tokens


def make_ref(text):
    letters = text.replace("$", "")
    return Ref(COLUMNS.index(letters[0]), int(letters[1:]),
               text.startswith("$"), "$" in text[1:])


class Parser:
    """Recursive descent over the formula grammar."""

    def __init__(self, source):
        self.tokens = tokenize(source)
        self.index = 0

    def parse(self):
        node = self.expression()
        if self.index != len(self.tokens):
            raise CommandError("bad formula")
        return node

    def peek(self, ahead=0):
        index = self.index + ahead
        return self.tokens[index] if index < len(self.tokens) else (None, None)

    def take(self):
        token = self.peek()
        if token[0] is None:
            raise CommandError("bad formula")
        self.index += 1
        return token

    def accept(self, *symbols):
        kind, text = self.peek()
        if kind == "symbol" and text in symbols:
            self.index += 1
            return text
        return None

    def expect(self, symbol):
        if not self.accept(symbol):
            raise CommandError("bad formula")

    def expression(self):
        left = self.sum()
        op = self.accept(*COMPARISONS)
        return Chain(left, ((op, self.sum()),)) if op else left

    def sum(self):
        return self.chain(self.term, "+", "-")

    def term(self):
        return self.chain(self.unary, "*", "/")

    def chain(self, operand, *operators):
        first, rest = operand(), []
        while op := self.accept(*operators):
            rest.append((op, operand()))
        return Chain(first, tuple(rest)) if rest else first

    def unary(self):
        count = 0
        while self.accept("-"):
            count += 1
        node = self.primary()
        return Negate(count, node) if count else node

    def primary(self):
        kind, text = self.take()
        if kind == "number":
            return Literal(text, int(text))
        if kind == "string":
            return Literal(text, text[1:-1])
        if kind == "ref":
            return make_ref(text)
        if text == "#REF!":
            return BROKEN
        if text == "(":
            node = self.expression()
            self.expect(")")
            return Group(node)
        if text == "IF":
            self.expect("(")
            condition = self.expression()
            self.expect(",")
            then = self.expression()
            self.expect(",")
            otherwise = self.expression()
            self.expect(")")
            return If(condition, then, otherwise)
        if text in AGGREGATES:
            self.expect("(")
            args = [self.argument()]
            while self.accept(","):
                args.append(self.argument())
            self.expect(")")
            return Call(text, tuple(args))
        raise CommandError("bad formula")

    def argument(self):
        if self.peek()[0] == "ref" and self.peek(1) == ("symbol", ":"):
            start = make_ref(self.take()[1])
            self.take()
            kind, text = self.take()
            if kind != "ref":
                raise CommandError("bad formula")
            area = Range(start, make_ref(text))
            if not area.ordered():
                raise CommandError("bad formula")
            return area
        return self.expression()


# ----------------------------------------------------------------- relocation

def copy_mover(dcol, drow):
    """Reference rewriting for a copy: parts without $ follow the block."""
    def move(item):
        if isinstance(item, Ref):
            return item.shifted(dcol, drow) or BROKEN
        start, end = item.start.shifted(dcol, drow), item.end.shifted(dcol, drow)
        if start is None or end is None or not Range(start, end).ordered():
            return BROKEN
        return Range(start, end)
    return move


def insert_mover(at):
    def pushed(row):
        return row + 1 if row >= at else row

    def move(item):
        if isinstance(item, Ref):
            row = pushed(item.row)
            return BROKEN if row > MAX_ROW else item.with_row(row)
        start, end = pushed(item.start.row), pushed(item.end.row)
        if start > MAX_ROW:
            return BROKEN
        return Range(item.start.with_row(start),
                     item.end.with_row(min(end, MAX_ROW)))
    return move


def delete_mover(at):
    def move(item):
        if isinstance(item, Ref):
            if item.row == at:
                return BROKEN
            return item.with_row(item.row - (item.row > at))
        start, end = item.start.row, item.end.row
        if start == end == at:
            return BROKEN
        return Range(item.start.with_row(start - (start > at)),
                     item.end.with_row(end - (end >= at)))
    return move


# ----------------------------------------------------------------- evaluation
#
# A cell's content is an int, a str (plain text) or a Node (formula).

class Evaluator:
    """Computes values for one unchanging set of cells, caching the results.

    Uses an iterative strongly-connected-components search, so reference
    chains of any length need no recursion. Components are completed with
    dependencies first, which is exactly the order to evaluate them in.
    """

    def __init__(self, cells):
        self.cells = cells
        self.values = {}

    def value(self, position):
        content = self.cells.get(position)
        if not isinstance(content, Node):
            return content
        if position not in self.values:
            self._solve(position)
        return self.values[position]

    def _dependencies(self, position):
        """Formula cells that the formula at position mentions."""
        found = set()
        for item in self.cells[position].references():
            found.update(p for p in item.cells()
                         if isinstance(self.cells.get(p), Node))
        return found

    def _solve(self, root):
        order, low, stack, on_stack, work = {}, {}, [], set(), []

        def visit(position):
            order[position] = low[position] = len(order)
            stack.append(position)
            on_stack.add(position)
            edges = self._dependencies(position)
            work.append((position, edges, iter(edges)))

        visit(root)
        while work:
            position, edges, pending = work[-1]
            for target in pending:
                if target in self.values:
                    continue
                if target not in order:
                    visit(target)
                    break
                if target in on_stack:
                    low[position] = min(low[position], order[target])
            else:
                work.pop()
                if work:
                    parent = work[-1][0]
                    low[parent] = min(low[parent], low[position])
                if low[position] == order[position]:
                    component = []
                    while not component or component[-1] != position:
                        component.append(stack.pop())
                        on_stack.discard(component[-1])
                    self._finish(component, edges)

    def _finish(self, component, root_edges):
        if len(component) > 1 or component[0] in root_edges:
            for position in component:
                self.values[position] = CYCLE_ERROR
            return
        position = component[0]
        result = self.cells[position].evaluate(self.value)
        self.values[position] = 0 if result is None else result


# ---------------------------------------------------------------------- sheet

class Sheet:
    """Cell contents keyed by (column, row), with an undo history."""

    def __init__(self):
        self.cells = {}
        self._history = []  # per edit: {position: previous content or None}
        self._evaluator = None

    def apply(self, changes):
        """Perform one undoable edit; a content of None empties the cell."""
        self._history.append({p: self.cells.get(p) for p in changes})
        self._write(changes)

    def undo(self):
        if not self._history:
            raise CommandError("nothing to undo")
        self._write(self._history.pop())

    def _write(self, changes):
        for position, content in changes.items():
            if content is None:
                self.cells.pop(position, None)
            else:
                self.cells[position] = content
        self._evaluator = None

    def value(self, position):
        if self._evaluator is None:
            self._evaluator = Evaluator(self.cells)
        return self._evaluator.value(position)

    def copy(self, area, target):
        dcol = target.col - area.start.col
        drow = target.row - area.start.row
        if not on_grid(area.end.col + dcol, area.end.row + drow):
            raise CommandError("off grid")
        move = copy_mover(dcol, drow)
        changes = {}
        for col, row in area.cells():
            content = self.cells.get((col, row))
            if isinstance(content, Node):
                content = content.relocate(move)
            changes[col + dcol, row + drow] = content
        self.apply(changes)

    def insert_row(self, at):
        if any(row == MAX_ROW for _, row in self.cells):
            raise CommandError("off grid")
        self._shift_rows(insert_mover(at), lambda row: row + (row >= at))

    def delete_row(self, at):
        self._shift_rows(delete_mover(at),
                         lambda row: None if row == at else row - (row > at))

    def _shift_rows(self, move, new_row):
        moved = {}
        for (col, row), content in self.cells.items():
            row = new_row(row)
            if row is None:
                continue
            if isinstance(content, Node):
                content = content.relocate(move)
            moved[col, row] = content
        self.apply({p: moved.get(p) for p in self.cells.keys() | moved.keys()
                    if self.cells.get(p) != moved.get(p)})


# ------------------------------------------------------------------- commands

def parse_cell(word):
    if not re.fullmatch(r"[A-Z][1-9][0-9]?", word):
        raise CommandError("bad arguments")
    return make_ref(word)


def parse_range(word):
    first, colon, second = word.partition(":")
    area = Range(parse_cell(first), parse_cell(second if colon else first))
    if not area.ordered():
        raise CommandError("bad arguments")
    return area


def parse_row(word):
    if not re.fullmatch(r"[1-9][0-9]?", word):
        raise CommandError("bad arguments")
    return int(word)


def parse_content(text):
    if text.startswith("="):
        return Parser(text[1:]).parse()
    if re.fullmatch(r"-?[0-9]+", text):
        return int(text)
    return text


def show_content(content):
    if content is None:
        return "(empty)"
    if isinstance(content, Node):
        return "=" + content.text()
    return str(content)


def render_table(sheet, area):
    columns = range(area.start.col, area.end.col + 1)
    rows = range(area.start.row, area.end.row + 1)
    grid = [[sheet.value((col, row)) for col in columns] for row in rows]

    def display(value):
        if value is None:
            return ""
        return value.code if isinstance(value, Error) else str(value)

    widths = [max([1] + [len(display(line[i])) for line in grid])
              for i in range(len(columns))]
    header = ["  "] + [COLUMNS[c].ljust(w) for c, w in zip(columns, widths)]
    lines = [header]
    for row, values in zip(rows, grid):
        cells = [display(v).rjust(w) if isinstance(v, int) else display(v).ljust(w)
                 for v, w in zip(values, widths)]
        lines.append([str(row).rjust(2)] + cells)
    return "\n".join(" | ".join(line).rstrip() for line in lines)


class Interpreter:
    def __init__(self):
        self.sheet = Sheet()
        # name -> (handler, number of operands)
        self.commands = {
            "set": (self.do_set, 2), "clear": (self.do_clear, 1),
            "copy": (self.do_copy, 2), "insert": (self.do_insert, 1),
            "delete": (self.do_delete, 1), "undo": (self.sheet.undo, 0),
            "formula": (self.do_formula, 1), "show": (self.do_show, 1),
        }

    def execute(self, line):
        name = line.split(" ", 1)[0]
        if name not in self.commands:
            raise CommandError("unknown command")
        handler, arity = self.commands[name]
        # CONTENT is the rest of the line, so "set" splits only twice.
        words = re.split(" +", line, maxsplit=2 if name == "set" else 0)[1:]
        if len(words) != arity:
            raise CommandError("bad arguments")
        handler(*words)

    def do_set(self, cell, text):
        ref = parse_cell(cell)
        self.sheet.apply({(ref.col, ref.row): parse_content(text)})

    def do_clear(self, area):
        self.sheet.apply({p: None for p in parse_range(area).cells()})

    def do_copy(self, area, target):
        self.sheet.copy(parse_range(area), parse_cell(target))

    def do_insert(self, row):
        self.sheet.insert_row(parse_row(row))

    def do_delete(self, row):
        self.sheet.delete_row(parse_row(row))

    def do_formula(self, cell):
        ref = parse_cell(cell)
        print(f"{cell}: {show_content(self.sheet.cells.get((ref.col, ref.row)))}")

    def do_show(self, area):
        print(render_table(self.sheet, parse_range(area)))


def main():
    if hasattr(sys, "set_int_max_str_digits"):
        sys.set_int_max_str_digits(0)
    sys.setrecursionlimit(10000)
    interpreter = Interpreter()
    for number, raw in enumerate(sys.stdin.read().split("\n"), 1):
        line = raw.replace("\t", " ").strip()
        if not line or line.startswith("#"):
            continue
        try:
            interpreter.execute(line)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
