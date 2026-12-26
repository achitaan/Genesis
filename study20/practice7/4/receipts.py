"""Ring up baskets at a shop till, applying promotions, loyalty points and stock control."""
import sys
from collections import Counter, OrderedDict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def cents(value):
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def money(text):
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise TillError(f"'{text}' is not an amount") from None
    if not value.is_finite() or value < 0:
        raise TillError(f"amount out of range: {text}")
    return cents(value)


def positive_int(text):
    if not text.isdecimal() or int(text) == 0:
        raise TillError(f"'{text}' is not a positive whole number")
    return int(text)


class TillError(Exception):
    pass


class OutOfStock(TillError):
    pass


class Product:
    def __init__(self, sku, name, price, group, stock):
        self.sku = sku
        self.name = name
        self.price = price
        self.group = group
        self.stock = stock
        self.sold = 0


class Promotion:
    """Base class; subclasses return (label, saving) pairs for a basket."""

    registry = {}
    keyword = None

    def __init_subclass__(cls, **kwargs):
        super().__init_subclass__(**kwargs)
        Promotion.registry[cls.keyword] = cls

    def savings(self, basket, catalogue):
        raise NotImplementedError


class MultiBuy(Promotion):
    keyword = "multibuy"

    def __init__(self, sku, take, pay):
        self.sku = sku
        self.take = positive_int(take)
        self.pay = positive_int(pay)
        if self.pay >= self.take:
            raise TillError("multibuy must charge for fewer than are taken")

    def savings(self, basket, catalogue):
        groups = basket[self.sku] // self.take
        if groups:
            product = catalogue[self.sku]
            yield (f"{self.take} for {self.pay} {product.name}",
                   groups * (self.take - self.pay) * product.price)


class GroupDiscount(Promotion):
    keyword = "percent"

    def __init__(self, group, rate):
        self.group = group
        self.rate = money(rate)
        if not 0 < self.rate <= 100:
            raise TillError("percentage must be between 0 and 100")

    def savings(self, basket, catalogue):
        total = sum((catalogue[s].price * n for s, n in basket.items() if catalogue[s].group == self.group), ZERO)
        if total:
            yield f"{self.rate.normalize():f}% off {self.group}", cents(total * self.rate / 100)


class MealDeal(Promotion):
    keyword = "bundle"

    def __init__(self, price, *skus):
        if len(skus) < 2:
            raise TillError("a bundle needs at least two items")
        self.price = money(price)
        self.skus = skus

    def savings(self, basket, catalogue):
        count = min(basket[s] for s in self.skus)
        full = sum(catalogue[s].price for s in self.skus)
        if count and full > self.price:
            names = " + ".join(catalogue[s].name for s in self.skus)
            yield f"deal: {names}", count * (full - self.price)


