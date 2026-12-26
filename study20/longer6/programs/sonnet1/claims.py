"""Insurance policies and claims: reads commands on stdin, writes results."""

import calendar
import re
import sys
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

# Money is held as a whole number of cents throughout.

RATES = {"car": Fraction(3, 100), "home": Fraction(4, 1000), "travel": Fraction(5, 100)}
STATUSES = ("open", "approved", "rejected", "settled")
LATE_AFTER_DAYS = 90


class CommandError(Exception):
    pass


@dataclass
class Customer:
    id: str
    name: str
    balance: int = 0


@dataclass
class Policy:
    id: str
    customer: Customer
    kind: str
    start: date
    end: date
    months: int
    limit: int
    excess: int
    premium: int
    approved: int = 0

    def state(self, today):
        if today < self.start:
            return "pending"
        return "active" if today < self.end else "expired"


@dataclass
class Claim:
    id: str
    policy: Policy
    date: date
    claimed: int
    status: str = "open"
    approved: int = 0
    paid: int = 0


@dataclass
class Entry:
    date: date
    command: str
    id: str
    customer: Customer
    amount: int


# ---------------------------------------------------------------- Argument forms
# Each parser returns the value of a word, or None if the word is malformed.

def parse_date(word):
    if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", word):
        return None
    try:
        return date.fromisoformat(word)
    except ValueError:
        return None


def parse_money(word):
    match = re.fullmatch(r"([0-9]{1,7})(?:\.([0-9]{2}))?", word)
    return int(match[1]) * 100 + int(match[2] or 0) if match else None


def parse_id(word):
    return word if re.fullmatch(r"[A-Z][A-Z0-9]{0,7}", word) else None


def parse_name(word):
    return word if re.fullmatch(r"[A-Za-z]{1,20}", word) else None


def parse_kind(word):
    return word if word in RATES else None


def parse_months(word):
    if re.fullmatch(r"[1-9][0-9]?", word) and int(word) <= 24:
        return int(word)
    return None


def parse_status(word):
    return word if word in STATUSES else None


COMMANDS = {
    "today": [parse_date],
    "customer": [parse_id, parse_name],
    "policy": [parse_id, parse_id, parse_kind, parse_date, parse_months,
               parse_money, parse_money],
    "endorse": [parse_id, parse_money],
    "claim": [parse_id, parse_id, parse_date, parse_money],
    "assess": [parse_id, parse_money],
    "pay": [parse_id, parse_money],
    "receive": [parse_id, parse_money],
    "show": [parse_id],
    "statement": [parse_id, parse_date, parse_date],
    "claims": [parse_status],
    "report": [],
}


# ---------------------------------------------------------------- Helpers

def round_half_up(value):
    return (2 * value.numerator + value.denominator) // (2 * value.denominator)


