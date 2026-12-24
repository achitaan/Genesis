"""Check, draw and rewrite knitting patterns read from standard input."""

import re
import sys
from collections import Counter
from dataclasses import dataclass

MAX_STITCHES = 200
MAX_ROWS = 500
MAX_AMOUNT = 999
MAX_WRITTEN_STITCHES = 60

NAME = re.compile(r"[a-z][a-z0-9]*")
TOKEN = re.compile(r"[a-z][a-z0-9]*|[0-9]+|[(),]")
AMOUNT_WORDS = ("to", "end", "last")


class KnitError(Exception):
    """An error for the user; `line` is set if it is not the command's own line."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.line = line


# ---------------------------------------------------------------- stitches


@dataclass(frozen=True)
class Stitch:
    word: str
    takes: int
    makes: int
    front: str
    back: str


STITCHES = {
    stitch.word: stitch
    for stitch in (
        Stitch("k", 1, 1, "|", "-"),
        Stitch("p", 1, 1, "-", "|"),
        Stitch("sl", 1, 1, "s", "s"),
        Stitch("yo", 0, 1, "o", "o"),
        Stitch("m1", 0, 1, "+", "+"),
        Stitch("k2tog", 2, 1, "/", "\\"),
        Stitch("ssk", 2, 1, "\\", "/"),
        Stitch("sk2p", 3, 1, "A", "A"),
        Stitch("kfb", 1, 2, "|-", "-|"),
        Stitch("bo", 1, 0, "=", "="),
        Stitch("c4f", 4, 4, "<<<<", "<<<<"),
        Stitch("c4b", 4, 4, ">>>>", ">>>>"),
        Stitch("c6f", 6, 6, "<<<<<<", "<<<<<<"),
        Stitch("c6b", 6, 6, ">>>>>>", ">>>>>>"),
    )
}


# ---------------------------------------------------------------- ITEMS


@dataclass(frozen=True, eq=False)
class Item:
    """A stitch or a group (tuple of items) and how often it is done.

    If `until` is not None the item is repeated until that many stitches are
    left; otherwise it is done `times` times.
    """

    body: object
    times: int = 1
    until: int | None = None


@dataclass(frozen=True)
class Token:
    text: str
    column: int

    @property
    def is_word(self):
        return self.text[0].isalpha()

    @property
    def is_number(self):
        return self.text[0].isdigit()


def tokenize(text, start):
    """Cut text[start:] into tokens; return them and the column of the line's end."""
    text = text.rstrip(" ")
    tokens = []
    position = start
    while position < len(text):
        if text[position] == " ":
            position += 1
            continue
        match = TOKEN.match(text, position)
        if not match:
            raise KnitError(
                f"column {position + 1}: unexpected character {text[position]}"
            )
        tokens.append(Token(match.group(), position + 1))
        position = match.end()
    return tokens, len(text) + 1


class ItemsParser:
    """Recursive descent parser for ITEMS.

    Unknown words and bad numbers are collected during parsing, because syntax
    errors anywhere in the line go before them.
    """

    def __init__(self, text, start, motifs):
        self.tokens, self.end_column = tokenize(text, start)
        self.position = 0
        self.motifs = motifs
        self.errors = []

    def parse(self):
        items = self.items()
        if self.position < len(self.tokens):
            self.unexpected()
        if self.errors:
            raise KnitError(self.errors[0])
        return items

    def peek(self):
        if self.position < len(self.tokens):
            return self.tokens[self.position]
        return None

    def unexpected(self):
        token = self.peek()
        if token is None:
            raise KnitError(f"column {self.end_column}: unexpected end of line")
        raise KnitError(f"column {token.column}: unexpected {token.text}")

    def accept(self, text):
        token = self.peek()
        if token is None or token.text != text:
            return False
        self.position += 1
        return True

    def expect(self, text):
        if not self.accept(text):
            self.unexpected()

    def items(self):
        items = [self.item()]
        while self.accept(","):
            items.append(self.item())
        return tuple(items)

    def item(self):
        if self.accept("("):
            body = self.items()
            self.expect(")")
        else:
            body = self.word()
        if self.accept("to"):
            if self.accept("end"):
                return Item(body, until=0)
            self.expect("last")
            return Item(body, until=self.number())
        token = self.peek()
        if token is not None and token.is_number:
            return Item(body, times=self.number())
        return Item(body)

    def word(self):
        token = self.peek()
        if token is None or not token.is_word or token.text in AMOUNT_WORDS:
            self.unexpected()
        self.position += 1
        body = STITCHES.get(token.text) or self.motifs.get(token.text)
        if body is None:
            self.errors.append(f"column {token.column}: unknown stitch {token.text}")
        return body

    def number(self):
        token = self.peek()
        if token is None or not token.is_number:
            self.unexpected()
        self.position += 1
        value = int(token.text)
        if not 1 <= value <= MAX_AMOUNT:
            self.errors.append(f"column {token.column}: {token.text} is out of range")
        return value


