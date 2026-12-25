"""Stages 2 to 4, and the checked policies with their rules."""

import items
from errors import Rejected
from graph import components

GROUPS = ("address", "service", "policy")
LIST_GROUPS = {"address": ("address",), "service": ("service",),
               "rule": ("address", "address", "service")}


def reject(errors):
    """errors is a list of (order, text)."""
    if errors:
        raise Rejected([text for _, text in sorted(errors)])


def references(statement):
    """(group, name, negated) of every name a line uses."""
    if statement.kind == "use":
        yield "policy", statement.name, False
    elif statement.kind != "policy":
        for group, listed in zip(LIST_GROUPS[statement.kind], statement.lists):
            for item in listed:
                if item.name is not None:
                    yield group, item.name, item.negated


class Rule:
    def __init__(self, statement, sources, targets, services):
        self.action = statement.action
        self.log = statement.log
        self.where = statement.where
        self.box = (sources, targets, services)


class Configuration:
    def __init__(self, loader):
        reject(loader.syntax_errors)
        reject(loader.item_errors)
        self.loader = loader
        self.definitions = {group: {} for group in GROUPS}
        self.check_names()
        self.graph = self.dependencies()
        order = self.check_circles()
        self.compute_sets(order)
        self.expanded = {}

    def check_names(self):
        errors = []
        duplicates = set()
        for statement in self.loader.statements:
            group = self.definitions[statement.kind]
            if statement.name in group:
                duplicates.add(statement)
                errors.append((statement.order, "%s: duplicate name %s"
                               % (statement.where, statement.name)))
            else:
                group[statement.name] = statement
        for statement in self.loader.statements + self.loader.rules:
            if statement in duplicates:
                continue
            for group, name, _ in references(statement):
                if name not in self.definitions[group]:
                    errors.append((statement.order, "%s: unknown name %s"
                                   % (statement.where, name)))
                    break
        reject(errors)

    def dependencies(self):
        """(group, name) -> the (group, name) it names."""
        graph = {}
        for statement in self.loader.statements:
            lines = statement.body if statement.kind == "policy" else [statement]
            found = graph[(statement.kind, statement.name)] = []
            for line in lines:
                if line.kind == "rule":
                    continue
                found.extend((g, n) for g, n, _ in references(line))
        return graph

    def check_circles(self):
        errors = []
        order = components(self.graph)
        for component in order:
            node = component[0]
            if len(component) == 1 and node not in self.graph[node]:
                continue
            for group, name in component:
                statement = self.definitions[group][name]
                errors.append((statement.order, "%s: circular name %s"
                               % (statement.where, name)))
        reject(errors)
        return [component[0] for component in order]

    def compute_sets(self, order):
        self.sets = {"address": {}, "service": {}}
        errors = []
        for group, name in order:
            if group == "policy":
                continue
            statement = self.definitions[group][name]
            value = items.evaluate(statement.lists[0], self.sets[group])
            self.sets[group][name] = value
            if not value:
                errors.append((statement.order,
                               "%s: empty set" % statement.where))
        self.rule_objects = {}
        for statement in self.loader.rules:
            if statement.kind != "rule":
                continue
            values = [items.evaluate(listed, self.sets[group])
                      for group, listed in zip(LIST_GROUPS["rule"],
                                               statement.lists)]
            if not all(values):
                errors.append((statement.order,
                               "%s: empty set" % statement.where))
            self.rule_objects[statement] = Rule(statement, *values)
        reject(errors)

    def policy(self, name):
        return self.definitions["policy"].get(name)

    def rules_of(self, name):
        """The rules of a policy, used policies put in place."""
        if name not in self.expanded:
            rules = []
            for line in self.policy(name).body:
                if line.kind == "use":
                    rules += self.rules_of(line.name)
                else:
                    rules.append(self.rule_objects[line])
            self.expanded[name] = rules
        return self.expanded[name]

    def used_by(self, name):
        """All (group, name) that the policy uses, itself included."""
        used = set()
        waiting = [("policy", name)]
        while waiting:
            node = waiting.pop()
            if node in used:
                continue
            used.add(node)
            waiting.extend(self.graph[node])
            if node[0] == "policy":
                for line in self.definitions["policy"][node[1]].body:
                    if line.kind == "rule":
                        waiting.extend((g, n) for g, n, _ in references(line))
        return used

    def definition_lines(self):
        """Address, service and policy lines in the order of errors."""
        return sorted(self.loader.statements, key=lambda s: s.order)

    def counts(self):
        counts = {group: 0 for group in GROUPS}
        for statement in self.loader.statements:
            counts[statement.kind] += 1
        rules = sum(s.kind == "rule" for s in self.loader.rules)
        return (len(self.loader.files), counts["address"], counts["service"],
                counts["policy"], rules)
