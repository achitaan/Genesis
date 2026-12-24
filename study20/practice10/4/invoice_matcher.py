"""Three-way matching of purchase orders, goods receipts and supplier invoices.

Input is a sequence of sections. A section starts with a header in square
brackets and holds one record per line, fields separated by "|":

    [orders]     PO-NUMBER | SUPPLIER | SKU | QUANTITY | UNIT-PRICE
    [receipts]   PO-NUMBER | SKU | QUANTITY | DATE
    [invoices]   INVOICE | SUPPLIER | PO-NUMBER | SKU | QUANTITY | UNIT-PRICE | DATE
    [tolerance]  price PERCENT   or   quantity UNITS

Orders must appear before the receipts that refer to them. Dates are YYYY-MM-DD.
 Blank lines and lines starting with "#" are ignored.
Invoices are matched after all input is read, in date then invoice order.
"""

from __future__ import annotations

import re
import sys
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from enum import Enum

CENT = Decimal("0.01")


class InputError(ValueError):
    """A problem with a single input line."""


class Verdict(Enum):
    APPROVED = "approved"
    HELD = "held"
    REJECTED = "rejected"


@dataclass
class OrderLine:
    po: str
    supplier: str
    sku: str
    ordered: int
    price: Decimal
    received: int = 0
    billed: int = 0

    @property
    def open_to_bill(self) -> int:
        """Units received and not yet paid for."""
        return self.received - self.billed


@dataclass(frozen=True)
class InvoiceLine:
    line_no: int
    invoice: str
    supplier: str
    po: str
    sku: str
    quantity: int
    price: Decimal
    issued: date

    @property
    def amount(self) -> Decimal:
        return money(self.price * self.quantity)


@dataclass(frozen=True)
class Tolerance:
    price_percent: Decimal = Decimal("0")
    quantity_units: int = 0


@dataclass
class Result:
    invoice: str
    supplier: str
    verdict: Verdict = Verdict.APPROVED
    total: Decimal = Decimal("0.00")
    notes: list[str] = field(default_factory=list)

    def flag(self, verdict: Verdict, note: str) -> None:
        """Record a problem. A rejection outranks a hold."""
        self.notes.append(note)
        if self.verdict is not Verdict.REJECTED:
            self.verdict = verdict


