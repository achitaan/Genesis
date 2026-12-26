"""Stages 2 to 4 of the checks: what the names mean, and which sets they stand for."""
from items import ADDRESS, SERVICE, Item
from sets import Range, normal_set, subtract
from statements import Contents, Definition, Place, Policy, Problem, stop_if_any


class Rule:
    """A rule line with its sets."""

    def __init__(self, action: str, sources: list[Range], targets: list[Range],
                 services: list[Range], log: bool, place: Place) -> None:
        self.action = action
        self.sources = sources
        self.targets = targets
        self.services = services
        self.log = log
        self.place = place


def item_names(items: list[Item]) -> list[str]:
    return [item.name for item in items if item.name != ""]


def leads_back(name: str, graph: dict[str, list[str]]) -> bool:
    seen: set[str] = set()
    waiting = [name]
    while len(waiting) > 0:
        for other in graph[waiting.pop()]:
            if other == name:
                return True
            if other not in seen:
                seen.add(other)
                waiting.append(other)
    return False


class Names:
    """The three groups of names, checked."""

    def __init__(self, contents: Contents) -> None:
        self.contents = contents
        self.addresses: dict[str, Definition] = {}
        self.services: dict[str, Definition] = {}
        self.policies: dict[str, Policy] = {}
        self.address_sets: dict[str, list[Range]] = {}
        self.service_sets: dict[str, list[Range]] = {}
        self.check_names()
        self.check_circles()
        self.check_empty()

    # Stage 2

    def check_names(self) -> None:
        problems: list[Problem] = []
        repeated: list[Place] = []
        for definition in self.contents.addresses:
            if definition.name in self.addresses:
                problems.append(Problem(definition.place, "duplicate name " + definition.name))
                repeated.append(definition.place)
            else:
                self.addresses[definition.name] = definition
        for definition in self.contents.services:
            if definition.name in self.services:
                problems.append(Problem(definition.place, "duplicate name " + definition.name))
                repeated.append(definition.place)
            else:
                self.services[definition.name] = definition
        for policy in self.contents.policies:
            if policy.name in self.policies:
                problems.append(Problem(policy.place, "duplicate name " + policy.name))
            else:
                self.policies[policy.name] = policy

        for definition in self.contents.addresses + self.contents.services:
            if definition.place not in repeated:
                message = self.unknown_item(definition.items, definition.group)
                if message != "":
                    problems.append(Problem(definition.place, message))
        for policy in self.contents.policies:
            for line in policy.lines:
                message = ""
                if line.used_policy != "":
                    if line.used_policy not in self.policies:
                        message = "unknown name " + line.used_policy
                else:
                    message = self.unknown_item(line.sources + line.targets, ADDRESS)
                    if message == "":
                        message = self.unknown_item(line.services, SERVICE)
                if message != "":
                    problems.append(Problem(line.place, message))
        stop_if_any(problems)

    def unknown_item(self, items: list[Item], group: str) -> str:
        """The message about the first unknown name, or an empty text."""
        known = self.addresses if group == ADDRESS else self.services
        for name in item_names(items):
            if name not in known:
                return "unknown name " + name
        return ""

    # Stage 3

    def check_circles(self) -> None:
        problems: list[Problem] = []
        for group in [self.addresses, self.services]:
            graph: dict[str, list[str]] = {}
            for name in group:
                graph[name] = item_names(group[name].items)
            for name in group:
                if leads_back(name, graph):
                    problems.append(Problem(group[name].place, "circular name " + name))
        uses: dict[str, list[str]] = {}
        for name in self.policies:
            uses[name] = [line.used_policy for line in self.policies[name].lines
                          if line.used_policy != ""]
        for name in self.policies:
            if leads_back(name, uses):
                problems.append(Problem(self.policies[name].place, "circular name " + name))
        stop_if_any(problems)

    # Stage 4

    def check_empty(self) -> None:
        problems: list[Problem] = []
        for definition in self.contents.addresses + self.contents.services:
            if len(self.named_set(definition.name, definition.group)) == 0:
                problems.append(Problem(definition.place, "empty set"))
        for policy in self.contents.policies:
            for line in policy.lines:
                if line.used_policy != "":
                    continue
                if (len(self.set_of(line.sources, ADDRESS)) == 0
                        or len(self.set_of(line.targets, ADDRESS)) == 0
                        or len(self.set_of(line.services, SERVICE)) == 0):
                    problems.append(Problem(line.place, "empty set"))
        stop_if_any(problems)

    def named_set(self, name: str, group: str) -> list[Range]:
        if group == ADDRESS:
            if name not in self.address_sets:
                self.address_sets[name] = self.set_of(self.addresses[name].items, group)
            return self.address_sets[name]
        if name not in self.service_sets:
            self.service_sets[name] = self.set_of(self.services[name].items, group)
        return self.service_sets[name]

    def set_of(self, items: list[Item], group: str) -> list[Range]:
        """Everything in the items without ! except everything in those with it."""
        given: list[Range] = []
        taken: list[Range] = []
        for item in items:
            ranges = item.ranges
            if item.name != "":
                ranges = self.named_set(item.name, group)
            if item.negated:
                taken.extend(ranges)
            else:
                given.extend(ranges)
        return subtract(normal_set(given), normal_set(taken))

    # For the commands

    def rules_of(self, name: str) -> list[Rule]:
        """The rules of a policy, with those of the policies that it uses in their place."""
        rules: list[Rule] = []
        for line in self.policies[name].lines:
            if line.used_policy != "":
                rules.extend(self.rules_of(line.used_policy))
            else:
                rules.append(Rule(line.action, self.set_of(line.sources, ADDRESS),
                                  self.set_of(line.targets, ADDRESS),
                                  self.set_of(line.services, SERVICE), line.log, line.place))
        return rules
