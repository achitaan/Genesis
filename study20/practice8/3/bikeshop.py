#!/usr/bin/env python3
"""Job tracker for a bicycle repair shop, driven by commands on stdin.

Commands (one per line, ``#`` starts a comment, quote values with spaces):

    customer ID NAME
    stock PART QUANTITY UNIT_PRICE
    open CUSTOMER DESCRIPTION
    use JOB PART QUANTITY
    labour JOB MINUTES
    close JOB
    pay JOB AMOUNT
    cancel JOB
    report jobs|stock|customers|revenue

A failing command prints a message and leaves the records untouched.
"""

from __future__ import annotations

import shlex
import sys
from collections import Counter
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from enum import Enum

LABOUR_PER_HOUR = Decimal("48.00")
CENT = Decimal("0.01")
LOW_STOCK = 3


class CommandError(Exception):
    """The command cannot be carried out; the message is shown to the user."""


class Status(Enum):
    OPEN = "open"
    CLOSED = "closed"
    PAID = "paid"
    CANCELLED = "cancelled"


@dataclass
class Part:
    name: str
    quantity: int
    price: Decimal


@dataclass
class Customer:
    ident: str
    name: str


@dataclass
class Job:
    number: int
    customer: Customer
    description: str
    status: Status = Status.OPEN
    parts: Counter[str] = field(default_factory=Counter)
    part_cost: Decimal = Decimal("0")
    minutes: int = 0
    paid: Decimal = Decimal("0")

    @property
    def labour_cost(self) -> Decimal:
        return (LABOUR_PER_HOUR * self.minutes / 60).quantize(CENT)

    @property
    def total(self) -> Decimal:
        return (self.part_cost + self.labour_cost).quantize(CENT)

    @property
    def due(self) -> Decimal:
        return self.total - self.paid


def parse_count(text: str, what: str) -> int:
    if not text.isdecimal() or int(text) == 0:
        raise CommandError(f"{what} must be a positive whole number, not {text!r}")
    return int(text)


def parse_money(text: str) -> Decimal:
    try:
        amount = Decimal(text)
    except InvalidOperation:
        raise CommandError(f"{text!r} is not an amount of money") from None
    if not amount.is_finite() or amount <= 0:
        raise CommandError(f"amount must be positive, not {text}")
    if amount != amount.quantize(CENT):
        raise CommandError(f"amount {text} has fractions of a cent")
    return amount.quantize(CENT)


