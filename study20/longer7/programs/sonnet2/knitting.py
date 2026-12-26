#!/usr/bin/env python3
"""Follow written knitting patterns on a simulated needle and chart the result."""
import re
import sys
from collections import Counter
from dataclasses import dataclass

MAX_ROWS = 100
MAX_MADE = 200
MAX_SLIPS = 3


class KnitError(Exception):
    """A failure that is reported for the current input line."""


@dataclass(frozen=True)
class StitchType:
    name: str
    takes: int
    makes: int
    rs_cells: str
    ws_cells: str
    units: int


STITCHES = {s.name: s for s in (
    StitchType("k", 1, 1, ".", "-", 1),
    StitchType("p", 1, 1, "-", ".", 1),
    StitchType("sl", 1, 1, "v", "v", 0),
    StitchType("yo", 0, 1, "o", "o", 1),
    StitchType("k2tog", 2, 1, "/", "/", 1),
    StitchType("ssk", 2, 1, "\\", "\\", 1),
    StitchType("k3tog", 3, 1, "^", "^", 1),
    StitchType("kfb", 1, 2, "ww", "ww", 2),
    StitchType("c4", 4, 4, "xxxx", "xxxx", 5),
    StitchType("bo", 1, 0, "", "", 1),
)}


# ---------------------------------------------------------------- pattern tree
# Every node has run(work). Motifs are shared sub-trees, so a definition keeps
# the meaning it had when it was mentioned.

@dataclass(eq=False)
class Stitch:
    kind: StitchType

    def run(self, work):
        work.stitch(self.kind)


@dataclass(eq=False)
class Yarn:
    letter: str

    def run(self, work):
        work.yarn = work.switched = self.letter


@dataclass(eq=False)
class Sequence:
    items: list

    def run(self, work):
        # A sequence that once did no stitching at this position will do the
        # same again. Remembering that stops nested motifs blowing up.
        key = (id(self), work.progress())
        if key in work.idle:
            letter = work.idle[key]
            if letter:
                work.yarn = work.switched = letter
            return
        outer, work.switched = work.switched, None
        for item in self.items:
            item.run(work)
        if work.progress() == key[1]:
            work.idle[key] = work.switched
        work.switched = work.switched or outer


@dataclass(eq=False)
class Times:
    body: object
    count: int

    def run(self, work):
        for _ in range(self.count):
            before = work.progress()
            self.body.run(work)
            if work.progress() == before:
                break  # further passes would change nothing


@dataclass(eq=False)
class RepeatTo:
    body: object
    leave: int

    def run(self, work):
        while work.unworked() > self.leave:
            before = work.pos
            self.body.run(work)
            if work.pos == before:
                raise KnitError("endless repeat")
        if work.unworked() < self.leave:
            raise KnitError("uneven repeat")


# ---------------------------------------------------------------- parsing

TOKEN = re.compile(r" +|([a-z][a-z0-9]*|[0-9]+|[()\[\],*@%])|(.)", re.S)


def tokenize(text):
    tokens = []
    for match in TOKEN.finditer(text):
        if match.group(2) is not None:
            raise KnitError(f"bad character {match.group(2)}")
        if match.group(1):
            tokens.append(match.group(1))
    return tokens


