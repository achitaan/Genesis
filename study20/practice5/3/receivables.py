"""Accounts receivable: invoices, payments, credit notes and an aging report.

Input is comma separated; the first field is the record type.

  customer,ID,NAME,TERMS_DAYS,CREDIT_LIMIT
  invoice,NUMBER,CUSTOMER,DATE,AMOUNT
  payment,DATE,CUSTOMER,AMOUNT[,INVOICE]     no invoice: oldest paid first
  credit,DATE,INVOICE,AMOUNT,REASON
  dispute,INVOICE
  resolve,INVOICE
  asof,DATE                                  aging report
  statement,CUSTOMER
"""

import csv
import sys
from dataclasses import dataclass, field
from datetime import date, timedelta
from functools import singledispatchmethod
from itertools import accumulate
from operator import attrgetter

BUCKETS = ("current", "1-30", "31-60", "61-90", "90+")


class RecordError(Exception):
    pass


@dataclass(frozen=True)
class Customer:
    ident: str
    name: str
    terms: int
    limit: int


@dataclass(frozen=True)
class Invoice:
    number: str
    customer: str
    issued: date
    amount: int


@dataclass(frozen=True)
class Payment:
    when: date
    customer: str
    amount: int
    invoice: str | None = None


@dataclass(frozen=True)
class Credit:
    when: date
    invoice: str
    amount: int
    reason: str


@dataclass
class OpenItem:
    invoice: Invoice
    due: date
    balance: int
    disputed: bool = False
    movements: list[tuple[date, str, int]] = field(default_factory=list)

    def apply(self, when, label, amount):
        self.balance -= amount
        self.movements.append((when, label, amount))


def cents(text):
    body = text.strip()
    whole, _, fraction = body.partition(".")
    if not (whole.isdecimal() and len(fraction) <= 2 and (not fraction or fraction.isdecimal())):
        raise RecordError(f"bad amount '{text}'")
    return int(whole) * 100 + int(f"{fraction:0<2}")


def positive_cents(text):
    if (value := cents(text)) == 0:
        raise RecordError("amount must not be zero")
    return value


def day(text):
    try:
        return date.fromisoformat(text.strip())
    except ValueError:
        raise RecordError(f"bad date '{text}'") from None


def fmt(value):
    return f"{value / 100:,.2f}"


class Books:
    def __init__(self):
        self.customers = {}
        self.items = {}
        self.unapplied = {}

    def customer(self, ident):
        if ident not in self.customers:
            raise RecordError(f"unknown customer {ident}")
        return self.customers[ident]

    def item(self, number):
        if number not in self.items:
            raise RecordError(f"unknown invoice {number}")
        return self.items[number]

    def owed(self, ident):
        return sum(i.balance for i in self.items.values() if i.invoice.customer == ident)

    def open_items(self, ident):
        mine = (i for i in self.items.values() if i.invoice.customer == ident and i.balance)
        return sorted(mine, key=attrgetter("due", "invoice.number"))

    @singledispatchmethod
    def post(self, record):
        raise TypeError(f"cannot post {record!r}")

    @post.register
    def _(self, record: Customer):
        if record.ident in self.customers:
            raise RecordError(f"customer {record.ident} already exists")
        self.customers[record.ident] = record
        self.unapplied[record.ident] = 0

    @post.register
    def _(self, record: Invoice):
        customer = self.customer(record.customer)
        if record.number in self.items:
            raise RecordError(f"invoice {record.number} already exists")
        due = record.issued + timedelta(days=customer.terms)
        item = OpenItem(record, due, record.amount)
        item.movements.append((record.issued, "invoice", -record.amount))
        self.items[record.number] = item
        if held := min(self.unapplied[customer.ident], item.balance):
            self.unapplied[customer.ident] -= held
            item.apply(record.issued, "from credit on account", held)
        exposure = self.owed(customer.ident)
        if exposure > customer.limit:
            excess = fmt(exposure - customer.limit)
            print(f"warning: {customer.name} is over the credit limit by {excess}")

    @post.register
    def _(self, record: Payment):
        self.customer(record.customer)
        remaining = record.amount
        if record.invoice:
            target = self.item(record.invoice)
            if target.invoice.customer != record.customer:
                raise RecordError(f"{record.invoice} belongs to {target.invoice.customer}")
            if not target.balance:
                raise RecordError(f"{record.invoice} is already settled")
            targets = [target]
        else:
            targets = [i for i in self.open_items(record.customer) if not i.disputed]
        for item in targets:
            share = min(item.balance, remaining)
            if share:
                item.apply(record.when, "payment", share)
                remaining -= share
        if remaining:
            self.unapplied[record.customer] += remaining
            print(f"note: {fmt(remaining)} from {record.customer} held on account")

    @post.register
    def _(self, record: Credit):
        item = self.item(record.invoice)
        if record.amount > item.balance:
            raise RecordError(f"credit exceeds the open balance of {fmt(item.balance)}")
        item.apply(record.when, f"credit ({record.reason})", record.amount)

    def set_disputed(self, number, state):
        item = self.item(number)
        if item.disputed == state:
            raise RecordError(f"{number} is {'already' if state else 'not'} in dispute")
        item.disputed = state


