"""The recipe language."""
from ..amounts import parse_whole, split_amount, split_number
from ..book import Book
from ..errors import FileError
from ..model import Recipe, Use, With
from ..text import is_name, is_tag, key
from .lines import read_lines


class _Wrong(Exception):
    pass


def _require(condition):
    if not condition:
        raise _Wrong


def _serves(recipe, rest):
    _require(not recipe.serves)
    recipe.serves = parse_whole(rest)
    _require(recipe.serves)


def _tags(recipe, rest):
    _require(not recipe.tags)
    tags = [tag.strip() for tag in rest.split(",")]
    _require(all(is_tag(tag) for tag in tags))
    _require(len(set(tags)) == len(tags))
    recipe.tags = tags


def _use(recipe, rest):
    amount = split_amount(rest.split(" "))
    _require(amount)
    kind, value, words = amount
    item = " ".join(words)
    _require(is_name(item))
    recipe.ingredients.append(Use(key(item), kind, value))


def _with(recipe, rest):
    number = split_number(rest.split(" "))
    _require(number)
    servings, words = number
    name = " ".join(words)
    _require(is_name(name))
    recipe.ingredients.append(With(servings, name))


def _step(recipe, rest):
    _require(rest)
    recipe.steps.append(rest)


_KEYWORDS = {"serves": _serves, "tags": _tags, "use": _use, "with": _with,
             "step": _step}


def read_book(path):
    recipes = []
    names = set()
    current = None
    start = 0
    for number, line in read_lines(path):
        word, _, rest = line.partition(" ")
        try:
            if current is None:
                _require(word == "recipe" and is_name(rest))
                _require(key(rest) not in names)
                names.add(key(rest))
                current, start = Recipe(rest), number
            elif line == "end":
                _require(current.serves and current.ingredients)
                recipes.append(current)
                current = None
            else:
                _require(word in _KEYWORDS)
                _KEYWORDS[word](current, rest)
        except _Wrong:
            raise FileError(path, number)
    if current is not None:
        raise FileError(path, start)
    return Book(recipes)
