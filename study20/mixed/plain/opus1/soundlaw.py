"""Derive the words of a daughter language: soundlaw.py [-t] RULES [WORDS]"""
import re
import sys
from collections import namedtuple

LETTERS = "abcdefghijklmnopqrstuvwxyz"
MAX_REPEATS = 20

# Items of patterns. Sounds and classes both become a Choice: the list of the
# sounds that fit.
Choice = namedtuple("Choice", "sounds is_class")
Group = namedtuple("Group", "items repeated")       # (ITEMS) and (ITEMS)*
EDGE = "#"
WHOLE = "@"

Place = namedtuple("Place", "left right")
Stage = namedtuple("Stage", "name")
Entry = namedtuple("Entry", "word attested gloss")


class LineError(Exception):
    """A line does not follow the description."""


def require(condition):
    if not condition:
        raise LineError


# ------------------------------------------------------------- patterns

TOKEN = re.compile(r"[ \t]*([a-z]+|\)\*|[A-Z0@>/!,_()#]|$)")


def tokenize(text):
    tokens = []
    position = 0
    while position < len(text):
        match = TOKEN.match(text, position)
        require(match)
        tokens.append(match[1])
        position = match.end()
    return [token for token in tokens if token]


def divide(tokens, separator):
    """Split a list of tokens at each separator."""
    parts = [[]]
    for token in tokens:
        if token == separator:
            parts.append([])
        else:
            parts[-1].append(token)
    return parts


def match_end(word, start, items):
    """All positions where a match of `items` from `start` on can end."""
    ends = {start}
    for item in items:
        if item == EDGE:
            ends &= {len(word)}
        elif isinstance(item, Choice):
            ends = {end + 1 for end in ends
                    if end < len(word) and word[end] in item.sounds}
        else:
            new = ends
            while new:
                new = {e for s in new for e in match_end(word, s, item.items)}
                new -= ends
                ends = ends | new
                if not item.repeated:
                    break
    return ends


def backwards(items):
    return [Group(backwards(item.items), item.repeated)
            if isinstance(item, Group) else item for item in reversed(items)]


class Rule:
    def __init__(self, name, repeating, target, result, places, exceptions):
        self.name = name
        self.repeating = repeating
        self.target = target            # Choices; none: insert sounds
        self.result = result            # sounds, WHOLE and Choices (classes)
        self.places = places            # None: everywhere
        self.exceptions = exceptions

    def applies(self, word, reverse, start):
        """`reverse` is the word from back to front, to match LEFT with."""
        end = start + len(self.target)
        if end > len(word) or any(
                sound not in item.sounds
                for sound, item in zip(word[start:end], self.target)):
            return False

        def fits(place):
            return (match_end(reverse, len(word) - start, place.left)
                    and match_end(word, end, place.right))

        return ((self.places is None or any(map(fits, self.places)))
                and not any(map(fits, self.exceptions)))

    def replacement(self, found):
        """The letters that replace the sounds found."""
        numbers = iter([item.sounds.index(sound)
                        for sound, item in zip(found, self.target)
                        if item.is_class])
        letters = ""
        for item in self.result:
            if item == WHOLE:
                letters += "".join(found)
            elif isinstance(item, Choice):
                letters += item.sounds[next(numbers)]
            else:
                letters += item
        return letters

    def apply_once(self, word):
        """Return the letters of the changed word."""
        length = len(self.target)
        reverse = word[::-1]
        pieces = []
        position = 0
        while position <= len(word):
            applies = self.applies(word, reverse, position)
            if applies:
                pieces.append(
                    self.replacement(word[position:position + length]))
            if applies and length:
                position += length
            else:
                pieces += word[position:position + 1]
                position += 1
        return "".join(pieces)

    def apply(self, form, split):
        for _ in range(MAX_REPEATS if self.repeating else 1):
            changed = self.apply_once(split(form))
            if changed == form:
                break
            form = changed
        return form


# ----------------------------------------------------------- rules file

