"""A stock exchange matching engine driven by commands on standard input.

Layers, from bottom to top:
  * Order, BookSide, StopQueue - the data structures of one symbol
  * Market                     - matching and stop triggering for one symbol
  * Exchange                   - all symbols, order ids and trader positions
  * Interpreter                - command parsing and validation

Prices are integers in cents everywhere except in input and output.
"""

import re
import sys
from bisect import bisect_left, bisect_right, insort
from collections import OrderedDict, defaultdict
from dataclasses import dataclass, field
from typing import Optional

BUY, SELL = "buy", "sell"
DAY, IOC, FOK = "day", "ioc", "fok"


class CommandError(Exception):
    """A rejected command; the text is the message."""


def format_price(cents):
    return f"{cents // 100}.{cents % 100:02}"


# --------------------------------------------------------------------------
# Data structures
# --------------------------------------------------------------------------

@dataclass
class Order:
    id: str
    trader: str
    symbol: str
    side: str
    quantity: int
    limit: Optional[int]    # None: any price is acceptable
    trigger: Optional[int]  # None: not a stop order
    tif: str
    show: Optional[int]     # None: not an iceberg order
    remaining: int = field(init=False)
    displayed: int = field(init=False, default=0)  # meaningful while resting

    def __post_init__(self):
        self.remaining = self.quantity

    def accepts(self, price):
        if self.limit is None:
            return True
        return price <= self.limit if self.side == BUY else price >= self.limit

    def refill(self):
        """Display as much as allowed of what remains."""
        self.displayed = (self.remaining if self.show is None
                          else min(self.show, self.remaining))


class BookSide:
    """The resting orders of one side, by price level and queue position."""

    def __init__(self, side):
        # Levels are found by a rank that is lower for better prices.
        self._sign = -1 if side == BUY else 1
        self._ranks = []   # sorted
        self._levels = {}  # rank -> OrderedDict of id -> Order, in queue order

    def add(self, order):
        """Put an order at the back of the queue for its limit price."""
        order.refill()
        rank = self._sign * order.limit
        if rank not in self._levels:
            insort(self._ranks, rank)
            self._levels[rank] = OrderedDict()
        self._levels[rank][order.id] = order

    def remove(self, order):
        rank = self._sign * order.limit
        level = self._levels[rank]
        del level[order.id]
        if not level:
            del self._levels[rank]
            del self._ranks[bisect_left(self._ranks, rank)]

    def best(self):
        """The order that is first to trade, or None."""
        if not self._ranks:
            return None
        return next(iter(self._levels[self._ranks[0]].values()))

    def reduce(self, order, quantity):
        """Take a traded quantity off a resting order's displayed part."""
        order.remaining -= quantity
        order.displayed -= quantity
        if order.remaining == 0:
            self.remove(order)
        elif order.displayed == 0:
            order.refill()
            self._levels[self._sign * order.limit].move_to_end(order.id)

    def can_fill(self, incoming):
        """Whether other traders' acceptable orders cover the incoming one."""
        missing = incoming.remaining
        for rank in self._ranks:
            if not incoming.accepts(self._sign * rank):
                break
            for order in self._levels[rank].values():
                if order.trader != incoming.trader:
                    missing -= order.remaining
                    if missing <= 0:
                        return True
        return False

    def levels(self):
        """(price, displayed quantity, order count) per level, best first."""
        for rank in self._ranks:
            orders = self._levels[rank].values()
            yield (self._sign * rank, sum(order.displayed for order in orders),
                   len(orders))


class StopQueue:
    """The waiting stop orders of one symbol.

    Each side is sorted by (rank, entry number), with ranks chosen so that
    the ready orders are always at the front.
    """

    def __init__(self):
        self._entries = {BUY: [], SELL: []}  # side -> [(rank, number, order)]
        self._numbers = {}                   # order id -> entry number
        self._last_number = 0

    @staticmethod
    def _rank(side, price):
        return price if side == BUY else -price

    def add(self, order):
        self._last_number += 1
        self._numbers[order.id] = self._last_number
        insort(self._entries[order.side],
               (self._rank(order.side, order.trigger), self._last_number, order))

    def remove(self, order):
        entries = self._entries[order.side]
        key = (self._rank(order.side, order.trigger), self._numbers.pop(order.id))
        del entries[bisect_left(entries, key)]

    def __contains__(self, order):
        return order.id in self._numbers

    def __iter__(self):
        """The orders as they were entered."""
        entries = self._entries[BUY] + self._entries[SELL]
        return (order for _, _, order in sorted(entries, key=lambda e: e[1]))

    def first_ready(self, last_price):
        """The earliest entered order triggered by last_price, or None."""
        ready = []
        for side, entries in self._entries.items():
            end = bisect_right(entries, (self._rank(side, last_price), float("inf")))
            if end:
                ready.append(min(entries[:end], key=lambda e: e[1]))
        return min(ready, key=lambda e: e[1])[2] if ready else None


