"""Exact amounts of items, such as a pantry or what a recipe needs."""

from fractions import Fraction

from measures.amounts import Amount, Entry


class Stock:
    def __init__(self):
        self._quantities = {}  # Entry -> quantity, always more than 0

    def __len__(self):
        return len(self._quantities)

    def add(self, item, amount):
        entry = Entry(item, amount.kind)
        self._quantities[entry] = self._quantities.get(entry, Fraction(0)) + amount.quantity

    def add_all(self, other, factor):
        """Add everything of another stock, multiplied by a factor."""
        for item, amount in other.items():
            self.add(item, amount.times(factor))

    def without(self, other):
        """What remains of this stock after the other one is taken from it."""
        rest = Stock()
        for entry, quantity in self._quantities.items():
            remaining = quantity - other._quantities.get(entry, 0)
            if remaining > 0:
                rest._quantities[entry] = remaining
        return rest

    def amount(self, item, kind):
        return Amount(self._quantities[Entry(item, kind)], kind)

    def items(self):
        """Pairs of an item and an amount, sorted by item and kind."""
        return [(entry.item, Amount(quantity, entry.kind)) for entry, quantity in sorted(self._quantities.items())]
