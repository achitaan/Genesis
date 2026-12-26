"""A plain-text formatter driven by dot commands, after the old roff tools.

Lines beginning with a dot are commands; everything else is running text that
is filled, optionally hyphenated and justified, and set on numbered pages.

    .ll N  line length          .in N  indent (+N and -N are relative)
    .pl N  page length          .ti N  indent of the next line only
    .ad X  adjust l r c b       .hy    toggle hyphenation
    .sp N  blank lines          .ne N  new page unless N lines remain
    .ce N  centre N lines       .bp    new page
    .nf/.fi  copy lines / fill  .he, .fo  'left'centre'right' titles
    .sh N TITLE  heading        .bl TEXT  bullet item
    .toc   table of contents    .\\"  comment
"""

import enum
import re
import sys
from typing import NamedTuple

VOWELS = set("aeiouy")
KEEP_TOGETHER = {"bl", "br", "ch", "ck", "cl", "cr", "dr", "fl", "fr", "gh", "gl", "gr", "ph",
                 "pl", "pr", "qu", "sh", "sl", "sp", "st", "th", "tr", "wh", "wr"}
SUFFIXES = ("tion", "sion", "ment", "ness", "less", "ful", "ing", "able", "ible")


class Adjust(enum.Enum):
    LEFT = "l"
    RIGHT = "r"
    CENTRE = "c"
    BOTH = "b"


class Entry(NamedTuple):
    number: str
    title: str
    page: int


class CommandError(Exception):
    pass


def hyphen_points(word):
    """Guess where a word may be broken, as offsets into the word."""
    lower = word.lower()
    if not word.isalpha() or len(word) < 6 or word.isupper():
        return []
    points = set()
    for suffix in SUFFIXES:
        if lower.endswith(suffix):
            points.add(len(word) - len(suffix))
    for match in re.finditer(r"(?<=[aeiouy])([^aeiouy]{1,3})(?=[aeiouy])", lower):
        cluster, start = match[1], match.start()
        if len(cluster) == 1:
            points.add(start)
        elif len(cluster) == 2 and cluster in KEEP_TOGETHER:
            points.add(start)
        else:
            points.add(start + 1)
    return sorted(p for p in points
                  if 2 <= p <= len(word) - 3 and VOWELS & set(lower[:p]) and VOWELS & set(lower[p:]))


class Pages:
    """Collects finished lines into pages with header and footer titles."""

    def __init__(self):
        self.length = 24
        self.width = 60
        self.header = self.footer = ""
        self.number = 1
        self.lines = []
        self.finished = []

    @property
    def room(self):
        margins = 2 * bool(self.header) + 2 * bool(self.footer)
        return self.length - margins - len(self.lines)

    def add(self, line):
        if not line and not self.lines:
            return              # no blank space at the top of a page
        if self.room <= 0:
            self.eject()
            if not line:
                return
        self.lines.append(line.rstrip())

    def title(self, template):
        parts = (template[1:].split(template[0]) + ["", "", ""])[:3]
        left, centre, right = (part.replace("%", str(self.number)) for part in parts)
        middle = centre.center(self.width)
        line = left + middle[len(left):]
        return (line[:self.width - len(right)].ljust(self.width - len(right)) + right).rstrip()

    def eject(self):
        if not self.lines:
            return
        page = [self.title(self.header), ""] if self.header else []
        page += self.lines
        if self.footer:
            page += [""] * self.room
            page += ["", self.title(self.footer)]
        self.finished.append(page)
        self.number += 1
        self.lines = []


