#!/usr/bin/env python3
"""concord: look up words in a collection of texts (see concord.txt)."""
import bisect
import os
import re
import sys

WORD = r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*"
WORD_RE = re.compile(WORD)
GROUP_LINE = re.compile(r"(%s):(.*)\Z" % WORD)
ITEM = re.compile(r"[A-Za-z0-9'*?-]+\Z")
SENTENCE_END = re.compile(r"[.!?]|\n[ \t\r]*\n")
CHUNK = re.compile(r"[^ \t\r\n]+")

# option -> (commands that have it, takes a value, repeatable)
OPTIONS = {
    "--text": ("lcphm", True, True),
    "--group": ("lcphm", True, True),
    "--case": ("lcphm", False, False),
    "--not": ("lm", True, True),
    "--width": ("l", True, False),
    "--sort": ("l", True, False),
    "--limit": ("l", True, False),
    "--stop": ("cph", True, True),
    "--min": ("cph", True, False),
    "--top": ("cph", True, False),
    "--format": ("cph", True, False),
    "--by-text": ("c", False, False),
    "--span": ("p", True, False),
    "--length": ("h", True, False),
    "--out": ("lcph", True, False),
    "--into": ("m", True, False),
    "--open": ("m", True, False),
    "--close": ("m", True, False),
    "--force": ("m", False, False),
}
# command -> (letter, fewest patterns, most patterns)
COMMANDS = {
    "lines": ("l", 1, None),
    "count": ("c", 0, None),
    "pairs": ("p", 1, 1),
    "phrases": ("h", 0, None),
    "mark": ("m", 1, None),
}


class Failure(Exception):
    """A usage or input error."""


def parse_command_line(argv):
    if not argv or argv[0] not in COMMANDS:
        raise Failure("unknown or missing command")
    letter, fewest, most = COMMANDS[argv[0]]
    patterns = []
    options = {}
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("--"):
            patterns.append(arg)
            continue
        if arg not in OPTIONS or letter not in OPTIONS[arg][0]:
            raise Failure("unknown option %s" % arg)
        _, has_value, repeatable = OPTIONS[arg]
        value = True
        if has_value:
            value = next(rest, None)
            if value is None:
                raise Failure("missing value for %s" % arg)
        if repeatable:
            options.setdefault(arg, []).append(value)
        elif arg in options:
            raise Failure("repeated option %s" % arg)
        else:
            options[arg] = value
    if len(patterns) < fewest or (most is not None and len(patterns) > most):
        raise Failure("wrong number of patterns")
    if "--text" not in options or (letter == "m" and not options.get("--into")):
        raise Failure("missing --text or --into")

    def number(name, default, low, high=None):
        if name not in options:
            return default
        text = options[name]
        if not re.match(r"[0-9]+\Z", text):
            raise Failure("bad number")
        value = int(text[:18])
        if value < low or (high is not None and value > high):
            raise Failure("number out of range")
        return value

    options["--width"] = number("--width", 30, 0, 200)
    options["--limit"] = number("--limit", None, 1)
    options["--min"] = number("--min", 1 if letter == "c" else 2, 1)
    options["--top"] = number("--top", None, 1)
    options["--span"] = number("--span", 4, 1, 20)
    options["--length"] = number("--length", 3, 2, 9)
    if options.setdefault("--sort", "text") not in ("text", "left", "right"):
        raise Failure("bad --sort")
    if options.setdefault("--format", "table") not in ("table", "csv"):
        raise Failure("bad --format")
    return argv[0], patterns, options


def read_file(path):
    try:
        if not os.path.isfile(path) and os.path.isdir(path):
            raise Failure("%s is a folder" % path)
        with open(path, "rb") as handle:
            return handle.read().decode("latin-1")
    except (OSError, ValueError):
        raise Failure("cannot read %s" % path)


class Text:
    def __init__(self, name, content, fold):
        self.name = name
        self.content = content
        matches = list(WORD_RE.finditer(content))
        self.spans = [m.span() for m in matches]
        self.words = [m.group() for m in matches]
        self.folded = [fold(w) for w in self.words]
        self.sentence = []
        current = 0
        for i, (start, _) in enumerate(self.spans):
            if i and SENTENCE_END.search(content, self.spans[i - 1][1], start):
                current += 1
            self.sentence.append(current)


