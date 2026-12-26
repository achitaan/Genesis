"""The formats of `show`."""

from fractions import Fraction

from amounts import show_amount, show_number
from formats.jsontext import json_list, json_object, json_text
from recipes import Ingredient, Portion


def _ingredient_text(ingredient: Ingredient, factor: Fraction) -> str:
    if ingredient.amount is None:
        servings = show_number(ingredient.servings * factor)
        return f"{servings} servings of {ingredient.name}"
    amount = show_amount(ingredient.amount.quantity * factor, ingredient.amount.kind)
    return f"{amount} {ingredient.name}"


def _ingredient_texts(portion: Portion) -> list[str]:
    factor = Fraction(portion.servings, portion.recipe.servings)
    return [_ingredient_text(other, factor) for other in portion.recipe.ingredients]


def _numbered_steps(portion: Portion) -> list[str]:
    return [f"{number}. {step}" for number, step in enumerate(portion.recipe.steps, 1)]


def _as_text(portion: Portion) -> list[str]:
    recipe = portion.recipe
    lines = [f"{recipe.name} (serves {portion.servings})"]
    if recipe.tags:
        lines.append(f"tags: {', '.join(recipe.tags)}")
    lines.extend(["", "Ingredients"])
    lines.extend([f"- {text}" for text in _ingredient_texts(portion)])
    if recipe.steps:
        lines.extend(["", "Steps"])
        lines.extend(_numbered_steps(portion))
    return lines


def _as_markdown(portion: Portion) -> list[str]:
    recipe = portion.recipe
    lines = [f"# {recipe.name}", "", f"Serves {portion.servings}", "", "## Ingredients", ""]
    lines.extend([f"- {text}" for text in _ingredient_texts(portion)])
    if recipe.steps:
        lines.extend(["", "## Steps", ""])
        lines.extend(_numbered_steps(portion))
    if recipe.tags:
        tags = " ".join([f"`{tag}`" for tag in recipe.tags])
        lines.extend(["", f"Tags: {tags}"])
    return lines


def _as_json(portion: Portion) -> str:
    recipe = portion.recipe
    return json_object(
        [
            ("name", json_text(recipe.name)),
            ("serves", str(portion.servings)),
            ("tags", json_list([json_text(tag) for tag in recipe.tags])),
            ("ingredients", json_list([json_text(text) for text in _ingredient_texts(portion)])),
            ("steps", json_list([json_text(step) for step in recipe.steps])),
        ]
    )


def format_recipe(portion: Portion, form: str) -> list[str]:
    if form == "json":
        return [_as_json(portion)]
    if form == "markdown":
        return _as_markdown(portion)
    return _as_text(portion)
