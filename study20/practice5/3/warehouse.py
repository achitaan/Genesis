"""Warehouse stock tracking with bins, lots and first-in-first-out picking.

  bin NAME CAPACITY
  item SKU REORDER_LEVEL DESCRIPTION...
  receive SKU QTY UNIT_COST BIN LOT
  pick SKU QTY ORDER
  move SKU QTY FROM_BIN TO_BIN
  count SKU BIN ACTUAL
  stock [SKU]
  bins
  value
  reorder
  history SKU
"""

import sys
from collections import deque


class StockError(Exception):
    pass


class Lot:
    __slots__ = ("code", "qty", "cost_cents", "bin", "serial")

    def __init__(self, code, qty, cost_cents, bin_, serial):
        self.code = code
        self.qty = qty
        self.cost_cents = cost_cents
        self.bin = bin_
        self.serial = serial

    def split(self, qty, target):
        """Take qty units out of this lot into a new lot held in target."""
        self.qty -= qty
        return Lot(self.code, qty, self.cost_cents, target, self.serial)


class Bin:
    def __init__(self, name, capacity):
        self.name = name
        self.capacity = capacity
        self.used = 0

    @property
    def free(self):
        return self.capacity - self.used

    def add(self, qty):
        if qty > self.free:
            raise StockError(f"bin {self.name} has room for only {self.free}")
        self.used += qty

    def remove(self, qty):
        self.used -= qty


class Item:
    def __init__(self, sku, reorder_level, description):
        self.sku = sku
        self.reorder_level = reorder_level
        self.description = description
        self.lots = deque()
        self.log = []

    @property
    def on_hand(self):
        return sum(lot.qty for lot in self.lots)

    @property
    def value_cents(self):
        return sum(lot.qty * lot.cost_cents for lot in self.lots)

    def in_bin(self, name):
        return sum(lot.qty for lot in self.lots if lot.bin.name == name)

    def insert(self, lot):
        """Keep lots ordered by the order in which they arrived."""
        position = 0
        while position < len(self.lots) and self.lots[position].serial <= lot.serial:
            position += 1
        self.lots.insert(position, lot)

    def prune(self):
        self.lots = deque(lot for lot in self.lots if lot.qty > 0)


class Warehouse:
    def __init__(self):
        self.bins = {}
        self.items = {}
        self.serial = 0
        self.cogs_cents = 0
        self.shrink_cents = 0

    def find_bin(self, name):
        try:
            return self.bins[name]
        except KeyError:
            raise StockError(f"unknown bin {name}") from None

    def find_item(self, sku):
        try:
            return self.items[sku]
        except KeyError:
            raise StockError(f"unknown item {sku}") from None

    def add_bin(self, name, capacity):
        if name in self.bins:
            raise StockError(f"bin {name} already defined")
        self.bins[name] = Bin(name, capacity)

    def add_item(self, sku, level, description):
        if sku in self.items:
            raise StockError(f"item {sku} already defined")
        self.items[sku] = Item(sku, level, description)

    def receive(self, sku, qty, cost_cents, bin_name, lot_code):
        item = self.find_item(sku)
        target = self.find_bin(bin_name)
        if any(lot.code == lot_code for lot in item.lots):
            raise StockError(f"lot {lot_code} of {sku} is already in stock")
        target.add(qty)
        self.serial += 1
        item.lots.append(Lot(lot_code, qty, cost_cents, target, self.serial))
        item.log.append(f"received {qty} into {bin_name} (lot {lot_code})")

    def pick(self, sku, qty, order):
        item = self.find_item(sku)
        if qty > item.on_hand:
            raise StockError(f"only {item.on_hand} of {sku} on hand, {qty} wanted")
        remaining = qty
        taken = []
        for lot in item.lots:
            if remaining == 0:
                break
            amount = min(lot.qty, remaining)
            lot.qty -= amount
            lot.bin.remove(amount)
            remaining -= amount
            self.cogs_cents += amount * lot.cost_cents
            taken.append((lot.bin.name, lot.code, amount))
        item.prune()
        item.log.append(f"picked {qty} for order {order}")
        return taken

    def move(self, sku, qty, source_name, target_name):
        item = self.find_item(sku)
        source = self.find_bin(source_name)
        target = self.find_bin(target_name)
        if source is target:
            raise StockError("source and target bins are the same")
        available = item.in_bin(source_name)
        if qty > available:
            raise StockError(f"bin {source_name} holds only {available} of {sku}")
        target.add(qty)
        source.remove(qty)
        moved = []
        remaining = qty
        for lot in item.lots:
            if lot.bin is source and remaining:
                amount = min(lot.qty, remaining)
                moved.append(lot.split(amount, target))
                remaining -= amount
        for lot in moved:
            item.insert(lot)
        item.prune()
        item.log.append(f"moved {qty} from {source_name} to {target_name}")

    def count(self, sku, bin_name, actual):
        """Adjust the book quantity of one bin to a physical count."""
        item = self.find_item(sku)
        place = self.find_bin(bin_name)
        book = item.in_bin(bin_name)
        difference = actual - book
        if difference == 0:
            return 0
        held = [lot for lot in item.lots if lot.bin is place]
        if difference > 0:
            if not held:
                raise StockError(f"no {sku} lot in {bin_name} to add surplus to")
            place.add(difference)
            held[-1].qty += difference
            self.shrink_cents -= difference * held[-1].cost_cents
        else:
            missing = -difference
            for lot in held:
                amount = min(lot.qty, missing)
                lot.qty -= amount
                missing -= amount
                self.shrink_cents += amount * lot.cost_cents
            place.remove(-difference)
            item.prune()
        item.log.append(f"count in {bin_name}: {book} -> {actual}")
        return difference


