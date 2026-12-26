"""A stock exchange matching engine driven by commands on standard input.

Prices are handled as whole cents throughout. The layers are:
  * Order, and BookSide / StopList which hold orders
  * Market: the matching rules for one symbol
  * Exchange: all symbols, order ids and trader positions
  * parsing and the command handlers
"""

import re
import sys
from bisect import bisect_left, insort
from collections import OrderedDict


class CommandError(Exception):
    """A command was rejected; the message is shown to the user."""


def format_price(cents):
    return "%d.%02d" % divmod(cents, 100)


# --------------------------------------------------------------------------
# Orders and the containers holding them

class Order:
    """An order; limit is None for market orders, trigger None unless the
    order is a stop, show None unless it is an iceberg."""

    def __init__(self, order_id, trader, symbol, side, quantity,
                 limit, trigger, tif, show):
        self.id = order_id
        self.trader = trader
        self.symbol = symbol
        self.side = side
        self.remaining = quantity
        self.limit = limit
        self.trigger = trigger
        self.tif = tif
        self.show = show
        self.displayed = 0  # meaningful while resting

    @property
    def is_buy(self):
        return self.side == "buy"

    def accepts(self, price):
        """True if the order may trade at a resting order's price."""
        if self.limit is None:
            return True
        return price <= self.limit if self.is_buy else price >= self.limit

    def refresh_display(self):
        self.displayed = self.remaining
        if self.show is not None:
            self.displayed = min(self.show, self.remaining)


class BookSide:
    """The resting orders of one side, by price and then queue position."""

    def __init__(self, is_buy):
        self.is_buy = is_buy
        self.prices = []  # ascending
        self.queues = {}  # price -> OrderedDict of id -> Order

    def add(self, order):
        if order.limit not in self.queues:
            insort(self.prices, order.limit)
            self.queues[order.limit] = OrderedDict()
        self.queues[order.limit][order.id] = order

    def remove(self, order):
        queue = self.queues[order.limit]
        del queue[order.id]
        if not queue:
            del self.queues[order.limit]
            del self.prices[bisect_left(self.prices, order.limit)]

    def move_to_back(self, order):
        self.queues[order.limit].move_to_end(order.id)

    def best(self):
        """Return the order that trades next, or None."""
        if not self.prices:
            return None
        price = self.prices[-1] if self.is_buy else self.prices[0]
        return next(iter(self.queues[price].values()))

    def by_priority(self):
        """Yield all orders, best first."""
        for price in reversed(self.prices) if self.is_buy else self.prices:
            yield from self.queues[price].values()

    def levels(self):
        """Yield (price, displayed quantity, order count), highest first."""
        for price in reversed(self.prices):
            queue = self.queues[price]
            yield price, sum(o.displayed for o in queue.values()), len(queue)


class StopList:
    """The waiting stops of one symbol."""

    def __init__(self):
        self.waiting = {}  # id -> (entry number, Order), in entry order
        self.entered = 0
        # Sorted (trigger, entry number, id) per side.
        self.by_trigger = {"buy": [], "sell": []}

    def add(self, order):
        self.entered += 1
        self.waiting[order.id] = self.entered, order
        insort(self.by_trigger[order.side],
               (order.trigger, self.entered, order.id))

    def remove(self, order):
        entry, _ = self.waiting.pop(order.id)
        keys = self.by_trigger[order.side]
        del keys[bisect_left(keys, (order.trigger, entry, order.id))]

    def orders(self):
        return [order for _, order in self.waiting.values()]

    def first_ready(self, last_price):
        """Return the earliest entered stop triggered by the price, or None."""
        buys, sells = self.by_trigger["buy"], self.by_trigger["sell"]
        ready = buys[:bisect_left(buys, (last_price + 1,))]
        ready += sells[bisect_left(sells, (last_price,)):]
        if not ready:
            return None
        _, order_id = min((entry, order_id) for _, entry, order_id in ready)
        return self.waiting[order_id][1]


# --------------------------------------------------------------------------
# Trading

