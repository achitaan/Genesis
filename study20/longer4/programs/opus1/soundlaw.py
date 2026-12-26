"""Derive words through ordered sound changes.

Parts, from the bottom up:
  patterns      letters, classes and contexts, and how they match a word
  SoundChange   one rule body, applied to a whole word
  alignment     cheapest letter-by-letter alignment of two forms
  Workshop      languages, words and classes; one method per command
  COMMANDS      the command language: argument patterns and the method to call
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field
from typing import NamedTuple, Optional

NOTHING = "0"
GAP = "-"


class CommandError(Exception):
    """A command that cannot be carried out; the text is the message to print."""


def show_form(form):
    return form or NOTHING


# --- Patterns --------------------------------------------------------------
# A symbol is one character: a lowercase letter, or an uppercase class name.

class ContextItem(NamedTuple):
    symbol: str
    quantifier: str  # "", "?" or "*"


class Context(NamedTuple):
    """A condition on one side of a change, read outwards from the change."""
    items: tuple
    at_edge: bool


def parse_context(word, outward):
    """Read LEFT (outward = -1) or RIGHT (outward = 1)."""
    items = [ContextItem(*pair) for pair in re.findall(r"([a-zA-Z])([?*]?)", word)]
    return Context(tuple(items[::outward]), "#" in word)


class ContextMatcher:
    """Tests a context next to a position, going outwards in one direction."""

    def __init__(self, context, outward, classes):
        self._items = [(classes.get(item.symbol, item.symbol), item.quantifier)
                       for item in context.items]
        self._at_edge = context.at_edge
        self._outward = outward

    def matches(self, word, position):
        """Follow all possible matches at once, as a set of end positions."""
        positions = {position}
        for letters, quantifier in self._items:
            stepped = self._step(word, positions, letters)
            if quantifier == "":
                positions = stepped
            elif quantifier == "?":
                positions |= stepped
            else:
                while not stepped <= positions:
                    positions |= stepped
                    stepped = self._step(word, stepped, letters)
        if self._at_edge:
            return (len(word) if self._outward > 0 else 0) in positions
        return bool(positions)

    def _step(self, word, positions, letters):
        """The positions one letter further out, where that letter is allowed."""
        next_letter = 0 if self._outward > 0 else -1
        return {position + self._outward for position in positions
                if 0 <= position + next_letter < len(word)
                and word[position + next_letter] in letters}


# --- Sound changes ---------------------------------------------------------

class RuleText(NamedTuple):
    """A rule body as written, checked for form but not for class names."""
    source: str
    target: str
    left: Context
    right: Context

    def symbols(self):
        """All symbols in the order written."""
        yield from self.source
        yield from self.target
        yield from (item.symbol for item in reversed(self.left.items))
        yield from (item.symbol for item in self.right.items)


def class_names(symbols):
    return [symbol for symbol in symbols if symbol.isupper()]


class SoundChange:
    """A rule body bound to its classes, ready to apply to words."""

    def __init__(self, text, classes):
        self._source = [classes.get(symbol, symbol) for symbol in text.source]
        self._target = self._bind_target(text, classes)
        self._left = ContextMatcher(text.left, -1, classes)
        self._right = ContextMatcher(text.right, 1, classes)

    @staticmethod
    def _bind_target(text, classes):
        """For each target symbol, a (letters, partner) pair.

        A plain letter has partner None. A class has as partner the index in
        FROM of the class with the same rank there.
        """
        partners = [index for index, symbol in enumerate(text.source) if symbol.isupper()]
        if len(class_names(text.target)) > len(partners):
            raise CommandError("class mismatch")
        remaining = iter(partners)
        bound = []
        for symbol in text.target:
            if symbol.islower():
                bound.append((symbol, None))
                continue
            partner = next(remaining)
            if len(classes[symbol]) != len(classes[text.source[partner]]):
                raise CommandError("class mismatch")
            bound.append((classes[symbol], partner))
        return bound

    def apply(self, word):
        result = []
        position = 0
        while position <= len(word):
            matched = self._matches(word, position)
            if matched:
                result.append(self._replacement(word, position))
            if matched and self._source:
                position += len(self._source)
            else:
                result.append(word[position:position + 1])
                position += 1
        return "".join(result)

    def _matches(self, word, start):
        end = start + len(self._source)
        return (end <= len(word)
                and all(letter in allowed
                        for letter, allowed in zip(word[start:end], self._source))
                and self._left.matches(word, start)
                and self._right.matches(word, end))

    def _replacement(self, word, start):
        return "".join(
            letters if partner is None
            else letters[self._source[partner].index(word[start + partner])]
            for letters, partner in self._target)


# --- Alignment -------------------------------------------------------------

def alignment_costs(first, second):
    """costs[i][j] is the least cost of aligning first[:i] with second[:j]."""
    costs = [list(range(len(second) + 1))]
    for i, letter in enumerate(first, start=1):
        above = costs[-1]
        row = [i]
        for j, other in enumerate(second, start=1):
            row.append(min(above[j - 1] + (letter != other), above[j] + 1, row[j - 1] + 1))
        costs.append(row)
    return costs


def align(first, second):
    """Return (cost, pairs) of the preferred cheapest alignment, last pair first."""
    costs = alignment_costs(first, second)
    i, j = len(first), len(second)
    pairs = []
    while i or j:
        cost = costs[i][j]
        if i and j and cost == costs[i - 1][j - 1] + (first[i - 1] != second[j - 1]):
            i, j = i - 1, j - 1
            pairs.append((first[i], second[j]))
        elif i and cost == costs[i - 1][j] + 1:
            i -= 1
            pairs.append((first[i], GAP))
        else:
            j -= 1
            pairs.append((GAP, second[j]))
    return costs[-1][-1], pairs


# --- Languages -------------------------------------------------------------

@dataclass(eq=False)
class Language:
    name: str
    parent: Optional["Language"]
    rules: dict = field(default_factory=dict)  # rule name -> SoundChange, in order

    def history(self):
        """All rules that apply, oldest first, as (label, change) pairs."""
        lineage = []
        language = self
        while language:
            lineage.append(language)
            language = language.parent
        return [(f"{owner.name}.{name}", change)
                for owner in reversed(lineage)
                for name, change in owner.rules.items()]


def derive_form(history, word):
    for _, change in history:
        word = change.apply(word)
    return word


class Workshop:
    """All classes, languages and words. Methods check before changing anything."""

    def __init__(self):
        self._classes = {}
        self._languages = {}
        self._words = {}  # used as an ordered set

    def _language(self, name):
        if name not in self._languages:
            raise CommandError("unknown language")
        return self._languages[name]

    def _forms(self, language):
        """The language's forms of all added words, in order of entry."""
        if not self._words:
            raise CommandError("no words")
        history = language.history()
        return [derive_form(history, word) for word in self._words]

    # Commands

    def add_class(self, name, letters):
        if name in self._classes:
            raise CommandError("duplicate class")
        self._classes[name] = letters
        return []

    def add_language(self, name, parent_name=None):
        parent = None if parent_name is None else self._language(parent_name)
        if name in self._languages:
            raise CommandError("duplicate language")
        self._languages[name] = Language(name, parent)
        return []

    def add_word(self, word):
        if word in self._words:
            raise CommandError("duplicate word")
        self._words[word] = None
        return []

    def add_rule(self, language_name, rule_name, source, target, left, right):
        language = self._language(language_name)
        if rule_name in language.rules:
            raise CommandError("duplicate rule")
        text = RuleText(source, target, left, right)
        for name in class_names(text.symbols()):
            if name not in self._classes:
                raise CommandError(f"unknown class {name}")
        language.rules[rule_name] = SoundChange(text, self._classes)
        return []

    def drop_rule(self, language_name, rule_name):
        language = self._language(language_name)
        if rule_name not in language.rules:
            raise CommandError("unknown rule")
        del language.rules[rule_name]
        return []

    def derive(self, language_name, word):
        output = [word]
        for label, change in self._language(language_name).history():
            changed = change.apply(word)
            if changed != word:
                output.append(f"  {label} {show_form(changed)}")
                word = changed
        return output + [f"= {show_form(word)}"]

    def table(self, language_name):
        forms = self._forms(self._language(language_name))
        width = max(map(len, self._words))
        output = []
        words_by_form = {}
        for word, form in zip(self._words, forms):
            output.append(f"{word:<{width}}  {show_form(form)}")
            words_by_form.setdefault(form, []).append(word)
        for form, words in sorted(words_by_form.items()):
            if len(words) > 1:
                output.append(f"merged {show_form(form)}: {' '.join(words)}")
        return output

    def compare(self, first_name, second_name):
        first = self._language(first_name)
        second = self._language(second_name)
        counts = Counter()
        distance = 0
        for forms in zip(self._forms(first), self._forms(second)):
            cost, pairs = align(*forms)
            distance += cost
            counts.update(pairs)
        # GAP sorts before all letters in ASCII.
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        return [f"{x}:{y} {count}" for (x, y), count in ranked] + [f"distance {distance}"]


