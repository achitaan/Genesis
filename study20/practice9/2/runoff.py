#!/usr/bin/env python3
"""runoff - a small nroff-flavoured text formatter.

Lines that start with "." are requests; everything else is text to be filled.
Output is paginated only logically: footnotes and the contents list are
collected and printed at the end.
"""
import re
import sys
from collections import Counter, deque

DEFAULT_WIDTH = 60
STOP_WORDS = frozenset(
    "a an and are as at be but by for from has in is it its of on or that the this to was with".split()
)
ROMAN = ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"),
         (50, "l"), (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i"))


class RequestError(Exception):
    pass


def roman(number):
    if not 0 < number < 4000:
        return str(number)
    out = []
    for value, letters in ROMAN:
        count, number = divmod(number, value)
        out.append(letters * count)
    return "".join(out)


def letter(number):
    """1 -> a, 26 -> z, 27 -> aa."""
    out = ""
    while number > 0:
        number, rest = divmod(number - 1, 26)
        out = chr(ord("a") + rest) + out
    return out or "0"


STYLES = {"1": str, "i": roman, "I": lambda n: roman(n).upper(),
          "a": letter, "A": lambda n: letter(n).upper()}


def parse_number(text, current, low=0, high=200):
    """An absolute value, or a change relative to current when signed."""
    if not re.fullmatch(r"[+-]?\d+", text):
        raise RequestError(f"not a number: {text!r}")
    value = current + int(text) if text[0] in "+-" else int(text)
    if not low <= value <= high:
        raise RequestError(f"value {value} outside {low}..{high}")
    return value


def justify(words, width, from_left):
    """Spread extra blanks between words, alternating the side that gets more."""
    gaps = len(words) - 1
    if gaps == 0:
        return words[0]
    extra = width - sum(map(len, words)) - gaps
    base, rest = divmod(max(extra, 0), gaps)
    pieces = []
    for i, word in enumerate(words[:-1]):
        bonus = i < rest if from_left else i >= gaps - rest
        pieces.append(word + " " * (1 + base + bonus))
    return "".join(pieces) + words[-1]


def wrap(words, room):
    """Greedy ragged wrapping; yields at least one (possibly empty) line."""
    line = ""
    for word in words:
        word = word.replace("~", " ")
        if line and len(line) + 1 + len(word) > room:
            yield line
            line = word
        else:
            line = f"{line} {word}" if line else word
    yield line


class Formatter:
    def __init__(self):
        self.width = DEFAULT_WIDTH
        self.indent = 0
        self.temp_indent = None
        self.adjust = "b"
        self.filling = True
        self.spacing = 1
        self.words = []
        self.output = []
        self.from_left = True
        self.centering = 0
        self.registers = {}
        self.formats = {}
        self.strings = {}
        self.macros = {}
        self.sections = []
        self.contents = []
        self.heading_lines = {}
        self.footnotes = []
        self.index_terms = Counter()
        self.total_words = Counter()
        self.pending = deque()
        self.warnings = []
        self.line_number = 0
        self.expansions = 0

    # -- output ----------------------------------------------------------

    def margin(self):
        return self.indent if self.temp_indent is None else self.temp_indent

    def put(self, text):
        self.output.append(text.rstrip())
        self.output.extend([""] * (self.spacing - 1))

    def place(self, words, last):
        margin = self.margin()
        room = max(self.width - margin, 1)
        text = " ".join(words)
        if self.adjust == "b" and not last:
            text = justify(words, room, self.from_left)
            self.from_left = not self.from_left
        elif self.adjust == "r":
            text = text.rjust(room)
        elif self.adjust == "c":
            text = text.center(room)
        self.put(" " * margin + text)
        self.temp_indent = None

    def flush(self):
        if self.words:
            self.place(self.words, last=True)
            self.words = []

    def add_word(self, word):
        room = max(self.width - self.margin(), 1)
        used = sum(map(len, self.words)) + len(self.words)
        if self.words and used + len(word) > room:
            self.place(self.words, last=False)
            self.words = []
            room = max(self.width - self.margin(), 1)
        while len(word) > room > 1:
            # Too long for any line: break it with a hyphen.
            self.place([word[:room - 1] + "-"], last=True)
            word = word[room - 1:]
            room = max(self.width - self.margin(), 1)
        self.words.append(word)

    def text_line(self, line):
        line = self.interpolate(line)
        self.total_words.update(
            w for w in re.findall(r"[a-z']+", line.lower()) if w not in STOP_WORDS
        )
        if self.centering:
            self.centering -= 1
            self.put(line.strip().center(self.width))
        elif not self.filling:
            self.put(" " * self.margin() + line)
            self.temp_indent = None
        elif not line.strip():
            self.flush()
            self.put("")
        else:
            if line[0] == " ":
                self.flush()
                self.temp_indent = self.indent + len(line) - len(line.lstrip())
            for word in line.split():
                self.add_word(word.replace("~", " "))

    # -- substitution ----------------------------------------------------

    def interpolate(self, line):
        def replace(match):
            kind, name = match[1], match[2]
            if kind == "n":
                if name not in self.registers:
                    self.warn(f"register {name!r} is not set")
                style = STYLES[self.formats.get(name, "1")]
                return style(self.registers.get(name, 0))
            if name not in self.strings:
                self.warn(f"string {name!r} is not defined")
            return self.strings.get(name, "")

        return re.sub(r"\\([n*])\[(\w+)\]", replace, line)

    def warn(self, message):
        self.warnings.append(f"line {self.line_number}: {message}")

    # -- requests --------------------------------------------------------

    def rq_br(self, args):
        self.flush()

    def rq_sp(self, args):
        self.flush()
        count = parse_number(args[0], 1, high=10) if args else 1
        self.output.extend([""] * count)

    def rq_ll(self, args):
        self.flush()
        self.width = parse_number(args[0], self.width, 10, 120) if args else DEFAULT_WIDTH

    def rq_in(self, args):
        self.flush()
        self.indent = parse_number(args[0], self.indent, high=self.width - 1) if args else 0

    def rq_ti(self, args):
        self.flush()
        if not args:
            raise RequestError(".ti needs an amount")
        self.temp_indent = parse_number(args[0], self.indent, high=self.width - 1)

    def rq_ce(self, args):
        self.flush()
        self.centering = parse_number(args[0], 0, high=100) if args else 1

    def rq_ad(self, args):
        mode = args[0] if args else "b"
        if mode not in ("l", "r", "c", "b"):
            raise RequestError(f"unknown adjustment {mode!r}")
        self.flush()
        self.adjust = mode

    def rq_nf(self, args):
        self.flush()
        self.filling = False

    def rq_fi(self, args):
        self.filling = True

    def rq_ls(self, args):
        self.flush()
        self.spacing = parse_number(args[0], self.spacing, 1, 3) if args else 1

    def rq_hr(self, args):
        self.flush()
        mark = args[0][0] if args else "-"
        self.put(" " * self.indent + mark * (self.width - self.indent))

    def rq_nr(self, args):
        if len(args) != 2:
            raise RequestError(".nr needs a name and a value")
        name, value = args
        self.registers[name] = parse_number(value, self.registers.get(name, 0), -9999, 9999)

    def rq_af(self, args):
        if len(args) != 2 or args[1] not in STYLES:
            raise RequestError(f".af needs a register and one of {' '.join(STYLES)}")
        self.formats[args[0]] = args[1]

    def rq_ds(self, args):
        if len(args) < 2:
            raise RequestError(".ds needs a name and a value")
        self.strings[args[0]] = " ".join(args[1:])

    def rq_sh(self, args):
        if len(args) < 2:
            raise RequestError(".sh needs a level and a title")
        level = parse_number(args[0], 0, 1, 4)
        if level > len(self.sections) + 1:
            raise RequestError(f"heading level {level} skips a level")
        self.flush()
        del self.sections[level:]
        if level > len(self.sections):
            self.sections.append(0)
        self.sections[level - 1] += 1
        number = ".".join(map(str, self.sections))
        title = self.interpolate(" ".join(args[1:]))
        self.contents.append((level, number, title))
        if self.output and self.output[-1]:
            self.output.append("")
        heading = f"{number}  {title}"
        self.heading_lines[number] = len(self.output) + 1
        self.put(heading.upper() if level == 1 else heading)
        if level == 1:
            self.put("=" * min(len(heading), self.width))

    def rq_fn(self, args):
        if not args:
            raise RequestError(".fn needs the footnote text")
        self.footnotes.append(self.interpolate(" ".join(args)))
        mark = f"[{len(self.footnotes)}]"
        if self.words:
            self.words[-1] += mark
        else:
            self.add_word(mark)

    def rq_ix(self, args):
        if not args:
            raise RequestError(".ix needs a term")
        self.index_terms[" ".join(args)] += 1

    def rq_li(self, args):
        """List item: a hanging label followed by filled text."""
        self.flush()
        label = args[0] if args else "*"
        hang = len(label) + 1
        if self.indent + hang >= self.width:
            raise RequestError("label too wide")
        room = self.width - self.indent - hang
        prefix = label + " "
        for text in wrap(self.interpolate(" ".join(args[1:])).split(), room):
            self.put(" " * self.indent + prefix + text)
            prefix = " " * hang

    def define(self, args, source):
        if not args:
            raise RequestError(".de needs a name")
        body = []
        for number, line in source:
            if line.rstrip() == "..":
                break
            body.append(line)
        else:
            raise RequestError(f"macro {args[0]!r} is not terminated")
        if hasattr(self, f"rq_{args[0]}"):
            raise RequestError(f"cannot redefine built-in .{args[0]}")
        self.macros[args[0]] = body

    def call(self, name, args):
        self.expansions += 1
        if self.expansions > 200:
            raise RequestError("too many macro expansions")

        def substitute(match):
            index = int(match[1])
            return args[index - 1] if 0 < index <= len(args) else ""

        body = [re.sub(r"\\\$(\d)", substitute, line) for line in self.macros[name]]
        self.pending.extendleft(reversed(body))

    def request(self, line, source):
        try:
            parts = [a or b for a, b in re.findall(r'"([^"]*)"|(\S+)', line[1:])]
            if not parts or parts[0].startswith('\\"'):
                return
            name, args = parts[0], parts[1:]
            handler = getattr(self, f"rq_{name}", None)
            if name == "de":
                self.define(args, source)
            elif handler is not None:
                handler(args)
            elif name in self.macros:
                self.call(name, args)
            else:
                raise RequestError(f"unknown request .{name}")
        except RequestError as exc:
            self.warn(str(exc))

    # -- driver ----------------------------------------------------------

    def run(self, text):
        source = enumerate(text.splitlines(), 1)
        while True:
            if self.pending:
                line = self.pending.popleft()
            else:
                self.expansions = 0
                item = next(source, None)
                if item is None:
                    break
                self.line_number, line = item
            line = line.expandtabs(4)
            if line.startswith("."):
                self.request(line, source)
            else:
                self.text_line(line)
        self.flush()

    def appendix(self):
        if self.footnotes:
            yield "-" * 12
            for number, note in enumerate(self.footnotes, 1):
                yield f"[{number}] {note}"
        if self.contents:
            yield ""
            yield "Contents"
            for level, number, title in self.contents:
                label = f"{'  ' * (level - 1)}{number} {title} "
                yield f"{label:.<{self.width - 10}} line {self.heading_lines[number]:>4}"
        if self.index_terms:
            yield ""
            yield "Index: " + "; ".join(
                f"{term} ({self.index_terms[term]})"
                for term in sorted(self.index_terms, key=str.lower)
            )
        common = sorted(self.total_words.items(), key=lambda item: (-item[1], item[0]))[:5]
        if common:
            yield "Frequent words: " + ", ".join(f"{w} {n}" for w, n in common)


def main():
    formatter = Formatter()
    formatter.run(sys.stdin.read())
    for line in formatter.output:
        print(line)
    for line in formatter.appendix():
        print(line)
    if formatter.warnings:
        print(f"{len(formatter.warnings)} warning(s):")
        for warning in formatter.warnings:
            print(f"  {warning}")


if __name__ == "__main__":
    main()
