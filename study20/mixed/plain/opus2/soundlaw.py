"""Derive the words of a daughter language by sound laws."""

import re
import sys

MAX_REPEATS = 20


class Faulty(Exception):
    """A line that does not follow the description."""


def require(condition):
    if not condition:
        raise Faulty


# ---- patterns ----
# An item is a pair (members, kind): a tuple of one or more sounds, any of which fits, and
# SOUND or CLASS. In places there are also groups (items, OPTIONAL or REPEATED) and EDGE.

SOUND, CLASS, WHOLE, OPTIONAL, REPEATED = "sound", "class", "whole", "optional", "repeated"
EDGE = (None, "edge")


class Rule:
    def __init__(self, name, repeat, target, result, places, exceptions):
        self.name = name
        self.repeat = repeat
        self.target = target
        self.result = result
        self.places = places          # None if the rule applies everywhere
        self.exceptions = exceptions
        self.changed = 0              # number of words changed

    def apply_once(self, sounds):
        """Return the letters of the word after one application."""
        backwards = sounds[::-1]
        size = len(self.target)
        parts = []
        position = 0
        while position + size <= len(sounds):
            stretch = sounds[position:position + size]
            if (all(sound in item[0] for sound, item in zip(stretch, self.target))
                    and self.fits(sounds, backwards, position, position + size)):
                parts.append(self.replacement(stretch))
                if size:
                    position += size
                    continue
            if position < len(sounds):
                parts.append(sounds[position])
            position += 1
        return "".join(parts + sounds[position:])

    def fits(self, sounds, backwards, start, end):
        def fits_one(places):
            return any(matches(left, backwards, len(sounds) - start)
                       and matches(right, sounds, end) for left, right in places)
        return ((self.places is None or fits_one(self.places))
                and not fits_one(self.exceptions))

    def replacement(self, stretch):
        found = [item[0].index(sound) for sound, item in zip(stretch, self.target)
                 if item[1] == CLASS]
        letters = []
        for members, kind in self.result:
            if kind == WHOLE:
                letters += stretch
            elif kind == CLASS:
                letters.append(members[found.pop(0)])
            else:
                letters.append(members[0])
        return "".join(letters)


def matches(items, sounds, start):
    """Whether the items fit the sounds from start on, in any way."""
    positions = {start}
    for item in items:
        content, kind = item
        if item is EDGE:
            positions &= {len(sounds)}
        elif kind == OPTIONAL:
            positions = positions | advance(content, sounds, positions)
        elif kind == REPEATED:
            new = positions
            while new:
                new = advance(content, sounds, new) - positions
                positions = positions | new
        else:
            positions = advance([item], sounds, positions)
        if not positions:
            return False
    return True


def advance(items, sounds, positions):
    """The positions after the items, each a sound or class, from any of the positions."""
    for members, _ in items:
        positions = {position + 1 for position in positions
                     if position < len(sounds) and sounds[position] in members}
    return positions


# ---- rules file ----

