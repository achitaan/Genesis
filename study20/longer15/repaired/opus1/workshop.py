"""Keep the parts, recipes, purchases and sales of a workshop.

Reads commands from standard input and prints their results.  The parts are:

  Lot, Part, Recipe, Supplier, Order, Sale   what is kept
  Planner                                    finds out what must be made
  Workshop                                   the stock and the books, without
                                             any reading or printing
  Session                                    the commands

Money is kept as a whole number of hundredths.
"""

import re
import sys
from collections import Counter, deque, namedtuple

NAME_FORM = re.compile(r"[a-z][a-z0-9-]{0,15}")
NUMBER_FORM = re.compile(r"[0-9]+")
PRICE_FORM = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?")
MAX_PRICE = 99_999_99


class CommandError(Exception):
    """An error to be reported for a line of the input."""


def format_money(amount):
    sign = "-" if amount < 0 else ""
    whole, hundredths = divmod(abs(amount), 100)
    return f"{sign}{whole}.{hundredths:02}"


def divide_up(count, size):
    """How many times size is needed to get at least count."""
    return -(-count // size)


# ---------------------------------------------------------------- what is kept

class Lot:
    def __init__(self, day, count, value, source):
        self.day = day
        self.count = count
        self.value = value
        self.source = source


# count pieces of the part named part, as in the line of a recipe
Need = namedtuple("Need", "count part")

# gives: how many pieces are made at once; needs: list of Need
Recipe = namedtuple("Recipe", "gives needs")

Change = namedtuple("Change", "day change count reason")

Sale = namedtuple("Sale", "part count total cost customer")

# One way to buy a part.
Purchase = namedtuple("Purchase", "supplier count total days")


class Part:
    def __init__(self, name, low):
        self.name = name
        self.low = low
        self.recipe = None
        self.offers = {}  # name of the supplier: {least count: price}
        self.lots = deque()  # the oldest first
        self.history = []
        self.count = 0
        self.value = 0

    def add(self, day, count, value, source):
        self.lots.append(Lot(day, count, value, source))
        self.value += value
        self._change_count(day, count, source)

    def take(self, day, count, reason):
        """Take pieces from the oldest lots, and give their value."""
        value = 0
        missing = count
        while missing:
            lot = self.lots[0]
            if lot.count <= missing:
                self.lots.popleft()
                missing -= lot.count
                value += lot.value
            else:
                part_value = lot.value * missing // lot.count
                lot.count -= missing
                lot.value -= part_value
                missing = 0
                value += part_value
        self.value -= value
        self._change_count(day, -count, reason)
        return value

    def _change_count(self, day, change, reason):
        self.count += change
        self.history.append(Change(day, change, self.count, reason))

    def total_from(self, supplier, count):
        """What an order costs, or None if no offer counts for it."""
        offers = self.offers.get(supplier, {})
        fitting = [least for least in offers if least <= count]
        return count * offers[max(fitting)] if fitting else None


class Order:
    """An order; its state is "on its way", "arrived" or "cancelled"."""

    ON_ITS_WAY = "on its way"
    ARRIVED = "arrived"
    CANCELLED = "cancelled"

    def __init__(self, number, count, part, supplier, total, day):
        self.number = number
        self.count = count
        self.part = part  # its name, as for the supplier
        self.supplier = supplier
        self.total = total
        self.day = day
        self.state = self.ON_ITS_WAY

    def __str__(self):
        return (f"order {self.number}: {self.count} {self.part} from {self.supplier}"
                f" for {format_money(self.total)}, day {self.day}")


# ---------------------------------------------------------------- planning

# Do the recipe of a part so many times.
Step = namedtuple("Step", "times part count")


class Planner:
    """Finds the steps to make a part, and what is missing for them.

    available has the pieces of every part that are not given away yet.
    """

    def __init__(self, parts, available):
        self._parts = parts
        self._available = Counter(available)
        self.steps = []
        self.missing = Counter()

    def make(self, name, count):
        recipe = self._parts[name].recipe
        times = divide_up(count, recipe.gives)
        for need in recipe.needs:
            self._get(need.part, times * need.count)
        made = times * recipe.gives
        self.steps.append(Step(times, name, made))
        self._available[name] += made - count

    def _get(self, name, count):
        given = min(count, self._available[name])
        self._available[name] -= given
        count -= given
        if count == 0:
            return
        if self._parts[name].recipe:
            self.make(name, count)
        else:
            self.missing[name] += count


# ---------------------------------------------------------------- the workshop

class Workshop:
    def __init__(self):
        self.day = 1
        self.parts = {}
        self.suppliers = {}  # name: days to deliver
        self.orders = []  # the order with the number N has the index N - 1
        self.sales = []

    def sorted_parts(self):
        return [part for _, part in sorted(self.parts.items())]

    # Recipes.

    def parts_needed_for(self, names):
        """These parts and all that is needed to make them."""
        found = set(names)
        waiting = list(found)
        while waiting:
            recipe = self.parts[waiting.pop()].recipe
            for need in recipe.needs if recipe else ():
                if need.part not in found:
                    found.add(need.part)
                    waiting.append(need.part)
        return found

    def plan(self, name, count, from_nothing=False):
        """A Planner that has made these pieces."""
        available = {} if from_nothing else {
            part.name: part.count for part in self.parts.values()}
        planner = Planner(self.parts, available)
        planner.make(name, count)
        return planner

    def make(self, name, times):
        """Do a recipe; gives the number of pieces and their value."""
        part = self.parts[name]
        for need in part.recipe.needs:
            lacking = times * need.count - self.parts[need.part].count
            if lacking > 0:
                raise CommandError(f"{lacking} {need.part} missing")
        value = sum(self.parts[need.part].take(self.day, times * need.count, f"for {name}")
                    for need in part.recipe.needs)
        count = times * part.recipe.gives
        part.add(self.day, count, value, "made")
        return count, value

    # Buying.

    def purchases(self, name, count):
        """The best way to buy from every supplier, the best of all first."""
        part = self.parts[name]
        result = []
        for supplier, offers in part.offers.items():
            counts = [least for least in offers if least > count]
            if part.total_from(supplier, count) is not None:
                counts.append(count)
            total, best_count = min(
                (part.total_from(supplier, number), number) for number in counts)
            result.append(Purchase(supplier, best_count, total, self.suppliers[supplier]))
        result.sort(key=lambda way: (way.total, way.days, way.supplier))
        return result

    def best_purchase(self, name, count):
        """The best way to buy, or None if there is no offer."""
        return next(iter(self.purchases(name, count)), None)

    def order(self, supplier, name, count):
        total = self.parts[name].total_from(supplier, count)
        if total is None:
            raise CommandError(f"{supplier} does not sell {count} {name}")
        order = Order(len(self.orders) + 1, count, name, supplier, total,
                      self.day + self.suppliers[supplier])
        self.orders.append(order)
        return order

    def open_orders(self):
        """The orders on their way, by day and number."""
        return sorted((order for order in self.orders if order.state == Order.ON_ITS_WAY),
                      key=lambda order: (order.day, order.number))

    def ordered_counts(self):
        """How many pieces of every part are on their way."""
        counts = Counter()
        for order in self.open_orders():
            counts[order.part] += order.count
        return counts

    def go_to_day(self, day):
        """Let time go on; gives the orders that arrive."""
        arriving = [order for order in self.open_orders() if order.day <= day]
        for order in arriving:
            order.state = Order.ARRIVED
            self.parts[order.part].add(
                order.day, order.count, order.total, f"order {order.number}")
        self.day = day
        return arriving

    # Selling.

    def sell(self, name, count, price, customer):
        cost = self.parts[name].take(self.day, count, f"sold to {customer}")
        sale = Sale(name, count, count * price, cost, customer)
        self.sales.append(sale)
        return sale


# ---------------------------------------------------------------- fields

def number_field(lowest, highest):
    def read(text):
        if NUMBER_FORM.fullmatch(text) and lowest <= int(text) <= highest:
            return int(text)
        raise ValueError
    return read


def name_field(text):
    if NAME_FORM.fullmatch(text):
        return text
    raise ValueError


def price_field(text):
    found = PRICE_FORM.fullmatch(text)
    if found:
        price = int(found[1]) * 100 + int(found[2] or 0)
        if 1 <= price <= MAX_PRICE:
            return price
    raise ValueError


# These are read like any name, but must be there already.
def part_field(text):
    return name_field(text)


def supplier_field(text):
    return name_field(text)


COUNT = number_field(1, 99_999)


def read_fields(readers, fields):
    if len(fields) != len(readers):
        raise CommandError("wrong number of fields")
    values = []
    for reader, field in zip(readers, fields):
        try:
            values.append(reader(field))
        except ValueError:
            raise CommandError(f"bad field {field}") from None
    return values


# ---------------------------------------------------------------- commands

class Session:
    """Carries out the commands and collects the output."""

    def __init__(self, text):
        self._lines = [(number, line)
                       for number, line in enumerate(text.split("\n"), 1)
                       if line.strip() and not line.lstrip().startswith("#")]
        self._next = 0
        self._block = []  # the lines of the recipe being read
        self.output = []
        self._shop = Workshop()
        # The form of every command: its action and its fields.
        self._commands = {
            "part": (self._part, name_field, number_field(0, 99_999)),
            "recipe": (self._recipe, part_field, COUNT),
            "supplier": (self._supplier, name_field, number_field(1, 99)),
            "offer": (self._offer, supplier_field, part_field, COUNT, price_field),
            "stock": (self._stock, part_field, COUNT, price_field),
            "order": (self._order, supplier_field, part_field, COUNT),
            "cancel": (self._cancel, COUNT),
            "day": (self._day, number_field(1, 9999)),
            "make": (self._make, part_field, number_field(1, 999)),
            "build": (self._build, part_field, COUNT),
            "sell": (self._sell, part_field, COUNT, price_field, name_field),
            "scrap": (self._scrap, part_field, COUNT),
            "list": (self._list,),
            "lots": (self._lots, part_field),
            "history": (self._history, part_field),
            "orders": (self._orders,),
            "tree": (self._tree, part_field),
            "used": (self._used, part_field),
            "best": (self._best, part_field, COUNT),
            "plan": (self._plan, part_field, COUNT),
            "needs": (self._needs, part_field, COUNT),
            "low": (self._low,),
            "sales": (self._sales,),
            "customers": (self._customers,),
            "classes": (self._classes,),
        }

    def run(self):
        while self._next < len(self._lines):
            number, line = self._lines[self._next]
            self._next += 1
            try:
                self._execute(line)
            except CommandError as error:
                self._report(error, number)

    def _print(self, text):
        self.output.append(text)

    def _report(self, error, number):
        self._print(f"line {number}: {error}")

    def _execute(self, line):
        word, *fields = line.split()
        if word not in self._commands:
            raise CommandError(f"unknown command {word}")
        is_block = word == "recipe"
        block = self._take_block() if is_block else None
        action, *readers = self._commands[word]
        values = read_fields(readers, fields)
        if is_block and block is None:
            raise CommandError(f"{word} without end")
        self._check_names(readers, values)
        if is_block:
            self._block = block
        action(*values)

    def _take_block(self):
        """The lines up to the next end, or None if there is no end."""
        first = self._next
        for index in range(first, len(self._lines)):
            if self._lines[index][1].split() == ["end"]:
                self._next = index + 1
                return self._lines[first:index]
        self._next = len(self._lines)
        return None

    def _check_names(self, readers, values):
        for reader, value in zip(readers, values):
            if reader is part_field and value not in self._shop.parts:
                raise CommandError(f"no part {value}")
            if reader is supplier_field and value not in self._shop.suppliers:
                raise CommandError(f"no supplier {value}")

    def _find_with_recipe(self, name):
        part = self._shop.parts[name]
        if part.recipe is None:
            raise CommandError(f"{name} has no recipe")
        return part

    # Parts and recipes.

    def _part(self, name, low):
        if name in self._shop.parts:
            self._shop.parts[name].low = low
        else:
            self._shop.parts[name] = Part(name, low)

    def _recipe(self, name, gives):
        needs = {}
        failed = False
        for number, line in self._block:
            try:
                readers = COUNT, part_field
                values = read_fields(readers, line.split())
                self._check_names(readers, values)
                need = Need(*values)
                if need.part in needs:
                    raise CommandError(f"{need.part} is there twice")
                needs[need.part] = need
            except CommandError as error:
                self._report(error, number)
                failed = True
        if failed:
            return
        if not needs:
            raise CommandError("recipe is empty")
        if name in self._shop.parts_needed_for(needs):
            raise CommandError(f"{name} would need itself")
        self._shop.parts[name].recipe = Recipe(gives, list(needs.values()))

    def _tree(self, name):
        def print_part(name, start, depth):
            recipe = self._shop.parts[name].recipe
            gives = f" (gives {recipe.gives})" if recipe and recipe.gives > 1 else ""
            self._print(f"{'  ' * depth}{start}{name}{gives}")
            for need in recipe.needs if recipe else ():
                print_part(need.part, f"{need.count} ", depth + 1)

        print_part(name, "", 0)

    def _used(self, name):
        found = False
        for other in self._shop.sorted_parts():
            needed = [need.part for need in other.recipe.needs] if other.recipe else []
            if name in needed:
                how = "directly"
            else:
                through = next((third for third in needed
                                if name in self._shop.parts_needed_for([third])), None)
                if through is None:
                    continue
                how = f"through {through}"
            self._print(f"{other.name}: {how}")
            found = True
        if not found:
            self._print("not used")

    # Buying.

    def _supplier(self, name, days):
        self._shop.suppliers[name] = days

    def _offer(self, supplier, name, count, price):
        offers = self._shop.parts[name].offers
        offers.setdefault(supplier, {})[count] = price

    def _stock(self, name, count, price):
        self._shop.parts[name].add(self._shop.day, count, count * price, "stock")

    def _order(self, supplier, name, count):
        self._print(str(self._shop.order(supplier, name, count)))

    def _cancel(self, number):
        if number > len(self._shop.orders):
            raise CommandError(f"no order {number}")
        order = self._shop.orders[number - 1]
        if order.state == Order.ARRIVED:
            raise CommandError(f"order {number} has arrived")
        if order.state == Order.CANCELLED:
            raise CommandError(f"order {number} is cancelled")
        order.state = Order.CANCELLED

    def _day(self, day):
        if day <= self._shop.day:
            raise CommandError(f"day {day} is over")
        for order in self._shop.go_to_day(day):
            self._print(f"day {order.day}: order {order.number}, {order.count} {order.part}")

    def _orders(self):
        orders = self._shop.open_orders()
        for order in orders:
            self._print(str(order))
        if not orders:
            self._print("no orders")

    def _best(self, name, count):
        ways = self._shop.purchases(name, count)
        for way in ways:
            self._print(f"{way.supplier}: {way.count} for {format_money(way.total)},"
                        f" {way.days} days")
        if not ways:
            self._print("no offer")

    @staticmethod
    def _describe_purchase(way):
        if way is None:
            return "no offer"
        return f"order {way.count} from {way.supplier} for {format_money(way.total)}"

    # Making.

    def _make(self, name, times):
        self._find_with_recipe(name)
        count, value = self._shop.make(name, times)
        self._print(f"made {count} {name} for {format_money(value)}")

    def _build(self, name, count):
        self._find_with_recipe(name)
        plan = self._shop.plan(name, count)
        if plan.missing:
            other = min(plan.missing)
            raise CommandError(f"{plan.missing[other]} {other} missing")
        for step in plan.steps:
            made, value = self._shop.make(step.part, step.times)
            self._print(f"made {made} {step.part} for {format_money(value)}")

    def _plan(self, name, count):
        self._find_with_recipe(name)
        plan = self._shop.plan(name, count)
        for step in plan.steps:
            self._print(f"make {step.times} times {step.part} ({step.count})")
        self._print_missing("missing", plan.missing)

    def _needs(self, name, count):
        self._find_with_recipe(name)
        plan = self._shop.plan(name, count, from_nothing=True)
        self._print_missing("need", plan.missing)

    def _print_missing(self, word, missing):
        """Print how to buy the missing pieces, and what this costs."""
        ways = []
        for name, count in sorted(missing.items()):
            way = self._shop.best_purchase(name, count)
            ways.append(way)
            self._print(f"{word} {count} {name}: {self._describe_purchase(way)}")
        if not ways:
            self._print("nothing missing")
        elif None in ways:
            self._print("cannot be bought")
        else:
            total = sum(way.total for way in ways)
            days = max(way.days for way in ways)
            self._print(f"cost {format_money(total)}, {days} days")

    # Selling.

    def _check_there(self, name, count):
        there = self._shop.parts[name].count
        if there < count:
            raise CommandError(f"only {there} {name} there")

    def _sell(self, name, count, price, customer):
        self._check_there(name, count)
        sale = self._shop.sell(name, count, price, customer)
        self._print(f"sold for {format_money(sale.total)},"
                    f" gain {format_money(sale.total - sale.cost)}")

    def _scrap(self, name, count):
        self._check_there(name, count)
        value = self._shop.parts[name].take(self._shop.day, count, "scrapped")
        self._print(f"lost {format_money(value)}")

    def _sales(self):
        sales = self._shop.sales
        if not sales:
            self._print("no sales")
            return
        by_part = {}
        for sale in sales:
            by_part.setdefault(sale.part, []).append(sale)

        def gain(name):
            return sum(sale.total - sale.cost for sale in by_part[name])

        for name in sorted(by_part, key=lambda name: (-gain(name), name)):
            self._print_sales(name, by_part[name])
        self._print_sales("all", sales)

    def _print_sales(self, title, sales):
        count = sum(sale.count for sale in sales)
        income = sum(sale.total for sale in sales)
        cost = sum(sale.cost for sale in sales)
        gain = income - cost
        percent = abs(gain) * 100 // income
        if gain < 0:
            percent = -percent
        self._print(f"{title}: {count} sold, {format_money(income)} - {format_money(cost)}"
                    f" = {format_money(gain)}, {percent}%")

    def _customers(self):
        spent = {}  # customer: Counter of what he paid for every part
        counts = Counter()
        for sale in self._shop.sales:
            spent.setdefault(sale.customer, Counter())[sale.part] += sale.total
            counts[sale.customer] += 1
        rows = [(-sum(by_part.values()), customer) for customer, by_part in spent.items()]
        for negative_total, customer in sorted(rows):
            by_part = spent[customer]
            favourite = min(by_part, key=lambda name: (-by_part[name], name))
            self._print(f"{customer}: {format_money(-negative_total)}"
                        f" in {counts[customer]} sales, mostly {favourite}")
        if not rows:
            self._print("no sales")

    # The stock.

    def _list(self):
        parts = self._shop.sorted_parts()
        if not parts:
            self._print("no parts")
            return
        width = max(len(name) for name in [*self._shop.parts, "total"])

        def row(name, count, value):
            return f"{name:<{width}} {count:>8} {format_money(value):>12}"

        ordered = self._shop.ordered_counts()
        for part in parts:
            text = row(part.name, part.count, part.value)
            if ordered[part.name]:
                text += f", {ordered[part.name]} ordered"
            if part.count + ordered[part.name] < part.low:
                text += ", low"
            self._print(text)
        self._print(row("total", sum(part.count for part in parts),
                        sum(part.value for part in parts)))

    def _low(self):
        if not self._shop.parts:
            self._print("no parts")
            return
        ordered = self._shop.ordered_counts()
        found = False
        for part in self._shop.sorted_parts():
            lacking = part.low - part.count - ordered[part.name]
            if lacking <= 0:
                continue
            found = True
            if part.recipe:
                advice = f"make {divide_up(lacking, part.recipe.gives)} times"
            else:
                advice = self._describe_purchase(
                    self._shop.best_purchase(part.name, lacking))
            self._print(f"{part.name}: {lacking} below {part.low}, {advice}")
        if not found:
            self._print("nothing low")

    def _lots(self, name):
        lots = self._shop.parts[name].lots
        for lot in lots:
            self._print(f"day {lot.day}: {lot.count} for {format_money(lot.value)},"
                        f" {lot.source}")
        if not lots:
            self._print("no lots")

    def _history(self, name):
        history = self._shop.parts[name].history
        for entry in history:
            self._print(f"day {entry.day}: {entry.change:+} = {entry.count}, {entry.reason}")
        if not history:
            self._print("no history")

    def _classes(self):
        parts = sorted((part for part in self._shop.parts.values() if part.value > 0),
                       key=lambda part: (-part.value, part.name))
        if not parts:
            self._print("nothing of value")
            return
        width = max(len(part.name) for part in parts)
        total = sum(part.value for part in parts)
        before = 0
        for part in parts:
            if before * 100 < total * 70:
                letter = "A"
            elif before * 100 < total * 90:
                letter = "B"
            else:
                letter = "C"
            self._print(f"{letter} {part.name:<{width}} {format_money(part.value):>12}"
                        f" {part.value * 100 // total}%")
            before += part.value


def main():
    # Recipes are followed recursively, and may lead through many parts.
    sys.setrecursionlimit(100_000)
    session = Session(sys.stdin.read())
    session.run()
    if session.output:
        print("\n".join(session.output))


if __name__ == "__main__":
    main()
