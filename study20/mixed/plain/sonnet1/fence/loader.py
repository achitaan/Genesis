"""Stage 1: read a policy file with its includes and check the form."""

import os

import items
from errors import Unusable
from textfile import numbered_parts, read_lines


class Statement:
    """An address, service, policy, rule or use line."""

    def __init__(self, kind, place, order, name=None):
        self.kind = kind
        self.place = place    # (path, line)
        self.order = order    # (number of the file, line)
        self.name = name      # of the definition, policy or used policy
        self.lists = []       # definitions: [items]; rules: [from, to, services]
        self.words = []       # the same, not yet parsed
        self.body = []        # policies: rules and uses
        self.action = None    # rules and policies (the default)
        self.log = False

    @property
    def where(self):
        return "%s:%d" % self.place


RANGES = {
    "address": (items.address_ranges,),
    "service": (items.service_ranges,),
    "rule": (items.address_ranges, items.address_ranges, items.service_ranges),
}


class Loader:
    def __init__(self):
        self.files = {}          # path -> number, in order of first reading
        self.statements = []     # all but rules and uses, in reading order
        self.rules = []          # rule and use statements
        self.syntax_errors = []  # (order, text)
        self.item_errors = []

    def error(self, errors, path, line, message):
        order = (self.files[path], line)
        errors.append((order, "%s:%d: %s" % (path, line, message)))

    def statement(self, kind, path, line, name=None):
        return Statement(kind, (path, line), (self.files[path], line), name)

    def parse_lists(self, statement, ranges_of):
        """Parse the words; returns the first bad one or None."""
        for words, ranges in zip(statement.words, ranges_of):
            parsed = []
            for word in words:
                item = items.parse_item(word, ranges)
                if item is None:
                    return word
                parsed.append(item)
            statement.lists.append(parsed)
        return None

    def load(self, path, lines):
        self.files[path] = len(self.files)
        policy = None
        for line, parts in numbered_parts(lines):
            if policy is None:
                policy = self.outside(path, line, parts)
            elif parts == ["}"]:
                policy = None
            else:
                self.inside(policy, path, line, parts)
        if policy is not None:
            order = policy.order
            if all(e[0] != order for e in self.syntax_errors):
                self.error(self.syntax_errors, path, order[1], "syntax error")

    def outside(self, path, line, parts):
        """Read a line outside of policies; return the policy it opens."""
        keyword = parts[0]
        if keyword == "include" and len(parts) == 2:
            self.include(path, line, parts[1])
        elif (keyword in ("address", "service") and len(parts) >= 4
              and items.is_name(parts[1]) and parts[2] == "="):
            statement = self.statement(keyword, path, line, parts[1])
            statement.words = [parts[3:]]
            self.finish(statement, path, line)
            self.statements.append(statement)
        elif keyword == "policy":
            statement = self.statement("policy", path, line)
            if (len(parts) == 5 and items.is_name(parts[1])
                    and parts[2] == "default" and parts[3] in items.ACTIONS
                    and parts[4] == "{"):
                statement.name, statement.action = parts[1], parts[3]
                self.statements.append(statement)
            else:
                self.error(self.syntax_errors, path, line, "syntax error")
            return statement
        else:
            self.error(self.syntax_errors, path, line, "syntax error")
        return None

    def include(self, path, line, target):
        included = os.path.relpath(os.path.join(os.path.dirname(path), target))
        if included in self.files:
            return
        try:
            lines = read_lines(included)
        except (OSError, ValueError):
            self.error(self.item_errors, path, line,
                       "cannot read " + included)
            return
        self.load(included, lines)

    def inside(self, policy, path, line, parts):
        if parts[0] == "use" and len(parts) == 2 and items.is_name(parts[1]):
            statement = self.statement("use", path, line, parts[1])
        else:
            statement = self.rule(path, line, parts)
            if statement is None:
                self.error(self.syntax_errors, path, line, "syntax error")
                return
            self.finish(statement, path, line)
        policy.body.append(statement)
        self.rules.append(statement)

    def rule(self, path, line, parts):
        log = parts[-1] == "log"
        if log:
            parts = parts[:-1]
        if (not parts or parts[0] not in items.ACTIONS
                or parts.count("->") != 1 or parts.count(":") != 1):
            return None
        arrow, colon = parts.index("->"), parts.index(":")
        words = [parts[1:arrow], parts[arrow + 1:colon], parts[colon + 1:]]
        if colon < arrow or not all(words):
            return None
        statement = self.statement("rule", path, line)
        statement.action, statement.log, statement.words = parts[0], log, words
        return statement

    def finish(self, statement, path, line):
        bad = self.parse_lists(statement, RANGES[statement.kind])
        if bad is not None:
            self.error(self.item_errors, path, line, "bad item " + bad)


def load(file_name):
    """Read FILE and all it includes; return the Loader."""
    path = os.path.relpath(file_name) if file_name else file_name
    try:
        lines = read_lines(path)
    except (OSError, ValueError) as error:
        raise Unusable("cannot read %s: %s" % (file_name, error))
    loader = Loader()
    loader.load(path, lines)
    return loader
