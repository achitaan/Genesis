"""Insurance ledger: customers, policies, claims and their accounts.

Money is held as whole cents throughout.
"""

import calendar
import re
import sys
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

RATES = {
    "car": Fraction(3, 100),
    "home": Fraction(4, 1000),
    "travel": Fraction(5, 100),
}
CLAIM_STATUSES = ("open", "approved", "rejected", "settled")
MAX_CLAIM_AGE_DAYS = 90


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# --- Money and dates --------------------------------------------------------


def round_half_up(amount):
    """Round a non-negative fraction to a whole number."""
    return int(amount + Fraction(1, 2))


def format_money(cents):
    sign = "-" if cents < 0 else ""
    whole, rest = divmod(abs(cents), 100)
    return f"{sign}{whole}.{rest:02}"


def add_months(start, months):
    years, month_index = divmod(start.month - 1 + months, 12)
    year, month = start.year + years, month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


# --- Records ----------------------------------------------------------------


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
    entries: list[Entry] = field(default_factory=list)

    @property
    def balance(self):
        return sum(entry.amount for entry in self.entries)


@dataclass
class Policy:
    id: str
    customer: Customer
    kind: str
    start: date
    months: int
    limit: int
    excess: int
    premium: int = 0
    approved: int = 0  # total over all its claims

    @property
    def end(self):
        """The first day no longer covered."""
        return add_months(self.start, self.months)

    def state(self, today):
        if today < self.start:
            return "pending"
        return "active" if today < self.end else "expired"

    def price(self, limit):
        """The exact full-term price of a limit."""
        return limit * RATES[self.kind] * self.months / 12

    def unused_share(self, today):
        """The fraction of the term that is still to come."""
        remaining = self.end - max(today, self.start)
        return Fraction(remaining.days, (self.end - self.start).days)


@dataclass
class Claim:
    id: str
    policy: Policy
    day: date
    claimed: int
    status: str = "open"
    approved: int = 0
    paid: int = 0


# --- Arguments --------------------------------------------------------------
# Each parser returns the argument's value, or raises ValueError if malformed.


def matching(pattern, convert=str):
    regex = re.compile(pattern)

    def parse(word):
        if not regex.fullmatch(word):
            raise ValueError(word)
        return convert(word)

    return parse


def to_cents(word):
    whole, _, cents = word.partition(".")
    return int(whole) * 100 + int(cents or 0)


parse_id = matching(r"[A-Z][A-Z0-9]{0,7}")

