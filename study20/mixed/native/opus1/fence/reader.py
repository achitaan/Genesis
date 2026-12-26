"""Stage 1 of the checks: reads the policy files and looks at the form of each line."""
from errors import UsageError
from items import ADDRESS, POLICY, SERVICE, is_good_item, is_name, make_items
from statements import (Contents, Definition, Place, Policy, PolicyLine, Problem,
                        stop_if_any)
from textfiles import path_beside, read_file, words_of

ACTIONS = ["allow", "deny"]
SYNTAX_ERROR = "syntax error"


def first_bad_item(words: list[str], group: str) -> str:
    """The message about the first wrong item, or an empty text."""
    for word in words:
        if not is_good_item(word, group):
            return "bad item " + word
    return ""


class Reader:
    def __init__(self) -> None:
        self.contents = Contents()
        self.problems: list[Problem] = []

    def report(self, place: Place, message: str) -> None:
        self.problems.append(Problem(place, message))

    def read_policy_file(self, path: str, text: str) -> None:
        file_index = len(self.contents.paths)
        self.contents.paths.append(path)
        inside = False
        good_start = False
        policy = Policy("", "", Place(path, file_index, 0))
        for index, line in enumerate(text.split("\n")):
            words = words_of(line)
            if len(words) == 0:
                continue
            place = Place(path, file_index, index + 1)
            if inside:
                if len(words) == 1 and words[0] == "}":
                    inside = False
                else:
                    self.policy_line(policy, words, place)
            elif words[0] == POLICY:
                inside = True
                good_start = (len(words) == 5 and is_name(words[1]) and words[2] == "default"
                              and words[3] in ACTIONS and words[4] == "{")
                if good_start:
                    policy = Policy(words[1], words[3], place)
                    self.contents.policies.append(policy)
                else:
                    policy = Policy("", "", place)
                    self.report(place, SYNTAX_ERROR)
            else:
                self.outer_line(words, place)
        if inside and good_start:
            self.report(policy.place, SYNTAX_ERROR)

    def outer_line(self, words: list[str], place: Place) -> None:
        """A line outside of a policy that does not start one."""
        if words[0] == "include" and len(words) == 2:
            self.include(path_beside(place.path, words[1]), place)
            return
        group = words[0]
        if (group != ADDRESS and group != SERVICE) or len(words) < 4:
            self.report(place, SYNTAX_ERROR)
            return
        if not is_name(words[1]) or words[2] != "=":
            self.report(place, SYNTAX_ERROR)
            return
        message = first_bad_item(words[3:], group)
        if message != "":
            self.report(place, message)
            return
        definition = Definition(group, words[1], make_items(words[3:], group), place)
        if group == ADDRESS:
            self.contents.addresses.append(definition)
        else:
            self.contents.services.append(definition)

    def include(self, path: str, place: Place) -> None:
        if path in self.contents.paths:
            return
        text = ""
        try:
            text = read_file(path)
        except UsageError:
            self.report(place, "cannot read " + path)
            return
        self.read_policy_file(path, text)

    def policy_line(self, policy: Policy, words: list[str], place: Place) -> None:
        line = PolicyLine(place)
        if words[0] == "use" and len(words) == 2 and is_name(words[1]):
            line.used_policy = words[1]
            policy.lines.append(line)
        elif words[0] in ACTIONS:
            message = self.read_rule(line, words)
            if message != "":
                self.report(place, message)
            else:
                policy.lines.append(line)
        else:
            self.report(place, SYNTAX_ERROR)

    def read_rule(self, line: PolicyLine, words: list[str]) -> str:
        """Fills in the rule; returns what is wrong with it, or an empty text."""
        line.action = words[0]
        parts = words[1:]
        if parts.count("->") != 1 or parts.count(":") != 1:
            return SYNTAX_ERROR
        arrow = parts.index("->")
        colon = parts.index(":")
        if colon < arrow:
            return SYNTAX_ERROR
        sources = parts[:arrow]
        targets = parts[arrow + 1:colon]
        services = parts[colon + 1:]
        if len(services) > 0 and services[len(services) - 1] == "log":
            line.log = True
            services.pop()
        if len(sources) == 0 or len(targets) == 0 or len(services) == 0:
            return SYNTAX_ERROR
        message = first_bad_item(sources + targets, ADDRESS)
        if message == "":
            message = first_bad_item(services, SERVICE)
        if message == "":
            line.sources = make_items(sources, ADDRESS)
            line.targets = make_items(targets, ADDRESS)
            line.services = make_items(services, SERVICE)
        return message


def read_policies(path: str) -> Contents:
    reader = Reader()
    reader.read_policy_file(path, read_file(path))
    stop_if_any(reader.problems)
    return reader.contents
