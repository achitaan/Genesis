#!/usr/bin/env python3
"""Parts, recipes, purchases and sales of a workshop (commands on stdin)."""

import re
import sys


class CommandError(Exception):
    """An error message for a line of the input."""


def money(cents):
    sign = "-" if cents < 0 else ""
    return "%s%d.%02d" % (sign, abs(cents) // 100, abs(cents) % 100)


class Lot:
    def __init__(self, day, count, value, source):
        self.day = day
        self.qty = count
        self.worth = value            # in hundredths
        self.source = source


class Part:
    def __init__(self, name, low):
        self.name = name
        self.low = low
        self.lots = []                # oldest first
        self.history = []             # lines of the history command
        self.made = None              # pieces one recipe run gives
        self.recipe = []              # (count, part name)

    @property
    def count(self):
        return sum(lot.qty for lot in self.lots)

    @property
    def value(self):
        return sum(lot.worth for lot in self.lots)

    def record(self, day, change, what):
        self.history.append("day %d: %+d = %d, %s" % (day, change, self.count, what))

    def add_lot(self, lot, what):
        self.lots.append(lot)
        self.record(lot.day, lot.qty, what)

    def take(self, count, day, what):
        """Remove pieces from the oldest lots and return their value."""
        total = 0
        left = count
        while left:
            lot = self.lots[0]
            if left >= lot.qty:
                left -= lot.qty
                total += lot.worth
                self.lots.pop(0)
            else:
                value = lot.worth * left // lot.qty
                lot.qty = lot.qty - left
                lot.worth = lot.worth - value
                total += value
                left = 0
        self.record(day, -count, what)
        return total


class Order:
    def __init__(self, number, count, part, supplier, total, day):
        self.number = number
        self.count = count
        self.part = part
        self.supplier = supplier
        self.total = total
        self.day = day
        self.state = "open"           # open, arrived or cancelled

    def describe(self):
        return "order %d: %d %s from %s for %s, day %d" % (
            self.number, self.count, self.part, self.supplier,
            money(self.total), self.day)


class Plan:
    """What has to be done to make more pieces of a part."""

    def __init__(self, parts, available):
        self.parts = parts
        self.available = available    # pieces there and not given away
        self.steps = []               # (part name, times)
        self.missing = {}

    def make(self, name, count):
        part = self.parts[name]
        times = -(-count // part.made)
        for per_time, needed in part.recipe:
            self.get(needed, times * per_time)
        self.steps.append((name, times))
        excess = times * part.made - count
        self.available[name] = self.available.get(name, 0) + excess

    def get(self, name, count):
        used = min(count, self.available.get(name, 0))
        if used:
            self.available[name] -= used
        count -= used
        if not count:
            return
        if self.parts[name].made:
            self.make(name, count)
        else:
            self.missing[name] = self.missing.get(name, 0) + count


class Workshop:
    def __init__(self):
        self.day = 1
        self.parts = {}
        self.suppliers = {}           # name -> days to deliver
        self.offers = {}              # (supplier, part) -> {count: price}
        self.orders = []              # order N is at index N - 1
        self.sales = {}               # part -> [pieces, income, cost]
        self.customers = {}           # name -> [sales, {part: money}]
        self.output = []

    def say(self, text):
        self.output.append(text)

    def say_all(self, lines, otherwise):
        self.output.extend(lines or [otherwise])

    # purchases

    def price_for(self, supplier, part, count):
        """The price of each piece for an order of count pieces, or None."""
        offers = self.offers.get((supplier, part), {})
        smaller = [c for c in offers if c <= count]
        return offers[max(smaller)] if smaller else None

    def best_offers(self, part, count):
        """(total, days, supplier, pieces) for every supplier, best first."""
        found = []
        for (supplier, offered), offers in self.offers.items():
            if offered != part:
                continue
            choices = [c for c in offers if c > count]
            if self.price_for(supplier, part, count) is not None:
                choices.append(count)
            total, pieces = min(
                (k * self.price_for(supplier, part, k), k) for k in choices)
            found.append((total, self.suppliers[supplier], supplier, pieces))
        return sorted(found)

    def on_the_way(self):
        return sorted((o for o in self.orders if o.state == "open"),
                      key=lambda o: (o.day, o.number))

    def ordered(self):
        pieces = {}
        for order in self.on_the_way():
            pieces[order.part] = pieces.get(order.part, 0) + order.count
        return pieces

    # recipes

    def closure(self, names):
        """The named parts and everything needed to make them."""
        seen = set()
        todo = list(names)
        while todo:
            name = todo.pop()
            if name not in seen:
                seen.add(name)
                todo.extend(n for _, n in self.parts[name].recipe)
        return seen

    def with_recipe(self, name):
        part = self.parts[name]
        if not part.made:
            raise CommandError("%s has no recipe" % name)
        return part

    def plan(self, name, count, use_stock=True):
        self.with_recipe(name)
        available = {n: p.count for n, p in self.parts.items()} if use_stock else {}
        plan = Plan(self.parts, available)
        plan.make(name, count)
        return plan

    def purchase_lines(self, missing, word):
        lines = []
        total = days = 0
        possible = True
        for name in sorted(missing):
            count = missing[name]
            offers = self.best_offers(name, count)
            if offers:
                cost, needed, supplier, pieces = offers[0]
                lines.append("%s %d %s: order %d from %s for %s"
                             % (word, count, name, pieces, supplier, money(cost)))
                total += cost
                days = max(days, needed)
            else:
                lines.append("%s %d %s: no offer" % (word, count, name))
                possible = False
        if not missing:
            lines.append("nothing missing")
        elif possible:
            lines.append("cost %s, %d days" % (money(total), days))
        else:
            lines.append("cannot be bought")
        return lines

    def produce(self, name, times):
        part = self.parts[name]
        for per_time, needed in part.recipe:
            missing = times * per_time - self.parts[needed].count
            if missing > 0:
                raise CommandError("%d %s missing" % (missing, needed))
        value = sum(self.parts[needed].take(times * per_time, self.day,
                                            "for %s" % name)
                    for per_time, needed in part.recipe)
        pieces = times * part.made
        part.add_lot(Lot(self.day, pieces, value, "made"), "made")
        self.say("made %d %s for %s" % (pieces, name, money(value)))

    # commands

    def cmd_part(self, name, low):
        if name in self.parts:
            self.parts[name].low = low
        else:
            self.parts[name] = Part(name, low)

    def cmd_supplier(self, name, days):
        self.suppliers[name] = days

    def cmd_recipe(self, name, made, body):
        lines = []
        seen = set()
        failed = False
        for number, text in body:
            try:
                count, needed = parse_fields(text.split(), (COUNT, NAME))
                if needed not in self.parts:
                    raise CommandError("no part %s" % needed)
                if needed in seen:
                    raise CommandError("%s is there twice" % needed)
            except CommandError as error:
                self.say("line %d: %s" % (number, error))
                failed = True
                continue
            seen.add(needed)
            lines.append((count, needed))
        if failed:
            return
        if not lines:
            raise CommandError("recipe is empty")
        if name in self.closure(seen):
            raise CommandError("%s would need itself" % name)
        self.parts[name].made = made
        self.parts[name].recipe = lines

    def cmd_offer(self, supplier, part, count, price):
        self.offers.setdefault((supplier, part), {})[count] = price

    def cmd_stock(self, name, count, price):
        self.parts[name].add_lot(Lot(self.day, count, count * price, "stock"), "stock")

    def cmd_order(self, supplier, part, count):
        price = self.price_for(supplier, part, count)
        if price is None:
            raise CommandError("%s does not sell %d %s" % (supplier, count, part))
        order = Order(len(self.orders) + 1, count, part, supplier, count * price,
                      self.day + self.suppliers[supplier])
        self.orders.append(order)
        self.say(order.describe())

    def cmd_cancel(self, number):
        if number > len(self.orders):
            raise CommandError("no order %d" % number)
        order = self.orders[number - 1]
        if order.state == "arrived":
            raise CommandError("order %d has arrived" % number)
        if order.state == "cancelled":
            raise CommandError("order %d is cancelled" % number)
        order.state = "cancelled"

    def cmd_day(self, day):
        if day <= self.day:
            raise CommandError("day %d is over" % day)
        self.day = day
        for order in self.on_the_way():
            if order.day > day:
                break
            order.state = "arrived"
            source = "order %d" % order.number
            self.parts[order.part].add_lot(
                Lot(order.day, order.count, order.total, source), source)
            self.say("day %d: order %d, %d %s"
                     % (order.day, order.number, order.count, order.part))

    def cmd_make(self, name, times):
        self.with_recipe(name)
        self.produce(name, times)

    def cmd_build(self, name, count):
        plan = self.plan(name, count)
        if plan.missing:
            first = min(plan.missing)
            raise CommandError("%d %s missing" % (plan.missing[first], first))
        for step, times in plan.steps:
            self.produce(step, times)

    def _take(self, name, count, what):
        part = self.parts[name]
        if count > part.count:
            raise CommandError("only %d %s there" % (part.count, name))
        return part.take(count, self.day, what)

    def cmd_sell(self, name, count, price, customer):
        cost = self._take(name, count, "sold to %s" % customer)
        total = count * price
        sale = self.sales.setdefault(name, [0, 0, 0])
        sale[0] += count
        sale[1] += total
        sale[2] += cost
        record = self.customers.setdefault(customer, [0, {}])
        record[0] += 1
        record[1][name] = record[1].get(name, 0) + total
        self.say("sold for %s, gain %s" % (money(total), money(total - cost)))

    def cmd_scrap(self, name, count):
        self.say("lost %s" % money(self._take(name, count, "scrapped")))

    def cmd_list(self):
        if not self.parts:
            self.say("no parts")
            return
        width = max(len(n) for n in list(self.parts) + ["total"])
        ordered = self.ordered()

        def row(name, count, value):
            return "%s %8d %12s" % (name.ljust(width), count, money(value))

        pieces = worth = 0
        for name in sorted(self.parts):
            part = self.parts[name]
            count, value = part.count, part.value
            text = row(name, count, value)
            coming = ordered.get(name, 0)
            if coming:
                text += ", %d ordered" % coming
            if count + coming < part.low:
                text += ", low"
            self.say(text)
            pieces += count
            worth += value
        self.say(row("total", pieces, worth))

    def cmd_lots(self, name):
        self.say_all(["day %d: %d for %s, %s"
                      % (lot.day, lot.qty, money(lot.worth), lot.source)
                      for lot in self.parts[name].lots], "no lots")

    def cmd_history(self, name):
        self.say_all(self.parts[name].history, "no history")

    def cmd_orders(self):
        self.say_all([o.describe() for o in self.on_the_way()], "no orders")

    def cmd_tree(self, name):
        def walk(name, label, indent):
            part = self.parts[name]
            gives = " (gives %d)" % part.made if part.made and part.made > 1 else ""
            self.say("  " * indent + label + gives)
            for count, needed in part.recipe:
                walk(needed, "%d %s" % (count, needed), indent + 1)

        walk(name, name, 0)

    def cmd_used(self, name):
        lines = []
        for other in sorted(self.parts):
            needed = [n for _, n in self.parts[other].recipe]
            if name in needed:
                lines.append("%s: directly" % other)
                continue
            for third in needed:
                if name in self.closure([third]):
                    lines.append("%s: through %s" % (other, third))
                    break
        self.say_all(lines, "not used")

    def cmd_best(self, name, count):
        self.say_all(["%s: %d for %s, %d days"
                      % (supplier, pieces, money(total), days)
                      for total, days, supplier, pieces
                      in self.best_offers(name, count)], "no offer")

    def cmd_plan(self, name, count):
        plan = self.plan(name, count)
        for step, times in plan.steps:
            self.say("make %d times %s (%d)"
                     % (times, step, times * self.parts[step].made))
        self.output.extend(self.purchase_lines(plan.missing, "missing"))

    def cmd_needs(self, name, count):
        plan = self.plan(name, count, use_stock=False)
        self.output.extend(self.purchase_lines(plan.missing, "need"))

    def cmd_low(self):
        if not self.parts:
            self.say("no parts")
            return
        ordered = self.ordered()
        lines = []
        for name in sorted(self.parts):
            part = self.parts[name]
            short = part.low - part.count - ordered.get(name, 0)
            if short <= 0:
                continue
            text = "%s: %d below %d" % (name, short, part.low)
            offers = self.best_offers(name, short)
            if part.made:
                text += ", make %d times" % -(-short // part.made)
            elif offers:
                total, _, supplier, pieces = offers[0]
                text += ", order %d from %s for %s" % (pieces, supplier,
                                                       money(total))
            else:
                text += ", no offer"
            lines.append(text)
        self.say_all(lines, "nothing low")

    def cmd_sales(self):
        if not self.sales:
            self.say("no sales")
            return

        def line(label, pieces, income, cost):
            gain = income - cost
            share = abs(gain) * 100 // income
            sign = "-" if gain < 0 and share else ""
            return "%s: %d sold, %s - %s = %s, %s%d%%" % (
                label, pieces, money(income), money(cost), money(gain),
                sign, share)

        order = sorted(self.sales, key=lambda n: (self.sales[n][2]
                                                  - self.sales[n][1], n))
        for name in order:
            self.say(line(name, *self.sales[name]))
        self.say(line("all", *map(sum, zip(*self.sales.values()))))

    def cmd_customers(self):
        rows = []
        for customer, (count, spent) in self.customers.items():
            favourite = min(spent, key=lambda n: (-spent[n], n))
            rows.append((-sum(spent.values()), customer, count, favourite))
        self.say_all(["%s: %s in %d sales, mostly %s"
                      % (customer, money(-total), count, favourite)
                      for total, customer, count, favourite in sorted(rows)],
                     "no sales")

    def cmd_classes(self):
        values = sorted((-part.value, name) for name, part in self.parts.items()
                        if part.value > 0)
        if not values:
            self.say("nothing of value")
            return
        total = -sum(v for v, _ in values)
        width = max(len(name) for _, name in values)
        before = 0
        for negative, name in values:
            value = -negative
            if before * 100 < total * 70:
                letter = "A"
            elif before * 100 < total * 90:
                letter = "B"
            else:
                letter = "C"
            self.say("%s %s %12s %d%%" % (letter, name.ljust(width), money(value),
                                          value * 100 // total))
            before += value


# ----------------------------------------------------------------- fields

def number(low, high):
    def check(word):
        if not re.fullmatch(r"[0-9]+", word):
            return None
        value = int(word)
        return value if low <= value <= high else None

    return check


def NAME(word):
    return word if re.fullmatch(r"[a-z][a-z0-9-]{0,15}", word) else None


def PRICE(word):
    found = re.fullmatch(r"([0-9]+)(?:\.([0-9]{2}))?", word)
    if not found:
        return None
    cents = int(found.group(1)) * 100 + int(found.group(2) or 0)
    return cents if 1 <= cents <= 9999999 else None


COUNT = number(1, 99999)

# command -> field checks
COMMANDS = {
    "part": (NAME, number(0, 99999)),
    "recipe": (NAME, COUNT),
    "supplier": (NAME, number(1, 99)),
    "offer": (NAME, NAME, COUNT, PRICE),
    "stock": (NAME, COUNT, PRICE),
    "order": (NAME, NAME, COUNT),
    "cancel": (COUNT,),
    "day": (number(1, 9999),),
    "make": (NAME, number(1, 999)),
    "build": (NAME, COUNT),
    "sell": (NAME, COUNT, PRICE, NAME),
    "scrap": (NAME, COUNT),
    "list": (), "lots": (NAME,), "history": (NAME,), "orders": (),
    "tree": (NAME,), "used": (NAME,), "best": (NAME, COUNT),
    "plan": (NAME, COUNT), "needs": (NAME, COUNT), "low": (), "sales": (),
    "customers": (), "classes": (),
}
# command -> what its first fields must name
REFERENCES = {name: ("part",) for name in
              ("recipe", "stock", "make", "build", "sell", "scrap", "lots",
               "history", "tree", "used", "best", "plan", "needs")}
REFERENCES["offer"] = REFERENCES["order"] = ("supplier", "part")
BLOCK_COMMANDS = {"recipe"}


def parse_fields(fields, checks):
    if len(fields) != len(checks):
        raise CommandError("wrong number of fields")
    values = []
    for field, check in zip(fields, checks):
        value = check(field)
        if value is None:
            raise CommandError("bad field %s" % field)
        values.append(value)
    return values


def execute(shop, words, body, closed):
    command = words[0]
    if command not in COMMANDS:
        raise CommandError("unknown command %s" % command)
    values = parse_fields(words[1:], COMMANDS[command])
    if command in BLOCK_COMMANDS and not closed:
        raise CommandError("%s without end" % command)
    for kind, value in zip(REFERENCES.get(command, ()), values):
        known = shop.parts if kind == "part" else shop.suppliers
        if value not in known:
            raise CommandError("no %s %s" % (kind, value))
    if command in BLOCK_COMMANDS:
        values.append(body)
    getattr(shop, "cmd_" + command)(*values)


def is_ignored(line):
    text = line.strip(" ")
    return not text or text.startswith("#")


def run(text):
    shop = Workshop()
    lines = enumerate(text.split("\n"), 1)
    for number_, line in lines:
        if is_ignored(line):
            continue
        words = line.split()
        body, closed = [], False
        if words[0] in BLOCK_COMMANDS:
            for inner_number, inner in lines:
                if inner.strip(" ") == "end":
                    closed = True
                    break
                if not is_ignored(inner):
                    body.append((inner_number, inner))
        try:
            execute(shop, words, body, closed)
        except CommandError as error:
            shop.say("line %d: %s" % (number_, error))
    return "".join(out + "\n" for out in shop.output)


def main():
    sys.setrecursionlimit(20000)
    sys.stdout.write(run(sys.stdin.read()))


if __name__ == "__main__":
    main()