class Position:
    """What a trader has bought and sold of one symbol."""

    def __init__(self):
        self.quantity = {"buy": 0, "sell": 0}
        self.value = {"buy": 0, "sell": 0}

    def record(self, side, quantity, price):
        self.quantity[side] += quantity
        self.value[side] += quantity * price

    def average(self, side):
        quantity = self.quantity[side]
        if not quantity:
            return "-"
        # Rounded half up to whole cents.
        return format_price((2 * self.value[side] + quantity) // (2 * quantity))

    def describe(self):
        bought, sold = self.quantity["buy"], self.quantity["sell"]
        return "bought=%d avg=%s sold=%d avg=%s net=%d" % (
            bought, self.average("buy"), sold, self.average("sell"),
            bought - sold)


class Market:
    """The book, the waiting stops and the matching rules of one symbol.

    emit(line) receives the events; record_trade(buyer, seller, symbol,
    quantity, price) is called for every trade.
    """

    def __init__(self, symbol, tick, lot, emit, record_trade):
        self.symbol = symbol
        self.tick = tick
        self.lot = lot
        self.emit = emit
        self.record_trade = record_trade
        self.sides = {"buy": BookSide(True), "sell": BookSide(False)}
        self.stops = StopList()
        self.last_price = None
        self.open_orders = {}  # id -> resting order or waiting stop
        self.resting_ids = set()

    def enter(self, order):
        """Process a newly accepted order and the stops it sets off."""
        if order.trigger is None:
            self._execute(order)
        else:
            self.stops.add(order)
            self.open_orders[order.id] = order
            self.emit("pending %s" % order.id)
        self._run_stops()

    def cancel(self, order_id):
        """Remove a resting order or waiting stop; False if there is none."""
        order = self.open_orders.get(order_id)
        if order is None:
            return False
        if order_id in self.resting_ids:
            self._remove_resting(order)
        else:
            self._remove_stop(order)
        return True

    def report(self):
        last = "none" if self.last_price is None else format_price(self.last_price)
        lines = ["book %s last=%s" % (self.symbol, last)]
        for label, side in (("ask", "sell"), ("bid", "buy")):
            for price, quantity, count in self.sides[side].levels():
                lines.append("%s %s %d %d" % (
                    label, format_price(price), quantity, count))
        for stop in self.stops.orders():
            lines.append("stop %s %s %s" % (
                stop.id, stop.side, format_price(stop.trigger)))
        return lines

    def _run_stops(self):
        while self.last_price is not None:
            stop = self.stops.first_ready(self.last_price)
            if stop is None:
                return
            self._remove_stop(stop)
            self.emit("triggered %s" % stop.id)
            self._execute(stop)

    def _execute(self, order):
        opposite = self.sides["sell" if order.is_buy else "buy"]
        if order.tif == "fok" and not self._can_fill(order, opposite):
            self.emit("killed %s" % order.id)
            return
        self._match(order, opposite)
        if not order.remaining:
            self.emit("filled %s" % order.id)
        elif order.tif == "day":
            self._rest(order)
            self.emit("resting %s %d" % (order.id, order.remaining))
        else:
            self.emit("expired %s %d" % (order.id, order.remaining))

    @staticmethod
    def _can_fill(order, opposite):
        """True if other traders' acceptable orders cover the whole order."""
        available = 0
        for resting in opposite.by_priority():
            if not order.accepts(resting.limit):
                return False
            if resting.trader != order.trader:
                available += resting.remaining
                if available >= order.remaining:
                    return True
        return False

    def _match(self, order, opposite):
        while order.remaining:
            resting = opposite.best()
            if resting is None or not order.accepts(resting.limit):
                return
            if resting.trader == order.trader:
                self._remove_resting(resting)
                self.emit("cancelled %s self-trade" % resting.id)
            else:
                self._trade(order, resting, opposite)

    def _trade(self, order, resting, opposite):
        quantity = min(order.remaining, resting.displayed)
        price = resting.limit
        order.remaining -= quantity
        resting.remaining -= quantity
        resting.displayed -= quantity
        self.last_price = price
        buy, sell = (order, resting) if order.is_buy else (resting, order)
        self.record_trade(buy.trader, sell.trader, self.symbol, quantity, price)
        self.emit("trade %s %d @ %s buy=%s sell=%s" % (
            self.symbol, quantity, format_price(price), buy.id, sell.id))
        if not resting.remaining:
            self._remove_resting(resting)
            self.emit("filled %s" % resting.id)
        elif not resting.displayed:
            resting.refresh_display()
            opposite.move_to_back(resting)

    def _rest(self, order):
        order.refresh_display()
        self.sides[order.side].add(order)
        self.open_orders[order.id] = order
        self.resting_ids.add(order.id)

    def _remove_resting(self, order):
        self.sides[order.side].remove(order)
        self.resting_ids.remove(order.id)
        del self.open_orders[order.id]

    def _remove_stop(self, order):
        self.stops.remove(order)
        del self.open_orders[order.id]


# --------------------------------------------------------------------------
# Command syntax

def bad_command():
    return CommandError("bad command")


def parse_name(word):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", word):
        raise bad_command()
    return word


def parse_quantity(word):
    if not re.fullmatch(r"[0-9]{1,9}", word):
        raise bad_command()
    return int(word)


def parse_price(word):
    """Parse a price into cents."""
    if not re.fullmatch(r"[0-9]{1,7}\.[0-9]{2}", word):
        raise bad_command()
    return int(word.replace(".", ""))


# TYPE word -> names of the prices that follow it
ORDER_TYPES = {
    "market": (),
    "limit": ("limit",),
    "stop": ("trigger",),
    "stoplimit": ("trigger", "limit"),
}


def parse_options(words):
    """Parse [OPTION...] into a dict with the keys tif and show."""
    options = {}
    for word in words:
        key, _, value = word.partition("=")
        if key in options:
            raise bad_command()
        if key == "tif" and value in ("day", "ioc", "fok"):
            options[key] = value
        elif key == "show":
            options[key] = parse_quantity(value)
        else:
            raise bad_command()
    return options


def parse_order(words):
    """Parse the operands of the order command into an Order."""
    if len(words) < 6:
        raise bad_command()
    order_id, trader, symbol = map(parse_name, words[:3])
    side, quantity, order_type = words[3], parse_quantity(words[4]), words[5]
    if side not in ("buy", "sell") or order_type not in ORDER_TYPES:
        raise bad_command()
    price_names = ORDER_TYPES[order_type]
    price_words = words[6:6 + len(price_names)]
    if len(price_words) != len(price_names):
        raise bad_command()
    prices = dict(zip(price_names, map(parse_price, price_words)))
    options = parse_options(words[6 + len(price_names):])
    default_tif = "day" if "limit" in prices else "ioc"
    return Order(order_id, trader, symbol, side, quantity,
                 prices.get("limit"), prices.get("trigger"),
                 options.get("tif", default_tif), options.get("show"))


def is_multiple(number, unit):
    """True for positive multiples of unit."""
    return number > 0 and number % unit == 0


def check_order(order, market):
    """Raise CommandError if the order breaks the rules of its market."""
    if not is_multiple(order.remaining, market.lot):
        raise CommandError("bad quantity")
    for price in (order.limit, order.trigger):
        if price is not None and not is_multiple(price, market.tick):
            raise CommandError("bad price")
    if order.limit is None and order.tif == "day":
        raise CommandError("bad option")
    if order.show is not None and (
            order.tif != "day"
            or not is_multiple(order.show, market.lot)
            or order.show > order.remaining):
        raise CommandError("bad option")


# --------------------------------------------------------------------------
# Commands

class Exchange:
    """All markets and traders. Output lines are collected in self.output."""

    def __init__(self):
        self.output = []
        self.markets = {}
        self.market_of_order = {}  # id of every accepted order -> Market
        self.positions = {}        # trader -> symbol -> Position
        self.commands = {
            "symbol": self.symbol,
            "order": self.order,
            "cancel": self.cancel,
            "book": self.book,
            "trader": self.trader,
        }

    def execute(self, words):
        handler = self.commands.get(words[0])
        if handler is None:
            raise bad_command()
        handler(words[1:])

    def symbol(self, words):
        if len(words) != 3:
            raise bad_command()
        name = parse_name(words[0])
        tick = parse_price(words[1])
        lot = parse_quantity(words[2])
        if name in self.markets:
            raise CommandError("duplicate symbol")
        if not lot:
            raise CommandError("bad quantity")
        if not tick:
            raise CommandError("bad price")
        self.markets[name] = Market(name, tick, lot,
                                    self.output.append, self._record_trade)

    def order(self, words):
        order = parse_order(words)
        market = self._market(order.symbol)
        if order.id in self.market_of_order:
            raise CommandError("duplicate id")
        check_order(order, market)
        self.market_of_order[order.id] = market
        self.output.append("accepted %s" % order.id)
        market.enter(order)

    def cancel(self, words):
        order_id = self._single_name(words)
        market = self.market_of_order.get(order_id)
        if market is None or not market.cancel(order_id):
            raise CommandError("no such order")
        self.output.append("cancelled %s" % order_id)

    def book(self, words):
        self.output += self._market(self._single_name(words)).report()

    def trader(self, words):
        name = self._single_name(words)
        self.output.append("trader %s" % name)
        positions = self.positions.get(name)
        if not positions:
            self.output.append("  none")
            return
        for symbol in sorted(positions):
            self.output.append("  %s %s" % (symbol, positions[symbol].describe()))

    @staticmethod
    def _single_name(words):
        if len(words) != 1:
            raise bad_command()
        return parse_name(words[0])

    def _market(self, symbol):
        if symbol not in self.markets:
            raise CommandError("unknown symbol")
        return self.markets[symbol]

    def _record_trade(self, buyer, seller, symbol, quantity, price):
        for trader, side in ((buyer, "buy"), (seller, "sell")):
            positions = self.positions.setdefault(trader, {})
            position = positions.setdefault(symbol, Position())
            position.record(side, quantity, price)


def run(text):
    """Execute all commands in text and return the output lines."""
    exchange = Exchange()
    for number, line in enumerate(text.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            exchange.execute(words)
        except CommandError as error:
            exchange.output.append("line %d: %s" % (number, error))
    return exchange.output


def main():
    sys.stdout.writelines(line + "\n" for line in run(sys.stdin.read()))


if __name__ == "__main__":
    main()
