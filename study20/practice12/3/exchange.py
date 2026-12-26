#!/usr/bin/env python3
"""A currency exchange desk with a cash drawer, spreads and fees.

    base CUR                        accounting currency (set once, first)
    currency CUR DECIMALS           declare a currency
    rate CUR MID [SPREAD%]          price of one CUR in base currency
    fee PERCENT [MINIMUM]           commission charged in base value
    float CUR AMOUNT                add cash to the drawer
    customer ID NAME
    limit AMOUNT                    per-customer daily limit in base value
    quote FROM TO AMOUNT            price an exchange without doing it
    exchange ID FROM TO AMOUNT      customer pays AMOUNT of FROM
    buy ID FROM TO AMOUNT           customer receives AMOUNT of TO
    reverse TXN                     undo a transaction
    day                             start a new trading day
    drawer | rates | history [ID] | profit
"""

from __future__ import annotations

import sys
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass, replace
from decimal import ROUND_DOWN, ROUND_HALF_UP, ROUND_UP, Decimal, InvalidOperation

ZERO = Decimal(0)
HUNDRED = Decimal(100)


class DeskError(Exception):
    """A rejected instruction."""


@dataclass(frozen=True)
class Currency:
    code: str
    decimals: int

    def round(self, amount: Decimal, rounding: str = ROUND_HALF_UP) -> Decimal:
        return amount.quantize(Decimal(1).scaleb(-self.decimals), rounding)

    def format(self, amount: Decimal) -> str:
        return f"{self.round(amount):,} {self.code}"


@dataclass(frozen=True)
class Rate:
    mid: Decimal
    spread: Decimal  # total spread as a fraction of mid

    @property
    def bid(self) -> Decimal:
        """What the desk pays for one unit."""
        return self.mid * (1 - self.spread / 2)

    @property
    def ask(self) -> Decimal:
        """What the desk charges for one unit."""
        return self.mid * (1 + self.spread / 2)


@dataclass(frozen=True)
class Quote:
    source: Currency
    target: Currency
    paid: Decimal
    received: Decimal
    fee: Decimal       # in base currency
    value: Decimal     # mid-market value of the payment, in base
    margin: Decimal    # spread income plus fee, in base

    def __str__(self) -> str:
        return (f"pay {self.source.format(self.paid)} -> "
                f"receive {self.target.format(self.received)} (fee {self.fee})")


@dataclass(frozen=True)
class Transaction:
    number: int
    day: int
    customer: str
    quote: Quote
    reversed: bool = False


def parse_decimal(text: str, *, allow_zero: bool = False) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise DeskError(f"not a number: {text!r}") from None
    if not value.is_finite() or value < 0 or (value == 0 and not allow_zero):
        raise DeskError(f"amount must be positive: {text}")
    if value > Decimal("1e12"):
        raise DeskError(f"amount too large: {text}")
    return value


