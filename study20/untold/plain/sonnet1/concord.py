"""concord - look up words in a collection of texts (see concord.txt)."""
import os
import re
import sys
from bisect import bisect_right
from collections import Counter

WORD = r"[A-Za-z0-9]+(?:['\-][A-Za-z0-9]+)*"
COMMON = {"text", "group", "case"}
TABLE = COMMON | {"stop", "min", "top", "format", "out"}
ALLOWED = {
    "lines": COMMON | {"not", "width", "sort", "limit", "out"},
    "count": TABLE | {"by-text"},
    "pairs": TABLE | {"span"},
    "phrases": TABLE | {"length"},
    "mark": COMMON | {"not", "into", "open", "close", "force"},
}
FLAGS = {"case", "by-text", "force"}
REPEATABLE = {"text", "group", "not", "stop"}
NUMBERS = {"width": (0, 200), "limit": (1, None), "min": (1, None), "top": (1, None),
           "span": (1, 20), "length": (2, 9)}
CHOICES = {"sort": ("text", "left", "right"), "format": ("table", "csv")}


class Error(Exception):
    """A usage or input error (status 2)."""


def as_bytes_text(argument):
    """An argument as a string of its bytes, the way texts are read."""
    return os.fsencode(argument).decode("latin-1")


# ---- command line ---------------------------------------------------------

def parse_command_line(argv):
    if not argv or argv[0] not in ALLOWED:
        raise Error("unknown or missing command")
    command, patterns, options = argv[0], [], {}
    rest = iter(argv[1:])
    for argument in rest:
        if not argument.startswith("--"):
            patterns.append(argument)
            continue
        name = argument[2:]
        if name not in ALLOWED[command]:
            raise Error("unknown option %s" % argument)
        if name in options and name not in REPEATABLE:
            raise Error("repeated option %s" % argument)
        if name in FLAGS:
            options[name] = True
            continue
        value = next(rest, None)
        if value is None:
            raise Error("missing value for %s" % argument)
        if name in NUMBERS:
            low, high = NUMBERS[name]
            if not re.fullmatch(r"[0-9]+", value) or len(value) > 1000:
                raise Error("wrong value for %s" % argument)
            value = int(value)
            if value < low or (high is not None and value > high):
                raise Error("wrong value for %s" % argument)
        elif name in CHOICES and value not in CHOICES[name]:
            raise Error("wrong value for %s" % argument)
        if name in REPEATABLE:
            options.setdefault(name, []).append(value)
        else:
            options[name] = value
    if "text" not in options:
        raise Error("--text is needed")
    if command == "mark" and not options.get("into"):
        raise Error("--into is needed")
    if (command in ("lines", "mark") and not patterns) or (command == "pairs" and len(patterns) != 1):
        raise Error("wrong number of patterns")
    return command, patterns, options


# ---- input files ----------------------------------------------------------

def read_file(path):
    try:
        if not os.path.isfile(path) and os.path.exists(path) and not path.startswith("/dev/"):
            raise Error("not a file: %s" % path)
        with open(path, encoding="latin-1", newline="") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise Error("cannot read %s" % path)


def folder_files(path, root):
    """(name, path) of the .txt files in and below a folder, in ASCII order of the name."""
    def fail(error):
        raise Error("cannot read %s" % error.filename)

    found, seen = [], set()
    for folder, subfolders, files in os.walk(path, onerror=fail, followlinks=True):
        status = os.stat(folder)
        if (status.st_dev, status.st_ino) in seen:
            subfolders[:] = []
            continue
        seen.add((status.st_dev, status.st_ino))
        subfolders.sort()
        below = os.path.relpath(folder, path)
        for file in files:
            if file.endswith(".txt"):
                way = file if below == "." else below + "/" + file
                found.append((root + way, os.path.join(folder, file)))
    return sorted(found, key=lambda pair: os.fsencode(pair[0]))


