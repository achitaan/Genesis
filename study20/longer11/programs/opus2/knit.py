"""Check, draw and rewrite knitting patterns read from standard input."""

import re
import sys
from collections import Counter
from functools import lru_cache

MAX_NEEDLE = 200
MAX_ROWS = 500
MAX_AMOUNT = 999
MAX_WRITTEN_STITCHES = 60

NAME = re.compile(r"[a-z][a-z0-9]*")
NUMBER = re.compile(r"[0-9]+")
TOKEN = re.compile(r"[a-z][a-z0-9]*|[0-9]+|[(),]")
RESERVED_WORDS = {"to", "end", "last"}


class PatternError(Exception):
    """An error to report; `line` is set if it is not the line of the command."""

    def __init__(self, message, line=None):
        super().__init__(message)
        self.message = message
        self.line = line


# --- Stitches and items ------------------------------------------------------


class Stitch:
    def __init__(self, word, takes, makes, front, back):
        self.word = word
        self.takes = takes
        self.makes = makes
        self.front = front
        self.back = back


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


class Group:
    """A list of items; motifs share one Group between all their uses."""

    def __init__(self, items):
        self.items = items


class Item:
    """A Stitch or Group, done `times` times or until `until` stitches are left.

    Exactly one of `times` and `until` is not None.
    """

    def __init__(self, body, times, until):
        self.body = body
        self.times = times
        self.until = until


class ItemsParser:
    """Parses the ITEMS that start at index `start` of a line."""

    def __init__(self, line, start, motifs):
        self.motifs = motifs
        self.problems = []  # errors that only count if the syntax is right
        self.tokens = self._tokenize(line.rstrip(" "), start)
        self.position = 0

    @staticmethod
    def _tokenize(line, start):
        tokens = []
        index = start
        while index < len(line):
            if line[index] == " ":
                index += 1
                continue
            match = TOKEN.match(line, index)
            if not match:
                raise PatternError(
                    f"column {index + 1}: unexpected character {line[index]}")
            tokens.append((match.group(), index + 1))
            index = match.end()
        tokens.append((None, len(line) + 1))
        return tokens

    def parse(self):
        group = self._items()
        if self._peek() is not None:
            self._unexpected()
        if self.problems:
            raise PatternError(self.problems[0])
        return group

    def _peek(self):
        return self.tokens[self.position][0]

    def _advance(self):
        token = self.tokens[self.position]
        self.position += 1
        return token

    def _accept(self, text):
        if self._peek() != text:
            return False
        self.position += 1
        return True

    def _unexpected(self):
        text, column = self.tokens[self.position]
        raise PatternError(f"column {column}: unexpected {text or 'end of line'}")

    def _items(self):
        items = [self._item()]
        while self._accept(","):
            items.append(self._item())
        return Group(items)

    def _item(self):
        if self._accept("("):
            body = self._items()
            if not self._accept(")"):
                self._unexpected()
        else:
            body = self._word()
        times, until = self._amount()
        return Item(body, times, until)

    def _word(self):
        text = self._peek()
        if text is None or not NAME.fullmatch(text) or text in RESERVED_WORDS:
            self._unexpected()
        word, column = self._advance()
        body = STITCHES.get(word) or self.motifs.get(word)
        if body is None:
            self.problems.append(f"column {column}: unknown stitch {word}")
        return body

    def _amount(self):
        """Return the pair (times, until) of an optional AMOUNT."""
        if self._at_number():
            return self._number(), None
        if not self._accept("to"):
            return 1, None
        if self._accept("end"):
            return None, 0
        if self._accept("last") and self._at_number():
            return None, self._number()
        return self._unexpected()

    def _at_number(self):
        text = self._peek()
        return text is not None and NUMBER.fullmatch(text) is not None

    def _number(self):
        text, column = self._advance()
        value = int(text)
        if not 1 <= value <= MAX_AMOUNT:
            self.problems.append(f"column {column}: {text} is out of range")
        return value


# --- Knitting ----------------------------------------------------------------


