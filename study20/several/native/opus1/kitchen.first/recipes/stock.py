"""Amounts of many items: a pantry, or everything that recipes need."""

from fractions import Fraction

from recipes.amounts import KINDS, Amount, Ingredient


class Stock:
    """Adds up amounts per entry, an entry being an item with one kind."""

    def __init__(self) -> None:
        # The keys are the item and the position of the kind in KINDS, so
        # that their order is the order in which entries are printed.
        self.amounts: dict[tuple[str, int], Fraction] = {}

    def add(self, ingredient: Ingredient) -> None:
        self._change(ingredient.item, KINDS.index(ingredient.amount.kind), ingredient.amount.value)

    def add_times(self, other: "Stock", factor: Fraction) -> None:
        """Adds all entries of another stock, multiplied by factor."""
        for (item, kind), value in other.amounts.items():
            self._change(item, kind, value * factor)

    def missing_for(self, needed: "Stock") -> "Stock":
        """What is needed but not here."""
        missing = Stock()
        for (item, kind), value in needed.amounts.items():
            lacking = value - self.amounts.get((item, kind), Fraction(0, 1))
            if lacking > 0:
                missing.amounts[(item, kind)] = lacking
        return missing

    def amount_of(self, item: str, kind: str) -> Amount:
        return Amount(kind, self.amounts.get((item, KINDS.index(kind)), Fraction(0, 1)))

    def entries(self) -> list[Ingredient]:
        """The entries with something in them, sorted by item and kind."""
        result: list[Ingredient] = []
        for item, kind in sorted(self.amounts.keys()):
            value = self.amounts[(item, kind)]
            if value > 0:
                result.append(Ingredient(Amount(KINDS[kind], value), item))
        return result

    def _change(self, item: str, kind: int, value: Fraction) -> None:
        self.amounts[(item, kind)] = self.amounts.get((item, kind), Fraction(0, 1)) + value