class Desk:
    def __init__(self) -> None:
        self.base: Currency | None = None
        self.currencies: dict[str, Currency] = {}
        self.rates: dict[str, Rate] = {}
        self.cash: defaultdict[str, Decimal] = defaultdict(Decimal)
        self.customers: dict[str, str] = {}
        self.ledger: list[Transaction] = []
        self.fee_rate = ZERO
        self.fee_minimum = ZERO
        self.daily_limit: Decimal | None = None
        self.day = 1

    @property
    def home(self) -> Currency:
        if self.base is None:
            raise DeskError("set the base currency first")
        return self.base

    def currency(self, code: str) -> Currency:
        if code not in self.currencies:
            raise DeskError(f"unknown currency {code}")
        return self.currencies[code]

    def rate(self, currency: Currency) -> Rate:
        if currency == self.home:
            return Rate(Decimal(1), ZERO)
        if currency.code not in self.rates:
            raise DeskError(f"no rate for {currency.code}")
        return self.rates[currency.code]

    def amount(self, currency: Currency, text: str) -> Decimal:
        value = parse_decimal(text)
        if value != currency.round(value):
            raise DeskError(f"{currency.code} allows {currency.decimals} decimals")
        return currency.round(value)

    def fee_for(self, value: Decimal) -> Decimal:
        return self.home.round(max(value * self.fee_rate, self.fee_minimum), ROUND_UP)

    def price(self, source_code: str, target_code: str, text: str,
              *, fixed_target: bool = False) -> Quote:
        """Price an exchange; rounding always favours the desk."""
        source, target = self.currency(source_code), self.currency(target_code)
        if source == target:
            raise DeskError("currencies must differ")
        buy_rate, sell_rate = self.rate(source), self.rate(target)
        if fixed_target:
            received = self.amount(target, text)
            net = received * sell_rate.ask
            # Gross up so that what remains after the fee covers the purchase.
            gross = max(net / (1 - self.fee_rate), net + self.fee_minimum)
            cushion = Decimal(1).scaleb(-self.home.decimals)  # fee rounds up
            paid = source.round((gross + cushion) / buy_rate.bid, ROUND_UP)
            fee = self.fee_for(paid * buy_rate.bid)
        else:
            paid = self.amount(source, text)
            gross = paid * buy_rate.bid
            fee = self.fee_for(gross)
            if fee >= gross:
                raise DeskError("amount does not cover the fee")
            received = target.round((gross - fee) / sell_rate.ask, ROUND_DOWN)
            if not received:
                raise DeskError("amount is too small to convert")
        value = self.home.round(paid * buy_rate.mid)
        margin = self.home.round(paid * buy_rate.mid - received * sell_rate.mid)
        return Quote(source, target, paid, received, fee, value, margin)

    def used_today(self, customer: str) -> Decimal:
        return sum((t.quote.value for t in self.ledger
                    if t.customer == customer and t.day == self.day
                    and not t.reversed), ZERO)

    def trade(self, customer: str, quote: Quote) -> Transaction:
        if customer not in self.customers:
            raise DeskError(f"unknown customer {customer}")
        if self.daily_limit is not None:
            total = self.used_today(customer) + quote.value
            if total > self.daily_limit:
                raise DeskError(f"daily limit exceeded ({total} > {self.daily_limit})")
        if self.cash[quote.target.code] < quote.received:
            raise DeskError(f"not enough {quote.target.code} in the drawer")
        self.cash[quote.source.code] += quote.paid
        self.cash[quote.target.code] -= quote.received
        transaction = Transaction(len(self.ledger) + 1, self.day, customer, quote)
        self.ledger.append(transaction)
        return transaction

    def reverse(self, number: int) -> Transaction:
        if not 1 <= number <= len(self.ledger):
            raise DeskError(f"no transaction #{number}")
        transaction = self.ledger[number - 1]
        quote = transaction.quote
        if transaction.reversed:
            raise DeskError(f"#{number} was already reversed")
        if transaction.day != self.day:
            raise DeskError("only same-day transactions can be reversed")
        if self.cash[quote.source.code] < quote.paid:
            raise DeskError(f"not enough {quote.source.code} to refund")
        self.cash[quote.source.code] -= quote.paid
        self.cash[quote.target.code] += quote.received
        self.ledger[number - 1] = replace(transaction, reversed=True)
        return transaction


