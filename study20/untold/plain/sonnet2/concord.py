#!/usr/bin/env python3
"""Look up words in a collection of texts: concord.py COMMAND [PATTERN ...] [OPTIONS]"""
import os
import re
import sys

WORD = re.compile(r"[A-Za-z0-9]+(?:['\-][A-Za-z0-9]+)*")
BREAK = re.compile(r"[.!?]|\n[ \t\r]*\n")

# option -> (commands that have it, takes a value, repeatable)
OPTIONS = {
    "--text": ("lcphm", True, True), "--group": ("lcphm", True, True),
    "--case": ("lcphm", False, False), "--not": ("lm", True, True),
    "--width": ("l", True, False), "--sort": ("l", True, False),
    "--limit": ("l", True, False), "--stop": ("cph", True, True),
    "--min": ("cph", True, False), "--top": ("cph", True, False),
    "--format": ("cph", True, False), "--by-text": ("c", False, False),
    "--span": ("p", True, False), "--length": ("h", True, False),
    "--out": ("lcph", True, False), "--into": ("m", True, False),
    "--open": ("m", True, False), "--close": ("m", True, False),
    "--force": ("m", False, False),
}
COMMANDS = {"lines": "l", "count": "c", "pairs": "p", "phrases": "h", "mark": "m"}
NUMBERS = {"--width": (0, 200), "--limit": (1, None), "--min": (1, None), "--top": (1, None),
           "--span": (1, 20), "--length": (2, 9)}
CHOICES = {"--sort": ("text", "left", "right"), "--format": ("table", "csv")}


class Fail(Exception):
    """A usage or input error: status 2."""


def require(condition, message):
    if not condition:
        raise Fail(message)


def read_file(path):
    try:
        with open(path, "rb") as handle:
            return handle.read().decode("latin-1")
    except (OSError, ValueError) as error:
        raise Fail("cannot read %s: %s" % (path, error))


def parse_arguments(argv):
    require(argv and argv[0] in COMMANDS, "unknown or missing command")
    command = COMMANDS[argv[0]]
    patterns, options = [], {}
    rest = iter(argv[1:])
    for arg in rest:
        if not arg.startswith("--"):
            patterns.append(arg)
            continue
        require(arg in OPTIONS and command in OPTIONS[arg][0], "unknown option %s" % arg)
        _, has_value, repeatable = OPTIONS[arg]
        require(repeatable or arg not in options, "repeated option %s" % arg)
        value = True
        if has_value:
            value = next(rest, None)
            require(value is not None, "missing value for %s" % arg)
        if arg in NUMBERS:
            low, high = NUMBERS[arg]
            require(re.fullmatch(r"[0-9]+", value), "not a number: %s" % value)
            value = int(value[-4000:]) if len(value.lstrip("0")) < 18 else 10 ** 18
            require(value >= low and (high is None or value <= high), "bad value for %s" % arg)
        if arg in CHOICES:
            require(value in CHOICES[arg], "bad value for %s" % arg)
        if repeatable:
            options.setdefault(arg, []).append(value)
        else:
            options[arg] = value
    require("--text" in options, "--text is needed")
    require(command != "m" or "--into" in options, "--into is needed")
    require(command not in "lm" or patterns, "a PATTERN is needed")
    require(command != "p" or len(patterns) == 1, "pairs takes one PATTERN")
    return command, patterns, options


class Families:
    def __init__(self, paths, case):
        self.head_of = {}
        self.members = {}
        for path in paths:
            for line in read_file(path).split("\n"):
                if line.startswith("#") or not line.strip():
                    continue
                head, colon, rest = line.partition(":")
                words = rest.split()
                require(colon and WORD.fullmatch(head) and words
                        and all(WORD.fullmatch(w) for w in words), "malformed group file %s" % path)
                if not case:
                    head, words = head.lower(), [w.lower() for w in words]
                require(head not in self.members, "HEAD with two lines: %s" % head)
                family = {head, *words}
                for word in family:
                    require(word not in self.head_of, "word in two families: %s" % word)
                    self.head_of[word] = head
                self.members[head] = family


