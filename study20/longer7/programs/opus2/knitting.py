"""Follow written knitting patterns on a simulated needle and chart the result."""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

MAX_CAST_ON = 100
MAX_ROWS = 100
MAX_MADE = 200
MAX_SLIPS = 3
FIRST_YARN = "a"


class KnitError(Exception):
    """A problem with one input line; the text is the message to print."""


# --- Stitches ---------------------------------------------------------------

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


@dataclass(frozen=True)
class Loop:
    """One stitch on the needle; slips counts the latest rows that slipped it."""
    colour: str
    slips: int = 0


# --- Pattern tree -----------------------------------------------------------
# Every node has work(row), which carries it out on a RowWork.

@dataclass(frozen=True, eq=False)
class Stitch:
    kind: StitchKind

    def work(self, row):
        row.stitch(self.kind)


@dataclass(frozen=True, eq=False)
class ChangeYarn:
    colour: str

    def work(self, row):
        row.yarn = self.colour


@dataclass(frozen=True, eq=False)
class Times:
    unit: object
    count: int

    def work(self, row):
        for _ in range(self.count):
            self.unit.work(row)


@dataclass(frozen=True, eq=False)
class RepeatTo:
    body: object
    left: int

    def work(self, row):
        while row.unworked > self.left:
            before = row.unworked
            self.body.work(row)
            if row.unworked == before:
                raise KnitError("endless repeat")
        if row.unworked < self.left:
            raise KnitError("uneven repeat")


@dataclass(frozen=True, eq=False)
class Sequence:
    items: tuple

    def work(self, row):
        # A sequence that worked no stitch will do the same again from the
        # same place. Remembering that keeps heavily nested patterns fast.
        key = (self, row.worked, row.yarn)
        if key in row.idle:
            row.yarn = row.idle[key]
            return
        for item in self.items:
            item.work(row)
        if row.worked == key[1]:
            row.idle[key] = row.yarn


# --- Pattern parsing --------------------------------------------------------

TOKEN = re.compile(r"[a-z][a-z0-9]*|[0-9]+|[()\[\],*@%]")


def tokenize(text):
    tokens = []
    pos = 0
    while pos < len(text):
        if text[pos] == " ":
            pos += 1
            continue
        match = TOKEN.match(text, pos)
        if not match:
            raise KnitError(f"bad character {text[pos]}")
        tokens.append(match.group())
        pos = match.end()
    return tokens


def is_word(token):
    return token is not None and "a" <= token[0] <= "z"


def number_in_range(text, low, high):
    """The value of a run of digits, or None if text is not one in range."""
    if not re.fullmatch(r"[0-9]+", text):
        return None
    digits = text.lstrip("0") or "0"
    if len(digits) > len(str(high)) or not low <= int(digits) <= high:
        return None
    return int(digits)


class PatternParser:
    def __init__(self, text, motifs):
        self.tokens = tokenize(text)
        self.motifs = motifs
        self.pos = 0

    def parse(self):
        pattern = self.pattern()
        if self.peek() is not None:
            self.fail()
        return pattern

    def peek(self):
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def fail(self):
        token = self.peek()
        raise KnitError(f"syntax error at {'end' if token is None else token}")

    def expect(self, wanted):
        if self.peek() != wanted:
            self.fail()
        self.pos += 1

    def word(self):
        token = self.peek()
        if not is_word(token):
            self.fail()
        self.pos += 1
        return token

    def number(self, low, high):
        token = self.peek()
        if token is None or not token.isdigit():
            self.fail()
        value = number_in_range(token, low, high)
        if value is None:
            raise KnitError(f"bad number {token}")
        self.pos += 1
        return value

    def pattern(self):
        items = [self.item()]
        while self.peek() == ",":
            self.pos += 1
            items.append(self.item())
        return Sequence(tuple(items))

    def item(self):
        unit = self.unit()
        if self.peek() != "*":
            return unit
        self.pos += 1
        return Times(unit, self.number(1, 99))

    def unit(self):
        token = self.peek()
        if is_word(token):
            if token not in STITCHES:
                raise KnitError(f"unknown stitch {token}")
            self.pos += 1
            return Stitch(STITCHES[token])
        if token not in ("(", "[", "@", "%"):
            self.fail()
        self.pos += 1
        if token == "(":
            body = self.pattern()
            self.expect(")")
            return body
        if token == "[":
            body = self.pattern()
            self.expect("]")
            self.expect("to")
            return RepeatTo(body, self.number(0, 99))
        name = self.word()
        if token == "@":
            if name not in self.motifs:
                raise KnitError(f"unknown motif {name}")
            return self.motifs[name]
        if len(name) != 1:
            raise KnitError(f"bad yarn {name}")
        return ChangeYarn(name)


# --- The piece --------------------------------------------------------------

@dataclass(frozen=True)
class Row:
    number: int
    pattern: Sequence
    cells: str      # in working order
    colours: str    # in working order

    @property
    def side(self):
        return side_of(self.number)

    def charted(self):
        """Cells and colours as seen from the right side."""
        if self.side == "RS":
            return self.cells[::-1], self.colours[::-1]
        return self.cells, self.colours


def side_of(number):
    return "RS" if number % 2 else "WS"


