"""Reports about recipes: one recipe, the list, and the faults of a book."""

from fractions import Fraction

from amounts import KINDS, format_entry, format_number
from files.book import Use
from reports.layout import join_parts, json_lines, title_with_servings


def recipe_lines(recipe, servings, form):
    ingredients = _ingredients(recipe, Fraction(servings, recipe.serves))
    return _FORMS[form](recipe, servings, ingredients)


def _ingredients(recipe, factor):
    return [
        format_entry(line.entry, line.value * factor)
        if isinstance(line, Use)
        else f"{format_number(line.servings * factor)} servings of {line.name}"
        for line in recipe.ingredients
    ]


def _dashes(texts):
    return [f"- {text}" for text in texts]


def _numbered(steps):
    return [f"{number}. {step}" for number, step in enumerate(steps, 1)]


def _text(recipe, servings, ingredients):
    head = [f"{recipe.name} (serves {servings})"]
    if recipe.tags:
        head.append("tags: " + ", ".join(recipe.tags))
    parts = [head, ["Ingredients", *_dashes(ingredients)]]
    if recipe.steps:
        parts.append(["Steps", *_numbered(recipe.steps)])
    return join_parts(parts)


def _markdown(recipe, servings, ingredients):
    parts = [
        [f"# {recipe.name}"],
        [f"Serves {servings}"],
        ["## Ingredients"],
        _dashes(ingredients),
    ]
    if recipe.steps:
        parts += [["## Steps"], _numbered(recipe.steps)]
    if recipe.tags:
        parts.append(["Tags: " + " ".join(f"`{tag}`" for tag in recipe.tags)])
    return join_parts(parts)


def _json(recipe, servings, ingredients):
    return json_lines({
        "name": recipe.name,
        "serves": servings,
        "tags": recipe.tags,
        "ingredients": ingredients,
        "steps": recipe.steps,
    })


_FORMS = {"text": _text, "markdown": _markdown, "json": _json}


def list_line(recipe):
    line = title_with_servings(recipe, recipe.serves)
    return f"{line}: {', '.join(recipe.tags)}" if recipe.tags else line


def fault_lines(book, planner):
    """The faults of the book; no lines if there are none."""
    lines = []
    kinds = {}
    for recipe in book.values():
        for part in recipe.parts():
            if part.key not in book:
                lines.append(f"{recipe.name}: unknown recipe {part.name}")
        if planner.contains_itself(recipe):
            lines.append(f"{recipe.name}: contains itself")
        for use in recipe.uses():
            kinds.setdefault(use.entry.item, set()).add(use.entry.kind)
    for item in sorted(kinds):
        if len(kinds[item]) > 1:
            names = " and ".join(kind for kind in KINDS if kind in kinds[item])
            lines.append(f"{item}: measured by {names}")
    return lines
