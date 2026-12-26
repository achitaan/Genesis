"""Vending machine controller with exact change, driven by an event script.

The controller is a table-driven state machine.  Handlers are registered with
the @on decorator for a (state, event) pair and return the next state.
"""

import re
import sys
from collections import Counter
from collections.abc import Callable
from decimal import Decimal, InvalidOperation
from enum import StrEnum
from typing import NamedTuple, TypeAlias

COINS: tuple[int, ...] = (200, 100, 50, 20, 10, 5)
NOTES: tuple[int, ...] = (1000, 500)
CREDIT_LIMIT = 2000
SERVICE_PIN = "4711"
MAX_PIN_ERRORS = 3
SLOT = re.compile(r"[A-F][1-9]")


class State(StrEnum):
    IDLE = "idle"
    CREDIT = "credit"
    CONFIRM = "confirm"         # waiting for yes/no: no exact change available
    SERVICE = "service"
    LOCKED = "locked"           # too many wrong PINs
    TILTED = "tilted"           # needs a technician after a jam


class Rejected(Exception):
    """The event is understood but refused; the state stays the same."""


class Product(NamedTuple):
    name: str
    price: int
    stock: int
    capacity: int


Handler: TypeAlias = Callable[["Machine", list[str]], State | None]
TABLE: dict[tuple[State, str], Handler] = {}


def on(event: str, *states: State) -> Callable[[Handler], Handler]:
    """Register a handler for an event in the given states."""

    def register(handler: Handler) -> Handler:
        for state in states:
            key = (state, event)
            assert key not in TABLE, f"duplicate transition {key}"
            TABLE[key] = handler
        return handler

    return register


