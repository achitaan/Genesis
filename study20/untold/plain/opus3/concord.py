"""Look up words in a collection of texts."""

import os
import re
import sys
from collections import Counter

SPACE = " \t\r\n"
WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")
SENTENCE_END = re.compile(r"[.!?]|\n[ \t]*\r?\n")
GROUP_LINE = re.compile(rf"({WORD.pattern}):(.*)", re.DOTALL)
ENCODING = {"encoding": "utf-8", "errors": "surrogateescape", "newline": ""}


class UsageError(Exception):
    """A usage or input error; the program ends with status 2."""


# ---------------------------------------------------------------- command line


def number(least, most=None):
    def parse(value):
        if not re.fullmatch(r"[0-9]+", value):
            raise UsageError(value)
        result = int(value)
        if result < least or most is not None and result > most:
            raise UsageError(value)
        return result
    return parse


def one_of(*choices):
    def parse(value):
        if value not in choices:
            raise UsageError(value)
        return value
    return parse


class Option:
    def __init__(self, commands, parse=str, default=None, flag=False, repeatable=False):
        self.commands = commands        # their first letters
        self.parse = parse
        self.default = default
        self.flag = flag
        self.repeatable = repeatable


OPTIONS = {
    "--text": Option("lcphm", repeatable=True),
    "--group": Option("lcphm", repeatable=True),
    "--case": Option("lcphm", flag=True),
    "--not": Option("lm", repeatable=True),
    "--width": Option("l", number(0, 200), 30),
    "--sort": Option("l", one_of("text", "left", "right"), "text"),
    "--limit": Option("l", number(1)),
    "--stop": Option("cph", repeatable=True),
    "--min": Option("cph", number(1)),
    "--top": Option("cph", number(1)),
    "--format": Option("cph", one_of("table", "csv"), "table"),
    "--by-text": Option("c", flag=True),
    "--span": Option("p", number(1, 20), 4),
    "--length": Option("h", number(2, 9), 3),
    "--out": Option("lcph"),
    "--into": Option("m"),
    "--open": Option("m", default="["),
    "--close": Option("m", default="]"),
    "--force": Option("m", flag=True),
}


def parse_arguments(letter, arguments):
    """Return the patterns and a dictionary with the values of all options of the command."""
    patterns = []
    given = {}
    rest = iter(arguments)
    for argument in rest:
        if not argument.startswith("--"):
            patterns.append(argument)
            continue
        option = OPTIONS.get(argument)
        if option is None or letter not in option.commands:
            raise UsageError(argument)
        if argument in given and not option.repeatable:
            raise UsageError(argument)
        if option.flag:
            given[argument] = True
            continue
        value = next(rest, None)
        if value is None:
            raise UsageError(argument)
        value = option.parse(value)
        if option.repeatable:
            given.setdefault(argument, []).append(value)
        else:
            given[argument] = value

    values = {}
    for name, option in OPTIONS.items():
        if letter in option.commands:
            default = [] if option.repeatable else False if option.flag else option.default
            values[name] = given.get(name, default)
    return patterns, values


# ---------------------------------------------------------------- input


def read_file(path):
    with open(path, **ENCODING) as file:
        return file.read()


class Text:
    """A text and its words; `keys` are the words in the form in which they are compared."""

    def __init__(self, name, content, case):
        self.name = name
        self.content = content
        self.spans = [match.span() for match in WORD.finditer(content)]
        self.keys = [content[start:end] for start, end in self.spans]
        if not case:
            self.keys = [word.lower() for word in self.keys]
        self.sentences = []         # the number of the sentence of each word
        sentence = 0
        previous_end = None
        for start, end in self.spans:
            if previous_end is not None and SENTENCE_END.search(content[previous_end:start]):
                sentence += 1
            self.sentences.append(sentence)
            previous_end = end


def clean_path(path):
    while path.startswith("./"):
        path = path[2:]
    return path.rstrip("/") or "."


def find_texts(path):
    """The names of the texts that a --text option stands for."""
    path = clean_path(path)
    if not os.path.isdir(path):
        return [path]

    def fail(error):
        raise error

    names = []
    for folder, _, files in os.walk(path, onerror=fail):
        for file in files:
            if file.endswith(".txt"):
                name = f"{folder}/{file}"
                names.append(name[2:] if path == "." else name)
    return sorted(names)


