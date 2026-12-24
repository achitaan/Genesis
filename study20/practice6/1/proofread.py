"""Proofread a text against a word list with affix rules.

Input has three sections, each introduced by a line in square brackets:

    [affixes]   PREFIX FLAG strip add      or  SUFFIX FLAG strip add condition
    [words]     one entry a line: word or word/FLAGS
    [text]      the text to check

In rules, "-" stands for the empty string; a condition is a regular expression
that must match the end of the stem, and may be left out.
"""
from __future__ import annotations

import re
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Iterator
from functools import lru_cache
from typing import NamedTuple

WORD = re.compile(r"[^\W\d_]+(?:['’][^\W\d_]+)*")
SENTENCE_START = re.compile(r"(?:\A|[.!?][\"')]*\s+|\n\s*\n\s*)[\"'(]*([^\W\d_]+)")
ROWS = ("qwertyuiop", "asdfghjkl", "zxcvbnm")
MAX_COST = 2.0
SUGGESTIONS = 4


class Rule(NamedTuple):
    prefix: bool
    strip: str
    add: str
    condition: re.Pattern[str]


class Issue(NamedTuple):
    line: int
    column: int
    message: str


class Settings(NamedTuple):
    rules: dict[str, list[Rule]]
    entries: dict[str, str]
    text: str
    complaints: list[str]


# Reading the input

def split_sections(source: str) -> dict[str, list[tuple[int, str]]]:
    sections: dict[str, list[tuple[int, str]]] = defaultdict(list)
    current = "preamble"
    for number, line in enumerate(source.splitlines(), 1):
        header = re.fullmatch(r"\[(affixes|words|text)\]\s*", line)
        if header and current != "text":
            current = header[1]
        else:
            sections[current].append((number, line))
    return sections


def parse_rule(line: str) -> tuple[str, Rule]:
    fields = line.split()
    if len(fields) not in (4, 5) or fields[0] not in ("PREFIX", "SUFFIX"):
        raise ValueError(f"cannot read affix rule {line.strip()!r}")
    kind, flag, strip, add, *condition = fields
    if len(flag) != 1:
        raise ValueError(f"flag {flag!r} must be a single character")
    strip, add = strip.replace("-", ""), add.replace("-", "")
    try:
        pattern = re.compile("(?:" + (condition[0] if condition else "") + ")$")
    except re.error as error:
        raise ValueError(f"bad condition {condition[0]!r}: {error}") from None
    return flag, Rule(kind == "PREFIX", strip, add, pattern)


def load(source: str) -> Settings:
    sections = split_sections(source)
    rules: dict[str, list[Rule]] = defaultdict(list)
    entries: dict[str, str] = {}
    complaints: list[str] = []

    for number, line in sections["affixes"]:
        if not line.strip() or line.startswith("#"):
            continue
        try:
            flag, rule = parse_rule(line)
        except ValueError as error:
            complaints.append(f"line {number}: {error}")
        else:
            rules[flag].append(rule)

    for number, line in sections["words"]:
        for entry in line.split():
            word, _, flags = entry.partition("/")
            if not WORD.fullmatch(word):
                complaints.append(f"line {number}: {entry!r} is not a word")
                continue
            for flag in flags:
                if flag not in rules:
                    complaints.append(f"line {number}: {entry!r} uses unknown flag {flag!r}")
            entries[word] = entries.get(word, "") + "".join(f for f in flags if f in rules)
    text = "\n".join(line for _, line in sections["text"])
    return Settings(rules, entries, text, complaints)


# The vocabulary

def inflect(word: str, rule: Rule) -> str | None:
    if rule.prefix:
        return rule.add + word.removeprefix(rule.strip) if word.startswith(rule.strip) else None
    if not word.endswith(rule.strip) or not rule.condition.search(word):
        return None
    return word[:len(word) - len(rule.strip)] + rule.add


def expand(word: str, flags: str, rules: dict[str, list[Rule]]) -> Iterator[str]:
    """Yield the word, its suffixed forms, and all of those with prefixes."""
    chosen = [rule for flag in flags for rule in rules[flag]]
    forms = [word]
    forms += filter(None, (inflect(word, rule) for rule in chosen if not rule.prefix))
    yield from forms
    for rule in chosen:
        if rule.prefix:
            yield from filter(None, (inflect(form, rule) for form in forms))


class Trie:
    __slots__ = ("children", "word")

    def __init__(self) -> None:
        self.children: dict[str, Trie] = {}
        self.word: str | None = None

    def insert(self, word: str) -> None:
        node = self
        for letter in word.lower():
            node = node.children.setdefault(letter, Trie())
        if node.word is None or word.islower():
            node.word = word


# Finding suggestions

@lru_cache(maxsize=None)
def replace_cost(a: str, b: str) -> float:
    """Neighbouring keys and vowels for vowels are the likelier slips."""
    if a == b:
        return 0.0
    if a in "aeiou" and b in "aeiou":
        return 0.7
    for row in ROWS:
        if a in row and b in row and abs(row.index(a) - row.index(b)) == 1:
            return 0.8
    return 1.0


