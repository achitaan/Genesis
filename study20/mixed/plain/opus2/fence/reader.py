"""Reads policy files with everything they include (stage 1 of the errors)."""

import os
import re
from dataclasses import dataclass, field

from items import ADDRESS, POLICY, SERVICE, is_name, parse_literal

ACTIONS = ("allow", "deny")


@dataclass
class Line:
    """The place of a statement."""
    file_index: int  # in the order in which the program began to read the files
    path: str
    number: int

    @property
    def place(self):
        return "%s:%d" % (self.path, self.number)

    @property
    def order(self):
        return self.file_index, self.number


@dataclass
class Item:
    group: str
    excluded: bool   # written with !
    name: str | None
    range: tuple | None  # if it is not a name


@dataclass
class Definition:
    line: Line
    group: str
    name: str
    items: list


@dataclass
class Rule:
    line: Line
    action: str
    sources: list
    targets: list
    services: list
    log: bool


@dataclass
class Use:
    line: Line
    name: str


@dataclass
class Policy:
    line: Line
    name: str
    default: str
    body: list = field(default_factory=list)  # Rules and Uses
    group: str = POLICY


class SyntaxProblem(Exception):
    """The line has an error; the text is the message."""


class Reader:
    """Collects the statements of all files, in reading order, and the errors."""

    def __init__(self):
        self.files = []        # paths
        self.definitions = []  # Definitions and Policies
        self.errors = []       # pairs (Line, message)

    def read(self, path):
        """Read a file, given by its path in the form of clean_path; OSError if impossible."""
        with open(path, encoding="utf-8", errors="surrogateescape", newline="") as file:
            lines = file.read().replace("\r\n", "\n").split("\n")
        file_index = len(self.files)
        self.files.append(path)
        policy = None      # the open one
        opened_at = None   # its Line
        opened_well = False
        for number, text in enumerate(lines, 1):
            parts = split_line(text)
            if not parts:
                continue
            line = Line(file_index, path, number)
            try:
                if opened_at:
                    if parts == ["}"]:
                        opened_at = None
                    else:
                        policy.body.append(parse_policy_line(line, parts))
                elif parts[0] == "policy":
                    # Also a wrong line opens a policy; it is then left out of the definitions.
                    opened_at, opened_well = line, False
                    policy = Policy(line, "", "")
                    policy.name, policy.default = parse_policy_start(parts)
                    opened_well = True
                    self.definitions.append(policy)
                elif parts[0] == "include":
                    self.include(path, parts)
                else:
                    self.definitions.append(parse_definition(line, parts))
            except SyntaxProblem as problem:
                self.errors.append((line, str(problem)))
        if opened_at and opened_well:
            self.errors.append((opened_at, "syntax error"))

    def include(self, path, parts):
        require(len(parts) == 2)
        included = clean_path(os.path.join(os.path.dirname(path), parts[1]))
        if included not in self.files:
            try:
                self.read(included)
            except (OSError, ValueError):
                raise SyntaxProblem("cannot read " + included) from None


def clean_path(path):
    """The path from the current folder without . and .. parts."""
    return os.path.relpath(path)


def split_line(text):
    """The parts of a line without its comment."""
    return re.findall("[^ \t]+", text.split("#", 1)[0])


def require(condition):
    if not condition:
        raise SyntaxProblem("syntax error")


def parse_policy_start(parts):
    """Return name and default of: policy NAME default ACTION {"""
    require(len(parts) == 5 and is_name(parts[1]) and parts[2] == "default"
            and parts[3] in ACTIONS and parts[4] == "{")
    return parts[1], parts[3]


def parse_definition(line, parts):
    require(len(parts) >= 4 and parts[0] in (ADDRESS, SERVICE) and is_name(parts[1])
            and parts[2] == "=")
    return Definition(line, parts[0], parts[1], parse_items(parts[0], parts[3:]))


def parse_policy_line(line, parts):
    if parts[0] == "use":
        require(len(parts) == 2 and is_name(parts[1]))
        return Use(line, parts[1])
    require(parts[0] in ACTIONS and parts.count("->") == 1 and parts.count(":") == 1)
    log = parts[-1] == "log"
    arrow, colon, end = parts.index("->"), parts.index(":"), len(parts) - log
    require(1 < arrow and arrow + 1 < colon and colon + 1 < end)
    return Rule(line, parts[0], parse_items(ADDRESS, parts[1:arrow]),
                parse_items(ADDRESS, parts[arrow + 1:colon]),
                parse_items(SERVICE, parts[colon + 1:end]), log)


def parse_items(group, parts):
    items = []
    for part in parts:
        text = part.removeprefix("!")
        literal = parse_literal(group, text)
        if literal is None and not is_name(text):
            raise SyntaxProblem("bad item " + part)
        items.append(Item(group, text != part, text if literal is None else None, literal))
    return items
