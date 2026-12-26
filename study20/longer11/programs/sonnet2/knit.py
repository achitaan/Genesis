"""Check, draw and rewrite knitting patterns (reads commands from stdin)."""

import re
import sys
from typing import NamedTuple

MAX_ROWS = 500
MAX_STITCHES = 200
MAX_WRITE_STITCHES = 60


class Stitch(NamedTuple):
    takes: int
    makes: int
    front: str
    back: str


# The order of this table is the order used by "count".
STITCHES = {
    "k": Stitch(1, 1, "|", "-"),
    "p": Stitch(1, 1, "-", "|"),
    "sl": Stitch(1, 1, "s", "s"),
    "yo": Stitch(0, 1, "o", "o"),
    "m1": Stitch(0, 1, "+", "+"),
    "k2tog": Stitch(2, 1, "/", "\\"),
    "ssk": Stitch(2, 1, "\\", "/"),
    "sk2p": Stitch(3, 1, "A", "A"),
    "kfb": Stitch(1, 2, "|-", "-|"),
    "bo": Stitch(1, 0, "=", "="),
    "c4f": Stitch(4, 4, "<<<<", "<<<<"),
    "c4b": Stitch(4, 4, ">>>>", ">>>>"),
    "c6f": Stitch(6, 6, "<<<<<<", "<<<<<<"),
    "c6b": Stitch(6, 6, ">>>>>>", ">>>>>>"),
}
RESERVED = ("to", "end", "last")
NAME_RE = re.compile(r"[a-z][a-z0-9]*")
TOKEN_RE = re.compile(r"(?P<word>[a-z][a-z0-9]*)|(?P<number>[0-9]+)|(?P<sign>[(),])|(?P<bad>[^ ])")


class CommandError(Exception):
    """An error message to print for the current line."""


# ---------------------------------------------------------------- parsing

class Token(NamedTuple):
    kind: str
    text: str
    column: int


class Group:
    """A sequence of items; also what a motif stands for."""

    def __init__(self, items):
        self.items = items


class Item(NamedTuple):
    body: object          # stitch name (str) or Group
    times: object = None  # int for a NUMBER amount
    until: object = None  # int for "to end" (0) or "to last N"


def tokenize(line, start):
    tokens = []
    for match in TOKEN_RE.finditer(line, start):
        if match.lastgroup == "bad":
            raise CommandError(f"column {match.start() + 1}: unexpected character {match.group()}")
        tokens.append(Token(match.lastgroup, match.group(), match.start() + 1))
    return tokens


class ItemsParser:
    """Parses ITEMS from line[start:]; semantic errors are reported after syntax errors."""

    def __init__(self, line, start, motifs):
        self.tokens = tokenize(line, start)
        self.position = 0
        self.end_column = len(line.rstrip()) + 1
        self.motifs = motifs
        self.semantic_errors = []

    def parse(self):
        group = self._items()
        if self._peek() is not None:
            self._fail()
        if self.semantic_errors:
            raise CommandError(min(self.semantic_errors)[1])
        return group

    def _peek(self):
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def _fail(self):
        token = self._peek()
        if token is None:
            raise CommandError(f"column {self.end_column}: unexpected end of line")
        raise CommandError(f"column {token.column}: unexpected {token.text}")

    def _take(self, text):
        token = self._peek()
        if token is not None and token.text == text:
            self.position += 1
            return True
        return False

    def _items(self):
        items = [self._item()]
        while self._take(","):
            items.append(self._item())
        return Group(items)

    def _item(self):
        token = self._peek()
        if self._take("("):
            body = self._items()
            if not self._take(")"):
                self._fail()
        elif token is not None and token.kind == "word" and token.text not in RESERVED:
            self.position += 1
            body = self._word(token)
        else:
            self._fail()
        return self._amount(body)

    def _word(self, token):
        if token.text in STITCHES:
            return token.text
        if token.text in self.motifs:
            return self.motifs[token.text]
        self.semantic_errors.append((token.column, f"column {token.column}: unknown stitch {token.text}"))
        return token.text

    def _amount(self, body):
        token = self._peek()
        if token is not None and token.kind == "number":
            return Item(body, times=self._number())
        if not self._take("to"):
            return Item(body)
        if self._take("end"):
            return Item(body, until=0)
        if not self._take("last"):
            self._fail()
        return Item(body, until=self._number())

    def _number(self):
        token = self._peek()
        if token is None or token.kind != "number":
            self._fail()
        self.position += 1
        value = int(token.text)
        if not 1 <= value <= 999:
            message = f"column {token.column}: {token.text} is out of range"
            self.semantic_errors.append((token.column, message))
        return value