class Text:
    def __init__(self, name, content, fold):
        self.name = name
        self.content = content
        self.words = []  # as they stand in the text
        self.spans = []  # (start, end) in the content
        self.flat_spans = []  # (start, end) in the text with single spaces
        self.sentences = []
        chunks = []
        length = previous_end = sentence = 0
        for chunk in re.finditer(r"[^ \t\r\n]+", content):
            start = length + 1 if chunks else 0
            for word in re.finditer(WORD, chunk[0]):
                begin, end = chunk.start() + word.start(), chunk.start() + word.end()
                if self.words and ends_sentence(content[previous_end:begin]):
                    sentence += 1
                previous_end = end
                self.words.append(word[0])
                self.spans.append((begin, end))
                self.flat_spans.append((start + word.start(), start + word.end()))
                self.sentences.append(sentence)
            chunks.append(chunk[0])
            length = start + len(chunk[0])
        self.flat = " ".join(chunks)
        self.line_starts = [0] + [m.end() for m in re.finditer(r"\r\n|\r|\n", content)]
        self.folded = [fold(word) for word in self.words]

    def line_of(self, position):
        return bisect_right(self.line_starts, position)


def ends_sentence(gap):
    if re.search(r"[.!?]", gap):
        return True
    return re.search(r"\n[ \t]*\n", gap.replace("\r\n", "\n").replace("\r", "\n")) is not None


def load_texts(paths, fold):
    texts, seen = [], set()
    for given in paths:
        if not given:
            raise Error("empty path")
        shown = given
        while shown.startswith("./"):
            shown = shown[2:]
        shown = shown.rstrip("/")
        if os.path.isdir(given):
            root = "" if shown in ("", ".") else shown + "/"
            files = folder_files(given, root)
        else:
            if given.endswith("/"):
                raise Error("not a folder: %s" % given)
            files = [(shown, given)]
        for name, path in files:
            content = read_file(path)
            status = os.stat(path)
            if (status.st_dev, status.st_ino) not in seen:
                seen.add((status.st_dev, status.st_ino))
                texts.append(Text(name, content, fold))
    if not texts:
        raise Error("no text")
    return texts


class Families:
    def __init__(self, paths, fold):
        self.head_of = {}  # word -> head
        self.members = {}  # head -> words
        for path in paths:
            for line in re.split(r"\r\n|\r|\n", read_file(path)):
                if line.startswith("#") or not line.strip(" \t"):
                    continue
                self.add(line, fold, path)

    def add(self, line, fold, path):
        match = re.fullmatch(r"(%s):(.*)" % WORD, line)
        words = match and [w for w in re.split(r"[ \t]+", match[2]) if w]
        if not words or not all(re.fullmatch(WORD, w) for w in words):
            raise Error("malformed group file %s" % path)
        head = fold(match[1])
        if head in self.members:
            raise Error("two lines for %s" % head)
        family = {head} | {fold(w) for w in words}
        for word in family:
            if word in self.head_of:
                raise Error("%s is in two families" % word)
            self.head_of[word] = head
        self.members[head] = family


# ---- patterns -------------------------------------------------------------

def compile_item(item, families, fold):
    """An item -> test(folded word)."""
    if item.startswith("@"):
        family = families.members.get(fold(item[1:]))
        if family is None:
            raise Error("unknown family %s" % item)
        return family.__contains__
    if not re.fullmatch(r"[A-Za-z0-9'\-*?]+", item):
        raise Error("malformed pattern")
    item = re.sub(r"\*+", "*", fold(item))
    regex = re.compile("".join(".*" if c == "*" else "." if c == "?" else re.escape(c)
                               for c in item))
    return lambda word: regex.fullmatch(word) is not None


def compile_pattern(pattern, families, fold):
    items = [i for i in pattern.split(" ") if i]
    if not items:
        raise Error("empty pattern")
    return [compile_item(i, families, fold) for i in items]


def occurrences(text, patterns):
    """(first word, last word) of every occurrence, in order."""
    found = set()
    for pattern in patterns:
        size = len(pattern)
        for first in range(len(text.words) - size + 1):
            last = first + size - 1
            if text.sentences[first] == text.sentences[last] and all(
                    test(text.folded[first + i]) for i, test in enumerate(pattern)):
                found.add((first, last))
    return sorted(found)


def wanted_occurrences(text, patterns, excluded):
    barred = {text.sentences[first] for first, _ in occurrences(text, excluded)}
    return [o for o in occurrences(text, patterns) if text.sentences[o[0]] not in barred]


