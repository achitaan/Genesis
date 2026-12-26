"""Stages 2 to 4: names, circles and empty sets."""
import items
import sets
from errors import Rejected
from graph import components
from model import Use


def _reject(found):
    """Raise for a list of (statement, message), if there are any."""
    if found:
        found.sort(key=lambda pair: pair[0].order)
        raise Rejected(["%s: %s" % (s.place, m) for s, m in found])


def _referenced(statement):
    """(group, name, whether it is given without !) for each name used."""
    if isinstance(statement, Use):
        yield "policy", statement.name, True
    for group, words in statement.item_lists():
        for word in words:
            text = word.lstrip("!")
            if isinstance(items.PARSERS[group](text), str):
                yield group, text, text == word


class Model:
    """Checked policy files with every set worked out."""

    def __init__(self, source):
        self.source = source
        self.names = {}      # (group, name) -> Definition or Policy
        self.values = {}     # Definition -> set
        self.rule_sets = {}  # Rule -> (sources, targets, services)
        self._check_names()
        order = self._check_circles()
        self._evaluate(order)

    def _check_names(self):
        duplicates = {}
        # Definitions are listed in the order in which lines were read.
        for definition in self.source.definitions:
            key = definition.group, definition.name
            if key in self.names:
                duplicates[definition] = "duplicate name " + definition.name
            else:
                self.names[key] = definition
        found = list(duplicates.items())
        statements = [d for d in self.source.definitions
                      if d.group != "policy"]
        for statement in statements + self.source.rules + self.source.uses:
            if statement in duplicates:
                continue
            for group, name, _ in _referenced(statement):
                if (group, name) not in self.names:
                    found.append((statement, "unknown name " + name))
                    break
        _reject(found)

    def dependencies(self, definition):
        """The definitions that a definition or policy names directly."""
        if definition.group == "policy":
            statements = definition.body
        else:
            statements = [definition]
        return [self.names[group, name]
                for statement in statements
                for group, name, _ in _referenced(statement)
                if definition.group != "policy" or group == "policy"]

    def _check_circles(self):
        edges = {d: self.dependencies(d) for d in self.source.definitions}
        order, found = [], []
        for component in components(edges):
            if len(component) > 1 or component[0] in edges[component[0]]:
                found += [(d, "circular name " + d.name) for d in component]
            order += component
        _reject(found)
        return order

    def set_of(self, group, words):
        """Everything in the words without ! except what those with ! hold."""
        plus, minus = [], []
        for word in words:
            text = word.lstrip("!")
            value = items.PARSERS[group](text)
            if isinstance(value, str):
                value = self.values[self.names[group, value]]
            (plus if text == word else minus).extend(value)
        return sets.subtract(sets.make(plus), sets.make(minus))

    def _evaluate(self, order):
        found = []
        for definition in order:
            if definition.group != "policy":
                value = self.set_of(definition.group, definition.items)
                self.values[definition] = value
                if not value:
                    found.append((definition, "empty set"))
        for rule in self.source.rules:
            value = tuple(self.set_of(g, w) for g, w in rule.item_lists())
            self.rule_sets[rule] = value
            if not all(value):
                found.append((rule, "empty set"))
        _reject(found)

    def policy(self, name):
        return self.names.get(("policy", name))

    def rules_of(self, policy):
        """The rules of a policy in order, with used policies expanded."""
        rules = []
        todo = [iter(policy.body)]
        while todo:
            for statement in todo[-1]:
                if isinstance(statement, Use):
                    used = self.names["policy", statement.name]
                    todo.append(iter(used.body))
                    break
                rules.append(statement)
            else:
                todo.pop()
        return rules

    def used_by(self, policy):
        """All definitions and policies that a policy uses, and itself."""
        used = {policy}
        todo = [policy]
        while todo:
            current = todo.pop()
            direct = list(self.dependencies(current))
            if current.group == "policy":
                direct += [self.names[group, name]
                           for rule in current.body
                           if not isinstance(rule, Use)
                           for group, name, _ in _referenced(rule)]
            for other in direct:
                if other not in used:
                    used.add(other)
                    todo.append(other)
        return used