class Pattern:
    def __init__(self, text, families, case):
        items = [i for i in text.split(" ") if i]
        require(items, "empty PATTERN")
        self.tests = []
        for item in items:
            if item.startswith("@"):
                head = item[1:] if case else item[1:].lower()
                require(head in families.members, "no family %s" % item)
                self.tests.append(families.members[head].__contains__)
            else:
                require(re.fullmatch(r"[A-Za-z0-9'\-*?]+", item), "malformed PATTERN %s" % text)
                if not case:
                    item = item.lower()
                # Runs of * are one *, which keeps matching fast.
                item = re.sub(r"\*+", "*", item)
                regex = "".join({"*": ".*", "?": "."}.get(c, re.escape(c)) for c in item)
                self.tests.append(re.compile(regex).fullmatch)

    def places(self, text):
        """(first word, last word) of every occurrence in the text."""
        size = len(self.tests)
        for start in range(len(text.keys) - size + 1):
            end = start + size - 1
            if (text.sentence[start] == text.sentence[end]
                    and all(test(text.keys[start + i]) for i, test in enumerate(self.tests))):
                yield start, end


class Text:
    def __init__(self, name, path, families, case):
        self.name = name
        self.content = read_file(path)
        self.spans, self.keys, self.sentence = [], [], []
        sentence, previous = 0, 0
        for match in WORD.finditer(self.content):
            if self.spans and BREAK.search(self.content, previous, match.start()):
                sentence += 1
            previous = match.end()
            self.spans.append(match.span())
            self.keys.append(match.group() if case else match.group().lower())
            self.sentence.append(sentence)
        self.heads = [families.head_of.get(k, k) for k in self.keys]


def find_files(paths):
    """(name, path) of every text, each file once."""
    result, seen = [], set()

    def fail(error):
        raise Fail("cannot read folder: %s" % error)

    for given in paths:
        require(given != "", "empty PATH")
        clean = given
        while clean.startswith("./"):
            clean = clean[2:]
        clean = clean.rstrip("/") or "."
        if os.path.isdir(given):
            found = []
            for folder, _, names in os.walk(given, onerror=fail):
                for name in names:
                    full = os.path.join(folder, name)
                    if name.endswith(".txt") and os.path.isfile(full):
                        below = os.path.relpath(full, given)
                        found.append((below if clean == "." else clean + "/" + below, full))
            found.sort()
        else:
            require(os.path.isfile(given), "no such file or folder: %s" % given)
            found = [(clean, given)]
        for name, full in found:
            real = os.path.realpath(full)
            if real not in seen:
                seen.add(real)
                result.append((name, full))
    require(result, "no text at all")
    return result


class Corpus:
    def __init__(self, patterns, options):
        self.case = "--case" in options
        self.families = Families(options.get("--group", []), self.case)
        self.patterns = [Pattern(p, self.families, self.case) for p in patterns]
        self.excluded = [Pattern(p, self.families, self.case) for p in options.get("--not", [])]
        self.stop = set()
        for path in options.get("--stop", []):
            for word in read_file(path).split():
                self.stop.add(word if self.case else word.lower())
        self.texts = [Text(name, path, self.families, self.case)
                      for name, path in find_files(options["--text"])]

    def occurrences(self, text):
        """Sorted (first, last) word indexes, without those ruled out by --not."""
        found = {place for pattern in self.patterns for place in pattern.places(text)}
        banned = {text.sentence[start] for p in self.excluded for start, _ in p.places(text)}
        return sorted(o for o in found if text.sentence[o[0]] not in banned)


def normalize(text):
    """The text with white space runs as one space, and the word spans in it."""
    chunks, spans = [], []
    length, word = 0, 0
    for chunk in re.finditer(r"\S+", text.content, re.ASCII):
        start = length + 1 if chunks else 0
        chunks.append(chunk.group())
        length = start + len(chunk.group())
        while word < len(text.spans) and text.spans[word][0] < chunk.end():
            first, last = text.spans[word]
            spans.append((start + first - chunk.start(), start + last - chunk.start()))
            word += 1
    return " ".join(chunks), spans


