"""Reads policy files into a Source: the lines as they are, plus the errors found.

Names are not looked up here; that is the job of the model.
"""
import posixpath
from dataclasses import dataclass, field

import items

ACTIONS = ("allow", "deny")


@dataclass(frozen=True)
class Item:
    negated: bool
    name: str | None        # the name of a definition, or
    span: tuple | None      # a (first, last) range


@dataclass
class Line:
    """What all kinds of lines have: where they stand."""
    file: int               # number of the file in reading order
    path: str
    number: int

    @property
    def place(self):
        return f"{self.path}:{self.number}"

    @property
    def order(self):
        return (self.file, self.number)


@dataclass
class Definition(Line):
    kind: str               # address or service
    name: str
    items: list


@dataclass
class Match(Line):
    """A rule."""
    action: str
    source: list
    target: list
    services: list
    log: bool


@dataclass
class Use(Line):
    name: str


@dataclass
class Policy(Line):
    name: str
    default: str
    body: list = field(default_factory=list)


@dataclass
class Source:
    files: int = 0
    definitions: list = field(default_factory=list)
    policies: list = field(default_factory=list)
    errors: list = field(default_factory=list)      # (order, text)


class Wrong(Exception):
    """The message for a line that cannot be read."""


def syntax(condition):
    if not condition:
        raise Wrong("syntax error")


def parse_items(kind, words):
    found = []
    for word in words:
        negated = word.startswith("!")
        text = word[negated:]
        if items.is_name(text):
            found.append(Item(negated, text, None))
        else:
            span = items.parse_literal(kind, text)
            if span is None:
                raise Wrong(f"bad item {word}")
            found.append(Item(negated, None, span))
    return found


def parse_match(words, where):
    """A rule: words starts with the action."""
    syntax(words[0] in ACTIONS and words.count("->") == 1 and words.count(":") == 1)
    arrow, colon = words.index("->"), words.index(":")
    log = words[-1] == "log"
    source, target = words[1:arrow], words[arrow + 1:colon]
    services = words[colon + 1:len(words) - log]
    syntax(source and target and services)
    return Match(*where, words[0], parse_items(items.ADDRESS, source),
                 parse_items(items.ADDRESS, target),
                 parse_items(items.SERVICE, services), log)


class Reader:
    def __init__(self):
        self.source = Source()
        self._seen = set()

    def read(self, path):
        """Read a file with its includes. OSError if this first file is not readable."""
        self._read_file(posixpath.normpath(path))
        self.source.errors.sort()
        return self.source

    def _read_file(self, path):
        with open(path) as file:
            lines = file.read().split("\n")
        self._seen.add(path)
        index = self.source.files
        self.source.files += 1
        policy = None                       # the open policy
        for number, text in enumerate(lines, 1):
            words = text.split("#", 1)[0].split()
            if not words:
                continue
            where = (index, path, number)
            try:
                if policy is not None:
                    if words == ["}"]:
                        policy = None
                    else:
                        self._inside(policy, words, where)
                elif words[0] == "policy":
                    policy = Policy(*where, "", "")
                    self._open(policy, words)
                else:
                    self._outside(words, where)
            except Wrong as wrong:
                self._error((index, number), path, str(wrong))
        if policy is not None:
            order = policy.order
            if all(order != known for known, _ in self.source.errors):
                self._error(order, path, "syntax error")

    def _error(self, order, path, message):
        self.source.errors.append((order, f"{path}:{order[1]}: {message}"))

    def _open(self, policy, words):
        syntax(len(words) == 5 and items.is_name(words[1]) and words[2] == "default"
               and words[3] in ACTIONS and words[4] == "{")
        policy.name, policy.default = words[1], words[3]
        self.source.policies.append(policy)

    def _inside(self, policy, words, where):
        if words[0] == "use":
            syntax(len(words) == 2 and items.is_name(words[1]))
            policy.body.append(Use(*where, words[1]))
        else:
            policy.body.append(parse_match(words, where))

    def _outside(self, words, where):
        keyword = words[0]
        if keyword == "include":
            syntax(len(words) == 2)
            self._include(words[1], where[1])
        elif keyword in (items.ADDRESS, items.SERVICE):
            syntax(len(words) > 3 and items.is_name(words[1]) and words[2] == "=")
            self.source.definitions.append(
                Definition(*where, keyword, words[1], parse_items(keyword, words[3:])))
        else:
            raise Wrong("syntax error")

    def _include(self, name, includer):
        path = posixpath.normpath(posixpath.join(posixpath.dirname(includer), name))
        if path in self._seen:
            return
        try:
            self._read_file(path)
        except OSError:
            raise Wrong(f"cannot read {path}") from None
