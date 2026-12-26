"""Reads the book of recipes."""

from fractions import Fraction

from amounts import parse_amount_and_item
from errors import FileError
from files.lines import read_lines
from recipes import Book, Ingredient, Recipe
from words import FormError, is_tag, parse_name, parse_whole_number, split_number


def parse_tags(text: str) -> list[str]:
    tags = [part.strip() for part in text.split(",")]
    if not all(is_tag(tag) for tag in tags) or len(set(tags)) != len(tags):
        raise FormError("wrong tags")
    return tags


def _read_recipe_line(recipe: Recipe, line: str) -> None:
    """Takes in a line between `recipe` and `end`."""
    keyword, _, rest = line.partition(" ")
    if keyword == "serves" and recipe.servings == 0:
        recipe.servings = parse_whole_number(rest)
    elif keyword == "tags" and not recipe.tags:
        recipe.tags = parse_tags(rest)
    elif keyword == "use":
        amount, item = parse_amount_and_item(rest)
        recipe.ingredients.append(Ingredient(amount, Fraction(0), item))
    elif keyword == "with":
        servings, name = split_number(rest)
        recipe.ingredients.append(Ingredient(None, servings, parse_name(name)))
    elif keyword == "step" and rest:
        recipe.steps.append(rest)
    else:
        raise FormError("not a line of a recipe")


def _start_recipe(book: Book, number: int, line: str) -> Recipe:
    keyword, _, rest = line.partition(" ")
    if keyword != "recipe":
        raise FormError("a line outside of recipes")
    recipe = Recipe(parse_name(rest), number)
    if book.find(recipe.name) is not None:
        raise FormError("a recipe given twice")
    return recipe


def _require_complete(recipe: Recipe) -> None:
    if recipe.servings == 0 or not recipe.ingredients:
        raise FormError("a recipe without servings or ingredients")


def load_book(path: str) -> Book:
    try:
        lines = read_lines(path)
    except OSError:
        raise FileError(path, 0)
    book = Book()
    current: Recipe | None = None
    for number, line in lines:
        try:
            if current is None:
                current = _start_recipe(book, number, line)
            elif line == "end":
                _require_complete(current)
                book.add(current)
                current = None
            else:
                _read_recipe_line(current, line)
        except FormError:
            raise FileError(path, number)
    if current is not None:
        raise FileError(path, current.line)
    return book
