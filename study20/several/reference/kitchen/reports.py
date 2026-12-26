"""The three output formats behind one interface."""

import json
from fractions import Fraction

from amounts import show_amount, show_number
from book import Use


def part_text(part, factor):
    if isinstance(part, Use):
        return f"{show_amount(part.kind, part.amount * factor)} {part.item}"
    return f"{show_number(part.servings * factor)} servings of {part.name}"


def entry_text(entry):
    item, kind, amount = entry
    return f"{show_amount(kind, amount)} {item}"


def order_text(chosen):
    return ", ".join(f"{recipe.name} ({servings})" for recipe, servings in chosen)


class TextReport:
    def recipe(self, recipe, servings):
        factor = Fraction(servings, recipe.serves)
        lines = [f"{recipe.name} (serves {servings})"]
        if recipe.tags:
            lines.append("tags: " + ", ".join(recipe.tags))
        lines += ["", "Ingredients"]
        lines += ["- " + part_text(part, factor) for part in recipe.parts]
        if recipe.steps:
            lines += ["", "Steps"]
            lines += [f"{n}. {step}" for n, step in enumerate(recipe.steps, 1)]
        return lines

    def shopping(self, chosen, groups):
        lines = ["Shopping list for " + order_text(chosen)]
        for aisle, entries in groups:
            if aisle:
                lines.append(aisle)
            lines += ["  " + entry_text(entry) for entry in entries]
        return lines if groups else lines + ["Nothing to buy"]

    def pantry(self, entries):
        return [entry_text(entry) for entry in entries] or ["The pantry is empty"]


class MarkdownReport:
    def recipe(self, recipe, servings):
        factor = Fraction(servings, recipe.serves)
        lines = [f"# {recipe.name}", "", f"Serves {servings}", "", "## Ingredients", ""]
        lines += ["- " + part_text(part, factor) for part in recipe.parts]
        if recipe.steps:
            lines += ["", "## Steps", ""]
            lines += [f"{n}. {step}" for n, step in enumerate(recipe.steps, 1)]
        if recipe.tags:
            lines += ["", "Tags: " + " ".join(f"`{tag}`" for tag in recipe.tags)]
        return lines

    def shopping(self, chosen, groups):
        lines = ["# Shopping list", "", "For " + order_text(chosen)]
        for aisle, entries in groups:
            lines += ["", f"## {aisle}"] if aisle else []
            lines += [""] + ["- [ ] " + entry_text(entry) for entry in entries]
        return lines if groups else lines + ["", "Nothing to buy"]

    def pantry(self, entries):
        items = ["- " + entry_text(entry) for entry in entries]
        return ["# Pantry", ""] + (items or ["The pantry is empty"])


class JsonReport:
    def _lines(self, data):
        return json.dumps(data, indent=2).split("\n")

    def _entry(self, entry):
        item, kind, amount = entry
        return {"item": item, "amount": show_amount(kind, amount)}

    def recipe(self, recipe, servings):
        factor = Fraction(servings, recipe.serves)
        return self._lines({
            "name": recipe.name,
            "serves": servings,
            "tags": recipe.tags or [],
            "ingredients": [part_text(part, factor) for part in recipe.parts],
            "steps": recipe.steps,
        })

    def shopping(self, chosen, groups):
        items = [{"aisle": aisle, **self._entry(e)} for aisle, found in groups for e in found]
        recipes = [{"name": recipe.name, "serves": servings} for recipe, servings in chosen]
        return self._lines({"recipes": recipes, "items": items})

    def pantry(self, entries):
        return self._lines([self._entry(entry) for entry in entries])


REPORTS = {"text": TextReport(), "markdown": MarkdownReport(), "json": JsonReport()}
