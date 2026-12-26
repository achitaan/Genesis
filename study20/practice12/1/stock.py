"""Inventory ledger with FIFO, LIFO and average costing.

Records are dated lines; the date column must never go backwards:

    item SKU METHOD [reorder N] Name...        METHOD: fifo, lifo or average
    YYYY-MM-DD buy SKU QTY @ COST
    YYYY-MM-DD sell SKU QTY @ PRICE
    YYYY-MM-DD return SKU QTY                  customer returns part of the last sale
    YYYY-MM-DD writeoff SKU QTY Reason...
    YYYY-MM-DD count SKU QTY                   adjust to a physical count
    layers SKU / stock / profit [YYYY-MM] / journal [SKU] / compare SKU
"""

import sys
from abc import ABC, abstractmethod
from collections import defaultdict, deque
from dataclasses import dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal, InvalidOperation
from typing import Callable, ClassVar, Iterable, Iterator, Optional

CENT = Decimal("0.01")
UNIT_PRECISION = Decimal("0.0001")
ZERO = Decimal(0)


class StockError(Exception):
    """A record that is rejected without changing the ledger."""


def money(amount: Decimal) -> str:
    return f"{amount.quantize(CENT, rounding=ROUND_HALF_EVEN):,}"


@dataclass(frozen=True)
class Layer:
    """Units bought together at one unit cost."""

    received: date
    quantity: int
    unit_cost: Decimal

    @property
    def value(self) -> Decimal:
        return self.quantity * self.unit_cost


class CostPool(ABC):
    """Stock on hand as cost layers; subclasses decide which leave first."""

    registry: ClassVar[dict[str, type["CostPool"]]] = {}
    method: ClassVar[str]

    def __init_subclass__(cls, *, method: str) -> None:
        cls.method = method
        CostPool.registry[method] = cls

    def __init__(self) -> None:
        self.layers: deque[Layer] = deque()

    @property
    def quantity(self) -> int:
        return sum(layer.quantity for layer in self.layers)

    @property
    def value(self) -> Decimal:
        return sum((layer.value for layer in self.layers), ZERO)

    def receive(self, layer: Layer) -> None:
        self.layers.append(layer)

    def issue(self, quantity: int) -> list[Layer]:
        """Remove units and return the layers (or parts of them) used."""
        if quantity > self.quantity:
            raise StockError(f"only {self.quantity} in stock, {quantity} wanted")
        used = []
        while quantity:
            layer = self.pop_next()
            taken = min(quantity, layer.quantity)
            used.append(replace(layer, quantity=taken))
            if taken < layer.quantity:
                self.push_back(replace(layer, quantity=layer.quantity - taken))
            quantity -= taken
        return used

    def put_back(self, layers: Iterable[Layer]) -> None:
        """Undo part of an issue; the given layers would have left next."""
        for layer in layers:
            self.push_back(layer)

    @abstractmethod
    def pop_next(self) -> Layer:
        """Take the layer that is next to leave."""

    @abstractmethod
    def push_back(self, layer: Layer) -> None:
        """Return a layer so that it is next to leave."""


class FifoPool(CostPool, method="fifo"):
    def pop_next(self) -> Layer:
        return self.layers.popleft()

    def push_back(self, layer: Layer) -> None:
        self.layers.appendleft(layer)


class LifoPool(CostPool, method="lifo"):
    def pop_next(self) -> Layer:
        return self.layers.pop()

    def push_back(self, layer: Layer) -> None:
        self.layers.append(layer)


class AveragePool(CostPool, method="average"):
    """Keeps a single layer whose cost is the moving average."""

    def receive(self, layer: Layer) -> None:
        super().receive(layer)
        quantity, value = self.quantity, self.value
        average = (value / quantity).quantize(UNIT_PRECISION, rounding=ROUND_HALF_EVEN)
        self.layers = deque([Layer(layer.received, quantity, average)])

    def pop_next(self) -> Layer:
        return self.layers.pop()

    def push_back(self, layer: Layer) -> None:
        self.receive(layer)


@dataclass(frozen=True)
class Entry:
    """One line of the journal."""

    when: date
    sku: str
    kind: str
    quantity: int
    cost: Decimal
    revenue: Decimal = ZERO
    note: str = ""


@dataclass
class Sale:
    price: Decimal
    layers: list[Layer]


@dataclass
class Item:
    sku: str
    name: str
    pool: CostPool
    reorder_level: int = 0
    last_sale: Optional[Sale] = None

    @property
    def needs_reorder(self) -> bool:
        return self.pool.quantity < self.reorder_level


