"""Follow written knitting patterns on a simulated needle and chart the result."""

import re
import sys
from collections import Counter, deque
from dataclasses import dataclass, field, replace

MAX_CAST_ON = 100
MAX_ROWS = 100
MAX_ROW_STITCHES = 200
MAX_SLIPS = 3
FIRST_YARN = "a"

NAME_RE = re.compile(r"[a-z]{1,12}")
DIGITS_RE = re.compile(r"[0-9]+")
TOKEN_RE = re.compile(r"[a-z][a-z0-9]*|[0-9]+|[()\[\],*@%]")


class KnitError(Exception):
    """A failure to be reported against the current line."""


def parse_int(text, low, high):
    """Return text as an integer within low..high, or None."""
    if not DIGITS_RE.fullmatch(text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)):
        return None
    value = int(digits)
    return value if low <= value <= high else None


def split_words(text):
    return [word for word in text.split(" ") if word]


# --- Stitches and pattern trees ---------------------------------------------


@dataclass(frozen=True)
class StitchKind:
    name: str
    takes: int
    makes: int
    rs_cells: str
    ws_cells: str
    units: int


STITCHES = {
    kind.name: kind
    for kind in (
        StitchKind("k", 1, 1, ".", "-", 1),
        StitchKind("p", 1, 1, "-", ".", 1),
        StitchKind("sl", 1, 1, "v", "v", 0),
        StitchKind("yo", 0, 1, "o", "o", 1),
        StitchKind("k2tog", 2, 1, "/", "/", 1),
        StitchKind("ssk", 2, 1, "\\", "\\", 1),
        StitchKind("k3tog", 3, 1, "^", "^", 1),
        StitchKind("kfb", 1, 2, "ww", "ww", 2),
        StitchKind("c4", 4, 4, "xxxx", "xxxx", 5),
        StitchKind("bo", 1, 0, "", "", 1),
    )
}
SLIP = STITCHES["sl"]


@dataclass(frozen=True)
class Sequence:
    items: tuple


@dataclass(frozen=True)
class Times:
    body: object
    count: int


@dataclass(frozen=True)
class RepeatTo:
    body: object
    remaining: int


@dataclass(frozen=True)
class ChangeYarn:
    yarn: str


# --- Pattern parsing --------------------------------------------------------


def tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        match = TOKEN_RE.match(text, position)
        if not match:
            raise KnitError(f"bad character {text[position]}")
        tokens.append(match.group())
        position = match.end()
    return tokens


