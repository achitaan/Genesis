"""CONCORD - look up words in a collection of texts (see concord.txt)."""

import os
import re
import sys
from collections import Counter

WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")
SPACE = re.compile(r"[ \t\r\n]+")
SENTENCE_END = re.compile(r"[.!?]|\n[ \t\r]*\n")
ITEM = re.compile(r"[A-Za-z0-9'*?-]+")


class InputError(Exception):
    """A usage or input error (exit status 2)."""


def require(condition, message):
    if not condition:
        raise InputError(message)


# ------------------------------------------------------------ command line

def number(low, high=None):
    def parse(value):
        require(re.fullmatch("[0-9]+", value), "not a number: " + value)
        result = int(value)
        require(result >= low and (high is None or result <= high), "out of range: " + value)
        return result
    return parse


def one_of(*choices):
    def parse(value):
        require(value in choices, "wrong value: " + value)
        return value
    return parse


def filled(value):
    require(value, "empty value")
    return value


class Option:
    def __init__(self, commands, parse=None, default=None, repeat=False):
        self.commands = commands  # their first letters
        self.parse = parse        # None for an option without a value
        self.default = default
        self.repeat = repeat


OPTIONS = {
    "--text": Option("lcphm", filled, repeat=True),
    "--group": Option("lcphm", filled, repeat=True),
    "--case": Option("lcphm"),
    "--not": Option("lm", str, repeat=True),
    "--width": Option("l", number(0, 200), 30),
    "--sort": Option("l", one_of("text", "left", "right"), "text"),
    "--limit": Option("l", number(1)),
    "--stop": Option("cph", filled, repeat=True),
    "--min": Option("cph", number(1)),
    "--top": Option("cph", number(1)),
    "--format": Option("cph", one_of("table", "csv"), "table"),
    "--by-text": Option("c"),
    "--span": Option("p", number(1, 20), 4),
    "--length": Option("h", number(2, 9), 3),
    "--out": Option("lcph", filled),
    "--into": Option("m", filled),
    "--open": Option("m", str, "["),
    "--close": Option("m", str, "]"),
    "--force": Option("m"),
}


def parse_options(letter, args):
    """Returns ({option: value}, patterns)."""
    values = {name: [] if option.repeat else option.default
              for name, option in OPTIONS.items()}
    patterns = []
    seen = set()
    rest = iter(args)
    for arg in rest:
        if not arg.startswith("--"):
            patterns.append(arg)
            continue
        option = OPTIONS.get(arg)
        require(option and letter in option.commands, "unknown option " + arg)
        require(option.repeat or arg not in seen, "repeated option " + arg)
        seen.add(arg)
        if option.parse is None:
            values[arg] = True
            continue
        value = next(rest, None)
        require(value is not None, "no value for " + arg)
        if option.repeat:
            values[arg].append(option.parse(value))
        else:
            values[arg] = option.parse(value)
    return values, patterns


# ------------------------------------------------------------ texts

def read_file(path):
    try:
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as handle:
            return handle.read()
    except (OSError, ValueError):
        raise InputError("cannot read " + path)


class Text:
    """A text with its words, each a run of WORD in the content.

    Lists with one entry per word: forms (as compared), starts and ends
    (positions in the content) and sentences (a number for each sentence).
    """

    def __init__(self, name, content, fold):
        self.name = name
        self.content = content
        matches = list(WORD.finditer(content))
        self.words = [match[0] for match in matches]
        self.forms = [fold(word) for word in self.words]
        self.starts = [match.start() for match in matches]
        self.ends = [match.end() for match in matches]
        self.sentences = []
        sentence = 0
        for i, start in enumerate(self.starts):
            if i and SENTENCE_END.search(content, self.ends[i - 1], start):
                sentence += 1
            self.sentences.append(sentence)


def text_name(path):
    path = path.rstrip("/")
    while path.startswith("./"):
        path = path[2:].lstrip("/")
    return path or "."


