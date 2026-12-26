"""Stages 2 to 4 of the checks, and the sets that the definitions stand for."""
from model import ADDRESS, POLICY, SERVICE, Definition, ErrorList, Item, Policy, PolicySet, RuleLine
from ranges import difference, union


def names_in(items: list[Item]) -> list[str]:
    return [item.name for item in items if item.name != ""]


class Group:
    """The address or the service definitions."""

    def __init__(self, definitions: list[Definition]) -> None:
        self.definitions = definitions
        self.by_name: dict[str, Definition] = {}
        self.sets: dict[str, list[tuple[int, int]]] = {}
        for definition in definitions:
            if definition.name not in self.by_name:
                self.by_name[definition.name] = definition

    def links(self) -> dict[str, list[str]]:
        """The names that each name uses directly."""
        result: dict[str, list[str]] = {}
        for name in self.by_name:
            result[name] = names_in(self.by_name[name].items)
        return result

    def unknown(self, items: list[Item]) -> str:
        """The first name that is not defined, or an empty text."""
        for name in names_in(items):
            if name not in self.by_name:
                return name
        return ""

    def set_of(self, items: list[Item]) -> list[tuple[int, int]]:
        """What an item list contains. There must be no circular names."""
        given: list[tuple[int, int]] = []
        taken: list[tuple[int, int]] = []
        for item in items:
            ranges = item.ranges
            if item.name != "":
                ranges = self.set_of_name(item.name)
            if item.negated:
                taken += ranges
            else:
                given += ranges
        return difference(union(given), union(taken))

    def set_of_name(self, name: str) -> list[tuple[int, int]]:
        if name not in self.sets:
            self.sets[name] = self.set_of(self.by_name[name].items)
        return self.sets[name]


def reachable(links: dict[str, list[str]], start: list[str]) -> set[str]:
    """The names in `start` and all that they lead to."""
    found: set[str] = set()
    waiting = start.copy()
    while len(waiting) > 0:
        name = waiting.pop()
        if name not in found:
            found.add(name)
            waiting += links[name]
    return found


class Checker:
    """Runs one stage after the other; `errors` has the errors of the last one."""

    def __init__(self, policy_set: PolicySet) -> None:
        self.policy_set = policy_set
        self.addresses = Group(policy_set.addresses)
        self.services = Group(policy_set.services)
        self.policies: dict[str, Policy] = {}
        self.errors = ErrorList()
        for policy in policy_set.policies:
            if policy.name not in self.policies:
                self.policies[policy.name] = policy

    def check(self) -> list[str]:
        """The error lines of the first stage that finds some."""
        self.check_names()
        if len(self.errors.found) == 0:
            self.check_circles()
        if len(self.errors.found) == 0:
            self.check_empty_sets()
        return self.errors.texts()

    def policy_links(self) -> dict[str, list[str]]:
        result: dict[str, list[str]] = {}
        for name in self.policies:
            result[name] = [line.use for line in self.policies[name].lines if line.use != ""]
        return result

    # -------------------------------------------------------------- stage 2

    def check_names(self) -> None:
        for group in [self.addresses, self.services]:
            for definition in group.definitions:
                if group.by_name[definition.name].place is not definition.place:
                    self.errors.add(definition.place, "duplicate name " + definition.name)
                unknown = group.unknown(definition.items)
                if unknown != "":
                    self.errors.add(definition.place, "unknown name " + unknown)
        for policy in self.policy_set.policies:
            if self.policies[policy.name].place is not policy.place:
                self.errors.add(policy.place, "duplicate name " + policy.name)
            for line in policy.lines:
                unknown = self.unknown_in_line(line)
                if unknown != "":
                    self.errors.add(line.place, "unknown name " + unknown)

    def unknown_in_line(self, line: RuleLine) -> str:
        if line.use != "":
            return "" if line.use in self.policies else line.use
        unknown = self.addresses.unknown(line.sources)
        if unknown == "":
            unknown = self.addresses.unknown(line.targets)
        if unknown == "":
            unknown = self.services.unknown(line.services)
        return unknown

    # -------------------------------------------------------------- stage 3

    def check_circles(self) -> None:
        for group in [self.addresses, self.services]:
            links = group.links()
            for definition in group.definitions:
                if definition.name in reachable(links, links[definition.name]):
                    self.errors.add(definition.place, "circular name " + definition.name)
        links = self.policy_links()
        for policy in self.policy_set.policies:
            if policy.name in reachable(links, links[policy.name]):
                self.errors.add(policy.place, "circular name " + policy.name)

    # -------------------------------------------------------------- stage 4

    def check_empty_sets(self) -> None:
        for group in [self.addresses, self.services]:
            for definition in group.definitions:
                if len(group.set_of_name(definition.name)) == 0:
                    self.errors.add(definition.place, "empty set")
        for policy in self.policy_set.policies:
            for line in policy.lines:
                if line.use != "":
                    continue
                if (len(self.addresses.set_of(line.sources)) == 0
                        or len(self.addresses.set_of(line.targets)) == 0
                        or len(self.services.set_of(line.services)) == 0):
                    self.errors.add(line.place, "empty set")

    # ---------------------------------------------------------- unused names

    def used_names(self, policy: str) -> dict[str, set[str]]:
        """For each group, the names that a policy uses, directly or through others."""
        policies = reachable(self.policy_links(), [policy])
        addresses: list[str] = []
        services: list[str] = []
        for name in policies:
            for line in self.policies[name].lines:
                addresses += names_in(line.sources) + names_in(line.targets)
                services += names_in(line.services)
        return {ADDRESS: reachable(self.addresses.links(), addresses),
                SERVICE: reachable(self.services.links(), services),
                POLICY: policies}