# ---------------------------------------------------------------- knitting

class RowWorker:
    """Works one row on a needle holding `count` stitches."""

    def __init__(self, count):
        self.left = count
        self.made = 0
        self.stitches = []
        self._idle = set()  # (group, left) pairs known to work nothing

    def work(self, group):
        key = (group, self.left)
        if key in self._idle:
            return
        before = len(self.stitches)
        for item in group.items:
            self._work_item(item)
        if len(self.stitches) == before:
            self._idle.add(key)

    def _work_once(self, body):
        if isinstance(body, Group):
            self.work(body)
            return
        stitch = STITCHES[body]
        if self.left < stitch.takes:
            raise CommandError(f"{body} needs {stitch.takes}, {self.left} left")
        self.left -= stitch.takes
        self.made += stitch.makes
        if self.made > MAX_STITCHES:
            raise CommandError(f"more than {MAX_STITCHES} stitches")
        self.stitches.append(body)

    def _work_item(self, item):
        if item.until is None:
            for _ in range(1 if item.times is None else item.times):
                before = len(self.stitches)
                self._work_once(item.body)
                if len(self.stitches) == before:
                    break  # nothing happened, so repeating changes nothing
            return
        error = f"cannot stop with {item.until} left"
        while self.left != item.until:
            if self.left < item.until:
                raise CommandError(error)
            before = self.left
            self._work_once(item.body)
            if self.left == before:
                raise CommandError(error)


class Pattern:
    def __init__(self, name, kind, cast, rows):
        self.name = name
        self.kind = kind
        self.cast = cast
        self.rows = rows  # list of Group
        self._knitted = None
        self._fitting = None
        self._row_cache = {}

    def _work_row(self, row, count):
        """Return (made, stitches, error) for one row group."""
        key = (row, count)
        if key not in self._row_cache:
            worker = RowWorker(count)
            try:
                if count == 0:
                    raise CommandError("the needle is empty")
                worker.work(row)
                if worker.left:
                    raise CommandError(f"{worker.left} stitches not worked")
                self._row_cache[key] = (worker.made, tuple(worker.stitches), None)
            except CommandError as error:
                self._row_cache[key] = (0, (), str(error))
        return self._row_cache[key]

    def _knit_from(self, cast):
        """Return a list of (made, stitches) per row, or raise CommandError."""
        count = cast
        result = []
        for number, row in enumerate(self.rows, 1):
            count, stitches, error = self._work_row(row, count)
            if error:
                raise CommandError(f"row {number}: {error}")
            result.append((count, stitches))
        return result

    def knit(self):
        if self._knitted is None:
            self._knitted = self._knit_from(self.cast)
        return self._knitted

    def pictures(self):
        return [self._picture(number, stitches) for number, (_, stitches) in enumerate(self.knit(), 1)]

    def _picture(self, number, stitches):
        on_back = self.kind == "flat" and number % 2 == 0
        if on_back:
            return "".join(STITCHES[s].back for s in stitches)
        return "".join(STITCHES[s].front for s in stitches)[::-1]

    def fitting_casts(self):
        if self._fitting is None:
            self._fitting = []
            for cast in range(1, 201):
                try:
                    self._knit_from(cast)
                except CommandError:
                    continue
                self._fitting.append(cast)
        return self._fitting


