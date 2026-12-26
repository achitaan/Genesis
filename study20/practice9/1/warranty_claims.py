#!/usr/bin/env python3
"""Warranty desk: decide claims on sold goods and keep the spare parts.

The desk is a small command interpreter; "help" lists the commands and
"help claim" explains one of them.  Dates are written day/month/year.

A claim passes a series of checks.  The first one with an opinion decides
it; a claim that nobody objects to is repaired, or put on back order when
the part is not in stock.
"""

import calendar
import cmd
import shlex
import sys
from abc import ABC, abstractmethod
from collections import OrderedDict
from datetime import datetime
from types import SimpleNamespace

LABOUR_RATE = 4000          # cents per hour
GOODWILL_DAYS = 30
LEMON_CLAIMS = 3
WRITE_OFF_PERCENT = 60


class DeskError(Exception):
    pass


def euros(cents):
    return "%d.%02d" % divmod(cents, 100)


def to_cents(text):
    units, _, fraction = text.partition(".")
    if not units.isdecimal() or (fraction and not fraction.isdecimal()) or len(fraction) > 2:
        raise DeskError("bad amount %r" % text)
    return int(units) * 100 + int(fraction.ljust(2, "0"))


def to_number(text):
    if not text.isdecimal() or int(text) == 0:
        raise DeskError("expected a positive whole number, not %r" % text)
    return int(text)


def to_date(text):
    try:
        return datetime.strptime(text, "%d/%m/%Y").date()
    except ValueError:
        raise DeskError("bad date %r, use day/month/year" % text) from None


def show_date(day):
    return day.strftime("%d/%m/%Y")


def add_months(day, months):
    """The same day some months later, or the last day of a shorter month."""
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    month += 1
    return day.replace(year=year, month=month,
                       day=min(day.day, calendar.monthrange(year, month)[1]))


class Terms:
    """What the maker promises for a category of goods."""

    def __init__(self, parts, labour, excluded):
        self.parts = parts
        self.labour = labour
        self.excluded = excluded


class Product:
    def __init__(self, sku, title, price, terms):
        self.sku = sku
        self.title = title
        self.price = price
        self.terms = terms
        self.parts = {}


class Part:
    def __init__(self, name, cost, stock):
        self.name = name
        self.cost = cost
        self.stock = stock
        self.queue = []

    def restock(self, count):
        """Add stock and return the waiting claims that can now be repaired."""
        self.stock += count
        ready, self.queue = self.queue[:self.stock], self.queue[self.stock:]
        self.stock -= len(ready)
        return ready


class Unit:
    """One sold article, identified by its serial number."""

    def __init__(self, serial, product, sold, customer, extra=0):
        self.serial = serial
        self.product = product
        self.sold = sold
        self.customer = customer
        self.extra = extra
        self.claims = []
        self.replaced_by = None

    @property
    def parts_until(self):
        return add_months(self.sold, self.product.terms.parts + self.extra)

    @property
    def labour_until(self):
        return add_months(self.sold, self.product.terms.labour + self.extra)

    def honoured(self):
        return [c for c in self.claims if c.outcome.honoured]

    def spent(self):
        return sum(c.outcome.maker_pays for c in self.claims)


class Claim:
    def __init__(self, number, unit, day, part, hours, cause):
        self.number = number
        self.unit = unit
        self.day = day
        self.part = part
        self.hours = hours
        self.cause = cause
        self.outcome = None

    @property
    def labour(self):
        return self.hours * LABOUR_RATE


# Outcomes: each knows who pays what and how to tell the customer.

class Outcome(ABC):
    honoured = True
    maker_pays = 0
    customer_pays = 0

    @abstractmethod
    def describe(self):
        """One line for the customer."""


class Refusal(Outcome):
    honoured = False

    def __init__(self, reason):
        self.reason = reason

    def describe(self):
        return "refused: " + self.reason


class Repair(Outcome):
    label = "repair"

    def __init__(self, claim):
        self.maker_pays = claim.part.cost
        if claim.day <= claim.unit.labour_until:
            self.maker_pays += claim.labour
        else:
            self.customer_pays = claim.labour

    def describe(self):
        if self.customer_pays:
            return "%s, customer pays %s" % (self.label, euros(self.customer_pays))
        return self.label + " free of charge"


class GoodwillRepair(Repair):
    """Just out of warranty: the maker carries half of everything."""

    label = "goodwill repair"

    def __init__(self, claim):
        full = claim.part.cost + claim.labour
        self.maker_pays = full // 2
        self.customer_pays = full - self.maker_pays


