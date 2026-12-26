"""Stages 2 to 4: names, circles and empty sets; and the rules of a policy."""
import sets
from items import is_name, item_range
from model import failure_at


class Rule:
    """A rule line with its sets."""

    def __init__(self, line, sources, targets, services):
        self.line = line
        self.sources = sources
        self.targets = targets
        self.services = services


def bare(item):
    if item.startswith("!"):
        return item[1:]
    return item


def references(line):
    """Pairs of a group and a name that the line uses."""
    found = []
    if line.kind == "use":
        found.append(("policy", line.name))
    for kind, items in line.item_lists():
        for item in items:
            word = bare(item)
            if is_name(word):
                found.append((kind, word))
    return found


def uses_of(line):
    """What a definition or policy line uses directly."""
    if line.kind == "policy":
        found = []
        for inner in line.body:
            if inner.kind == "use":
                found.append(("policy", inner.name))
        return found
    return references(line)


def check_names(program):
    failures = []
    for line in program.lines:
        if line.kind == "address" or line.kind == "service" or line.kind == "policy":
            names = program.defined(line.kind)
            if line.name in names:
                failures.append(failure_at(line, "duplicate name " + line.name))
            else:
                names[line.name] = line
    duplicates = set([failure.place for failure in failures])
    for line in program.lines:
        if line.place in duplicates:
            continue
        for group, name in references(line):
            if name not in program.defined(group):
                failures.append(failure_at(line, "unknown name " + name))
                break
    return failures


def reachable(program, start):
    """All (group, name) pairs that a list of pairs leads to, them included."""
    found = set()
    waiting = list(start)
    while len(waiting) > 0:
        pair = waiting.pop()
        if pair in found:
            continue
        found.add(pair)
        for other in uses_of(program.defined(pair[0])[pair[1]]):
            waiting.append(other)
    return found


def check_circles(program):
    failures = []
    for line in program.lines:
        if line.kind == "address" or line.kind == "service" or line.kind == "policy":
            if (line.kind, line.name) in reachable(program, uses_of(line)):
                failures.append(failure_at(line, "circular name " + line.name))
    return failures


class Evaluator:
    """Turns item lists into sets, remembering the value of each name."""

    def __init__(self, program):
        self.program = program
        self.values = {}

    def value(self, items, kind):
        taken = []
        removed = []
        for item in items:
            word = bare(item)
            if is_name(word):
                ranges = self.values[(kind, word)]
            else:
                ranges = [item_range(word, kind)]
            if item.startswith("!"):
                removed.extend(ranges)
            else:
                taken.extend(ranges)
        return sets.subtract(sets.make(taken), sets.make(removed))

    def define_all(self):
        """Gives every name its value, after the names that it uses."""
        for line in self.program.lines:
            if line.kind != "address" and line.kind != "service":
                continue
            waiting = [(line.kind, line.name)]
            while len(waiting) > 0:
                pair = waiting[-1]
                if pair in self.values:
                    waiting.pop()
                    continue
                definition = self.program.defined(pair[0])[pair[1]]
                missing = [p for p in uses_of(definition) if p not in self.values]
                if len(missing) > 0:
                    waiting.extend(missing)
                else:
                    self.values[pair] = self.value(definition.items, pair[0])
                    waiting.pop()


def check_empty(program, evaluator, rules):
    """Also fills rules with the sets of each rule line, by place."""
    evaluator.define_all()
    failures = []
    for line in program.lines:
        empty = False
        if line.kind == "address" or line.kind == "service":
            empty = len(evaluator.values[(line.kind, line.name)]) == 0
        elif line.kind == "rule":
            rule = Rule(line, evaluator.value(line.sources, "address"),
                        evaluator.value(line.targets, "address"),
                        evaluator.value(line.services, "service"))
            rules[line.place] = rule
            empty = len(rule.sources) == 0 or len(rule.targets) == 0 or len(rule.services) == 0
        if empty:
            failures.append(failure_at(line, "empty set"))
    return failures


def policy_rules(program, name, rules):
    """The rules of a policy with those of the used policies in their places."""
    result = []
    waiting = list(reversed(program.defined("policy")[name].body))
    while len(waiting) > 0:
        line = waiting.pop()
        if line.kind == "use":
            waiting.extend(reversed(program.defined("policy")[line.name].body))
        else:
            result.append(rules[line.place])
    return result
