#!/usr/bin/env python3
"""A price-time priority matching engine driven by commands on stdin.

Prices are integers in hundredths throughout.

Layout:
  parsing     -- command words to values ("bad command" on wrong shape)
  Order/Book  -- resting orders, waiting stops and price levels per symbol
  Exchange    -- validation, matching, stop triggering and reports
"""
import re
import sys
from bisect import bisect_left, insort
from collections import OrderedDict
from dataclasses import dataclass
from typing import Optional

BUY, SELL = "buy", "sell"


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


def bad_command():
    return CommandError("bad command")


def opposite(side):
    return SELL if side == BUY else BUY


def format_price(cents):
    return f"{cents // 100}.{cents % 100:02d}"


# -------------------------------------------------------------------- parsing

def parse_name(word):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", word):
        raise bad_command()
    return word


def parse_qty(word):
    if not re.fullmatch(r"[0-9]{1,9}", word):
        raise bad_command()
    return int(word)


def parse_price(word):
    if not re.fullmatch(r"[0-9]{1,7}\.[0-9]{2}", word):
        raise bad_command()
    return int(word.replace(".", ""))


@dataclass
class OrderRequest:
    """A well-shaped order command, not yet checked against the market."""
    id: str
    trader: str
    symbol: str
    side: str
    qty: int
    limit: Optional[int]
    trigger: Optional[int]
    tif: Optional[str]
    show: Optional[int]


# TYPE word -> the names of the prices that follow it
ORDER_TYPES = {
    "market": (), "limit": ("limit",),
    "stop": ("trigger",), "stoplimit": ("trigger", "limit"),
}


def parse_order(words):
    if len(words) < 6:
        raise bad_command()
    order_id, trader, symbol, side, qty, kind, *rest = words
    if side not in (BUY, SELL) or kind not in ORDER_TYPES:
        raise bad_command()
    names = ORDER_TYPES[kind]
    if len(rest) < len(names):
        raise bad_command()
    prices = {name: parse_price(word) for name, word in zip(names, rest)}
    options = {}
    for word in rest[len(names):]:
        key, _, value = word.partition("=")
        if key in options:
            raise bad_command()
        if key == "tif" and value in ("day", "ioc", "fok"):
            options[key] = value
        elif key == "show":
            options[key] = parse_qty(value)
        else:
            raise bad_command()
    return OrderRequest(
        parse_name(order_id), parse_name(trader), parse_name(symbol), side,
        parse_qty(qty), prices.get("limit"), prices.get("trigger"),
        options.get("tif"), options.get("show"))


# ---------------------------------------------------------------------- books

@dataclass
class Order:
    id: str
    trader: str
    side: str
    remaining: int
    limit: Optional[int]      # None for market orders
    trigger: Optional[int]    # set for stop and stoplimit orders
    tif: str
    show: Optional[int]
    displayed: int = 0        # visible part while resting

    def refresh_display(self):
        self.displayed = min(self.show or self.remaining, self.remaining)

    def accepts(self, price):
        if self.limit is None:
            return True
        return price <= self.limit if self.side == BUY else price >= self.limit


class BookSide:
    """One side's resting orders: a FIFO queue for each price."""

    def __init__(self, side):
        self.side = side
        self.levels = {}   # price -> OrderedDict(id -> Order)
        self.prices = []   # ascending

    def add(self, order):
        if order.limit not in self.levels:
            self.levels[order.limit] = OrderedDict()
            insort(self.prices, order.limit)
        self.levels[order.limit][order.id] = order

    def remove(self, order):
        level = self.levels[order.limit]
        del level[order.id]
        if not level:
            del self.levels[order.limit]
            del self.prices[bisect_left(self.prices, order.limit)]

    def requeue(self, order):
        self.levels[order.limit].move_to_end(order.id)

    def best(self):
        if not self.prices:
            return None
        price = self.prices[0 if self.side == SELL else -1]
        return next(iter(self.levels[price].values()))

    def best_first(self):
        prices = self.prices if self.side == SELL else reversed(self.prices)
        for price in prices:
            yield price, self.levels[price].values()


class Book:
    def __init__(self, name, tick, lot):
        self.name, self.tick, self.lot = name, tick, lot
        self.sides = {BUY: BookSide(BUY), SELL: BookSide(SELL)}
        self.stops = {}    # id -> Order, in entry order
        self.last = None

    def ready_stop(self):
        """The earliest entered stop that the last price has reached."""
        if self.last is None:
            return None
        for order in self.stops.values():
            if (self.last >= order.trigger if order.side == BUY
                    else self.last <= order.trigger):
                return order
        return None


@dataclass
class Position:
    """One trader's trading totals in one symbol."""
    bought: int = 0
    bought_value: int = 0
    sold: int = 0
    sold_value: int = 0

    def add(self, side, qty, price):
        if side == BUY:
            self.bought += qty
            self.bought_value += qty * price
        else:
            self.sold += qty
            self.sold_value += qty * price


