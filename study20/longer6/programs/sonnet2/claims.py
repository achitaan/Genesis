"""Insurance policies and claims: reads one command per line from standard input."""

import calendar
import math
import re
import sys
from dataclasses import dataclass
from datetime import date
from fractions import Fraction

# Yearly premium as a fraction of the limit.
RATES = {"car": Fraction(3, 100), "home": Fraction(4, 1000), "travel": Fraction(5, 100)}
STATUSES = ("open", "approved", "rejected", "settled")


class CommandError(Exception):
    pass


# Argument parsers: each returns the parsed value, or None if malformed.

def parse_date(word):
    if not re.fullmatch(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", word):
        return None
    try:
        return date.fromisoformat(word)
    except ValueError:
        return None


def parse_money(word):
    """Return the amount in cents."""
    match = re.fullmatch(r"([0-9]{1,7})(?:\.([0-9]{2}))?", word)
    if not match:
        return None
    return int(match[1]) * 100 + int(match[2] or 0)


def pattern(regex, convert=str):
    return lambda word: convert(word) if re.fullmatch(regex, word) else None


def one_of(choices):
    return lambda word: word if word in choices else None


ID = pattern(r"[A-Z][A-Z0-9]{0,7}")
NAME = pattern(r"[A-Za-z]{1,20}")
MONTHS = pattern(r"[1-9]|1[0-9]|2[0-4]", int)
KIND = one_of(RATES)
STATUS = one_of(STATUSES)


def money(cents):
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


def round_half_up(value):
    return math.floor(value + Fraction(1, 2))


def add_months(start, months):
    year, month = divmod(start.year * 12 + start.month - 1 + months, 12)
    month += 1
    day = min(start.day, calendar.monthrange(year, month)[1])
    return date(year, month, day)


@dataclass
class Entry:
    """A charge (positive) or credit (negative) on a customer's account."""
    day: date
    command: str
    id: str
    amount: int


@dataclass
class Customer:
    id: str
    name: str
    entries: list
    policies: int = 0

    @property
    def balance(self):
        return sum(entry.amount for entry in self.entries)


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

    def yearly_share(self, limit):
        """Premium for the given limit over the whole term, unrounded."""
        return limit * RATES[self.kind] * self.months / 12


@dataclass
class Claim:
    id: str
    policy: Policy
    day: date
    claimed: int
    status: str = "open"
    approved: int = 0
    paid: int = 0


class Office:
    def __init__(self):
        self.today = date(2020, 1, 1)
        self.records = {}  # customers, policies and claims share the ID space

    def of_type(self, record_type):
        return [r for r in self.records.values() if isinstance(r, record_type)]

    def check_new(self, new_id):
        if new_id in self.records:
            raise CommandError(f"duplicate {new_id}")

    def find(self, record_id, record_type=object):
        record = self.records.get(record_id)
        if record is None or not isinstance(record, record_type):
            raise CommandError(f"unknown {record_id}")
        return record

    def post(self, customer, command, record_id, amount):
        customer.entries.append(Entry(self.today, command, record_id, amount))

    # Commands. Each returns the text to print.

    def set_today(self, day):
        if day < self.today:
            raise CommandError("past date")
        self.today = day
        return f"today {day}"

    def add_customer(self, new_id, name):
        self.check_new(new_id)
        self.records[new_id] = Customer(new_id, name, [])
        return f"customer {new_id} {name}"

    def add_policy(self, new_id, customer_id, kind, start, months, limit, excess):
        self.check_new(new_id)
        customer = self.find(customer_id, Customer)
        if start < self.today:
            raise CommandError("past date")
        if excess >= limit:
            raise CommandError("excess too high")
        policy = Policy(new_id, customer, kind, start, add_months(start, months),
                        months, limit, excess, premium=0)
        policy.premium = round_half_up(policy.yearly_share(limit))
        self.records[new_id] = policy
        customer.policies += 1
        self.post(customer, "policy", new_id, policy.premium)
        return f"policy {new_id} premium {money(policy.premium)} ends {policy.end}"

    def endorse(self, policy_id, limit):
        policy = self.find(policy_id, Policy)
        if policy.state(self.today) == "expired":
            raise CommandError("not in force")
        if policy.excess >= limit:
            raise CommandError("excess too high")
        if limit < policy.approved:
            raise CommandError("limit below payouts")
        remaining = (policy.end - max(self.today, policy.start)).days
        term = (policy.end - policy.start).days
        change = round_half_up(
            policy.yearly_share(abs(limit - policy.limit)) * remaining / term)
        if limit < policy.limit:
            change = min(change, policy.premium)
            word, amount = "credit", -change
        else:
            word, amount = "charge", change
        policy.limit = limit
        policy.premium += amount
        self.post(policy.customer, "endorse", policy_id, amount)
        return f"endorse {policy_id} {word} {money(change)}"

    def add_claim(self, new_id, policy_id, day, amount):
        self.check_new(new_id)
        policy = self.find(policy_id, Policy)
        if day > self.today:
            raise CommandError("future loss")
        if not policy.start <= day < policy.end:
            raise CommandError("not covered")
        if (self.today - day).days > 90:
            raise CommandError("late")
        if amount == 0:
            raise CommandError("zero amount")
        self.records[new_id] = Claim(new_id, policy, day, amount)
        return f"claim {new_id} open"

    def assess(self, claim_id, amount):
        claim = self.find(claim_id, Claim)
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

    def pay(self, claim_id, amount):
        claim = self.find(claim_id, Claim)
        if claim.status != "approved":
            raise CommandError("wrong status")
        if amount == 0:
            raise CommandError("zero amount")
        if amount > claim.approved - claim.paid:
            raise CommandError("overpaid")
        claim.paid += amount
        left = claim.approved - claim.paid
        if left:
            return f"pay {claim_id} left {money(left)}"
        claim.status = "settled"
        return f"pay {claim_id} settled"

    def receive(self, customer_id, amount):
        customer = self.find(customer_id, Customer)
        if amount == 0:
            raise CommandError("zero amount")
        self.post(customer, "receive", customer_id, -amount)
        return f"receive {customer_id} balance {money(customer.balance)}"

    def show(self, record_id):
        record = self.find(record_id)
        if isinstance(record, Customer):
            return (f"customer {record.id} {record.name} "
                    f"balance {money(record.balance)} policies {record.policies}")
        if isinstance(record, Policy):
            return (f"policy {record.id} {record.customer.id} {record.kind} "
                    f"{record.start} {record.end} {record.state(self.today)} "
                    f"limit {money(record.limit)} excess {money(record.excess)} "
                    f"premium {money(record.premium)} approved {money(record.approved)}")
        return (f"claim {record.id} {record.policy.id} {record.day} {record.status} "
                f"claimed {money(record.claimed)} approved {money(record.approved)} "
                f"paid {money(record.paid)}")

    def statement(self, customer_id, first, last):
        customer = self.find(customer_id, Customer)
        if first > last:
            raise CommandError("bad range")
        balance = sum(e.amount for e in customer.entries if e.day < first)
        lines = [f"opening {money(balance)}"]
        for entry in customer.entries:
            if first <= entry.day <= last:
                balance += entry.amount
                lines.append(f"{entry.day} {entry.command} {entry.id} "
                             f"{money(entry.amount)} {money(balance)}")
        lines.append(f"closing {money(balance)}")
        return "\n".join(lines)

    def list_claims(self, status):
        claims = sorted((c for c in self.of_type(Claim) if c.status == status),
                        key=lambda c: (c.day, c.id))
        lines = [f"{c.id} {c.policy.id} {c.day} {money(c.claimed)}" for c in claims]
        return "\n".join(lines) or "none"

    def report(self):
        lines = []
        for kind in RATES:
            policies = [p for p in self.of_type(Policy) if p.kind == kind]
            premium = sum(p.premium for p in policies)
            approved = sum(p.approved for p in policies)
            ratio = "-"
            if premium:
                tenths = round_half_up(Fraction(approved * 1000, premium))
                ratio = f"{tenths // 10}.{tenths % 10}%"
            lines.append(f"{kind} policies {len(policies)} premium {money(premium)} "
                         f"approved {money(approved)} ratio {ratio}")
        owed = sum(max(c.balance, 0) for c in self.of_type(Customer))
        lines.append(f"owed {money(owed)}")
        return "\n".join(lines)


COMMANDS = {
    "today": (Office.set_today, [parse_date]),
    "customer": (Office.add_customer, [ID, NAME]),
    "policy": (Office.add_policy,
               [ID, ID, KIND, parse_date, MONTHS, parse_money, parse_money]),
    "endorse": (Office.endorse, [ID, parse_money]),
    "claim": (Office.add_claim, [ID, ID, parse_date, parse_money]),
    "assess": (Office.assess, [ID, parse_money]),
    "pay": (Office.pay, [ID, parse_money]),
    "receive": (Office.receive, [ID, parse_money]),
    "show": (Office.show, [ID]),
    "statement": (Office.statement, [ID, parse_date, parse_date]),
    "claims": (Office.list_claims, [STATUS]),
    "report": (Office.report, []),
}


def execute(office, words):
    name, arguments = words[0], words[1:]
    if name not in COMMANDS:
        raise CommandError("usage")
    handler, parsers = COMMANDS[name]
    if len(arguments) != len(parsers):
        raise CommandError("usage")
    values = []
    for parse, word in zip(parsers, arguments):
        value = parse(word)
        if value is None:
            raise CommandError(f"bad {word}")
        values.append(value)
    return handler(office, *values)


def main():
    office = Office()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(execute(office, words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