def search(root: Trie, target: str, limit: float) -> dict[str, float]:
    """Walk the trie with one row of the edit distance table per letter."""
    found: dict[str, float] = {}
    first = [float(i) for i in range(len(target) + 1)]

    def visit(node: Trie, letter: str, parent: str, row: list[float], above: list[float]) -> None:
        current = [row[0] + 1]
        for i, wanted in enumerate(target, 1):
            doubled = wanted == letter == parent or (i > 1 and wanted == target[i - 2] == letter)
            step = 0.6 if doubled else 1.0
            best = min(row[i] + step, current[i - 1] + step,
                       row[i - 1] + replace_cost(wanted, letter))
            if i > 1 and above and wanted == parent and target[i - 2] == letter:
                best = min(best, above[i - 2] + 0.8)
            current.append(best)
        if node.word is not None and current[-1] <= limit:
            found[node.word] = current[-1]
        if min(current) <= limit:
            for following, child in node.children.items():
                visit(child, following, letter, current, row)

    for letter, child in root.children.items():
        visit(child, letter, "", first, [])
    return found


def suggest(word: str, trie: Trie, frequency: Counter[str]) -> list[str]:
    lowered = word.lower()
    limit = min(MAX_COST, len(word) / 2.5)
    scored = search(trie, lowered, limit)
    ranked = sorted(scored, key=lambda w: (round(scored[w], 3), w[0].lower() != lowered[0],
                                           -frequency[w.lower()], w))
    return [match_case(word, choice) for choice in ranked[:SUGGESTIONS]]


def match_case(model: str, word: str) -> str:
    if len(model) > 1 and model.isupper():
        return word.upper()
    return word[0].upper() + word[1:] if model[0].isupper() else word


# Checks: each takes the text and yields (offset, message) pairs

def is_known(word: str, vocabulary: set[str]) -> bool:
    word = word.replace("’", "'")
    if word in vocabulary or word.lower() in vocabulary:
        return True
    if word.isupper() and word.capitalize() in vocabulary:
        return True
    base, mark, ending = word.rpartition("'")
    return mark == "'" and ending in ("s", "") and is_known(base, vocabulary)


def check_spelling(text: str, vocabulary: set[str], trie: Trie) -> Iterator[tuple[int, str]]:
    matches = list(WORD.finditer(text))
    frequency = Counter(match[0].lower() for match in matches)
    for match in matches:
        word = match[0]
        if is_known(word, vocabulary):
            continue
        options = suggest(word, trie, frequency)
        joined = split_in_two(word, vocabulary)
        if joined:
            options.append(joined)
        hint = "; try " + ", ".join(options) if options else ""
        yield match.start(), f"unknown word '{word}'{hint}"


def split_in_two(word: str, vocabulary: set[str]) -> str | None:
    for cut in range(1, len(word)):
        if word[:cut].lower() in vocabulary and word[cut:].lower() in vocabulary:
            return f"'{word[:cut]} {word[cut:]}'"
    return None


def check_repeats(text: str) -> Iterator[tuple[int, str]]:
    for match in re.finditer(r"\b([^\W\d_]+)(\s+)(\1)\b", text, re.IGNORECASE):
        if match[1].lower() not in ("had", "that"):
            yield match.start(3), f"repeated word '{match[3]}'"


def check_articles(text: str) -> Iterator[tuple[int, str]]:
    for match in re.finditer(r"\b(an?)\s+([^\W\d_]+)", text, re.IGNORECASE):
        article, noun = match[1], match[2]
        vowel_sound = noun[0].lower() in "aeiou"
        if re.match(r"hour|honest|honou?r|heir", noun, re.IGNORECASE):
            vowel_sound = True
        elif re.match(r"uni(?!n)|use|usu|eu|one\b|once\b", noun, re.IGNORECASE):
            vowel_sound = False
        if vowel_sound != (len(article) == 2):
            better = match_case(article, "an" if vowel_sound else "a")
            yield match.start(), f"'{article} {noun}' should be '{better} {noun}'"


def check_capitals(text: str) -> Iterator[tuple[int, str]]:
    for match in SENTENCE_START.finditer(text):
        if match[1][0].islower():
            yield match.start(1), f"sentence starts with small letter: '{match[1]}'"


def check_spacing(text: str) -> Iterator[tuple[int, str]]:
    for match in re.finditer(r"[ \t]+([,;:.!?])(?!\d)", text):
        yield match.start(), f"space before '{match[1]}'"
    for match in re.finditer(r"[,;](?=[^\W\d_])", text):
        yield match.start(), f"no space after '{match[0]}'"


def locate(text: str, findings: Iterable[tuple[int, str]]) -> list[Issue]:
    issues = []
    for offset, message in findings:
        line_start = text.rfind("\n", 0, offset) + 1
        issues.append(Issue(text.count("\n", 0, offset) + 1, offset - line_start + 1, message))
    return sorted(issues)


def main() -> None:
    settings = load(sys.stdin.read())
    for complaint in settings.complaints:
        print("setup:", complaint)
    if not settings.entries:
        print("setup: the word list is empty")
        return

    trie = Trie()
    vocabulary: set[str] = set()
    for word, flags in settings.entries.items():
        for form in expand(word, flags, settings.rules):
            vocabulary.add(form)
            trie.insert(form)

    text = settings.text
    findings = [
        *check_spelling(text, vocabulary, trie), *check_repeats(text), *check_articles(text),
        *check_capitals(text), *check_spacing(text),
    ]
    issues = locate(text, findings)
    lines = text.splitlines()
    previous = 0
    for issue in issues:
        if issue.line != previous:
            print(f"{issue.line:>3} | {lines[issue.line - 1]}")
            previous = issue.line
        print(f"    {' ' * issue.column} ^ {issue.message}")
    total = len(WORD.findall(text))
    print(f"{total} words, {len(vocabulary)} forms known, {len(issues)} issues")


if __name__ == "__main__":
    main()
