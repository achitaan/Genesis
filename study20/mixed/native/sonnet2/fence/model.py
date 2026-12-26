"""What the policy files say."""


class Line:
    """One definition, policy, rule or use line."""

    def __init__(self, kind, file_number, number, place):
        self.kind = kind  # "address", "service", "policy", "rule" or "use"
        self.file_number = file_number
        self.number = number
        self.place = place
        self.name = ""     # defined name, or the name after use
        self.action = ""   # of a rule, or the default of a policy
        self.log = False
        self.items = []    # of a definition
        self.sources = []  # of a rule
        self.targets = []
        self.services = []
        self.body = []     # rule and use lines of a policy

    def item_lists(self):
        """Pairs of a kind of item and a list of items."""
        if self.kind == "address" or self.kind == "service":
            return [(self.kind, self.items)]
        if self.kind == "rule":
            return [("address", self.sources), ("address", self.targets),
                    ("service", self.services)]
        return []


class Failure:
    def __init__(self, file_number, number, place, message):
        self.file_number = file_number
        self.number = number
        self.place = place
        self.message = message


class Program:
    def __init__(self):
        self.files = []  # paths in the order of reading
        self.lines = []  # all lines in the order of reading
        self.syntax_errors = []
        self.item_errors = []
        self.definitions = {"address": {}, "service": {}, "policy": {}}

    def defined(self, group):
        return self.definitions[group]


def failure_at(line, message):
    return Failure(line.file_number, line.number, line.place, message)
