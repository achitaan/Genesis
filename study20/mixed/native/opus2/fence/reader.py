"""Reads policy files with everything they include (stage 1 of the checks)."""
import os

from items import BadItem, is_name, read_item, split_line
from model import (ADDRESS, POLICY, SERVICE, Definition, ErrorList, Item, Place, Policy, PolicySet,
                   RuleLine)

ACTIONS = ["allow", "deny"]


class LineError(Exception):
    """A line is wrong; the text is the message."""


class Unreadable(Exception):
    """A file cannot be read."""


def read_text(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as file:
            return file.read()
    except (OSError, ValueError):
        raise Unreadable(path)


def require(condition: bool) -> None:
    if not condition:
        raise LineError("syntax error")


def read_items(words: list[str], group: str) -> list[Item]:
    items: list[Item] = []
    for word in words:
        try:
            items.append(read_item(word, group))
        except BadItem:
            raise LineError("bad item " + word)
    return items


def read_definition(words: list[str], place: Place) -> Definition:
    require(len(words) >= 4 and is_name(words[1]) and words[2] == "=")
    return Definition(words[0], words[1], place, read_items(words[3:], words[0]))


def read_rule(words: list[str], place: Place) -> RuleLine:
    """A rule or a use line."""
    if words[0] == "use":
        require(len(words) == 2 and is_name(words[1]))
        return RuleLine(place, words[1])
    require(words[0] in ACTIONS)
    rule = RuleLine(place, "")
    rule.action = words[0]
    end = len(words)
    if words[-1] == "log":
        rule.log = True
        end -= 1
    require(words.count("->") == 1 and words.count(":") == 1)
    arrow = words.index("->")
    colon = words.index(":")
    require(arrow > 1 and colon > arrow + 1 and end > colon + 1)
    rule.sources = read_items(words[1:arrow], ADDRESS)
    rule.targets = read_items(words[arrow + 1:colon], ADDRESS)
    rule.services = read_items(words[colon + 1:end], SERVICE)
    return rule


def read_policy_head(words: list[str], place: Place) -> Policy:
    require(len(words) == 5 and is_name(words[1]) and words[2] == "default")
    require(words[3] in ACTIONS and words[4] == "{")
    return Policy(words[1], place, words[3])


class Reader:
    def __init__(self) -> None:
        self.result = PolicySet()
        self.errors = ErrorList()

    def read(self, path: str) -> None:
        """Read a file, given in its normal form, unless that has happened already."""
        if path in self.result.files:
            return
        text = read_text(path)
        number = len(self.result.files)
        self.result.files.append(path)
        policy = Policy("", Place(number, path, 0), "")
        inside = False
        line = 0
        for source in text.split("\n"):
            line += 1
            words = split_line(source)
            if len(words) == 0:
                continue
            place = Place(number, path, line)
            if inside and len(words) == 1 and words[0] == "}":
                inside = False
                continue
            opens = not inside and words[0] == POLICY
            if opens:
                inside = True
                policy = Policy("", place, "")
            try:
                if opens:
                    policy = read_policy_head(words, place)
                    self.result.policies.append(policy)
                elif inside:
                    policy.lines.append(read_rule(words, place))
                else:
                    self.read_outer(words, place)
            except LineError as error:
                self.errors.add(place, str(error))
        if inside:
            self.errors.add(policy.place, "syntax error")

    def read_outer(self, words: list[str], place: Place) -> None:
        """A line outside of a policy, but not the beginning of one."""
        if words[0] == ADDRESS:
            self.result.addresses.append(read_definition(words, place))
        elif words[0] == SERVICE:
            self.result.services.append(read_definition(words, place))
        else:
            require(words[0] == "include" and len(words) == 2)
            path = os.path.normpath(os.path.join(os.path.dirname(place.path), words[1]))
            try:
                self.read(path)
            except Unreadable:
                raise LineError("cannot read " + path)