def shortest_items(stitches):
    """The shortest (then ASCII-first) ITEMS text working exactly these stitches."""
    size = len(stitches)
    best = {}

    def better(current, candidate):
        if current is None or (len(candidate), candidate) < (len(current), current):
            return candidate
        return current

    for length in range(1, size + 1):
        for start in range(size - length + 1):
            end = start + length
            text = stitches[start] if length == 1 else None
            for middle in range(start + 1, end):
                text = better(text, f"{best[start, middle]}, {best[middle, end]}")
            for period in range(1, length // 2 + 1):
                if length % period or stitches[start:end - period] != stitches[start + period:end]:
                    continue
                unit = stitches[start] if period == 1 else f"( {best[start, start + period]} )"
                text = better(text, f"{unit} {length // period}")
            best[start, end] = text
    return best[0, size]


def format_ranges(numbers):
    ranges = []
    for number in numbers:
        if ranges and ranges[-1][1] == number - 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)


# ---------------------------------------------------------------- program

class Workshop:
    """Holds motifs and patterns and runs the input line by line."""

    # command name -> number of words on the line
    ARITY = {"list": 1, "knit": 2, "chart": 2, "count": 2, "write": 3, "compare": 3, "fits": 2}

    def __init__(self):
        self.motifs = {}
        self.patterns = {}
        self.output = []
        self._written = {}

    def run(self, lines):
        numbered = iter(
            (number, line) for number, line in enumerate(lines, 1)
            if line.strip() and not line.strip().startswith("#")
        )
        for number, line in numbered:
            words = line.split()
            try:
                if words[0] == "pattern":
                    self._read_block(number, words, numbered)
                elif words[0] == "motif":
                    self._define_motif(line, words)
                else:
                    self._command(words)
            except CommandError as error:
                self._report(number, error)
        return self.output

    def _report(self, number, error):
        self.output.append(f"line {number}: {error}")

    def _define_motif(self, line, words):
        if len(words) < 3 or words[2] != "=":
            raise CommandError("wrong number of fields")
        name = words[1]
        if not NAME_RE.fullmatch(name) or name in STITCHES or name in RESERVED:
            raise CommandError(f"bad name {name}")
        if name in self.motifs:
            raise CommandError(f"motif {name} already exists")
        start = re.match(r" *motif +[^ ]+ +=", line).end()
        self.motifs[name] = ItemsParser(line, start, self.motifs).parse()

    def _read_block(self, header_number, header, numbered):
        body, closed = [], False
        for number, line in numbered:
            if line.split() == ["end"]:
                closed = True
                break
            body.append((number, line))
        if len(header) != 3 or not NAME_RE.fullmatch(header[1]) or header[2] not in ("flat", "round"):
            raise CommandError("bad header")
        if not closed:
            raise CommandError("missing end")
        _, name, kind = header
        if name in self.patterns:
            raise CommandError(f"pattern {name} already exists")

        cast, rows, interned = None, [], {}
        for index, (number, line) in enumerate(body):
            try:
                cast = self._block_line(line, index == 0, kind, cast, rows, interned)
            except CommandError as error:
                self._report(number, error)
                return
        if not rows:
            raise CommandError(f"pattern {name} has no rows")
        self.patterns[name] = Pattern(name, kind, cast, rows)

    def _block_line(self, line, is_first, kind, cast, rows, interned):
        """Apply one line of a block to `rows`; return the cast number."""
        words = line.split()
        keyword, fields = words[0], words[1:]
        expected = {"cast": 1, "row": None, "again": 2}
        if keyword not in expected or expected[keyword] not in (None, len(fields)):
            raise CommandError("malformed line")
        if is_first != (keyword == "cast"):
            raise CommandError("cast comes first and only once")
        if keyword == "cast":
            return parse_number(fields[0], 1, MAX_STITCHES)
        if keyword == "row":
            start = re.match(r" *row", line).end()
            row = ItemsParser(line, start, self.motifs).parse()
            # Identical row texts share one object, and so one cache entry.
            row = interned.setdefault(line[start:].strip(), row)
            added = [row]
        else:
            count, times = (parse_number(field, 1, 999) for field in fields)
            if count > len(rows):
                raise CommandError(f"only {len(rows)} rows so far")
            if kind == "flat" and count % 2:
                raise CommandError(f"{count} rows end on the wrong side")
            added = rows[-count:] * times
        if len(rows) + len(added) > MAX_ROWS:
            raise CommandError(f"more than {MAX_ROWS} rows")
        rows.extend(added)
        return cast

    def _command(self, words):
        command = words[0]
        if command not in self.ARITY:
            raise CommandError(f"unknown command {command}")
        if len(words) != self.ARITY[command]:
            raise CommandError("wrong number of fields")
        row_number = parse_number(words[2], 1, MAX_ROWS) if command == "write" else None
        if command == "list":
            self._list()
            return
        names = words[1:2] if command == "write" else words[1:]
        for name in names:
            if name not in self.patterns:
                raise CommandError(f"unknown pattern {name}")
        patterns = [self.patterns[name] for name in names]
        if command == "write":
            self.output.append(self._write(patterns[0], row_number))
        else:
            getattr(self, "_" + command)(*patterns)

    def _list(self):
        for p in self.patterns.values():
            self.output.append(f"{p.name}: {p.kind}, cast {p.cast}, {len(p.rows)} rows")
        if not self.patterns:
            self.output.append("no patterns")

    def _knit(self, pattern):
        rows = pattern.knit()
        counts = [made for made, _ in rows]
        widest = max(counts)
        worked = sum(len(stitches) for _, stitches in rows)
        self.output.append(
            f"{pattern.name}: {len(rows)} rows, {worked} stitches worked, {counts[-1]} on the needle, "
            f"widest after row {counts.index(widest) + 1} with {widest}")

    def _chart(self, pattern):
        pictures = pattern.pictures()
        width = len(str(len(pictures)))
        for number in range(len(pictures), 0, -1):
            self.output.append(f"{number:>{width}} {pictures[number - 1]}")

    def _count(self, pattern):
        totals = dict.fromkeys(STITCHES, 0)
        for _, stitches in pattern.knit():
            for stitch in stitches:
                totals[stitch] += 1
        self.output.append(", ".join(f"{name} {n}" for name, n in totals.items() if n))

    def _write(self, pattern, number):
        rows = pattern.knit()
        if number > len(rows):
            raise CommandError(f"only {len(rows)} rows")
        stitches = rows[number - 1][1]
        if len(stitches) > MAX_WRITE_STITCHES:
            raise CommandError(f"row {number} is too long")
        if stitches not in self._written:
            self._written[stitches] = shortest_items(stitches)
        return f"row {number}: {self._written[stitches]}"

    def _compare(self, first, second):
        ours, theirs = first.pictures(), second.pictures()
        for number, (a, b) in enumerate(zip(ours, theirs), 1):
            if a == b:
                continue
            if len(a) != len(b):
                self.output.append(f"row {number} is {len(a)} and {len(b)} wide")
                return
            column = next(i for i in range(len(a)) if a[i] != b[i])
            self.output.append(f"row {number} differs at {column + 1}: {a[column]} and {b[column]}")
            return
        if len(ours) == len(theirs):
            self.output.append("same cloth")
        else:
            self.output.append(f"{len(ours)} and {len(theirs)} rows")

    def _fits(self, pattern):
        casts = pattern.fitting_casts()
        self.output.append(f"{pattern.name} fits {format_ranges(casts) or 'nothing'}")


def parse_number(field, low, high):
    if re.fullmatch(r"[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    raise CommandError(f"bad number {field}")


def main():
    # Motifs may refer to motifs without limit, so nesting can be deep.
    sys.setrecursionlimit(100_000)
    for line in Workshop().run(sys.stdin.read().split("\n")):
        print(line)


if __name__ == "__main__":
    main()
