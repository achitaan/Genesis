"""Looking up the recipes named on the command line."""
from ..errors import NotPossible


def select(book, requests, reject_bad=False):
    """[(recipe, servings)] for the requests, or NotPossible."""
    chosen = []
    for name, servings in requests:
        recipe = book.find(name)
        if recipe is None:
            raise NotPossible("unknown recipe " + name)
        if reject_bad and book.is_bad(recipe):
            raise NotPossible("bad recipe " + recipe.name)
        chosen.append((recipe, servings or recipe.serves))
    return chosen