def bucket(days_late):
    if days_late <= 0:
        return 0
    return min((days_late - 1) // 30 + 1, len(BUCKETS) - 1)


def aging(books, today):
    print(f"Aging as of {today}")
    print(f"{'customer':<18}" + "".join(f"{name:>11}" for name in BUCKETS) + f"{'total':>12}")
    grand = [0] * len(BUCKETS)
    overdue_list = []
    for ident in sorted(books.customers):
        row = [0] * len(BUCKETS)
        for item in books.open_items(ident):
            if item.invoice.issued > today:
                continue
            late = (today - item.due).days
            row[bucket(late)] += item.balance
            if late > 30 and not item.disputed:
                overdue_list.append((late, item))
        if not any(row):
            continue
        grand = [a + b for a, b in zip(grand, row)]
        print(f"{books.customers[ident].name[:17]:<18}" + "".join(f"{fmt(v):>11}" for v in row)
              + f"{fmt(sum(row)):>12}")
    total = sum(grand)
    print(f"{'TOTAL':<18}" + "".join(f"{fmt(v):>11}" for v in grand) + f"{fmt(total):>12}")
    if total:
        shares = [f"{name} {running * 100 // total}%" for name, running in zip(BUCKETS, accumulate(grand))]
        print("cumulative: " + ", ".join(shares))
    for late, item in sorted(overdue_list, key=lambda p: (-p[0], p[1].invoice.number)):
        print(f"chase {item.invoice.number} ({item.invoice.customer}): {fmt(item.balance)}, {late} days late")


def statement(books, ident):
    customer = books.customer(ident)
    print(f"Statement: {customer.name} (terms {customer.terms} days)")
    mine = [i for i in books.items.values() if i.invoice.customer == ident]
    lines = sorted(
        ((when, item.invoice.number, label, amount) for item in mine for when, label, amount in item.movements),
        key=lambda row: (row[0], row[1]),
    )
    balance = 0
    for when, number, label, amount in lines:
        balance -= amount
        flag = " [disputed]" if books.items[number].disputed else ""
        print(f"  {when} {number:<8}{label:<28}{fmt(-amount):>11}{fmt(balance):>11}{flag}")
    if books.unapplied[ident]:
        print(f"  on account: {fmt(books.unapplied[ident])}")
    print(f"  amount owing: {fmt(books.owed(ident))}")


def handle(books, row):
    kind, *values = [cell.strip() for cell in row]
    match kind, values:
        case "customer", [ident, name, terms, limit] if ident and name:
            if not terms.isdecimal() or int(terms) > 180:
                raise RecordError(f"bad payment terms '{terms}'")
            books.post(Customer(ident, name, int(terms), cents(limit)))
        case "invoice", [number, customer, issued, amount] if number:
            books.post(Invoice(number, customer, day(issued), positive_cents(amount)))
        case "payment", [when, customer, amount, *invoice] if len(invoice) <= 1:
            target = invoice[0] if invoice else None
            books.post(Payment(day(when), customer, positive_cents(amount), target or None))
        case "credit", [when, number, amount, reason]:
            books.post(Credit(day(when), number, positive_cents(amount), reason))
        case "dispute" | "resolve", [number]:
            books.set_disputed(number, kind == "dispute")
        case "asof", [when]:
            aging(books, day(when))
        case "statement", [ident]:
            statement(books, ident)
        case _:
            raise RecordError(f"unrecognised record '{kind}' with {len(values)} field(s)")


def main():
    books = Books()
    reader = csv.reader(sys.stdin)
    while True:
        try:
            row = next(reader)
        except StopIteration:
            break
        except csv.Error as error:
            print(f"line {reader.line_num}: unreadable: {error}")
            continue
        if not row or row[0].lstrip().startswith("#") or not any(c.strip() for c in row):
            continue
        try:
            handle(books, row)
        except RecordError as error:
            print(f"line {reader.line_num}: {error}")


if __name__ == "__main__":
    main()
