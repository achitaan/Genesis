"""The recipe book: its model and its parser."""
from kitchenlib import amounts
from kitchenlib import words
from kitchenlib.errors import file_error
from kitchenlib.source import read_lines


class Use:
    """An ingredient line."""

    def __init__(self, amount, item):
        self.amount = amount
        self.item = item


class With:
    """Servings of another recipe."""

    def __init__(self, servings, name):
        self.servings = servings
        self.name = name
        self.key = name.lower()


class Recipe:
    def __init__(self, name, line):
        self.name = name
        self.key = name.lower()
        self.line = line
        self.serves = 0
        self.tags = []
        self.has_tags = False
        self.uses = []
        self.withs = []
        # ("use", index) and ("with", index) in the order of the book.
        self.order = []
        self.steps = []


class Book:
    def __init__(self):
        self.recipes = []
        self.by_key = {}

    def add(self, recipe):
        self.recipes.append(recipe)
        self.by_key[recipe.key] = recipe

    def sorted_recipes(self):
        keys = sorted(self.by_key.keys())
        return [self.by_key[key] for key in keys]


def parse_tags(text):
    tags = []
    for piece in text.split(","):
        tag = piece.strip()
        if not words.is_tag(tag) or tag in tags:
            return None
        tags.append(tag)
    return tags


def read_serves(recipe, rest):
    value = words.parse_whole(rest)
    if value is None or recipe.serves != 0:
        return False
    recipe.serves = value
    return True


def read_tags(recipe, rest):
    tags = parse_tags(rest)
    if tags is None or recipe.has_tags:
        return False
    recipe.tags = tags
    recipe.has_tags = True
    return True


def read_use(recipe, rest):
    found = amounts.parse_amount_item(rest.split(" "))
    if found is None:
        return False
    recipe.order.append(("use", len(recipe.uses)))
    recipe.uses.append(Use(found[0], found[1]))
    return True


def read_with(recipe, rest):
    parts = rest.split(" ")
    number = words.take_number(parts)
    if number is None:
        return False
    name = " ".join(parts[number[1]:])
    if not words.is_name(name):
        return False
    recipe.order.append(("with", len(recipe.withs)))
    recipe.withs.append(With(number[0], name))
    return True


def read_body_line(recipe, keyword, rest):
    """Add one line to a recipe; False if the line is wrong."""
    if rest == "":
        return False
    if keyword == "serves":
        return read_serves(recipe, rest)
    if keyword == "tags":
        return read_tags(recipe, rest)
    if keyword == "use":
        return read_use(recipe, rest)
    if keyword == "with":
        return read_with(recipe, rest)
    if keyword == "step":
        recipe.steps.append(rest)
        return True
    return False


def load_book(path):
    book = Book()
    current = None
    for number, line in read_lines(path):
        pieces = line.split(" ", 1)
        keyword = pieces[0]
        rest = pieces[1] if len(pieces) > 1 else ""
        if current is None:
            if keyword != "recipe" or not words.is_name(rest) or rest.lower() in book.by_key:
                raise file_error(path, number)
            current = Recipe(rest, number)
        elif line == "end":
            if current.serves == 0 or len(current.order) == 0:
                raise file_error(path, number)
            book.add(current)
            current = None
        elif not read_body_line(current, keyword, rest):
            raise file_error(path, number)
    if current is not None:
        raise file_error(path, current.line)
    return book
