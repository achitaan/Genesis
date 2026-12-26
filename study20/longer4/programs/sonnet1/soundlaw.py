#!/usr/bin/env python3
"""Derive words through ordered sound changes.

Reads commands from stdin and writes results to stdout.  The file is split
into sound rules (compiling and applying them), alignment of forms, the
lexicon holding languages and words, and the command layer.
"""

import re
import sys
from collections import Counter

NAME_PATTERN = r"[a-z]{1,10}"
WORD_PATTERN = r"[a-z]{1,20}"
ITEM_PATTERN = r"[A-Za-z][?*]?"
SEGMENT_PATTERN = r"0|[A-Za-z]+"
LEFT_PATTERN = rf"0|#|#?(?:{ITEM_PATTERN})+"
RIGHT_PATTERN = rf"0|#|(?:{ITEM_PATTERN})+#?"


class CommandError(Exception):
    """A command that cannot be carried out; the message is shown to the user."""


# -- rules -----------------------------------------------------------------

class Context:
    """A condition on the text on one side of a position.

    `items` are (letters, quantifier) pairs in reading order, that is, towards
    the position: the farthest from it comes first.  A right-hand condition is
    therefore stored reversed and applied to the reversed word.  Matching
    simulates an NFA whose state is the number of items already satisfied, so
    there is no backtracking.
    """

    def __init__(self, items, at_edge):
        self.items = items
        self.at_edge = at_edge  # the match must reach the word edge

    def _closure(self, states):
        """Add the states reached by skipping optional items."""
        for index, (_, quantifier) in enumerate(self.items):
            if quantifier and index in states:
                states.add(index + 1)
        return states

    def _advance(self, states, char):
        result = set()
        for index in states:
            if index < len(self.items):
                letters, quantifier = self.items[index]
                if char in letters:
                    result.add(index + 1)
                    if quantifier == "*":
                        result.add(index)
        return self._closure(result)

    def positions(self, text):
        """For each p in 0..len(text): does a match end just before p?"""
        states = set()
        holds = []
        for position in range(len(text) + 1):
            if position == 0 or not self.at_edge:
                states |= self._closure({0})  # a match may start here
            holds.append(len(self.items) in states)
            if position < len(text):
                states = self._advance(states, text[position])
        return holds


class Rule:
    def __init__(self, name, owner, source, target, left, right):
        self.name = name
        self.owner = owner
        self.source = source  # list of letter strings, one per position
        self.target = target  # list of (letters, source position or None)
        self.left = left
        self.right = right

    def _replacement(self, matched):
        output = []
        for letters, origin in self.target:
            if origin is None:
                output.append(letters)
            else:
                index = self.source[origin].index(matched[origin])
                output.append(letters[index])
        return "".join(output)

    def _matches_source(self, word, start):
        end = start + len(self.source)
        return end <= len(word) and all(
            char in letters
            for char, letters in zip(word[start:end], self.source))

    def apply(self, word):
        """Apply to all sites at once, judging every site on the old word."""
        before = self.left.positions(word)
        after = self.right.positions(word[::-1])[::-1]
        size = len(self.source)
        output = []
        position = 0
        while position <= len(word):
            if (before[position]
                    and self._matches_source(word, position)
                    and after[position + size]):
                output.append(self._replacement(word[position:position + size]))
                if size:
                    position += size
                    continue
            output.append(word[position:position + 1])
            position += 1
        return "".join(output)


def build_rule(name, owner, classes, source, target, left, right):
    """Check class use and compile the four pattern words of a rule."""
    for text in (source, target, left, right):
        for char in text:
            if char.isupper() and char not in classes:
                raise CommandError(f"unknown class {char}")

    source = "" if source == "0" else source
    target = "" if target == "0" else target
    source_letters = [classes.get(char, char) for char in source]
    source_classes = [i for i, char in enumerate(source) if char.isupper()]

    target_parts = []
    used = 0
    for char in target:
        if not char.isupper():
            target_parts.append((char, None))
            continue
        letters = classes[char]
        if (used >= len(source_classes)
                or len(source_letters[source_classes[used]]) != len(letters)):
            raise CommandError("class mismatch")
        target_parts.append((letters, source_classes[used]))
        used += 1

    def context(text, is_right):
        items = [(classes.get(item[0], item[0]), item[1:])
                 for item in re.findall(ITEM_PATTERN, text)
                 if item != "0"]
        if is_right:
            items.reverse()
        return Context(items, "#" in text)

    return Rule(name, owner, source_letters, target_parts,
                context(left, False), context(right, True))


# -- alignment -------------------------------------------------------------

def align(first, second):
    """Cheapest alignment of two forms as (cost, list of letter pairs)."""
    rows, columns = len(first), len(second)
    cost = [[i + j if not i or not j else 0 for j in range(columns + 1)]
            for i in range(rows + 1)]
    for i in range(1, rows + 1):
        for j in range(1, columns + 1):
            cost[i][j] = min(
                cost[i - 1][j - 1] + (first[i - 1] != second[j - 1]),
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1)

    pairs = []
    i, j = rows, columns
    while i or j:
        if (i and j and cost[i][j]
                == cost[i - 1][j - 1] + (first[i - 1] != second[j - 1])):
            i, j = i - 1, j - 1
            pairs.append((first[i], second[j]))
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
            pairs.append((first[i], "-"))
        else:
            j -= 1
            pairs.append(("-", second[j]))
    return cost[rows][columns], pairs