class RuleBook:
    """The contents of a RULES file."""

    def __init__(self):
        self.sounds = set(LETTERS)
        self.classes = {}
        self.steps = []               # Rules and Stages in order
        self.sounds_allowed = True
        self.sound_pattern = re.compile("[a-z]")

    @property
    def rules(self):
        return [step for step in self.steps if isinstance(step, Rule)]

    @property
    def stages(self):
        return [step for step in self.steps if isinstance(step, Stage)]

    def split(self, letters):
        """Split letters into sounds, the longest first."""
        return self.sound_pattern.findall(letters)

    def read_line(self, line):
        keyword, _, rest = line.replace("\t", " ").partition(" ")
        parts = rest.split()
        if keyword == "sounds":
            self.read_sounds(parts)
        elif keyword == "class":
            self.read_class(parts)
        elif keyword == "stage":
            self.read_stage(parts)
        elif keyword == "rule":
            self.read_rule(rest)
        else:
            raise LineError

    def read_sounds(self, parts):
        require(self.sounds_allowed and parts)
        require(all(re.fullmatch("[a-z]{2,}", part) for part in parts))
        self.sounds.update(parts)
        self.sound_pattern = re.compile(
            "|".join(sorted(self.sounds, key=len, reverse=True)))

    def read_class(self, parts):
        self.sounds_allowed = False
        require(len(parts) >= 3 and parts[1] == "=")
        name = parts[0]
        require(re.fullmatch("[A-Z]", name) and name not in self.classes)
        members = []
        for part in parts[2:]:
            if part in self.classes:
                members += self.classes[part].sounds
            else:
                require(part in self.sounds)
                members.append(part)
        require(len(set(members)) == len(members))
        self.classes[name] = Choice(members, True)

    def read_stage(self, parts):
        require(len(parts) == 1 and re.fullmatch("[A-Za-z0-9-]+", parts[0]))
        require(all(stage.name != parts[0] for stage in self.stages))
        self.steps.append(Stage(parts[0]))

    def read_rule(self, text):
        self.sounds_allowed = False
        match = re.fullmatch(" *([A-Za-z0-9-]+)( +repeat)? *:(.*)", text)
        require(match)
        name, repeating, change = match.groups()
        require(all(rule.name != name for rule in self.rules))
        change, *exceptions = divide(tokenize(change), "!")
        change, *places = divide(change, "/")
        require(len(exceptions) <= 1 and len(places) <= 1)
        sides = divide(change, ">")
        require(len(sides) == 2)
        target, result = sides
        target = [] if target == ["0"] else self.items(target)
        result = [] if result == ["0"] else self.result_items(result)
        if not target:
            require(places and all(isinstance(item, str) and item != WHOLE
                                   for item in result))
        old = [item for item in target if item.is_class]
        new = [item for item in result if isinstance(item, Choice)]
        require(len(new) <= len(old))
        require(all(len(a.sounds) == len(b.sounds) for a, b in zip(old, new)))
        self.steps.append(Rule(
            name, bool(repeating), target, result,
            self.places(places[0]) if places else None,
            self.places(exceptions[0]) if exceptions else []))

    def items(self, tokens):
        """One or more sounds and class names."""
        require(tokens)
        items = []
        for token in tokens:
            if token in self.classes:
                items.append(self.classes[token])
            else:
                require(token[0] in LETTERS)
                items += [Choice([s], False) for s in self.split(token)]
        return items

    def result_items(self, tokens):
        require(tokens)
        items = []
        for token in tokens:
            if token == WHOLE:
                items.append(WHOLE)
            elif token in self.classes:
                items.append(self.classes[token])
            else:
                require(token[0] in LETTERS)
                items += self.split(token)
        return items

    def places(self, tokens):
        places = []
        for part in divide(tokens, ","):
            sides = divide(part, "_")
            require(len(sides) == 2)
            left, right = sides
            left = backwards(self.side(left, 0))
            places.append(Place(left, self.side(right, len(right) - 1)))
        return places

    def side(self, tokens, edge_index):
        """LEFT or RIGHT of a place; an edge may only stand at the index."""
        items = []
        group = None                  # the tokens inside of parentheses
        for index, token in enumerate(tokens):
            if token == "(":
                require(group is None)
                group = []
            elif token in (")", ")*"):
                require(group is not None)
                items.append(Group(self.items(group), token == ")*"))
                group = None
            elif group is not None:
                group.append(token)
            elif token == EDGE:
                require(index == edge_index)
                items.append(EDGE)
            else:
                items += self.items([token])
        require(group is None)
        return items


