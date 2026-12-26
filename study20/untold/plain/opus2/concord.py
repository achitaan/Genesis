"""Concord - look up words in a collection of texts (see concord.txt)."""
import os
import re
import sys
from collections import Counter

WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")
SENTENCE_END = re.compile(r"[.!?]|\n[ \t\r]*\n")
WHITE = re.compile(r"[ \t\r\n]+")
PLAIN_ITEM = re.compile(r"[A-Za-z0-9'*?-]+")
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape"}


class InputError(Exception):
    """A usage or input error; the program ends with status 2."""


# ------------------------------------------------------------- command line

def number_between(low, high=None):
    def convert(text):
        if not re.fullmatch(r"[0-9]+", text) or int(text) < low or high and int(text) > high:
            raise InputError(f"wrong number {text!r}")
        return int(text)
    return convert


def one_of(*values):
    def convert(text):
        if text not in values:
            raise InputError(f"wrong value {text!r}")
        return text
    return convert


# option: (commands by first letter, m = mark; may be repeated; conversion, None without a value)
OPTIONS = {
    "--text": ("lcphm", True, str),
    "--group": ("lcphm", True, str),
    "--case": ("lcphm", False, None),
    "--not": ("lm", True, str),
    "--width": ("l", False, number_between(0, 200)),
    "--sort": ("l", False, one_of("text", "left", "right")),
    "--limit": ("l", False, number_between(1)),
    "--stop": ("cph", True, str),
    "--min": ("cph", False, number_between(1)),
    "--top": ("cph", False, number_between(1)),
    "--format": ("cph", False, one_of("table", "csv")),
    "--by-text": ("c", False, None),
    "--span": ("p", False, number_between(1, 20)),
    "--length": ("h", False, number_between(2, 9)),
    "--out": ("lcph", False, str),
    "--into": ("m", False, str),
    "--open": ("m", False, str),
    "--close": ("m", False, str),
    "--force": ("m", False, None),
}
# command: (letter in OPTIONS, least and greatest number of patterns)
COMMANDS = {"lines": ("l", 1, None), "count": ("c", 0, None), "pairs": ("p", 1, 1),
            "phrases": ("h", 0, None), "mark": ("m", 1, None)}


def parse_arguments(arguments):
    """(command, patterns, options); options maps the given options to their (list of) values."""
    if not arguments or arguments[0] not in COMMANDS:
        raise InputError("unknown or missing command")
    command = arguments[0]
    letter, least, most = COMMANDS[command]
    patterns, options = [], {}
    rest = iter(arguments[1:])
    for argument in rest:
        if not argument.startswith("--"):
            patterns.append(argument)
            continue
        commands, repeatable, convert = OPTIONS.get(argument, ("", False, None))
        if letter not in commands:
            raise InputError(f"unknown option {argument}")
        if argument in options and not repeatable:
            raise InputError(f"{argument} is given twice")
        value = True
        if convert:
            value = next(rest, None)
            if value is None:
                raise InputError(f"{argument} needs a value")
            value = convert(value)
        if repeatable:
            options.setdefault(argument, []).append(value)
        else:
            options[argument] = value
    if len(patterns) < least or most is not None and len(patterns) > most:
        raise InputError("wrong number of patterns")
    if "--text" not in options or command == "mark" and not options.get("--into"):
        raise InputError("a needed option is missing")
    return command, patterns, options


# -------------------------------------------------------------------- input

def read_file(path, newline=None):
    with open(path, newline=newline, **ENCODING) as file:
        return file.read()


def find_texts(paths):
    """The names of all texts, which are also the paths to read them."""
    names = {}                  # path in its shortest form -> name
    for path in paths:
        path = path.rstrip("/")
        while path.startswith("./"):
            path = path[2:]
        if os.path.isdir(path):
            prefix = "" if path == "." else path + "/"
            found = sorted(prefix + below for below in files_below(path))
        else:
            found = [path]
        for name in found:
            names.setdefault(os.path.normpath(name), name)
    if not names:
        raise InputError("there is no text")
    return list(names.values())


def files_below(folder, prefix=""):
    with os.scandir(folder) as entries:
        for entry in entries:
            if entry.is_dir():
                yield from files_below(entry.path, f"{prefix}{entry.name}/")
            elif entry.name.endswith(".txt"):
                yield prefix + entry.name


class Text:
    def __init__(self, name, fold):
        self.name = name
        self.content = read_file(name, newline="")
        self.spans = [match.span() for match in WORD.finditer(self.content)]
        self.words = [fold(self.content[start:end]) for start, end in self.spans]
        self.sentences = []     # for each word the number of its sentence
        sentence = 0
        for i, (start, _) in enumerate(self.spans):
            if i and SENTENCE_END.search(self.content, self.spans[i - 1][1], start):
                sentence += 1
            self.sentences.append(sentence)


