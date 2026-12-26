"""Turns a Source into a Model: names looked up, sets worked out, policies flattened."""
from dataclasses import dataclass

import ranges
from items import ADDRESS, FULL, SERVICE
from language import Definition, Policy, Reader, Use

POLICY = "policy"


class FileErrors(Exception):
    """The policy files are wrong; lines are the messages."""

    def __init__(self, lines):
        super().__init__()
        self.lines = lines


@dataclass(frozen=True)
class Rule:
    """A rule with its sets: a box of sources, targets and services."""
    place: str
    action: str
    log: bool
    box: tuple


@dataclass
class Chosen:
    """The policy to look at."""
    rules: list
    default: str


def references(line):
    """The (group, name) pairs a line uses directly, in the order of the line."""
    if isinstance(line, Definition):
        return [(line.kind, item.name) for item in line.items if item.name]
    if isinstance(line, Use):
        return [(POLICY, line.name)]
    if isinstance(line, Policy):
        return [pair for part in line.body for pair in references(part)]
    return ([(ADDRESS, item.name) for item in line.source + line.target if item.name]
            + [(SERVICE, item.name) for item in line.services if item.name])


def group_of(line):
    return POLICY if isinstance(line, Policy) else line.kind


class Model:
    def __init__(self, source):
        self.source = source
        self.named = {}                 # (group, name) -> Definition or Policy
        self._sets = {}
        self.owners = sorted(source.definitions + source.policies, key=lambda l: l.order)
        self._check_names()
        self._check_circles()
        self._check_empty()

    @staticmethod
    def _stop_if(errors):
        if errors:
            errors.sort(key=lambda pair: pair[0].order)
            raise FileErrors([f"{line.place}: {message}" for line, message in errors])

    def _lines(self):
        """All lines that use names."""
        return self.source.definitions + [
            part for policy in self.source.policies for part in policy.body]

    def _check_names(self):
        errors = []
        for line in self.source.definitions + self.source.policies:
            key = (group_of(line), line.name)
            if key in self.named:
                errors.append((line, f"duplicate name {line.name}"))
            else:
                self.named[key] = line
        for line in self._lines():
            unknown = [name for group, name in references(line)
                       if (group, name) not in self.named]
            if unknown and all(line is not wrong for wrong, _ in errors):
                errors.append((line, f"unknown name {unknown[0]}"))
        self._stop_if(errors)

    def used_by(self, start):
        """All (group, name) pairs that these pairs lead to, with those themselves."""
        found = set()
        waiting = list(start)
        while waiting:
            key = waiting.pop()
            if key not in found:
                found.add(key)
                waiting.extend(references(self.named[key]))
        return found

    def _check_circles(self):
        self._stop_if([(line, f"circular name {name}")
                       for (group, name), line in self.named.items()
                       if (group, name) in self.used_by(references(line))])

    def _check_empty(self):
        errors = []
        for line in self._lines():
            if isinstance(line, Use):
                continue
            sets = ([self.set_of(line.kind, line.items)] if isinstance(line, Definition)
                    else self.box(line))
            if () in sets:
                errors.append((line, "empty set"))
        self._stop_if(errors)

    def set_of(self, kind, items):
        plus, minus = [], []
        for item in items:
            spans = self._named_set(kind, item.name) if item.name else (item.span,)
            (minus if item.negated else plus).extend(spans)
        return ranges.subtract(ranges.union(plus), ranges.union(minus))

    def _named_set(self, kind, name):
        key = (kind, name)
        if key not in self._sets:
            self._sets[key] = self.set_of(kind, self.named[key].items)
        return self._sets[key]

    def box(self, match):
        return (self.set_of(ADDRESS, match.source), self.set_of(ADDRESS, match.target),
                self.set_of(SERVICE, match.services))

    def choose(self, name):
        """The rules and default of a policy, or None if there is none of this name."""
        policy = self.named.get((POLICY, name))
        return policy and Chosen(list(self._flatten(policy)), policy.default)

    def _flatten(self, policy):
        for part in policy.body:
            if isinstance(part, Use):
                yield from self._flatten(self.named[POLICY, part.name])
            else:
                yield Rule(part.place, part.action, part.log, self.box(part))


def load(path):
    """Model of a policy file. Raises OSError or FileErrors."""
    source = Reader().read(path)
    if source.errors:
        raise FileErrors([text for _, text in source.errors])
    return Model(source)
