"""Reads policy files with all that they include.

This is the first stage of the search for errors: the form of the lines."""
import os

from errors import ErrorList
from items import is_name, parse_addresses, parse_item, parse_services
from model import Definition, Place, Policy, Rule, Source, Use

ACTIONS = ("allow", "deny")
RANGE_PARSERS = {"address": parse_addresses, "service": parse_services}


class LineError(Exception):
    """A line is wrong; the text is the message."""


def require_form(condition):
    if not condition:
        raise LineError("syntax error")


def read_text(path):
    with open(path, encoding="utf-8", errors="surrogateescape") as file:
        return file.read()


def split_lines(text):
    """Yield number and parts of all lines with contents."""
    for number, line in enumerate(text.split("\n"), 1):
        parts = line.partition("#")[0].replace("\t", " ").split(" ")
        parts = [part for part in parts if part]
        if parts:
            yield number, parts


def read_policies(path):
    """Read a file and all that it includes. Raise OSError if the file itself
    cannot be read, and ContentError if lines are wrong."""
    reader = Reader()
    reader.read_file(os.path.relpath(path) if path else path)
    reader.errors.finish()
    return reader.source


class Reader:
    def __init__(self):
        self.source = Source()
        self.errors = ErrorList()

    def read_file(self, path):
        text = read_text(path)
        file_number = len(self.source.files)
        self.source.files.append(path)
        policy = None                 # the open one
        for number, parts in split_lines(text):
            place = Place(file_number, number, path)
            try:
                if policy is None:
                    if parts[0] == "policy":
                        policy = Policy("", "", place)
                        self.start_policy(policy, parts)
                    else:
                        self.read_outside(parts, place)
                elif parts == ["}"]:
                    policy = None
                else:
                    policy.entries.append(read_entry(parts, place))
            except LineError as error:
                self.errors.add(place, str(error))
        if policy is not None:
            self.errors.add(policy.place, "syntax error")

    def start_policy(self, policy, parts):
        require_form(len(parts) == 5 and is_name(parts[1])
                     and parts[2] == "default" and parts[3] in ACTIONS
                     and parts[4] == "{")
        policy.name, policy.default = parts[1], parts[3]
        self.source.named.append(policy)

    def read_outside(self, parts, place):
        """A line outside of a policy that does not start one."""
        if parts[0] == "include":
            require_form(len(parts) == 2)
            self.include(parts[1], place)
            return
        require_form(parts[0] in RANGE_PARSERS and len(parts) >= 4
                     and is_name(parts[1]) and parts[2] == "=")
        group, name = parts[:2]
        items = read_items(parts[3:], group)
        self.source.named.append(Definition(group, name, items, place))

    def include(self, path, place):
        folder = os.path.dirname(place.path)
        path = os.path.relpath(os.path.join(folder, path))
        if path not in self.source.files:
            try:
                self.read_file(path)
            except (OSError, ValueError):
                raise LineError(f"cannot read {path}") from None


def read_items(parts, group):
    items = []
    for part in parts:
        try:
            items.append(parse_item(part, RANGE_PARSERS[group]))
        except ValueError:
            raise LineError(f"bad item {part}") from None
    return items


def read_entry(parts, place):
    """A line inside of a policy: a rule or a use line."""
    if parts[0] == "use":
        require_form(len(parts) == 2 and is_name(parts[1]))
        return Use(parts[1], place)
    action, *parts = parts
    require_form(action in ACTIONS)
    require_form(parts.count("->") == 1 and parts.count(":") == 1)
    log = parts[-1] == "log"
    if log:
        parts.pop()
    arrow, colon = parts.index("->"), parts.index(":")
    sources, targets = parts[:arrow], parts[arrow + 1:colon]
    services = parts[colon + 1:]
    require_form(sources and targets and services)
    return Rule(action, read_items(sources, "address"),
                read_items(targets, "address"),
                read_items(services, "service"), log, place)
