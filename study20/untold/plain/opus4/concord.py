"""Look up words in a collection of texts."""
import os
import re
import sys
from bisect import bisect_right
from collections import Counter, namedtuple

WORD = r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*"
BLANKS = " \t\r\n"
SENTENCE_END = re.compile(r"[.!?]|\n[ \t\r]*\n")

# words first to end - 1 of a text
Occurrence = namedtuple("Occurrence", "first end")
Table = namedtuple("Table", "heading rows")


class InputError(Exception):
    """Wrong usage or wrong input: exit status 2."""


def require(condition):
    if not condition:
        raise InputError()


# ---------------------------------------------------------------- command line

def number(low, high=None):
    def parse(text):
        require(re.fullmatch(r"[0-9]+", text))
        value = int(text)
        require(low <= value and (high is None or value <= high))
        return value
    return parse


def one_of(*words):
    def parse(text):
        require(text in words)
        return text
    return parse


def not_empty(text):
    require(text)
    return text


FLAG = None
REPEATED = {"text", "group", "not", "stop"}
OPTIONS = {  # name: (commands that have it, parser of the value)
    "text": ("lines count pairs phrases mark", not_empty),
    "group": ("lines count pairs phrases mark", str),
    "case": ("lines count pairs phrases mark", FLAG),
    "not": ("lines mark", str),
    "width": ("lines", number(0, 200)),
    "sort": ("lines", one_of("text", "left", "right")),
    "limit": ("lines", number(1)),
    "stop": ("count pairs phrases", str),
    "min": ("count pairs phrases", number(1)),
    "top": ("count pairs phrases", number(1)),
    "format": ("count pairs phrases", one_of("table", "csv")),
    "by-text": ("count", FLAG),
    "span": ("pairs", number(1, 20)),
    "length": ("phrases", number(2, 9)),
    "out": ("lines count pairs phrases", str),
    "into": ("mark", not_empty),
    "open": ("mark", str),
    "close": ("mark", str),
    "force": ("mark", FLAG),
}
DEFAULTS = {"text": [], "group": [], "not": [], "stop": [], "case": False, "width": 30,
            "sort": "text", "limit": None, "top": None, "format": "table",
            "by-text": False, "span": 4, "length": 3, "out": None, "into": None,
            "open": "[", "close": "]", "force": False}
# the allowed number of patterns: least and most
PATTERN_COUNTS = {"lines": (1, None), "count": (0, None), "pairs": (1, 1),
                  "phrases": (0, None), "mark": (1, None)}


def parse_arguments(args):
    """Returns command, patterns and a dictionary with all options."""
    require(args and args[0] in PATTERN_COUNTS)
    command = args[0]
    patterns, given = [], {}
    rest = iter(args[1:])
    for arg in rest:
        if not arg.startswith("--"):
            patterns.append(arg)
            continue
        name = arg[2:]
        require(name in OPTIONS)
        commands, parse = OPTIONS[name]
        require(command in commands.split())
        require(name in REPEATED or name not in given)
        if parse is FLAG:
            given[name] = True
            continue
        value = next(rest, None)
        require(value is not None)
        if name in REPEATED:
            given.setdefault(name, []).append(parse(value))
        else:
            given[name] = parse(value)
    least, most = PATTERN_COUNTS[command]
    require(least <= len(patterns) and (most is None or len(patterns) <= most))
    require("text" in given and (command != "mark" or "into" in given))
    options = {"min": 1 if command == "count" else 2, **DEFAULTS, **given}
    return command, patterns, options


# ---------------------------------------------------------------- input

def read_file(path):
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("utf-8", "surrogateescape")
    except (OSError, ValueError):
        raise InputError()


class Text:
    def __init__(self, name, content, keep_case):
        self.name = name
        self.content = content
        matches = list(re.finditer(WORD, content))
        self.spans = [match.span() for match in matches]
        self.words = [match.group() if keep_case else match.group().lower()
                      for match in matches]
        self.sentences = []  # for each word the number of its sentence
        sentence = 0
        for index, (start, _) in enumerate(self.spans):
            if index and SENTENCE_END.search(content, self.spans[index - 1][1], start):
                sentence += 1
            self.sentences.append(sentence)


