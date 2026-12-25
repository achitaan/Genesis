"""Quantities by entry: an item together with a kind of measure.

An entry is written as the item, a tab and the kind, so that the order of
these texts is the order of the entries.
"""
from fractions import Fraction


def entry_key(item: str, kind: int) -> str:
    return item.lower() + "\t" + str(kind)


def item_of(key: str) -> str:
    return key.split("\t")[0]


def kind_of(key: str) -> int:
    return int(key.split("\t")[1])


def add_to(totals: dict[str, Fraction], key: str, value: Fraction) -> None:
    totals[key] = totals.get(key, Fraction(0)) + value