class RuleBook:
    def __init__(self):
        self.sounds = set()
        self.classes = {}
        self.steps = []           # Rules, and stage names as strings
        self.sounds_closed = False
        self.splitter = re.compile("[a-z]")

    def split(self, letters):
        return self.splitter.findall(letters)

    @property
    def stages(self):
        return [step for step in self.steps if isinstance(step, str)]

    @property
    def rules(self):
        return [step for step in self.steps if isinstance(step, Rule)]

    def read_line(self, line):
        words = blank_split(line)
        if words[0] == "sounds":
            self.read_sounds(words[1:])
        elif words[0] == "class":
            self.sounds_closed = True
            self.read_class(words[1:])
        elif words[0] == "stage":
            require(len(words) == 2 and re.fullmatch("[A-Za-z0-9-]+", words[1]))
            require(words[1] not in self.stages)
            self.steps.append(words[1])
        else:
            self.sounds_closed = True
            self.read_rule(line)

    def read_sounds(self, words):
        require(words and not self.sounds_closed)
        require(all(re.fullmatch("[a-z]{2,}", word) for word in words))
        self.sounds.update(words)
        longest_first = sorted(self.sounds, key=len, reverse=True)
        self.splitter = re.compile("|".join(longest_first + ["[a-z]"]))

    def read_class(self, words):
        require(len(words) >= 3 and re.fullmatch("[A-Z]", words[0]) and words[1] == "=")
        require(words[0] not in self.classes)
        members = []
        for word in words[2:]:
            if word in self.classes:
                members += self.classes[word]
            else:
                require(word in self.sounds or re.fullmatch("[a-z]", word))
                members.append(word)
        require(len(set(members)) == len(members))
        self.classes[words[0]] = tuple(members)

    def read_rule(self, line):
        match = re.fullmatch(
            "[ \t]*rule[ \t]+([A-Za-z0-9-]+)([ \t]+repeat)?[ \t]*:([^>/!]*)>([^>/!]*)"
            "(?:/([^>/!]*))?(?:!([^>/!]*))?", line)
        require(match)
        name, repeat, target, result, places, exceptions = match.groups()
        require(all(rule.name != name for rule in self.rules))
        target = self.read_change(target)
        result = self.read_change(result)
        require(all(kind != WHOLE for _, kind in target))
        if not target:
            require(all(kind == SOUND for _, kind in result) and places is not None)
        classes = [members for members, kind in target if kind == CLASS]
        written = [members for members, kind in result if kind == CLASS]
        require(len(written) <= len(classes))
        require(all(len(a) == len(b) for a, b in zip(classes, written)))
        self.steps.append(Rule(name, repeat is not None, target, result,
                               None if places is None else self.read_places(places),
                               [] if exceptions is None else self.read_places(exceptions)))

    def read_change(self, text):
        """The items of a TARGET or RESULT; none for 0."""
        if text.strip(" \t") == "0":
            return []
        items = self.read_items(text)
        require(items)
        return items

    def read_items(self, text):
        """Read sounds, class names and @."""
        items = []
        for token in re.findall("[a-z]+|[^ \t]", text):
            if token in self.classes:
                items.append((self.classes[token], CLASS))
            elif token == "@":
                items.append((None, WHOLE))
            else:
                require(re.fullmatch("[a-z]+", token))
                items += [((sound,), SOUND) for sound in self.split(token)]
        return items

    def read_places(self, text):
        """A list of pairs (LEFT, RIGHT); the items of LEFT stand in reversed order."""
        places = []
        for place in text.split(","):
            sides = place.split("_")
            require(len(sides) == 2)
            left, right = (side.strip(" \t") for side in sides)
            left_edge = left.startswith("#")
            right_edge = right.endswith("#")
            left = self.read_side(left[1:] if left_edge else left)
            right = self.read_side(right[:-1] if right_edge else right)
            left = [(content[::-1], kind) if kind in (OPTIONAL, REPEATED) else (content, kind)
                    for content, kind in reversed(left)]
            places.append((left + [EDGE] * left_edge, right + [EDGE] * right_edge))
        return places

    def read_side(self, text):
        items = []
        # Every second piece is a group with its parentheses.
        for index, piece in enumerate(re.split(r"(\([^()]*\)\*?)", text)):
            if index % 2:
                content = self.read_items(piece.rstrip("*")[1:-1])
                require(content)
                items.append((content, REPEATED if piece.endswith("*") else OPTIONAL))
            else:
                content = self.read_items(piece)
                items += content
            require(all(kind != WHOLE for _, kind in content))
        return items


# ---- words ----

