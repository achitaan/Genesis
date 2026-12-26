#!/usr/bin/env python3
"""Check, draw and rewrite knitting patterns read from standard input."""
import re
import sys
from collections import Counter
from dataclasses import dataclass

MAX_NEEDLE = 200
MAX_ROWS = 500
MAX_WRITE_STITCHES = 60
RESERVED_WORDS = ("to", "end", "last")

NAME_RE = re.compile(r"[a-z][a-z0-9]*")
TOKEN_RE = re.compile(r"[a-z][a-z0-9]*|[0-9]+|[(),]")


class CommandError(Exception):
    """A command or line failed; the message is printed with its line number."""


@dataclass(frozen=True)
class Stitch:
    name: str
    takes: int
    makes: int
    front: str
    back: str


STITCHES = {
    s.name: s
    for s in (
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


# ---------------------------------------------------------------- items

class Item:
    """One ITEM: a stitch or a group, with an optional amount.

    `times` is a repeat count, `until` the number of stitches to leave for a
    "to" amount; at most one of them is set.  `idle_at` is the only number of
    remaining stitches (if any) at which the item does nothing at all.  Such
    items are skipped, so that nested repeats of nothing cost no time.
    """

    def __init__(self, stitch=None, group=(), times=None, until=None):
        self.stitch = stitch
        self.group = group
        self.times = times
        self.until = until
        if until is not None:
            self.idle_at = until
        elif stitch is None:
            values = {child.idle_at for child in group}
            self.idle_at = values.pop() if len(values) == 1 else None
        else:
            self.idle_at = None


class ItemParser:
    """Recursive descent parser for ITEMS, starting at `start` in `line`."""

    def __init__(self, line, start, motifs):
        self.motifs = motifs
        self.tokens = []
        self.end_column = len(line.rstrip(" ")) + 1
        self.problem = None  # first non-syntax error
        pos = start
        while pos < len(line):
            if line[pos] == " ":
                pos += 1
                continue
            match = TOKEN_RE.match(line, pos)
            if not match:
                raise CommandError(
                    f"column {pos + 1}: unexpected character {line[pos]}")
            self.tokens.append((match.group(), pos + 1))
            pos = match.end()
        self.index = 0

    def parse(self):
        items = self._items()
        if self.index < len(self.tokens):
            self._fail()
        if self.problem:
            raise CommandError(self.problem)
        return items

    def _peek(self):
        if self.index < len(self.tokens):
            return self.tokens[self.index][0]
        return ""

    def _take(self):
        token = self.tokens[self.index]
        self.index += 1
        return token

    def _fail(self):
        if self.index >= len(self.tokens):
            raise CommandError(
                f"column {self.end_column}: unexpected end of line")
        text, column = self.tokens[self.index]
        raise CommandError(f"column {column}: unexpected {text}")

    def _expect(self, text):
        if self._peek() != text:
            self._fail()
        self._take()

    def _note(self, message):
        if self.problem is None:
            self.problem = message

    def _number(self):
        if not self._peek().isdigit():
            self._fail()
        text, column = self._take()
        value = int(text)
        if not 1 <= value <= 999:
            self._note(f"column {column}: {text} is out of range")
        return value

    def _items(self):
        items = [self._item()]
        while self._peek() == ",":
            self._take()
            items.append(self._item())
        return tuple(items)

    def _item(self):
        word = self._peek()
        stitch, group = None, ()
        if word == "(":
            self._take()
            group = self._items()
            self._expect(")")
        elif word[:1].isalpha() and word not in RESERVED_WORDS:
            _, column = self._take()
            if word in STITCHES:
                stitch = STITCHES[word]
            elif word in self.motifs:
                group = self.motifs[word]
            else:
                self._note(f"column {column}: unknown stitch {word}")
        else:
            self._fail()
        times, until = self._amount()
        return Item(stitch, group, times, until)

    def _amount(self):
        if self._peek().isdigit():
            return self._number(), None
        if self._peek() != "to":
            return None, None
        self._take()
        if self._peek() == "end":
            self._take()
            return None, 0
        self._expect("last")
        return None, self._number()


# ---------------------------------------------------------------- knitting

class RowWorker:
    """Works the items of one row on `count` stitches of the last row."""

    def __init__(self, count):
        self.left = count
        self.made = 0
        self.stitches = []

    def run(self, items):
        # Motifs can be nested arbitrarily deeply, so the recursion is kept on
        # an explicit stack of generators.
        stack = [self._sequence(items)]
        while stack:
            child = next(stack[-1], None)
            if child is None:
                stack.pop()
            else:
                stack.append(child)

    def _sequence(self, items):
        for item in items:
            if item.idle_at != self.left:
                yield self._item(item)

    def _item(self, item):
        if item.until is None:
            for _ in range(item.times or 1):
                yield self._once(item)
            return
        while True:
            if self.left < item.until:
                self._cannot_stop(item)
            if self.left == item.until:
                return
            before = self.left
            yield self._once(item)
            if self.left == before:
                self._cannot_stop(item)

    def _once(self, item):
        if item.stitch is None:
            yield from self._sequence(item.group)
        else:
            self._work(item.stitch)

    @staticmethod
    def _cannot_stop(item):
        raise CommandError(f"cannot stop with {item.until} left")

    def _work(self, stitch):
        if stitch.takes > self.left:
            raise CommandError(
                f"{stitch.name} needs {stitch.takes}, {self.left} left")
        self.left -= stitch.takes
        self.made += stitch.makes
        if self.made > MAX_NEEDLE:
            raise CommandError(f"more than {MAX_NEEDLE} stitches")
        self.stitches.append(stitch)


class Row:
    """The instructions of one row, with results cached per stitch count."""

    def __init__(self, items):
        self.items = items
        self._cache = {}

    def work(self, count):
        """Return (stitches worked, stitches made) or raise CommandError."""
        if count not in self._cache:
            self._cache[count] = self._work(count)
        result, error = self._cache[count]
        if error:
            raise CommandError(error)
        return result

    def _work(self, count):
        if count == 0:
            return None, "the needle is empty"
        worker = RowWorker(count)
        try:
            worker.run(self.items)
        except CommandError as error:
            return None, str(error)
        if worker.left:
            return None, f"{worker.left} stitches not worked"
        return (tuple(worker.stitches), worker.made), None


@dataclass
class Pattern:
    name: str
    kind: str
    cast: int
    rows: list

    def knit(self, cast=None):
        """Work all rows; return a list of (stitches, made) per row."""
        count = self.cast if cast is None else cast
        results = []
        for number, row in enumerate(self.rows, 1):
            try:
                stitches, count = row.work(count)
            except CommandError as error:
                raise CommandError(f"row {number}: {error}") from None
            results.append((stitches, count))
        return results

    def pictures(self, results):
        """The rows as seen from the front, first row first."""
        pictures = []
        for number, (stitches, _) in enumerate(results, 1):
            if self.kind == "flat" and number % 2 == 0:
                pictures.append("".join(s.back for s in stitches))
            else:
                pictures.append("".join(s.front for s in stitches)[::-1])
        return pictures


def shortest_text(names):
    """The shortest ITEMS text (then ASCII first) working exactly `names`."""
    size = len(names)
    best = {}

    def better(a, b):
        return b is None or (len(a), a) < (len(b), b)

    for length in range(1, size + 1):
        for start in range(size - length + 1):
            end = start + length
            choice = names[start] if length == 1 else None
            for period in range(1, length):
                if length % period:
                    continue
                if names[start + period:end] != names[start:end - period]:
                    continue
                repeats = length // period
                if period == 1:
                    text = f"{names[start]} {repeats}"
                else:
                    text = f"( {best[start, start + period]} ) {repeats}"
                if better(text, choice):
                    choice = text
            for middle in range(start + 1, end):
                text = f"{best[start, middle]}, {best[middle, end]}"
                if better(text, choice):
                    choice = text
            best[start, end] = choice
    return best[0, size]


# ---------------------------------------------------------------- commands

class Knitter:
    """Holds the motifs and patterns and carries out the input lines."""

    BLOCK_WORDS = {"cast": 2, "row": None, "again": 3}

    def __init__(self, lines):
        self.lines = [
            (number, line) for number, line in enumerate(lines, 1)
            if line.strip(" ") and not line.lstrip(" ").startswith("#")
        ]
        self.position = 0
        self.motifs = {}
        self.patterns = {}
        # command -> (number of fields including the command, handler)
        self.commands = {
            "list": (1, self.do_list),
            "knit": (2, self.do_knit),
            "chart": (2, self.do_chart),
            "count": (2, self.do_count),
            "write": (3, self.do_write),
            "compare": (3, self.do_compare),
            "fits": (2, self.do_fits),
        }

    def run(self):
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            words = line.split()
            try:
                if words[0] == "motif":
                    self.define_motif(line, words)
                elif words[0] == "pattern":
                    self.define_pattern(number, words)
                else:
                    self.command(words)
            except CommandError as error:
                print(f"line {number}: {error}")

    def define_motif(self, line, words):
        if len(words) < 3 or words[2] != "=":
            raise CommandError("wrong number of fields")
        name = words[1]
        if (not NAME_RE.fullmatch(name) or name in STITCHES
                or name in RESERVED_WORDS):
            raise CommandError(f"bad name {name}")
        if name in self.motifs:
            raise CommandError(f"motif {name} already exists")
        start = re.match(r" *motif +[^ ]+ +=", line).end()
        self.motifs[name] = ItemParser(line, start, self.motifs).parse()

    def _take_block(self):
        """Consume lines up to "end"; return (lines, whether "end" was found)."""
        block = []
        while self.position < len(self.lines):
            number, line = self.lines[self.position]
            self.position += 1
            if line.split() == ["end"]:
                return block, True
            block.append((number, line))
        return block, False

    def define_pattern(self, header_number, words):
        block, ended = self._take_block()
        if (len(words) != 3 or not NAME_RE.fullmatch(words[1])
                or words[2] not in ("flat", "round")):
            raise CommandError("bad header")
        if not ended:
            raise CommandError("missing end")
        name, kind = words[1], words[2]
        if name in self.patterns:
            raise CommandError(f"pattern {name} already exists")
        pattern = Pattern(name, kind, 0, [])
        for index, (number, line) in enumerate(block):
            try:
                self._pattern_line(pattern, line, index == 0)
            except CommandError as error:
                print(f"line {number}: {error}")
                return
        if not pattern.rows:
            raise CommandError(f"pattern {name} has no rows")
        self.patterns[name] = pattern

    def _pattern_line(self, pattern, line, is_first):
        words = line.split()
        keyword = words[0]
        if (keyword not in self.BLOCK_WORDS
                or self.BLOCK_WORDS[keyword] not in (None, len(words))):
            raise CommandError("malformed line")
        if (keyword == "cast") != is_first:
            raise CommandError("cast comes first and only once")
        if keyword == "cast":
            pattern.cast = parse_number(words[1], 1, MAX_NEEDLE)
        elif keyword == "row":
            start = line.index("row") + len("row")
            items = ItemParser(line, start, self.motifs).parse()
            self._check_length(len(pattern.rows) + 1)
            pattern.rows.append(Row(items))
        else:
            last = parse_number(words[1], 1, 999)
            times = parse_number(words[2], 1, 999)
            if last > len(pattern.rows):
                raise CommandError(f"only {len(pattern.rows)} rows so far")
            if pattern.kind == "flat" and last % 2:
                raise CommandError(f"{last} rows end on the wrong side")
            self._check_length(len(pattern.rows) + last * times)
            pattern.rows.extend(pattern.rows[-last:] * times)

    @staticmethod
    def _check_length(length):
        if length > MAX_ROWS:
            raise CommandError(f"more than {MAX_ROWS} rows")

    def command(self, words):
        if words[0] not in self.commands:
            raise CommandError(f"unknown command {words[0]}")
        fields, handler = self.commands[words[0]]
        if len(words) != fields:
            raise CommandError("wrong number of fields")
        handler(*words[1:])

    def _pattern(self, name):
        if name not in self.patterns:
            raise CommandError(f"unknown pattern {name}")
        return self.patterns[name]

    def do_list(self):
        for p in self.patterns.values():
            print(f"{p.name}: {p.kind}, cast {p.cast}, {len(p.rows)} rows")
        if not self.patterns:
            print("no patterns")

    def do_knit(self, name):
        results = self._pattern(name).knit()
        worked = sum(len(stitches) for stitches, _ in results)
        widths = [made for _, made in results]
        widest = max(widths)
        print(f"{name}: {len(results)} rows, {worked} stitches worked, "
              f"{widths[-1]} on the needle, widest after row "
              f"{widths.index(widest) + 1} with {widest}")

    def do_chart(self, name):
        pattern = self._pattern(name)
        pictures = pattern.pictures(pattern.knit())
        width = len(str(len(pictures)))
        for number in range(len(pictures), 0, -1):
            print(f"{number:>{width}} {pictures[number - 1]}")

    def do_count(self, name):
        totals = Counter(
            stitch.name
            for stitches, _ in self._pattern(name).knit()
            for stitch in stitches)
        print(", ".join(f"{n} {totals[n]}" for n in STITCHES if totals[n]))

    def do_write(self, name, row_field):
        row = parse_number(row_field, 1, MAX_ROWS)
        results = self._pattern(name).knit()
        if row > len(results):
            raise CommandError(f"only {len(results)} rows")
        stitches = results[row - 1][0]
        if len(stitches) > MAX_WRITE_STITCHES:
            raise CommandError(f"row {row} is too long")
        print(f"row {row}: {shortest_text([s.name for s in stitches])}")

    def do_compare(self, first, second):
        patterns = [self._pattern(first), self._pattern(second)]
        a, b = (p.pictures(p.knit()) for p in patterns)
        for number, (x, y) in enumerate(zip(a, b), 1):
            if x == y:
                continue
            if len(x) != len(y):
                print(f"row {number} is {len(x)} and {len(y)} wide")
            else:
                column = next(i for i in range(len(x)) if x[i] != y[i])
                print(f"row {number} differs at {column + 1}: "
                      f"{x[column]} and {y[column]}")
            return
        if len(a) == len(b):
            print("same cloth")
        else:
            print(f"{len(a)} and {len(b)} rows")

    def do_fits(self, name):
        pattern = self._pattern(name)
        ranges = []  # [first, last] of consecutive fitting numbers
        for cast in range(1, MAX_NEEDLE + 1):
            try:
                pattern.knit(cast)
            except CommandError:
                continue
            if ranges and ranges[-1][1] == cast - 1:
                ranges[-1][1] = cast
            else:
                ranges.append([cast, cast])
        text = ", ".join(
            str(a) if a == b else f"{a}-{b}" for a, b in ranges)
        print(f"{name} fits {text or 'nothing'}")


def parse_number(field, low, high):
    if re.fullmatch(r"[0-9]+", field) and low <= int(field) <= high:
        return int(field)
    raise CommandError(f"bad number {field}")


def main():
    Knitter(sys.stdin.read().splitlines()).run()


if __name__ == "__main__":
    main()