def read_texts(paths, case):
    if not paths:
        raise UsageError("--text is missing")
    texts = {}
    for path in paths:
        for name in find_texts(path):
            identity = os.path.realpath(name)
            if identity not in texts:
                texts[identity] = Text(name, read_file(name), case)
    if not texts:
        raise UsageError("no text")
    return list(texts.values())


def read_groups(paths, case):
    """Return a dictionary from every word of a family to its HEAD."""
    head_of = {}
    for path in paths:
        for line in read_file(path).split("\n"):
            if line.startswith("#") or not line.strip(SPACE):
                continue
            match = GROUP_LINE.fullmatch(line if case else line.lower())
            words = match[2].split() if match else []
            if not words or not all(WORD.fullmatch(word) for word in words):
                raise UsageError(f"malformed group file {path}")
            family = {match[1], *words}
            if any(word in head_of for word in family):
                raise UsageError("a word is in two families")
            head_of.update(dict.fromkeys(family, match[1]))
    return head_of


# ---------------------------------------------------------------- patterns


class Pattern:
    def __init__(self, text, head_of, case):
        items = [item for item in text.split(" ") if item]
        if not items:
            raise UsageError("empty pattern")
        self.tests = [self.item_test(item if case else item.lower(), head_of) for item in items]
        self.known = [{} for _ in items]    # for each item the results for words met before

    @staticmethod
    def item_test(item, head_of):
        if item.startswith("@"):
            head = item[1:]
            if head_of.get(head) != head:
                raise UsageError(f"no family {head}")
            return lambda word: head_of.get(word) == head
        if not re.fullmatch(r"[A-Za-z0-9'*?-]+", item):
            raise UsageError(f"malformed pattern {item}")
        # Neighbouring stars mean the same as one, but would take very long to match.
        expression = re.sub(r"\*+", "*", item).replace("*", ".*").replace("?", ".")
        fits = re.compile(expression).fullmatch
        return lambda word: fits(word) is not None

    def __len__(self):
        return len(self.tests)

    def item_fits(self, index, word):
        known = self.known[index]
        if word not in known:
            known[word] = self.tests[index](word)
        return known[word]

    def occurrences(self, text):
        """Yield (index of the first word, index after the last word)."""
        size = len(self)
        for first in range(len(text.keys) - size + 1):
            if (text.sentences[first] == text.sentences[first + size - 1]
                    and all(self.item_fits(index, text.keys[first + index])
                            for index in range(size))):
                yield first, first + size


def find_occurrences(text, patterns, excluded=()):
    """The different occurrences, sorted by first word and length."""
    found = {place for pattern in patterns for place in pattern.occurrences(text)}
    if found and excluded:
        sentences = {text.sentences[first]
                     for pattern in excluded for first, _ in pattern.occurrences(text)}
        found = {place for place in found if text.sentences[place[0]] not in sentences}
    return sorted(found)


# ---------------------------------------------------------------- commands


class Collection:
    """Everything the commands work with, read and checked."""

    def __init__(self, patterns, options):
        self.options = options
        self.case = options["--case"]
        self.texts = read_texts(options["--text"], self.case)
        self.head_of = read_groups(options["--group"], self.case)
        self.patterns = self.make_patterns(patterns)
        self.excluded = self.make_patterns(options.get("--not", []))

    def make_patterns(self, patterns):
        return [Pattern(pattern, self.head_of, self.case) for pattern in patterns]

    def occurrences(self, text):
        return find_occurrences(text, self.patterns, self.excluded)

    def listed_words(self, text):
        """The words as they are counted: families are replaced by their HEAD."""
        return [self.head_of.get(word, word) for word in text.keys]

    def word_count(self):
        return sum(len(text.keys) for text in self.texts)


