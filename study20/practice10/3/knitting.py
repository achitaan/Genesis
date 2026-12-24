"""Knitting pattern checker and charter.

Input is made of pattern blocks and one-line requests; '#' starts a comment.

    pattern NAME
    cast on N
    row 1: k2, *yo, k2tog, k1; rep from * to last 2 sts, k2
    row 2: p to end
    rows 3, 5-7: k
    repeat rows 1-2 x 3         work earlier rows again, straight after the last
    bind off
    end

Row instructions are separated by commas:

    k3 p yo k2tog               a stitch with an optional count
    k to end, p to last 3 sts   one stitch as often as it fits
    [k1, p1] x 4                a group a fixed number of times (may be nested)
    *...; rep from *            a group as often as it fits: to the end of the
        [to last N sts]         row, or leaving N stitches for what follows

Rows may be given in any order but must have no gaps. Odd rows are right-side
rows. Requests, after the pattern they mention:

    stitches                    the built-in and added stitches
    stitch NAME USES MAKES SYM  add a stitch
    rows NAME                   stitch counts row by row, with the plain working
    chart NAME                  symbol chart, bottom row first, as knitted
    size NAME STS ROWS          finished size in cm, from a gauge over 10 cm
    yarn NAME CM METRES         balls needed at CM of yarn per stitch
"""

import math
import re
import sys
from collections import Counter, OrderedDict
from itertools import groupby


class PatternError(Exception):
    pass


# name: (stitches used, stitches made, chart symbol, symbol on wrong-side rows)
STITCHES = {
    "k": (1, 1, ".", "-"),
    "p": (1, 1, "-", "."),
    "sl": (1, 1, "v", "v"),
    "yo": (0, 1, "o", "o"),
    "m1": (0, 1, "+", "+"),
    "kfb": (1, 2, "y", "y"),
    "k2tog": (2, 1, "/", "/"),
    "p2tog": (2, 1, "/", "/"),
    "ssk": (2, 1, "\\", "\\"),
    "k3tog": (3, 1, "A", "A"),
    "c4f": (4, 4, ">>>>", ">>>>"),
    "c4b": (4, 4, "<<<<", "<<<<"),
}
WORDS = {"knit": "k", "purl": "p", "slip": "sl"}

TOKENS = re.compile(
    r"""\s*(?:
        (?P<rep>rep\s+from\s+\*)
      | (?P<last>to\s+last\s+(?P<left>\d+)\s*sts?\b)
      | (?P<end>to\s+end\b)
      | (?P<times>x\s*(?P<count>\d+)\b)
      | (?P<word>[a-z]\w*)
      | (?P<number>\d+)
      | (?P<mark>[][*,;])
    )""",
    re.VERBOSE,
)


# --- parsing a row -----------------------------------------------------------
#
# A row becomes a list of steps:
#     ("work", stitch, count)
#     ("times", steps, count)
#     ("fit", steps, stitches to leave at the end)


def tokenize(text):
    position = 0
    text = text.lower().rstrip(" .")
    while position < len(text):
        match = TOKENS.match(text, position)
        if not match:
            raise PatternError(f"cannot read '{text[position:].strip()}'")
        kind = match.lastgroup
        if match["last"]:
            yield "fit", int(match["left"])
        elif match["end"]:
            yield "fit", 0
        elif match["times"]:
            yield "times", int(match["count"])
        elif match["mark"]:
            yield match["mark"], None
        else:
            yield kind, match[kind]
        position = match.end()


def split_stitch(word):
    """Read 'k2tog' as itself but 'k12' as twelve knit stitches."""
    word = WORDS.get(word, word)
    if word in STITCHES:
        return word, None
    match = re.fullmatch(r"(.*?)(\d+)", word)
    if match and match[1] in STITCHES:
        return match[1], int(match[2])
    raise PatternError(f"unknown stitch '{word}'")


def parse_steps(tokens, closing=None):
    """Consume tokens up to the closing mark (or the end) and return steps."""
    steps = []
    while tokens:
        kind, value = tokens.pop(0)
        if kind == closing:
            return steps
        if kind == "word":
            steps.append(parse_stitch(value, tokens))
        elif kind == "[":
            group = parse_steps(tokens, "]")
            if not tokens or tokens[0][0] != "times":
                raise PatternError("a [group] needs 'x N' after it")
            steps.append(("times", group, tokens.pop(0)[1]))
        elif kind == "*":
            group = parse_steps(tokens, "rep")
            left = tokens.pop(0)[1] if tokens and tokens[0][0] == "fit" else 0
            steps.append(("fit", group, left))
        elif kind not in (",", ";"):
            raise PatternError(f"'{value if value is not None else kind}' is out of place")
    if closing:
        expected = "rep from *" if closing == "rep" else closing
        raise PatternError(f"'{expected}' is missing")
    return steps


def parse_stitch(word, tokens):
    stitch, count = split_stitch(word)
    if tokens and count is None:
        kind, value = tokens[0]
        if kind == "number":
            count = int(value)
            tokens.pop(0)
        elif kind == "fit":
            tokens.pop(0)
            return "fit", [("work", stitch, 1)], value
    return "work", stitch, 1 if count is None else count