def dollars(cents):
    sign = "-" if cents < 0 else ""
    whole, part = divmod(abs(cents), 100)
    return f"{sign}${whole:,}.{part:02d}"


def whole_number(text, what, minimum=1):
    if not (text.isascii() and text.isdigit()):
        raise StockError(f"{what} must be a whole number, got '{text}'")
    value = int(text)
    if value < minimum:
        raise StockError(f"{what} must be at least {minimum}")
    if value > 1_000_000:
        raise StockError(f"{what} is unreasonably large")
    return value


def price(text):
    whole, dot, part = text.partition(".")
    if not whole.isdigit() or (dot and not (part.isdigit() and len(part) <= 2)):
        raise StockError(f"bad unit cost '{text}'")
    return int(whole) * 100 + int(part.ljust(2, "0") or 0)


def show_stock(warehouse, skus):
    for sku in skus:
        item = warehouse.find_item(sku)
        print(f"{sku} {item.description}: {item.on_hand} on hand")
        for lot in item.lots:
            print(f"    lot {lot.code:<8} bin {lot.bin.name:<5} qty {lot.qty:>5} @ {dollars(lot.cost_cents)}")


def cmd_bin(warehouse, name, capacity):
    warehouse.add_bin(name, whole_number(capacity, "capacity"))


def cmd_item(warehouse, sku, level, *description):
    if not description:
        raise StockError("item needs a description")
    warehouse.add_item(sku, whole_number(level, "reorder level", 0), " ".join(description))


def cmd_receive(warehouse, sku, qty, cost, bin_name, lot):
    warehouse.receive(sku, whole_number(qty, "quantity"), price(cost), bin_name, lot)


def cmd_pick(warehouse, sku, qty, order):
    taken = warehouse.pick(sku, whole_number(qty, "quantity"), order)
    parts = ", ".join(f"{n} from {b}/{code}" for b, code, n in taken)
    print(f"order {order}: {sku} x{qty}: {parts}")


def cmd_move(warehouse, sku, qty, source, target):
    warehouse.move(sku, whole_number(qty, "quantity"), source, target)
    print(f"moved {qty} {sku}: {source} -> {target}")


def cmd_count(warehouse, sku, bin_name, actual):
    difference = warehouse.count(sku, bin_name, whole_number(actual, "count", 0))
    if difference:
        print(f"count {sku} in {bin_name}: adjusted by {difference:+d}")
    else:
        print(f"count {sku} in {bin_name}: matches the books")


def cmd_stock(warehouse, sku=None):
    show_stock(warehouse, [sku] if sku else sorted(warehouse.items))


def cmd_bins(warehouse):
    for name, place in sorted(warehouse.bins.items()):
        filled = place.used * 20 // place.capacity
        print(f"{name:<5} [{'#' * filled:<20}] {place.used}/{place.capacity}")


def cmd_value(warehouse):
    total = 0
    for sku, item in sorted(warehouse.items.items()):
        total += item.value_cents
        print(f"{sku:<8} {item.on_hand:>6} units {dollars(item.value_cents):>12}")
    print(f"total stock value {dollars(total)}")
    print(f"cost of goods picked {dollars(warehouse.cogs_cents)}")
    print(f"shrinkage {dollars(warehouse.shrink_cents)}")


def cmd_reorder(warehouse):
    low = [i for i in warehouse.items.values() if i.on_hand <= i.reorder_level]
    if not low:
        print("nothing needs reordering")
        return
    for item in sorted(low, key=lambda i: (i.on_hand - i.reorder_level, i.sku)):
        short = item.reorder_level - item.on_hand
        print(f"reorder {item.sku} ({item.description}): {item.on_hand} on hand, {short} under level")


def cmd_history(warehouse, sku):
    item = warehouse.find_item(sku)
    print(f"history of {sku}")
    for number, entry in enumerate(item.log, 1):
        print(f"  {number}. {entry}")


COMMANDS = {
    "bin": (cmd_bin, 2, 2),
    "item": (cmd_item, 3, None),
    "receive": (cmd_receive, 5, 5),
    "pick": (cmd_pick, 3, 3),
    "move": (cmd_move, 4, 4),
    "count": (cmd_count, 3, 3),
    "stock": (cmd_stock, 0, 1),
    "bins": (cmd_bins, 0, 0),
    "value": (cmd_value, 0, 0),
    "reorder": (cmd_reorder, 0, 0),
    "history": (cmd_history, 1, 1),
}


def execute(warehouse, words):
    name, *args = words
    if name not in COMMANDS:
        raise StockError(f"unknown command {name}")
    function, low, high = COMMANDS[name]
    if len(args) < low or (high is not None and len(args) > high):
        raise StockError(f"wrong number of arguments for {name}")
    function(warehouse, *args)


def main():
    warehouse = Warehouse()
    for line_number, line in enumerate(sys.stdin, start=1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            execute(warehouse, words)
        except StockError as error:
            print(f"! line {line_number}: {error}")


if __name__ == "__main__":
    main()
