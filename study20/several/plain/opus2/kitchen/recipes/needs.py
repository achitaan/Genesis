"""What recipes need, with everything that their parts need."""

from fractions import Fraction

from recipes.stock import Stock


class NeedsCalculator:
    """Works out needs of recipes that are not bad."""

    def __init__(self, book):
        self._book = book
        self._per_serving = {}  # recipe name -> Stock

    def total(self, orders):
        needed = Stock()
        for order in orders:
            needed.add_all(self._for_one_serving(order.recipe), order.servings)
        return needed

    def _for_one_serving(self, recipe):
        if recipe.name not in self._per_serving:
            needed = Stock()
            for use in recipe.uses:
                needed.add(use.item, use.amount.times(Fraction(1, recipe.serves)))
            for part in recipe.parts:
                needed.add_all(self._for_one_serving(self._book.find(part.recipe_name)), part.servings / recipe.serves)
            self._per_serving[recipe.name] = needed
        return self._per_serving[recipe.name]