def text_names(path):
    """The names of the texts that one --text PATH stands for."""
    while path.startswith("./"):
        path = path[2:]
    path = path.rstrip("/") or "."
    if not os.path.isdir(path):
        return [path]

    def fail(error):
        raise Failure("cannot read %s" % error.filename)

    names = []
    for folder, _, files in os.walk(path, onerror=fail):
        for name in files:
            if name.endswith(".txt"):
                full = os.path.join(folder, name)
                if full.startswith("./"):
                    full = full[2:]
                names.append(full)
    return sorted(names)


def load_texts(paths, fold):
    texts = []
    seen = set()
    for path in paths:
        if not path:
            raise Failure("empty path")
        for name in text_names(path):
            real = os.path.realpath(name)
            if real not in seen:
                seen.add(real)
                texts.append(Text(name, read_file(name), fold))
    if not texts:
        raise Failure("no text")
    return texts


def load_groups(paths, fold):
    """Returns (HEAD -> family, word -> HEAD)."""
    families = {}
    head_of = {}
    for path in paths:
        for line in read_file(path).split("\n"):
            line = line.rstrip("\r")
            if line.startswith("#") or not line.strip(" \t"):
                continue
            match = GROUP_LINE.match(line)
            words = match.group(2).split() if match else []
            if not words or not all(WORD_RE.fullmatch(w) for w in words):
                raise Failure("malformed group file %s" % path)
            head = fold(match.group(1))
            if head in families:
                raise Failure("two lines for %s" % head)
            families[head] = {head} | {fold(w) for w in words}
            for word in families[head]:
                if word in head_of:
                    raise Failure("%s is in two families" % word)
                head_of[word] = head
    return families, head_of


def compile_pattern(text, families, fold):
    """A list of predicates on a folded word."""
    items = [item for item in text.split(" ") if item]
    if not items:
        raise Failure("empty pattern")
    tests = []
    for item in items:
        if item.startswith("@"):
            family = families.get(fold(item[1:]))
            if family is None:
                raise Failure("no family %s" % item[1:])
            tests.append(family.__contains__)
        elif ITEM.match(item):
            # collapse runs of * so that matching stays fast
            parts = re.sub(r"\*+", "*", fold(item))
            expression = "".join(".*" if c == "*" else "." if c == "?" else re.escape(c)
                                 for c in parts)
            tests.append(re.compile(expression).fullmatch)
        else:
            raise Failure("malformed pattern %s" % text)
    return tests


def occurrences(text, patterns):
    """All places where a pattern fits, as sorted (first, last) word numbers."""
    found = set()
    for tests in patterns:
        length = len(tests)
        for i in range(len(text.words) - length + 1):
            last = i + length - 1
            if text.sentence[i] != text.sentence[last]:
                continue
            if all(test(text.folded[i + k]) for k, test in enumerate(tests)):
                found.add((i, last))
    return sorted(found)


def kept_occurrences(text, patterns, excluded):
    barred = {text.sentence[i] for i, _ in occurrences(text, excluded)}
    return [(i, j) for i, j in occurrences(text, patterns)
            if text.sentence[i] not in barred]


