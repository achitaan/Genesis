"""Concordances, word lists, neighbours, phrases and marked copies of texts."""
import os
import re
import sys
from collections import Counter
from fractions import Fraction

WORD = re.compile(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*")
SENTENCE_END = re.compile(r"[.!?]|\n[ \t]*\n")
ITEM = re.compile(r"[A-Za-z0-9'*?-]+")


class UsageError(Exception):
    pass


# ---------------------------------------------------------------- options

FLAG, TEXT, LIST = "flag", "text", "list"


def number(low, high=None):
    return low, high


# option -> (letters of its commands, kind or number range or choices, default)
OPTIONS = {
    "--text": ("lcphm", LIST, None),
    "--group": ("lcphm", LIST, None),
    "--case": ("lcphm", FLAG, False),
    "--not": ("lm", LIST, None),
    "--width": ("l", number(0, 200), 30),
    "--sort": ("l", ["text", "left", "right"], "text"),
    "--limit": ("l", number(1), None),
    "--stop": ("cph", LIST, None),
    "--min": ("cph", number(1), None),
    "--top": ("cph", number(1), None),
    "--format": ("cph", ["table", "csv"], "table"),
    "--by-text": ("c", FLAG, False),
    "--span": ("p", number(1, 20), 4),
    "--length": ("h", number(2, 9), 3),
    "--out": ("lcph", TEXT, None),
    "--into": ("m", TEXT, None),
    "--open": ("m", TEXT, "["),
    "--close": ("m", TEXT, "]"),
    "--force": ("m", FLAG, False),
}


def option_value(name, kind, text):
    if text is None:
        raise UsageError("value missing for " + name)
    if isinstance(kind, tuple):
        low, high = kind
        if not re.fullmatch(r"[0-9]+", text):
            raise UsageError("not a number: " + text)
        if int(text) < low or high is not None and int(text) > high:
            raise UsageError("out of range: " + text)
        return int(text)
    if isinstance(kind, list) and text not in kind:
        raise UsageError("wrong value for %s: %s" % (name, text))
    return text


def parse_arguments(letter, words):
    """Return (patterns, options); the options are named without the dashes."""
    given = {name: [] for name, (letters, kind, _) in OPTIONS.items() if kind == LIST}
    patterns = []
    rest = iter(words)
    for word in rest:
        if not word.startswith("--"):
            patterns.append(word)
            continue
        letters, kind, _ = OPTIONS.get(word, ("", None, None))
        if letter not in letters:
            raise UsageError("unknown option " + word)
        if kind == LIST:
            given[word].append(option_value(word, kind, next(rest, None)))
        elif word in given:
            raise UsageError("repeated option " + word)
        else:
            given[word] = True if kind == FLAG else option_value(word, kind, next(rest, None))
    options = {name[2:]: given.get(name, default)
               for name, (_, _, default) in OPTIONS.items()}
    if not options["text"]:
        raise UsageError("--text is needed")
    return patterns, options


# ---------------------------------------------------------------- texts and words

class Text:
    """A text and its words. `sentences` holds the number of the sentence of each word."""

    def __init__(self, path, content, fold):
        self.path = path
        self.content = content
        self.spans = [match.span() for match in WORD.finditer(content)]
        self.words = [fold(content[start:end]) for start, end in self.spans]
        self.sentences = []
        sentence = position = 0
        for start, end in self.spans:
            if SENTENCE_END.search(content, position, start) and self.sentences:
                sentence += 1
            self.sentences.append(sentence)
            position = end


def read_file(path):
    with open(path, encoding="ascii", newline="\n") as handle:
        return handle.read()


def stop_walking(error):
    raise error


def text_paths(given):
    """The paths of all texts in order, each once."""
    paths = []
    for path in given:
        path = os.path.normpath(path)
        if os.path.isdir(path):
            paths += sorted(os.path.normpath(os.path.join(folder, name))
                            for folder, _, names in os.walk(path, onerror=stop_walking)
                            for name in names if name.endswith(".txt"))
        else:
            paths.append(path)
    return list(dict.fromkeys(paths))


def read_groups(paths, fold):
    """Return {word: head} for all words of all families."""
    heads = {}
    for path in paths:
        for line in read_file(path).split("\n"):
            if not line.strip() or line.startswith("#"):
                continue
            head, colon, rest = fold(line).partition(":")
            words = rest.split()
            if not colon or not words or not all(map(WORD.fullmatch, [head] + words)):
                raise UsageError("malformed group: " + line)
            family = {head, *words}
            if any(word in heads for word in family):
                raise UsageError("word in two groups: " + line)
            heads.update(dict.fromkeys(family, head))
    return heads


class Collection:
    """Everything the commands work on."""

    def __init__(self, options):
        self.fold = str if options["case"] else str.lower
        self.heads = read_groups(options["group"], self.fold)
        self.texts = [Text(path, read_file(path), self.fold)
                      for path in text_paths(options["text"])]
        if not self.texts:
            raise UsageError("no texts")
        self.size = sum(len(text.words) for text in self.texts)

    def listed(self, word):
        """The form under which a word is counted."""
        return self.heads.get(word, word)

    def totals(self):
        return Counter(self.listed(word) for text in self.texts for word in text.words)

    # ------------------------------------------------------------ patterns

    def compile(self, pattern):
        """Turn a pattern into a list of functions, each testing one word."""
        items = pattern.split(" ")
        tests = [self.compile_item(self.fold(item)) for item in items if item]
        if not tests:
            raise UsageError("empty pattern")
        return tests

    def compile_item(self, item):
        if item.startswith("@"):
            if item[1:] not in self.heads.values():
                raise UsageError("unknown group " + item)
            return lambda word: self.heads.get(word) == item[1:]
        if not ITEM.fullmatch(item):
            raise UsageError("malformed pattern " + item)
        regex = re.compile(re.escape(item).replace(r"\*", ".*").replace(r"\?", "."))
        return lambda word: regex.fullmatch(word) is not None

    def occurrences(self, text, patterns, excluded=()):
        """The places (first word, word after the last) where a pattern fits, in order."""
        found = set()
        for tests in patterns:
            for start in range(len(text.words) - len(tests) + 1):
                end = start + len(tests)
                if (text.sentences[start] == text.sentences[end - 1]
                        and all(test(word) for test, word in zip(tests, text.words[start:end]))):
                    found.add((start, end))
        if excluded:
            banned = {text.sentences[start] for start, _ in self.occurrences(text, excluded)}
            found = {place for place in found if text.sentences[place[0]] not in banned}
        return sorted(found)


# ---------------------------------------------------------------- lists

def two_decimals(value):
    cents = int(value * 100 + Fraction(1, 2))
    return "%d.%02d" % divmod(cents, 100)


def csv_entry(text):
    if "," in text or '"' in text:
        return '"%s"' % text.replace('"', '""')
    return text


def list_result(collection, options, heading, rows, default_min):
    """Select, order and print the rows; the second column of a row is its frequency."""
    stop = {collection.fold(word) for path in options["stop"]
            for word in read_file(path).split()}
    least = options["min"] or default_min
    rows = [row for row in rows if row[1] >= least
            and not any(word in stop for word in outer_words(row[0]))]
    rows.sort(key=lambda row: (-row[1], row[0]))
    rows = rows[:options["top"]]
    table = [heading] + [[str(entry) for entry in row] for row in rows]
    if options["format"] == "csv":
        lines = [",".join(map(csv_entry, row)) for row in table]
    else:
        widths = [max(map(len, column)) for column in zip(*table)]
        lines = ["  ".join([row[0].ljust(widths[0])]
                           + [entry.rjust(width) for entry, width in zip(row[1:], widths[1:])])
                 for row in table]
    return (0 if rows else 1), lines


def outer_words(entry):
    """The first and the last word of a phrase; for a single word this word."""
    words = entry.split(" ")
    return words[0], words[-1]


def count(collection, patterns, options):
    if any(len(tests) != 1 for tests in patterns):
        raise UsageError("count takes patterns of one item")
    counts = []
    for text in collection.texts:
        counts.append(Counter(collection.listed(word) for word in text.words
                              if not patterns or any(tests[0](word) for tests in patterns)))
    rows = []
    for word, total in sum(counts, Counter()).items():
        row = [word, total, two_decimals(Fraction(total * 1000, collection.size)),
               sum(word in counter for counter in counts)]
        if options["by-text"]:
            row += [counter[word] for counter in counts]
        rows.append(row)
    heading = ["word", "total", "rate", "texts"]
    if options["by-text"]:
        heading += [text.path for text in collection.texts]
    return list_result(collection, options, heading, rows, 1)


def near_words(text, places, span):
    """The numbers of all words that are near an occurrence and in none."""
    near = set()
    inside = set()
    for start, end in places:
        inside.update(range(start, end))
        for index in range(max(0, start - span), min(len(text.words), end + span)):
            if text.sentences[index] == text.sentences[start]:
                near.add(index)
    return near - inside


def pairs(collection, patterns, options):
    near = Counter()
    for text in collection.texts:
        places = collection.occurrences(text, patterns)
        near.update(collection.listed(text.words[index])
                    for index in near_words(text, places, options["span"]))
    all_near = sum(near.values())
    totals = collection.totals()
    rows = [[word, times, totals[word],
             two_decimals(Fraction(times * collection.size, all_near * totals[word]))]
            for word, times in near.items()]
    return list_result(collection, options, ["word", "near", "total", "ratio"], rows, 2)


def phrases(collection, patterns, options):
    length = options["length"]
    counts = Counter()
    texts = Counter()
    for text in collection.texts:
        places = collection.occurrences(text, patterns)
        words = [collection.listed(word) for word in text.words]
        found = Counter()
        for start in range(len(words) - length + 1):
            end = start + length
            if text.sentences[start] == text.sentences[end - 1] and (
                    not patterns or any(start <= first and last <= end for first, last in places)):
                found[" ".join(words[start:end])] += 1
        counts.update(found)
        texts.update(found.keys())
    rows = [[phrase, times, texts[phrase]] for phrase, times in counts.items()]
    return list_result(collection, options, ["phrase", "count", "texts"], rows, 2)


# ---------------------------------------------------------------- lines and marks

def squeeze(text):
    return re.sub(r"[ \t\n]+", " ", text)


def context_line(text, place, width):
    first, last = text.spans[place[0]][0], text.spans[place[1] - 1][1]
    left = squeeze(text.content[:first]).lstrip(" ")
    right = squeeze(text.content[last:]).rstrip(" ")
    left = left[max(0, len(left) - width):].rjust(width)
    line = text.content.count("\n", 0, first) + 1
    return ("%s:%d: %s[%s]%s" % (text.path, line, left, squeeze(text.content[first:last]),
                                 right[:width])).rstrip(" ")


def neighbours(text, place, side):
    """The three words before or after the place, nearest first."""
    start, end = place
    if side == "left":
        return text.words[max(0, start - 3):start][::-1]
    return text.words[end:end + 3]


def lines(collection, patterns, options):
    excluded = [collection.compile(pattern) for pattern in options["not"]]
    places = [(text, place) for text in collection.texts
              for place in collection.occurrences(text, patterns, excluded)]
    if options["sort"] != "text":
        places.sort(key=lambda item: neighbours(*item, options["sort"]))
    result = [context_line(text, place, options["width"])
              for text, place in places[:options["limit"]]]
    return (0 if places else 1), result + ["%d occurrences" % len(places)]


def marked_copy(text, places, before, after):
    """Return (the text with marks, number of marks)."""
    parts = []
    position = marks = next_word = 0
    for start, end in sorted(places, key=lambda place: (place[0], -place[1])):
        if start < next_word:
            continue
        first, last = text.spans[start][0], text.spans[end - 1][1]
        parts += [text.content[position:first], before, text.content[first:last], after]
        position, next_word = last, end
        marks += 1
    return "".join(parts) + text.content[position:], marks


def check_target(path, force):
    if os.path.isdir(path) or os.path.exists(path) and not force:
        raise UsageError("exists already: " + path)
    folder = os.path.dirname(path)
    while folder and not os.path.isdir(folder):
        if os.path.exists(folder):
            raise UsageError("not a folder: " + folder)
        folder = os.path.dirname(folder)


def mark(collection, patterns, options):
    if not options["into"]:
        raise UsageError("--into is needed")
    excluded = [collection.compile(pattern) for pattern in options["not"]]
    copies = []
    result = []
    total = 0
    for text in collection.texts:
        places = collection.occurrences(text, patterns, excluded)
        if places:
            content, marks = marked_copy(text, places, options["open"], options["close"])
            copies.append((os.path.join(options["into"], text.path), content))
            result.append("%s: %d" % (text.path, marks))
            total += marks
    for path, _ in copies:
        check_target(path, options["force"])
    for path, content in copies:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        write_file(path, content)
    return (0 if total else 1), result + ["%d marks in %d texts" % (total, len(copies))]


# ---------------------------------------------------------------- main program

# command -> (function, its letter in OPTIONS, fewest patterns, most patterns)
COMMANDS = {
    "lines": (lines, "l", 1, None),
    "count": (count, "c", 0, None),
    "pairs": (pairs, "p", 1, 1),
    "phrases": (phrases, "h", 0, None),
    "mark": (mark, "m", 1, None),
}


def write_file(path, content):
    with open(path, "w", encoding="ascii", newline="\n") as handle:
        handle.write(content)


def run(words):
    if not words or words[0] not in COMMANDS:
        raise UsageError("unknown or missing command")
    function, letter, fewest, most = COMMANDS[words[0]]
    patterns, options = parse_arguments(letter, words[1:])
    if len(patterns) < fewest or most is not None and len(patterns) > most:
        raise UsageError("wrong number of patterns")
    collection = Collection(options)
    status, result = function(collection, [collection.compile(pattern) for pattern in patterns],
                              options)
    output = "".join(line + "\n" for line in result)
    if options["out"] is None:
        sys.stdout.write(output)
    else:
        write_file(options["out"], output)
    return status


def main():
    try:
        return run(sys.argv[1:])
    except (UsageError, OSError, ValueError) as error:
        print("concord: %s" % error, file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