def lines_command(collection):
    options = collection.options
    entries = []    # (sort key, line)
    for text_number, text in enumerate(collection.texts):
        occurrences = collection.occurrences(text)
        if not occurrences:
            continue
        flat = re.sub(rf"[{SPACE}]+", " ", text.content).strip(" ")
        flat_spans = [match.span() for match in WORD.finditer(flat)]
        line_number, counted_to = 1, 0
        for first, after in occurrences:
            start = text.spans[first][0]
            line_number += text.content.count("\n", counted_to, start)
            counted_to = start
            key = (*context_words(text, first, after, options["--sort"]),
                   text_number, first, after)
            quote = quoted(flat, flat_spans[first][0], flat_spans[after - 1][1],
                           options["--width"])
            entries.append((key, f"{text.name}:{line_number}: {quote}".rstrip(" ")))
    entries.sort()
    shown = [line for _, line in entries[:options["--limit"]]]
    return write_result([*shown, f"{len(entries)} occurrences"], options, bool(entries))


def quoted(flat, start, end, width):
    left = flat[max(0, start - width):start]
    return f"{left:>{width}}[{flat[start:end]}]{flat[end:end + width]}"


def context_words(text, first, after, side):
    """The three words next to an occurrence, the nearest first; empty if missing."""
    if side == "left":
        places = range(first - 1, first - 4, -1)
    elif side == "right":
        places = range(after, after + 3)
    else:
        places = ()
    return [text.keys[place] if 0 <= place < len(text.keys) else "" for place in places]


def count_command(collection):
    if any(len(pattern) != 1 for pattern in collection.patterns):
        raise UsageError("count needs patterns of one item")
    counters = []       # one for each text
    for text in collection.texts:
        counters.append(Counter(
            listed for word, listed in zip(text.keys, collection.listed_words(text))
            if not collection.patterns
            or any(pattern.item_fits(0, word) for pattern in collection.patterns)))
    totals = sum_counters(counters)
    everything = collection.word_count()
    by_text = collection.options["--by-text"]

    heading = ["word", "total", "rate", "texts"]
    if by_text:
        heading += [text.name for text in collection.texts]

    def row(word):
        total = totals[word]
        cells = [word, total, hundredths(total * 1000, everything),
                 sum(word in counter for counter in counters)]
        return cells + [counter[word] for counter in counters] if by_text else cells

    return write_list(collection, heading, totals, row, least=1)


def pairs_command(collection):
    span = collection.options["--span"]
    near = Counter()
    totals = Counter()
    for text in collection.texts:
        words = collection.listed_words(text)
        totals.update(words)
        occurrences = collection.occurrences(text)
        inside = {place for first, after in occurrences for place in range(first, after)}
        places = set()
        for first, after in occurrences:
            for place in (*range(max(0, first - span), first),
                          *range(after, min(len(words), after + span))):
                if text.sentences[place] == text.sentences[first]:
                    places.add(place)
        near.update(words[place] for place in places - inside)
    everything = collection.word_count()
    all_near = near.total()

    def row(word):
        ratio = hundredths(near[word] * everything, all_near * totals[word])
        return [word, near[word], totals[word], ratio]

    return write_list(collection, ["word", "near", "total", "ratio"], near, row, least=2)


def phrases_command(collection):
    length = collection.options["--length"]
    counters = []
    for text in collection.texts:
        words = collection.listed_words(text)
        # For each first word the end of the shortest occurrence there.
        ends = {}
        for first, after in collection.occurrences(text):
            ends.setdefault(first, after)
        counter = Counter()
        for first in range(len(words) - length + 1):
            after = first + length
            if text.sentences[first] != text.sentences[after - 1]:
                continue
            if collection.patterns and not any(ends.get(place, after + 1) <= after
                                               for place in range(first, after)):
                continue
            counter[" ".join(words[first:after])] += 1
        counters.append(counter)
    totals = sum_counters(counters)

    def row(phrase):
        return [phrase, totals[phrase], sum(phrase in counter for counter in counters)]

    return write_list(collection, ["phrase", "count", "texts"], totals, row, least=2)


def mark_command(collection):
    options = collection.options
    folder = options["--into"]
    if not folder:
        raise UsageError("--into is missing")
    copies = []     # (path, content)
    report = []
    marks = 0
    for text in collection.texts:
        places = marked_places(collection.occurrences(text))
        if not places:
            continue
        copies.append((os.path.join(folder, text.name),
                       marked_copy(text, places, options["--open"], options["--close"])))
        report.append(f"{text.name}: {len(places)}")
        marks += len(places)
    for path, _ in copies:
        check_target(path, options["--force"])
    for path, content in copies:
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        with open(path, "w", **ENCODING) as file:
            file.write(content)
    report.append(f"{marks} marks in {len(copies)} texts")
    print("\n".join(report))
    return 0 if marks else 1


