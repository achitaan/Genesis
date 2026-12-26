"""Reconcile a bank statement against open invoices.

Two pipe-separated blocks, separated by their headings:

    INVOICES
    number | customer | issued | amount
    PAYMENTS
    date | payer | amount | memo

A payment is matched by the invoice number in its memo, then by exact
amount and similar name, then as one transfer covering several invoices.
"""

from __future__ import annotations

import re
import sys
import unicodedata
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from difflib import SequenceMatcher
from itertools import combinations
from typing import NamedTuple, TextIO

INVOICE_REF = re.compile(r"\bINV[\s\-#]*0*(\d+)\b", re.IGNORECASE)
LEGAL_SUFFIXES = frozenset({"ltd", "limited", "inc", "llc", "gmbh", "co", "plc", "sa", "sarl"})
NAME_THRESHOLD = 0.75
MAX_BUNDLE = 4
FEE_TOLERANCE = 500  # cents a bank may shave off an international transfer


class ParseError(ValueError):
    def __init__(self, line: int, reason: str) -> None:
        super().__init__(f"line {line}: {reason}")


@dataclass
class Invoice:
    number: int
    customer: str
    issued: date
    total: int
    paid: int = 0
    payments: list[int] = field(default_factory=list)

    @property
    def outstanding(self) -> int:
        return self.total - self.paid

    @property
    def label(self) -> str:
        return f"INV-{self.number:04d}"


@dataclass
class Payment:
    index: int
    received: date
    payer: str
    amount: int
    memo: str
    unapplied: int = 0

    def __post_init__(self) -> None:
        self.unapplied = self.amount


class Match(NamedTuple):
    payment: Payment
    invoice: Invoice
    applied: int
    method: str


def parse_cents(text: str) -> int:
    """Accept 1234.50, 1,234.50 and the continental 1.234,50."""
    text = text.strip().replace(" ", "").lstrip("€$£")
    if re.fullmatch(r"-?(\d{1,3}(\.\d{3})+|\d+),\d{2}", text):
        text = text.replace(".", "").replace(",", ".")
    else:
        text = text.replace(",", "")
    match = re.fullmatch(r"(-?)(\d+)(?:\.(\d{1,2}))?", text)
    if not match:
        raise ValueError(f"unreadable amount {text!r}")
    sign, whole, frac = match.groups()
    value = int(whole) * 100 + int((frac or "").ljust(2, "0"))
    return -value if sign else value