def lines_command(corpus, options):
    width = options.get("--width", 30)
    order = options.get("--sort", "text")
    found = []
    for number, text in enumerate(corpus.texts):
        occurrences = corpus.occurrences(text)
        if not occurrences:
            continue
        flat, spans = normalize(text)
        line, counted = 1, 0
        for first, last in occurrences:
            offset = text.spans[first][0]
            line += text.content.count("\n", counted, offset)
            counted = offset
            start, end = spans[first][0], spans[last][1]
            left = flat[max(0, start - width):start].rjust(width)
            output = "%s:%d: %s[%s]%s" % (text.name, line, left, flat[start:end],
                                          flat[end:end + width])
            if order == "left":
                context = [text.keys[i] if i >= 0 else ""
                           for i in (first - 1, first - 2, first - 3)]
            elif order == "right":
                context = [text.keys[i] if i < len(text.keys) else ""
                           for i in (last + 1, last + 2, last + 3)]
            else:
                context = []
            found.append(((context, number, first, last), output.rstrip(" ")))
    found.sort()
    shown = found[:options.get("--limit", len(found))]
    result = [output for _, output in shown] + ["%d occurrences" % len(found)]
    return result, len(found)


def rounded(numerator, denominator):
    """numerator/denominator with two decimals, halves up."""
    hundredths = (numerator * 200 + denominator) // (2 * denominator)
    return "%d.%02d" % divmod(hundredths, 100)


def table(header, rows, options, default_min):
    """rows: lists whose first entry is the word and second the frequency."""
    minimum = options.get("--min", default_min)
    rows = sorted((r for r in rows if r[1] >= minimum), key=lambda r: (-r[1], r[0]))
    rows = rows[:options.get("--top", len(rows))]
    cells = [header] + [[str(c) for c in row] for row in rows]
    if options.get("--format") == "csv":
        def quote(cell):
            if "," in cell or '"' in cell:
                return '"%s"' % cell.replace('"', '""')
            return cell
        return [",".join(map(quote, row)) for row in cells], len(rows)
    widths = [max(len(row[i]) for row in cells) for i in range(len(header))]
    lines = ["  ".join([row[0].ljust(widths[0])]
                       + [c.rjust(w) for c, w in zip(row[1:], widths[1:])]).rstrip()
             for row in cells]
    return lines, len(rows)


def count_command(corpus, options):
    require(all(len(p.tests) == 1 for p in corpus.patterns), "count takes one-word PATTERNs")
    counts = {}
    for number, text in enumerate(corpus.texts):
        for key, head in zip(text.keys, text.heads):
            if corpus.patterns and not any(p.tests[0](key) for p in corpus.patterns):
                continue
            per_text = counts.setdefault(head, [0] * len(corpus.texts))
            per_text[number] += 1
    words = sum(len(t.keys) for t in corpus.texts)
    header = ["word", "total", "rate", "texts"]
    by_text = "--by-text" in options
    if by_text:
        header += [t.name for t in corpus.texts]
    rows = []
    for word, per_text in counts.items():
        if word in corpus.stop:
            continue
        total = sum(per_text)
        row = [word, total, rounded(total * 1000, words), sum(1 for c in per_text if c)]
        rows.append(row + (per_text if by_text else []))
    return table(header, rows, options, 1)


def pairs_command(corpus, options):
    span = options.get("--span", 4)
    near, total = {}, {}
    for text in corpus.texts:
        for head in text.heads:
            total[head] = total.get(head, 0) + 1
        occurrences = corpus.occurrences(text)
        inside = {i for first, last in occurrences for i in range(first, last + 1)}
        close = set()
        for first, last in occurrences:
            around = list(range(max(0, first - span), first))
            around += range(last + 1, min(len(text.keys), last + 1 + span))
            close.update(i for i in around if text.sentence[i] == text.sentence[first])
        for i in close - inside:
            near[text.heads[i]] = near.get(text.heads[i], 0) + 1
    words = sum(total.values())
    all_near = sum(near.values())
    rows = [[word, count, total[word], rounded(count * words, all_near * total[word])]
            for word, count in near.items() if word not in corpus.stop]
    return table(["word", "near", "total", "ratio"], rows, options, 2)


