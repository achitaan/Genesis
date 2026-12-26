"""The book of recipes."""
from fractions import Fraction

from data.amounts import read_amount
from data.files import FileProblem, Line, read_lines
from data.words import is_name, is_tag, is_whole, read_number


class Ingredient:
    """A `use` line (item, kind) or a `with` line (recipe)."""

    def __init__(self, is_recipe: bool, value: Fraction, kind: int, name: str):
        self.is_recipe = is_recipe
        self.value = value
        self.kind = kind
        self.name = name


class Recipe:
    def __init__(self, name: str, line: int):
        self.name = name
        self.line = line
        self.serves = 0
        self.tags: list[str] = []
        self.has_tags = False
        self.ingredients: list[Ingredient] = []
        self.steps: list[str] = []


class Book:
    def __init__(self):
        self.recipes: list[Recipe] = []
        self.by_name: dict[str, Recipe] = {}

    def add(self, recipe: Recipe) -> None:
        self.recipes.append(recipe)
        self.by_name[recipe.name.lower()] = recipe

    def has(self, name: str) -> bool:
        return name.lower() in self.by_name

    def find(self, name: str) -> Recipe:
        return self.by_name[name.lower()]

    def sorted_recipes(self) -> list[Recipe]:
        return sorted(self.recipes, key=lambda recipe: recipe.name.lower())


def parse_tags(recipe: Recipe, rest: str) -> bool:
    if recipe.has_tags:
        return False
    recipe.has_tags = True
    for part in rest.split(","):
        tag = part.strip()
        if not is_tag(tag) or tag in recipe.tags:
            return False
        recipe.tags.append(tag)
    return True


def parse_use(recipe: Recipe, rest: str) -> bool:
    words = rest.split(" ")
    amount = read_amount(words)
    if amount.used == 0:
        return False
    item = " ".join(words[amount.used:])
    if not is_name(item):
        return False
    recipe.ingredients.append(Ingredient(False, amount.value, amount.kind, item))
    return True


def parse_with(recipe: Recipe, rest: str) -> bool:
    words = rest.split(" ")
    number = read_number(words)
    if number.used == 0:
        return False
    name = " ".join(words[number.used:])
    if not is_name(name):
        return False
    recipe.ingredients.append(Ingredient(True, number.value, 0, name))
    return True


def parse_inside(recipe: Recipe, text: str) -> bool:
    """One line of a recipe other than `end`; False if it is wrong."""
    space = text.find(" ")
    if space < 0:
        return False
    keyword = text[:space]
    rest = text[space + 1:]
    if keyword == "serves":
        if recipe.serves != 0 or not is_whole(rest):
            return False
        recipe.serves = int(rest)
        return True
    if keyword == "tags":
        return parse_tags(recipe, rest)
    if keyword == "use":
        return parse_use(recipe, rest)
    if keyword == "with":
        return parse_with(recipe, rest)
    if keyword == "step":
        recipe.steps.append(rest)
        return True
    return False


def load_book(path: str) -> Book:
    book = Book()
    current = Recipe("", 0)
    inside = False
    for line in read_lines(path):
        text = line.text
        fine = True
        if not inside:
            name = text[7:] if text.startswith("recipe ") else ""
            fine = is_name(name) and not book.has(name)
            if fine:
                current = Recipe(name, line.number)
                inside = True
        elif text == "end":
            fine = current.serves > 0 and len(current.ingredients) > 0
            if fine:
                book.add(current)
                inside = False
        else:
            fine = parse_inside(current, text)
        if not fine:
            raise FileProblem(path, line.number)
    if inside:
        raise FileProblem(path, current.line)
    return book
