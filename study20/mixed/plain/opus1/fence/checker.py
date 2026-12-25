"""Checks what has been read: the second to fourth stage of errors.

After the last stage all definitions and rules know their sets."""
import intervals
from errors import ErrorList
from model import Definition, Policy, reachable, used_names


def check(source):
    """Raise ContentError with the errors of the first stage that has any."""
    for stage in (check_names, check_circles, check_sets):
        errors = ErrorList()
        stage(source, errors)
        errors.finish()


def check_names(source, errors):
    for item in source.named:
        if not source.index_name(item):
            errors.add(item.place, f"duplicate name {item.name}")
    for item in source.named:
        for line in item.entries if isinstance(item, Policy) else [item]:
            for group, name in used_names(line):
                if source.find(group, name) is None:
                    errors.add(line.place, f"unknown name {name}")


def check_circles(source, errors):
    for item in source.named:
        if (item.group, item.name) in reachable(item, source):
            errors.add(item.place, f"circular name {item.name}")


def check_sets(source, errors):
    for item in source.named:
        if isinstance(item, Definition) and not find_numbers(item, source):
            errors.add(item.place, "empty set")
    for rule in source.rules:
        rule.sets = tuple(list_numbers(group, items, source)
                          for group, items in rule.item_lists)
        if not all(rule.sets):
            errors.add(rule.place, "empty set")


def find_numbers(definition, source):
    if definition.numbers is None:
        definition.numbers = list_numbers(definition.group, definition.items,
                                          source)
    return definition.numbers


def list_numbers(group, items, source):
    """The set that a list of items stands for."""
    included, excluded = [], []
    for item in items:
        ranges = (find_numbers(source.find(group, item.name), source)
                  if item.name is not None else [item.range])
        (excluded if item.negated else included).extend(ranges)
    return intervals.difference(intervals.union(included),
                                intervals.union(excluded))