ARGUMENT_PARSERS = {
    "new": parse_id,
    "customer": parse_id,
    "policy": parse_id,
    "claim": parse_id,
    "record": parse_id,
    "name": matching(r"[A-Za-z]{1,20}"),
    "kind": matching("|".join(RATES)),
    "status": matching("|".join(CLAIM_STATUSES)),
    "months": matching(r"[1-9]|1[0-9]|2[0-4]", int),
    "date": matching(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", date.fromisoformat),
    "money": matching(r"[0-9]{1,7}(\.[0-9]{2})?", to_cents),
}

# Arguments that must name an existing record, and the sorts accepted.
RECORD_SORTS = {
    "customer": Customer,
    "policy": Policy,
    "claim": Claim,
    "record": (Customer, Policy, Claim),
}


# --- Commands ---------------------------------------------------------------


class Ledger:
    def __init__(self):
        self.today = date(2020, 1, 1)
        self.records = {}  # customers, policies and claims by ID
        self.commands = {
            "today": (self.set_today, ["date"]),
            "customer": (self.add_customer, ["new", "name"]),
            "policy": (
                self.add_policy,
                ["new", "customer", "kind", "date", "months", "money", "money"],
            ),
            "endorse": (self.endorse, ["policy", "money"]),
            "claim": (self.add_claim, ["new", "policy", "date", "money"]),
            "assess": (self.assess, ["claim", "money"]),
            "pay": (self.pay, ["claim", "money"]),
            "receive": (self.receive, ["customer", "money"]),
            "show": (self.show, ["record"]),
            "statement": (self.statement, ["customer", "date", "date"]),
            "claims": (self.list_claims, ["status"]),
            "report": (self.report, []),
        }

    def execute(self, words):
        """Run one command and return the lines it prints."""
        command, *arguments = words
        if command not in self.commands:
            raise CommandError("usage")
        handler, sorts = self.commands[command]
        if len(arguments) != len(sorts):
            raise CommandError("usage")
        return handler(*self.resolve(arguments, sorts))

    def resolve(self, words, sorts):
        """Turn argument words into values, and existing IDs into records."""
        values = []
        for word, sort in zip(words, sorts):
            try:
                values.append(ARGUMENT_PARSERS[sort](word))
            except ValueError:
                raise CommandError(f"bad {word}") from None

        for word, sort in zip(words, sorts):
            if sort == "new" and word in self.records:
                raise CommandError(f"duplicate {word}")

        for index, sort in enumerate(sorts):
            if sort in RECORD_SORTS:
                record = self.records.get(words[index])
                if not isinstance(record, RECORD_SORTS[sort]):
                    raise CommandError(f"unknown {words[index]}")
                values[index] = record
        return values

    def records_of(self, sort):
        return [record for record in self.records.values() if isinstance(record, sort)]

    def post(self, customer, command, id, amount):
        customer.entries.append(Entry(self.today, command, id, amount))

    def set_today(self, day):
        if day < self.today:
            raise CommandError("past date")
        self.today = day
        return [f"today {day}"]

    def add_customer(self, id, name):
        self.records[id] = Customer(id, name)
        return [f"customer {id} {name}"]

    def add_policy(self, id, customer, kind, start, months, limit, excess):
        if start < self.today:
            raise CommandError("past date")
        if excess >= limit:
            raise CommandError("excess too high")
        policy = Policy(id, customer, kind, start, months, limit, excess)
        policy.premium = round_half_up(policy.price(limit))
        self.records[id] = policy
        self.post(customer, "policy", id, policy.premium)
        return [f"policy {id} premium {format_money(policy.premium)} ends {policy.end}"]

    def endorse(self, policy, limit):
        if policy.state(self.today) == "expired":
            raise CommandError("not in force")
        if policy.excess >= limit:
            raise CommandError("excess too high")
        if limit < policy.approved:
            raise CommandError("limit below payouts")

        full_term_price = policy.price(abs(limit - policy.limit))
        amount = round_half_up(full_term_price * policy.unused_share(self.today))
        if limit < policy.limit:
            amount = min(amount, policy.premium)
            direction, change = "credit", -amount
        else:
            direction, change = "charge", amount

        policy.limit = limit
        policy.premium += change
        self.post(policy.customer, "endorse", policy.id, change)
        return [f"endorse {policy.id} {direction} {format_money(amount)}"]

    def add_claim(self, id, policy, day, claimed):
        if day > self.today:
            raise CommandError("future loss")
        if not policy.start <= day < policy.end:
            raise CommandError("not covered")
        if (self.today - day).days > MAX_CLAIM_AGE_DAYS:
            raise CommandError("late")
        if claimed == 0:
            raise CommandError("zero amount")
        self.records[id] = Claim(id, policy, day, claimed)
        return [f"claim {id} open"]

    def assess(self, claim, assessed):
        if claim.status != "open":
            raise CommandError("wrong status")
        if assessed > claim.claimed:
            raise CommandError("above claim")

        policy = claim.policy
        amount = min(assessed - policy.excess, policy.limit - policy.approved)
        if amount <= 0:
            claim.status = "rejected"
            return [f"assess {claim.id} rejected"]
        claim.status = "approved"
        claim.approved = amount
        policy.approved += amount
        return [f"assess {claim.id} approved {format_money(amount)}"]

    def pay(self, claim, amount):
        if claim.status != "approved":
            raise CommandError("wrong status")
        if amount == 0:
            raise CommandError("zero amount")
        left = claim.approved - claim.paid - amount
        if left < 0:
            raise CommandError("overpaid")

        claim.paid += amount
        if left == 0:
            claim.status = "settled"
            return [f"pay {claim.id} settled"]
        return [f"pay {claim.id} left {format_money(left)}"]

    def receive(self, customer, amount):
        if amount == 0:
            raise CommandError("zero amount")
        self.post(customer, "receive", customer.id, -amount)
        return [f"receive {customer.id} balance {format_money(customer.balance)}"]

    def show(self, record):
        match record:
            case Customer():
                return [self.describe_customer(record)]
            case Policy():
                return [self.describe_policy(record)]
            case Claim():
                return [self.describe_claim(record)]

    def describe_customer(self, customer):
        count = sum(policy.customer is customer for policy in self.records_of(Policy))
        return (
            f"customer {customer.id} {customer.name}"
            f" balance {format_money(customer.balance)} policies {count}"
        )

    def describe_policy(self, policy):
        return (
            f"policy {policy.id} {policy.customer.id} {policy.kind}"
            f" {policy.start} {policy.end} {policy.state(self.today)}"
            f" limit {format_money(policy.limit)} excess {format_money(policy.excess)}"
            f" premium {format_money(policy.premium)}"
            f" approved {format_money(policy.approved)}"
        )

    def describe_claim(self, claim):
        return (
            f"claim {claim.id} {claim.policy.id} {claim.day} {claim.status}"
            f" claimed {format_money(claim.claimed)}"
            f" approved {format_money(claim.approved)} paid {format_money(claim.paid)}"
        )

    def statement(self, customer, first, last):
        if first > last:
            raise CommandError("bad range")
        balance = sum(entry.amount for entry in customer.entries if entry.day < first)
        lines = [f"opening {format_money(balance)}"]
        for entry in customer.entries:
            if first <= entry.day <= last:
                balance += entry.amount
                lines.append(
                    f"{entry.day} {entry.command} {entry.id}"
                    f" {format_money(entry.amount)} {format_money(balance)}"
                )
        lines.append(f"closing {format_money(balance)}")
        return lines

    def list_claims(self, status):
        claims = [claim for claim in self.records_of(Claim) if claim.status == status]
        claims.sort(key=lambda claim: (claim.day, claim.id))
        return [
            f"{claim.id} {claim.policy.id} {claim.day} {format_money(claim.claimed)}"
            for claim in claims
        ] or ["none"]

    def report(self):
        lines = []
        for kind in RATES:
            policies = [p for p in self.records_of(Policy) if p.kind == kind]
            premium = sum(policy.premium for policy in policies)
            approved = sum(policy.approved for policy in policies)
            lines.append(
                f"{kind} policies {len(policies)} premium {format_money(premium)}"
                f" approved {format_money(approved)}"
                f" ratio {format_ratio(approved, premium)}"
            )
        owed = sum(max(customer.balance, 0) for customer in self.records_of(Customer))
        lines.append(f"owed {format_money(owed)}")
        return lines


def format_ratio(part, whole):
    """Return part / whole as a percentage with one decimal."""
    if whole == 0:
        return "-"
    tenths = round_half_up(Fraction(part * 1000, whole))
    return f"{tenths // 10}.{tenths % 10}%"


def main():
    ledger = Ledger()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print("\n".join(ledger.execute(words)))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