class Shop:
    def __init__(self) -> None:
        self.customers: dict[str, Customer] = {}
        self.parts: dict[str, Part] = {}
        self.jobs: list[Job] = []

    # -- lookups -----------------------------------------------------------

    def customer(self, ident: str) -> Customer:
        try:
            return self.customers[ident]
        except KeyError:
            raise CommandError(f"no customer with id {ident!r}") from None

    def part(self, name: str) -> Part:
        try:
            return self.parts[name]
        except KeyError:
            raise CommandError(f"part {name!r} is not stocked") from None

    def job(self, text: str, *allowed: Status) -> Job:
        number = parse_count(text.lstrip("J"), "job number")
        if number > len(self.jobs):
            raise CommandError(f"there is no job J{number}")
        job = self.jobs[number - 1]
        if job.status not in allowed:
            wanted = " or ".join(s.value for s in allowed)
            raise CommandError(f"job J{number} is {job.status.value}, not {wanted}")
        return job

    # -- commands ----------------------------------------------------------

    def cmd_customer(self, ident: str, name: str) -> str:
        if ident in self.customers:
            owner = self.customers[ident].name
            raise CommandError(f"id {ident!r} already belongs to {owner}")
        self.customers[ident] = Customer(ident, name)
        return f"added customer {name} ({ident})"

    def cmd_stock(self, name: str, quantity: str, price: str) -> str:
        count = parse_count(quantity, "quantity")
        unit = parse_money(price)
        part = self.parts.setdefault(name, Part(name, 0, unit))
        note = "" if part.price == unit else f", price changed from {part.price}"
        part.quantity += count
        part.price = unit
        return f"{name}: {part.quantity} in stock at {unit}{note}"

    def cmd_open(self, ident: str, description: str) -> str:
        customer = self.customer(ident)
        job = Job(len(self.jobs) + 1, customer, description)
        self.jobs.append(job)
        return f"opened J{job.number} for {customer.name}: {description}"

    def cmd_use(self, job_id: str, name: str, quantity: str) -> str:
        job = self.job(job_id, Status.OPEN)
        part = self.part(name)
        count = parse_count(quantity, "quantity")
        if count > part.quantity:
            raise CommandError(
                f"only {part.quantity} of {name!r} left, cannot use {count}")
        part.quantity -= count
        job.parts[name] += count
        job.part_cost += part.price * count
        warning = f" (low stock: {part.quantity} left)" if part.quantity < LOW_STOCK else ""
        return f"J{job.number}: used {count} x {name}{warning}"

    def cmd_labour(self, job_id: str, minutes: str) -> str:
        job = self.job(job_id, Status.OPEN)
        job.minutes += parse_count(minutes, "minutes")
        return f"J{job.number}: {job.minutes} minutes so far"

    def cmd_close(self, job_id: str) -> str:
        job = self.job(job_id, Status.OPEN)
        if not job.total:
            raise CommandError(f"job J{job.number} has nothing to bill; cancel it instead")
        job.status = Status.CLOSED
        return f"J{job.number} closed, {job.total} due"

    def cmd_pay(self, job_id: str, amount: str) -> str:
        job = self.job(job_id, Status.CLOSED)
        money = parse_money(amount)
        if money > job.due:
            raise CommandError(f"{money} is more than the {job.due} still due")
        job.paid += money
        if job.due:
            return f"J{job.number}: received {money}, {job.due} still due"
        job.status = Status.PAID
        return f"J{job.number} paid in full"

    def cmd_cancel(self, job_id: str) -> str:
        job = self.job(job_id, Status.OPEN)
        for name, count in job.parts.items():
            self.parts[name].quantity += count
        returned = sum(job.parts.values())
        job.parts.clear()
        job.part_cost, job.minutes = Decimal("0"), 0
        job.status = Status.CANCELLED
        return f"J{job.number} cancelled, {returned} parts returned to stock"

    def cmd_report(self, kind: str) -> str:
        reports = {
            "jobs": self.report_jobs,
            "stock": self.report_stock,
            "customers": self.report_customers,
            "revenue": self.report_revenue,
        }
        if kind not in reports:
            raise CommandError(
                f"unknown report {kind!r}; choose from {', '.join(reports)}")
        lines = list(reports[kind]()) or ["(nothing to show)"]
        return "\n".join([f"-- {kind} --", *lines])

    # -- reports -----------------------------------------------------------

    def report_jobs(self):
        for job in self.jobs:
            yield (f"J{job.number:<3} {job.status.value:<9} {job.total:>8}  "
                   f"{job.customer.name}: {job.description}")
            for name, count in sorted(job.parts.items()):
                yield f"      {count} x {name}"

    def report_stock(self):
        for part in sorted(self.parts.values(), key=lambda p: p.name):
            flag = "  LOW" if part.quantity < LOW_STOCK else ""
            yield f"{part.name:<14}{part.quantity:>4} @ {part.price:>7}{flag}"
        if self.parts:
            value = sum(p.price * p.quantity for p in self.parts.values())
            yield f"stock value: {value}"

    def report_customers(self):
        for ident, customer in sorted(self.customers.items()):
            theirs = [j for j in self.jobs if j.customer is customer]
            owing = sum((j.due for j in theirs if j.status is Status.CLOSED),
                        Decimal("0.00"))
            yield f"{ident:<6}{customer.name:<20}jobs={len(theirs)} owes={owing}"

    def report_revenue(self):
        billed = [j for j in self.jobs if j.status in (Status.CLOSED, Status.PAID)]
        if not billed:
            return
        labour = sum(j.labour_cost for j in billed)
        parts = sum(j.part_cost for j in billed)
        received = sum(j.paid for j in billed)
        yield f"billed jobs: {len(billed)}"
        yield f"labour:      {labour:.2f}"
        yield f"parts:       {parts:.2f}"
        yield f"received:    {received:.2f}"
        yield f"outstanding: {labour + parts - received:.2f}"

    # -- dispatch ----------------------------------------------------------

    def execute(self, words: list[str]) -> str:
        name, *args = words
        handler = getattr(self, f"cmd_{name}", None)
        if handler is None:
            raise CommandError(f"unknown command {name!r}")
        code = handler.__func__.__code__
        params = code.co_varnames[1:code.co_argcount]
        if len(args) != len(params):
            usage = " ".join([name, *(p.upper() for p in params)])
            raise CommandError(f"usage: {usage}")
        return handler(*args)


def main() -> None:
    shop = Shop()
    failures = 0
    for number, line in enumerate(sys.stdin, 1):
        try:
            words = shlex.split(line, comments=True)
            if words:
                print(shop.execute(words))
        except (CommandError, ValueError) as error:
            failures += 1
            print(f"line {number}: error: {error}")
    print(f"done: {len(shop.jobs)} jobs, {failures} errors")


if __name__ == "__main__":
    main()