class Families:
    def __init__(self, paths, fold):
        self.head_of = {}       # word -> head
        self.heads = set()
        for path in paths:
            for line in read_file(path).split("\n"):
                if not line.startswith("#") and line.strip(" \t"):
                    self._add(line, fold)

    def _add(self, line, fold):
        head, colon, rest = line.partition(":")
        words = [word for word in re.split(r"[ \t]+", rest) if word]
        if not (colon and words and all(WORD.fullmatch(word) for word in [head] + words)):
            raise InputError(f"malformed group {line!r}")
        head = fold(head)
        family = {head} | {fold(word) for word in words}
        if any(word in self.head_of for word in family):
            raise InputError(f"a word of {line!r} is in two families")
        self.heads.add(head)
        self.head_of.update(dict.fromkeys(family, head))

    def replace(self, word):
        return self.head_of.get(word, word)


# ----------------------------------------------------------------- patterns

class Pattern:
    def __init__(self, text, families, fold):
        items = [item for item in text.split(" ") if item]
        if not items:
            raise InputError("empty pattern")
        self.tests = [self._item_test(fold(item), families) for item in items]

    @staticmethod
    def _item_test(item, families):
        """A function that tells whether a word fits the item."""
        if item.startswith("@"):
            head = item[1:]
            if head not in families.heads:
                raise InputError(f"no family {head!r}")
            return lambda word: families.head_of.get(word) == head
        if not PLAIN_ITEM.fullmatch(item):
            raise InputError(f"malformed pattern item {item!r}")
        if "*" not in item and "?" not in item:
            return lambda word: word == item
        parts = {"*": ".*", "?": "."}
        # Neighbouring stars mean the same as one, but would be slow to match.
        expression = re.compile("".join(parts.get(character, re.escape(character))
                                        for character in re.sub(r"\*+", "*", item)))
        known = {}

        def fits(word):
            if word not in known:
                known[word] = expression.fullmatch(word) is not None
            return known[word]
        return fits

    def occurrences(self, text):
        """Pairs of the first and the last word."""
        words, sentences = text.words, text.sentences
        more = len(self.tests) - 1
        for i in range(len(words) - more):
            if (sentences[i] == sentences[i + more]
                    and all(test(words[i + k]) for k, test in enumerate(self.tests))):
                yield i, i + more


def find_occurrences(text, patterns, excluded=()):
    """All occurrences in a text in order, shorter ones first."""
    found = {place for pattern in patterns for place in pattern.occurrences(text)}
    barred = {text.sentences[first] for pattern in excluded
              for first, _ in pattern.occurrences(text)}
    return sorted(place for place in found if text.sentences[place[0]] not in barred)


# ----------------------------------------------------------------- commands