# --- Command language ------------------------------------------------------
# An argument parser turns a word into a value or raises ValueError.

def matching(pattern, convert=str):
    """Make a parser for words that match a regular expression entirely."""
    compiled = re.compile(pattern)

    def parse(word):
        if not compiled.fullmatch(word):
            raise ValueError(word)
        return convert(word)

    return parse


def distinct_letters(word):
    if len(set(word)) != len(word):
        raise ValueError(word)
    return word


NAME = matching(r"[a-z]{1,10}")
WORD = matching(r"[a-z]{1,20}")
CLASS_NAME = matching(r"[A-Z]")
CLASS_LETTERS = matching(r"[a-z]+", distinct_letters)
SYMBOLS = matching(r"0|[a-zA-Z]+", lambda word: "" if word == NOTHING else word)
LEFT = matching(r"0|#|#?([a-zA-Z][?*]?)+", lambda word: parse_context(word, -1))
RIGHT = matching(r"0|#|([a-zA-Z][?*]?)+#?", lambda word: parse_context(word, 1))

# Command name -> (accepted argument lists, method)
COMMANDS = {
    "class": ([(CLASS_NAME, CLASS_LETTERS)], Workshop.add_class),
    "language": ([(NAME,), (NAME, NAME)], Workshop.add_language),
    "word": ([(WORD,)], Workshop.add_word),
    "rule": ([(NAME, NAME, SYMBOLS, SYMBOLS, LEFT, RIGHT)], Workshop.add_rule),
    "drop": ([(NAME, NAME)], Workshop.drop_rule),
    "derive": ([(NAME, WORD)], Workshop.derive),
    "table": ([(NAME,)], Workshop.table),
    "compare": ([(NAME, NAME)], Workshop.compare),
}


def parse_arguments(signatures, words):
    """Parse words by the signature that has as many arguments."""
    for parsers in signatures:
        if len(parsers) == len(words):
            try:
                return [parse(word) for parse, word in zip(parsers, words)]
            except ValueError:
                break
    raise CommandError("bad arguments")


def execute(workshop, words):
    """Carry out one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    signatures, method = COMMANDS[words[0]]
    return method(workshop, *parse_arguments(signatures, words[1:]))


def run(text):
    """Yield the output lines for a whole input."""
    workshop = Workshop()
    for number, line in enumerate(text.split("\n"), start=1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            yield from execute(workshop, words)
        except CommandError as error:
            yield f"line {number}: {error}"


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
