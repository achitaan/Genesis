"""Derive words through ordered sound changes in a family of languages.

Commands are read from stdin. `Rule` is a compiled sound change, `Language` a
node in the family tree owning some rules, `align` compares two forms, and
`Lexicon` carries out the commands.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

NOTHING = "0"  # an empty form, pattern or condition
GAP = "-"
EDGE = "#"


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


# --- Sound changes ---------------------------------------------------------


@dataclass(frozen=True)
class ContextItem:
    letters: str  # any one of these
    repeat: str  # "" exactly once, "?" at most once, "*" any number of times


@dataclass(frozen=True)
class Context:
    """A condition on what follows a position in a word.

    The condition on what precedes one is expressed as a Context on the
    reversed word, with its items reversed.
    """

    items: tuple
    at_edge: bool  # the word must end after the items

    def holds(self, word, position):
        """Whether the items can match from `position` on."""
        positions = {position}  # where a match of the items so far can end
        for item in self.items:
            advanced = self._advance(word, positions, item)
            if item.repeat == "":
                positions = advanced
            elif item.repeat == "?":
                positions |= advanced
            else:
                while not advanced <= positions:
                    positions |= advanced
                    advanced = self._advance(word, advanced, item)
        return len(word) in positions if self.at_edge else bool(positions)

    @staticmethod
    def _advance(word, positions, item):
        return {p + 1 for p in positions if p < len(word) and word[p] in item.letters}


@dataclass(frozen=True)
class MappedLetter:
    """An output letter that depends on the letter matched at `source_index`."""

    source_index: int
    source_letters: str
    letters: str

    def produce(self, matched):
        return self.letters[self.source_letters.index(matched[self.source_index])]


@dataclass(frozen=True)
class Rule:
    source: tuple  # for each letter, the letters it may be
    target: tuple  # of str (fixed) and MappedLetter
    left: Context  # applies to the reversed word
    right: Context

    def apply(self, word):
        """Rewrite a word from left to right; matching sees the original word."""
        backwards = word[::-1]
        width = len(self.source)
        result = []
        position = 0
        while position <= len(word):
            matches = (
                self._source_matches(word, position)
                and self.left.holds(backwards, len(word) - position)
                and self.right.holds(word, position + width)
            )
            if matches:
                result.append(self._replacement(word[position : position + width]))
            if matches and width > 0:
                position += width
            else:
                result.append(word[position : position + 1])
                position += 1
        return "".join(result)

    def _source_matches(self, word, position):
        return position + len(self.source) <= len(word) and all(
            word[position + offset] in letters
            for offset, letters in enumerate(self.source)
        )

    def _replacement(self, matched):
        return "".join(
            part.produce(matched) if isinstance(part, MappedLetter) else part
            for part in self.target
        )


def compile_rule(classes, source, target, left, right):
    """Build a Rule from its four written patterns, whose form is valid."""
    for symbol in source + target + left + right:
        if symbol.isupper() and symbol not in classes:
            raise CommandError(f"unknown class {symbol}")
    source = "" if source == NOTHING else source
    target = "" if target == NOTHING else target
    return Rule(
        source=tuple(classes.get(symbol, symbol) for symbol in source),
        target=compile_target(classes, source, target),
        left=compile_context(classes, left, reverse=True),
        right=compile_context(classes, right),
    )


def compile_target(classes, source, target):
    """Pair the i-th class of the target with the i-th of the source."""
    class_positions = iter([i for i, symbol in enumerate(source) if symbol.isupper()])
    parts = []
    for symbol in target:
        if symbol.islower():
            parts.append(symbol)
            continue
        index = next(class_positions, None)
        if index is None or len(classes[source[index]]) != len(classes[symbol]):
            raise CommandError("class mismatch")
        parts.append(MappedLetter(index, classes[source[index]], classes[symbol]))
    return tuple(parts)


def compile_context(classes, text, reverse=False):
    items = [
        ContextItem(classes.get(symbol, symbol), repeat)
        for symbol, repeat in re.findall(r"([a-zA-Z])([?*]?)", text)
    ]
    if reverse:
        items.reverse()
    return Context(tuple(items), at_edge=EDGE in text)


# --- Languages -------------------------------------------------------------


@dataclass(eq=False)
class Language:
    name: str
    parent: "Language | None" = None
    rules: dict = field(default_factory=dict)  # own rules by name, in order

    def history(self):
        """(owner, rule name, rule) for all rules, the oldest ancestor's first."""
        lineage = []
        language = self
        while language is not None:
            lineage.append(language)
            language = language.parent
        return [
            (owner, name, rule)
            for owner in reversed(lineage)
            for name, rule in owner.rules.items()
        ]

    def derive_all(self, words):
        """The present form of each word."""
        history = self.history()
        forms = []
        for form in words:
            for _, _, rule in history:
                form = rule.apply(form)
            forms.append(form)
        return forms


# --- Alignment -------------------------------------------------------------


