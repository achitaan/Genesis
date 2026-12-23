#!/usr/bin/env python3
"""A stock exchange matching engine driven by commands read from stdin.

Prices are held as integer cents. The module is split into the data model,
the order book of one symbol, the exchange (matching, stops, statistics) and
the command parser.
"""
import re
import sys
from bisect import bisect_left, insort
from collections import OrderedDict
from dataclasses import dataclass, field

BUY, SELL = "buy", "sell"
OPPOSITE = {BUY: SELL, SELL: BUY}

NAME_RE = re.compile(r"[A-Za-z0-9_-]+")
QTY_RE = re.compile(r"[0-9]{1,9}")
PRICE_RE = re.compile(r"([0-9]{1,7})\.([0-9]{2})")


class CommandError(Exception):
    """A rejected command; the message is shown to the user."""


def format_price(cents):
    return f"{cents // 100}.{cents % 100:02d}"


# --------------------------------------------------------------------------
# Data model
# --------------------------------------------------------------------------

@dataclass
class Order:
    id: str
    trader: str
    symbol: str
    side: str
    quantity: int            # remaining, hidden part included
    limit: int = None        # None for market orders
    trigger: int = None      # set for stop and stop-limit orders
    tif: str = "day"
    show: int = None         # iceberg peak
    displayed: int = 0       # only meaningful while resting

    def refill(self):
        peak = self.quantity if self.show is None else self.show
        self.displayed = min(peak, self.quantity)

    def accepts(self, price):
        """Whether this order may trade at the given price."""
        if self.limit is None:
            return True
        return price <= self.limit if self.side == BUY else price >= self.limit


class BookSide:
    """The resting orders of one side: a time-ordered queue per price."""

    def __init__(self, side):
        self.side = side
        self.prices = []     # ascending
        self.levels = {}     # price -> OrderedDict(id -> Order)

    def add(self, order):
        if order.limit not in self.levels:
            insort(self.prices, order.limit)
            self.levels[order.limit] = OrderedDict()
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
        price = self.prices[-1] if self.side == BUY else self.prices[0]
        return next(iter(self.levels[price].values()))

    def available_to(self, incoming):
        """Quantity, hidden included, that other traders offer the order."""
        return sum(order.quantity
                   for price, level in self.levels.items()
                   if incoming.accepts(price)
                   for order in level.values()
                   if order.trader != incoming.trader)