class Concord:
    """The texts and everything else a command works with."""

    def __init__(self, patterns, options):
        self.options = options
        self.fold = str if "--case" in options else str.lower
        self.families = Families(options.get("--group", []), self.fold)
        self.patterns = self._parse_patterns(patterns)
        self.excluded = self._parse_patterns(options.get("--not", []))
        self.stop = {self.fold(word) for path in options.get("--stop", [])
                     for word in WHITE.split(read_file(path))}
        self.texts = [Text(name, self.fold) for name in find_texts(options["--text"])]
        self.size = sum(len(text.words) for text in self.texts)

    def _parse_patterns(self, patterns):
        return [Pattern(pattern, self.families, self.fold) for pattern in patterns]

    def replaced_words(self, text):
        return [self.families.replace(word) for word in text.words]

    # Every command returns the output lines and whether there was any result.

    def lines(self):
        width = self.options.get("--width", 30)
        order = self.options.get("--sort", "text")
        found = []              # (sort key, line)
        for text in self.texts:
            places = find_occurrences(text, self.patterns, self.excluded)
            if not places:
                continue
            flat = WHITE.sub(" ", text.content).strip(" ")
            spans = [match.span() for match in WORD.finditer(flat)]
            line, counted = 1, 0
            for first, last in places:
                position = text.spans[first][0]
                line += text.content.count("\n", counted, position)
                counted = position
                start, end = spans[first][0], spans[last][1]
                left = flat[max(0, start - width):start].rjust(width)
                shown = f"{text.name}:{line}: {left}[{flat[start:end]}]{flat[end:end + width]}"
                key = ()
                if order == "left":
                    key = text.words[max(0, first - 3):first][::-1]
                elif order == "right":
                    key = text.words[last + 1:last + 4]
                found.append((key, shown.rstrip(" ")))
        found.sort(key=lambda item: item[0])    # stable: equal ones stay in the order of the texts
        shown = [line for _, line in found[:self.options.get("--limit")]]
        return shown + [f"{len(found)} occurrences"], bool(found)

    def count(self):
        if any(len(pattern.tests) != 1 for pattern in self.patterns):
            raise InputError("count takes patterns of one item")
        counters = []
        for text in self.texts:
            words = self.replaced_words(text)
            if self.patterns:
                words = [words[i] for i, _ in find_occurrences(text, self.patterns)]
            counters.append(Counter(words))
        totals = Counter()
        for counter in counters:
            totals.update(counter)
        by_text = "--by-text" in self.options
        heading = ["word", "total", "rate", "texts"]
        if by_text:
            heading += [text.name for text in self.texts]

        def cells(word, total):
            row = [decimals(total * 1000, self.size), sum(word in counter for counter in counters)]
            return row + [counter[word] for counter in counters] if by_text else row
        return self._list(heading, totals, 1, cells)

    def pairs(self):
        span = self.options.get("--span", 4)
        near, totals = Counter(), Counter()
        for text in self.texts:
            words = self.replaced_words(text)
            totals.update(words)
            places = find_occurrences(text, self.patterns)
            inside = {i for first, last in places for i in range(first, last + 1)}
            around = {i for first, last in places
                      for i in range(max(0, first - span), min(len(words), last + span + 1))
                      if text.sentences[i] == text.sentences[first]}
            near.update(words[i] for i in around - inside)
        all_near = sum(near.values())
        return self._list(["word", "near", "total", "ratio"], near, 2,
                          lambda word, number: [totals[word], decimals(number * self.size,
                                                                       all_near * totals[word])])

    def phrases(self):
        length = self.options.get("--length", 3)
        counts, in_texts = Counter(), Counter()
        for text in self.texts:
            words, sentences = self.replaced_words(text), text.sentences
            ends = {}           # first word of occurrences -> last word of the shortest one
            for first, last in find_occurrences(text, self.patterns):
                ends.setdefault(first, last)
            found = Counter()
            for i in range(len(words) - length + 1):
                end = i + length
                if sentences[i] != sentences[end - 1]:
                    continue
                if words[i] in self.stop or words[end - 1] in self.stop:
                    continue
                if self.patterns and not any(ends.get(k, end) < end for k in range(i, end)):
                    continue
                found[" ".join(words[i:end])] += 1
            counts.update(found)
            in_texts.update(found.keys())
        return self._list(["phrase", "count", "texts"], counts, 2,
                          lambda phrase, _: [in_texts[phrase]])

    def _list(self, heading, numbers, least, cells):
        """The list of the numbers of words or phrases; cells gives the columns after the second."""
        least = self.options.get("--min", least)
        chosen = [(entry, number) for entry, number in numbers.items()
                  if number >= least and entry not in self.stop]
        chosen.sort(key=lambda item: (-item[1], item[0]))
        chosen = chosen[:self.options.get("--top")]
        rows = [heading] + [[entry, str(number)] + [str(cell) for cell in cells(entry, number)]
                            for entry, number in chosen]
        layout = csv_lines if self.options.get("--format") == "csv" else table_lines
        return layout(rows), bool(chosen)

    def mark(self):
        opening, closing = self.options.get("--open", "["), self.options.get("--close", "]")
        lines, copies = [], []
        total = 0
        for text in self.texts:
            pieces = []
            position = marks = 0
            next_word = 0
            longest = dict(find_occurrences(text, self.patterns, self.excluded))
            for first, last in longest.items():
                if first < next_word:
                    continue
                start, end = text.spans[first][0], text.spans[last][1]
                pieces += [text.content[position:start], opening, text.content[start:end], closing]
                position, next_word = end, last + 1
                marks += 1
            if marks:
                pieces.append(text.content[position:])
                copies.append((os.path.join(self.options["--into"], text.name), "".join(pieces)))
                lines.append(f"{text.name}: {marks}")
                total += marks
        write_copies(copies, "--force" in self.options)
        return lines + [f"{total} marks in {len(copies)} texts"], total > 0


# ------------------------------------------------------------------- output

def decimals(numerator, denominator):
    """The fraction rounded to two decimals, halves up."""
    hundredths = (200 * numerator + denominator) // (2 * denominator)
    return f"{hundredths // 100}.{hundredths % 100:02}"


def table_lines(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join([row[0].ljust(widths[0])]
                      + [cell.rjust(width) for cell, width in zip(row[1:], widths[1:])]).rstrip(" ")
            for row in rows]


def csv_lines(rows):
    def quoted(cell):
        return '"' + cell.replace('"', '""') + '"' if "," in cell or '"' in cell else cell
    return [",".join(map(quoted, row)) for row in rows]


def write_copies(copies, force):
    """Writes the files (path, content), after checking that all of them can be written."""
    for path, _ in copies:
        if os.path.isdir(path):
            raise InputError(f"{path} is a folder")
        if os.path.lexists(path) and not (force and os.access(path, os.W_OK)):
            raise InputError(f"{path} exists")
        folder = os.path.dirname(path)
        while folder and not os.path.lexists(folder):
            folder = os.path.dirname(folder)
        if not os.path.isdir(folder or ".") or not os.access(folder or ".", os.W_OK | os.X_OK):
            raise InputError(f"{folder} is no folder to write to")
    for path, content in copies:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", newline="", **ENCODING) as file:
            file.write(content)


def main():
    try:
        command, patterns, options = parse_arguments(sys.argv[1:])
        lines, found = getattr(Concord(patterns, options), command)()
        result = "".join(line + "\n" for line in lines)
        if "--out" in options:
            with open(options["--out"], "w", newline="", **ENCODING) as file:
                file.write(result)
        else:
            sys.stdout.reconfigure(**ENCODING)
            sys.stdout.write(result)
    except (InputError, OSError, ValueError) as error:
        print(f"concord: {error}", file=sys.stderr)
        return 2
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main())