class Replacement(Outcome):
    def __init__(self, claim, reason):
        self.maker_pays = claim.unit.product.price
        self.reason = reason

    def describe(self):
        return "replace the article, " + self.reason


class Superseded(Outcome):
    """A repair that was still waiting when the whole article was replaced."""

    def describe(self):
        return "repair dropped, article replaced"


# Checks: called with a claim, they return an outcome or None.

def check_history(claim):
    unit = claim.unit
    if claim.day < unit.sold:
        return Refusal("claimed before the sale")
    if unit.claims and claim.day < unit.claims[-1].day:
        return Refusal("dated before the previous claim")
    if any(c.part is claim.part and c in c.part.queue for c in unit.claims):
        return Refusal("a repair of the %s is already waiting" % claim.part.name)


def check_cause(claim):
    if claim.cause in claim.unit.product.terms.excluded:
        return Refusal("%s is not covered" % claim.cause)


def check_period(claim):
    late = (claim.day - claim.unit.parts_until).days
    if late > GOODWILL_DAYS:
        return Refusal("warranty ended on " + show_date(claim.unit.parts_until))
    if late > 0:
        if claim.unit.honoured():
            return Refusal("goodwill is for articles without earlier claims")
        return GoodwillRepair(claim)


def check_lemon(claim):
    same = sum(c.part is claim.part for c in claim.unit.honoured()) + 1
    if same >= LEMON_CLAIMS:
        return Replacement(claim, "the %s failed %d times" % (claim.part.name, same))


def check_write_off(claim):
    total = claim.unit.spent() + Repair(claim).maker_pays
    if total * 100 > claim.unit.product.price * WRITE_OFF_PERCENT:
        return Replacement(claim, "repairs would come to %s" % euros(total))


CHECKS = [check_history, check_cause, check_period, check_lemon, check_write_off]


def decide(claim):
    outcomes = (check(claim) for check in CHECKS)
    return next((o for o in outcomes if o is not None), None) or Repair(claim)