class PatternParser:
    """Recursive descent parser turning a pattern into a tree of nodes."""

    def __init__(self, text, motifs):
        self.tokens = tokenize(text)
        self.position = 0
        self.motifs = motifs

    def parse(self):
        pattern = self.pattern()
        if self.peek() is not None:
            self.fail()
        return pattern

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def fail(self):
        token = self.peek()
        raise KnitError(f"syntax error at {'end' if token is None else token}")

    def advance(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def accept(self, token):
        if self.peek() != token:
            return False
        self.position += 1
        return True

    def expect(self, token):
        if not self.accept(token):
            self.fail()

    def word(self):
        token = self.peek()
        if token is None or not "a" <= token[0] <= "z":
            self.fail()
        return self.advance()

    def number(self, low, high):
        token = self.peek()
        if token is None or not DIGITS_RE.fullmatch(token):
            self.fail()
        value = parse_int(token, low, high)
        if value is None:
            raise KnitError(f"bad number {token}")
        self.advance()
        return value

    def pattern(self):
        items = [self.item()]
        while self.accept(","):
            items.append(self.item())
        return Sequence(tuple(items))

    def item(self):
        unit = self.unit()
        if self.accept("*"):
            return Times(unit, self.number(1, 99))
        return unit

    def unit(self):
        if self.accept("("):
            body = self.pattern()
            self.expect(")")
            return body
        if self.accept("["):
            body = self.pattern()
            self.expect("]")
            self.expect("to")
            return RepeatTo(body, self.number(0, 99))
        if self.accept("@"):
            name = self.word()
            if name not in self.motifs:
                raise KnitError(f"unknown motif {name}")
            return self.motifs[name]
        if self.accept("%"):
            yarn = self.word()
            if len(yarn) != 1:
                raise KnitError(f"bad yarn {yarn}")
            return ChangeYarn(yarn)
        name = self.word()
        if name not in STITCHES:
            raise KnitError(f"unknown stitch {name}")
        return STITCHES[name]


# --- Knitting ---------------------------------------------------------------


@dataclass(frozen=True)
class Loop:
    """One stitch on the needle; slips counts the latest rows that slipped it."""

    yarn: str
    slips: int = 0


@dataclass(frozen=True)
class Row:
    number: int
    pattern: Sequence
    cells: str  # in working order
    colours: str  # in working order

    @property
    def side(self):
        return side_of(self.number)


def side_of(number):
    return "RS" if number % 2 else "WS"


@dataclass(frozen=True)
class Piece:
    """The state of the knitting between rows. Never modified in place."""

    name: str
    needle: tuple  # the stitch to be worked first comes first
    yarn: str = FIRST_YARN
    usage: Counter = field(default_factory=Counter)
    rows: tuple = ()

    @classmethod
    def cast_on(cls, name, count):
        return cls(name, (Loop(FIRST_YARN),) * count, usage=Counter({FIRST_YARN: count}))

    def work_row(self, pattern):
        """Return the piece with one more row."""
        if not self.needle:
            raise KnitError("piece is off the needle")
        if len(self.rows) >= MAX_ROWS:
            raise KnitError("too many rows")
        number = len(self.rows) + 1
        worker = RowWorker(self, side_of(number))
        worker.work(pattern)
        if worker.unworked:
            raise KnitError(f"{len(worker.unworked)} left unworked")
        colours = "".join(loop.yarn for loop in worker.made)
        row = Row(number, pattern, "".join(worker.cells), colours)
        return replace(
            self,
            needle=tuple(reversed(worker.made)),
            yarn=worker.yarn,
            usage=self.usage + worker.usage,
            rows=self.rows + (row,),
        )


class RowWorker:
    """Works the nodes of a pattern across the needle for one row."""

    def __init__(self, piece, side):
        self.side = side
        self.unworked = deque(piece.needle)
        self.yarn = piece.yarn
        self.made = []
        self.cells = []
        self.usage = Counter()

    def work(self, node):
        if isinstance(node, StitchKind):
            self.stitch(node)
        elif isinstance(node, Sequence):
            for item in node.items:
                self.work(item)
        elif isinstance(node, Times):
            self.repeat_times(node)
        elif isinstance(node, RepeatTo):
            self.repeat_to(node)
        else:
            self.yarn = node.yarn

    def repeat_times(self, node):
        for _ in range(node.count):
            before = len(self.unworked), len(self.made)
            self.work(node.body)
            if before == (len(self.unworked), len(self.made)):
                break  # only yarn changes: further passes alter nothing

    def repeat_to(self, node):
        while len(self.unworked) > node.remaining:
            before = len(self.unworked)
            self.work(node.body)
            if len(self.unworked) == before:
                raise KnitError("endless repeat")
        if len(self.unworked) < node.remaining:
            raise KnitError("uneven repeat")

    def stitch(self, kind):
        if len(self.unworked) < kind.takes:
            raise KnitError(f"not enough stitches for {kind.name}")
        taken = [self.unworked.popleft() for _ in range(kind.takes)]
        if kind is SLIP:
            loop = taken[0]
            if loop.slips >= MAX_SLIPS:
                raise KnitError("slipped too long")
            self.made.append(Loop(loop.yarn, loop.slips + 1))
        else:
            self.made.extend([Loop(self.yarn)] * kind.makes)
        if len(self.made) > MAX_ROW_STITCHES:
            raise KnitError("too many stitches")
        self.cells.append(kind.rs_cells if self.side == "RS" else kind.ws_cells)
        self.usage[self.yarn] += kind.units


# --- Reports ----------------------------------------------------------------


def chart_lines(piece):
    width = max((len(row.cells) for row in piece.rows), default=0)
    lines = [f"{piece.name}: {len(piece.rows)} rows"]
    for row in reversed(piece.rows):
        step = -1 if row.side == "RS" else 1
        cells = row.cells[::step]
        padded = (" " * ((width - len(cells)) // 2) + cells).ljust(width)
        line = f"{row.number:>3} {row.side} {padded} {row.colours[::step]}"
        lines.append(line.rstrip(" "))
    return lines


def yarn_lines(piece):
    return [f"{yarn} {units}" for yarn, units in sorted(piece.usage.items()) if units > 0]


# --- Commands ---------------------------------------------------------------


def bad_arguments():
    return KnitError("bad arguments")


class Workshop:
    """Executes commands; each handler returns the lines to print."""

    def __init__(self):
        self.motifs = {}
        self.piece = None
        self.commands = {
            "piece": self.do_piece,
            "define": self.do_define,
            "row": self.do_row,
            "again": self.do_again,
            "chart": self.do_chart,
            "yarn": self.do_yarn,
        }

    def execute(self, line):
        command, _, arguments = line.partition(" ")
        if command not in self.commands:
            raise KnitError("unknown command")
        return self.commands[command](arguments.strip(" "))

    def require_piece(self):
        if self.piece is None:
            raise KnitError("no piece")
        return self.piece

    def do_piece(self, arguments):
        words = split_words(arguments)
        if len(words) != 2 or not NAME_RE.fullmatch(words[0]):
            raise bad_arguments()
        name = words[0]
        count = parse_int(words[1], 1, MAX_CAST_ON)
        if count is None:
            raise bad_arguments()
        self.piece = Piece.cast_on(name, count)
        return [f"cast on {name}: {count}"]

    def do_define(self, arguments):
        name, _, pattern = arguments.partition(" ")
        if not NAME_RE.fullmatch(name) or not pattern:
            raise bad_arguments()
        self.motifs[name] = PatternParser(pattern, self.motifs).parse()
        return []

    def do_row(self, arguments):
        if not arguments:
            raise bad_arguments()
        piece = self.require_piece()
        pattern = PatternParser(arguments, self.motifs).parse()
        self.piece = piece.work_row(pattern)
        row = self.piece.rows[-1]
        return [f"row {row.number} {row.side}: {len(self.piece.needle)} stitches"]

    def do_again(self, arguments):
        numbers = [parse_int(word, 1, 99) for word in split_words(arguments)]
        if len(numbers) != 2 or None in numbers:
            raise bad_arguments()
        count, times = numbers
        piece = self.require_piece()
        worked = len(piece.rows)
        if worked < count:
            raise KnitError(f"only {worked} rows")
        for row in piece.rows[-count:] * times:
            piece = piece.work_row(row.pattern)
        self.piece = piece
        return [f"rows {worked + 1}-{len(piece.rows)}: {len(piece.needle)} stitches"]

    def do_chart(self, arguments):
        if arguments:
            raise bad_arguments()
        return chart_lines(self.require_piece())

    def do_yarn(self, arguments):
        if arguments:
            raise bad_arguments()
        return yarn_lines(self.require_piece())


def run(text):
    """Return the output lines for a whole input."""
    workshop = Workshop()
    output = []
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            output.extend(workshop.execute(line))
        except KnitError as error:
            output.append(f"line {number}: {error}")
    return output


def main():
    sys.setrecursionlimit(20000)  # patterns may be deeply nested
    for stream in (sys.stdin, sys.stdout):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