class Console:
    """Parses command lines and prints the outcome of Desk operations."""

    def __init__(self) -> None:
        self.desk = Desk()
        # command -> (handler, minimum arguments, maximum arguments)
        self.commands: dict[str, tuple[Callable[..., None], int, int]] = {
            "base": (self.base, 1, 1), "currency": (self.currency, 2, 2),
            "rate": (self.rate, 2, 3), "fee": (self.fee, 1, 2),
            "float": (self.float_cash, 2, 2), "customer": (self.customer, 2, 9),
            "limit": (self.limit, 1, 1), "quote": (self.quote, 3, 3),
            "exchange": (self.exchange, 4, 4), "buy": (self.buy, 4, 4),
            "reverse": (self.reverse, 1, 1), "day": (self.new_day, 0, 0),
            "drawer": (self.drawer, 0, 0), "rates": (self.rates, 0, 0),
            "history": (self.history, 0, 1), "profit": (self.profit, 0, 0),
        }

    def run(self, words: list[str]) -> None:
        name, *args = words
        if name not in self.commands:
            raise DeskError(f"unknown command {name}")
        handler, low, high = self.commands[name]
        if not low <= len(args) <= high:
            raise DeskError(f"wrong number of arguments for {name}")
        handler(*args)

    def declare(self, code: str, decimals: str) -> Currency:
        if not (len(code) == 3 and code.isalpha() and code.isupper()):
            raise DeskError(f"bad currency code {code}")
        if code in self.desk.currencies:
            raise DeskError(f"{code} already declared")
        if decimals not in {"0", "1", "2", "3", "4"}:
            raise DeskError("decimals must be 0..4")
        currency = self.desk.currencies[code] = Currency(code, int(decimals))
        return currency

    def base(self, code: str) -> None:
        if self.desk.base:
            raise DeskError("base currency is already set")
        self.desk.base = self.declare(code, "2")
        print(f"base currency {code}")

    def currency(self, code: str, decimals: str) -> None:
        self.declare(code, decimals)
        print(f"declared {code} ({decimals} decimals)")

    def rate(self, code: str, mid: str, spread: str = "2%") -> None:
        currency = self.desk.currency(code)
        if currency == self.desk.home:
            raise DeskError("the base currency has no rate")
        fraction = parse_decimal(spread.removesuffix("%"), allow_zero=True) / HUNDRED
        if fraction >= 1:
            raise DeskError("spread must be below 100%")
        rate = self.desk.rates[code] = Rate(parse_decimal(mid), fraction)
        print(f"{code}: bid {rate.bid:.6f} ask {rate.ask:.6f}")

    def fee(self, percent: str, minimum: str = "0") -> None:
        fraction = parse_decimal(percent.removesuffix("%"), allow_zero=True) / HUNDRED
        if fraction >= Decimal("0.5"):
            raise DeskError("fee must be below 50%")
        self.desk.fee_rate = fraction
        self.desk.fee_minimum = parse_decimal(minimum, allow_zero=True)
        print(f"fee {percent}, minimum {self.desk.home.format(self.desk.fee_minimum)}")

    def float_cash(self, code: str, amount: str) -> None:
        currency = self.desk.currency(code)
        self.desk.cash[code] += self.desk.amount(currency, amount)
        print(f"drawer now {currency.format(self.desk.cash[code])}")

    def customer(self, ident: str, *name: str) -> None:
        if ident in self.desk.customers:
            raise DeskError(f"customer {ident} already exists")
        self.desk.customers[ident] = " ".join(name)
        print(f"customer {ident}: {self.desk.customers[ident]}")

    def limit(self, amount: str) -> None:
        self.desk.daily_limit = parse_decimal(amount)
        print(f"daily limit {self.desk.home.format(self.desk.daily_limit)}")

    def quote(self, source: str, target: str, amount: str) -> None:
        print(f"quote: {self.desk.price(source, target, amount)}")

    def exchange(self, ident: str, source: str, target: str, amount: str) -> None:
        self.confirm(ident, self.desk.price(source, target, amount))

    def buy(self, ident: str, source: str, target: str, amount: str) -> None:
        quote = self.desk.price(source, target, amount, fixed_target=True)
        self.confirm(ident, quote)

    def confirm(self, ident: str, quote: Quote) -> None:
        transaction = self.desk.trade(ident, quote)
        print(f"#{transaction.number} {ident}: {quote}")

    def reverse(self, number: str) -> None:
        if not number.isdecimal():
            raise DeskError("transaction number expected")
        transaction = self.desk.reverse(int(number))
        print(f"reversed #{transaction.number}")

    def new_day(self) -> None:
        self.desk.day += 1
        print(f"--- day {self.desk.day} ---")

    def drawer(self) -> None:
        print("drawer:")
        for code, currency in sorted(self.desk.currencies.items()):
            print(f"  {currency.format(self.desk.cash[code]):>20}")

    def rates(self) -> None:
        print(f"rates against {self.desk.home.code}:")
        for code, rate in sorted(self.desk.rates.items()):
            print(f"  {code} mid {rate.mid} bid {rate.bid:.6f} ask {rate.ask:.6f}")

    def history(self, ident: str | None = None) -> None:
        if ident is not None and ident not in self.desk.customers:
            raise DeskError(f"unknown customer {ident}")
        rows = [t for t in self.desk.ledger if ident in (None, t.customer)]
        print(f"history: {len(rows)} transaction(s)")
        for t in rows:
            note = " [reversed]" if t.reversed else ""
            print(f"  #{t.number} day {t.day} {t.customer} {t.quote}{note}")

    def profit(self) -> None:
        by_day: defaultdict[int, Decimal] = defaultdict(Decimal)
        for transaction in self.desk.ledger:
            if not transaction.reversed:
                by_day[transaction.day] += transaction.quote.margin
        for day, margin in sorted(by_day.items()):
            print(f"day {day} margin: {self.desk.home.format(margin)}")
        total = sum(by_day.values(), ZERO)
        print(f"total margin: {self.desk.home.format(total)}")


def main() -> None:
    console = Console()
    for number, line in enumerate(sys.stdin, start=1):
        words = line.partition("#")[0].split()
        if not words:
            continue
        try:
            console.run(words)
        except DeskError as error:
            print(f"line {number}: rejected: {error}")


if __name__ == "__main__":
    main()