# ---------------------------------------------------------------- knitting


class RowWork:
    """Works one row on a needle; afterwards holds the stitches and what they made."""

    def __init__(self, items, needle):
        if needle == 0:
            raise KnitError("the needle is empty")
        self.left = needle
        self.made = 0
        self.stitches = []
        # (group, stitches left) pairs known to do nothing; without them
        # nested groups of finished "to end" items could take forever.
        self._idle = set()
        self._work_body(items)
        if self.left:
            raise KnitError(f"{self.left} stitches not worked")

    def _work_body(self, body):
        if isinstance(body, Stitch):
            self._work_stitch(body)
            return
        state = (id(body), self.left)
        if state in self._idle:
            return
        before = len(self.stitches)
        for item in body:
            if item.until is None:
                self._repeat(item.body, item.times)
            else:
                self._repeat_until(item.body, item.until)
        if len(self.stitches) == before:
            self._idle.add(state)

    def _repeat(self, body, times):
        for _ in range(times):
            before = len(self.stitches)
            self._work_body(body)
            if len(self.stitches) == before:
                return  # nothing happened, so nothing will the next time

    def _repeat_until(self, body, until):
        while self.left != until:
            before = self.left
            if before > until:
                self._work_body(body)
            if self.left == before:
                raise KnitError(f"cannot stop with {until} left")

    def _work_stitch(self, stitch):
        if stitch.takes > self.left:
            raise KnitError(f"{stitch.word} needs {stitch.takes}, {self.left} left")
        self.left -= stitch.takes
        self.made += stitch.makes
        if self.made > MAX_STITCHES:
            raise KnitError(f"more than {MAX_STITCHES} stitches")
        self.stitches.append(stitch)


@dataclass
class Pattern:
    name: str
    kind: str
    cast: int
    rows: list

    def knit(self):
        """Work all rows and return their RowWorks."""
        works = []
        needle = self.cast
        for number, items in enumerate(self.rows, 1):
            try:
                work = RowWork(items, needle)
            except KnitError as error:
                raise KnitError(f"row {number}: {error}") from None
            works.append(work)
            needle = work.made
        return works

    def fitting_casts(self):
        """All numbers of stitches to cast on with which the pattern works."""
        made = {}  # (row, needle) -> stitches made, None for a failure
        needles = {cast: cast for cast in range(1, MAX_STITCHES + 1)}
        for items in self.rows:
            following = {}
            for cast, needle in needles.items():
                key = (id(items), needle)
                if key not in made:
                    try:
                        made[key] = RowWork(items, needle).made
                    except KnitError:
                        made[key] = None
                if made[key] is not None:
                    following[cast] = made[key]
            needles = following
        return list(needles)

    def pictures(self):
        """The rows as seen from the front, row 1 first."""
        pictures = []
        for number, work in enumerate(self.knit(), 1):
            if self.kind == "flat" and number % 2 == 0:
                pictures.append("".join(stitch.back for stitch in work.stitches))
            else:
                worked = "".join(stitch.front for stitch in work.stitches)
                pictures.append(worked[::-1])
        return pictures


# ---------------------------------------------------------------- rewriting