def marked_places(occurrences):
    """From the start the longest occurrence at each place, without overlaps."""
    longest = dict(occurrences)     # sorted, so the longest at a place comes last
    places = []
    end = 0
    for first, after in longest.items():
        if first >= end:
            places.append((first, after))
            end = after
    return places


def marked_copy(text, places, opening, closing):
    pieces = []
    done = 0
    for first, after in places:
        start, end = text.spans[first][0], text.spans[after - 1][1]
        pieces += [text.content[done:start], opening, text.content[start:end], closing]
        done = end
    return "".join(pieces) + text.content[done:]


def check_target(path, force):
    if os.path.isdir(path) or os.path.lexists(path) and not force:
        raise UsageError(f"{path} exists")
    if os.path.lexists(path):
        writable = path
    else:
        writable = os.path.dirname(path)
        while writable and not os.path.lexists(writable):
            writable = os.path.dirname(writable)
        writable = writable or "."
        if not os.path.isdir(writable):
            raise UsageError(f"{writable} is not a folder")
    if not os.access(writable, os.W_OK):
        raise UsageError(f"{writable} cannot be written")


# ---------------------------------------------------------------- output


def sum_counters(counters):
    totals = Counter()
    for counter in counters:
        totals.update(counter)
    return totals


def hundredths(numerator, denominator):
    """A fraction with two decimals, halves rounded up."""
    value = (200 * numerator + denominator) // (2 * denominator)
    return f"{value // 100}.{value % 100:02}"


def write_list(collection, heading, frequencies, make_row, least):
    """Select and sort the entries of the first column and write the rows made for them."""
    options = collection.options
    stop_words = set()
    for path in options["--stop"]:
        content = read_file(path)
        stop_words.update((content if collection.case else content.lower()).split())
    least = options["--min"] or least
    entries = []
    for entry, frequency in frequencies.items():
        words = entry.split(" ")
        if frequency >= least and words[0] not in stop_words and words[-1] not in stop_words:
            entries.append(entry)
    entries.sort(key=lambda entry: (-frequencies[entry], entry))
    rows = [[str(cell) for cell in make_row(entry)] for entry in entries[:options["--top"]]]
    layout = csv_lines if options["--format"] == "csv" else table_lines
    return write_result(layout([heading, *rows]), options, bool(rows))


def table_lines(rows):
    widths = [max(map(len, column)) for column in zip(*rows)]
    return ["  ".join([f"{row[0]:<{widths[0]}}",
                       *(f"{cell:>{width}}" for cell, width in zip(row[1:], widths[1:]))])
            for row in rows]


def csv_lines(rows):
    def cell_text(cell):
        if "," in cell or '"' in cell:
            return '"' + cell.replace('"', '""') + '"'
        return cell
    return [",".join(map(cell_text, row)) for row in rows]


def write_result(lines, options, found):
    result = "".join(line + "\n" for line in lines)
    if options["--out"] is None:
        sys.stdout.write(result)
    else:
        with open(options["--out"], "w", **ENCODING) as file:
            file.write(result)
    return 0 if found else 1


COMMANDS = {    # name -> letter in OPTIONS, function, least and most number of patterns
    "lines": ("l", lines_command, 1, None),
    "count": ("c", count_command, 0, None),
    "pairs": ("p", pairs_command, 1, 1),
    "phrases": ("h", phrases_command, 0, None),
    "mark": ("m", mark_command, 1, None),
}


def main(arguments):
    if not arguments or arguments[0] not in COMMANDS:
        return 2
    letter, command, least, most = COMMANDS[arguments[0]]
    try:
        patterns, options = parse_arguments(letter, arguments[1:])
        if len(patterns) < least or most is not None and len(patterns) > most:
            raise UsageError("wrong number of patterns")
        return command(Collection(patterns, options))
    except (UsageError, OSError, ValueError):
        return 2


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