# --------------------------------------------------------------------------
# Matching
# --------------------------------------------------------------------------

class Market:
    """Order book, stops and matching of one symbol.

    Events are reported as text through emit, and trades also through
    on_trade(buy order, sell order, quantity, price).
    """

    def __init__(self, symbol, tick, lot, emit, on_trade):
        self.symbol = symbol
        self.tick = tick
        self.lot = lot
        self.last_price = None
        self._sides = {BUY: BookSide(BUY), SELL: BookSide(SELL)}
        self._stops = StopQueue()
        self._open = {}  # id -> resting or waiting order
        self._emit = emit
        self._on_trade = on_trade

    def has_open(self, order_id):
        return order_id in self._open

    def submit(self, order):
        """Process a new valid order and all stops it sets off."""
        if order.trigger is None:
            self._execute(order)
        else:
            self._stops.add(order)
            self._open[order.id] = order
            self._emit(f"pending {order.id}")
        self._run_stops()

    def cancel(self, order_id):
        order = self._open.pop(order_id)
        holder = self._stops if order in self._stops else self._sides[order.side]
        holder.remove(order)

    def report(self):
        last = "none" if self.last_price is None else format_price(self.last_price)
        lines = [f"book {self.symbol} last={last}"]
        levels = [("ask", *level) for level in self._sides[SELL].levels()]
        levels.reverse()
        levels += [("bid", *level) for level in self._sides[BUY].levels()]
        lines += [f"{name} {format_price(price)} {quantity} {count}"
                  for name, price, quantity, count in levels]
        lines += [f"stop {order.id} {order.side} {format_price(order.trigger)}"
                  for order in self._stops]
        return lines

    def _run_stops(self):
        while self.last_price is not None:
            order = self._stops.first_ready(self.last_price)
            if order is None:
                break
            self._stops.remove(order)
            del self._open[order.id]
            self._emit(f"triggered {order.id}")
            self._execute(order)

    def _execute(self, order):
        opposite = self._sides[SELL if order.side == BUY else BUY]
        if order.tif == FOK and not opposite.can_fill(order):
            self._emit(f"killed {order.id}")
            return
        self._match(order, opposite)
        if order.remaining == 0:
            self._emit(f"filled {order.id}")
        elif order.tif == DAY:
            self._sides[order.side].add(order)
            self._open[order.id] = order
            self._emit(f"resting {order.id} {order.remaining}")
        else:
            self._emit(f"expired {order.id} {order.remaining}")

    def _match(self, order, opposite):
        while order.remaining:
            resting = opposite.best()
            if resting is None or not order.accepts(resting.limit):
                break
            if resting.trader == order.trader:
                opposite.remove(resting)
                del self._open[resting.id]
                self._emit(f"cancelled {resting.id} self-trade")
            else:
                self._trade(order, resting, opposite)

    def _trade(self, order, resting, opposite):
        quantity = min(order.remaining, resting.displayed)
        price = resting.limit
        order.remaining -= quantity
        opposite.reduce(resting, quantity)
        self.last_price = price
        buy, sell = (order, resting) if order.side == BUY else (resting, order)
        self._on_trade(buy, sell, quantity, price)
        self._emit(f"trade {self.symbol} {quantity} @ {format_price(price)}"
                   f" buy={buy.id} sell={sell.id}")
        if resting.remaining == 0:
            del self._open[resting.id]
            self._emit(f"filled {resting.id}")