# ---- commands -------------------------------------------------------------

def command_lines(texts, patterns, excluded, options):
    width, order = options.get("width", 30), options.get("sort", "text")
    hits = []
    for index, text in enumerate(texts):
        for first, last in wanted_occurrences(text, patterns, excluded):
            if order == "left":
                around = [first - 1, first - 2, first - 3]
            elif order == "right":
                around = [last + 1, last + 2, last + 3]
            else:
                around = []
            key = [text.folded[i] if 0 <= i < len(text.words) else "" for i in around]
            hits.append((key, index, first, last))
    hits.sort()
    lines = []
    for _, index, first, last in hits[:options.get("limit")]:
        text = texts[index]
        start, end = text.flat_spans[first][0], text.flat_spans[last][1]
        line = "%s:%d: %s[%s]%s" % (
            as_bytes_text(text.name), text.line_of(text.spans[first][0]),
            text.flat[max(0, start - width):start].rjust(width),
            text.flat[start:end], text.flat[end:end + width])
        lines.append(line.rstrip(" "))
    lines.append("%d occurrences" % len(hits))
    return lines, bool(hits)


def decimals(numerator, denominator):
    hundredths = (numerator * 200 + denominator) // (2 * denominator)
    return "%d.%02d" % divmod(hundredths, 100)


def count_rows(texts, heads, patterns):
    counts = []
    for text, words in zip(texts, heads):
        counts.append(Counter(
            head for head, word in zip(words, text.folded)
            if not patterns or any(pattern[0](word) for pattern in patterns)))
    total = sum(counts, Counter())
    everything = sum(len(words) for words in heads)
    for word, number in total.items():
        yield word, number, [decimals(number * 1000, everything),
                             str(sum(1 for c in counts if word in c))], [c[word] for c in counts]


def pair_rows(texts, heads, pattern, span):
    near, total = Counter(), Counter()
    for text, words in zip(texts, heads):
        total.update(words)
        found = occurrences(text, [pattern])
        inside = {i for first, last in found for i in range(first, last + 1)}
        close = set()
        for first, last in found:
            for edge, positions in ((first, range(max(0, first - span), first)),
                                    (last, range(last + 1, min(len(words), last + span + 1)))):
                close.update(i for i in positions
                             if i not in inside and text.sentences[i] == text.sentences[edge])
        near.update(words[i] for i in close)
    all_near, everything = sum(near.values()), sum(total.values())
    for word, number in near.items():
        yield word, number, [str(total[word]),
                             decimals(number * everything, all_near * total[word])]


def phrase_rows(texts, heads, patterns, length, stop):
    count, where = Counter(), {}
    for index, (text, words) in enumerate(zip(texts, heads)):
        found = occurrences(text, patterns)
        starts_needed = None
        if patterns:
            starts_needed = set()
            for first, last in found:
                starts_needed.update(range(max(0, last - length + 1), first + 1))
        for start in range(len(words) - length + 1):
            end = start + length - 1
            if text.sentences[start] != text.sentences[end]:
                continue
            if starts_needed is not None and start not in starts_needed:
                continue
            if words[start] in stop or words[end] in stop:
                continue
            phrase = " ".join(words[start:end + 1])
            count[phrase] += 1
            where.setdefault(phrase, set()).add(index)
    for phrase, number in count.items():
        yield phrase, number, [str(len(where[phrase]))]


def layout(rows, form):
    if form == "csv":
        return [",".join('"%s"' % c.replace('"', '""') if "," in c or '"' in c else c
                         for c in row) for row in rows]
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join([row[0].ljust(widths[0])]
                      + [c.rjust(w) for c, w in zip(row[1:], widths[1:])]).rstrip(" ")
            for row in rows]


