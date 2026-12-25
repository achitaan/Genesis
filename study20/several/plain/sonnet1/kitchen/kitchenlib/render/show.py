"""A single recipe."""
from fractions import Fraction

from ..amounts import format_entry, format_number
from ..model import Use
from . import join_parts, to_json, to_lines


def _ingredients(recipe, factor):
    for part in recipe.ingredients:
        if isinstance(part, Use):
            yield format_entry(part.item, part.kind, part.value * factor)
        else:
            yield "%s servings of %s" % (
                format_number(part.servings * factor), part.name)


def _numbered(steps):
    return ["%d. %s" % pair for pair in enumerate(steps, 1)]


def render(recipe, servings, style):
    factor = Fraction(servings, recipe.serves)
    ingredients = list(_ingredients(recipe, factor))
    if style == "json":
        return to_json({"name": recipe.name, "serves": servings,
                        "tags": recipe.tags, "ingredients": ingredients,
                        "steps": recipe.steps})
    bullets = ["- " + line for line in ingredients]
    if style == "markdown":
        parts = [["# " + recipe.name], ["Serves %d" % servings],
                 ["## Ingredients"], bullets]
        if recipe.steps:
            parts += [["## Steps"], _numbered(recipe.steps)]
        if recipe.tags:
            parts.append(
                ["Tags: " + " ".join("`%s`" % tag for tag in recipe.tags)])
        return join_parts(parts)
    lines = ["%s (serves %d)" % (recipe.name, servings)]
    if recipe.tags:
        lines.append("tags: " + ", ".join(recipe.tags))
    lines += ["", "Ingredients"] + bullets
    if recipe.steps:
        lines += ["", "Steps"] + _numbered(recipe.steps)
    return to_lines(lines)