def money(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


def parse_quantity(text: str) -> int:
    if not text.isascii() or not text.isdigit() or int(text) == 0:
        raise InputError(f"quantity must be a positive whole number, not {text!r}")
    return int(text)


def parse_price(text: str, what: str = "price") -> Decimal:
    """Parse a non-negative number with at most two decimals."""
    if not re.fullmatch(r"[0-9]{1,12}(\.[0-9]+)?", text):
        raise InputError(f"bad {what} {text!r}")
    value = Decimal(text)
    if value != money(value):
        raise InputError(f"{what} {text!r} has more than two decimals")
    return money(value)


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InputError(f"bad date {text!r}") from None


def split_fields(text: str, count: int) -> list[str]:
    fields = [part.strip() for part in text.split("|")]
    if len(fields) != count:
        raise InputError(f"expected {count} fields, found {len(fields)}")
    if not all(fields):
        raise InputError("empty field")
    return fields


class Ledger:
    """Everything read so far, keyed for matching."""

    def __init__(self) -> None:
        self.orders: dict[tuple[str, str], OrderLine] = {}
        self.suppliers: dict[str, str] = {}
        self.invoices: list[InvoiceLine] = []
        self.tolerance = Tolerance()
        self.receipt_count = 0

    def add_order(self, line_no: int, text: str) -> None:
        po, supplier, sku, quantity, price = split_fields(text, 5)
        if (po, sku) in self.orders:
            raise InputError(f"{po} already orders {sku}")
        owner = self.suppliers.get(po, supplier)
        if owner != supplier:
            raise InputError(f"{po} belongs to {owner}")
        line = OrderLine(po, supplier, sku, parse_quantity(quantity), parse_price(price))
        self.orders[po, sku] = line
        self.suppliers[po] = supplier

    def add_receipt(self, line_no: int, text: str) -> None:
        po, sku, quantity, when = split_fields(text, 4)
        count = parse_quantity(quantity)
        parse_date(when)
        line = self.find_order(po, sku)
        line.received += count
        self.receipt_count += 1

    def add_invoice(self, line_no: int, text: str) -> None:
        invoice, supplier, po, sku, quantity, price, when = split_fields(text, 7)
        entry = InvoiceLine(
            line_no, invoice, supplier, po, sku,
            parse_quantity(quantity), parse_price(price), parse_date(when),
        )
        for other in self.invoices:
            if other.invoice == invoice and other.supplier == supplier:
                if other.issued != entry.issued:
                    raise InputError(f"{invoice} has two different dates")
                if (other.po, other.sku) == (po, sku):
                    raise InputError(f"{invoice} repeats {po} {sku}")
        self.invoices.append(entry)

    def set_tolerance(self, line_no: int, text: str) -> None:
        match text.split():
            case ["price", value]:
                percent = parse_price(value, "percentage")
                self.tolerance = Tolerance(percent, self.tolerance.quantity_units)
            case ["quantity", value]:
                units = 0 if value == "0" else parse_quantity(value)
                self.tolerance = Tolerance(self.tolerance.price_percent, units)
            case _:
                raise InputError("expected 'price PERCENT' or 'quantity UNITS'")

    def find_order(self, po: str, sku: str) -> OrderLine:
        if po not in self.suppliers:
            raise InputError(f"unknown purchase order {po}")
        try:
            return self.orders[po, sku]
        except KeyError:
            raise InputError(f"{po} has no line for {sku}") from None


def read_ledger(lines: Iterable[str]) -> tuple[Ledger, list[str]]:
    """Parse the input, collecting errors instead of stopping at the first."""
    ledger = Ledger()
    handlers: dict[str, Callable[[int, str], None]] = {
        "orders": ledger.add_order,
        "receipts": ledger.add_receipt,
        "invoices": ledger.add_invoice,
        "tolerance": ledger.set_tolerance,
    }
    handler: Callable[[int, str], None] | None = None
    skipping = False
    errors: list[str] = []
    for line_no, raw in enumerate(lines, start=1):
        text = raw.strip()
        if not text or text.startswith("#"):
            continue
        try:
            if text.startswith("[") and text.endswith("]"):
                name = text[1:-1].strip().lower()
                handler = handlers.get(name)
                skipping = handler is None
                if skipping:
                    raise InputError(f"unknown section {name!r}")
            elif handler is not None:
                handler(line_no, text)
            elif not skipping:
                raise InputError("record before any section")
        except InputError as error:
            errors.append(f"line {line_no}: {error}")
    return ledger, errors


def check_line(ledger: Ledger, entry: InvoiceLine, result: Result) -> OrderLine | None:
    """Compare one invoice line with its order; return the line if payable."""
    label = f"{entry.po} {entry.sku}"
    order = ledger.orders.get((entry.po, entry.sku))
    if order is None:
        result.flag(Verdict.REJECTED, f"{label}: nothing ordered")
        return None
    if order.supplier != entry.supplier:
        result.flag(Verdict.REJECTED, f"{label}: ordered from {order.supplier}")
        return None
    limit = money(order.price * (1 + ledger.tolerance.price_percent / 100))
    if entry.price > limit:
        result.flag(
            Verdict.HELD,
            f"{label}: price {entry.price} above agreed {order.price}",
        )
    excess = entry.quantity - order.open_to_bill
    if excess > ledger.tolerance.quantity_units:
        available = max(order.open_to_bill, 0)
        result.flag(
            Verdict.HELD,
            f"{label}: billed {entry.quantity}, only {available} received and unbilled",
        )
    return order


def match_invoices(ledger: Ledger) -> list[Result]:
    grouped: defaultdict[tuple[date, str, str], list[InvoiceLine]] = defaultdict(list)
    for entry in ledger.invoices:
        grouped[entry.issued, entry.invoice, entry.supplier].append(entry)

    results = []
    for (_, number, supplier), entries in sorted(grouped.items()):
        result = Result(number, supplier)
        payable: list[tuple[OrderLine, int]] = []
        for entry in entries:
            result.total += entry.amount
            order = check_line(ledger, entry, result)
            if order is not None:
                payable.append((order, entry.quantity))
        # Only an approved invoice uses up received goods.
        if result.verdict is Verdict.APPROVED:
            for order, quantity in payable:
                order.billed += quantity
        results.append(result)
    return results


def format_report(ledger: Ledger, results: list[Result]) -> list[str]:
    out = [
        f"Order lines: {len(ledger.orders)}   Receipts: {ledger.receipt_count}   "
        f"Invoices: {len(results)}",
        "",
        "INVOICES",
    ]
    for result in results:
        out.append(
            f"  {result.invoice:<10} {result.supplier:<18} "
            f"{result.total:>10}  {result.verdict.value}"
        )
        out.extend(f"      {note}" for note in result.notes)
    if not results:
        out.append("  none")

    out += ["", "TOTALS"]
    for verdict in Verdict:
        chosen = [r.total for r in results if r.verdict is verdict]
        total = sum(chosen, Decimal("0.00"))
        out.append(f"  {verdict.value:<10} {len(chosen):>3}  {total:>10}")

    out += ["", "OUTSTANDING ORDERS"]
    outstanding = 0
    for key in sorted(ledger.orders):
        order = ledger.orders[key]
        awaiting = order.ordered - order.received
        unbilled = order.open_to_bill
        states = []
        if awaiting > 0:
            states.append(f"{awaiting} to arrive")
        elif awaiting < 0:
            states.append(f"{-awaiting} over-delivered")
        if unbilled > 0:
            states.append(f"{unbilled} awaiting invoice")
        if states:
            outstanding += 1
            out.append(f"  {order.po} {order.sku:<10} {', '.join(states)}")
    if not outstanding:
        out.append("  none")
    return out


def main() -> None:
    ledger, errors = read_ledger(sys.stdin)
    results = match_invoices(ledger)
    for message in errors:
        print(message)
    if errors:
        print()
    print("\n".join(format_report(ledger, results)))


if __name__ == "__main__":
    main()