def money(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def add_months(start, months):
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    month += 1
    return date(year, month, min(start.day, calendar.monthrange(year, month)[1]))


def yearly_charge(amount, kind, months):
    """Unrounded premium in cents for a sum insured over a number of months."""
    return amount * RATES[kind] * months / 12


# ---------------------------------------------------------------- The book

class Book:
    def __init__(self):
        self.today = date(2020, 1, 1)
        self.records = {}  # customers, policies and claims share IDs
        self.ledger = []

    def check_new(self, new_id):
        if new_id in self.records:
            raise CommandError("duplicate ID")

    def get(self, record_id, sort=object):
        record = self.records.get(record_id)
        if record is None or not isinstance(record, sort):
            raise CommandError("unknown ID")
        return record

    def all(self, sort):
        return [r for r in self.records.values() if isinstance(r, sort)]

    def post(self, command, record_id, customer, amount):
        """Record a charge (positive) or credit (negative)."""
        customer.balance += amount
        self.ledger.append(Entry(self.today, command, record_id, customer, amount))

    def cmd_today(self, new_date):
        if new_date < self.today:
            raise CommandError("past date")
        self.today = new_date
        return f"today {new_date}"

    def cmd_customer(self, new_id, name):
        self.check_new(new_id)
        self.records[new_id] = Customer(new_id, name)
        return f"customer {new_id} {name}"

    def cmd_policy(self, new_id, customer_id, kind, start, months, limit, excess):
        self.check_new(new_id)
        customer = self.get(customer_id, Customer)
        if start < self.today:
            raise CommandError("past date")
        if excess >= limit:
            raise CommandError("excess too high")
        end = add_months(start, months)
        premium = round_half_up(yearly_charge(limit, kind, months))
        self.records[new_id] = Policy(
            new_id, customer, kind, start, end, months, limit, excess, premium)
        self.post("policy", new_id, customer, premium)
        return f"policy {new_id} premium {money(premium)} ends {end}"

    def cmd_endorse(self, policy_id, limit):
        policy = self.get(policy_id, Policy)
        if policy.state(self.today) == "expired":
            raise CommandError("not in force")
        if policy.excess >= limit:
            raise CommandError("excess too high")
        if limit < policy.approved:
            raise CommandError("limit below payouts")
        term = (policy.end - policy.start).days
        remaining = (policy.end - max(self.today, policy.start)).days
        change = round_half_up(
            yearly_charge(abs(limit - policy.limit), policy.kind, policy.months)
            * remaining / term)
        if limit < policy.limit:
            word, change = "credit", min(change, policy.premium)
            signed = -change
        else:
            word, signed = "charge", change
        policy.limit = limit
        policy.premium += signed
        self.post("endorse", policy_id, policy.customer, signed)
        return f"endorse {policy_id} {word} {money(change)}"

    def cmd_claim(self, new_id, policy_id, loss_date, claimed):
        self.check_new(new_id)
        policy = self.get(policy_id, Policy)
        if loss_date > self.today:
            raise CommandError("future loss")
        if not policy.start <= loss_date < policy.end:
            raise CommandError("not covered")
        if (self.today - loss_date).days > LATE_AFTER_DAYS:
            raise CommandError("late")
        if not claimed:
            raise CommandError("zero amount")
        self.records[new_id] = Claim(new_id, policy, loss_date, claimed)
        return f"claim {new_id} open"

    def cmd_assess(self, claim_id, amount):
        claim = self.get(claim_id, Claim)
        if claim.status != "open":
            raise CommandError("wrong status")
        if amount > claim.claimed:
            raise CommandError("above claim")
        policy = claim.policy
        award = min(amount - policy.excess, policy.limit - policy.approved)
        if award <= 0:
            claim.status = "rejected"
            return f"assess {claim_id} rejected"
        claim.status = "approved"
        claim.approved = award
        policy.approved += award
        return f"assess {claim_id} approved {money(award)}"

    def cmd_pay(self, claim_id, amount):
        claim = self.get(claim_id, Claim)
        if claim.status != "approved":
            raise CommandError("wrong status")
        if not amount:
            raise CommandError("zero amount")
        if amount > claim.approved - claim.paid:
            raise CommandError("overpaid")
        claim.paid += amount
        left = claim.approved - claim.paid
        if left:
            return f"pay {claim_id} left {money(left)}"
        claim.status = "settled"
        return f"pay {claim_id} settled"

    def cmd_receive(self, customer_id, amount):
        customer = self.get(customer_id, Customer)
        if not amount:
            raise CommandError("zero amount")
        self.post("receive", customer_id, customer, -amount)
        return f"receive {customer_id} balance {money(customer.balance)}"

    def cmd_show(self, record_id):
        record = self.get(record_id)
        if isinstance(record, Customer):
            count = sum(p.customer is record for p in self.all(Policy))
            return (f"customer {record.id} {record.name} "
                    f"balance {money(record.balance)} policies {count}")
        if isinstance(record, Policy):
            return (f"policy {record.id} {record.customer.id} {record.kind} "
                    f"{record.start} {record.end} {record.state(self.today)} "
                    f"limit {money(record.limit)} excess {money(record.excess)} "
                    f"premium {money(record.premium)} "
                    f"approved {money(record.approved)}")
        return (f"claim {record.id} {record.policy.id} {record.date} {record.status} "
                f"claimed {money(record.claimed)} "
                f"approved {money(record.approved)} paid {money(record.paid)}")

    def cmd_statement(self, customer_id, first, last):
        customer = self.get(customer_id, Customer)
        if first > last:
            raise CommandError("bad range")
        entries = [e for e in self.ledger if e.customer is customer]
        balance = sum(e.amount for e in entries if e.date < first)
        lines = [f"opening {money(balance)}"]
        for entry in entries:
            if first <= entry.date <= last:
                balance += entry.amount
                lines.append(f"{entry.date} {entry.command} {entry.id} "
                             f"{money(entry.amount)} {money(balance)}")
        lines.append(f"closing {money(balance)}")
        return "\n".join(lines)

    def cmd_claims(self, status):
        matching = sorted((c for c in self.all(Claim) if c.status == status),
                          key=lambda c: (c.date, c.id))
        lines = [f"{c.id} {c.policy.id} {c.date} {money(c.claimed)}" for c in matching]
        return "\n".join(lines) or "none"

    def cmd_report(self):
        lines = []
        for kind in RATES:
            policies = [p for p in self.all(Policy) if p.kind == kind]
            premium = sum(p.premium for p in policies)
            approved = sum(p.approved for p in policies)
            if premium:
                tenths = round_half_up(Fraction(approved * 1000, premium))
                ratio = f"{tenths // 10}.{tenths % 10}%"
            else:
                ratio = "-"
            lines.append(f"{kind} policies {len(policies)} premium {money(premium)} "
                         f"approved {money(approved)} ratio {ratio}")
        owed = sum(max(c.balance, 0) for c in self.all(Customer))
        lines.append(f"owed {money(owed)}")
        return "\n".join(lines)

    def run(self, words):
        command, *args = words
        parsers = COMMANDS.get(command)
        if parsers is None or len(args) != len(parsers):
            raise CommandError("usage")
        values = []
        for parser, word in zip(parsers, args):
            value = parser(word)
            if value is None:
                raise CommandError(f"bad {word}")
            values.append(value)
        return getattr(self, "cmd_" + command)(*values)


def main():
    book = Book()
    for line in sys.stdin.read().split("\n"):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(book.run(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