class Formatter:
    def __init__(self):
        self.pages = Pages()
        self.indent = 0
        self.once = None        # indent for the next output line only
        self.fill = True
        self.adjust = Adjust.BOTH
        self.hyphenate = False
        self.centring = 0
        self.words = []
        self.sections = []
        self.contents = []
        self.problems = []
        self.wide_gap_right = False

    # Running text

    def feed(self, text):
        for number, line in enumerate(text.splitlines(), 1):
            try:
                self.line(line.expandtabs())
            except CommandError as error:
                self.problems.append(f"line {number}: {error}")
        self.flush()
        self.pages.eject()

    def line(self, line):
        if re.match(r"\.[a-z\\]", line):
            name, _, rest = line[1:].partition(" ")
            if name.startswith("\\"):
                return
            command = getattr(self, "cmd_" + name, None)
            if command is None:
                raise CommandError(f"unknown command .{name}")
            command(rest.strip())
        elif self.centring:
            self.centring -= 1
            self.pages.add(line.strip().center(self.pages.width))
        elif not self.fill:
            self.pages.add(" " * self.indent + line)
        elif not line.strip():
            self.flush()
            self.pages.add("")
        else:
            if line[0] == " ":
                self.flush()
                self.once = self.indent + len(line) - len(line.lstrip())
            for word in line.split():
                self.add_word(word)

    def measure(self):
        indent = self.indent if self.once is None else self.once
        return self.pages.width - indent

    @staticmethod
    def natural_width(words):
        return sum(map(len, words)) + sum(1 + ends_sentence(word) for word in words[:-1])

    def add_word(self, word):
        if self.natural_width([*self.words, word]) <= self.measure():
            self.words.append(word)
            return
        if self.hyphenate:
            for point in reversed(hyphen_points(word)):
                head = word[:point] + "-"
                if self.natural_width([*self.words, head]) <= self.measure():
                    self.words.append(head)
                    word = word[point:]
                    break
        if self.words:
            self.flush(last=False)
            self.add_word(word)
        else:
            self.words.append(word)     # longer than a whole line: let it stick out

    def flush(self, last=True):
        if not self.words:
            return
        spare = max(0, self.measure() - self.natural_width(self.words))
        gaps = [1 + ends_sentence(word) for word in self.words[:-1]]
        left = 0
        if self.adjust is Adjust.BOTH and not last and gaps:
            each, extra = divmod(spare, len(gaps))
            # Alternate the side that gets the extra blanks, to avoid rivers.
            order = range(len(gaps))
            favoured = set(list(reversed(order) if self.wide_gap_right else order)[:extra])
            gaps = [gap + each + (i in favoured) for i, gap in enumerate(gaps)]
            self.wide_gap_right = not self.wide_gap_right
        elif self.adjust is Adjust.RIGHT:
            left = spare
        elif self.adjust is Adjust.CENTRE:
            left = spare // 2
        body = "".join(word + " " * gap for word, gap in zip(self.words, [*gaps, 0]))
        self.pages.add(" " * (self.pages.width - self.measure() + left) + body)
        self.words.clear()
        self.once = None

    # Commands

    @staticmethod
    def number(text, current=0, default=1, low=0, high=200):
        if not text:
            return default
        if not re.fullmatch(r"[+-]?\d+", text):
            raise CommandError(f"'{text}' is not a number")
        value = int(text) + (current if text[0] in "+-" else 0)
        if not low <= value <= high:
            raise CommandError(f"{value} is not between {low} and {high}")
        return value

    def cmd_ll(self, rest):
        width = self.number(rest, self.pages.width, 60, low=self.indent + 10)
        self.flush()
        self.pages.width = width

    def cmd_pl(self, rest):
        self.pages.length = self.number(rest, self.pages.length, 24, low=8)

    def cmd_in(self, rest):
        indent = self.number(rest, self.indent, 0, high=self.pages.width - 10)
        self.flush()
        self.indent = indent

    def cmd_ti(self, rest):
        indent = self.number(rest, self.indent, 0, high=self.pages.width - 10)
        self.flush()
        self.once = indent

    def cmd_ad(self, rest):
        try:
            adjust = Adjust(rest or "b")
        except ValueError:
            raise CommandError(f"cannot adjust '{rest}'; use l, r, c or b") from None
        self.flush()
        self.adjust = adjust

    def cmd_hy(self, _rest):
        self.hyphenate = not self.hyphenate

    def cmd_br(self, _rest):
        self.flush()

    def cmd_sp(self, rest):
        count = self.number(rest)
        self.flush()
        for _ in range(count):
            self.pages.add("")

    def cmd_ne(self, rest):
        needed = self.number(rest)
        self.flush()
        if self.pages.room < needed:
            self.pages.eject()

    def cmd_ce(self, rest):
        count = self.number(rest)
        self.flush()
        self.centring = count

    def cmd_bp(self, _rest):
        self.flush()
        self.pages.eject()

    def cmd_nf(self, _rest):
        self.flush()
        self.fill = False

    def cmd_fi(self, _rest):
        self.fill = True

    def cmd_he(self, rest):
        self.pages.header = self.checked_title(rest)

    def cmd_fo(self, rest):
        self.pages.footer = self.checked_title(rest)

    @staticmethod
    def checked_title(rest):
        if rest and rest.count(rest[0]) not in (3, 4):
            raise CommandError("a title needs the form 'left'centre'right'")
        return rest

    def cmd_sh(self, rest):
        level_text, _, title = rest.partition(" ")
        level = self.number(level_text, low=1, high=4)
        if not title:
            raise CommandError("heading without a title")
        if level > len(self.sections) + 1:
            raise CommandError(f"heading level {level} skips a level")
        self.flush()
        self.sections = self.sections[:level] + [0] * (level - len(self.sections))
        self.sections[-1] += 1
        number = ".".join(map(str, self.sections))
        self.pages.add("")
        if self.pages.room < 3:
            self.pages.eject()
        self.contents.append(Entry(number, title, self.pages.number))
        heading = f"{number}  {title}"
        self.pages.add(heading.upper() if level == 1 else heading)
        self.pages.add("")

    def cmd_bl(self, rest):
        if not rest:
            raise CommandError("bullet without any text")
        self.flush()
        first, *others = rest.split()
        outer = self.indent
        self.once = outer + 2
        self.indent = outer + 4
        for word in ["* " + first, *others]:
            self.add_word(word)
        self.flush()
        self.indent = outer

    def cmd_toc(self, _rest):
        self.flush()
        for number, title, page in self.contents:
            label = "  " * number.count(".") + f"{number} {title} "
            self.pages.add(label.ljust(self.pages.width - len(str(page)) - 1, ".") + f" {page}")


def ends_sentence(word):
    return bool(re.search(r"[.!?][\"')]*$", word)) and len(word) > 2


def main():
    formatter = Formatter()
    formatter.feed(sys.stdin.read())
    divider = "\n" + "=" * formatter.pages.width + "\n"
    print(divider.join("\n".join(page) for page in formatter.pages.finished))
    if formatter.problems:
        print("\nProblems:")
        for problem in formatter.problems:
            print("  " + problem)


if __name__ == "__main__":
    main()