@dataclass
class Ledger:
    items: dict[str, Item] = field(default_factory=dict)
    journal: list[Entry] = field(default_factory=list)

    def item(self, sku: str) -> Item:
        if sku not in self.items:
            raise StockError(f"unknown item {sku}")
        return self.items[sku]

    def add_item(self, item: Item) -> None:
        if item.sku in self.items:
            raise StockError(f"item {item.sku} already exists")
        self.items[item.sku] = item

    def post(self, entry: Entry) -> Entry:
        self.journal.append(entry)
        return entry

    def check_date(self, when: date) -> None:
        if self.journal and when < self.journal[-1].when:
            raise StockError(f"{when} is before the last entry, {self.journal[-1].when}")

    def buy(self, when: date, sku: str, quantity: int, cost: Decimal) -> Entry:
        self.item(sku).pool.receive(Layer(when, quantity, cost))
        return self.post(Entry(when, sku, "buy", quantity, quantity * cost))

    def sell(self, when: date, sku: str, quantity: int, price: Decimal) -> Entry:
        item = self.item(sku)
        used = item.pool.issue(quantity)
        item.last_sale = Sale(price, used)
        return self.post(Entry(when, sku, "sell", -quantity, -total(used), quantity * price))

    def take_return(self, when: date, sku: str, quantity: int) -> Entry:
        item = self.item(sku)
        sale = item.last_sale
        available = sum(layer.quantity for layer in sale.layers) if sale else 0
        if sale is None or quantity > available:
            raise StockError(f"cannot return {quantity}, the last sale has {available} left")
        returned = []
        remaining = quantity
        while remaining:
            layer = sale.layers.pop()
            taken = min(remaining, layer.quantity)
            returned.append(replace(layer, quantity=taken))
            if taken < layer.quantity:
                sale.layers.append(replace(layer, quantity=layer.quantity - taken))
            remaining -= taken
        item.pool.put_back(returned)
        return self.post(
            Entry(when, sku, "return", quantity, total(returned), -quantity * sale.price)
        )

    def write_off(self, when: date, sku: str, quantity: int, reason: str) -> Entry:
        used = self.item(sku).pool.issue(quantity)
        return self.post(Entry(when, sku, "writeoff", -quantity, -total(used), note=reason))

    def count(self, when: date, sku: str, counted: int) -> Entry:
        pool = self.item(sku).pool
        difference = counted - pool.quantity
        if difference < 0:
            return self.write_off(when, sku, -difference, "count shortage")
        if difference == 0:
            return self.post(Entry(when, sku, "count", 0, ZERO, note="as expected"))
        if not pool.layers:
            raise StockError("cannot value found units, there is no cost to go by")
        cost = pool.layers[-1].unit_cost
        pool.receive(Layer(when, difference, cost))
        return self.post(
            Entry(when, sku, "found", difference, difference * cost, note="count surplus")
        )


def total(layers: Iterable[Layer]) -> Decimal:
    return sum((layer.value for layer in layers), ZERO)


def parse_quantity(text: str, minimum: int = 1) -> int:
    if not text.isdecimal() or int(text) < minimum:
        raise StockError(f"bad quantity {text!r}")
    return int(text)


def parse_price(text: str) -> Decimal:
    try:
        price = Decimal(text)
    except InvalidOperation:
        raise StockError(f"bad amount {text!r}") from None
    if not price.is_finite() or price < 0:
        raise StockError(f"bad amount {text!r}")
    return price


