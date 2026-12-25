#!/usr/bin/env python3
"""Keep the parts, recipes, purchases and sales of a workshop."""

import re
import sys

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,15}")
PRICE_RE = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?")


class CommandError(Exception):
    """An error to be reported for the current line."""


def money(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02}"


def times_needed(pieces, per_time):
    return -(-pieces // per_time)


# ---------------------------------------------------------------- objects

class Lot:
    def __init__(self, day, count, value, source):
        self.day, self.count, self.value, self.source = day, count, value, source


class Part:
    def __init__(self, name, low):
        self.name, self.low = name, low
        self.lots = []     # oldest first
        self.history = []  # lines of text
        self.count = 0
        self.recipe = None  # (pieces made, [(count, part name)])

    def value(self):
        return sum(lot.value for lot in self.lots)

    def add(self, lot, what):
        self.lots.append(lot)
        self.count += lot.count
        self.history.append(f"day {lot.day}: +{lot.count} = {self.count}, {what}")

    def take(self, pieces, day, what):
        """Take pieces from the oldest lots and return their value."""
        self.count -= pieces
        self.history.append(f"day {day}: -{pieces} = {self.count}, {what}")
        value, used_up = 0, 0
        for lot in self.lots:
            if pieces >= lot.count:
                pieces -= lot.count
                value += lot.value
                used_up += 1
            else:
                if pieces:
                    share = lot.value * pieces // lot.count
                    lot.value -= share
                    lot.count -= pieces
                    value += share
                    pieces = 0
                break
        del self.lots[:used_up]
        return value


class Order:
    def __init__(self, number, count, part, supplier, total, day):
        self.number, self.count, self.part = number, count, part
        self.supplier, self.total, self.day = supplier, total, day
        self.state = "open"

    def describe(self):
        return (f"order {self.number}: {self.count} {self.part} from {self.supplier} "
                f"for {money(self.total)}, day {self.day}")


class Sales:
    """Sums over sales of one part or to one customer."""

    def __init__(self):
        self.pieces = self.income = self.cost = self.number = 0
        self.spent_on = {}  # part -> money, for customers


class Plan:
    """What must be done to make pieces of a part from what is there."""

    def __init__(self, parts, available):
        self.parts = parts
        self.available = available  # pieces not given away yet
        self.steps = []             # (times, part name)
        self.missing = {}

    def make(self, name, pieces):
        per_time, lines = self.parts[name].recipe
        times = times_needed(pieces, per_time)
        for count, component in lines:
            self.get(component, times * count)
        self.steps.append((times, name))
        self.available[name] = self.available.get(name, 0) + times * per_time - pieces

    def get(self, name, pieces):
        taken = min(self.available.get(name, 0), pieces)
        if taken:
            self.available[name] -= taken
            pieces -= taken
        if not pieces:
            return
        if self.parts[name].recipe:
            self.make(name, pieces)
        else:
            self.missing[name] = self.missing.get(name, 0) + pieces


# ---------------------------------------------------------------- fields

def name_field(text):
    if NAME_RE.fullmatch(text):
        return text
    raise CommandError(f"bad field {text}")


def number_field(low, high):
    def parse(text):
        if re.fullmatch(r"[0-9]+", text) and low <= int(text) <= high:
            return int(text)
        raise CommandError(f"bad field {text}")
    return parse


def price_field(text):
    found = PRICE_RE.fullmatch(text)
    if found:
        cents = int(found.group(1)) * 100 + int(found.group(2) or 0)
        if 1 <= cents <= 9999999:
            return cents
    raise CommandError(f"bad field {text}")


# Kinds of fields; PART and SUPPLIER must exist, NAME need not.
PART = ("part", name_field)
SUPPLIER = ("supplier", name_field)
NAME = (None, name_field)
COUNT = (None, number_field(1, 99999))
PRICE = (None, price_field)

COMMANDS = {
    "part": (NAME, (None, number_field(0, 99999))),
    "supplier": (NAME, (None, number_field(1, 99))),
    "offer": (SUPPLIER, PART, COUNT, PRICE),
    "stock": (PART, COUNT, PRICE),
    "order": (SUPPLIER, PART, COUNT),
    "cancel": ((None, number_field(1, 99999)),),
    "day": ((None, number_field(1, 9999)),),
    "make": (PART, (None, number_field(1, 999))),
    "build": (PART, COUNT),
    "sell": (PART, COUNT, PRICE, NAME),
    "scrap": (PART, COUNT),
    "list": (), "lots": (PART,), "history": (PART,), "orders": (), "tree": (PART,),
    "used": (PART,), "best": (PART, COUNT), "plan": (PART, COUNT),
    "needs": (PART, COUNT), "low": (), "sales": (), "customers": (), "classes": (),
}


def parse_fields(kinds, fields):
    if len(fields) != len(kinds):
        raise CommandError("wrong number of fields")
    return [parse(field) for (_, parse), field in zip(kinds, fields)]


# ---------------------------------------------------------------- workshop

class Workshop:
    def __init__(self, out):
        self.out = out
        self.today = 1
        self.parts = {}
        self.suppliers = {}  # name -> days
        self.offers = {}     # part -> supplier -> {count: price}
        self.orders = []     # order N is at index N - 1
        self.part_sales = {}
        self.customer_sales = {}

    def emit(self, text):
        self.out.append(text)

    def require(self, kind, name):
        known = self.parts if kind == "part" else self.suppliers
        if name not in known:
            raise CommandError(f"no {kind} {name}")

    def execute(self, word, fields):
        if word not in COMMANDS:
            raise CommandError(f"unknown command {word}")
        kinds = COMMANDS[word]
        arguments = parse_fields(kinds, fields)
        for (kind, _), value in zip(kinds, arguments):
            if kind:
                self.require(kind, value)
        getattr(self, "do_" + word)(*arguments)

    # -- recipes

    def define_recipe(self, number, fields, body, ended):
        """Handle a recipe block; `body` holds (line number, fields)."""
        try:
            name, per_time = parse_fields((NAME, COUNT), fields)
            if not ended:
                raise CommandError("recipe without end")
            self.require("part", name)
        except CommandError as error:
            self.emit(f"line {number}: {error}")
            return
        lines, seen, failed = [], set(), False
        for line_number, line_fields in body:
            try:
                count, component = parse_fields((COUNT, NAME), line_fields)
                self.require("part", component)
                if component in seen:
                    raise CommandError(f"{component} is there twice")
            except CommandError as error:
                self.emit(f"line {line_number}: {error}")
                failed = True
                continue
            seen.add(component)
            lines.append((count, component))
        if failed:
            return
        if not lines:
            self.emit(f"line {number}: recipe is empty")
        elif name in seen or any(name in self.needed_for(c) for c in seen):
            self.emit(f"line {number}: {name} would need itself")
        else:
            self.parts[name].recipe = (per_time, lines)

    def components(self, name):
        recipe = self.parts[name].recipe
        return [component for _, component in recipe[1]] if recipe else []

    def needed_for(self, name):
        """All parts needed to make `name`, directly or not."""
        found = set()
        stack = [name]
        while stack:
            for component in self.components(stack.pop()):
                if component not in found:
                    found.add(component)
                    stack.append(component)
        return found

    def require_recipe(self, name):
        if not self.parts[name].recipe:
            raise CommandError(f"{name} has no recipe")

    # -- base data

    def do_part(self, name, low):
        if name in self.parts:
            self.parts[name].low = low
        else:
            self.parts[name] = Part(name, low)

    def do_supplier(self, name, days):
        self.suppliers[name] = days

    def do_offer(self, supplier, part, count, price):
        self.offers.setdefault(part, {}).setdefault(supplier, {})[count] = price

    # -- buying

    @staticmethod
    def price_for(offers, pieces):
        counting = [count for count in offers if count <= pieces]
        return offers[max(counting)] if counting else None

    def best_ways(self, part, pieces):
        """(total, days, supplier, number) for every supplier, best first."""
        ways = []
        for supplier, offers in self.offers.get(part, {}).items():
            numbers = [count for count in offers if count > pieces]
            if self.price_for(offers, pieces) is not None:
                numbers.append(pieces)
            total, number = min((n * self.price_for(offers, n), n) for n in numbers)
            ways.append((total, self.suppliers[supplier], supplier, number))
        return sorted(ways)

    def do_best(self, part, pieces):
        lines = [f"{supplier}: {number} for {money(total)}, {days} days"
                 for total, days, supplier, number in self.best_ways(part, pieces)]
        self.out.extend(lines or ["no offer"])

    def do_stock(self, name, count, price):
        self.parts[name].add(Lot(self.today, count, count * price, "stock"), "stock")

    def do_order(self, supplier, part, count):
        price = self.price_for(self.offers.get(part, {}).get(supplier, {}), count)
        if price is None:
            raise CommandError(f"{supplier} does not sell {count} {part}")
        order = Order(len(self.orders) + 1, count, part, supplier, count * price,
                      self.today + self.suppliers[supplier])
        self.orders.append(order)
        self.emit(order.describe())

    def do_cancel(self, number):
        if number > len(self.orders):
            raise CommandError(f"no order {number}")
        order = self.orders[number - 1]
        if order.state != "open":
            raise CommandError(f"order {number} {'has arrived' if order.state == 'arrived' else 'is cancelled'}")
        order.state = "cancelled"

    def open_orders(self):
        return sorted((o for o in self.orders if o.state == "open"),
                      key=lambda o: (o.day, o.number))

    def do_orders(self):
        self.out.extend([o.describe() for o in self.open_orders()] or ["no orders"])

    def do_day(self, day):
        if day <= self.today:
            raise CommandError(f"day {day} is over")
        for order in self.open_orders():
            if order.day > day:
                break
            source = f"order {order.number}"
            self.parts[order.part].add(Lot(order.day, order.count, order.total, source), source)
            order.state = "arrived"
            self.emit(f"day {order.day}: {source}, {order.count} {order.part}")
        self.today = day

    # -- making and selling

    def make_batch(self, name, times):
        per_time, lines = self.parts[name].recipe
        value = sum(self.parts[component].take(times * count, self.today, f"for {name}")
                    for count, component in lines)
        self.parts[name].add(Lot(self.today, times * per_time, value, "made"), "made")
        self.emit(f"made {times * per_time} {name} for {money(value)}")

    def do_make(self, name, times):
        self.require_recipe(name)
        for count, component in self.parts[name].recipe[1]:
            short = times * count - self.parts[component].count
            if short > 0:
                raise CommandError(f"{short} {component} missing")
        self.make_batch(name, times)

    def require_pieces(self, name, count):
        there = self.parts[name].count
        if count > there:
            raise CommandError(f"only {there} {name} there")

    def do_sell(self, name, count, price, customer):
        self.require_pieces(name, count)
        cost = self.parts[name].take(count, self.today, f"sold to {customer}")
        total = count * price
        for table, key in ((self.part_sales, name), (self.customer_sales, customer)):
            sales = table.setdefault(key, Sales())
            sales.pieces += count
            sales.income += total
            sales.cost += cost
            sales.number += 1
            sales.spent_on[name] = sales.spent_on.get(name, 0) + total
        self.emit(f"sold for {money(total)}, gain {money(total - cost)}")

    def do_scrap(self, name, count):
        self.require_pieces(name, count)
        self.emit(f"lost {money(self.parts[name].take(count, self.today, 'scrapped'))}")

    # -- planning

    def make_plan(self, name, count, use_stock=True):
        self.require_recipe(name)
        available = {n: p.count for n, p in self.parts.items()} if use_stock else {}
        plan = Plan(self.parts, available)
        plan.make(name, count)
        return plan

    def buying_lines(self, missing, word):
        total, days, possible = 0, 0, True
        for part in sorted(missing):
            pieces = missing[part]
            ways = self.best_ways(part, pieces)
            if ways:
                cost, wait, supplier, number = ways[0]
                total += cost
                days = max(days, wait)
                self.emit(f"{word} {pieces} {part}: order {number} from {supplier} for {money(cost)}")
            else:
                possible = False
                self.emit(f"{word} {pieces} {part}: no offer")
        if not missing:
            self.emit("nothing missing")
        elif possible:
            self.emit(f"cost {money(total)}, {days} days")
        else:
            self.emit("cannot be bought")

    def do_plan(self, name, count):
        plan = self.make_plan(name, count)
        for times, part in plan.steps:
            self.emit(f"make {times} times {part} ({times * self.parts[part].recipe[0]})")
        self.buying_lines(plan.missing, "missing")

    def do_needs(self, name, count):
        self.buying_lines(self.make_plan(name, count, use_stock=False).missing, "need")

    def do_build(self, name, count):
        plan = self.make_plan(name, count)
        if plan.missing:
            first = min(plan.missing)
            raise CommandError(f"{plan.missing[first]} {first} missing")
        for times, part in plan.steps:
            self.make_batch(part, times)

    # -- reports

    def ordered(self):
        """part -> pieces on their way"""
        pieces = {}
        for order in self.open_orders():
            pieces[order.part] = pieces.get(order.part, 0) + order.count
        return pieces

    def do_list(self):
        if not self.parts:
            self.emit("no parts")
            return
        width = max(map(len, list(self.parts) + ["total"]))
        ordered = self.ordered()
        total_count = total_value = 0
        for name in sorted(self.parts):
            part = self.parts[name]
            value, coming = part.value(), ordered.get(name, 0)
            total_count += part.count
            total_value += value
            line = f"{name:<{width}} {part.count:>8} {money(value):>12}"
            if coming:
                line += f", {coming} ordered"
            if part.count + coming < part.low:
                line += ", low"
            self.emit(line)
        self.emit(f"{'total':<{width}} {total_count:>8} {money(total_value):>12}")

    def do_lots(self, name):
        lines = [f"day {lot.day}: {lot.count} for {money(lot.value)}, {lot.source}"
                 for lot in self.parts[name].lots]
        self.out.extend(lines or ["no lots"])

    def do_history(self, name):
        self.out.extend(self.parts[name].history or ["no history"])

    def do_tree(self, name):
        stack = [(name, "", 0)]
        while stack:
            part, prefix, depth = stack.pop()
            recipe = self.parts[part].recipe
            gives = f" (gives {recipe[0]})" if recipe and recipe[0] > 1 else ""
            self.emit(f"{'  ' * depth}{prefix}{part}{gives}")
            if recipe:
                stack.extend((c, f"{n} ", depth + 1) for n, c in reversed(recipe[1]))

    def do_used(self, name):
        needs = {other: self.needed_for(other) for other in self.parts}
        lines = []
        for other in sorted(self.parts):
            if name not in needs[other]:
                continue
            components = self.components(other)
            if name in components:
                lines.append(f"{other}: directly")
            else:
                third = next(c for c in components if name in needs[c])
                lines.append(f"{other}: through {third}")
        self.out.extend(lines or ["not used"])

    def do_low(self):
        if not self.parts:
            self.emit("no parts")
            return
        ordered = self.ordered()
        lines = []
        for name in sorted(self.parts):
            part = self.parts[name]
            short = part.low - part.count - ordered.get(name, 0)
            if short <= 0:
                continue
            line = f"{name}: {short} below {part.low}"
            ways = self.best_ways(name, short)
            if part.recipe:
                line += f", make {times_needed(short, part.recipe[0])} times"
            elif ways:
                total, _, supplier, number = ways[0]
                line += f", order {number} from {supplier} for {money(total)}"
            else:
                line += ", no offer"
            lines.append(line)
        self.out.extend(lines or ["nothing low"])

    def do_sales(self):
        if not self.part_sales:
            self.emit("no sales")
            return

        def line(title, pieces, income, cost):
            gain = income - cost
            share = abs(gain) * 100 // income
            sign = "-" if gain < 0 and share else ""
            return (f"{title}: {pieces} sold, {money(income)} - {money(cost)} = "
                    f"{money(gain)}, {sign}{share}%")

        ranked = sorted(self.part_sales.items(), key=lambda i: (i[1].cost - i[1].income, i[0]))
        for name, sales in ranked:
            self.emit(line(name, sales.pieces, sales.income, sales.cost))
        everything = self.part_sales.values()
        self.emit(line("all", sum(s.pieces for s in everything),
                       sum(s.income for s in everything), sum(s.cost for s in everything)))

    def do_customers(self):
        if not self.customer_sales:
            self.emit("no sales")
            return
        ranked = sorted(self.customer_sales.items(), key=lambda i: (-i[1].income, i[0]))
        for name, sales in ranked:
            favourite = min(sales.spent_on, key=lambda p: (-sales.spent_on[p], p))
            self.emit(f"{name}: {money(sales.income)} in {sales.number} sales, mostly {favourite}")

    def do_classes(self):
        values = {name: part.value() for name, part in self.parts.items()}
        ranked = sorted((n for n in values if values[n] > 0), key=lambda n: (-values[n], n))
        if not ranked:
            self.emit("nothing of value")
            return
        total = sum(values.values())
        width = max(map(len, ranked))
        before = 0
        for name in ranked:
            value = values[name]
            group = "A" if before * 100 < 70 * total else "B" if before * 100 < 90 * total else "C"
            self.emit(f"{group} {name:<{width}} {money(value):>12} {value * 100 // total}%")
            before += value


def main():
    sys.setrecursionlimit(100000)
    lines = sys.stdin.read().split("\n")
    out = []
    workshop = Workshop(out)
    index = 0
    while index < len(lines):
        fields = lines[index].split()
        number = index + 1
        index += 1
        if not fields or fields[0].startswith("#"):
            continue
        if fields[0] == "recipe":
            body, ended = [], False
            while index < len(lines):
                words = lines[index].split()
                index += 1
                if words == ["end"]:
                    ended = True
                    break
                if words and not words[0].startswith("#"):
                    body.append((index, words))
            workshop.define_recipe(number, fields[1:], body, ended)
            continue
        try:
            workshop.execute(fields[0], fields[1:])
        except CommandError as error:
            out.append(f"line {number}: {error}")
    sys.stdout.write("".join(line + "\n" for line in out))


if __name__ == "__main__":
    main()
