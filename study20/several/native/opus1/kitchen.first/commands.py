"""Carries out the commands."""

from fractions import Fraction

from commandline import RecipeChoice, Request
from errors import CommandError, UsageError
from recipes.amounts import Ingredient, format_amount, format_ingredient
from recipes.book import Book
from recipes.stock import Stock
from reports.pantry import pantry_report
from reports.recipe import recipe_report
from reports.shopping import Order, make_sections, shopping_report
from storage.aislesfile import Aisles, read_aisles
from storage.bookfile import read_book
from storage.pantryfile import read_pantry, write_pantry
from storage.textfile import write_text


class Result:
    """What goes to stdout, and the exit status."""

    def __init__(self, output: str, status: int) -> None:
        self.output = output
        self.status = status


def run(request: Request) -> Result:
    if request.command == "list":
        return run_list(request)
    if request.command == "show":
        return run_show(request)
    if request.command == "shop":
        return run_shop(request)
    if request.command == "cook":
        return run_cook(request)
    if request.command == "ready":
        return run_ready(request)
    if request.command == "add":
        return run_add(request)
    if request.command == "pantry":
        entries = read_pantry(request.pantry).entries()
        return Result(pantry_report(entries, request.format), 0)
    return run_check(request)


def lines_result(lines: list[str], status: int) -> Result:
    return Result("".join([line + "\n" for line in lines]), status)


def run_list(request: Request) -> Result:
    lines: list[str] = []
    for recipe in read_book(request.book).sorted_recipes():
        if request.tag != "" and request.tag not in recipe.tags:
            continue
        line = f"{recipe.name} ({recipe.serves})"
        if recipe.tags:
            line += ": " + ", ".join(recipe.tags)
        lines.append(line)
    return lines_result(lines, 0)


def run_show(request: Request) -> Result:
    order = find_order(read_book(request.book), request.choices[0])
    return Result(recipe_report(order.recipe, order.servings, request.format), 0)


def run_shop(request: Request) -> Result:
    book = read_book(request.book)
    pantry = Stock() if request.all else read_pantry(request.pantry)
    aisles: Aisles | None = None
    if request.aisles != "":
        aisles = read_aisles(request.aisles)
    needs = book.needs_per_serving()
    orders = find_orders(book, request.choices, needs)
    entries = pantry.missing_for(total_needs(orders, needs)).entries()
    report = shopping_report(orders, make_sections(entries, aisles), request.format)
    if request.out == "":
        return Result(report, 0)
    write_text(request.out, report)
    return Result(f"wrote {request.out} ({len(entries)} items)\n", 0)


def run_cook(request: Request) -> Result:
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    needs = book.needs_per_serving()
    orders = find_orders(book, request.choices, needs)
    total = total_needs(orders, needs)
    missing = pantry.missing_for(total).entries()
    if missing:
        return lines_result(["missing " + format_ingredient(entry) for entry in missing], 4)
    pantry.add_times(total, Fraction(-1, 1))
    write_pantry(request.pantry, pantry)
    return lines_result(["cooked " + order.describe() for order in orders], 0)


def run_ready(request: Request) -> Result:
    book = read_book(request.book)
    pantry = read_pantry(request.pantry)
    needs = book.needs_per_serving()
    lines: list[str] = []
    for recipe in book.sorted_recipes():
        if recipe.key() not in needs:
            lines.append("bad " + recipe.name)
            continue
        total = total_needs([Order(recipe, recipe.serves)], needs)
        missing = len(pantry.missing_for(total).entries())
        if missing > 0:
            lines.append(f"no {recipe.name} ({missing} missing)")
        else:
            lines.append("yes " + recipe.name)
    return lines_result(lines, 0)


def run_add(request: Request) -> Result:
    amount = request.amount
    if amount is None:
        raise UsageError("an amount is missing")
    pantry = read_pantry(request.pantry)
    pantry.add(Ingredient(amount, request.item))
    write_pantry(request.pantry, pantry)
    new_amount = pantry.amount_of(request.item, amount.kind)
    return Result(f"{request.item}: {format_amount(new_amount)}\n", 0)


def run_check(request: Request) -> Result:
    book = read_book(request.book)
    faults = book.faults()
    if faults:
        return lines_result(faults, 1)
    return Result(f"ok, {len(book.recipes)} recipes\n", 0)


def find_order(book: Book, choice: RecipeChoice) -> Order:
    if not book.has(choice.name):
        raise CommandError("unknown recipe " + choice.name)
    recipe = book.get(choice.name)
    return Order(recipe, choice.servings if choice.servings > 0 else recipe.serves)


def find_orders(book: Book, choices: list[RecipeChoice], needs: dict[str, Stock]) -> list[Order]:
    """The recipes to buy for or to cook, none of which may be bad."""
    orders: list[Order] = []
    for choice in choices:
        order = find_order(book, choice)
        if order.recipe.key() not in needs:
            raise CommandError("bad recipe " + order.recipe.name)
        orders.append(order)
    return orders


def total_needs(orders: list[Order], needs: dict[str, Stock]) -> Stock:
    total = Stock()
    for order in orders:
        total.add_times(needs[order.recipe.key()], Fraction(order.servings, 1))
    return total