def phrases_command(corpus, options):
    length = options.get("--length", 3)
    counts, places = {}, {}
    for number, text in enumerate(corpus.texts):
        occurrences = corpus.occurrences(text) if corpus.patterns else None
        holding = set()
        for first, last in occurrences or []:
            holding.update(range(max(0, last - length + 1), first + 1))
        for start in range(len(text.keys) - length + 1):
            if text.sentence[start] != text.sentence[start + length - 1]:
                continue
            if occurrences is not None and start not in holding:
                continue
            words = text.heads[start:start + length]
            if words[0] in corpus.stop or words[-1] in corpus.stop:
                continue
            phrase = " ".join(words)
            counts[phrase] = counts.get(phrase, 0) + 1
            places.setdefault(phrase, set()).add(number)
    rows = [[p, c, len(places[p])] for p, c in counts.items()]
    return table(["phrase", "count", "texts"], rows, options, 2)


def check_target(path):
    """Refuses a path that cannot be written; changes nothing."""
    require(not os.path.isdir(path), "a folder is in the place of %s" % path)
    if os.path.exists(path):
        require(os.access(path, os.W_OK), "cannot write %s" % path)
    parent = os.path.dirname(path) or "."
    while not os.path.lexists(parent):
        parent = os.path.dirname(parent) or "."
    require(os.path.isdir(parent), "a file is in place of a folder: %s" % parent)
    require(os.access(parent, os.W_OK), "cannot write into %s" % parent)


def write_file(path, content):
    try:
        with open(path, "wb") as handle:
            handle.write(content.encode("latin-1", "replace"))
    except (OSError, ValueError) as error:
        raise Fail("cannot write %s: %s" % (path, error))


def mark_command(corpus, options):
    before = os.fsencode(options.get("--open", "[")).decode("latin-1")
    after = os.fsencode(options.get("--close", "]")).decode("latin-1")
    folder = options["--into"]
    require(folder != "", "empty --into")
    require(not os.path.exists(folder) or os.path.isdir(folder), "--into is not a folder")
    copies, result, marks = [], [], 0
    for text in corpus.texts:
        chosen, end = [], -1
        for first, last in sorted(corpus.occurrences(text), key=lambda o: (o[0], -o[1])):
            if first > end:
                chosen.append((first, last))
                end = last
        if not chosen:
            continue
        pieces, done = [], 0
        for first, last in chosen:
            start, stop = text.spans[first][0], text.spans[last][1]
            pieces += [text.content[done:start], before, text.content[start:stop], after]
            done = stop
        pieces.append(text.content[done:])
        target = os.path.join(folder, text.name.lstrip("/"))
        check_target(target)
        require("--force" in options or not os.path.lexists(target), "%s exists" % target)
        copies.append((target, "".join(pieces)))
        result.append("%s: %d" % (text.name, len(chosen)))
        marks += len(chosen)
    for target, content in copies:
        try:
            os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        except OSError as error:
            raise Fail("cannot make folder: %s" % error)
        write_file(target, content)
    result.append("%d marks in %d texts" % (marks, len(copies)))
    return result, marks


def run(argv):
    command, patterns, options = parse_arguments(argv)
    corpus = Corpus(patterns, options)
    handlers = {"l": lines_command, "c": count_command, "p": pairs_command,
                "h": phrases_command, "m": mark_command}
    result, found = handlers[command](corpus, options)
    output = "".join(line + "\n" for line in result)
    if "--out" in options:
        path = options["--out"]
        require(path != "" and os.path.isdir(os.path.dirname(path) or "."),
                "the folder of --out must exist")
        check_target(path)
        # Names of files may hold other bytes than the texts.
        write_file(path, os.fsencode(output).decode("latin-1") if not output.isascii() else output)
    else:
        sys.stdout.buffer.write(output.encode("latin-1", "replace")
                                if output.isascii() else os.fsencode(output))
    return 0 if found else 1


def main(argv):
    try:
        return run(argv)
    except Fail as error:
        print("concord: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