def euro(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"


def parse_money(text: str) -> int:
    try:
        cents = Decimal(text) * 100
    except InvalidOperation:
        raise Rejected(f"{text!r} is not an amount") from None
    if not cents.is_finite() or cents <= 0 or cents != cents.to_integral_value():
        raise Rejected(f"{text!r} is not a valid amount")
    return int(cents)


def parse_count(text: str, limit: int = 100) -> int:
    if not text.isdecimal() or not 1 <= int(text) <= limit:
        raise Rejected(f"count must be 1 to {limit}, got {text!r}")
    return int(text)


def make_change(amount: int, supply: Counter[int]) -> Counter[int] | None:
    """Fewest coins that make the amount from a limited supply, or None.

    Greedy choice fails with limited coins (60 from one 50 and three 20s), so
    build the best way for every reachable sum, one denomination at a time.
    """
    best: dict[int, tuple[int, ...]] = {0: ()}
    for coin in COINS:
        extended = dict(best)
        for total, used in best.items():
            for extra in range(1, supply[coin] + 1):
                reached = total + coin * extra
                if reached > amount:
                    break
                candidate = used + (coin,) * extra
                if reached not in extended or len(candidate) < len(extended[reached]):
                    extended[reached] = candidate
        best = extended
    return Counter(best[amount]) if amount in best else None


def describe(money: Counter[int]) -> str:
    parts = [f"{n}x{euro(c)}" for c, n in sorted(money.items(), reverse=True) if n]
    return " ".join(parts) or "nothing"


def value(money: Counter[int]) -> int:
    return sum(coin * count for coin, count in money.items())


class Machine:
    def __init__(self) -> None:
        self.state = State.IDLE
        self.slots: dict[str, Product] = {}
        self.vault: Counter[int] = Counter()
        self.inserted: Counter[int] = Counter()
        self.basket: str | None = None
        self.pin_errors = 0
        self.jammed: set[str] = set()
        self.sales: Counter[str] = Counter()
        self.revenue = 0
        self.shortfall = 0

    @property
    def credit(self) -> int:
        return value(self.inserted)

    def say(self, text: str) -> None:
        print(f"    {text}")

    def handle(self, event: str, args: list[str]) -> None:
        handler = TABLE.get((self.state, event))
        if handler is None:
            known = any(name == event for _, name in TABLE)
            reason = f"not possible while {self.state}" if known else "unknown event"
            self.say(f"! {event}: {reason}")
            return
        try:
            following = handler(self, args)
        except Rejected as refusal:
            self.say(f"! {refusal}")
            return
        if following is not None and following != self.state:
            self.say(f"[{self.state} -> {following}]")
            self.state = following

    # Helpers shared by the handlers

    def product(self, code: str) -> Product:
        if not SLOT.fullmatch(code):
            raise Rejected(f"bad slot {code!r}")
        if code not in self.slots:
            raise Rejected(f"slot {code} is empty")
        return self.slots[code]

    def refund(self) -> None:
        """Give back exactly the coins and notes that were put in."""
        if self.inserted:
            self.say(f"returned {describe(self.inserted)}")
        self.inserted.clear()
        self.basket = None

    def available_coins(self) -> Counter[int]:
        coins = self.vault + self.inserted
        return Counter({c: n for c, n in coins.items() if c in COINS})

    def complete_sale(self, code: str, change: Counter[int]) -> State:
        product = self.slots[code]
        if code in self.jammed:
            self.say(f"{product.name} is stuck!")
            self.refund()
            return State.TILTED
        paid = self.credit
        self.slots[code] = product._replace(stock=product.stock - 1)
        self.vault += self.inserted
        self.vault -= change            # Counter drops coins that reach zero
        self.inserted.clear()
        self.basket = None
        self.sales[product.name] += 1
        self.revenue += product.price
        self.shortfall += paid - product.price - value(change)
        self.say(f"dispensed {product.name}")
        if change:
            self.say(f"change {euro(value(change))}: {describe(change)}")
        return State.IDLE


def exactly(args: list[str], count: int, usage: str) -> list[str]:
    if len(args) != count:
        raise Rejected(f"usage: {usage}")
    return args


# Customer events


@on("insert", State.IDLE, State.CREDIT)
def insert(machine: Machine, args: list[str]) -> State:
    [text] = exactly(args, 1, "insert AMOUNT")
    piece = parse_money(text)
    if piece not in COINS + NOTES:
        raise Rejected(f"{euro(piece)} is not accepted, returned")
    if machine.credit + piece > CREDIT_LIMIT:
        raise Rejected(f"credit limit is {euro(CREDIT_LIMIT)}, {euro(piece)} returned")
    machine.inserted[piece] += 1
    machine.say(f"credit {euro(machine.credit)}")
    return State.CREDIT


@on("select", State.IDLE)
def show_price(machine: Machine, args: list[str]) -> None:
    [code] = exactly(args, 1, "select SLOT")
    product = machine.product(code)
    status = euro(product.price) if product.stock else "sold out"
    machine.say(f"{product.name}: {status}")


@on("select", State.CREDIT)
def select(machine: Machine, args: list[str]) -> State:
    [code] = exactly(args, 1, "select SLOT")
    product = machine.product(code)
    if not product.stock:
        raise Rejected(f"{product.name} is sold out")
    due = machine.credit - product.price
    if due < 0:
        raise Rejected(f"{product.name} costs {euro(product.price)}, add {euro(-due)}")
    change = make_change(due, machine.available_coins())
    if change is not None:
        return machine.complete_sale(code, change)
    machine.basket = code
    machine.say(f"cannot return {euro(due)} exactly; continue anyway? (yes/no)")
    return State.CONFIRM


@on("yes", State.CONFIRM)
def accept_short_change(machine: Machine, args: list[str]) -> State:
    """Pay out the largest amount not above what is due."""
    assert machine.basket is not None
    due = machine.credit - machine.slots[machine.basket].price
    coins = machine.available_coins()
    options = (make_change(amount, coins) for amount in range(due, -1, -5))
    change = next(c for c in options if c is not None)
    return machine.complete_sale(machine.basket, change)


@on("no", State.CONFIRM)
def decline(machine: Machine, args: list[str]) -> State:
    machine.basket = None
    machine.say(f"credit {euro(machine.credit)}")
    return State.CREDIT


@on("cancel", State.CREDIT, State.CONFIRM)
@on("timeout", State.CREDIT, State.CONFIRM)
def cancel(machine: Machine, args: list[str]) -> State:
    machine.refund()
    return State.IDLE


@on("timeout", State.IDLE)
def nothing_to_do(machine: Machine, args: list[str]) -> None:
    return None


# Service events


@on("service", State.IDLE, State.TILTED)
def open_door(machine: Machine, args: list[str]) -> State:
    [pin] = exactly(args, 1, "service PIN")
    if pin == SERVICE_PIN:
        machine.pin_errors = 0
        return State.SERVICE
    machine.pin_errors += 1
    if machine.pin_errors >= MAX_PIN_ERRORS:
        machine.say("alarm: too many wrong PINs")
        return State.LOCKED
    raise Rejected(f"wrong PIN ({MAX_PIN_ERRORS - machine.pin_errors} tries left)")


@on("key", State.LOCKED)
def unlock(machine: Machine, args: list[str]) -> State:
    machine.pin_errors = 0
    machine.say("unlocked with the mechanical key")
    return State.SERVICE


@on("done", State.SERVICE)
def close_door(machine: Machine, args: list[str]) -> State:
    if machine.jammed:
        stuck = ", ".join(sorted(machine.jammed))
        raise Rejected(f"clear the jam first: {stuck}")
    return State.IDLE


@on("load", State.SERVICE)
def load(machine: Machine, args: list[str]) -> None:
    """load SLOT COUNT, or load SLOT COUNT PRICE NAME... for a new product."""
    match args:
        case [code, count]:
            product = machine.product(code)
            added = parse_count(count)
            if product.stock + added > product.capacity:
                room = product.capacity - product.stock
                raise Rejected(f"only room for {room} more in {code}")
            product = product._replace(stock=product.stock + added)
        case [code, count, price, *words] if words:
            if not SLOT.fullmatch(code):
                raise Rejected(f"bad slot {code!r}")
            if code in machine.slots and machine.slots[code].stock:
                raise Rejected(f"slot {code} still holds {machine.slots[code].name}")
            cents = parse_money(price)
            if cents % COINS[-1]:
                raise Rejected(f"price must be a multiple of {euro(COINS[-1])}")
            product = Product(" ".join(words), cents, parse_count(count, 10), 10)
        case _:
            raise Rejected("usage: load SLOT COUNT [PRICE NAME]")
    machine.slots[code] = product
    machine.say(f"{code}: {product.stock} x {product.name} at {euro(product.price)}")


@on("float", State.SERVICE)
def add_float(machine: Machine, args: list[str]) -> None:
    """Put change into the vault: float COINxCOUNT..."""
    added: Counter[int] = Counter()
    for item in args:
        coin_text, _, count = item.partition("x")
        coin = parse_money(coin_text)
        if coin not in COINS:
            raise Rejected(f"no coin of {euro(coin)}")
        added[coin] += parse_count(count)
    machine.vault += added
    machine.say(f"vault holds {euro(value(machine.vault))}")


@on("collect", State.SERVICE)
def collect(machine: Machine, args: list[str]) -> None:
    """Take out the notes and leave the coins as change."""
    notes = Counter({c: n for c, n in machine.vault.items() if c in NOTES})
    machine.vault -= notes
    machine.say(f"collected {describe(notes)}")


@on("clear", State.SERVICE)
def clear_jam(machine: Machine, args: list[str]) -> None:
    [code] = exactly(args, 1, "clear SLOT")
    if code not in machine.jammed:
        raise Rejected(f"{code} is not jammed")
    machine.jammed.remove(code)
    machine.say(f"{code} runs freely")


@on("report", State.SERVICE)
def report(machine: Machine, args: list[str]) -> None:
    for code, product in sorted(machine.slots.items()):
        bar = "#" * product.stock + "." * (product.capacity - product.stock)
        machine.say(f"{code} {bar} {product.name:<12} {euro(product.price):>6}")
    for name, count in machine.sales.most_common():
        machine.say(f"sold {count} x {name}")
    machine.say(f"revenue {euro(machine.revenue)}, kept change {euro(machine.shortfall)}")
    machine.say(f"vault {euro(value(machine.vault))}: {describe(machine.vault)}")


# Outside world


@on("jam", *State)
def jam(machine: Machine, args: list[str]) -> None:
    """The mechanism of a slot gets stuck; noticed at the next sale."""
    [code] = exactly(args, 1, "jam SLOT")
    machine.product(code)
    machine.jammed.add(code)


@on("power", *State)
def power_cycle(machine: Machine, args: list[str]) -> State:
    """After a power failure the coins on the tray are returned."""
    machine.say("power restored")
    machine.refund()
    return State.IDLE if machine.state in (State.CREDIT, State.CONFIRM) else machine.state


def main() -> None:
    machine = Machine()
    for line in sys.stdin:
        text, _, _ = line.partition(";")
        if words := text.split():
            print(" ".join(words))
            machine.handle(words[0].lower(), words[1:])
    print(f"final state {machine.state}, credit {euro(machine.credit)}")


if __name__ == "__main__":
    main()
