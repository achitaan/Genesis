"""The report of `show`."""

from fractions import Fraction

from recipes.book import Recipe
from reports.jsontext import json_list, json_object, json_string


def recipe_report(recipe: Recipe, servings: int, style: str) -> str:
    factor = Fraction(servings, recipe.serves)
    ingredients = [part.describe(factor) for part in recipe.parts]
    if style == "json":
        return as_json(recipe, servings, ingredients)
    if style == "markdown":
        return as_markdown(recipe, servings, ingredients)
    return as_text(recipe, servings, ingredients)


def numbered_steps(recipe: Recipe) -> list[str]:
    return [f"{number}. {step}" for number, step in enumerate(recipe.steps, 1)]


def as_text(recipe: Recipe, servings: int, ingredients: list[str]) -> str:
    lines = [f"{recipe.name} (serves {servings})"]
    if recipe.tags:
        lines.append("tags: " + ", ".join(recipe.tags))
    lines.append("")
    lines.append("Ingredients")
    lines.extend(["- " + ingredient for ingredient in ingredients])
    if recipe.steps:
        lines.append("")
        lines.append("Steps")
        lines.extend(numbered_steps(recipe))
    return "\n".join(lines) + "\n"


def as_markdown(recipe: Recipe, servings: int, ingredients: list[str]) -> str:
    parts = ["# " + recipe.name, f"Serves {servings}", "## Ingredients"]
    parts.append("\n".join(["- " + ingredient for ingredient in ingredients]))
    if recipe.steps:
        parts.append("## Steps")
        parts.append("\n".join(numbered_steps(recipe)))
    if recipe.tags:
        parts.append("Tags: " + " ".join(["`" + tag + "`" for tag in recipe.tags]))
    return "\n\n".join(parts) + "\n"


def as_json(recipe: Recipe, servings: int, ingredients: list[str]) -> str:
    return json_object([
        ("name", json_string(recipe.name)),
        ("serves", str(servings)),
        ("tags", json_list([json_string(tag) for tag in recipe.tags])),
        ("ingredients", json_list([json_string(ingredient) for ingredient in ingredients])),
        ("steps", json_list([json_string(step) for step in recipe.steps])),
    ]) + "\n"