def align(a, b):
    """Align two forms at least cost; return (cost, list of letter pairs)."""
    costs = [[i + j for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i, letter_a in enumerate(a, start=1):
        for j, letter_b in enumerate(b, start=1):
            costs[i][j] = min(
                costs[i - 1][j - 1] + (letter_a != letter_b),
                costs[i - 1][j] + 1,
                costs[i][j - 1] + 1,
            )

    pairs = []
    i, j = len(a), len(b)
    while i or j:
        cost = costs[i][j]
        if i and j and cost == costs[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            i, j = i - 1, j - 1
            pairs.append((a[i], b[j]))
        elif i and cost == costs[i - 1][j] + 1:
            i -= 1
            pairs.append((a[i], GAP))
        else:
            j -= 1
            pairs.append((GAP, b[j]))
    pairs.reverse()
    return costs[-1][-1], pairs


# --- Commands --------------------------------------------------------------


def show_form(form):
    return form or NOTHING


class Lexicon:
    """Carries out commands. Each method returns the list of lines to print."""

    def __init__(self):
        self.classes = {}
        self.languages = {}
        self.words = []

    def _require_language(self, name):
        if name not in self.languages:
            raise CommandError("unknown language")
        return self.languages[name]

    def _require_words(self):
        if not self.words:
            raise CommandError("no words")

    def add_class(self, name, letters):
        if name in self.classes:
            raise CommandError("duplicate class")
        self.classes[name] = letters
        return []

    def add_language(self, name, parent_name=None):
        parent = None if parent_name is None else self._require_language(parent_name)
        if name in self.languages:
            raise CommandError("duplicate language")
        self.languages[name] = Language(name, parent)
        return []

    def add_word(self, word):
        if word in self.words:
            raise CommandError("duplicate word")
        self.words.append(word)
        return []

    def add_rule(self, language_name, name, source, target, left, right):
        language = self._require_language(language_name)
        if name in language.rules:
            raise CommandError("duplicate rule")
        language.rules[name] = compile_rule(self.classes, source, target, left, right)
        return []

    def drop(self, language_name, name):
        language = self._require_language(language_name)
        if name not in language.rules:
            raise CommandError("unknown rule")
        del language.rules[name]
        return []

    def derive(self, language_name, word):
        language = self._require_language(language_name)
        lines = [word]
        form = word
        for owner, name, rule in language.history():
            changed = rule.apply(form)
            if changed != form:
                lines.append(f"  {owner.name}.{name} {show_form(changed)}")
            form = changed
        return lines + [f"= {show_form(form)}"]

    def table(self, language_name):
        language = self._require_language(language_name)
        self._require_words()
        width = max(map(len, self.words))
        lines = []
        words_by_form = {}
        for word, form in zip(self.words, language.derive_all(self.words)):
            lines.append(f"{word:<{width}}  {show_form(form)}")
            words_by_form.setdefault(form, []).append(word)
        for form, words in sorted(words_by_form.items()):
            if len(words) > 1:
                lines.append(f"merged {show_form(form)}: {' '.join(words)}")
        return lines

    def compare(self, name_a, name_b):
        a = self._require_language(name_a)
        b = self._require_language(name_b)
        self._require_words()
        counts = Counter()
        distance = 0
        for form_a, form_b in zip(a.derive_all(self.words), b.derive_all(self.words)):
            cost, pairs = align(form_a, form_b)
            distance += cost
            counts.update(pairs)
        # GAP sorts before the letters in ASCII.
        ranked = sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))
        return [f"{x}:{y} {count}" for (x, y), count in ranked] + [
            f"distance {distance}"
        ]


# --- Command language ------------------------------------------------------


def word_parser(pattern):
    """Make a parser for argument words that match a regular expression."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise CommandError("bad arguments")
        return word

    return parse


def parse_class_letters(word):
    if not re.fullmatch(r"[a-z]+", word) or len(set(word)) < len(word):
        raise CommandError("bad arguments")
    return word


parse_name = word_parser(r"[a-z]{1,10}")
parse_word = word_parser(r"[a-z]{1,20}")
parse_class_name = word_parser(r"[A-Z]")
parse_letters = word_parser(r"0|[a-zA-Z]+")
parse_left = word_parser(r"0|(?=.)#?([a-zA-Z][?*]?)*")
parse_right = word_parser(r"0|(?=.)([a-zA-Z][?*]?)*#?")

# Command word -> its forms, each (method, parser of each argument). The forms
# of one command differ in their number of arguments.
COMMANDS = {
    "class": [(Lexicon.add_class, (parse_class_name, parse_class_letters))],
    "language": [
        (Lexicon.add_language, (parse_name,)),
        (Lexicon.add_language, (parse_name, parse_name)),
    ],
    "word": [(Lexicon.add_word, (parse_word,))],
    "rule": [
        (
            Lexicon.add_rule,
            (
                parse_name,
                parse_name,
                parse_letters,
                parse_letters,
                parse_left,
                parse_right,
            ),
        )
    ],
    "drop": [(Lexicon.drop, (parse_name, parse_name))],
    "derive": [(Lexicon.derive, (parse_name, parse_word))],
    "table": [(Lexicon.table, (parse_name,))],
    "compare": [(Lexicon.compare, (parse_name, parse_name))],
}


def execute(lexicon, words):
    command, *arguments = words
    if command not in COMMANDS:
        raise CommandError("unknown command")
    for method, parsers in COMMANDS[command]:
        if len(parsers) == len(arguments):
            values = [parse(word) for parse, word in zip(parsers, arguments)]
            return method(lexicon, *values)
    raise CommandError("bad arguments")


def run(text):
    """Yield the output lines for a whole input."""
    lexicon = Lexicon()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(lexicon, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