def bounded_int(text, low, high):
    """Return the value of a digit string if it lies in range, else None."""
    if not re.fullmatch(r"[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)):
        return None
    value = int(digits)
    return value if low <= value <= high else None


def is_word(token):
    return token is not None and "a" <= token[0] <= "z"


class Parser:
    def __init__(self, text, motifs):
        self.tokens = tokenize(text)
        self.index = 0
        self.motifs = motifs

    def peek(self):
        return self.tokens[self.index] if self.index < len(self.tokens) else None

    def take(self):
        token = self.peek()
        self.index += 1
        return token

    def fail(self, token):
        raise KnitError(f"syntax error at {'end' if token is None else token}")

    def expect(self, wanted):
        token = self.take()
        if token != wanted:
            self.fail(token)

    def parse(self):
        tree = self.pattern()
        if self.peek() is not None:
            self.fail(self.peek())
        return tree

    def pattern(self):
        items = [self.item()]
        while self.peek() == ",":
            self.take()
            items.append(self.item())
        return items[0] if len(items) == 1 else Sequence(items)

    def item(self):
        unit = self.unit()
        if self.peek() != "*":
            return unit
        self.take()
        count = self.number(1, 99)
        return unit if count == 1 else Times(unit, count)

    def number(self, low, high):
        token = self.take()
        if token is None or not token[0].isdigit():
            self.fail(token)
        value = bounded_int(token, low, high)
        if value is None:
            raise KnitError(f"bad number {token}")
        return value

    def word(self):
        token = self.take()
        if not is_word(token):
            self.fail(token)
        return token

    def unit(self):
        token = self.take()
        if token == "(":
            inner = self.pattern()
            self.expect(")")
            return inner
        if token == "[":
            inner = self.pattern()
            self.expect("]")
            self.expect("to")
            return RepeatTo(inner, self.number(0, 99))
        if token == "@":
            name = self.word()
            if name not in self.motifs:
                raise KnitError(f"unknown motif {name}")
            return self.motifs[name]
        if token == "%":
            letter = self.word()
            if len(letter) != 1:
                raise KnitError(f"bad yarn {letter}")
            return Yarn(letter)
        if not is_word(token):
            self.fail(token)
        if token not in STITCHES:
            raise KnitError(f"unknown stitch {token}")
        return Stitch(STITCHES[token])


# ---------------------------------------------------------------- knitting

@dataclass(frozen=True)
class Loop:
    """One stitch on the needle."""
    colour: str
    slips: int = 0


class RowWork:
    """The state of one row while it is being worked."""

    def __init__(self, needle, yarn, right_side, usage):
        self.needle = needle
        self.pos = 0
        self.yarn = yarn
        self.switched = None
        self.right_side = right_side
        self.usage = usage
        self.made = []
        self.cells = []
        self.idle = {}

    def unworked(self):
        return len(self.needle) - self.pos

    def progress(self):
        return self.pos, len(self.made)

    def stitch(self, kind):
        if self.unworked() < kind.takes:
            raise KnitError(f"not enough stitches for {kind.name}")
        if kind.name == "sl":
            old = self.needle[self.pos]
            if old.slips >= MAX_SLIPS:
                raise KnitError("slipped too long")
            new = [Loop(old.colour, old.slips + 1)]
        else:
            new = [Loop(self.yarn)] * kind.makes
        self.pos += kind.takes
        self.made.extend(new)
        if len(self.made) > MAX_MADE:
            raise KnitError("too many stitches")
        self.usage[self.yarn] += kind.units
        self.cells.append(kind.rs_cells if self.right_side else kind.ws_cells)


@dataclass(frozen=True)
class Row:
    side: str
    cells: str
    colours: str
    tree: object


class Piece:
    def __init__(self, name, count):
        self.name = name
        self.needle = [Loop("a")] * count
        self.yarn = "a"
        self.usage = Counter(a=count)
        self.rows = []

    def copy(self):
        clone = Piece(self.name, 0)
        clone.needle = list(self.needle)
        clone.yarn = self.yarn
        clone.usage = Counter(self.usage)
        clone.rows = list(self.rows)
        return clone

    def work_row(self, tree):
        """Work one row. On failure the piece may be partly changed."""
        if not self.needle:
            raise KnitError("piece is off the needle")
        if len(self.rows) >= MAX_ROWS:
            raise KnitError("too many rows")
        side = "RS" if len(self.rows) % 2 == 0 else "WS"
        work = RowWork(self.needle, self.yarn, side == "RS", self.usage)
        tree.run(work)
        if work.unworked():
            raise KnitError(f"{work.unworked()} left unworked")
        cells = "".join(work.cells)
        colours = "".join(loop.colour for loop in work.made)
        if side == "RS":
            cells, colours = cells[::-1], colours[::-1]
        self.rows.append(Row(side, cells, colours, tree))
        self.needle = work.made[::-1]
        self.yarn = work.yarn

    def chart(self):
        lines = [f"{self.name}: {len(self.rows)} rows"]
        width = max((len(row.cells) for row in self.rows), default=0)
        for number in range(len(self.rows), 0, -1):
            row = self.rows[number - 1]
            pad = width - len(row.cells)
            cells = " " * (pad // 2) + row.cells + " " * (pad - pad // 2)
            lines.append(f"{number:>3} {row.side} {cells} {row.colours}".rstrip())
        return lines


# ---------------------------------------------------------------- commands

NAME = re.compile(r"[a-z]{1,12}")


class Interpreter:
    def __init__(self):
        self.motifs = {}
        self.piece = None
        self.commands = {
            "piece": self.cmd_piece, "define": self.cmd_define,
            "row": self.cmd_row, "again": self.cmd_again,
            "chart": self.cmd_chart, "yarn": self.cmd_yarn,
        }

    def execute(self, line):
        """Run one non-blank line and return the lines it prints."""
        command, _, rest = line.partition(" ")
        if command not in self.commands:
            raise KnitError("unknown command")
        return self.commands[command](rest.strip(" "))

    def current_piece(self):
        if self.piece is None:
            raise KnitError("no piece")
        return self.piece

    def cmd_piece(self, rest):
        args = rest.split()
        count = bounded_int(args[1], 1, 100) if len(args) == 2 else None
        if count is None or not NAME.fullmatch(args[0]):
            raise KnitError("bad arguments")
        self.piece = Piece(args[0], count)
        return [f"cast on {args[0]}: {count}"]

    def cmd_define(self, rest):
        name, _, text = rest.partition(" ")
        text = text.strip(" ")
        if not NAME.fullmatch(name) or not text:
            raise KnitError("bad arguments")
        self.motifs[name] = Parser(text, self.motifs).parse()
        return []

    def cmd_row(self, rest):
        if not rest:
            raise KnitError("bad arguments")
        piece = self.current_piece()
        tree = Parser(rest, self.motifs).parse()
        trial = piece.copy()
        trial.work_row(tree)
        self.piece = trial
        row = trial.rows[-1]
        return [f"row {len(trial.rows)} {row.side}: {len(trial.needle)} stitches"]

    def cmd_again(self, rest):
        values = [bounded_int(arg, 1, 99) for arg in rest.split()]
        if len(values) != 2 or None in values:
            raise KnitError("bad arguments")
        rows, times = values
        piece = self.current_piece()
        if len(piece.rows) < rows:
            raise KnitError(f"only {len(piece.rows)} rows")
        trees = [row.tree for row in piece.rows[-rows:]]
        trial = piece.copy()
        for _ in range(times):
            for tree in trees:
                trial.work_row(tree)
        first = len(piece.rows) + 1
        self.piece = trial
        return [f"rows {first}-{len(trial.rows)}: {len(trial.needle)} stitches"]

    def cmd_chart(self, rest):
        if rest:
            raise KnitError("bad arguments")
        return self.current_piece().chart()

    def cmd_yarn(self, rest):
        if rest:
            raise KnitError("bad arguments")
        usage = self.current_piece().usage
        return [f"{letter} {units}" for letter, units in sorted(usage.items())
                if units > 0]


def main():
    sys.setrecursionlimit(100_000)
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    interpreter = Interpreter()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r").strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            for output in interpreter.execute(line):
                print(output)
        except KnitError as error:
            print(f"line {number}: {error}")
        except RecursionError:
            print(f"line {number}: pattern too deeply nested")


if __name__ == "__main__":
    main()
