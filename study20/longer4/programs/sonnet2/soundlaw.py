#!/usr/bin/env python3
"""Derive words through ordered sound changes.

Layout: patterns and matching, rules, the language tree, alignment of two
forms, and the Workbench command layer.
"""

import re
import sys
from collections import Counter


class CommandError(Exception):
    """A command failed; the message is printed and nothing changes."""


# --- Patterns ----------------------------------------------------------------
# A pattern is a list of (symbol, quantifier). A symbol is a lowercase letter
# or an uppercase class name; the quantifier is '', '?' or '*'.

def parse_elements(text):
    return [(m[0], m[1:]) for m in re.findall(r"[A-Za-z][?*]?", text)]


def symbol_matches(symbol, letter, classes):
    if symbol.isupper():
        return letter in classes[symbol]
    return symbol == letter


def pattern_matches(elements, text, classes, to_end):
    """Does the pattern match a prefix of text (all of it if to_end)?

    Tracks the set of reachable positions, so no backtracking is needed.
    """
    positions = {0}
    for symbol, quantifier in elements:
        reached = set(positions) if quantifier else set()
        for start in positions:
            index = start
            while index < len(text) and symbol_matches(
                    symbol, text[index], classes):
                index += 1
                reached.add(index)
                if quantifier != "*":
                    break
        positions = reached
        if not positions:
            return False
    return len(text) in positions if to_end else True


class Context:
    """The LEFT or RIGHT condition of a rule."""

    def __init__(self, text, is_left):
        self.is_left = is_left
        self.at_edge = "#" in text
        self.elements = parse_elements("" if text == "0" else text)
        if is_left:
            self.elements.reverse()      # matched outwards from the target

    def holds(self, word, position, classes):
        """For LEFT, a match ends at position; for RIGHT, one starts there."""
        side = word[:position][::-1] if self.is_left else word[position:]
        return pattern_matches(self.elements, side, classes, self.at_edge)


# --- Rules -------------------------------------------------------------------

class Rule:
    def __init__(self, name, owner, source, target, left, right):
        self.name = name
        self.owner = owner
        self.source = "" if source == "0" else source
        self.target = "" if target == "0" else target
        self.left = Context(left, is_left=True)
        self.right = Context(right, is_left=False)

    def replacement_at(self, word, start, classes):
        """The output if the rule applies at this position, else None."""
        end = start + len(self.source)
        if end > len(word):
            return None
        class_positions = []
        for symbol, letter in zip(self.source, word[start:end]):
            if not symbol_matches(symbol, letter, classes):
                return None
            if symbol.isupper():
                class_positions.append(classes[symbol].index(letter))
        if not (self.left.holds(word, start, classes)
                and self.right.holds(word, end, classes)):
            return None
        positions = iter(class_positions)
        return "".join(classes[s][next(positions)] if s.isupper() else s
                       for s in self.target)

    def apply(self, word, classes):
        """Rewrite the word; all matching looks at the unchanged input."""
        output = []
        index = 0
        while index <= len(word):
            replacement = self.replacement_at(word, index, classes)
            if replacement is not None:
                output.append(replacement)
                if self.source:
                    index += len(self.source)
                    continue
            output.append(word[index:index + 1])
            index += 1
        return "".join(output)


class Language:
    def __init__(self, name, parent=None):
        self.name = name
        self.parent = parent
        self.rules = {}          # own rules, in order of addition

    def history(self):
        chain = []
        language = self
        while language:
            chain.append(language)
            language = language.parent
        return [rule for lang in reversed(chain)
                for rule in lang.rules.values()]

    def derive(self, word, classes):
        """(final form, [(rule, form)] for each rule that changed it)."""
        steps = []
        for rule in self.history():
            changed = rule.apply(word, classes)
            if changed != word:
                word = changed
                steps.append((rule, word))
        return word, steps


# --- Alignment ---------------------------------------------------------------

def align(first, second):
    """(cost, pairs) of the preferred cheapest alignment; '-' marks a gap."""
    rows, columns = len(first) + 1, len(second) + 1
    cost = [[i + j if not i or not j else 0 for j in range(columns)]
            for i in range(rows)]
    for i in range(1, rows):
        for j in range(1, columns):
            cost[i][j] = min(
                cost[i - 1][j - 1] + (first[i - 1] != second[j - 1]),
                cost[i - 1][j] + 1,
                cost[i][j - 1] + 1)
    pairs = []
    i, j = len(first), len(second)
    while i or j:
        if i and j and cost[i][j] == (cost[i - 1][j - 1]
                                      + (first[i - 1] != second[j - 1])):
            i, j = i - 1, j - 1
            pairs.append((first[i], second[j]))
        elif i and cost[i][j] == cost[i - 1][j] + 1:
            i -= 1
            pairs.append((first[i], "-"))
        else:
            j -= 1
            pairs.append(("-", second[j]))
    return cost[-1][-1], pairs


# --- Argument types ----------------------------------------------------------

