"""Expanding recipes into ingredients, finding faults, sorting by aisle."""

from fractions import Fraction

from amounts import KINDS, BadAmount, entry_order, parse_name
from book import Use, With
from errors import IMPOSSIBLE, Stop, broken
from textfiles import read_lines

OTHER = "Other"


def _reach(book, recipe):
    """Every recipe reached through `with` lines, None standing for unknown."""
    found, waiting = [], [recipe]
    while waiting:
        for part in waiting.pop().parts:
            if isinstance(part, With):
                other = book.find(part.name)
                if other not in found:
                    found.append(other)
                    if other is not None:
                        waiting.append(other)
    return found


def contains_itself(book, recipe):
    return recipe in _reach(book, recipe)


def is_bad(book, recipe):
    reached = _reach(book, recipe)
    if None in reached or recipe in reached:
        return True
    return any(contains_itself(book, other) for other in reached)


def choose(book, orders):
    """Turn (name, servings or None) into (recipe, servings), all of them good."""
    chosen = []
    for name, servings in orders:
        recipe = book.find(name)
        if recipe is None:
            raise Stop(IMPOSSIBLE, [f"unknown recipe {name}"])
        if is_bad(book, recipe):
            raise Stop(IMPOSSIBLE, [f"bad recipe {recipe.name}"])
        chosen.append((recipe, servings or recipe.serves))
    return chosen


def ingredients(book, chosen):
    """Total amounts by (item, kind) for all chosen recipes."""
    total = {}

    def collect(recipe, servings):
        factor = Fraction(servings) / recipe.serves
        for part in recipe.parts:
            if isinstance(part, Use):
                key = part.item, part.kind
                total[key] = total.get(key, 0) + part.amount * factor
            else:
                collect(book.find(part.name), part.servings * factor)

    for recipe, servings in chosen:
        collect(recipe, servings)
    return total


def faults(book):
    lines, kinds = [], {}
    for recipe in book.in_file_order():
        for part in recipe.parts:
            if isinstance(part, Use):
                kinds.setdefault(part.item, set()).add(part.kind)
            elif book.find(part.name) is None:
                lines.append(f"{recipe.name}: unknown recipe {part.name}")
        if contains_itself(book, recipe):
            lines.append(f"{recipe.name}: contains itself")
    for item in sorted(kinds):
        if len(kinds[item]) > 1:
            used = [kind for kind in KINDS if kind in kinds[item]]
            lines.append(f"{item}: measured by {' and '.join(used)}")
    return lines


def read_aisles(path):
    """Return [(aisle, set of items)] in file order."""
    aisles, seen = [], set()
    for number, line in read_lines(path):
        name, colon, rest = line.partition(":")
        try:
            name = parse_name(name.strip())
            items = [parse_name(item.strip()).lower() for item in rest.split(",")]
        except BadAmount:
            raise broken(path, number)
        names = {aisle.lower() for aisle, _ in aisles} | {OTHER.lower()}
        if name.lower() in names or len(set(items)) != len(items) or seen & set(items):
            raise broken(path, number)
        aisles.append((name, set(items)))
        seen |= set(items)
    return aisles


def group(needed, aisles):
    """Split amounts into [(aisle, entries)]; without aisles one group, None."""
    entries = [(item, kind, needed[item, kind]) for item, kind in sorted(needed, key=entry_order)]
    if aisles is None:
        return [(None, entries)] if entries else []
    known = set().union(*(items for _, items in aisles))
    groups = [(name, [e for e in entries if e[0] in items]) for name, items in aisles]
    groups.append((OTHER, [e for e in entries if e[0] not in known]))
    return [(name, chosen) for name, chosen in groups if chosen]