class Shop:
    def __init__(self):
        self.catalogue = OrderedDict()
        self.promotions = []
        self.points = Counter()
        self.takings = {"cash": ZERO, "card": ZERO}
        self.receipts = 0
        self.basket = None
        self.member = None

    def product(self, sku):
        try:
            return self.catalogue[sku]
        except KeyError:
            raise TillError(f"unknown item {sku}") from None

    def handle(self, words):
        verb, args = words[0], words[1:]
        match verb, args:
            case "item", [sku, price, group, stock, *name] if name:
                if sku in self.catalogue:
                    raise TillError(f"item {sku} already listed")
                self.catalogue[sku] = Product(sku, " ".join(name), money(price), group, positive_int(stock))
            case "promo", [kind, *details]:
                self.add_promotion(kind, details)
            case "open", [*member]:
                if self.basket is not None:
                    raise TillError("previous basket still open")
                self.basket = Counter()
                self.member = member[0] if member else None
            case "scan" | "void", [sku, *rest]:
                self.scan(verb, sku, positive_int(rest[0]) if rest else 1)
            case "pay", [method, *tendered]:
                self.pay(method, tendered)
            case "restock", [sku, amount]:
                self.product(sku).stock += positive_int(amount)
            case _:
                raise TillError(f"cannot do '{' '.join(words)}'")

    def add_promotion(self, kind, details):
        cls = Promotion.registry.get(kind)
        if cls is None:
            raise TillError(f"no such promotion type {kind}")
        try:
            promo = cls(*details)
        except TypeError:
            raise TillError(f"wrong details for {kind}") from None
        needed = [promo.sku] if isinstance(promo, MultiBuy) else getattr(promo, "skus", [])
        for sku in needed:
            self.product(sku)
        self.promotions.append(promo)

    def scan(self, verb, sku, amount):
        if self.basket is None:
            raise TillError("no open basket")
        product = self.product(sku)
        if verb == "void":
            if self.basket[sku] < amount:
                raise TillError(f"only {self.basket[sku]} x {product.name} in basket")
            self.basket[sku] -= amount
            return
        available = product.stock - self.basket[sku]
        if amount > available:
            raise OutOfStock(f"only {available} x {product.name} left")
        self.basket[sku] += amount

    def price_basket(self):
        lines, gross = [], ZERO
        for sku, count in self.basket.items():
            if count:
                product = self.catalogue[sku]
                value = product.price * count
                gross += value
                lines.append((f"{count} x {product.name}", value))
        saved = ZERO
        for promo in self.promotions:
            for label, amount in promo.savings(self.basket, self.catalogue):
                amount = min(amount, gross - saved)
                saved += amount
                lines.append((label, -amount))
        return lines, gross - saved, saved

    def pay(self, method, tendered):
        if self.basket is None or not +self.basket:
            raise TillError("nothing to pay for")
        if method not in self.takings:
            raise TillError(f"we do not accept {method}")
        lines, due, saved = self.price_basket()
        change = None
        if method == "cash":
            if not tendered:
                raise TillError("cash payment needs an amount")
            given = money(tendered[0])
            # Cash totals are rounded to the nearest five cents.
            due = (due * 20).quantize(Decimal(1), rounding=ROUND_HALF_UP) / 20
            due = cents(due)
            if given < due:
                raise TillError(f"{given} is not enough for {due}")
            change = given - due
        self.receipts += 1
        self.print_receipt(lines, due, saved, method, change)
        for sku, count in self.basket.items():
            self.catalogue[sku].stock -= count
            self.catalogue[sku].sold += count
        self.takings[method] += due
        self.basket = None

    def print_receipt(self, lines, due, saved, method, change):
        print(f"--- receipt {self.receipts:03d} ---")
        for label, value in lines:
            print(f"{label:<34.34}{value:>8}")
        print(f"{'TOTAL (' + method + ')':<34}{due:>8}")
        if change is not None:
            print(f"{'change':<34}{change:>8}")
        if saved:
            print(f"You saved {saved} today.")
        if self.member:
            earned = int(due)
            before = self.points[self.member]
            self.points[self.member] += earned
            print(f"Member {self.member}: +{earned} points, {before + earned} in total")
            if before // 50 < (before + earned) // 50:
                print("A free coffee is waiting for you!")

    def close(self):
        print("=== end of day ===")
        print(f"Receipts: {self.receipts}")
        for method, total in self.takings.items():
            print(f"{method:<6}{total:>9}")
        print(f"{'all':<6}{sum(self.takings.values()):>9}")
        best = sorted((p for p in self.catalogue.values() if p.sold), key=lambda p: (-p.sold, p.sku))[:3]
        if best:
            print("Best sellers:", ", ".join(f"{p.name} ({p.sold})" for p in best))
        low = [p for p in self.catalogue.values() if p.stock <= 3]
        for product in sorted(low, key=lambda p: p.stock):
            print(f"Reorder {product.sku} {product.name}: {product.stock} left")


def main():
    shop = Shop()
    log = []
    for number, line in enumerate(sys.stdin, 1):
        words = line.split("#", 1)[0].split()
        if not words:
            continue
        try:
            shop.handle(words)
        except OutOfStock as error:
            print(f"** line {number}: out of stock: {error}")
        except TillError as error:
            log.append(f"line {number}: {error}")
    if shop.basket is not None:
        log.append("a basket was left open at closing time")
    shop.close()
    if log:
        print("Till log:", *log, sep="\n  ")


if __name__ == "__main__":
    main()
