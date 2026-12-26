"""Keep the parts, recipes, purchases and sales of a workshop.

Commands are read from stdin, results are written to stdout.

  Part, Recipe, Supplier, Order, Sale   what the workshop knows
  Workshop      all of these together, with the rules for changing them
  make_plan     what must be made and bought for a number of pieces
  Interpreter   the commands, their errors and their output

Sums of money are whole hundredths.
"""

import re
import sys
from collections import Counter, deque


class CommandError(Exception):
    """A command cannot be done; the text is the message."""


def format_money(amount):
    sign = "-" if amount < 0 else ""
    whole, hundredths = divmod(abs(amount), 100)
    return f"{sign}{whole}.{hundredths:02}"


def divide_up(number, divisor):
    """The quotient rounded up."""
    return -(-number // divisor)


# ------------------------------------------------- what the workshop knows


class Lot:
    def __init__(self, day, count, value, source):
        self.day = day
        self.count = count
        self.value = value
        self.source = source


class Change:
    """One line in the history of a part."""

    def __init__(self, day, change, count, reason):
        self.day = day
        self.change = change
        self.count = count
        self.reason = reason


class Recipe:
    def __init__(self, gives, needs):
        self.gives = gives
        self.needs = needs  # part name -> count, in the order of the lines


class Part:
    def __init__(self, name, low):
        self.name = name
        self.low = low
        self.recipe = None
        self.lots = deque()  # the oldest first
        self.history = []
        self.count = 0
        self.value = 0

    def add(self, day, count, value, source):
        self.lots.append(Lot(day, count, value, source))
        self._change(day, count, value, source)

    def take(self, day, count, reason):
        """Take pieces, which must be there; returns their value."""
        value = 0
        missing = count
        while missing:
            lot = self.lots[0]
            if lot.count <= missing:
                missing -= lot.count
                value += lot.value
                self.lots.popleft()
            else:
                share = lot.value * missing // lot.count
                lot.count -= missing
                lot.value -= share
                value += share
                missing = 0
        self._change(day, -count, -value, reason)
        return value

    def _change(self, day, count, value, reason):
        self.count += count
        self.value += value
        self.history.append(Change(day, count, self.count, reason))


class Purchase:
    """A way to buy a number of pieces from a supplier."""

    def __init__(self, supplier, count, total):
        self.supplier = supplier
        self.count = count
        self.total = total

    def __str__(self):
        return (f"order {self.count} from {self.supplier.name} "
                f"for {format_money(self.total)}")


class Supplier:
    def __init__(self, name, days):
        self.name = name
        self.days = days
        self.offers = {}  # part name -> {least count: price}

    def total(self, part_name, count):
        """The price of so many pieces together, or None if not sold."""
        offers = self.offers.get(part_name, {})
        least = max((least for least in offers if least <= count), default=None)
        return None if least is None else count * offers[least]

    def best_purchase(self, part_name, count):
        """The cheapest way to buy at least `count` pieces, or None."""
        counts = [count] + [least for least in self.offers.get(part_name, {})
                            if least > count]
        totals = [(self.total(part_name, c), c) for c in counts]
        possible = [(total, c) for total, c in totals if total is not None]
        if not possible:
            return None
        total, best_count = min(possible)
        return Purchase(self, best_count, total)


class Order:
    ON_ITS_WAY = "is on its way"
    ARRIVED = "has arrived"
    CANCELLED = "is cancelled"

    def __init__(self, number, supplier, part, count, total, day):
        self.number = number
        self.supplier = supplier
        self.part = part
        self.count = count
        self.total = total
        self.day = day
        self.state = self.ON_ITS_WAY

    def __str__(self):
        return (f"order {self.number}: {self.count} {self.part.name} "
                f"from {self.supplier.name} for {format_money(self.total)}, "
                f"day {self.day}")


class Sale:
    def __init__(self, part_name, customer, count, income, cost):
        self.part_name = part_name
        self.customer = customer
        self.count = count
        self.income = income
        self.cost = cost


# ------------------------------------------------------------- planning


class Plan:
    def __init__(self):
        self.steps = []  # (part, how many times its recipe is done)
        self.missing = Counter()  # part name -> pieces that must be bought


def make_plan(parts, part, count, available):
    """Plan to make `count` pieces of a part that has a recipe.

    `available` has the pieces that may be used, by part name; it is changed.
    """
    plan = Plan()

    def make(product, wanted):
        recipe = product.recipe
        times = divide_up(wanted, recipe.gives)
        for name, needed in recipe.needs.items():
            get(parts[name], times * needed)
        plan.steps.append((product, times))
        available[product.name] += times * recipe.gives - wanted

    def get(needed_part, wanted):
        name = needed_part.name
        taken = min(wanted, available[name])
        available[name] -= taken
        still_wanted = wanted - taken
        if not still_wanted:
            return
        if needed_part.recipe is None:
            plan.missing[name] += still_wanted
        else:
            make(needed_part, still_wanted)

    make(part, count)
    return plan


# ------------------------------------------------------------- workshop


class Workshop:
    def __init__(self):
        self.today = 1
        self.parts = {}
        self.suppliers = {}
        self.orders = []
        self.sales = []

    def parts_by_name(self):
        return [self.parts[name] for name in sorted(self.parts)]

    def all_needed_for(self, names):
        """The names of all parts in these recipes, at any depth."""
        found = set()
        waiting = list(names)
        while waiting:
            recipe = self.parts[waiting.pop()].recipe
            if recipe is not None:
                new = [name for name in recipe.needs if name not in found]
                found.update(new)
                waiting.extend(new)
        return found

    def orders_on_their_way(self):
        """By day, then by number."""
        orders = [o for o in self.orders if o.state == Order.ON_ITS_WAY]
        return sorted(orders, key=lambda order: (order.day, order.number))

    def ordered_counts(self):
        """The pieces that are on their way, by part name."""
        counts = Counter()
        for order in self.orders_on_their_way():
            counts[order.part.name] += order.count
        return counts

    def add_order(self, supplier, part, count):
        total = supplier.total(part.name, count)
        if total is None:
            raise CommandError(
                f"{supplier.name} does not sell {count} {part.name}")
        order = Order(len(self.orders) + 1, supplier, part, count, total,
                      self.today + supplier.days)
        self.orders.append(order)
        return order

    def go_to_day(self, day):
        """Returns the orders that arrive."""
        self.today = day
        arriving = [o for o in self.orders_on_their_way() if o.day <= day]
        for order in arriving:
            order.state = Order.ARRIVED
            order.part.add(order.day, order.count, order.total,
                           f"order {order.number}")
        return arriving

    def make(self, part, times):
        """Do the recipe of a part; returns the number and value of the pieces."""
        needs = [(self.parts[name], times * count)
                 for name, count in part.recipe.needs.items()]
        for needed_part, count in needs:
            if needed_part.count < count:
                raise CommandError(
                    f"{count - needed_part.count} {needed_part.name} missing")
        value = sum(needed_part.take(self.today, count, f"for {part.name}")
                    for needed_part, count in needs)
        made = times * part.recipe.gives
        part.add(self.today, made, value, "made")
        return made, value

    def take(self, part, count, reason):
        """Take pieces for a sale or as scrap; returns their value."""
        if part.count < count:
            raise CommandError(f"only {part.count} {part.name} there")
        return part.take(self.today, count, reason)

    def plan(self, part, count):
        available = Counter({p.name: p.count for p in self.parts.values()})
        return make_plan(self.parts, part, count, available)

    def plan_from_nothing(self, part, count):
        return make_plan(self.parts, part, count, Counter())

    def purchases(self, part, count):
        """The best way to buy from every supplier, the best one first."""
        purchases = [supplier.best_purchase(part.name, count)
                     for supplier in self.suppliers.values()]
        return sorted((p for p in purchases if p is not None),
                      key=lambda p: (p.total, p.supplier.days, p.supplier.name))


# --------------------------------------------------------------- fields

NAME = re.compile(r"[a-z][a-z0-9-]{0,15}")
NUMBER = re.compile(r"[0-9]+")
PRICE = re.compile(r"([0-9]+)(?:\.([0-9][0-9]))?")
MAX_PRICE = 99999_99


# A form is a function that returns the value of a field, or None if it is bad.

def name_form(text):
    return text if NAME.fullmatch(text) else None


def number_form(low, high):
    def parse(text):
        if NUMBER.fullmatch(text) and low <= int(text) <= high:
            return int(text)
        return None
    return parse


def price_form(text):
    found = PRICE.fullmatch(text)
    if found is None:
        return None
    price = int(found.group(1)) * 100 + int(found.group(2) or 0)
    return price if 1 <= price <= MAX_PRICE else None


count_form = number_form(1, 99999)


def read_fields(fields, forms):
    if len(fields) != len(forms):
        raise CommandError("wrong number of fields")
    values = []
    for field, form in zip(fields, forms):
        value = form(field)
        if value is None:
            raise CommandError(f"bad field {field}")
        values.append(value)
    return values


# ------------------------------------------------------------- commands


class Command:
    """How to read a command.

    `find` has a look-up for each of the first fields, in their order, which
    makes a part or supplier of the name; None leaves a field as it is.
    """

    def __init__(self, run, *forms, find=(), block=False):
        self.run = run
        self.forms = forms
        self.find = find
        self.block = block


class Interpreter:
    def __init__(self, text):
        self._lines = [
            (number, line.split())
            for number, line in enumerate(text.split("\n"), 1)
            if line.strip() and not line.lstrip().startswith("#")]
        self._position = 0
        self._block = []  # the lines of the recipe being read
        self._output = []
        self._workshop = Workshop()
        name = name_form
        count = count_form
        part = (self._find_part,)
        self._commands = {
            "part": Command(self._part, name, number_form(0, 99999)),
            "recipe": Command(self._recipe, name, count, find=part, block=True),
            "supplier": Command(self._supplier, name, number_form(1, 99)),
            "offer": Command(self._offer, name, name, count, price_form,
                             find=(self._find_supplier, self._find_part)),
            "stock": Command(self._stock, name, count, price_form, find=part),
            "order": Command(self._order, name, name, count,
                             find=(self._find_supplier, self._find_part)),
            "cancel": Command(self._cancel, number_form(1, 99999)),
            "day": Command(self._day, number_form(1, 9999)),
            "make": Command(self._make, name, number_form(1, 999), find=part),
            "build": Command(self._build, name, count, find=part),
            "sell": Command(self._sell, name, count, price_form, name,
                            find=part),
            "scrap": Command(self._scrap, name, count, find=part),
            "list": Command(self._list),
            "lots": Command(self._lots, name, find=part),
            "history": Command(self._history, name, find=part),
            "orders": Command(self._orders),
            "tree": Command(self._tree, name, find=part),
            "used": Command(self._used, name, find=part),
            "best": Command(self._best, name, count, find=part),
            "plan": Command(self._plan, name, count, find=part),
            "needs": Command(self._needs, name, count, find=part),
            "low": Command(self._low),
            "sales": Command(self._sales),
            "customers": Command(self._customers),
            "classes": Command(self._classes),
        }

    def run(self):
        while self._position < len(self._lines):
            number, words = self._lines[self._position]
            self._position += 1
            try:
                self._execute(*words)
            except CommandError as error:
                self._print_error(number, error)
        return self._output

    def _execute(self, word, *fields):
        command = self._commands.get(word)
        if command is None:
            raise CommandError(f"unknown command {word}")
        has_end = True
        if command.block:
            self._block, has_end = self._take_block()
        values = read_fields(fields, command.forms)
        if not has_end:
            raise CommandError(f"{word} without end")
        found = [find(name) for find, name in zip(command.find, values)]
        command.run(*found, *values[len(found):])

    def _take_block(self):
        """The lines up to "end", and whether there is an "end"."""
        block = []
        while self._position < len(self._lines):
            number, words = self._lines[self._position]
            self._position += 1
            if words == ["end"]:
                return block, True
            block.append((number, words))
        return block, False

    def _print(self, text):
        self._output.append(text)

    def _print_error(self, number, error):
        self._print(f"line {number}: {error}")

    def _print_lines(self, lines, if_none):
        self._output.extend(lines or [if_none])

    def _find_part(self, name):
        if name not in self._workshop.parts:
            raise CommandError(f"no part {name}")
        return self._workshop.parts[name]

    def _find_supplier(self, name):
        if name not in self._workshop.suppliers:
            raise CommandError(f"no supplier {name}")
        return self._workshop.suppliers[name]

    @staticmethod
    def _check_has_recipe(part):
        if part.recipe is None:
            raise CommandError(f"{part.name} has no recipe")

    # Parts, recipes and suppliers

    def _part(self, name, low):
        parts = self._workshop.parts
        if name in parts:
            parts[name].low = low
        else:
            parts[name] = Part(name, low)

    def _recipe(self, part, gives):
        needs = {}
        failed = False
        for number, words in self._block:
            try:
                count, name = read_fields(words, (count_form, name_form))
                self._find_part(name)
                if name in needs:
                    raise CommandError(f"{name} is there twice")
                needs[name] = count
            except CommandError as error:
                self._print_error(number, error)
                failed = True
        if failed:
            return
        if not needs:
            raise CommandError("recipe is empty")
        if part.name in needs or part.name in self._workshop.all_needed_for(needs):
            raise CommandError(f"{part.name} would need itself")
        part.recipe = Recipe(gives, needs)

    def _supplier(self, name, days):
        suppliers = self._workshop.suppliers
        if name in suppliers:
            suppliers[name].days = days
        else:
            suppliers[name] = Supplier(name, days)

    def _offer(self, supplier, part, count, price):
        supplier.offers.setdefault(part.name, {})[count] = price

    # Pieces that come and go

    def _stock(self, part, count, price):
        part.add(self._workshop.today, count, count * price, "stock")

    def _order(self, supplier, part, count):
        self._print(str(self._workshop.add_order(supplier, part, count)))

    def _cancel(self, number):
        orders = self._workshop.orders
        if number > len(orders):
            raise CommandError(f"no order {number}")
        order = orders[number - 1]
        if order.state != Order.ON_ITS_WAY:
            raise CommandError(f"order {number} {order.state}")
        order.state = Order.CANCELLED

    def _day(self, day):
        if day <= self._workshop.today:
            raise CommandError(f"day {day} is over")
        for order in self._workshop.go_to_day(day):
            self._print(f"day {order.day}: order {order.number}, "
                        f"{order.count} {order.part.name}")

    def _make(self, part, times):
        self._check_has_recipe(part)
        made, value = self._workshop.make(part, times)
        self._print(f"made {made} {part.name} for {format_money(value)}")

    def _build(self, part, count):
        self._check_has_recipe(part)
        plan = self._workshop.plan(part, count)
        if plan.missing:
            name = min(plan.missing)
            raise CommandError(f"{plan.missing[name]} {name} missing")
        for step_part, times in plan.steps:
            self._make(step_part, times)

    def _sell(self, part, count, price, customer):
        cost = self._workshop.take(part, count, f"sold to {customer}")
        income = count * price
        self._workshop.sales.append(
            Sale(part.name, customer, count, income, cost))
        self._print(f"sold for {format_money(income)}, "
                    f"gain {format_money(income - cost)}")

    def _scrap(self, part, count):
        value = self._workshop.take(part, count, "scrapped")
        self._print(f"lost {format_money(value)}")

    # What is there

    def _list(self):
        parts = self._workshop.parts_by_name()
        if not parts:
            self._print("no parts")
            return
        width = max(len(name) for name in [*self._workshop.parts, "total"])

        def row(name, count, value):
            return f"{name:<{width}} {count:8} {format_money(value):>12}"

        ordered = self._workshop.ordered_counts()
        for part in parts:
            text = row(part.name, part.count, part.value)
            if ordered[part.name]:
                text += f", {ordered[part.name]} ordered"
            if part.count + ordered[part.name] < part.low:
                text += ", low"
            self._print(text)
        self._print(row("total", sum(part.count for part in parts),
                        sum(part.value for part in parts)))

    def _lots(self, part):
        self._print_lines(
            [f"day {lot.day}: {lot.count} for {format_money(lot.value)}, "
             f"{lot.source}" for lot in part.lots], "no lots")

    def _history(self, part):
        self._print_lines(
            [f"day {entry.day}: {entry.change:+} = {entry.count}, "
             f"{entry.reason}" for entry in part.history], "no history")

    def _orders(self):
        self._print_lines(
            [str(order) for order in self._workshop.orders_on_their_way()],
            "no orders")

    # Recipes and plans

    def _tree(self, part):
        def show(shown_part, prefix, indent):
            recipe = shown_part.recipe
            gives = ""
            if recipe is not None and recipe.gives > 1:
                gives = f" (gives {recipe.gives})"
            self._print(f"{indent}{prefix}{shown_part.name}{gives}")
            if recipe is not None:
                for name, count in recipe.needs.items():
                    show(self._workshop.parts[name], f"{count} ", indent + "  ")

        show(part, "", "")

    def _used(self, part):
        lines = []
        for other in self._workshop.parts_by_name():
            if other.recipe is None:
                continue
            if part.name in other.recipe.needs:
                lines.append(f"{other.name}: directly")
                continue
            for third in other.recipe.needs:
                if part.name in self._workshop.all_needed_for([third]):
                    lines.append(f"{other.name}: through {third}")
                    break
        self._print_lines(lines, "not used")

    def _best(self, part, count):
        self._print_lines(
            [f"{purchase.supplier.name}: {purchase.count} for "
             f"{format_money(purchase.total)}, {purchase.supplier.days} days"
             for purchase in self._workshop.purchases(part, count)],
            "no offer")

    def _print_missing(self, plan, word):
        """What must be bought, each line beginning with the word."""
        purchases = []
        for name in sorted(plan.missing):
            count = plan.missing[name]
            offers = self._workshop.purchases(self._workshop.parts[name], count)
            best = offers[0] if offers else None
            purchases.append(best)
            self._print(f"{word} {count} {name}: {best or 'no offer'}")
        if not purchases:
            self._print("nothing missing")
        elif None in purchases:
            self._print("cannot be bought")
        else:
            total = sum(purchase.total for purchase in purchases)
            days = max(purchase.supplier.days for purchase in purchases)
            self._print(f"cost {format_money(total)}, {days} days")

    def _plan(self, part, count):
        self._check_has_recipe(part)
        plan = self._workshop.plan(part, count)
        for step_part, times in plan.steps:
            self._print(f"make {times} times {step_part.name} "
                        f"({times * step_part.recipe.gives})")
        self._print_missing(plan, "missing")

    def _needs(self, part, count):
        self._check_has_recipe(part)
        self._print_missing(
            self._workshop.plan_from_nothing(part, count), "need")

    def _low(self):
        if not self._workshop.parts:
            self._print("no parts")
            return
        ordered = self._workshop.ordered_counts()
        lines = []
        for part in self._workshop.parts_by_name():
            lacking = part.low - part.count - ordered[part.name]
            if lacking > 0:
                lines.append(f"{part.name}: {lacking} below {part.low}, "
                             f"{self._advice(part, lacking)}")
        self._print_lines(lines, "nothing low")

    def _advice(self, part, lacking):
        """How to get the pieces that are lacking."""
        if part.recipe is not None:
            return f"make {divide_up(lacking, part.recipe.gives)} times"
        purchases = self._workshop.purchases(part, lacking)
        return str(purchases[0]) if purchases else "no offer"

    # Money

    def _sales(self):
        sales = self._workshop.sales
        if not sales:
            self._print("no sales")
            return
        by_part = {}
        for sale in sales:
            by_part.setdefault(sale.part_name, []).append(sale)
        rows = [(name, *self._sum_up(part_sales))
                for name, part_sales in by_part.items()]
        rows.sort(key=lambda row: (row[3] - row[2], row[0]))
        for row in rows + [("all", *self._sum_up(sales))]:
            self._print(self._format_sales(*row))

    @staticmethod
    def _sum_up(sales):
        return (sum(sale.count for sale in sales),
                sum(sale.income for sale in sales),
                sum(sale.cost for sale in sales))

    @staticmethod
    def _format_sales(name, count, income, cost):
        gain = income - cost
        percent = abs(gain) * 100 // income
        if gain < 0:
            percent = -percent
        return (f"{name}: {count} sold, {format_money(income)} - "
                f"{format_money(cost)} = {format_money(gain)}, {percent}%")

    def _customers(self):
        sale_counts = Counter()
        spent = {}  # customer -> part name -> sum
        for sale in self._workshop.sales:
            sale_counts[sale.customer] += 1
            spent.setdefault(sale.customer, Counter())[sale.part_name] += sale.income
        totals = {customer: sum(sums.values())
                  for customer, sums in spent.items()}
        lines = []
        for customer in sorted(spent, key=lambda name: (-totals[name], name)):
            sums = spent[customer]
            favourite = min(sums, key=lambda name: (-sums[name], name))
            lines.append(f"{customer}: {format_money(totals[customer])} in "
                         f"{sale_counts[customer]} sales, mostly {favourite}")
        self._print_lines(lines, "no sales")

    def _classes(self):
        parts = [part for part in self._workshop.parts.values() if part.value]
        parts.sort(key=lambda part: (-part.value, part.name))
        width = max((len(part.name) for part in parts), default=0)
        total = sum(part.value for part in parts)
        before = 0
        lines = []
        for part in parts:
            if before * 100 < total * 70:
                letter = "A"
            elif before * 100 < total * 90:
                letter = "B"
            else:
                letter = "C"
            before += part.value
            lines.append(f"{letter} {part.name:<{width}} "
                         f"{format_money(part.value):>12} "
                         f"{part.value * 100 // total}%")
        self._print_lines(lines, "nothing of value")


def main():
    output = Interpreter(sys.stdin.read()).run()
    sys.stdout.write("".join(line + "\n" for line in output))


if __name__ == "__main__":
    main()