class Console:
    """Translates input lines into ledger operations and reports."""

    def __init__(self) -> None:
        self.ledger = Ledger()
        self.reports: dict[str, Callable[..., Iterator[str]]] = {
            "layers": self.report_layers,
            "stock": self.report_stock,
            "profit": self.report_profit,
            "journal": self.report_journal,
            "compare": self.report_compare,
        }

    def execute(self, line: str) -> Iterable[str]:
        command, *args = line.split()
        if command == "item":
            return self.define_item(args)
        if command in self.reports:
            try:
                return self.reports[command](*args)
            except TypeError:
                raise StockError(f"wrong number of arguments for {command}") from None
        if command[0].isdigit():
            return self.record(command, args)
        raise StockError(f"unknown command {command!r}")

    def define_item(self, args: list[str]) -> list[str]:
        match args:
            case [sku, method, "reorder", level, first, *rest]:
                reorder = parse_quantity(level)
            case [sku, method, first, *rest]:
                reorder = 0
            case _:
                raise StockError("usage: item SKU METHOD [reorder N] Name")
        if method not in CostPool.registry:
            raise StockError(f"unknown costing method {method!r}")
        name = " ".join([first, *rest])
        self.ledger.add_item(Item(sku, name, CostPool.registry[method](), reorder))
        return []

    def record(self, date_text: str, args: list[str]) -> Iterator[str]:
        try:
            when = date.fromisoformat(date_text)
        except ValueError:
            raise StockError(f"bad date {date_text!r}") from None
        self.ledger.check_date(when)
        match args:
            case ["buy", sku, quantity, "@", cost]:
                entry = self.ledger.buy(when, sku, parse_quantity(quantity), parse_price(cost))
            case ["sell", sku, quantity, "@", price]:
                entry = self.ledger.sell(when, sku, parse_quantity(quantity), parse_price(price))
            case ["return", sku, quantity]:
                entry = self.ledger.take_return(when, sku, parse_quantity(quantity))
            case ["writeoff", sku, quantity, *reason] if reason:
                entry = self.ledger.write_off(when, sku, parse_quantity(quantity), " ".join(reason))
            case ["count", sku, quantity]:
                entry = self.ledger.count(when, sku, parse_quantity(quantity, minimum=0))
            case _:
                raise StockError("cannot understand this record")
        yield format_entry(entry)
        item = self.ledger.item(entry.sku)
        if entry.quantity < 0 and item.needs_reorder:
            yield f"  reorder {item.name}: {item.pool.quantity} left, level {item.reorder_level}"

    def report_layers(self, sku: str) -> Iterator[str]:
        item = self.ledger.item(sku)
        yield f"{item.name} ({item.pool.method}), {item.pool.quantity} units"
        for layer in item.pool.layers:
            yield f"  {layer.received} {layer.quantity:>5} @ {layer.unit_cost:<8} {money(layer.value):>10}"

    def report_stock(self) -> Iterator[str]:
        yield f"{'item':<8}{'method':<9}{'units':>6}{'value':>12}"
        for item in sorted(self.ledger.items.values(), key=lambda item: item.sku):
            flag = "  low" if item.needs_reorder else ""
            pool = item.pool
            yield f"{item.sku:<8}{pool.method:<9}{pool.quantity:>6}{money(pool.value):>12}{flag}"
        value = sum((item.pool.value for item in self.ledger.items.values()), ZERO)
        yield f"{'total':<23}{money(value):>12}"

    def report_profit(self, month: str = "") -> Iterator[str]:
        revenue: defaultdict[str, Decimal] = defaultdict(Decimal)
        cost: defaultdict[str, Decimal] = defaultdict(Decimal)
        losses = ZERO
        for entry in self.ledger.journal:
            if not entry.when.isoformat().startswith(month):
                continue
            if entry.kind in ("sell", "return"):
                revenue[entry.sku] += entry.revenue
                cost[entry.sku] -= entry.cost
            elif entry.kind in ("writeoff", "found"):
                losses -= entry.cost
        yield f"profit for {month or 'all months'}"
        for sku in sorted(revenue):
            margin = revenue[sku] - cost[sku]
            share = f"{margin / revenue[sku]:.1%}" if revenue[sku] else "-"
            yield f"  {sku:<8}{money(revenue[sku]):>12}{money(cost[sku]):>12}{money(margin):>12}{share:>8}"
        gross = sum(revenue.values(), ZERO) - sum(cost.values(), ZERO)
        yield f"  gross {money(gross)}, stock losses {money(losses)}, net {money(gross - losses)}"

    def report_journal(self, sku: str = "") -> Iterator[str]:
        if sku:
            self.ledger.item(sku)
        for entry in self.ledger.journal:
            if sku in ("", entry.sku):
                yield format_entry(entry)

    def report_compare(self, sku: str) -> Iterator[str]:
        """Replay purchases and issues of an item under every costing method."""
        self.ledger.item(sku)
        history = [entry for entry in self.ledger.journal if entry.sku == sku]
        for method, pool_type in CostPool.registry.items():
            pool, issued = pool_type(), ZERO
            for entry in history:
                if entry.quantity > 0:
                    unit = entry.cost / entry.quantity
                    pool.receive(Layer(entry.when, entry.quantity, unit))
                elif entry.quantity < 0:
                    issued += total(pool.issue(-entry.quantity))
            yield f"  {method:<8} issued {money(issued):>10}  on hand {money(pool.value):>10}"


def format_entry(entry: Entry) -> str:
    text = f"{entry.when} {entry.kind:<9}{entry.sku:<6}{entry.quantity:>+6} cost {money(entry.cost):>10}"
    if entry.revenue:
        text += f" revenue {money(entry.revenue):>10}"
    return f"{text} {entry.note}".rstrip()


def main() -> None:
    console = Console()
    for number, raw in enumerate(sys.stdin, start=1):
        line = raw.partition("#")[0].strip()
        if not line:
            continue
        try:
            for output in console.execute(line):
                print(output)
        except StockError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