def average(value, qty):
    """value / qty rounded half up to a whole cent, or "-"."""
    return format_price((2 * value + qty) // (2 * qty)) if qty else "-"


# ------------------------------------------------------------------- exchange

class Exchange:
    def __init__(self):
        self.books = {}
        self.used_ids = set()
        self.open = {}       # id -> (Book, Order), resting or waiting
        self.positions = {}  # trader -> {symbol: Position}

    def book_for(self, symbol):
        if symbol not in self.books:
            raise CommandError("unknown symbol")
        return self.books[symbol]

    # -- commands

    def define_symbol(self, name, tick, lot):
        if name in self.books:
            raise CommandError("duplicate symbol")
        if lot == 0:
            raise CommandError("bad quantity")
        if tick == 0:
            raise CommandError("bad price")
        self.books[name] = Book(name, tick, lot)

    def submit(self, request):
        book = self.book_for(request.symbol)
        order = self._validate(book, request)
        self.used_ids.add(order.id)
        print(f"accepted {order.id}")
        if order.trigger is not None:
            book.stops[order.id] = order
            self.open[order.id] = (book, order)
            print(f"pending {order.id}")
        else:
            self._execute(book, order)
        self._run_stops(book)

    def cancel(self, order_id):
        if order_id not in self.open:
            raise CommandError("no such order")
        book, order = self.open.pop(order_id)
        if order_id in book.stops:
            del book.stops[order_id]
        else:
            book.sides[order.side].remove(order)
        print(f"cancelled {order_id}")

    def report_book(self, symbol):
        book = self.book_for(symbol)
        last = "none" if book.last is None else format_price(book.last)
        print(f"book {symbol} last={last}")
        for label, side in (("ask", SELL), ("bid", BUY)):
            levels = book.sides[side]
            for price in reversed(levels.prices):
                orders = levels.levels[price].values()
                shown = sum(o.displayed for o in orders)
                print(f"{label} {format_price(price)} {shown} {len(orders)}")
        for order in book.stops.values():
            print(f"stop {order.id} {order.side} {format_price(order.trigger)}")

    def report_trader(self, name):
        print(f"trader {name}")
        positions = self.positions.get(name)
        if not positions:
            print("  none")
            return
        for symbol, p in sorted(positions.items()):
            print(f"  {symbol} bought={p.bought} avg={average(p.bought_value, p.bought)}"
                  f" sold={p.sold} avg={average(p.sold_value, p.sold)}"
                  f" net={p.bought - p.sold}")

    # -- order handling

    def _validate(self, book, request):
        if request.id in self.used_ids:
            raise CommandError("duplicate id")
        if request.qty == 0 or request.qty % book.lot:
            raise CommandError("bad quantity")
        for price in (request.trigger, request.limit):
            if price is not None and (price == 0 or price % book.tick):
                raise CommandError("bad price")
        unpriced = request.limit is None   # market and stop
        tif = request.tif or ("ioc" if unpriced else "day")
        show = request.show
        if unpriced and (request.tif == "day" or show is not None):
            raise CommandError("bad option")
        if show is not None and (tif != "day" or show == 0 or show % book.lot
                                 or show > request.qty):
            raise CommandError("bad option")
        return Order(request.id, request.trader, request.side, request.qty,
                     request.limit, request.trigger, tif, show)

    def _execute(self, book, order):
        contra = book.sides[opposite(order.side)]
        if order.tif == "fok" and not self._fillable(contra, order):
            print(f"killed {order.id}")
            return
        while order.remaining:
            resting = contra.best()
            if resting is None or not order.accepts(resting.limit):
                break
            if resting.trader == order.trader:
                self._remove_resting(contra, resting)
                print(f"cancelled {resting.id} self-trade")
                continue
            self._trade(book, contra, order, resting)

        if not order.remaining:
            print(f"filled {order.id}")
        elif order.tif == "day":
            order.refresh_display()
            book.sides[order.side].add(order)
            self.open[order.id] = (book, order)
            print(f"resting {order.id} {order.remaining}")
        else:
            print(f"expired {order.id} {order.remaining}")

    @staticmethod
    def _fillable(contra, order):
        available = 0
        for price, orders in contra.best_first():
            if not order.accepts(price):
                break
            available += sum(o.remaining for o in orders if o.trader != order.trader)
            if available >= order.remaining:
                return True
        return False

    def _trade(self, book, contra, incoming, resting):
        qty = min(incoming.remaining, resting.displayed)
        price = resting.limit
        incoming.remaining -= qty
        resting.remaining -= qty
        resting.displayed -= qty
        book.last = price
        for order in (incoming, resting):
            symbols = self.positions.setdefault(order.trader, {})
            symbols.setdefault(book.name, Position()).add(order.side, qty, price)
        buyer, seller = ((incoming, resting) if incoming.side == BUY
                         else (resting, incoming))
        print(f"trade {book.name} {qty} @ {format_price(price)}"
              f" buy={buyer.id} sell={seller.id}")
        if not resting.remaining:
            self._remove_resting(contra, resting)
            print(f"filled {resting.id}")
        elif not resting.displayed:
            resting.refresh_display()
            contra.requeue(resting)

    def _remove_resting(self, side, order):
        side.remove(order)
        del self.open[order.id]

    def _run_stops(self, book):
        while order := book.ready_stop():
            del book.stops[order.id]
            del self.open[order.id]
            print(f"triggered {order.id}")
            self._execute(book, order)


# ------------------------------------------------------------------- commands

def execute(exchange, words):
    command, args = words[0], words[1:]
    if command == "order":
        exchange.submit(parse_order(args))
    elif command == "symbol" and len(args) == 3:
        exchange.define_symbol(parse_name(args[0]), parse_price(args[1]),
                               parse_qty(args[2]))
    elif command == "cancel" and len(args) == 1:
        exchange.cancel(parse_name(args[0]))
    elif command == "book" and len(args) == 1:
        exchange.report_book(parse_name(args[0]))
    elif command == "trader" and len(args) == 1:
        exchange.report_trader(parse_name(args[0]))
    else:
        raise bad_command()


def main():
    exchange = Exchange()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = re.findall(r"[^ \t\r]+", line)
        if not words or words[0].startswith("#"):
            continue
        try:
            execute(exchange, words)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
