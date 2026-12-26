"""One recipe for a number of servings."""
from ..amounts import Ingredient, format_entry, round_number
from . import as_json, lines, parts


def _ingredient_texts(recipe, servings):
    texts = []
    for ingredient in recipe.ingredients:
        if isinstance(ingredient, Ingredient):
            quantity = ingredient.amount.quantity * servings / recipe.serves
            texts.append(format_entry(ingredient.entry, quantity))
        else:
            count = ingredient.servings * servings / recipe.serves
            texts.append(f"{round_number(count)} servings of {ingredient.name}")
    return texts


def _numbered(steps):
    return [f"{number}. {step}" for number, step in enumerate(steps, 1)]


def text(recipe, servings):
    out = [f"{recipe.name} (serves {servings})"]
    if recipe.tags:
        out.append(f"tags: {', '.join(recipe.tags)}")
    out += ["", "Ingredients"]
    out += [f"- {entry}" for entry in _ingredient_texts(recipe, servings)]
    if recipe.steps:
        out += ["", "Steps", *_numbered(recipe.steps)]
    return lines(out)


def markdown(recipe, servings):
    blocks = [
        [f"# {recipe.name}"],
        [f"Serves {servings}"],
        ["## Ingredients"],
        [f"- {entry}" for entry in _ingredient_texts(recipe, servings)],
    ]
    if recipe.steps:
        blocks += [["## Steps"], _numbered(recipe.steps)]
    if recipe.tags:
        blocks.append(["Tags: " + " ".join(f"`{tag}`" for tag in recipe.tags)])
    return parts(blocks)


def json_object(recipe, servings):
    return as_json({
        "name": recipe.name,
        "serves": servings,
        "tags": recipe.tags,
        "ingredients": _ingredient_texts(recipe, servings),
        "steps": recipe.steps,
    })


FORMATS = {"text": text, "markdown": markdown, "json": json_object}
