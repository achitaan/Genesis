"""Rule-based discount engine.

Products, customers and rules are declared first; baskets are then priced:

    product SKU PRICE CATEGORY Name...
    customer NAME [TAG...]
    rule ID [priority N] [exclusive] [limit AMOUNT] when CONDITION then ACTION
    drop RULE
    basket CUSTOMER [code CODE] : SKU*QTY SKU*QTY ...
    rules / summary

CONDITION   always, or comparisons joined by "and", "or", "not" and brackets:
            total >= 50, items > 3, category:books >= 2, sku:PEN = 1,
            tag:vip, code:SPRING
ACTION      N% off all|category:X|sku:Y
            AMOUNT off all|category:X|sku:Y
            buy N get M free category:X|sku:Y
"""

from __future__ import annotations

import operator
import re
import sys
from abc import ABC, abstractmethod
from collections import Counter
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
HUNDRED = Decimal(100)
TOKEN = re.compile(r"\s*(>=|<=|!=|[()<>=]|[^\s()<>=!]+)")
COMPARATORS: dict[str, Callable[[Decimal, Decimal], bool]] = {
    ">=": operator.ge,
    "<=": operator.le,
    "!=": operator.ne,
    ">": operator.gt,
    "<": operator.lt,
    "=": operator.eq,
}


class RuleError(Exception):
    """Invalid declaration or basket."""