# -- lexicon ---------------------------------------------------------------

class Language:
    def __init__(self, name, parent):
        self.name = name
        self.parent = parent
        self.rules = {}  # own rules, in order of addition

    def history(self):
        """Inherited rules followed by own rules, oldest first."""
        lineage = []
        language = self
        while language:
            lineage.append(language)
            language = language.parent
        return [rule for language in reversed(lineage)
                for rule in language.rules.values()]


def derive(word, rules):
    """Return (final form, list of (rule, form) for rules that changed it)."""
    steps = []
    for rule in rules:
        changed = rule.apply(word)
        if changed != word:
            word = changed
            steps.append((rule, word))
    return word, steps


class Lexicon:
    def __init__(self):
        self.classes = {}
        self.languages = {}
        self.words = {}  # used as an ordered set

    def forms(self, language):
        """(word, its form in `language`) for every added word."""
        if not self.words:
            raise CommandError("no words")
        rules = language.history()
        return [(word, derive(word, rules)[0]) for word in self.words]


def shown(form):
    return form or "0"


# -- commands --------------------------------------------------------------

def cmd_class(lexicon, symbol, letters):
    if symbol in lexicon.classes:
        raise CommandError("duplicate class")
    lexicon.classes[symbol] = letters


def cmd_language(lexicon, name, parent=None):
    if name in lexicon.languages:
        raise CommandError("duplicate language")
    lexicon.languages[name] = Language(name, parent)


def cmd_word(lexicon, word):
    if word in lexicon.words:
        raise CommandError("duplicate word")
    lexicon.words[word] = None


def cmd_rule(lexicon, language, name, *patterns):
    if name in language.rules:
        raise CommandError("duplicate rule")
    language.rules[name] = build_rule(
        name, language.name, lexicon.classes, *patterns)


def cmd_drop(lexicon, language, name):
    if name not in language.rules:
        raise CommandError("unknown rule")
    del language.rules[name]


def cmd_derive(lexicon, language, word):
    final, steps = derive(word, language.history())
    lines = [word]
    lines += [f"  {rule.owner}.{rule.name} {shown(form)}"
              for rule, form in steps]
    return lines + [f"= {shown(final)}"]


def cmd_table(lexicon, language):
    forms = lexicon.forms(language)
    width = max(len(word) for word, _ in forms)
    lines = [f"{word:<{width}}  {shown(form)}" for word, form in forms]
    groups = {}
    for word, form in forms:
        groups.setdefault(shown(form), []).append(word)
    lines += [f"merged {form}: {' '.join(words)}"
              for form, words in sorted(groups.items()) if len(words) > 1]
    return lines


def cmd_compare(lexicon, first, second):
    counts = Counter()
    distance = 0
    for (_, left), (_, right) in zip(lexicon.forms(first),
                                     lexicon.forms(second)):
        cost, pairs = align(left, right)
        distance += cost
        counts.update(pairs)
    # "-" sorts before the lowercase letters, as required.
    ordered = sorted(counts.items(), key=lambda entry: (-entry[1], entry[0]))
    lines = [f"{x}:{y} {count}" for (x, y), count in ordered]
    return lines + [f"distance {distance}"]


# -- argument handling -----------------------------------------------------

def matching(pattern):
    return re.compile(pattern).fullmatch


NAME = matching(NAME_PATTERN)
WORD = matching(WORD_PATTERN)
SYMBOL = matching(r"[A-Z]")
SEGMENT = matching(SEGMENT_PATTERN)
LEFT = matching(LEFT_PATTERN)
RIGHT = matching(RIGHT_PATTERN)


def LETTERS(word):
    return bool(re.fullmatch(r"[a-z]+", word)) and len(set(word)) == len(word)


def LANGUAGE(word):
    """A name that must refer to an existing language."""
    return NAME(word)


# name: (handler, argument checks, number of trailing optional arguments)
COMMANDS = {
    "class": (cmd_class, (SYMBOL, LETTERS), 0),
    "language": (cmd_language, (NAME, LANGUAGE), 1),
    "word": (cmd_word, (WORD,), 0),
    "rule": (cmd_rule,
             (LANGUAGE, NAME, SEGMENT, SEGMENT, LEFT, RIGHT), 0),
    "drop": (cmd_drop, (LANGUAGE, NAME), 0),
    "derive": (cmd_derive, (LANGUAGE, WORD), 0),
    "table": (cmd_table, (LANGUAGE,), 0),
    "compare": (cmd_compare, (LANGUAGE, LANGUAGE), 0),
}


def execute(lexicon, words):
    """Run one command and return its output lines."""
    if words[0] not in COMMANDS:
        raise CommandError("unknown command")
    handler, checks, optional = COMMANDS[words[0]]
    args = words[1:]
    if not len(checks) - optional <= len(args) <= len(checks):
        raise CommandError("bad arguments")
    if not all(check(arg) for check, arg in zip(checks, args)):
        raise CommandError("bad arguments")
    values = []
    for check, arg in zip(checks, args):
        if check is LANGUAGE:
            if arg not in lexicon.languages:
                raise CommandError("unknown language")
            values.append(lexicon.languages[arg])
        else:
            values.append(arg)
    return handler(lexicon, *values) or []


def main():
    lexicon = Lexicon()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in execute(lexicon, words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