def pattern_arg(pattern):
    def parse(word):
        if not re.fullmatch(pattern, word):
            raise CommandError("bad arguments")
        return word
    return parse


def letters_arg(word):
    pattern_arg(r"[a-z]+")(word)
    if len(set(word)) != len(word):
        raise CommandError("bad arguments")
    return word


NAME = pattern_arg(r"[a-z]{1,10}")
WORD = pattern_arg(r"[a-z]{1,20}")
CLASS_NAME = pattern_arg(r"[A-Z]")
SEGMENT = pattern_arg(r"0|[A-Za-z]+")
LEFT = pattern_arg(r"0|#|#?(?:[A-Za-z][?*]?)+")
RIGHT = pattern_arg(r"0|#|(?:[A-Za-z][?*]?)+#?")


def printable(form):
    return form or "0"


# --- Commands ----------------------------------------------------------------

class Workbench:
    def __init__(self):
        self.classes = {}
        self.languages = {}
        self.words = {}          # insertion-ordered set

    def language(self, name):
        if name not in self.languages:
            raise CommandError("unknown language")
        return self.languages[name]

    def require_words(self):
        if not self.words:
            raise CommandError("no words")

    def cmd_class(self, name, letters):
        if name in self.classes:
            raise CommandError("duplicate class")
        self.classes[name] = letters
        return []

    def cmd_language(self, name, parent_name=None):
        parent = None if parent_name is None else self.language(parent_name)
        if name in self.languages:
            raise CommandError("duplicate language")
        self.languages[name] = Language(name, parent)
        return []

    def cmd_word(self, word):
        if word in self.words:
            raise CommandError("duplicate word")
        self.words[word] = None
        return []

    def cmd_rule(self, language_name, name, source, target, left, right):
        language = self.language(language_name)
        if name in language.rules:
            raise CommandError("duplicate rule")
        for symbol in source + target + left + right:
            if symbol.isupper() and symbol not in self.classes:
                raise CommandError(f"unknown class {symbol}")
        source_sizes = [len(self.classes[s]) for s in source if s.isupper()]
        target_sizes = [len(self.classes[s]) for s in target if s.isupper()]
        if target_sizes != source_sizes[:len(target_sizes)]:
            raise CommandError("class mismatch")
        language.rules[name] = Rule(
            name, language.name, source, target, left, right)
        return []

    def cmd_drop(self, language_name, name):
        language = self.language(language_name)
        if name not in language.rules:
            raise CommandError("unknown rule")
        del language.rules[name]
        return []

    def cmd_derive(self, language_name, word):
        final, steps = self.language(language_name).derive(word, self.classes)
        return [word,
                *(f"  {rule.owner}.{rule.name} {printable(form)}"
                  for rule, form in steps),
                f"= {printable(final)}"]

    def forms(self, language):
        return [(w, language.derive(w, self.classes)[0]) for w in self.words]

    def cmd_table(self, language_name):
        language = self.language(language_name)
        self.require_words()
        width = max(map(len, self.words))
        lines = []
        sources = {}
        for word, form in self.forms(language):
            lines.append(f"{word:<{width}}  {printable(form)}")
            sources.setdefault(form, []).append(word)
        for form, words in sorted(sources.items()):
            if len(words) > 1:
                lines.append(f"merged {printable(form)}: {' '.join(words)}")
        return lines

    def cmd_compare(self, first_name, second_name):
        first = self.language(first_name)
        second = self.language(second_name)
        self.require_words()
        counts = Counter()
        distance = 0
        for (_, x), (_, y) in zip(self.forms(first), self.forms(second)):
            cost, pairs = align(x, y)
            distance += cost
            counts.update(pairs)
        ranked = sorted(counts.items(), key=lambda item: (-item[1], item[0]))
        return [f"{x}:{y} {n}" for (x, y), n in ranked] + [
            f"distance {distance}"]

    # command: (handler, argument types, number of optional trailing ones)
    COMMANDS = {
        "class": (cmd_class, (CLASS_NAME, letters_arg), 0),
        "language": (cmd_language, (NAME, NAME), 1),
        "word": (cmd_word, (WORD,), 0),
        "rule": (cmd_rule, (NAME, NAME, SEGMENT, SEGMENT, LEFT, RIGHT), 0),
        "drop": (cmd_drop, (NAME, NAME), 0),
        "derive": (cmd_derive, (NAME, WORD), 0),
        "table": (cmd_table, (NAME,), 0),
        "compare": (cmd_compare, (NAME, NAME), 0),
    }

    def execute(self, words):
        if not words or words[0] not in self.COMMANDS:
            raise CommandError("unknown command")
        handler, types, optional = self.COMMANDS[words[0]]
        if not len(types) - optional <= len(words) - 1 <= len(types):
            raise CommandError("bad arguments")
        args = [parse(word) for parse, word in zip(types, words[1:])]
        return handler(self, *args)


def main():
    workbench = Workbench()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or line.startswith("#"):
            continue
        try:
            for text in workbench.execute(words):
                print(text)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