def parse_row(text):
    tokens = list(tokenize(text))
    steps = parse_steps(tokens)
    if not steps:
        raise PatternError("the row has no instructions")
    if len(steps) == 1 and steps[0] in (("work", "k", 1), ("work", "p", 1)):
        return [("fit", steps, 0)]  # 'row 2: purl' means the whole row
    return steps


# --- working a row -----------------------------------------------------------


def stitches_used(steps):
    """Stitches consumed by steps of fixed size."""
    total = 0
    for kind, what, count in steps:
        if kind == "fit":
            raise PatternError("a repeat cannot sit inside another repeat or group")
        total += count * (STITCHES[what][0] if kind == "work" else stitches_used(what))
    return total


def work(steps, available=None):
    """Expand steps into single stitches, given the stitches on the needle.

    Without a number the steps are a group whose size was already checked.
    """
    worked = []
    remaining = available or 0
    for kind, what, count in steps:
        if kind == "work":
            worked += [what] * count
            remaining -= count * STITCHES[what][0]
        elif kind == "times":
            remaining -= count * stitches_used(what)
            worked += work(what) * count
        else:
            size = stitches_used(what)
            if size == 0:
                raise PatternError("a repeat must use up stitches")
            times, over = divmod(remaining - count, size)
            if times < 0 or over:
                raise PatternError(
                    f"a repeat of {size} does not fit {remaining} stitches, leaving {count}"
                )
            worked += work(what) * times
            remaining = count
        if available is not None and remaining < 0:
            raise PatternError(f"row needs more than the {available} stitches available")
    return worked


def abbreviate(worked):
    runs = ((stitch, len(list(run))) for stitch, run in groupby(worked))
    return " ".join(
        f"{stitch}{'x' if stitch[-1].isdigit() else ''}{count}"
        if count > 1 or len(stitch) == 1
        else stitch
        for stitch, count in runs
    )


# --- patterns ----------------------------------------------------------------


class Pattern:
    """A pattern being read, then worked row by row by finish()."""

    def __init__(self, name):
        self.name = name
        self.cast_on = 0
        self.bound_off = False
        self.written = OrderedDict()  # row number -> (input line, steps)
        self.rows = []  # (stitches before, worked stitches, stitches after)

    def add_rows(self, numbers, steps, line):
        for number in numbers:
            if number in self.written:
                raise PatternError(f"row {number} is already written")
        for number in numbers:
            self.written[number] = (line, steps)

    def repeat(self, first, last, times, line):
        height = max(self.written, default=0)
        if not 1 <= first <= last <= height:
            raise PatternError(f"rows {first}-{last} are not all written yet")
        if (last - first + 1) % 2 or (height - first) % 2 == 0:
            raise PatternError("the repeat would swap right and wrong sides")
        block = [self.written.get(n) for n in range(first, last + 1)]
        if None in block:
            raise PatternError(f"rows {first}-{last} are not all written yet")
        if height + len(block) * times > 500:
            raise PatternError("a pattern can have at most 500 rows")
        for offset, (_, steps) in enumerate(block * times, start=height + 1):
            self.written[offset] = (line, steps)

    def finish(self):
        """Work every row; yields (line, message) for each problem found."""
        if not self.cast_on:
            yield None, "nothing was cast on"
            return
        count = self.cast_on
        for expected, number in enumerate(sorted(self.written), start=1):
            line, steps = self.written[number]
            if number != expected:
                yield line, f"row {expected} is missing before row {number}"
                return
            try:
                worked = work(steps, count)
            except PatternError as error:
                yield line, f"row {number}: {error}"
                return
            used = sum(STITCHES[stitch][0] for stitch in worked)
            if used != count:
                yield line, f"row {number} uses {used} of {count} stitches"
                return
            after = sum(STITCHES[stitch][1] for stitch in worked)
            self.rows.append((count, worked, after))
            count = after
        if not self.bound_off:
            yield None, "stitches are left on the needle"

    @property
    def widest(self):
        return max([self.cast_on, *(after for _, _, after in self.rows)])


# --- reports -----------------------------------------------------------------


def report_rows(pattern):
    print(f"{pattern.name}: cast on {pattern.cast_on}")
    for number, (before, worked, after) in enumerate(pattern.rows, start=1):
        side = "RS" if number % 2 else "WS"
        change = f" ({after - before:+d})" if after != before else ""
        print(f"  {number:>3} {side} {abbreviate(worked)} = {after}{change}")


def report_chart(pattern):
    """Right-side rows are knitted right to left, so they are drawn reversed."""
    lines = []
    seen = Counter()
    for number, (_, worked, _) in enumerate(pattern.rows, start=1):
        right_side = number % 2 == 1
        symbols = [STITCHES[stitch][2 if right_side else 3] for stitch in worked]
        seen.update(worked)
        drawn = "".join(reversed(symbols) if right_side else symbols)
        lines.append((number, right_side, drawn))
    width = max((len(drawn) for _, _, drawn in lines), default=0)
    print(f"{pattern.name}: chart")
    for number, right_side, drawn in reversed(lines):
        left, right = ("", number) if right_side else (number, "")
        print(f"  {left:>3} {drawn:^{width}} {right}".rstrip())
    print("  key: " + ", ".join(f"{s} {STITCHES[s][2]}" for s in sorted(seen)))