def shorten_path(path):
    while path.startswith("./"):
        path = path[2:].lstrip("/")
    return path.rstrip("/") or "."


def files_in(folder):
    """The paths of all texts in a folder and below it, in order."""
    def fail(error):
        raise InputError()

    paths = []
    for place, _, names in os.walk(folder, onerror=fail):
        for name in names:
            if name.endswith(".txt"):
                path = os.path.join(place, name)
                paths.append(path[2:] if folder == "." else path)
    return sorted(paths)


def read_texts(paths, keep_case):
    texts, seen = [], set()
    for path in map(shorten_path, paths):
        for name in files_in(path) if os.path.isdir(path) else [path]:
            identity = os.path.realpath(name)
            if identity not in seen:
                seen.add(identity)
                texts.append(Text(name, read_file(name), keep_case))
    require(texts)
    return texts


class Families:
    def __init__(self, paths, keep_case):
        self.members = {}  # head -> set of words
        self.heads = {}    # word -> head
        for path in paths:
            for line in read_file(path).split("\n"):
                if line.strip(BLANKS) and not line.startswith("#"):
                    self._add(line if keep_case else line.lower())

    def _add(self, line):
        match = re.fullmatch(r"(%s):(.*)" % WORD, line, re.DOTALL)
        require(match)
        head = match.group(1)
        words = split_blanks(match.group(2))
        require(words and all(re.fullmatch(WORD, word) for word in words))
        members = {head, *words}
        require(head not in self.members and not members & self.heads.keys())
        self.members[head] = members
        self.heads.update((word, head) for word in members)

    def replace(self, words):
        return [self.heads.get(word, word) for word in words]


def split_blanks(text):
    return [word for word in re.split(r"[ \t\r\n]+", text) if word]


def read_stop_words(paths, keep_case):
    words = set()
    for path in paths:
        content = read_file(path)
        words.update(split_blanks(content if keep_case else content.lower()))
    return words


# ---------------------------------------------------------------- patterns

class Item:
    """One item of a pattern; tells which words fit."""

    def __init__(self, text, families, keep_case):
        if not keep_case:
            text = text.lower()
        self.known = {}
        self.family = self.regex = None
        if text.startswith("@"):
            require(text[1:] in families.members)
            self.family = families.members[text[1:]]
        else:
            require(re.fullmatch(r"[A-Za-z0-9'*?-]+", text))
            text = re.sub(r"\*+", "*", text)
            self.regex = re.compile(text.replace("*", ".*").replace("?", "."))

    def fits(self, word):
        if self.family is not None:
            return word in self.family
        if word not in self.known:
            self.known[word] = self.regex.fullmatch(word) is not None
        return self.known[word]


def parse_patterns(patterns, families, keep_case):
    result = []
    for pattern in patterns:
        items = [Item(text, families, keep_case) for text in pattern.split(" ") if text]
        require(items)
        result.append(items)
    return result


def find_occurrences(text, patterns):
    """All occurrences in a text, by first word, shorter ones first."""
    found = set()
    words, sentences = text.words, text.sentences
    for items in patterns:
        for first in range(len(words) - len(items) + 1):
            end = first + len(items)
            if sentences[first] == sentences[end - 1] and all(
                    item.fits(words[first + i]) for i, item in enumerate(items)):
                found.add(Occurrence(first, end))
    return sorted(found)


def find_wanted(text, patterns, unwanted):
    """The occurrences without those with an unwanted pattern in their sentence."""
    bad = {text.sentences[found.first] for found in find_occurrences(text, unwanted)}
    return [found for found in find_occurrences(text, patterns)
            if text.sentences[found.first] not in bad]


# ---------------------------------------------------------------- lines