@dataclass
class Symbol:
    name: str
    tick: int
    lot: int
    last: int = None
    sides: dict = field(
        default_factory=lambda: {BUY: BookSide(BUY), SELL: BookSide(SELL)})
    stops: dict = field(default_factory=dict)    # id -> Order, in entry order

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
    """A trader's accumulated trades in one symbol."""
    quantity: dict = field(default_factory=lambda: {BUY: 0, SELL: 0})
    value: dict = field(default_factory=lambda: {BUY: 0, SELL: 0})

    def add(self, side, quantity, price):
        self.quantity[side] += quantity
        self.value[side] += quantity * price

    def average(self, side):
        quantity = self.quantity[side]
        if not quantity:
            return "-"
        return format_price((2 * self.value[side] + quantity) // (2 * quantity))


# --------------------------------------------------------------------------
# The exchange
# --------------------------------------------------------------------------

class Exchange:
    def __init__(self, emit=print):
        self.emit = emit
        self.symbols = {}
        self.used_ids = set()
        self.live = {}          # id -> resting order or waiting stop
        self.positions = {}     # trader -> symbol name -> Position

    def symbol(self, name):
        if name not in self.symbols:
            raise CommandError("unknown symbol")
        return self.symbols[name]

    def define(self, name, tick, lot):
        if name in self.symbols:
            raise CommandError("duplicate symbol")
        if lot == 0:
            raise CommandError("bad quantity")
        if tick == 0:
            raise CommandError("bad price")
        self.symbols[name] = Symbol(name, tick, lot)

    def submit(self, order):
        """Accept a validated order, then release any stops it sets off."""
        symbol = self.symbols[order.symbol]
        self.used_ids.add(order.id)
        self.emit(f"accepted {order.id}")
        if order.trigger is not None:
            symbol.stops[order.id] = order
            self.live[order.id] = order
            self.emit(f"pending {order.id}")
        else:
            self._execute(symbol, order)
        while (stop := symbol.ready_stop()) is not None:
            del symbol.stops[stop.id]
            del self.live[stop.id]
            self.emit(f"triggered {stop.id}")
            self._execute(symbol, stop)

    def cancel(self, order_id):
        order = self.live.pop(order_id, None)
        if order is None:
            raise CommandError("no such order")
        symbol = self.symbols[order.symbol]
        if symbol.stops.pop(order_id, None) is None:
            symbol.sides[order.side].remove(order)
        self.emit(f"cancelled {order_id}")

    def _execute(self, symbol, order):
        book = symbol.sides[OPPOSITE[order.side]]
        if order.tif == "fok" and book.available_to(order) < order.quantity:
            self.emit(f"killed {order.id}")
            return
        while order.quantity:
            resting = book.best()
            if resting is None or not order.accepts(resting.limit):
                break
            if resting.trader == order.trader:
                book.remove(resting)
                del self.live[resting.id]
                self.emit(f"cancelled {resting.id} self-trade")
                continue
            self._trade(symbol, order, resting, book)

        if not order.quantity:
            self.emit(f"filled {order.id}")
        elif order.tif == "day":
            order.refill()
            symbol.sides[order.side].add(order)
            self.live[order.id] = order
            self.emit(f"resting {order.id} {order.quantity}")
        else:
            self.emit(f"expired {order.id} {order.quantity}")

    def _trade(self, symbol, incoming, resting, book):
        quantity = min(incoming.quantity, resting.displayed)
        price = resting.limit
        by_side = {incoming.side: incoming, resting.side: resting}
        self.emit(f"trade {symbol.name} {quantity} @ {format_price(price)} "
                  f"buy={by_side[BUY].id} sell={by_side[SELL].id}")
        symbol.last = price
        for side, party in by_side.items():
            held = self.positions.setdefault(party.trader, {})
            held.setdefault(symbol.name, Position()).add(side, quantity, price)

        incoming.quantity -= quantity
        resting.quantity -= quantity
        resting.displayed -= quantity
        if not resting.quantity:
            book.remove(resting)
            del self.live[resting.id]
            self.emit(f"filled {resting.id}")
        elif not resting.displayed:
            resting.refill()
            book.requeue(resting)

    def report_book(self, name):
        symbol = self.symbol(name)
        last = "none" if symbol.last is None else format_price(symbol.last)
        self.emit(f"book {name} last={last}")
        for label, side in (("ask", SELL), ("bid", BUY)):
            book = symbol.sides[side]
            for price in reversed(book.prices):
                orders = book.levels[price].values()
                total = sum(order.displayed for order in orders)
                self.emit(f"{label} {format_price(price)} {total} {len(orders)}")
        for order in symbol.stops.values():
            self.emit(f"stop {order.id} {order.side} "
                      f"{format_price(order.trigger)}")

    def report_trader(self, name):
        self.emit(f"trader {name}")
        held = self.positions.get(name)
        if not held:
            self.emit("  none")
            return
        for symbol, position in sorted(held.items()):
            bought, sold = position.quantity[BUY], position.quantity[SELL]
            self.emit(f"  {symbol} bought={bought} avg={position.average(BUY)} "
                      f"sold={sold} avg={position.average(SELL)} "
                      f"net={bought - sold}")


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

def require(condition):
    if not condition:
        raise CommandError("bad command")


def parse_name(word):
    require(NAME_RE.fullmatch(word))
    return word


def parse_quantity(word):
    require(QTY_RE.fullmatch(word))
    return int(word)


def parse_price(word):
    match = PRICE_RE.fullmatch(word)
    require(match)
    return int(match[1]) * 100 + int(match[2])


# order type -> (has a trigger, has a limit)
ORDER_TYPES = {
    "market": (False, False),
    "limit": (False, True),
    "stop": (True, False),
    "stoplimit": (True, True),
}


def parse_options(words):
    options = {}
    for word in words:
        key, separator, value = word.partition("=")
        require(separator and key not in options)
        if key == "tif":
            require(value in ("day", "ioc", "fok"))
            options[key] = value
        else:
            require(key == "show")
            options[key] = parse_quantity(value)
    return options


def cmd_symbol(exchange, args):
    require(len(args) == 3)
    exchange.define(parse_name(args[0]), parse_price(args[1]),
                    parse_quantity(args[2]))


def cmd_order(exchange, args):
    require(len(args) >= 6)
    order_id, trader, symbol_name = map(parse_name, args[:3])
    side = args[3]
    require(side in (BUY, SELL))
    quantity = parse_quantity(args[4])
    require(args[5] in ORDER_TYPES)
    has_trigger, has_limit = ORDER_TYPES[args[5]]
    price_count = has_trigger + has_limit
    require(len(args) >= 6 + price_count)
    prices = [parse_price(word) for word in args[6:6 + price_count]]
    options = parse_options(args[6 + price_count:])

    symbol = exchange.symbol(symbol_name)
    if order_id in exchange.used_ids:
        raise CommandError("duplicate id")
    if quantity == 0 or quantity % symbol.lot:
        raise CommandError("bad quantity")
    if any(price == 0 or price % symbol.tick for price in prices):
        raise CommandError("bad price")

    tif = options.get("tif", "day" if has_limit else "ioc")
    show = options.get("show")
    bad_day = not has_limit and (options.get("tif") == "day"
                                 or show is not None)
    bad_show = show is not None and (
        tif != "day" or show == 0 or show % symbol.lot or show > quantity)
    if bad_day or bad_show:
        raise CommandError("bad option")

    exchange.submit(Order(
        order_id, trader, symbol_name, side, quantity,
        limit=prices[-1] if has_limit else None,
        trigger=prices[0] if has_trigger else None,
        tif=tif, show=show))


def single_name(method):
    def command(exchange, args):
        require(len(args) == 1)
        method(exchange, parse_name(args[0]))
    return command


COMMANDS = {
    "symbol": cmd_symbol,
    "order": cmd_order,
    "cancel": single_name(Exchange.cancel),
    "book": single_name(Exchange.report_book),
    "trader": single_name(Exchange.report_trader),
}


def main():
    exchange = Exchange()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = [w for w in re.split(r"[ \t\r]+", line) if w]
        if not words or words[0].startswith("#"):
            continue
        try:
            require(words[0] in COMMANDS)
            COMMANDS[words[0]](exchange, words[1:])
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