def find_texts(paths):
    """The names of all texts, in order, each once."""
    names = {}  # normal form -> name
    for path in paths:
        name = text_name(path)
        found = folder_texts(name) if os.path.isdir(name) else [name]
        for text in found:
            names.setdefault(os.path.normpath(text), text)
    require(names, "no texts")
    return list(names.values())


def folder_texts(folder):
    def fail(error):
        raise InputError("cannot read a folder")

    found = []
    for place, _, files in os.walk(folder, onerror=fail):
        for file in files:
            if file.endswith(".txt"):
                path = os.path.join(place, file)
                found.append(path[2:] if folder == "." else path)
    return sorted(found)


# ------------------------------------------------------------ families and patterns

class Families:
    def __init__(self, paths, fold):
        self.head_of = {}  # word -> head, also for the head itself
        self.members = {}  # head -> set of words
        for path in paths:
            for line in read_file(path).split("\n"):
                if not line.startswith("#") and line.strip(" \t\r"):
                    self._add(fold(line))

    def _add(self, line):
        match = re.match("(%s):" % WORD.pattern, line)
        require(match, "malformed group file")
        head = match[1]
        words = SPACE.sub(" ", line[match.end():]).split(" ")
        words = [word for word in words if word]
        require(words and all(WORD.fullmatch(word) for word in words), "malformed group file")
        members = {head, *words}
        require(not members & self.head_of.keys(), "word in two families")
        self.members[head] = members
        self.head_of.update(dict.fromkeys(members, head))

    def replace(self, form):
        return self.head_of.get(form, form)


class Pattern:
    def __init__(self, text, families, fold):
        items = [item for item in fold(text).split(" ") if item]
        require(items, "empty pattern")
        self.tests = [self._test(item, families) for item in items]

    @staticmethod
    def _test(item, families):
        if item.startswith("@"):
            require(item[1:] in families.members, "no family " + item)
            return families.members[item[1:]].__contains__
        require(ITEM.fullmatch(item), "malformed pattern " + item)
        # Collapsing runs of * keeps the search from going back too often.
        pattern = re.sub(r"\*+", "*", item).replace("*", ".*").replace("?", ".")
        return re.compile(pattern).fullmatch

    def occurrences(self, text):
        """Pairs (first word, last word) in the text."""
        size = len(self.tests)
        fitting = [{form for form in set(text.forms) if test(form)} for test in self.tests]
        for i, form in enumerate(text.forms):
            last = i + size - 1
            if (form in fitting[0] and last < len(text.forms)
                    and text.sentences[i] == text.sentences[last]
                    and all(text.forms[i + k] in fitting[k] for k in range(1, size))):
                yield i, last


def find_occurrences(patterns, text, excluded=()):
    """Sorted occurrences of the patterns, without those in whose sentence an
    excluded pattern occurs."""
    found = {place for pattern in patterns for place in pattern.occurrences(text)}
    barred = {text.sentences[first] for pattern in excluded
              for first, _ in pattern.occurrences(text)}
    return sorted(place for place in found if text.sentences[place[0]] not in barred)


# ------------------------------------------------------------ lists

def two_decimals(numerator, denominator):
    hundredths = (200 * numerator + denominator) // (2 * denominator)
    return "%d.%02d" % divmod(hundredths, 100)