def make_lines(texts, patterns, unwanted, options):
    """Returns the lines to print and the number of occurrences."""
    entries = []  # (sort key, line)
    for index, text in enumerate(texts):
        occurrences = find_wanted(text, patterns, unwanted)
        if not occurrences:
            continue
        flat = " ".join(split_blanks(text.content))
        spans = [match.span() for match in re.finditer(WORD, flat)]
        line_ends = [match.start() for match in re.finditer("\n", text.content)]
        for found in occurrences:
            line = bisect_right(line_ends, text.spans[found.first][0]) + 1
            context = context_of(flat, spans[found.first][0], spans[found.end - 1][1],
                                 options["width"])
            key = (neighbours(text.words, found, options["sort"]), index, found)
            entries.append((key, "%s:%d: %s" % (text.name, line, context)))
    entries.sort()
    lines = [line for _, line in entries[:options["limit"]]]
    return lines + ["%d occurrences" % len(entries)], len(entries)


def context_of(flat, start, end, width):
    left = flat[max(0, start - width):start].rjust(width)
    return ("%s[%s]%s" % (left, flat[start:end], flat[end:end + width])).rstrip(" ")


def neighbours(words, found, side):
    """The three words next to an occurrence, nearest first; '' if missing."""
    if side == "text":
        return []
    if side == "left":
        near = words[max(0, found.first - 3):found.first][::-1]
    else:
        near = words[found.end:found.end + 3]
    return near + [""] * (3 - len(near))


# ---------------------------------------------------------------- lists

def hundredths(numerator, denominator):
    """A fraction with two decimals, halves rounded up."""
    units = (200 * numerator + denominator) // (2 * denominator)
    return "%d.%02d" % divmod(units, 100)


def select_rows(counts, options, is_stopped):
    """The (key, count) pairs to list, in order."""
    rows = [(key, count) for key, count in counts.items()
            if count >= options["min"] and not is_stopped(key)]
    rows.sort(key=lambda row: (-row[1], row[0]))
    return rows[:options["top"]]


def count_table(texts, patterns, families, stop_words, options):
    require(all(len(items) == 1 for items in patterns))
    size = sum(len(text.words) for text in texts)
    by_text = []
    for text in texts:
        words = [word for word in text.words
                 if not patterns or any(items[0].fits(word) for items in patterns)]
        by_text.append(Counter(families.replace(words)))
    totals = sum_counts(by_text)
    heading = ["word", "total", "rate", "texts"]
    if options["by-text"]:
        heading += [text.name for text in texts]
    rows = []
    for word, total in select_rows(totals, options, stop_words.__contains__):
        row = [word, total, hundredths(total * 1000, size),
               sum(word in counts for counts in by_text)]
        if options["by-text"]:
            row += [counts[word] for counts in by_text]
        rows.append(row)
    return Table(heading, rows)


def sum_counts(counters):
    total = Counter()
    for counter in counters:
        total.update(counter)
    return total


def pairs_table(texts, patterns, families, stop_words, options):
    near, totals = Counter(), Counter()
    for text in texts:
        words = families.replace(text.words)
        totals.update(words)
        near.update(words[index]
                    for index in near_words(text, patterns, options["span"]))
    size, near_size = totals.total(), near.total()
    rows = [[word, count, totals[word], hundredths(count * size, near_size * totals[word])]
            for word, count in select_rows(near, options, stop_words.__contains__)]
    return Table(["word", "near", "total", "ratio"], rows)


def near_words(text, patterns, span):
    """The numbers of the words near an occurrence but in none."""
    inside, near = set(), set()
    for first, end in find_occurrences(text, patterns):
        inside.update(range(first, end))
        around = range(max(0, first - span), min(len(text.words), end + span))
        near.update(index for index in around
                    if text.sentences[index] == text.sentences[first])
    return near - inside


def phrases_table(texts, patterns, families, stop_words, options):
    length = options["length"]
    by_text = []
    for text in texts:
        words = families.replace(text.words)
        starts = range(len(words) - length + 1)
        if patterns:
            starts = {start for first, end in find_occurrences(text, patterns)
                      for start in range(max(0, end - length), first + 1)
                      if start + length <= len(words)}
        by_text.append(Counter(
            tuple(words[start:start + length]) for start in starts
            if text.sentences[start] == text.sentences[start + length - 1]))

    def is_stopped(phrase):
        return phrase[0] in stop_words or phrase[-1] in stop_words

    joined = {" ".join(phrase): count for phrase, count in sum_counts(by_text).items()
              if not is_stopped(phrase)}
    rows = []
    for phrase, count in select_rows(joined, options, lambda _: False):
        key = tuple(phrase.split(" "))
        rows.append([phrase, count, sum(key in counts for counts in by_text)])
    return Table(["phrase", "count", "texts"], rows)


