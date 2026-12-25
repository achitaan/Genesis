"""Quantities per entry, an entry being (item, kind)."""
from collections import defaultdict


def new_stock():
    return defaultdict(int)


def add(stock, other, factor=1):
    for entry, value in other.items():
        stock[entry] += value * factor


def entries(stock):
    """The entries with something in them, in the order they are printed."""
    return [(item, kind, value)
            for (item, kind), value in sorted(stock.items()) if value > 0]


def missing(needed, available):
    """What of needed is not covered by available."""
    result = new_stock()
    for entry, value in needed.items():
        short = value - available.get(entry, 0)
        if short > 0:
            result[entry] = short
    return result