def command_table(command, texts, families, patterns, options, fold):
    heads = [[families.head_of.get(word, word) for word in text.folded] for text in texts]
    stop = set()
    for path in options.get("stop", []):
        stop.update(fold(w) for w in re.split(r"[ \t\r\n]+", read_file(path)) if w)
    by_text = options.get("by-text", False)
    if command == "count":
        if any(len(p) != 1 for p in patterns):
            raise Error("count takes patterns of one item")
        header = ["word", "total", "rate", "texts"]
        if by_text:
            header += [as_bytes_text(t.name) for t in texts]
        rows = [(w, n, rest + ([str(c) for c in each] if by_text else []))
                for w, n, rest, each in count_rows(texts, heads, patterns) if w not in stop]
    elif command == "pairs":
        header = ["word", "near", "total", "ratio"]
        rows = [r for r in pair_rows(texts, heads, patterns[0], options.get("span", 4))
                if r[0] not in stop]
    else:
        header = ["phrase", "count", "texts"]
        rows = list(phrase_rows(texts, heads, patterns, options.get("length", 3), stop))
    least = options.get("min", 1 if command == "count" else 2)
    rows = sorted((r for r in rows if r[1] >= least), key=lambda r: (-r[1], r[0]))
    rows = rows[:options.get("top")]
    cells = [header] + [[word, str(number)] + rest for word, number, rest in rows]
    return layout(cells, options.get("format", "table")), bool(rows)


def marked_copy(text, found, opening, closing):
    pieces, done, marks, free = [], 0, 0, 0
    for first, last in sorted(found, key=lambda o: (o[0], -o[1])):
        if first < free:
            continue
        start, end = text.spans[first][0], text.spans[last][1]
        pieces += [text.content[done:start], opening, text.content[start:end], closing]
        done, marks, free = end, marks + 1, last + 1
    pieces.append(text.content[done:])
    return "".join(pieces), marks


def check_target(path, force):
    """Raise unless the file can be written, making folders as needed."""
    if os.path.isdir(path):
        raise Error("a folder is in the way: %s" % path)
    if os.path.lexists(path):
        if not force:
            raise Error("%s exists" % path)
        if not os.access(path, os.W_OK):
            raise Error("cannot write %s" % path)
    parent = os.path.dirname(path)
    while parent and not os.path.lexists(parent):
        parent = os.path.dirname(parent)
    parent = parent or "."
    if not os.path.isdir(parent):
        raise Error("a file is in the way: %s" % parent)
    if not os.access(parent, os.W_OK | os.X_OK):
        raise Error("cannot write in %s" % parent)


def command_mark(texts, patterns, excluded, options):
    opening = as_bytes_text(options.get("open", "["))
    closing = as_bytes_text(options.get("close", "]"))
    copies, report, total = [], [], 0
    for text in texts:
        found = wanted_occurrences(text, patterns, excluded)
        if found:
            content, marks = marked_copy(text, found, opening, closing)
            copies.append((os.path.join(options["into"], text.name), content))
            report.append("%s: %d" % (as_bytes_text(text.name), marks))
            total += marks
    for path, _ in copies:
        check_target(path, options.get("force", False))
    try:
        for path, content in copies:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "w", encoding="latin-1", newline="") as handle:
                handle.write(content)
    except (OSError, ValueError) as error:
        raise Error("cannot write: %s" % error)
    report.append("%d marks in %d texts" % (total, len(copies)))
    return report, bool(copies)


def run(argv):
    command, raw_patterns, options = parse_command_line(argv)
    if options.get("case"):
        def fold(word):
            return word
    else:
        fold = str.lower
    families = Families(options.get("group", []), fold)
    patterns = [compile_pattern(p, families, fold) for p in raw_patterns]
    excluded = [compile_pattern(p, families, fold) for p in options.get("not", [])]
    texts = load_texts(options["text"], fold)
    if command == "lines":
        lines, found = command_lines(texts, patterns, excluded, options)
    elif command == "mark":
        lines, found = command_mark(texts, patterns, excluded, options)
    else:
        lines, found = command_table(command, texts, families, patterns, options, fold)
    result = "".join(line + "\n" for line in lines).encode("latin-1")
    if "out" in options:
        try:
            with open(options["out"], "wb") as handle:
                handle.write(result)
        except (OSError, ValueError):
            raise Error("cannot write %s" % options["out"])
    else:
        sys.stdout.buffer.write(result)
    return 0 if found else 1


def main(argv):
    try:
        return run(argv)
    except Error as error:
        print("concord: %s" % error.args[0].encode("utf-8", "replace").decode(), file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