def parse_amount(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise RuleError(f"bad amount {text!r}") from None
    if not amount.is_finite() or amount < 0:
        raise RuleError(f"bad amount {text!r}")
    return amount


def parse_count(text: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise RuleError(f"bad quantity {text!r}")
    return int(text)


def money(amount: Decimal) -> Decimal:
    return amount.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Product:
    sku: str
    price: Decimal
    category: str
    name: str


@dataclass
class BasketLine:
    """One product in a basket, with the discount granted so far."""

    product: Product
    quantity: int
    discount: Decimal = ZERO

    @property
    def gross(self) -> Decimal:
        return self.product.price * self.quantity

    @property
    def net(self) -> Decimal:
        return self.gross - self.discount


@dataclass
class Basket:
    customer: str
    tags: frozenset[str]
    code: str | None
    lines: list[BasketLine]

    @property
    def net(self) -> Decimal:
        return sum((line.net for line in self.lines), ZERO)

    @property
    def gross(self) -> Decimal:
        return sum((line.gross for line in self.lines), ZERO)


@dataclass(frozen=True)
class Selector:
    """Chooses basket lines: everything, a category, or a single product."""

    kind: str
    value: str = ""

    @classmethod
    def parse(cls, text: str) -> Selector:
        kind, colon, value = text.partition(":")
        if text == "all" or (kind in ("category", "sku") and value):
            return cls(kind, value)
        raise RuleError(f"bad target {text!r}")

    def select(self, basket: Basket) -> list[BasketLine]:
        return [line for line in basket.lines if self.accepts(line.product)]

    def accepts(self, product: Product) -> bool:
        return self.kind == "all" or getattr(product, self.kind) == self.value


# ---------------------------------------------------------------- conditions

Condition = Callable[[Basket], bool]


class ConditionParser:
    """Recursive-descent parser producing predicates over baskets."""

    def __init__(self, text: str) -> None:
        self.tokens = TOKEN.findall(text)
        self.position = 0

    def parse(self) -> Condition:
        condition = self.disjunction()
        if self.position < len(self.tokens):
            raise RuleError(f"unexpected {self.tokens[self.position]!r} in condition")
        return condition

    def take(self) -> str:
        if self.position == len(self.tokens):
            raise RuleError("condition ends too early")
        self.position += 1
        return self.tokens[self.position - 1]

    def accept(self, token: str) -> bool:
        found = self.tokens[self.position:self.position + 1] == [token]
        self.position += found
        return found

    def disjunction(self) -> Condition:
        parts = [self.conjunction()]
        while self.accept("or"):
            parts.append(self.conjunction())
        return lambda basket: any(part(basket) for part in parts)

    def conjunction(self) -> Condition:
        parts = [self.factor()]
        while self.accept("and"):
            parts.append(self.factor())
        return lambda basket: all(part(basket) for part in parts)

    def factor(self) -> Condition:
        if self.accept("not"):
            inner = self.factor()
            return lambda basket: not inner(basket)
        if self.accept("("):
            inner = self.disjunction()
            if not self.accept(")"):
                raise RuleError("missing ')' in condition")
            return inner
        return self.atom(self.take())

    def atom(self, word: str) -> Condition:
        kind, _, value = word.partition(":")
        if word == "always":
            return lambda basket: True
        if kind == "tag" and value:
            return lambda basket: value in basket.tags
        if kind == "code" and value:
            return lambda basket: basket.code == value
        measure = self.measure(word)
        symbol = self.take()
        if symbol not in COMPARATORS:
            raise RuleError(f"expected a comparison after {word!r}, got {symbol!r}")
        compare, bound = COMPARATORS[symbol], parse_amount(self.take())
        return lambda basket: compare(measure(basket), bound)

    @staticmethod
    def measure(word: str) -> Callable[[Basket], Decimal]:
        if word == "total":
            return lambda basket: basket.net
        selector = Selector("all") if word == "items" else Selector.parse(word)
        return lambda basket: Decimal(sum(line.quantity for line in selector.select(basket)))


# ------------------------------------------------------------------- actions


@dataclass(frozen=True)
class Action(ABC):
    target: Selector

    @abstractmethod
    def discounts(self, lines: list[BasketLine]) -> list[Decimal]:
        """Return the discount wanted for each of the selected lines."""


@dataclass(frozen=True)
class PercentOff(Action):
    percent: Decimal

    def discounts(self, lines: list[BasketLine]) -> list[Decimal]:
        return [money(line.net * self.percent / HUNDRED) for line in lines]


@dataclass(frozen=True)
class AmountOff(Action):
    amount: Decimal

    def discounts(self, lines: list[BasketLine]) -> list[Decimal]:
        return share(min(self.amount, sum((line.net for line in lines), ZERO)), lines)


@dataclass(frozen=True)
class BuyGet(Action):
    buy: int
    free: int

    def discounts(self, lines: list[BasketLine]) -> list[Decimal]:
        """Give away the cheapest units among all complete groups."""
        units = sum(line.quantity for line in lines)
        remaining = units // (self.buy + self.free) * self.free
        granted = {}
        for index, line in sorted(enumerate(lines), key=lambda pair: pair[1].product.price):
            given = min(remaining, line.quantity)
            remaining -= given
            granted[index] = money(line.net * given / line.quantity)
        return [granted[index] for index in range(len(lines))]


def share(amount: Decimal, lines: list[BasketLine]) -> list[Decimal]:
    """Split an amount over lines in proportion to their value, to the cent."""
    total = sum((line.net for line in lines), ZERO)
    shares, given, seen = [], ZERO, ZERO
    for line in lines:
        seen += line.net
        target = money(amount * seen / total) if total else ZERO
        shares.append(target - given)
        given = target
    return shares


def parse_action(text: str) -> Action:
    match text.split():
        case [amount, "off", target] if amount.endswith("%"):
            percent = parse_amount(amount[:-1])
            if percent > HUNDRED:
                raise RuleError("cannot take more than 100% off")
            return PercentOff(Selector.parse(target), percent)
        case [amount, "off", target]:
            return AmountOff(Selector.parse(target), money(parse_amount(amount)))
        case ["buy", buy, "get", free, "free", target]:
            return BuyGet(Selector.parse(target), parse_count(buy), parse_count(free))
    raise RuleError(f"cannot understand action {text!r}")


@dataclass
class Rule:
    ident: str
    condition: Condition
    action: Action
    description: str
    priority: int = 0
    exclusive: bool = False
    limit: Decimal | None = None

    def apply(self, basket: Basket) -> Decimal:
        """Discount the basket in place and return the amount granted."""
        if not self.condition(basket):
            return ZERO
        lines = self.action.target.select(basket)
        discounts = self.action.discounts(lines)
        granted = sum(discounts, ZERO)
        if self.limit is not None and granted > self.limit:
            granted, discounts = self.limit, share(self.limit, lines)
        for line, discount in zip(lines, discounts):
            line.discount += discount
        return granted


RULE_PATTERN = re.compile(
    r"(?P<ident>\S+)(?:\s+priority\s+(?P<priority>-?\d+))?(?P<exclusive>\s+exclusive)?"
    r"(?:\s+limit\s+(?P<limit>\S+))?\s+when\s+(?P<condition>.+?)\s+then\s+(?P<action>.+)"
)


@dataclass
class Shop:
    """Catalogue, customers, rules and running totals."""

    products: dict[str, Product] = field(default_factory=dict)
    customers: dict[str, frozenset[str]] = field(default_factory=dict)
    rules: dict[str, Rule] = field(default_factory=dict)
    uses: Counter[str] = field(default_factory=Counter)
    savings: Counter[str] = field(default_factory=Counter)

    def execute(self, text: str) -> Iterable[str]:
        command, _, rest = text.partition(" ")
        match command:
            case "product":
                return self.add_product(rest)
            case "customer":
                return self.add_customer(rest)
            case "rule":
                return self.add_rule(rest)
            case "drop":
                return self.drop_rule(rest.strip())
            case "basket":
                return self.price_basket(rest)
            case "rules":
                return [f"  {rule.priority:>3} {rule.description}" for rule in self.ordered_rules()]
            case "summary":
                return self.summary()
        raise RuleError(f"unknown command {command!r}")

    def ordered_rules(self) -> list[Rule]:
        return sorted(self.rules.values(), key=lambda rule: (-rule.priority, rule.ident))

    def add_product(self, rest: str) -> list[str]:
        try:
            sku, price, category, name = rest.split(maxsplit=3)
        except ValueError:
            raise RuleError("usage: product SKU PRICE CATEGORY Name") from None
        self.products[sku] = Product(sku, money(parse_amount(price)), category, name)
        return []

    def add_customer(self, rest: str) -> list[str]:
        if not rest.split():
            raise RuleError("usage: customer NAME [TAG...]")
        name, *tags = rest.split()
        self.customers[name] = frozenset(tags)
        return []

    def add_rule(self, rest: str) -> list[str]:
        match = RULE_PATTERN.fullmatch(rest.strip())
        if match is None:
            raise RuleError("usage: rule ID [options] when CONDITION then ACTION")
        ident = match["ident"]
        self.rules[ident] = Rule(
            ident=ident,
            condition=ConditionParser(match["condition"]).parse(),
            action=parse_action(match["action"]),
            description=f"{ident}: {match['action']} when {match['condition']}",
            priority=int(match["priority"] or 0),
            exclusive=match["exclusive"] is not None,
            limit=money(parse_amount(match["limit"])) if match["limit"] else None,
        )
        return []

    def drop_rule(self, ident: str) -> list[str]:
        if self.rules.pop(ident, None) is None:
            raise RuleError(f"no rule {ident!r}")
        return [f"rule {ident} dropped"]

    def parse_basket(self, rest: str) -> Basket:
        header, _, items = rest.partition(":")
        match header.split():
            case [customer]:
                code = None
            case [customer, "code", code]:
                pass
            case _:
                raise RuleError("usage: basket CUSTOMER [code CODE] : SKU*QTY ...")
        if customer not in self.customers:
            raise RuleError(f"unknown customer {customer!r}")
        quantities: Counter[str] = Counter()
        for item in items.split():
            sku, star, quantity = item.partition("*")
            if sku not in self.products:
                raise RuleError(f"unknown product {sku!r}")
            quantities[sku] += parse_count(quantity) if star else 1
        if not quantities:
            raise RuleError("the basket is empty")
        lines = [BasketLine(self.products[sku], count) for sku, count in quantities.items()]
        return Basket(customer, self.customers[customer], code, lines)

    def price_basket(self, rest: str) -> Iterable[str]:
        basket = self.parse_basket(rest)
        yield f"Basket for {basket.customer}"
        applied = []
        for rule in self.ordered_rules():
            if granted := rule.apply(basket):
                applied.append((rule, granted))
                self.uses[rule.ident] += 1
                self.savings[rule.ident] += granted
                if rule.exclusive:
                    break
        for line in basket.lines:
            was = f"  (was {line.gross})" if line.discount else ""
            yield f"  {line.quantity:>3} x {line.product.name:<18}{line.net:>9}{was}"
        for rule, granted in applied:
            note = " (exclusive)" if rule.exclusive else ""
            yield f"      {rule.ident + note:<20}{-granted:>9}"
        yield f"      {'total':<20}{basket.net:>9}  saved {basket.gross - basket.net}"

    def summary(self) -> Iterable[str]:
        for ident, saved in sorted(self.savings.items(), key=lambda item: (-item[1], item[0])):
            yield f"  {ident:<12} used {self.uses[ident]:>2}  saved {saved}"
        for ident in sorted(self.rules.keys() - self.uses.keys()):
            yield f"  {ident:<12} never used"


def main() -> None:
    shop = Shop()
    for number, raw in enumerate(sys.stdin, start=1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        try:
            for output in shop.execute(text):
                print(output)
        except RuleError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