def do_lines(texts, patterns, excluded, options):
    width = options["--width"]
    order = options["--sort"]
    found = []
    for number, text in enumerate(texts):
        for first, last in kept_occurrences(text, patterns, excluded):
            if order == "left":
                context = [text.folded[k] if k >= 0 else ""
                           for k in range(first - 1, first - 4, -1)]
            elif order == "right":
                context = [text.folded[k] if k < len(text.words) else ""
                           for k in range(last + 1, last + 4)]
            else:
                context = []
            found.append((context, number, first, last))
    found.sort()
    layouts = {}
    result = []
    for _, number, first, last in found[:options["--limit"]]:
        text = texts[number]
        if number not in layouts:
            origins, targets, pieces, at = [], [], [], 0
            for chunk in CHUNK.finditer(text.content):
                origins.append(chunk.start())
                targets.append(at)
                pieces.append(chunk.group())
                at += len(chunk.group()) + 1
            newlines = [m.start() for m in re.finditer("\n", text.content)]
            layouts[number] = (origins, targets, " ".join(pieces), newlines)
        origins, targets, flat, newlines = layouts[number]

        def place(offset):
            k = bisect.bisect_right(origins, offset) - 1
            return targets[k] + offset - origins[k]

        start = place(text.spans[first][0])
        word_start, word_end = text.spans[last]
        end = place(word_start) + word_end - word_start
        line = bisect.bisect_left(newlines, text.spans[first][0]) + 1
        left = flat[max(0, start - width):start].rjust(width)
        row = "%s:%d: %s[%s]%s" % (text.name, line, left, flat[start:end],
                                   flat[end:end + width])
        result.append(row.rstrip(" "))
    result.append("%d occurrences" % len(found))
    return result, bool(found)


def two_decimals(numerator, denominator):
    hundredths = (numerator * 200 + denominator) // (2 * denominator)
    return "%d.%02d" % divmod(hundredths, 100)


def select_rows(rows, options, stopped):
    """rows are lists whose first entry is the word and second a number."""
    rows = [r for r in rows if r[1] >= options["--min"] and not stopped(r[0])]
    rows.sort(key=lambda r: (-r[1], r[0]))
    return rows[:options["--top"]]


def format_table(header, rows, style):
    table = [header] + [[str(cell) for cell in row] for row in rows]
    if style == "csv":
        def quote(cell):
            if "," in cell or '"' in cell:
                return '"%s"' % cell.replace('"', '""')
            return cell
        return [",".join(quote(c) for c in row) for row in table]
    widths = [max(len(row[i]) for row in table) for i in range(len(header))]
    return ["  ".join([row[0].ljust(widths[0])] +
                      [c.rjust(w) for c, w in zip(row[1:], widths[1:])]).rstrip(" ")
            for row in table]


def do_count(texts, patterns, heads, options, stop):
    if any(len(p) != 1 for p in patterns):
        raise Failure("count takes patterns of one item")
    counts = {}  # word -> frequency in each text
    for number, text in enumerate(texts):
        for word, head in zip(text.folded, heads[number]):
            if patterns and not any(p[0](word) for p in patterns):
                continue
            counts.setdefault(head, [0] * len(texts))[number] += 1
    words = sum(len(t.words) for t in texts)
    rows = []
    for word, per_text in counts.items():
        total = sum(per_text)
        row = [word, total, two_decimals(total * 1000, words),
               sum(1 for c in per_text if c)]
        if "--by-text" in options:
            row += per_text
        rows.append(row)
    header = ["word", "total", "rate", "texts"]
    if "--by-text" in options:
        header += [t.name for t in texts]
    return header, select_rows(rows, options, stop.__contains__)


def do_pairs(texts, patterns, heads, options, stop):
    span = options["--span"]
    near = {}
    total = {}
    for number, text in enumerate(texts):
        for head in heads[number]:
            total[head] = total.get(head, 0) + 1
        found = occurrences(text, patterns)
        inside = {k for i, j in found for k in range(i, j + 1)}
        close = set()
        for i, j in found:
            for k in range(max(0, i - span), min(len(text.words), j + span + 1)):
                if text.sentence[k] == text.sentence[i] and k not in inside:
                    close.add(k)
        for k in close:
            head = heads[number][k]
            near[head] = near.get(head, 0) + 1
    all_words = sum(total.values())
    all_near = sum(near.values())
    rows = [[word, count, total[word],
             two_decimals(count * all_words, all_near * total[word])]
            for word, count in near.items()]
    return ["word", "near", "total", "ratio"], select_rows(rows, options, stop.__contains__)