def format_table(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    lines = []
    for row in rows:
        cells = [row[0].ljust(widths[0])]
        cells += [cell.rjust(width) for cell, width in zip(row[1:], widths[1:])]
        lines.append("  ".join(cells).rstrip(" "))
    return lines


def format_csv(rows):
    def quoted(cell):
        return '"%s"' % cell.replace('"', '""') if "," in cell or '"' in cell else cell
    return [",".join(map(quoted, row)) for row in rows]


# ------------------------------------------------------------ commands

class Concordance:
    """Everything that is read before a command is carried out."""

    PATTERN_LIMITS = {"lines": (1, None), "count": (0, None), "pairs": (1, 1),
                      "phrases": (0, None), "mark": (1, None)}
    LETTERS = {"lines": "l", "count": "c", "pairs": "p", "phrases": "h", "mark": "m"}

    def __init__(self, args):
        require(args and args[0] in self.LETTERS, "unknown or missing command")
        self.command = args[0]
        self.options, patterns = parse_options(self.LETTERS[self.command], args[1:])
        require(self.options["--text"], "--text is missing")
        require(self.command != "mark" or self.options["--into"], "--into is missing")
        low, high = self.PATTERN_LIMITS[self.command]
        require(len(patterns) >= low and (high is None or len(patterns) <= high),
                "wrong number of patterns")

        self.fold = str if self.options["--case"] else str.lower
        self.families = Families(self.options["--group"], self.fold)
        self.patterns = [Pattern(p, self.families, self.fold) for p in patterns]
        self.excluded = [Pattern(p, self.families, self.fold) for p in self.options["--not"]]
        self.stop = {self.fold(word) for path in self.options["--stop"]
                     for word in SPACE.split(read_file(path))}
        self.texts = [Text(name, read_file(name), self.fold)
                      for name in find_texts(self.options["--text"])]

    def run(self):
        """Returns the output lines and the exit status."""
        return getattr(self, self.command)()

    # lines

    def lines(self):
        width = self.options["--width"]
        found = []  # (sort key, function arguments for the line)
        for text in self.texts:
            normal = None
            for first, last in find_occurrences(self.patterns, text, self.excluded):
                if normal is None:
                    # White space never splits a word, so the words are the same.
                    normal = Text(text.name, SPACE.sub(" ", text.content).strip(" "), self.fold)
                found.append((self.sort_key(text, first, last), text, normal, first, last))
        found.sort(key=lambda entry: entry[0])  # stable: equal ones stay in text order

        line_numbers = {text.name: self.line_numbers(text) for text in self.texts}
        output = []
        for _, text, normal, first, last in found[:self.options["--limit"]]:
            start, end = normal.starts[first], normal.ends[last]
            left = normal.content[max(0, start - width):start].rjust(width)
            right = normal.content[end:end + width]
            line = "%s:%d: %s[%s]%s" % (text.name, line_numbers[text.name][first], left,
                                        normal.content[start:end], right)
            output.append(line.rstrip(" "))
        output.append("%d occurrences" % len(found))
        return output, 0 if found else 1

    def sort_key(self, text, first, last):
        order = self.options["--sort"]
        if order == "left":
            places = range(first - 1, first - 4, -1)
        elif order == "right":
            places = range(last + 1, last + 4)
        else:
            return ()
        return tuple(text.forms[i] if 0 <= i < len(text.forms) else "" for i in places)

    @staticmethod
    def line_numbers(text):
        numbers = []
        line, position = 1, 0
        for start in text.starts:
            line += text.content.count("\n", position, start)
            position = start
            numbers.append(line)
        return numbers

    # count, pairs, phrases

    def heads(self, text):
        return [self.families.replace(form) for form in text.forms]

    def totals(self):
        return Counter(head for text in self.texts for head in self.heads(text))

    def count(self):
        require(all(len(pattern.tests) == 1 for pattern in self.patterns),
                "a pattern for count has one item")
        counters = []  # one for each text
        for text in self.texts:
            heads = self.heads(text)
            if self.patterns:
                heads = [heads[i] for i, _ in find_occurrences(self.patterns, text)]
            counters.append(Counter(heads))
        size = sum(len(text.words) for text in self.texts)
        by_text = self.options["--by-text"]

        def row(word, total):
            cells = [two_decimals(total * 1000, size), str(sum(word in c for c in counters))]
            return cells + ([str(c[word]) for c in counters] if by_text else [])

        heading = ["word", "total", "rate", "texts"]
        if by_text:
            heading += [text.name for text in self.texts]
        total = sum(counters, Counter())
        return self.make_list(heading, total, row, 1, lambda word: word in self.stop)

    def pairs(self):
        span = self.options["--span"]
        near = Counter()
        for text in self.texts:
            occurrences = find_occurrences(self.patterns, text)
            inside, around = set(), set()
            for first, last in occurrences:
                inside.update(range(first, last + 1))
                around.update(i for i in range(max(0, first - span),
                                               min(len(text.words), last + span + 1))
                              if text.sentences[i] == text.sentences[first])
            heads = self.heads(text)
            near.update(heads[i] for i in around - inside)
        totals = self.totals()
        near_size, size = sum(near.values()), sum(totals.values())

        def row(word, count):
            return [str(totals[word]), two_decimals(count * size, near_size * totals[word])]

        return self.make_list(["word", "near", "total", "ratio"], near, row, 2,
                              lambda word: word in self.stop)

    def phrases(self):
        length = self.options["--length"]
        counts, texts = Counter(), Counter()
        for text in self.texts:
            heads = self.heads(text)
            starts = range(len(heads) - length + 1)
            if self.patterns:
                starts = {i for first, last in find_occurrences(self.patterns, text)
                          for i in range(max(0, last - length + 1), first + 1)
                          if i + length <= len(heads)}
            found = Counter(tuple(heads[i:i + length]) for i in starts
                            if text.sentences[i] == text.sentences[i + length - 1])
            counts.update(found)
            texts.update(found.keys())
        counts = Counter({" ".join(phrase): n for phrase, n in counts.items()
                          if phrase[0] not in self.stop and phrase[-1] not in self.stop})
        texts = {" ".join(phrase): n for phrase, n in texts.items()}
        return self.make_list(["phrase", "count", "texts"], counts,
                              lambda phrase, _: [str(texts[phrase])], 2, lambda phrase: False)

    def make_list(self, heading, counts, more_cells, default_minimum, is_stopped):
        """A list from {first column: second column} and a function that gives
        the cells after these two."""
        minimum = self.options["--min"] or default_minimum
        chosen = sorted((-n, key) for key, n in counts.items()
                        if n >= minimum and not is_stopped(key))
        rows = [[key, str(-n)] + more_cells(key, -n)
                for n, key in chosen[:self.options["--top"]]]
        layout = format_csv if self.options["--format"] == "csv" else format_table
        return layout([heading] + rows), 0 if rows else 1

    # mark

    def mark(self):
        output, copies = [], []
        marks = 0
        for text in self.texts:
            content, number_of_marks = self.marked(text)
            if number_of_marks:
                copies.append((os.path.join(self.options["--into"], text.name), content))
                output.append("%s: %d" % (text.name, number_of_marks))
                marks += number_of_marks
        output.append("%d marks in %d texts" % (marks, len(copies)))
        self.write_copies(copies)
        return output, 0 if marks else 1

    def marked(self, text):
        longest = dict(find_occurrences(self.patterns, text, self.excluded))
        pieces = []
        position = 0   # in the content, up to which it is copied
        next_word = 0  # the first one behind the last mark
        number_of_marks = 0
        for first, last in longest.items():
            if first < next_word:
                continue
            start, end = text.starts[first], text.ends[last]
            pieces += [text.content[position:start], self.options["--open"],
                       text.content[start:end], self.options["--close"]]
            position, next_word = end, last + 1
            number_of_marks += 1
        pieces.append(text.content[position:])
        return "".join(pieces), number_of_marks

    def write_copies(self, copies):
        for path, _ in copies:
            require(not os.path.isdir(path), "a folder is in the way: " + path)
            require(self.options["--force"] or not os.path.lexists(path), "exists: " + path)
            folder = os.path.dirname(path)
            while folder and not os.path.isdir(folder):
                require(not os.path.lexists(folder), "a file is in the way: " + folder)
                folder = os.path.dirname(folder)
        for path, content in copies:
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
            write_file(path, content)


def write_file(path, content):
    with open(path, "w", encoding="utf-8", errors="surrogateescape", newline="") as handle:
        handle.write(content)


def main(args):
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape", newline="\n")
    try:
        concordance = Concordance(args)
        lines, status = concordance.run()
        output = "\n".join(lines) + "\n"
        if concordance.options["--out"] is not None:
            write_file(concordance.options["--out"], output)
        else:
            sys.stdout.write(output)
    except (InputError, OSError) as error:
        print("concord: %s" % error, file=sys.stderr)
        return 2
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
