"""A recipe for a number of servings."""

from fractions import Fraction

from measures.amounts import show_number
from recipes.model import Use
from reports.layout import json_lines, markdown_lines


def _text(order):
    recipe = order.recipe
    lines = [f"{recipe.name} (serves {order.servings})"]
    if recipe.tags:
        lines.append(f"tags: {', '.join(recipe.tags)}")
    lines += ["", "Ingredients", *_bullets(order)]
    if recipe.steps:
        lines += ["", "Steps", *_numbered(recipe.steps)]
    return lines


def _markdown(order):
    recipe = order.recipe
    parts = [[f"# {recipe.name}"], [f"Serves {order.servings}"], ["## Ingredients"], _bullets(order)]
    if recipe.steps:
        parts += [["## Steps"], _numbered(recipe.steps)]
    if recipe.tags:
        parts.append(["Tags: " + " ".join(f"`{tag}`" for tag in recipe.tags)])
    return markdown_lines(parts)


def _json(order):
    recipe = order.recipe
    return json_lines(
        {
            "name": recipe.name,
            "serves": order.servings,
            "tags": recipe.tags,
            "ingredients": _ingredients(order),
            "steps": recipe.steps,
        }
    )


RECIPE_FORMATS = {"text": _text, "markdown": _markdown, "json": _json}


def _ingredients(order):
    factor = Fraction(order.servings, order.recipe.serves)
    return [_ingredient(ingredient, factor) for ingredient in order.recipe.ingredients]


def _ingredient(ingredient, factor):
    if isinstance(ingredient, Use):
        return f"{ingredient.amount.times(factor)} {ingredient.item}"
    return f"{show_number(ingredient.servings * factor)} servings of {ingredient.recipe_name}"


def _bullets(order):
    return [f"- {ingredient}" for ingredient in _ingredients(order)]


def _numbered(steps):
    return [f"{number}. {step}" for number, step in enumerate(steps, 1)]
