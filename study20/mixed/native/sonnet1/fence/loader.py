"""Stage 1: reads the files and checks the form of every line."""

import os

from items import Item, is_name, parse_item
from model import Definition, Place, Rule, Sources


class Unreadable(Exception):
    pass


def clean_path(path: str) -> str:
    """The path from the current folder without "." and ".." parts."""
    if path.startswith("/"):
        return os.path.relpath(path)
    return os.path.normpath(path)


def read_lines(path: str) -> list[str]:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.read().split("\n")
    except OSError:
        raise Unreadable()


def split_line(line: str) -> list[str]:
    """The parts of a line without its comment."""
    text = line.split("#")[0].replace("\t", " ")
    return [word for word in text.split(" ") if word != ""]


class Loader:
    def __init__(self):
        self.sources = Sources()
        self.seen: set[str] = set()

    def read_file(self, path: str, lines: list[str]) -> None:
        self.seen.add(path)
        file = self.sources.files
        self.sources.files += 1
        policy = Definition("policy", "", Place(file, path, 0))
        inside = False
        for index in range(len(lines)):
            words = split_line(lines[index])
            if len(words) == 0:
                continue
            place = Place(file, path, index + 1)
            if not inside:
                if words[0] == "policy":
                    policy = self.open_policy(words, place)
                    inside = True
                else:
                    self.outer_line(words, place)
            elif len(words) == 1 and words[0] == "}":
                inside = False
            else:
                self.inner_line(words, place, policy)
        if inside:
            self.sources.error(policy.place, "syntax error")

    def open_policy(self, words: list[str], place: Place) -> Definition:
        name = ""
        if len(words) >= 2 and is_name(words[1]):
            name = words[1]
        policy = Definition("policy", name, place)
        if (len(words) == 5 and name != "" and words[2] == "default"
                and (words[3] == "allow" or words[3] == "deny") and words[4] == "{"):
            policy.default = words[3]
            self.sources.definitions.append(policy)
        else:
            self.sources.error(place, "syntax error")
        return policy

    def outer_line(self, words: list[str], place: Place) -> None:
        keyword = words[0]
        if keyword == "include" and len(words) == 2:
            self.include(words[1], place)
        elif ((keyword == "address" or keyword == "service") and len(words) >= 4
              and is_name(words[1]) and words[2] == "="):
            definition = Definition(keyword, words[1], place)
            definition.items = self.item_list(words[3:], keyword, place)
            self.sources.definitions.append(definition)
        else:
            self.sources.error(place, "syntax error")

    def include(self, written: str, place: Place) -> None:
        path = clean_path(os.path.join(os.path.dirname(place.path), written))
        if path in self.seen:
            return
        try:
            lines = read_lines(path)
        except Unreadable:
            self.sources.error(place, "cannot read " + path)
            return
        self.read_file(path, lines)

    def item_list(self, words: list[str], group: str, place: Place) -> list[Item]:
        found: list[Item] = []
        for word in words:
            item = parse_item(word, group)
            if len(item) == 0:
                self.sources.error(place, "bad item " + word)
            else:
                found.append(item[0])
        return found

    def inner_line(self, words: list[str], place: Place, policy: Definition) -> None:
        rule = Rule(place)
        if words[0] == "use" and len(words) == 2 and is_name(words[1]):
            rule.used = words[1]
        elif words[0] == "allow" or words[0] == "deny":
            rule.action = words[0]
            rest = words[1:]
            if len(rest) > 0 and rest[-1] == "log":
                rule.log = True
                rest = rest[:-1]
            if rest.count("->") != 1 or rest.count(":") != 1:
                self.sources.error(place, "syntax error")
                return
            arrow = rest.index("->")
            colon = rest.index(":")
            if not (0 < arrow and arrow + 1 < colon and colon + 1 < len(rest)):
                self.sources.error(place, "syntax error")
                return
            rule.sources = self.item_list(rest[:arrow], "address", place)
            rule.targets = self.item_list(rest[arrow + 1:colon], "address", place)
            rule.services = self.item_list(rest[colon + 1:], "service", place)
        else:
            self.sources.error(place, "syntax error")
            return
        policy.lines.append(rule)
        self.sources.policy_lines.append((policy, rule))


def load(path: str) -> Sources:
    """Reads FILE and what it includes; raises Unreadable for FILE itself."""
    loader = Loader()
    path = clean_path(path)
    loader.read_file(path, read_lines(path))
    return loader.sources
