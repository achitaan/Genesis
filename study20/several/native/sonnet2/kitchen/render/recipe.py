"""The three forms of `show`."""
from fractions import Fraction

from data.amounts import format_amount, format_number
from data.book import Recipe
from render.json_text import block, string, strings


def ingredient_lines(recipe: Recipe, servings: int) -> list[str]:
    factor = Fraction(servings, recipe.serves)
    lines: list[str] = []
    for ingredient in recipe.ingredients:
        value = ingredient.value * factor
        if ingredient.is_recipe:
            lines.append(format_number(value) + " servings of " + ingredient.name)
        else:
            amount = format_amount(value, ingredient.kind)
            lines.append(amount + " " + ingredient.name.lower())
    return lines


def numbered(steps: list[str]) -> list[str]:
    return [str(index + 1) + ". " + steps[index] for index in range(len(steps))]


def show_text(recipe: Recipe, servings: int) -> str:
    lines = [recipe.name + " (serves " + str(servings) + ")"]
    if len(recipe.tags) > 0:
        lines.append("tags: " + ", ".join(recipe.tags))
    lines.append("")
    lines.append("Ingredients")
    for line in ingredient_lines(recipe, servings):
        lines.append("- " + line)
    if len(recipe.steps) > 0:
        lines.append("")
        lines.append("Steps")
        lines += numbered(recipe.steps)
    return "".join([line + "\n" for line in lines])


def show_markdown(recipe: Recipe, servings: int) -> str:
    parts = ["# " + recipe.name, "Serves " + str(servings), "## Ingredients"]
    parts.append("\n".join(["- " + line for line in ingredient_lines(recipe, servings)]))
    if len(recipe.steps) > 0:
        parts.append("## Steps")
        parts.append("\n".join(numbered(recipe.steps)))
    if len(recipe.tags) > 0:
        parts.append("Tags: " + " ".join(["`" + tag + "`" for tag in recipe.tags]))
    return "\n\n".join(parts) + "\n"


def show_json(recipe: Recipe, servings: int) -> str:
    members = [
        '"name": ' + string(recipe.name),
        '"serves": ' + str(servings),
        '"tags": ' + strings(recipe.tags, "  "),
        '"ingredients": ' + strings(ingredient_lines(recipe, servings), "  "),
        '"steps": ' + strings(recipe.steps, "  "),
    ]
    return block("{", "}", members, "") + "\n"