def do_phrases(texts, patterns, heads, options, stop):
    length = options["--length"]
    counts = {}
    for number, text in enumerate(texts):
        found = occurrences(text, patterns)
        starts = set()
        for i, j in found:
            starts.update(range(j - length + 1, i + 1))
        for k in range(len(text.words) - length + 1):
            if text.sentence[k] != text.sentence[k + length - 1]:
                continue
            if patterns and k not in starts:
                continue
            words = heads[number][k:k + length]
            if words[0] in stop or words[-1] in stop:
                continue
            entry = counts.setdefault(" ".join(words), [0, set()])
            entry[0] += 1
            entry[1].add(number)
    rows = [[phrase, count, len(where)] for phrase, (count, where) in counts.items()]
    return ["phrase", "count", "texts"], select_rows(rows, options, lambda p: False)


def check_target(path, force):
    if os.path.isdir(path):
        raise Failure("%s is a folder" % path)
    if os.path.lexists(path):
        if not force:
            raise Failure("%s exists" % path)
        if not os.access(path, os.W_OK):
            raise Failure("cannot write %s" % path)
    folder = os.path.dirname(path)
    while folder and not os.path.lexists(folder):
        folder = os.path.dirname(folder)
    folder = folder or "."
    if not os.path.isdir(folder) or not os.access(folder, os.W_OK | os.X_OK):
        raise Failure("cannot make %s" % path)


def do_mark(texts, patterns, excluded, options):
    opening = os.fsencode(options.get("--open", "["))
    closing = os.fsencode(options.get("--close", "]"))
    copies = []
    for text in texts:
        pieces = []
        done, previous, marks = 0, -1, 0
        found = kept_occurrences(text, patterns, excluded)
        for first, last in sorted(found, key=lambda o: (o[0], -o[1])):
            if first <= previous:
                continue
            start, end = text.spans[first][0], text.spans[last][1]
            pieces += [text.content[done:start].encode("latin-1"), opening,
                       text.content[start:end].encode("latin-1"), closing]
            done, previous, marks = end, last, marks + 1
        if marks:
            pieces.append(text.content[done:].encode("latin-1"))
            path = os.path.join(options["--into"], text.name)
            copies.append((path, b"".join(pieces), text.name, marks))
    for path, _, _, _ in copies:
        check_target(path, "--force" in options)
    result = []
    try:
        for path, data, name, marks in copies:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            with open(path, "wb") as handle:
                handle.write(data)
            result.append("%s: %d" % (name, marks))
    except OSError as error:
        raise Failure("cannot write: %s" % error)
    result.append("%d marks in %d texts" % (sum(c[3] for c in copies), len(copies)))
    return result, bool(copies)


def run(argv):
    command, pattern_texts, options = parse_command_line(argv)
    if "--case" in options:
        def fold(word):
            return word
    else:
        fold = str.lower
    families, head_of = load_groups(options.get("--group", []), fold)
    patterns = [compile_pattern(p, families, fold) for p in pattern_texts]
    excluded = [compile_pattern(p, families, fold) for p in options.get("--not", [])]
    stop = set()
    for path in options.get("--stop", []):
        stop.update(fold(w) for w in read_file(path).split())
    texts = load_texts(options["--text"], fold)

    if command == "mark":
        result, found = do_mark(texts, patterns, excluded, options)
    elif command == "lines":
        result, found = do_lines(texts, patterns, excluded, options)
    else:
        heads = [[head_of.get(w, w) for w in t.folded] for t in texts]
        function = {"count": do_count, "pairs": do_pairs, "phrases": do_phrases}[command]
        header, rows = function(texts, patterns, heads, options, stop)
        result, found = format_table(header, rows, options["--format"]), bool(rows)

    output = "".join(line + "\n" for line in result)
    if "--out" in options:
        try:
            with open(options["--out"], "wb") as handle:
                handle.write(output.encode("utf-8", "surrogateescape"))
        except (OSError, ValueError):
            raise Failure("cannot write %s" % options["--out"])
    else:
        sys.stdout.reconfigure(errors="surrogateescape")
        sys.stdout.write(output)
    return 0 if found else 1


def main():
    try:
        return run(sys.argv[1:])
    except Failure as error:
        print("concord: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