@dataclass
class Turnover:
    """What one trader bought, or sold, of one symbol."""
    quantity: int = 0
    value: int = 0

    def add(self, quantity, price):
        self.quantity += quantity
        self.value += quantity * price

    def average(self):
        if self.quantity == 0:
            return "-"
        # Rounded half up.
        return format_price((2 * self.value + self.quantity) // (2 * self.quantity))


class Exchange:
    def __init__(self, emit):
        self._emit = emit
        self._markets = {}
        self._order_symbols = {}  # id of every accepted order -> symbol
        # trader -> symbol -> side -> Turnover
        self._turnover = defaultdict(
            lambda: defaultdict(lambda: {BUY: Turnover(), SELL: Turnover()}))

    def add_symbol(self, symbol, tick, lot):
        if symbol in self._markets:
            raise CommandError("duplicate symbol")
        if lot == 0:
            raise CommandError("bad quantity")
        if tick == 0:
            raise CommandError("bad price")
        self._markets[symbol] = Market(symbol, tick, lot, self._emit,
                                       self._record_trade)

    def submit(self, order):
        market = self._market(order.symbol)
        self._validate(order, market)
        self._order_symbols[order.id] = order.symbol
        self._emit(f"accepted {order.id}")
        market.submit(order)

    def cancel(self, order_id):
        market = self._markets.get(self._order_symbols.get(order_id))
        if market is None or not market.has_open(order_id):
            raise CommandError("no such order")
        market.cancel(order_id)
        self._emit(f"cancelled {order_id}")

    def report_book(self, symbol):
        for line in self._market(symbol).report():
            self._emit(line)

    def report_trader(self, trader):
        self._emit(f"trader {trader}")
        if trader not in self._turnover:
            self._emit("  none")
            return
        for symbol, sides in sorted(self._turnover[trader].items()):
            bought, sold = sides[BUY], sides[SELL]
            self._emit(f"  {symbol} bought={bought.quantity} avg={bought.average()}"
                       f" sold={sold.quantity} avg={sold.average()}"
                       f" net={bought.quantity - sold.quantity}")

    def _market(self, symbol):
        if symbol not in self._markets:
            raise CommandError("unknown symbol")
        return self._markets[symbol]

    def _validate(self, order, market):
        if order.id in self._order_symbols:
            raise CommandError("duplicate id")
        if order.quantity == 0 or order.quantity % market.lot:
            raise CommandError("bad quantity")
        for price in (order.trigger, order.limit):
            if price is not None and (price == 0 or price % market.tick):
                raise CommandError("bad price")
        if order.limit is None and (order.tif == DAY or order.show is not None):
            raise CommandError("bad option")
        if order.show is not None and (
                order.tif != DAY or order.show == 0 or order.show % market.lot
                or order.show > order.quantity):
            raise CommandError("bad option")

    def _record_trade(self, buy, sell, quantity, price):
        for order in (buy, sell):
            turnover = self._turnover[order.trader][order.symbol][order.side]
            turnover.add(quantity, price)


# --------------------------------------------------------------------------
# Commands
# --------------------------------------------------------------------------

NAME = re.compile(r"[A-Za-z0-9_-]+")
QUANTITY = re.compile(r"[0-9]{1,9}")
PRICE = re.compile(r"([0-9]{1,7})\.([0-9]{2})")

# order type -> the prices that follow it
ORDER_TYPES = {
    "market": (),
    "limit": ("limit",),
    "stop": ("trigger",),
    "stoplimit": ("trigger", "limit"),
}


def parse_name(word):
    if not NAME.fullmatch(word):
        raise CommandError("bad command")
    return word


def parse_quantity(word):
    if not QUANTITY.fullmatch(word):
        raise CommandError("bad command")
    return int(word)


def parse_price(word):
    match = PRICE.fullmatch(word)
    if not match:
        raise CommandError("bad command")
    return int(match[1]) * 100 + int(match[2])


def parse_choice(word, choices):
    if word not in choices:
        raise CommandError("bad command")
    return word


def parse_options(words):
    options = {}
    for word in words:
        key, _, value = word.partition("=")
        if key in options:
            raise CommandError("bad command")
        if key == "tif":
            options[key] = parse_choice(value, (DAY, IOC, FOK))
        elif key == "show":
            options[key] = parse_quantity(value)
        else:
            raise CommandError("bad command")
    return options


def parse_order(words):
    """Build an Order from the words after "order"."""
    if len(words) < 6:
        raise CommandError("bad command")
    order_id, trader, symbol, side, quantity, order_type, *rest = words
    price_names = ORDER_TYPES[parse_choice(order_type, ORDER_TYPES)]
    if len(rest) < len(price_names):
        raise CommandError("bad command")
    prices = {name: parse_price(word) for name, word in zip(price_names, rest)}
    options = parse_options(rest[len(price_names):])
    return Order(
        id=parse_name(order_id),
        trader=parse_name(trader),
        symbol=parse_name(symbol),
        side=parse_choice(side, (BUY, SELL)),
        quantity=parse_quantity(quantity),
        limit=prices.get("limit"),
        trigger=prices.get("trigger"),
        tif=options.get("tif", DAY if "limit" in prices else IOC),
        show=options.get("show"),
    )


class Interpreter:
    def __init__(self, emit):
        self._exchange = Exchange(emit)

    def run(self, words):
        match words:
            case ["symbol", name, tick, lot]:
                self._exchange.add_symbol(parse_name(name), parse_price(tick),
                                          parse_quantity(lot))
            case ["order", *rest]:
                self._exchange.submit(parse_order(rest))
            case ["cancel", order_id]:
                self._exchange.cancel(parse_name(order_id))
            case ["book", symbol]:
                self._exchange.report_book(parse_name(symbol))
            case ["trader", name]:
                self._exchange.report_trader(parse_name(name))
            case _:
                raise CommandError("bad command")


def main():
    interpreter = Interpreter(print)
    for number, line in enumerate(sys.stdin, 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            interpreter.run(words)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