def shortest_items(words):
    """The shortest, then first in ASCII order, ITEMS text for these stitches."""

    def rank(text):
        return len(text), text

    def one_item(start, end):
        """The best single ITEM for words[start:end], or None."""
        length = end - start
        if length == 1:
            return words[start]
        texts = []
        for period in range(1, length // 2 + 1):
            if length % period:
                continue
            if words[start : end - period] != words[start + period : end]:
                continue
            if period == 1:
                texts.append(f"{words[start]} {length}")
            else:
                group = best[start, start + period]
                texts.append(f"( {group} ) {length // period}")
        return min(texts, key=rank, default=None)

    best = {}  # (start, end) -> best ITEMS for words[start:end]
    first = {}  # (start, end) -> best single ITEM, where there is one
    for length in range(1, len(words) + 1):
        for start in range(len(words) - length + 1):
            end = start + length
            texts = [
                f"{first[start, middle]}, {best[middle, end]}"
                for middle in range(start + 1, end)
                if (start, middle) in first
            ]
            item = one_item(start, end)
            if item is not None:
                first[start, end] = item
                texts.append(item)
            best[start, end] = min(texts, key=rank)
    return best[0, len(words)]


def format_ranges(numbers):
    """Write ascending numbers as "3, 8-12"."""
    ranges = []
    for number in numbers:
        if ranges and ranges[-1][1] == number - 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ", ".join(
        str(low) if low == high else f"{low}-{high}" for low, high in ranges
    )


# ---------------------------------------------------------------- input


@dataclass(frozen=True)
class Line:
    number: int
    text: str

    @property
    def fields(self):
        return self.text.split()

    def after_fields(self, count):
        """Index in the text just behind the first `count` fields."""
        return re.match(r"(?: *[^ ]+){%d}" % count, self.text).end()


def significant_lines(text):
    for number, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            yield Line(number, line.rstrip())


def parse_number(field, low, high):
    if not re.fullmatch("[0-9]+", field) or not low <= int(field) <= high:
        raise KnitError(f"bad number {field}")
    return int(field)


class PatternReader:
    """Builds a pattern from the lines of its block."""

    FIELD_COUNTS = {"cast": 2, "again": 3}

    def __init__(self, name, kind, motifs):
        self.name = name
        self.kind = kind
        self.motifs = motifs
        self.cast = None
        self.rows = []

    def read(self, lines):
        for line in lines:
            try:
                self._read_line(line)
            except KnitError as error:
                raise KnitError(str(error), line.number) from None
        if not self.rows:
            raise KnitError(f"pattern {self.name} has no rows")
        return Pattern(self.name, self.kind, self.cast, self.rows)

    def _read_line(self, line):
        fields = line.fields
        word = fields[0]
        if word != "row" and self.FIELD_COUNTS.get(word) != len(fields):
            raise KnitError("malformed line")
        if (word == "cast") != (self.cast is None):
            raise KnitError("cast comes first and only once")
        if word == "cast":
            self.cast = parse_number(fields[1], 1, MAX_STITCHES)
        elif word == "row":
            parser = ItemsParser(line.text, line.after_fields(1), self.motifs)
            self._add_rows([parser.parse()])
        else:
            self._again(*(parse_number(field, 1, 999) for field in fields[1:]))

    def _again(self, count, times):
        if count > len(self.rows):
            raise KnitError(f"only {len(self.rows)} rows so far")
        if self.kind == "flat" and count % 2:
            raise KnitError(f"{count} rows end on the wrong side")
        self._add_rows(self.rows[-count:] * times)

    def _add_rows(self, rows):
        if len(self.rows) + len(rows) > MAX_ROWS:
            raise KnitError(f"more than {MAX_ROWS} rows")
        self.rows += rows


# ---------------------------------------------------------------- commands


class Workshop:
    """All motifs and patterns, and the commands that use them."""

    def __init__(self):
        self.motifs = {}
        self.patterns = {}
        # command -> (method, number of fields after the command)
        self.commands = {
            "list": (self.list_patterns, 0),
            "knit": (self.knit, 1),
            "chart": (self.chart, 1),
            "count": (self.count, 1),
            "write": (self.write, 2),
            "compare": (self.compare, 2),
            "fits": (self.fits, 1),
        }

    def run(self, text):
        """Execute the whole input and yield the lines of the output."""
        lines = significant_lines(text)
        for line in lines:
            try:
                yield from self._execute(line, lines)
            except KnitError as error:
                yield f"line {error.line or line.number}: {error}"

    def _execute(self, line, following):
        word, *arguments = line.fields
        if word == "pattern":
            self._define_pattern(arguments, following)
            return []
        if word == "motif":
            self._define_motif(line)
            return []
        if word not in self.commands:
            raise KnitError(f"unknown command {word}")
        method, count = self.commands[word]
        if len(arguments) != count:
            raise KnitError("wrong number of fields")
        return method(*arguments)

    def _define_motif(self, line):
        fields = line.fields
        if len(fields) < 3 or fields[2] != "=":
            raise KnitError("wrong number of fields")
        name = fields[1]
        if not NAME.fullmatch(name) or name in STITCHES or name in AMOUNT_WORDS:
            raise KnitError(f"bad name {name}")
        if name in self.motifs:
            raise KnitError(f"motif {name} already exists")
        parser = ItemsParser(line.text, line.after_fields(3), self.motifs)
        self.motifs[name] = parser.parse()

    def _define_pattern(self, header, following):
        block = []
        ended = False
        for line in following:
            if line.fields == ["end"]:
                ended = True
                break
            block.append(line)
        if (
            len(header) != 2
            or not NAME.fullmatch(header[0])
            or header[1] not in ("flat", "round")
        ):
            raise KnitError("bad header")
        if not ended:
            raise KnitError("missing end")
        name, kind = header
        if name in self.patterns:
            raise KnitError(f"pattern {name} already exists")
        self.patterns[name] = PatternReader(name, kind, self.motifs).read(block)

    def _pattern(self, name):
        if name not in self.patterns:
            raise KnitError(f"unknown pattern {name}")
        return self.patterns[name]

    def list_patterns(self):
        if not self.patterns:
            return ["no patterns"]
        return [
            f"{pattern.name}: {pattern.kind}, cast {pattern.cast}, "
            f"{len(pattern.rows)} rows"
            for pattern in self.patterns.values()
        ]

    def knit(self, name):
        works = self._pattern(name).knit()
        worked = sum(len(work.stitches) for work in works)
        needles = [work.made for work in works]
        widest = max(needles)
        return [
            f"{name}: {len(works)} rows, {worked} stitches worked, "
            f"{needles[-1]} on the needle, "
            f"widest after row {needles.index(widest) + 1} with {widest}"
        ]

    def chart(self, name):
        pictures = self._pattern(name).pictures()
        width = len(str(len(pictures)))
        rows = [
            f"{number:>{width}} {picture}" for number, picture in enumerate(pictures, 1)
        ]
        return rows[::-1]

    def count(self, name):
        works = self._pattern(name).knit()
        counts = Counter(stitch.word for work in works for stitch in work.stitches)
        return [", ".join(f"{word} {counts[word]}" for word in STITCHES if counts[word])]

    def write(self, name, row_field):
        number = parse_number(row_field, 1, MAX_ROWS)
        works = self._pattern(name).knit()
        if number > len(works):
            raise KnitError(f"only {len(works)} rows")
        words = [stitch.word for stitch in works[number - 1].stitches]
        if len(words) > MAX_WRITTEN_STITCHES:
            raise KnitError(f"row {number} is too long")
        return [f"row {number}: {shortest_items(words)}"]

    def compare(self, first_name, second_name):
        patterns = [self._pattern(name) for name in (first_name, second_name)]
        first, second = (pattern.pictures() for pattern in patterns)
        for number, (one, other) in enumerate(zip(first, second), 1):
            if len(one) != len(other):
                return [f"row {number} is {len(one)} and {len(other)} wide"]
            for column, (x, y) in enumerate(zip(one, other), 1):
                if x != y:
                    return [f"row {number} differs at {column}: {x} and {y}"]
        if len(first) != len(second):
            return [f"{len(first)} and {len(second)} rows"]
        return ["same cloth"]

    def fits(self, name):
        casts = self._pattern(name).fitting_casts()
        return [f"{name} fits {format_ranges(casts) or 'nothing'}"]


def main():
    # Motifs may be nested as deeply as there are lines in the input.
    sys.setrecursionlimit(1_000_000)
    for line in Workshop().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
