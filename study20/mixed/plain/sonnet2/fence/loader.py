"""Stage 1: read the policy file with its includes and check each line."""
import os

import files
import items
from errors import Rejected, Unusable
from model import ACTIONS, Definition, Policy, Rule, Use


def clean_path(path):
    """A path from the current folder without . and .. parts."""
    path = os.path.normpath(path)
    if path == ".." or path.startswith("../"):
        path = os.path.relpath(path)
    return path


class Source:
    """Everything read, in reading order."""

    def __init__(self):
        self.file_count = 0
        self.definitions = []   # Definitions and Policies
        self.rules = []         # Rules
        self.uses = []
        self.seen = set()
        self.syntax_errors = {}  # order -> message
        self.item_errors = []    # (order, place, message)

    def read(self, path, lines):
        index = self.file_count
        self.file_count += 1
        self.seen.add(path)
        policy = None
        for number, parts in lines:
            where = (index, path, number)
            if policy is None:
                policy = self.outside(where, parts)
            elif parts == ["}"]:
                policy = None
            else:
                self.inside(policy, where, parts)
        if policy is not None:
            self.syntax_error((index, policy.path, policy.number))

    def syntax_error(self, where):
        index, path, number = where
        self.syntax_errors[index, number] = "%s:%d: syntax error" % (path,
                                                                     number)

    def item_error(self, where, message):
        index, path, number = where
        self.item_errors.append(((index, number),
                                 "%s:%d: %s" % (path, number, message)))

    def check_items(self, statement):
        for group, words in statement.item_lists():
            for word in words:
                text = word[1:] if word.startswith("!") else word
                if items.PARSERS[group](text) is None:
                    self.item_error(
                        (statement.file, statement.path, statement.number),
                        "bad item " + word)
                    return

    def outside(self, where, parts):
        """A line outside of a policy; returns the policy it opens."""
        keyword = parts[0]
        if keyword == "policy":
            good = (len(parts) == 5 and items.is_name(parts[1])
                    and parts[2] == "default" and parts[3] in ACTIONS
                    and parts[4] == "{")
            policy = Policy(*where, parts[1] if good else "",
                            parts[3] if good else "deny")
            if good:
                self.definitions.append(policy)
            else:
                self.syntax_error(where)
            return policy
        if keyword == "include" and len(parts) == 2:
            self.include(where, parts[1])
        elif (keyword in ("address", "service") and len(parts) >= 4
                and items.is_name(parts[1]) and parts[2] == "="):
            definition = Definition(*where, keyword, parts[1], parts[3:])
            self.definitions.append(definition)
            self.check_items(definition)
        else:
            self.syntax_error(where)
        return None

    def include(self, where, name):
        path = clean_path(os.path.join(os.path.dirname(where[1]), name))
        if path in self.seen:
            return
        try:
            lines = files.read_lines(path)
        except (OSError, ValueError):
            self.item_error(where, "cannot read " + path)
            return
        self.read(path, lines)

    def inside(self, policy, where, parts):
        if parts[0] == "use" and len(parts) == 2 and items.is_name(parts[1]):
            use = Use(*where, parts[1])
            policy.body.append(use)
            self.uses.append(use)
            return
        rule = self.parse_rule(where, parts)
        if rule is None:
            self.syntax_error(where)
        else:
            policy.body.append(rule)
            self.rules.append(rule)
            self.check_items(rule)

    @staticmethod
    def parse_rule(where, parts):
        log = parts[-1] == "log"
        if log:
            parts = parts[:-1]
        if (not parts or parts[0] not in ACTIONS or parts.count("->") != 1
                or parts.count(":") != 1):
            return None
        arrow, colon = parts.index("->"), parts.index(":")
        source, target = parts[1:arrow], parts[arrow + 1:colon]
        services = parts[colon + 1:]
        if colon < arrow or not (source and target and services):
            return None
        return Rule(*where, parts[0], source, target, services, log)


def load(name):
    path = clean_path(name) if name else name
    try:
        lines = files.read_lines(path)
    except (OSError, ValueError) as error:
        raise Unusable(str(error))
    source = Source()
    source.read(path, lines)
    errors = sorted(source.syntax_errors.items() or source.item_errors)
    if errors:
        raise Rejected([message for _, message in errors])
    return source