# ------------------------------------------------------------ word list

def read_entry(line):
    word, *parts = re.findall("[^ \t]+", line)
    require(re.fullmatch("[a-z]+", word))
    attested = None
    if parts and parts[0] == "=":
        require(len(parts) >= 2 and re.fullmatch("[a-z]+", parts[1]))
        attested = parts[1]
        parts = parts[2:]
    return Entry(word, attested, " ".join(parts))


def distance(first, second):
    """The fewest insertions, deletions and replacements."""
    row = list(range(len(second) + 1))
    for i, a in enumerate(first, 1):
        before, row = row, [i]
        for j, b in enumerate(second, 1):
            row.append(min(before[j] + 1, row[-1] + 1, before[j - 1] + (a != b)))
    return row[-1]


# --------------------------------------------------------------- output

def shown(form):
    return form or "-"


def derive(word, book):
    """Return the forms at the stages and at the end, and a list of
    (rule name, before, after) for the rules that changed the word."""
    form = word
    forms, changes = [], []
    for step in book.steps:
        if isinstance(step, Stage):
            forms.append(form)
            continue
        after = step.apply(form, book.split)
        if after != form:
            changes.append((step.name, form, after))
        form = after
    return forms + [form], changes


def report(book, entries, with_steps):
    lines = [" > ".join(["Word", *(s.name for s in book.stages), "Result"])]
    counts = {rule.name: 0 for rule in book.rules}
    sources = {}                      # result -> its words, without repeats
    changed = attested = ok = 0
    for entry in entries:
        forms, changes = derive(entry.word, book)
        result = forms[-1]
        line = " > ".join([entry.word, *map(shown, forms)])
        if entry.attested is not None:
            attested += 1
            if entry.attested == result:
                ok += 1
                line += " = ok"
            else:
                steps = distance(book.split(result), book.split(entry.attested))
                line += f" = {entry.attested} off by {steps}"
        if entry.gloss:
            line += f" '{entry.gloss}'"
        lines.append(line)
        for name, before, after in changes:
            counts[name] += 1
            if with_steps:
                lines.append(f"    {name}: {shown(before)} > {shown(after)}")
        changed += result != entry.word
        sources.setdefault(result, {})[entry.word] = True
    lines += ["", "Rules", *(f"{name}: {n}" for name, n in counts.items())]
    merged = [f"{shown(result)}: {', '.join(words)}"
              for result, words in sources.items() if len(words) > 1]
    if merged:
        lines += ["", "Merged", *merged]
    return lines + ["", f"Total: {len(entries)} words, {changed} changed,"
                        f" {attested} attested, {ok} ok"]


# -------------------------------------------------------------- program

def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as file:
        return file.read()


def each_line(text, name, read):
    """Call `read` for each line that is not blank and collect the results."""
    results = []
    for number, line in enumerate(text.split("\n"), 1):
        line = line.strip(" \t")
        if line:
            try:
                results.append(read(line))
            except LineError:
                raise LineError(f"{name} line {number}: error") from None
    return results


def main(args):
    with_steps = args[:1] == ["-t"]
    paths = args[with_steps:]
    if len(paths) not in (1, 2) or any(path.startswith("-") for path in paths):
        print("usage: soundlaw.py [-t] RULES [WORDS]", file=sys.stderr)
        return 2
    try:
        rules_text = read_text(paths[0])
        words_text = read_text(paths[1]) if paths[1:] else sys.stdin.read()
    except (OSError, ValueError) as error:
        print(error, file=sys.stderr)
        return 2
    book = RuleBook()
    try:
        each_line(re.sub(";.*", "", rules_text), "rules", book.read_line)
        entries = each_line(words_text, "words", read_entry)
    except LineError as error:
        print(error)
        return 1
    print("\n".join(report(book, entries, with_steps)))
    return 0


if __name__ == "__main__":
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8", errors="surrogateescape")
    sys.exit(main(sys.argv[1:]))