class Word:
    def __init__(self, line):
        parts = blank_split(line)
        self.letters = parts.pop(0)
        self.attested = None
        if parts and parts[0] == "=":
            require(len(parts) >= 2)
            self.attested = parts[1]
            parts = parts[2:]
            require(re.fullmatch("[a-z]+", self.attested))
        require(re.fullmatch("[a-z]+", self.letters))
        self.gloss = " ".join(parts)
        self.forms = []    # at each stage and at the end
        self.changes = []  # triples (rule name, before, after)
        self.result = None

    def derive(self, book):
        form = self.letters
        for step in book.steps:
            if isinstance(step, str):
                self.forms.append(form)
                continue
            before = form
            for _ in range(MAX_REPEATS if step.repeat else 1):
                previous = form
                form = step.apply_once(book.split(form))
                if form == previous:
                    break
            if form != before:
                step.changed += 1
                self.changes.append((step.name, before, form))
        self.forms.append(form)
        self.result = form

    def report(self, book, with_steps):
        line = " > ".join([self.letters] + [form or "-" for form in self.forms])
        if self.attested == self.result:
            line += " = ok"
        elif self.attested is not None:
            line += " = %s off by %d" % (
                self.attested, distance(book.split(self.result), book.split(self.attested)))
        if self.gloss:
            line += " '%s'" % self.gloss
        if not with_steps:
            return [line]
        return [line] + ["    %s: %s > %s" % (name, before or "-", after or "-")
                         for name, before, after in self.changes]


def distance(first, second):
    """The smallest number of insertions, deletions and replacements."""
    row = list(range(len(second) + 1))
    for index, sound in enumerate(first, 1):
        diagonal, row[0] = row[0], index
        for column, other in enumerate(second, 1):
            diagonal, row[column] = row[column], min(
                row[column] + 1, row[column - 1] + 1, diagonal + (sound != other))
    return row[-1]


# ---- main ----

def blank_split(line):
    return re.findall("[^ \t]+", line)


def numbered_lines(data):
    text = data.decode("utf-8", "surrogateescape").replace("\r\n", "\n")
    return enumerate(text.split("\n"), 1)


def read_rules(data):
    book = RuleBook()
    for number, line in numbered_lines(data):
        line = line.split(";", 1)[0].strip(" \t")
        if line:
            try:
                book.read_line(line)
            except Faulty:
                raise Faulty("rules line %d: error" % number) from None
    return book


def read_words(data):
    words = []
    for number, line in numbered_lines(data):
        if line.strip(" \t"):
            try:
                words.append(Word(line))
            except Faulty:
                raise Faulty("words line %d: error" % number) from None
    return words


def report(book, words, with_steps):
    lines = [" > ".join(["Word"] + book.stages + ["Result"])]
    sources = {}  # result -> its different words in order, as the keys of a dict
    for word in words:
        word.derive(book)
        lines += word.report(book, with_steps)
        sources.setdefault(word.result, {})[word.letters] = True
    lines += ["", "Rules"] + ["%s: %d" % (rule.name, rule.changed) for rule in book.rules]
    merged = ["%s: %s" % (result or "-", ", ".join(letters))
              for result, letters in sources.items() if len(letters) > 1]
    if merged:
        lines += ["", "Merged"] + merged
    return lines + ["", "Total: %d words, %d changed, %d attested, %d ok" % (
        len(words), sum(word.result != word.letters for word in words),
        sum(word.attested is not None for word in words),
        sum(word.attested == word.result for word in words))]


def read_file(name):
    with open(name, "rb") as file:
        return file.read()


def main(args):
    with_steps = args[:1] == ["-t"]
    names = args[1:] if with_steps else args
    if not 1 <= len(names) <= 2 or any(name.startswith("-") for name in names):
        print("usage: soundlaw.py [-t] RULES [WORDS]", file=sys.stderr)
        return 2
    try:
        rules_data = read_file(names[0])
        words_data = read_file(names[1]) if len(names) == 2 else sys.stdin.buffer.read()
    except (OSError, ValueError) as error:
        print("soundlaw: %s" % error, file=sys.stderr)
        return 2
    status = 0
    try:
        book = read_rules(rules_data)
        lines = report(book, read_words(words_data), with_steps)
    except Faulty as error:
        lines, status = [str(error)], 1
    text = "".join(line + "\n" for line in lines)
    sys.stdout.buffer.write(text.encode("utf-8", "surrogateescape"))
    return status


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
