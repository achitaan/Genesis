"""Checks what the files define and works out the sets (stages 2 to 4 of the errors)."""

from collections import defaultdict
from dataclasses import dataclass

import ranges
from items import ADDRESS, POLICY, SERVICE
from reader import Policy, Reader, Rule, Use


class PolicyErrors(Exception):
    """The files have errors: lines holds the messages to print."""

    def __init__(self, errors):
        super().__init__()
        self.lines = ["%s: %s" % (line.place, message)
                      for line, message in sorted(errors, key=lambda error: error[0].order)]


@dataclass
class FlatRule:
    """A rule as it stands in the list of a policy, with its sets as ranges."""
    number: int
    rule: Rule
    sources: list
    targets: list
    services: list

    @property
    def action(self):
        return self.rule.action

    @property
    def place(self):
        return self.rule.line.place


class PolicySet:
    """All definitions of a policy file and the files it includes, free of errors."""

    def __init__(self, files, definitions):
        self.files = files
        self.definitions = definitions
        self.by_name = {}  # (group, name) -> first definition
        for definition in definitions:
            self.by_name.setdefault((definition.group, definition.name), definition)
        self._sets = {}    # (group, name) -> ranges

    def of_group(self, group):
        return [definition for definition in self.definitions if definition.group == group]

    @property
    def rules(self):
        """The rule lines of all files."""
        return [entry for policy in self.of_group(POLICY) for entry in policy.body
                if isinstance(entry, Rule)]

    def set_of(self, items):
        """The ranges that a list of items stands for."""
        included, excluded = [], []
        for item in items:
            part = [item.range] if item.name is None else self.named_set(item.group, item.name)
            (excluded if item.excluded else included).extend(part)
        return ranges.subtract(ranges.normalize(included), ranges.normalize(excluded))

    def named_set(self, group, name):
        key = (group, name)
        if key not in self._sets:
            self._sets[key] = self.set_of(self.by_name[key].items)
        return self._sets[key]

    def flat_rules(self, policy):
        """The rules of a policy with those of the policies it uses, numbered from 1."""
        sets = {}
        result = []

        def visit(policy):
            for entry in policy.body:
                if isinstance(entry, Use):
                    visit(self.by_name[(POLICY, entry.name)])
                    continue
                key = entry.line.order
                if key not in sets:
                    sets[key] = [self.set_of(items) for items in rule_lists(entry)]
                result.append(FlatRule(len(result) + 1, entry, *sets[key]))

        visit(policy)
        return result

    def used_by(self, policy):
        """The keys (group, name) of all that a policy uses, and its own."""
        start = (POLICY, policy.name)
        used = {start}
        pending = [start]
        while pending:
            for key in names_in(self.by_name[pending.pop()]):
                if key not in used:
                    used.add(key)
                    pending.append(key)
        return used


def load(path):
    """Read and check a policy file; raise PolicyErrors, or OSError if it cannot be read."""
    reader = Reader()
    reader.read(path)
    stop_at(reader.errors)
    policy_set = PolicySet(reader.files, reader.definitions)
    stop_at(name_errors(policy_set))
    stop_at(circular_names(policy_set))
    stop_at(empty_sets(policy_set))
    return policy_set


def stop_at(errors):
    errors = list(errors)
    if errors:
        raise PolicyErrors(errors)


def rule_lists(rule):
    return [rule.sources, rule.targets, rule.services]


def names_in_items(items):
    return [(item.group, item.name) for item in items if item.name is not None]


def names_in_entry(entry):
    """The names in a line of a policy as keys (group, name)."""
    if isinstance(entry, Use):
        return [(POLICY, entry.name)]
    return [key for items in rule_lists(entry) for key in names_in_items(items)]


def names_in(definition):
    if isinstance(definition, Policy):
        return [key for entry in definition.body for key in names_in_entry(entry)]
    return names_in_items(definition.items)


# ---- stage 2 ----

def name_errors(policy_set):
    def unknown(line, names):
        for key in names:
            if key not in policy_set.by_name:
                yield line, "unknown name " + key[1]
                return

    for definition in policy_set.definitions:
        if policy_set.by_name[(definition.group, definition.name)] is not definition:
            yield definition.line, "duplicate name " + definition.name
        elif not isinstance(definition, Policy):
            yield from unknown(definition.line, names_in(definition))
        if isinstance(definition, Policy):
            for entry in definition.body:
                yield from unknown(entry.line, names_in_entry(entry))


# ---- stage 3 ----

def circular_names(policy_set):
    """Errors for the definitions that are part of a circle (Tarjan's algorithm)."""
    graph = defaultdict(list)
    for key, definition in policy_set.by_name.items():
        # A policy is only looked at for the policies it uses: the other groups cannot lead back.
        graph[key] = [name for name in names_in(definition) if name[0] == key[0]]
    index = {}
    lowest = {}
    waiting = []
    is_waiting = set()

    def enter(key):
        index[key] = lowest[key] = len(index)
        waiting.append(key)
        is_waiting.add(key)
        return key, iter(graph[key])

    for root in graph:
        stack = [] if root in index else [enter(root)]
        while stack:
            key, names = stack[-1]
            for name in names:
                if name not in index:
                    stack.append(enter(name))
                    break
                if name in is_waiting:
                    lowest[key] = min(lowest[key], index[name])
            else:
                stack.pop()
                if stack:
                    parent = stack[-1][0]
                    lowest[parent] = min(lowest[parent], lowest[key])
                if lowest[key] == index[key]:
                    start = waiting.index(key)
                    circle = waiting[start:]
                    del waiting[start:]
                    is_waiting.difference_update(circle)
                    if len(circle) > 1 or key in graph[key]:
                        for member in circle:
                            yield policy_set.by_name[member].line, "circular name " + member[1]


# ---- stage 4 ----

def empty_sets(policy_set):
    for group in (ADDRESS, SERVICE):
        for definition in policy_set.of_group(group):
            if not policy_set.named_set(group, definition.name):
                yield definition.line, "empty set"
    for rule in policy_set.rules:
        if not all(policy_set.set_of(items) for items in rule_lists(rule)):
            yield rule.line, "empty set"
