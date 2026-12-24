"""Follow written knitting patterns on a simulated needle and chart the result.

The program has four layers: a tokenizer and parser that turn a pattern into a
tree of nodes, a RowWorker that executes a tree against the needle, a Piece that
holds the knitted state, and an Interpreter that handles the command lines.
"""
import re
import sys
from collections import Counter
from dataclasses import dataclass

MAX_CAST_ON = 100
MAX_ROW_STITCHES = 200
MAX_ROWS = 100
MAX_SLIPPED_ROWS = 3


class KnitError(Exception):
    """A failing command; the text is the message to print."""


def parse_int(text, low, high):
    """Return the value of a digit string within [low, high], else None."""
    if not re.fullmatch(r"[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)):
        return None
    value = int(digits)
    return value if low <= value <= high else None


# ---------------------------------------------------------------- stitches

@dataclass(frozen=True)
class StitchType:
    name: str
    takes: int
    makes: int
    rs_cells: str
    ws_cells: str
    units: int


STITCHES = {
    s.name: s for s in (
        StitchType("k", 1, 1, ".", "-", 1),
        StitchType("p", 1, 1, "-", ".", 1),
        StitchType("sl", 1, 1, "v", "v", 0),
        StitchType("yo", 0, 1, "o", "o", 1),
        StitchType("k2tog", 2, 1, "/", "/", 1),
        StitchType("ssk", 2, 1, "\\", "\\", 1),
        StitchType("k3tog", 3, 1, "^", "^", 1),
        StitchType("kfb", 1, 2, "ww", "ww", 2),
        StitchType("c4", 4, 4, "xxxx", "xxxx", 5),
        StitchType("bo", 1, 0, "", "", 0),
    )
}


# ------------------------------------------------------------ pattern tree
# Every node records whether it works any stitch and which yarn it leaves
# active.  Stitch-free subtrees can then be applied in one step, however large
# the repeat counts or motif expansions are.

class Stitch:
    has_stitch = True
    last_yarn = None

    def __init__(self, kind):
        self.kind = kind

    def work(self, row):
        row.stitch(self.kind)


class Yarn:
    has_stitch = False

    def __init__(self, letter):
        self.last_yarn = letter

    def work(self, row):
        row.yarn = self.last_yarn


class Sequence:
    def __init__(self, items):
        self.items = items
        self.has_stitch = any(item.has_stitch for item in items)
        self.last_yarn = next(
            (i.last_yarn for i in reversed(items) if i.last_yarn), None)

    def work(self, row):
        for item in self.items:
            row.run(item)


class Times:
    def __init__(self, unit, count):
        self.unit = unit
        self.count = count
        self.has_stitch = unit.has_stitch
        self.last_yarn = unit.last_yarn

    def work(self, row):
        # A stitch-containing unit always consumes or produces stitches, so
        # the row limits end this loop quickly.
        for _ in range(self.count):
            row.run(self.unit)


class UntilLeft:
    def __init__(self, body, target):
        self.body = body
        self.target = target
        self.has_stitch = True  # must always be executed: it can fail
        self.last_yarn = body.last_yarn

    def work(self, row):
        while row.remaining() > self.target:
            before = row.position
            row.run(self.body)
            if row.position == before:
                raise KnitError("endless repeat")
        if row.remaining() < self.target:
            raise KnitError("uneven repeat")


# ----------------------------------------------------------------- parsing

TOKEN = re.compile(r" +|([a-z][a-z0-9]*|[0-9]+|[()\[\],*@%])|(.)", re.S)


def tokenize(text):
    tokens = []
    for match in TOKEN.finditer(text):
        if match.group(2) is not None:
            raise KnitError(f"bad character {match.group(2)}")
        if match.group(1) is not None:
            tokens.append(match.group(1))
    return tokens


class Parser:
    def __init__(self, text, motifs):
        self.tokens = tokenize(text)
        self.index = 0
        self.motifs = motifs

    def parse(self):
        tree = self.pattern()
        if self.peek() is not None:
            self.fail()
        return tree

    def peek(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index]
        return None

    def take(self):
        token = self.peek()
        if token is None:
            self.fail()
        self.index += 1
        return token

    def fail(self):
        token = self.peek()
        raise KnitError(f"syntax error at {'end' if token is None else token}")

    def expect(self, wanted):
        if self.peek() != wanted:
            self.fail()
        self.index += 1

    def word(self):
        token = self.peek()
        if token is None or not token[0].isalpha():
            self.fail()
        self.index += 1
        return token

    def number(self, low):
        token = self.peek()
        if token is None or not token[0].isdigit():
            self.fail()
        value = parse_int(token, low, 99)
        if value is None:
            raise KnitError(f"bad number {token}")
        self.index += 1
        return value

    def pattern(self):
        items = [self.item()]
        while self.peek() == ",":
            self.index += 1
            items.append(self.item())
        return items[0] if len(items) == 1 else Sequence(items)

    def item(self):
        unit = self.unit()
        if self.peek() == "*":
            self.index += 1
            return Times(unit, self.number(1))
        return unit

    def unit(self):
        token = self.peek()
        if token == "(":
            self.index += 1
            inner = self.pattern()
            self.expect(")")
            return inner
        if token == "[":
            self.index += 1
            body = self.pattern()
            self.expect("]")
            self.expect("to")
            return UntilLeft(body, self.number(0))
        if token == "@":
            self.index += 1
            name = self.word()
            if name not in self.motifs:
                raise KnitError(f"unknown motif {name}")
            return self.motifs[name]
        if token == "%":
            self.index += 1
            letter = self.word()
            if len(letter) != 1:
                raise KnitError(f"bad yarn {letter}")
            return Yarn(letter)
        if token is None or not token[0].isalpha():
            self.fail()
        if token not in STITCHES:
            raise KnitError(f"unknown stitch {token}")
        self.take()
        return Stitch(STITCHES[token])


# ----------------------------------------------------------------- knitting

@dataclass(frozen=True)
class Loop:
    colour: str
    slipped: int = 0  # number of consecutive rows this loop has been slipped


class RowWorker:
    """Works one row on a copy of the state; the piece is not modified."""

    def __init__(self, needle, yarn, right_side):
        self.needle = needle
        self.position = 0
        self.made = []
        self.cells = []
        self.units = Counter()
        self.yarn = yarn
        self.right_side = right_side

    def remaining(self):
        return len(self.needle) - self.position

    def run(self, node):
        if node.has_stitch:
            node.work(self)
        elif node.last_yarn:
            self.yarn = node.last_yarn

    def stitch(self, kind):
        if kind.takes > self.remaining():
            raise KnitError(f"not enough stitches for {kind.name}")
        if kind.name == "sl":
            old = self.needle[self.position]
            if old.slipped >= MAX_SLIPPED_ROWS:
                raise KnitError("slipped too long")
            new = [Loop(old.colour, old.slipped + 1)]
        else:
            new = [Loop(self.yarn)] * kind.makes
        self.position += kind.takes
        self.made.extend(new)
        if len(self.made) > MAX_ROW_STITCHES:
            raise KnitError("too many stitches")
        self.cells.append(kind.rs_cells if self.right_side else kind.ws_cells)
        self.units[self.yarn] += kind.units


@dataclass(frozen=True)
class Row:
    side: str
    cells: str
    colours: str
    pattern: object


class Piece:
    def __init__(self, name, stitches):
        self.name = name
        self.needle = [Loop("a")] * stitches
        self.yarn = "a"
        self.usage = Counter(a=stitches)
        self.rows = []

    def copy(self):
        clone = Piece(self.name, 0)
        clone.needle = list(self.needle)
        clone.yarn = self.yarn
        clone.usage = Counter(self.usage)
        clone.rows = list(self.rows)
        return clone

    def work_row(self, pattern):
        """Work one row, changing the piece only if the whole row succeeds."""
        if not self.needle:
            raise KnitError("piece is off the needle")
        if len(self.rows) >= MAX_ROWS:
            raise KnitError("too many rows")
        right_side = len(self.rows) % 2 == 0
        worker = RowWorker(self.needle, self.yarn, right_side)
        worker.run(pattern)
        if worker.remaining():
            raise KnitError(f"{worker.remaining()} left unworked")

        cells = "".join(worker.cells)
        colours = "".join(loop.colour for loop in worker.made)
        if right_side:
            cells, colours = cells[::-1], colours[::-1]
        self.rows.append(
            Row("RS" if right_side else "WS", cells, colours, pattern))
        self.needle = worker.made[::-1]
        self.yarn = worker.yarn
        self.usage.update(worker.units)

    def chart(self):
        lines = [f"{self.name}: {len(self.rows)} rows"]
        width = max((len(row.cells) for row in self.rows), default=0)
        for number in range(len(self.rows), 0, -1):
            row = self.rows[number - 1]
            before = (width - len(row.cells)) // 2
            after = width - len(row.cells) - before
            cells = " " * before + row.cells + " " * after
            line = f"{number:>3} {row.side} {cells} {row.colours}"
            lines.append(line.rstrip(" "))
        return lines


# ---------------------------------------------------------------- commands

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
        """Run one non-blank command line and return the lines to print."""
        command, _, rest = line.partition(" ")
        handler = self.commands.get(command)
        if handler is None:
            raise KnitError("unknown command")
        return handler(rest.strip(" "))

    @staticmethod
    def require(condition):
        if not condition:
            raise KnitError("bad arguments")

    def current_piece(self):
        if self.piece is None:
            raise KnitError("no piece")
        return self.piece

    @staticmethod
    def is_name(text):
        return re.fullmatch(r"[a-z]{1,12}", text) is not None

    def cmd_piece(self, rest):
        words = [word for word in rest.split(" ") if word]
        self.require(len(words) == 2)
        stitches = parse_int(words[1], 1, MAX_CAST_ON)
        self.require(self.is_name(words[0]) and stitches is not None)
        self.piece = Piece(words[0], stitches)
        return [f"cast on {words[0]}: {stitches}"]

    def cmd_define(self, rest):
        name, _, text = rest.partition(" ")
        text = text.strip(" ")
        self.require(self.is_name(name) and text)
        self.motifs[name] = Parser(text, self.motifs).parse()
        return []

    def cmd_row(self, rest):
        self.require(rest)
        piece = self.current_piece()
        piece.work_row(Parser(rest, self.motifs).parse())
        return [f"row {len(piece.rows)} {piece.rows[-1].side}: "
                f"{len(piece.needle)} stitches"]

    def cmd_again(self, rest):
        words = [word for word in rest.split(" ") if word]
        self.require(len(words) == 2)
        count, times = (parse_int(word, 1, 99) for word in words)
        self.require(count is not None and times is not None)
        piece = self.current_piece()
        if len(piece.rows) < count:
            raise KnitError(f"only {len(piece.rows)} rows")
        patterns = [row.pattern for row in piece.rows[-count:]]
        trial = piece.copy()
        for _ in range(times):
            for pattern in patterns:
                trial.work_row(pattern)
        first = len(piece.rows) + 1
        self.piece = trial
        return [f"rows {first}-{len(trial.rows)}: "
                f"{len(trial.needle)} stitches"]

    def cmd_chart(self, rest):
        self.require(not rest)
        return self.current_piece().chart()

    def cmd_yarn(self, rest):
        self.require(not rest)
        usage = self.current_piece().usage
        return [f"{letter} {units}"
                for letter, units in sorted(usage.items()) if units > 0]


def main():
    sys.setrecursionlimit(20000)
    sys.stdout.reconfigure(encoding="utf-8")
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    interpreter = Interpreter()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.rstrip("\r").strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            output = interpreter.execute(line)
        except KnitError as error:
            output = [f"line {number}: {error}"]
        except RecursionError:
            output = [f"line {number}: bad arguments"]
        for out in output:
            print(out)


if __name__ == "__main__":
    main()