def show(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    whole, frac = divmod(abs(cents), 100)
    return f"{sign}{whole:,}.{frac:02d}"


def normalise(name: str) -> str:
    """Fold accents and case, drop punctuation and company suffixes."""
    decomposed = unicodedata.normalize("NFKD", name.casefold())
    plain = "".join(c for c in decomposed if not unicodedata.combining(c))
    words = re.findall(r"[a-z0-9]+", plain)
    return " ".join(w for w in words if w not in LEGAL_SUFFIXES)


def similarity(a: str, b: str) -> float:
    a, b = normalise(a), normalise(b)
    if not a or not b:
        return 0.0
    straight = SequenceMatcher(None, a, b).ratio()
    shuffled = SequenceMatcher(None, " ".join(sorted(a.split())),
                               " ".join(sorted(b.split()))).ratio()
    return max(straight, shuffled)


class Books:
    def __init__(self) -> None:
        self.invoices: dict[int, Invoice] = {}
        self.payments: list[Payment] = []
        self.matches: list[Match] = []
        self.errors: list[str] = []

    def add_invoice(self, line: int, cells: Sequence[str]) -> None:
        if len(cells) != 4:
            raise ParseError(line, f"invoice needs 4 fields, has {len(cells)}")
        ref, customer, issued, amount = cells
        found = INVOICE_REF.fullmatch(ref)
        if not found:
            raise ParseError(line, f"bad invoice number {ref!r}")
        number = int(found[1])
        if number in self.invoices:
            raise ParseError(line, f"invoice {ref} appears twice")
        total = parse_cents(amount)
        if total <= 0:
            raise ParseError(line, "invoice amount must be positive")
        if not normalise(customer):
            raise ParseError(line, "customer name is empty")
        self.invoices[number] = Invoice(number, customer, date.fromisoformat(issued), total)

    def add_payment(self, line: int, cells: Sequence[str]) -> None:
        if len(cells) not in (3, 4):
            raise ParseError(line, f"payment needs 3 or 4 fields, has {len(cells)}")
        received, payer, amount, *memo = cells
        cents = parse_cents(amount)
        if cents <= 0:
            raise ParseError(line, "only incoming payments can be matched")
        self.payments.append(Payment(len(self.payments) + 1, date.fromisoformat(received),
                                     payer, cents, memo[0] if memo else ""))

    def read(self, stream: TextIO) -> None:
        section: Callable[[int, Sequence[str]], None] | None = None
        for number, raw in enumerate(stream, 1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            if line.upper() in ("INVOICES", "PAYMENTS"):
                section = self.add_invoice if line.upper() == "INVOICES" else self.add_payment
                continue
            try:
                if section is None:
                    raise ParseError(number, "row before any heading")
                section(number, [cell.strip() for cell in line.split("|")])
            except ParseError as err:
                self.errors.append(str(err))
            except ValueError as err:
                self.errors.append(f"line {number}: {err}")

    def apply(self, payment: Payment, invoice: Invoice, method: str) -> None:
        applied = min(payment.unapplied, invoice.outstanding)
        payment.unapplied -= applied
        invoice.paid += applied
        invoice.payments.append(payment.index)
        self.matches.append(Match(payment, invoice, applied, method))

    def open_for(self, payment: Payment) -> list[Invoice]:
        """Invoices that existed on the payment date and are still unpaid."""
        return sorted(
            (i for i in self.invoices.values()
             if i.outstanding and i.issued <= payment.received + timedelta(days=1)),
            key=lambda i: (i.issued, i.number),
        )

    # ----- matching passes, most certain first -----

    def by_reference(self, payment: Payment) -> None:
        for ref in INVOICE_REF.findall(payment.memo):
            invoice = self.invoices.get(int(ref))
            if invoice and invoice.outstanding and payment.unapplied:
                self.apply(payment, invoice, "reference")

    def by_amount(self, payment: Payment) -> None:
        candidates = [
            (similarity(payment.payer, inv.customer), inv)
            for inv in self.open_for(payment)
            if inv.outstanding == payment.unapplied
        ]
        good = [pair for pair in candidates if pair[0] >= NAME_THRESHOLD]
        if good:
            best = max(good, key=lambda pair: pair[0])
            self.apply(payment, best[1], f"amount+name {best[0]:.0%}")

    def by_bundle(self, payment: Payment) -> None:
        mine = [i for i in self.open_for(payment)
                if similarity(payment.payer, i.customer) >= NAME_THRESHOLD]
        for size in range(2, min(MAX_BUNDLE, len(mine)) + 1):
            for group in combinations(mine, size):
                if sum(i.outstanding for i in group) == payment.unapplied:
                    for invoice in group:
                        self.apply(payment, invoice, f"bundle of {size}")
                    return

    def by_tolerance(self, payment: Payment) -> None:
        for invoice in self.open_for(payment):
            short = invoice.outstanding - payment.unapplied
            if 0 < short <= FEE_TOLERANCE and similarity(payment.payer, invoice.customer) >= 0.9:
                self.apply(payment, invoice, f"short by {show(short)}")
                return

    def oldest_first(self, payment: Payment) -> None:
        """What is left from a known customer pays down their oldest debts."""
        for invoice in self.open_for(payment):
            if not payment.unapplied:
                break
            if similarity(payment.payer, invoice.customer) >= 0.9:
                self.apply(payment, invoice, "on account")

    def reconcile(self) -> None:
        ordered = sorted(self.payments, key=lambda p: (p.received, p.index))
        passes = (self.by_reference, self.by_amount, self.by_bundle,
                  self.by_tolerance, self.oldest_first)
        for run in passes:
            for payment in ordered:
                if payment.unapplied:
                    run(payment)

    def aging(self, as_of: date) -> dict[str, int]:
        buckets = dict.fromkeys(("0-30", "31-60", "61-90", "90+"), 0)
        for invoice in self.invoices.values():
            days = (as_of - invoice.issued).days
            key = "0-30" if days <= 30 else "31-60" if days <= 60 else "61-90" if days <= 90 else "90+"
            buckets[key] += invoice.outstanding
        return buckets


def table(rows: Iterable[Sequence[str]], align: str) -> Iterable[str]:
    rows = list(rows)
    widths = [max(map(len, column)) for column in zip(*rows)]
    for row in rows:
        yield "  ".join(f"{cell:{a}{w}}" for cell, a, w in zip(row, align, widths)).rstrip()


def report(books: Books) -> Iterable[str]:
    yield from (f"error: {e}" for e in books.errors)
    if books.matches:
        yield "Matches"
        yield from table(
            ((f"#{m.payment.index}", m.payment.received.isoformat(), m.invoice.label,
              show(m.applied), m.method) for m in books.matches),
            "<<<><",
        )
    unpaid = sorted((i for i in books.invoices.values() if i.outstanding),
                    key=lambda i: i.number)
    if unpaid:
        yield "\nStill open"
        yield from table(
            ((i.label, i.customer, show(i.outstanding),
              "partly paid" if i.paid else "unpaid") for i in unpaid),
            "<<><",
        )
    stray = [p for p in books.payments if p.unapplied]
    if stray:
        yield "\nUnapplied money"
        for p in stray:
            yield f"#{p.index} {p.payer}: {show(p.unapplied)} of {show(p.amount)}  [{p.memo or 'no memo'}]"
    dates = [p.received for p in books.payments] + [i.issued for i in books.invoices.values()]
    if dates:
        as_of = max(dates)
        yield f"\nAging at {as_of}"
        for bucket, cents in books.aging(as_of).items():
            yield f"  {bucket:>5} days  {show(cents):>12}"
        total = sum(p.amount for p in books.payments)
        applied = sum(m.applied for m in books.matches)
        yield f"Received {show(total)}, applied {show(applied)}"


def main() -> None:
    books = Books()
    books.read(sys.stdin)
    books.reconcile()
    for line in report(books):
        print(line)


if __name__ == "__main__":
    main()
