"""Stages 2 to 4, and what the names stand for once all is right."""

from graph import dependency_order, reachable
from intervals import normalize, subtract
from items import Item
from model import Definition, Rule, Sources


class Checked:
    """A rule with the sets it contains."""

    def __init__(self, rule: Rule):
        self.rule = rule
        self.sources: list[tuple[int, int]] = []
        self.targets: list[tuple[int, int]] = []
        self.services: list[tuple[int, int]] = []


class Meaning:
    def __init__(self):
        self.addresses: dict[str, Definition] = {}
        self.services: dict[str, Definition] = {}
        self.policies: dict[str, Definition] = {}
        self.address_sets: dict[str, list[tuple[int, int]]] = {}
        self.service_sets: dict[str, list[tuple[int, int]]] = {}
        # The numbered rules of each policy, as indexes into checked.
        self.expanded: dict[str, list[int]] = {}
        self.checked: list[Checked] = []
        self.rule_lines = 0

    def group(self, name: str) -> dict[str, Definition]:
        if name == "address":
            return self.addresses
        if name == "service":
            return self.services
        return self.policies


def names_of(items: list[Item]) -> list[str]:
    return [item.name for item in items if item.name != ""]


def unknown_name(items: list[Item], known: dict[str, Definition]) -> str:
    for item in items:
        if item.name != "" and item.name not in known:
            return item.name
    return ""


def check_names(sources: Sources, meaning: Meaning) -> None:
    """Stage 2: duplicate and unknown names."""
    for definition in sources.definitions:
        group = meaning.group(definition.group)
        if definition.name in group:
            sources.error(definition.place, "duplicate name " + definition.name)
        else:
            group[definition.name] = definition
    for definition in sources.definitions:
        if definition.group != "policy":
            name = unknown_name(definition.items, meaning.group(definition.group))
            if name != "":
                sources.error(definition.place, "unknown name " + name)
    for policy, rule in sources.policy_lines:
        name = ""
        if rule.used != "":
            if rule.used not in meaning.policies:
                name = rule.used
        else:
            name = unknown_name(rule.sources, meaning.addresses)
            if name == "":
                name = unknown_name(rule.targets, meaning.addresses)
            if name == "":
                name = unknown_name(rule.services, meaning.services)
        if name != "":
            sources.error(rule.place, "unknown name " + name)


def name_edges(group: dict[str, Definition]) -> dict[str, list[str]]:
    edges: dict[str, list[str]] = {}
    for name in group:
        definition = group[name]
        if definition.group == "policy":
            edges[name] = [line.used for line in definition.lines if line.used != ""]
        else:
            edges[name] = names_of(definition.items)
    return edges


def check_circles(sources: Sources, meaning: Meaning) -> None:
    """Stage 3."""
    for group in [meaning.addresses, meaning.services, meaning.policies]:
        edges = name_edges(group)
        for name in edges:
            if name in reachable(edges[name], edges):
                sources.error(group[name].place, "circular name " + name)


def item_set(items: list[Item],
             known: dict[str, list[tuple[int, int]]]) -> list[tuple[int, int]]:
    kept: list[tuple[int, int]] = []
    removed: list[tuple[int, int]] = []
    for item in items:
        ranges: list[tuple[int, int]] = []
        if item.name != "":
            ranges = known[item.name]
        else:
            ranges = [(item.low, item.high)]
        if item.negated:
            removed.extend(ranges)
        else:
            kept.extend(ranges)
    return subtract(normalize(kept), normalize(removed))


def define_sets(sources: Sources, group: dict[str, Definition],
                sets: dict[str, list[tuple[int, int]]]) -> None:
    for name in dependency_order(name_edges(group)):
        sets[name] = item_set(group[name].items, sets)
        if len(sets[name]) == 0:
            sources.error(group[name].place, "empty set")


def check_sets(sources: Sources, meaning: Meaning) -> None:
    """Stage 4, which also works out the sets of every rule."""
    define_sets(sources, meaning.addresses, meaning.address_sets)
    define_sets(sources, meaning.services, meaning.service_sets)
    for policy, rule in sources.policy_lines:
        if rule.used != "":
            continue
        checked = Checked(rule)
        checked.sources = item_set(rule.sources, meaning.address_sets)
        checked.targets = item_set(rule.targets, meaning.address_sets)
        checked.services = item_set(rule.services, meaning.service_sets)
        if min(len(checked.sources), len(checked.targets), len(checked.services)) == 0:
            sources.error(rule.place, "empty set")
        meaning.checked.append(checked)
        meaning.rule_lines += 1


def expand_policies(meaning: Meaning) -> None:
    """Puts the rules of used policies in place of the use lines."""
    index_of: dict[tuple[int, int], int] = {}
    for index in range(len(meaning.checked)):
        index_of[meaning.checked[index].rule.place.key()] = index
    for name in dependency_order(name_edges(meaning.policies)):
        numbers: list[int] = []
        for line in meaning.policies[name].lines:
            if line.used != "":
                numbers.extend(meaning.expanded[line.used])
            else:
                numbers.append(index_of[line.place.key()])
        meaning.expanded[name] = numbers


def check_sources(sources: Sources) -> Meaning:
    """Goes through the stages; errors are left in sources."""
    meaning = Meaning()
    if len(sources.errors) > 0:
        return meaning
    check_names(sources, meaning)
    if len(sources.errors) > 0:
        return meaning
    check_circles(sources, meaning)
    if len(sources.errors) > 0:
        return meaning
    check_sets(sources, meaning)
    if len(sources.errors) == 0:
        expand_policies(meaning)
    return meaning