def report_size(pattern, stitch_gauge, row_gauge):
    width = pattern.widest * 10 / stitch_gauge
    height = len(pattern.rows) * 10 / row_gauge
    print(f"{pattern.name}: {width:.1f} cm wide, {height:.1f} cm high")


def report_yarn(pattern, per_stitch, ball):
    made = pattern.cast_on + sum(after for _, _, after in pattern.rows)
    metres = made * per_stitch / 100
    balls = math.ceil(metres / ball)
    print(f"{pattern.name}: {made} stitches, {metres:.1f} m, {balls} ball(s)")


def report_stitches():
    for name, (uses, makes, symbol, _) in sorted(STITCHES.items()):
        print(f"  {name:<6} uses {uses} makes {makes} {symbol}")


# --- reading the input -------------------------------------------------------

ROW_LINE = re.compile(r"rows?\s+([\d\s,-]+):\s*(.*)", re.IGNORECASE)
REPEAT_LINE = re.compile(r"repeat rows (\d+)-(\d+) x (\d+)")


def row_numbers(text):
    """Expand '1, 3, 5-7' into a list of row numbers."""
    numbers = []
    for part in text.split(","):
        match = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", part)
        if not match:
            raise PatternError(f"'{text.strip()}' is not a list of rows")
        first = int(match[1])
        last = int(match[2] or first)
        if not 1 <= first <= last <= 500:
            raise PatternError(f"'{part.strip()}' is not a range of rows from 1 to 500")
        numbers.extend(range(first, last + 1))
    return numbers


def pattern_line(pattern, text, line):
    if match := ROW_LINE.fullmatch(text):
        pattern.add_rows(row_numbers(match[1]), parse_row(match[2]), line)
    elif match := re.fullmatch(r"cast on (\d+)", text):
        pattern.cast_on = int(match[1])
        if not 1 <= pattern.cast_on <= 400:
            pattern.cast_on = 0
            raise PatternError("cast on between 1 and 400 stitches")
    elif match := REPEAT_LINE.fullmatch(text):
        pattern.repeat(*map(int, match.groups()), line)
    elif text == "bind off":
        pattern.bound_off = True
    else:
        raise PatternError(f"cannot understand '{text}'")


def positive(text):
    try:
        value = float(text)
    except ValueError:
        value = 0
    if not 0 < value < 10_000:
        raise PatternError(f"'{text}' should be a positive number")
    return value


def add_stitch(name, uses, makes, symbol):
    if name in STITCHES or not re.fullmatch(r"[a-z]+(\d+[a-z]+)?", name):
        raise PatternError(f"'{name}' is taken or not usable as a stitch name")
    if not (uses.isdecimal() and makes.isdecimal() and int(uses) <= 9 and int(makes) <= 9):
        raise PatternError("a stitch uses and makes 0 to 9 stitches")
    STITCHES[name] = (int(uses), int(makes), symbol, symbol)


def request(patterns, text):
    """Carry out a one-line request outside a pattern block."""

    def about_pattern(report):
        def run(name, *numbers):
            if name not in patterns:
                raise PatternError(f"no finished pattern '{name}'")
            report(patterns[name], *map(positive, numbers))

        return run

    requests = {
        "stitches": (report_stitches, 0),
        "stitch": (add_stitch, 4),
        "rows": (about_pattern(report_rows), 1),
        "chart": (about_pattern(report_chart), 1),
        "size": (about_pattern(report_size), 3),
        "yarn": (about_pattern(report_yarn), 3),
    }
    word, *arguments = text.split()
    if word not in requests:
        raise PatternError(f"unknown request '{word}'")
    action, wanted = requests[word]
    if len(arguments) != wanted:
        raise PatternError(f"'{word}' takes {wanted} argument(s), not {len(arguments)}")
    action(*arguments)


def close_pattern(patterns, pattern, line):
    problems = list(pattern.finish())
    for where, problem in problems:
        print(f"line {where or line}: {pattern.name}: {problem}")
    if not problems:
        patterns[pattern.name] = pattern
        print(f"{pattern.name}: {len(pattern.rows)} rows, {pattern.widest} stitches at widest")


def main():
    patterns = {}
    current = None
    line = 0
    for line, raw in enumerate(sys.stdin, start=1):
        text = " ".join(raw.partition("#")[0].split())
        if not text:
            continue
        try:
            if current and text == "end":
                close_pattern(patterns, current, line)
                current = None
            elif current:
                pattern_line(current, text, line)
            elif match := re.fullmatch(r"pattern (\w+)", text):
                current = Pattern(match[1])
            else:
                request(patterns, text)
        except PatternError as error:
            print(f"line {line}: {error}")
    if current:
        print(f"line {line}: pattern {current.name} has no 'end'")


if __name__ == "__main__":
    main()
