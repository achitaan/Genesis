"""The file with the recipes."""

from fractions import Fraction

from errors import FileFormatError
from recipes.amounts import parse_ingredient
from recipes.book import Book, Part, Recipe
from recipes.words import is_name, is_tag, number_length, parse_number, parse_whole
from storage.textfile import read_lines


def read_book(path: str) -> Book:
    lines = read_lines(path)
    if lines is None:
        raise FileFormatError(path, 0)
    book = Book()
    current: Recipe | None = None
    start = 0
    for line in lines:
        keyword, rest = split_keyword(line.text)
        if current is None:
            if keyword != "recipe" or not is_name(rest) or book.has(rest):
                raise FileFormatError(path, line.number)
            current = Recipe(rest)
            start = line.number
        elif line.text == "end":
            if current.serves == 0 or not current.parts:
                raise FileFormatError(path, line.number)
            book.add(current)
            current = None
        elif not read_recipe_line(current, keyword, rest):
            raise FileFormatError(path, line.number)
    if current is not None:
        raise FileFormatError(path, start)
    return book


def split_keyword(text: str) -> tuple[str, str]:
    space = text.find(" ")
    if space < 0:
        return text, ""
    return text[:space], text[space + 1:]


def read_recipe_line(recipe: Recipe, keyword: str, rest: str) -> bool:
    """Takes a line inside a recipe over; False if it is wrong."""
    if keyword == "serves":
        return read_serves(recipe, rest)
    if keyword == "tags":
        return read_tags(recipe, rest)
    if keyword == "use":
        return read_use(recipe, rest)
    if keyword == "with":
        return read_with(recipe, rest)
    if keyword == "step" and rest != "":
        recipe.steps.append(rest)
        return True
    return False


def read_serves(recipe: Recipe, rest: str) -> bool:
    servings = parse_whole(rest)
    if servings == 0 or recipe.serves != 0:
        return False
    recipe.serves = servings
    return True


def read_tags(recipe: Recipe, rest: str) -> bool:
    if recipe.tags:
        return False
    for piece in rest.split(","):
        tag = piece.strip()
        if not is_tag(tag) or tag in recipe.tags:
            return False
        recipe.tags.append(tag)
    return True


def read_use(recipe: Recipe, rest: str) -> bool:
    ingredient = parse_ingredient(rest)
    if ingredient is None:
        return False
    recipe.parts.append(Part(ingredient, Fraction(0, 1), ""))
    return True


def read_with(recipe: Recipe, rest: str) -> bool:
    words = rest.split(" ")
    length = number_length(words)
    servings = parse_number(words[:length])
    name = " ".join(words[length:])
    if servings <= 0 or not is_name(name):
        return False
    recipe.parts.append(Part(None, servings, name))
    return True