class RowWork:
    """A row in progress, kept apart from the piece until it succeeds."""

    def __init__(self, needle, yarn, side):
        self.needle = needle
        self.yarn = yarn
        self.side = side
        self.taken = 0
        self.worked = 0
        self.made = []
        self.cells = []
        self.usage = Counter()
        self.idle = {}

    @property
    def unworked(self):
        return len(self.needle) - self.taken

    def stitch(self, kind):
        if self.unworked < kind.takes:
            raise KnitError(f"not enough stitches for {kind.name}")
        if kind.name == "sl":
            old = self.needle[self.taken]
            if old.slips >= MAX_SLIPS:
                raise KnitError("slipped too long")
            new = [Loop(old.colour, old.slips + 1)]
        else:
            new = [Loop(self.yarn)] * kind.makes
        if len(self.made) + len(new) > MAX_MADE:
            raise KnitError("too many stitches")
        self.taken += kind.takes
        self.worked += 1
        self.made += new
        self.cells.append(kind.rs_cells if self.side == "RS" else kind.ws_cells)
        self.usage[self.yarn] += kind.units


@dataclass
class Piece:
    name: str
    needle: list    # in the order the next row meets the stitches
    yarn: str = FIRST_YARN
    usage: Counter = field(default_factory=Counter)
    rows: list = field(default_factory=list)

    @classmethod
    def cast_on(cls, name, count):
        return cls(name, [Loop(FIRST_YARN)] * count,
                   usage=Counter({FIRST_YARN: count}))

    def copy(self):
        return Piece(self.name, self.needle, self.yarn, self.usage.copy(),
                     self.rows.copy())

    def work_row(self, pattern):
        """Work one row; the piece is unchanged if it fails."""
        if not self.needle:
            raise KnitError("piece is off the needle")
        if len(self.rows) >= MAX_ROWS:
            raise KnitError("too many rows")
        number = len(self.rows) + 1
        work = RowWork(self.needle, self.yarn, side_of(number))
        pattern.work(work)
        if work.unworked:
            raise KnitError(f"{work.unworked} left unworked")
        colours = "".join(loop.colour for loop in work.made)
        self.rows.append(Row(number, pattern, "".join(work.cells), colours))
        self.needle = work.made[::-1]
        self.yarn = work.yarn
        self.usage += work.usage

    def chart(self):
        lines = [f"{self.name}: {len(self.rows)} rows"]
        width = max((len(row.cells) for row in self.rows), default=0)
        for row in reversed(self.rows):
            cells, colours = row.charted()
            pad = " " * ((width - len(cells)) // 2)
            line = f"{row.number:>3} {row.side} {(pad + cells).ljust(width)} {colours}"
            lines.append(line.rstrip(" "))
        return lines


# --- Commands ---------------------------------------------------------------

def is_name(text):
    return re.fullmatch(r"[a-z]{1,12}", text) is not None


def require(condition):
    if not condition:
        raise KnitError("bad arguments")


class Workshop:
    """Carries out commands; each returns the lines to print."""

    def __init__(self):
        self.piece = None
        self.motifs = {}
        self.commands = {
            "piece": self.do_piece,
            "define": self.do_define,
            "row": self.do_row,
            "again": self.do_again,
            "chart": self.do_chart,
            "yarn": self.do_yarn,
        }

    def execute(self, line):
        command, _, rest = line.partition(" ")
        if command not in self.commands:
            raise KnitError("unknown command")
        return self.commands[command](rest.strip(" "))

    def need_piece(self):
        if self.piece is None:
            raise KnitError("no piece")
        return self.piece

    def do_piece(self, rest):
        args = [word for word in rest.split(" ") if word]
        require(len(args) == 2 and is_name(args[0]))
        count = number_in_range(args[1], 1, MAX_CAST_ON)
        require(count is not None)
        self.piece = Piece.cast_on(args[0], count)
        return [f"cast on {args[0]}: {count}"]

    def do_define(self, rest):
        name, _, text = rest.partition(" ")
        require(is_name(name) and text)
        self.motifs[name] = PatternParser(text, self.motifs).parse()
        return []

    def do_row(self, rest):
        require(rest)
        piece = self.need_piece()
        piece.work_row(PatternParser(rest, self.motifs).parse())
        row = piece.rows[-1]
        return [f"row {row.number} {row.side}: {len(piece.needle)} stitches"]

    def do_again(self, rest):
        args = [number_in_range(word, 1, 99) for word in rest.split(" ") if word]
        require(len(args) == 2 and None not in args)
        count, times = args
        piece = self.need_piece()
        done = len(piece.rows)
        if done < count:
            raise KnitError(f"only {done} rows")
        trial = piece.copy()
        for _ in range(times):
            for row in piece.rows[-count:]:
                trial.work_row(row.pattern)
        self.piece = trial
        return [f"rows {done + 1}-{len(trial.rows)}: {len(trial.needle)} stitches"]

    def do_chart(self, rest):
        require(not rest)
        return self.need_piece().chart()

    def do_yarn(self, rest):
        require(not rest)
        usage = self.need_piece().usage
        return [f"{yarn} {usage[yarn]}" for yarn in sorted(usage) if usage[yarn]]


def run(text):
    workshop = Workshop()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip(" ")
        if not line or line.startswith("#"):
            continue
        try:
            yield from workshop.execute(line)
        except KnitError as error:
            yield f"line {number}: {error}"


def main():
    sys.setrecursionlimit(1_000_000)    # patterns may nest deeply
    sys.stdin.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