class RowWorker:
    """Works the items of one row on a needle with `left` stitches."""

    def __init__(self, left):
        self.left = left
        self.made = 0
        self.steps = []  # pairs (stitch, how often in a row)
        # Pairs (group, left) known to do nothing at all.  Without them,
        # nested motifs could take exponential time without working a stitch.
        self.idle = set()

    def work_group(self, group):
        key = (group, self.left)
        if key in self.idle:
            return
        steps_before = len(self.steps)
        for item in group.items:
            self._work_item(item)
        if len(self.steps) == steps_before:
            self.idle.add(key)

    def _work_item(self, item):
        if isinstance(item.body, Stitch):
            if item.until is None:
                self._work_stitch(item.body, item.times)
            else:
                self._work_stitch_until(item.body, item.until)
        elif item.until is None:
            self._repeat_group(item.body, item.times)
        else:
            self._work_group_until(item.body, item.until)

    def _repeat_group(self, group, times):
        for _ in range(times):
            steps_before = len(self.steps)
            self.work_group(group)
            if len(self.steps) == steps_before:
                break  # it would do nothing the next time either

    def _work_group_until(self, group, target):
        while self.left != target:
            left_before = self.left
            if self.left > target:
                self.work_group(group)
            if self.left == left_before:
                self._cannot_stop(target)

    def _work_stitch_until(self, stitch, target):
        if self.left > target:
            missing = self.left - target
            times = -(-missing // stitch.takes) if stitch.takes else 1
            self._work_stitch(stitch, times)
        if self.left != target:
            self._cannot_stop(target)

    def _work_stitch(self, stitch, times):
        possible = times
        if stitch.takes:
            possible = min(possible, self.left // stitch.takes)
        if stitch.makes:
            possible = min(possible, (MAX_NEEDLE - self.made) // stitch.makes)
        if possible:
            self.left -= possible * stitch.takes
            self.made += possible * stitch.makes
            self.steps.append((stitch, possible))
        if possible < times:
            if self.left < stitch.takes:
                raise PatternError(
                    f"{stitch.word} needs {stitch.takes}, {self.left} left")
            raise PatternError(f"more than {MAX_NEEDLE} stitches")

    @staticmethod
    def _cannot_stop(target):
        raise PatternError(f"cannot stop with {target} left")


class Row:
    """The instructions of one row, with a memory of how they worked out."""

    def __init__(self, group):
        self.group = group
        self.results = {}

    def work(self, needle):
        """Return the steps and the number of new stitches."""
        if needle not in self.results:
            if needle == 0:
                raise PatternError("the needle is empty")
            worker = RowWorker(needle)
            worker.work_group(self.group)
            if worker.left:
                raise PatternError(f"{worker.left} stitches not worked")
            self.results[needle] = worker.steps, worker.made
        return self.results[needle]


class KnittedRow:
    def __init__(self, steps, needle, on_back):
        self.steps = steps
        self.needle = needle  # stitches on the needle after this row
        self.on_back = on_back

    def stitch_count(self):
        return sum(times for _, times in self.steps)

    def picture(self):
        if self.on_back:
            return "".join(stitch.back * times for stitch, times in self.steps)
        return "".join(stitch.front * times for stitch, times in self.steps)[::-1]


class Pattern:
    def __init__(self, name, kind):
        self.name = name
        self.kind = kind
        self.cast = None
        self.rows = []

    def knit(self, cast=None):
        """Work all rows and return them as a list of KnittedRow."""
        needle = self.cast if cast is None else cast
        knitted = []
        for number, row in enumerate(self.rows, 1):
            try:
                steps, needle = row.work(needle)
            except PatternError as error:
                raise PatternError(f"row {number}: {error.message}") from None
            on_back = self.kind == "flat" and number % 2 == 0
            knitted.append(KnittedRow(steps, needle, on_back))
        return knitted

    def can_start_with(self, cast):
        try:
            self.knit(cast)
        except PatternError:
            return False
        return True


# --- Writing -----------------------------------------------------------------


def shortest_items(words):
    """Return the shortest ITEMS for a sequence of stitches, the first in
    ASCII order among equally short ones."""

    def order(text):
        return len(text), text

    @lru_cache(maxsize=None)
    def one_item(start, end):
        """The best single item for words[start:end], or None."""
        length = end - start
        part = words[start:end]
        if length == 1:
            return part[0]
        if part.count(part[0]) == length:
            return f"{part[0]} {length}"
        candidates = [
            f"( {items(start, start + period)} ) {length // period}"
            for period in range(2, length // 2 + 1)
            if length % period == 0 and part[period:] == part[:-period]
        ]
        return min(candidates, key=order, default=None)

    @lru_cache(maxsize=None)
    def items(start, end):
        candidates = []
        for middle in range(start + 1, end + 1):
            first = one_item(start, middle)
            if first is None:
                continue
            if middle < end:
                first += ", " + items(middle, end)
            candidates.append(first)
        return min(candidates, key=order)

    return items(0, len(words))


def number_ranges(numbers):
    """Write ascending numbers like "3, 8-12"."""
    ranges = []
    for number in numbers:
        if ranges and ranges[-1][1] == number - 1:
            ranges[-1][1] = number
        else:
            ranges.append([number, number])
    return ", ".join(
        str(low) if low == high else f"{low}-{high}" for low, high in ranges)


# --- The program -------------------------------------------------------------


def bounded_number(field, high):
    """Return the value of a field that must be a number from 1 to `high`."""
    if not NUMBER.fullmatch(field) or not 1 <= int(field) <= high:
        raise PatternError(f"bad number {field}")
    return int(field)


class PatternBuilder:
    """Builds a pattern from the lines of its block."""

    FIELD_COUNTS = {"cast": 2, "again": 3}

    def __init__(self, name, kind, motifs):
        self.pattern = Pattern(name, kind)
        self.motifs = motifs

    def add(self, line):
        fields = line.split()
        command = fields[0]
        if command != "row" and len(fields) != self.FIELD_COUNTS.get(command):
            raise PatternError("malformed line")
        if (command == "cast") != (self.pattern.cast is None):
            raise PatternError("cast comes first and only once")
        if command == "cast":
            self.pattern.cast = bounded_number(fields[1], MAX_NEEDLE)
        elif command == "row":
            start = line.index("row") + len("row")
            group = ItemsParser(line, start, self.motifs).parse()
            self._extend([Row(group)], 1)
        else:
            self._again(*(bounded_number(field, MAX_AMOUNT) for field in fields[1:]))

    def _again(self, count, times):
        rows = self.pattern.rows
        if count > len(rows):
            raise PatternError(f"only {len(rows)} rows so far")
        if self.pattern.kind == "flat" and count % 2:
            raise PatternError(f"{count} rows end on the wrong side")
        self._extend(rows[-count:], times)

    def _extend(self, rows, times):
        if len(self.pattern.rows) + len(rows) * times > MAX_ROWS:
            raise PatternError(f"more than {MAX_ROWS} rows")
        self.pattern.rows.extend(rows * times)


class Workshop:
    """Holds the motifs and patterns and carries out the commands."""

    def __init__(self):
        self.motifs = {}
        self.patterns = {}
        self.output = []
        # command: (method, number of fields)
        self.commands = {
            "list": (self.list_patterns, 1),
            "knit": (self.knit, 2),
            "chart": (self.chart, 2),
            "count": (self.count, 2),
            "write": (self.write, 3),
            "compare": (self.compare, 3),
            "fits": (self.fits, 2),
        }

    def run(self, text):
        lines = [
            (number, line)
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")
        ]
        index = 0
        while index < len(lines):
            number, line = lines[index]
            index += 1
            block = None
            if line.split()[0] == "pattern":
                end = index
                while end < len(lines) and lines[end][1].strip() != "end":
                    end += 1
                block = lines[index:end]
                has_end = end < len(lines)
                index = end + 1
            try:
                if block is not None:
                    self.define_pattern(line.split(), block, has_end)
                else:
                    self.execute(line)
            except PatternError as error:
                self.output.append(f"line {error.line or number}: {error.message}")
        return self.output

    def execute(self, line):
        fields = line.split()
        if fields[0] == "motif":
            self.define_motif(line)
            return
        if fields[0] not in self.commands:
            raise PatternError(f"unknown command {fields[0]}")
        method, field_count = self.commands[fields[0]]
        if len(fields) != field_count:
            raise PatternError("wrong number of fields")
        # A failing command raises before anything is printed.
        self.output.extend(method(*fields[1:]))

    def define_motif(self, line):
        match = re.match(r" *motif +([^ ]+) +=(?= |$)", line)
        if not match:
            raise PatternError("wrong number of fields")
        name = match.group(1)
        if not NAME.fullmatch(name) or name in STITCHES or name in RESERVED_WORDS:
            raise PatternError(f"bad name {name}")
        if name in self.motifs:
            raise PatternError(f"motif {name} already exists")
        self.motifs[name] = ItemsParser(line, match.end(), self.motifs).parse()

    def define_pattern(self, header, block, has_end):
        if (len(header) != 3 or not NAME.fullmatch(header[1])
                or header[2] not in ("flat", "round")):
            raise PatternError("bad header")
        if not has_end:
            raise PatternError("missing end")
        _, name, kind = header
        if name in self.patterns:
            raise PatternError(f"pattern {name} already exists")
        builder = PatternBuilder(name, kind, self.motifs)
        for number, line in block:
            try:
                builder.add(line)
            except PatternError as error:
                raise PatternError(error.message, number) from None
        if not builder.pattern.rows:
            raise PatternError(f"pattern {name} has no rows")
        self.patterns[name] = builder.pattern

    def find(self, name):
        if name not in self.patterns:
            raise PatternError(f"unknown pattern {name}")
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
        rows = self.find(name).knit()
        worked = sum(row.stitch_count() for row in rows)
        needles = [row.needle for row in rows]
        widest = max(needles)
        return [
            f"{name}: {len(rows)} rows, {worked} stitches worked, "
            f"{needles[-1]} on the needle, "
            f"widest after row {needles.index(widest) + 1} with {widest}"
        ]

    def chart(self, name):
        rows = self.find(name).knit()
        width = len(str(len(rows)))
        lines = [
            f"{number:>{width}} {row.picture()}" for number, row in enumerate(rows, 1)
        ]
        return lines[::-1]

    def count(self, name):
        counts = Counter()
        for row in self.find(name).knit():
            for stitch, times in row.steps:
                counts[stitch.word] += times
        return [", ".join(f"{word} {counts[word]}" for word in STITCHES if counts[word])]

    def write(self, name, row_field):
        number = bounded_number(row_field, MAX_ROWS)
        rows = self.find(name).knit()
        if number > len(rows):
            raise PatternError(f"only {len(rows)} rows")
        row = rows[number - 1]
        if row.stitch_count() > MAX_WRITTEN_STITCHES:
            raise PatternError(f"row {number} is too long")
        words = [stitch.word for stitch, times in row.steps for _ in range(times)]
        return [f"row {number}: {shortest_items(words)}"]

    def compare(self, first_name, second_name):
        patterns = [self.find(first_name), self.find(second_name)]
        first, second = (
            [row.picture() for row in pattern.knit()] for pattern in patterns)
        for number, (one, other) in enumerate(zip(first, second), 1):
            if len(one) != len(other):
                return [f"row {number} is {len(one)} and {len(other)} wide"]
            for column, (left, right) in enumerate(zip(one, other), 1):
                if left != right:
                    return [f"row {number} differs at {column}: {left} and {right}"]
        if len(first) != len(second):
            return [f"{len(first)} and {len(second)} rows"]
        return ["same cloth"]

    def fits(self, name):
        pattern = self.find(name)
        casts = [
            cast for cast in range(1, MAX_NEEDLE + 1) if pattern.can_start_with(cast)
        ]
        return [f"{name} fits {number_ranges(casts) or 'nothing'}"]


def main():
    # Parentheses and motifs that use other motifs can be nested deeply.
    sys.setrecursionlimit(1_000_000)
    for line in Workshop().run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