class WarrantyDesk(cmd.Cmd):
    prompt = ""
    use_rawinput = False
    doc_header = "Commands"

    def __init__(self, stdin, stdout):
        super().__init__(stdin=stdin, stdout=stdout)
        self.data = SimpleNamespace(terms={}, products={}, units=OrderedDict(), claims=[])

    # Plumbing

    def say(self, text, *values):
        self.stdout.write((text % values if values else text) + "\n")

    def onecmd(self, line):
        try:
            return super().onecmd(line)
        except DeskError as error:
            self.say("! %s", error)

    def emptyline(self):
        """Do nothing; cmd would repeat the last command."""

    def default(self, line):
        if line == "EOF":
            return True
        if not line.startswith("#"):
            raise DeskError("unknown command %r" % line.split()[0])

    def arguments(self, line, *names):
        """Split a line into exactly the named arguments."""
        try:
            words = shlex.split(line)
        except ValueError:
            raise DeskError("a quotation mark is missing") from None
        if len(words) != len(names):
            raise DeskError("expected: " + " ".join(names).upper())
        return words

    def lookup(self, kind, key):
        table = getattr(self.data, kind)
        if key not in table:
            raise DeskError("%s %r not found" % (kind.rstrip("s"), key))
        return table[key]

    def part(self, product, name):
        if name not in product.parts:
            raise DeskError("%s has no part %r" % (product.sku, name))
        return product.parts[name]

    # Commands

    def do_terms(self, line):
        """terms CATEGORY PARTS LABOUR EXCLUDED
        Set months of cover for parts and labour; EXCLUDED causes are
        separated by commas, or '-' for none."""
        category, parts, labour, excluded = self.arguments(
            line, "category", "parts", "labour", "excluded")
        terms = Terms(to_number(parts), to_number(labour), set(excluded.split(",")) - {"-"})
        if terms.labour > terms.parts:
            raise DeskError("labour cannot be covered for longer than parts")
        self.data.terms[category] = terms

    def do_product(self, line):
        """product SKU TITLE PRICE CATEGORY
        Add an article to the catalogue."""
        sku, title, price, category = self.arguments(line, "sku", "title", "price", "category")
        if sku in self.data.products:
            raise DeskError("product %s exists" % sku)
        terms = self.lookup("terms", category)
        self.data.products[sku] = Product(sku, title, to_cents(price), terms)

    def do_part(self, line):
        """part SKU NAME COST STOCK
        Add a spare part for an article."""
        sku, name, cost, stock = self.arguments(line, "sku", "name", "cost", "stock")
        product = self.lookup("products", sku)
        if name in product.parts:
            raise DeskError("%s already has a part %r" % (sku, name))
        product.parts[name] = Part(name, to_cents(cost), 0 if stock == "0" else to_number(stock))

    def do_sell(self, line):
        """sell SERIAL SKU DATE CUSTOMER
        Register a sale; the warranty starts on that day."""
        serial, sku, day, customer = self.arguments(line, "serial", "sku", "date", "customer")
        self.register(Unit(serial, self.lookup("products", sku), to_date(day), customer))

    def register(self, unit):
        if unit.serial in self.data.units:
            raise DeskError("serial number %s exists" % unit.serial)
        self.data.units[unit.serial] = unit
        self.say("%s sold to %s, parts until %s, labour until %s", unit.serial,
                 unit.customer, show_date(unit.parts_until), show_date(unit.labour_until))

    def do_extend(self, line):
        """extend SERIAL MONTHS DATE
        Sell extra months of cover, possible while parts are covered."""
        serial, months, day = self.arguments(line, "serial", "months", "date")
        unit = self.lookup("units", serial)
        if to_date(day) > unit.parts_until:
            raise DeskError("cover of %s has run out" % serial)
        unit.extra += to_number(months)
        self.say("%s extended, parts until %s", serial, show_date(unit.parts_until))

    def do_claim(self, line):
        """claim SERIAL DATE PART HOURS CAUSE
        Decide a claim for a broken part that takes HOURS to replace."""
        serial, day, name, hours, cause = self.arguments(
            line, "serial", "date", "part", "hours", "cause")
        unit = self.lookup("units", serial)
        if unit.replaced_by:
            raise DeskError("%s was replaced by %s" % (serial, unit.replaced_by.serial))
        claim = Claim(len(self.data.claims) + 1, unit, to_date(day),
                      self.part(unit.product, name), to_number(hours), cause)
        claim.outcome = decide(claim)
        self.data.claims.append(claim)
        unit.claims.append(claim)
        self.say("claim %d on %s: %s", claim.number, serial, claim.outcome.describe())
        if isinstance(claim.outcome, Replacement):
            self.replace(unit)
        elif claim.outcome.honoured:
            if claim.part.stock:
                claim.part.stock -= 1
            else:
                claim.part.queue.append(claim)
                self.say("  no %s in stock, place %d in the queue", name, len(claim.part.queue))

    def replace(self, unit):
        """Hand over a new article that keeps the old warranty dates."""
        for part in unit.product.parts.values():
            for claim in [c for c in part.queue if c.unit is unit]:
                part.queue.remove(claim)
                claim.outcome = Superseded()
        serial = unit.serial + "-R"
        unit.replaced_by = Unit(serial, unit.product, unit.sold, unit.customer, unit.extra)
        self.say("  new serial number:")
        self.register(unit.replaced_by)

    def do_restock(self, line):
        """restock SKU PART COUNT
        Take in spare parts and serve the claims that wait for them."""
        sku, name, count = self.arguments(line, "sku", "part", "count")
        part = self.part(self.lookup("products", sku), name)
        for claim in part.restock(to_number(count)):
            self.say("claim %d on %s can be repaired now", claim.number, claim.unit.serial)
        self.say("%s %s: %d in stock, %d waiting", sku, name, part.stock, len(part.queue))

    def do_history(self, line):
        """history SERIAL
        Show an article with all its claims."""
        [serial] = self.arguments(line, "serial")
        unit = self.lookup("units", serial)
        self.say("%s %s, %s", serial, unit.product.title, unit.customer)
        for claim in unit.claims:
            self.say("  %s %-10s %-8s %s", show_date(claim.day), claim.part.name,
                     claim.cause, claim.outcome.describe())
        if unit.replaced_by:
            self.say("  replaced by %s", unit.replaced_by.serial)
        elif not unit.claims:
            self.say("  no claims")

    def do_costs(self, line):
        """costs
        What the claims have cost the maker, per article."""
        self.arguments(line)
        self.say("%-10s%7s%9s%12s", "article", "claims", "refused", "cost")
        for sku, product in sorted(self.data.products.items()):
            claims = [c for c in self.data.claims if c.unit.product is product]
            refused = sum(not c.outcome.honoured for c in claims)
            cost = sum(c.outcome.maker_pays for c in claims)
            self.say("%-10s%7d%9d%12s", sku, len(claims), refused, euros(cost))

    def do_quit(self, line):
        """quit
        Leave the desk."""
        return True


if __name__ == "__main__":
    WarrantyDesk(sys.stdin, sys.stdout).cmdloop()