def format_table(table, form):
    rows = [[str(cell) for cell in row] for row in [table.heading] + table.rows]
    if form == "csv":
        return [",".join(map(quote_cell, row)) for row in rows]
    widths = [max(map(len, column)) for column in zip(*rows)]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        cells += [cell.rjust(width) for cell, width in zip(row[1:], widths[1:])]
        lines.append("  ".join(cells))
    return lines


def quote_cell(cell):
    if "," in cell or '"' in cell:
        return '"' + cell.replace('"', '""') + '"'
    return cell


TABLES = {"count": count_table, "pairs": pairs_table, "phrases": phrases_table}


# ---------------------------------------------------------------- mark

def mark_text(text, occurrences, before, after):
    """The marked copy and the number of marks."""
    parts, position, marks, free = [], 0, 0, 0
    # of those with the same first word the longest comes first
    for first, end in sorted(occurrences, key=lambda found: (found.first, -found.end)):
        if first < free:
            continue
        start, stop = text.spans[first][0], text.spans[end - 1][1]
        parts += [text.content[position:start], before, text.content[start:stop], after]
        position, free = stop, end
        marks += 1
    return "".join(parts) + text.content[position:], marks


def check_target(path, force):
    """Raise InputError if a copy cannot be written to this path."""
    if os.path.lexists(path):
        require(force and not os.path.isdir(path) and os.access(path, os.W_OK))
    folder = os.path.dirname(path) or "."
    while not os.path.lexists(folder):
        folder = os.path.dirname(folder) or "."
    require(os.path.isdir(folder) and os.access(folder, os.W_OK | os.X_OK))


def make_marks(texts, patterns, unwanted, options):
    """Writes the copies; returns the lines to print and the number of marks."""
    copies, lines, total = [], [], 0
    for text in texts:
        occurrences = find_wanted(text, patterns, unwanted)
        if occurrences:
            content, marks = mark_text(text, occurrences, options["open"], options["close"])
            copies.append((os.path.join(options["into"], text.name), content))
            lines.append("%s: %d" % (text.name, marks))
            total += marks
    for path, _ in copies:
        check_target(path, options["force"])
    for path, content in copies:
        try:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        except OSError:
            raise InputError()
        write_file(path, content)
    lines.append("%d marks in %d texts" % (total, len(copies)))
    return lines, total


# ---------------------------------------------------------------- program

def write_file(path, content):
    try:
        with open(path, "wb") as handle:
            handle.write(content.encode("utf-8", "surrogateescape"))
    except (OSError, ValueError):
        raise InputError()


def run(args):
    """Returns the exit status."""
    command, pattern_texts, options = parse_arguments(args)
    keep_case = options["case"]
    families = Families(options["group"], keep_case)
    patterns = parse_patterns(pattern_texts, families, keep_case)
    unwanted = parse_patterns(options["not"], families, keep_case)
    stop_words = read_stop_words(options["stop"], keep_case)
    texts = read_texts(options["text"], keep_case)
    if command == "lines":
        lines, found = make_lines(texts, patterns, unwanted, options)
    elif command == "mark":
        lines, found = make_marks(texts, patterns, unwanted, options)
    else:
        table = TABLES[command](texts, patterns, families, stop_words, options)
        lines, found = format_table(table, options["format"]), len(table.rows)
    result = "\n".join(lines) + "\n"
    if options["out"] is None:
        sys.stdout.write(result)
    else:
        write_file(options["out"], result)
    return 0 if found else 1


def main(args):
    try:
        return run(args)
    except InputError:
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    sys.set_int_max_str_digits(0)  # numbers may have any length
    sys.exit(main(sys.argv[1:]))
