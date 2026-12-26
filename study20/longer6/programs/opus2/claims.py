"""Insurance back office: customers, policies, claims and account statements.

All money is held as whole cents.
"""

import calendar
import re
import sys
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from fractions import Fraction

# Yearly premium as a fraction of the limit, in reporting order.
RATES = {
    "car": Fraction(3, 100),
    "home": Fraction(4, 1000),
    "travel": Fraction(5, 100),
}
CLAIM_STATUSES = ("open", "approved", "rejected", "settled")
MAX_CLAIM_AGE_DAYS = 90


class CommandError(Exception):
    """A command failed; the message is shown to the user."""


# -------------------------------------------------------------------- records


@dataclass
class Entry:
    """A charge (positive) or credit (negative) on a customer's account."""

    day: date
    command: str
    record_id: str
    amount: int


@dataclass
class Customer:
    id: str
    name: str
    entries: list[Entry] = field(default_factory=list)

    @property
    def balance(self) -> int:
        return sum(entry.amount for entry in self.entries)


@dataclass
class Policy:
    id: str
    customer: Customer
    kind: str
    start: date
    end: date  # first day not covered
    months: int
    limit: int
    excess: int
    premium: int
    claims: list["Claim"] = field(default_factory=list)

    @property
    def approved(self) -> int:
        return sum(claim.approved for claim in self.claims)

    def state(self, today: date) -> str:
        if today < self.start:
            return "pending"
        return "active" if today < self.end else "expired"


@dataclass
class Claim:
    id: str
    policy: Policy
    day: date
    claimed: int
    status: str = "open"
    approved: int = 0
    paid: int = 0


# --------------------------------------------------- arithmetic and formatting


def round_half_up(value: Fraction) -> int:
    """Round a non-negative value to the nearest whole number."""
    return int(value + Fraction(1, 2))


def full_premium(kind: str, limit: int, months: int) -> Fraction:
    return limit * RATES[kind] * months / 12


def add_months(start: date, months: int) -> date:
    years, month_index = divmod(start.month - 1 + months, 12)
    year, month = start.year + years, month_index + 1
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, min(start.day, last_day))


def format_money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    units, rest = divmod(abs(cents), 100)
    return f"{sign}{units}.{rest:02}"


def format_ratio(part: int, whole: int) -> str:
    if whole == 0:
        return "-"
    tenths = round_half_up(Fraction(part * 1000, whole))
    return f"{tenths // 10}.{tenths % 10}%"


# ------------------------------------------------------------ argument parsing
# Each parser returns the value of a word, or raises ValueError if malformed.


def match_word(pattern: str, word: str) -> str:
    if not re.fullmatch(pattern, word):
        raise ValueError(word)
    return word


def parse_date(word: str) -> date:
    return date.fromisoformat(match_word(r"20[0-9]{2}-[0-9]{2}-[0-9]{2}", word))


def parse_money(word: str) -> int:
    units, _, cents = match_word(r"[0-9]{1,7}(\.[0-9]{2})?", word).partition(".")
    return int(units) * 100 + int(cents or 0)


def parse_id(word: str) -> str:
    return match_word(r"[A-Z][A-Z0-9]{0,7}", word)


def parse_name(word: str) -> str:
    return match_word(r"[A-Za-z]{1,20}", word)


def parse_months(word: str) -> int:
    return int(match_word(r"[1-9]|1[0-9]|2[0-4]", word))


def parse_kind(word: str) -> str:
    return match_word("|".join(RATES), word)


def parse_status(word: str) -> str:
    return match_word("|".join(CLAIM_STATUSES), word)


@dataclass(frozen=True)
class NewId:
    """Parameter: an ID that must not be in use yet."""


@dataclass(frozen=True)
class Existing:
    """Parameter: the ID of a record of one of the given sorts."""

    sorts: type | tuple[type, ...]


Parameter = NewId | Existing | Callable[[str], object]


# --------------------------------------------------------------------- office


class Office:
    def __init__(self):
        self.today = date(2020, 1, 1)
        self.records: dict[str, Customer | Policy | Claim] = {}
        self.commands: dict[str, tuple[Callable[..., str], tuple[Parameter, ...]]] = {
            "today": (self.set_today, (parse_date,)),
            "customer": (self.add_customer, (NewId(), parse_name)),
            "policy": (
                self.add_policy,
                (NewId(), Existing(Customer), parse_kind, parse_date, parse_months, parse_money, parse_money),
            ),
            "endorse": (self.endorse, (Existing(Policy), parse_money)),
            "claim": (self.add_claim, (NewId(), Existing(Policy), parse_date, parse_money)),
            "assess": (self.assess, (Existing(Claim), parse_money)),
            "pay": (self.pay, (Existing(Claim), parse_money)),
            "receive": (self.receive, (Existing(Customer), parse_money)),
            "show": (self.show, (Existing((Customer, Policy, Claim)),)),
            "statement": (self.statement, (Existing(Customer), parse_date, parse_date)),
            "claims": (self.list_claims, (parse_status,)),
            "report": (self.report, ()),
        }

    def execute(self, words: list[str]) -> str:
        """Run one command and return its output."""
        name, *arguments = words
        if name not in self.commands:
            raise CommandError("usage")
        action, parameters = self.commands[name]
        if len(arguments) != len(parameters):
            raise CommandError("usage")
        return action(*self.read_arguments(parameters, arguments))

    def read_arguments(self, parameters: tuple[Parameter, ...], words: list[str]) -> list:
        """Check all arguments and replace existing IDs by their records."""
        values = []
        for parameter, word in zip(parameters, words):
            parse = parse_id if isinstance(parameter, (NewId, Existing)) else parameter
            try:
                values.append(parse(word))
            except ValueError:
                raise CommandError(f"bad {word}") from None

        for parameter, word in zip(parameters, words):
            if isinstance(parameter, NewId) and word in self.records:
                raise CommandError(f"duplicate {word}")

        for index, parameter in enumerate(parameters):
            if isinstance(parameter, Existing):
                record = self.records.get(words[index])
                if not isinstance(record, parameter.sorts):
                    raise CommandError(f"unknown {words[index]}")
                values[index] = record
        return values

    def records_of(self, sort: type) -> list:
        return [record for record in self.records.values() if isinstance(record, sort)]

    def post(self, customer: Customer, command: str, record_id: str, amount: int) -> None:
        customer.entries.append(Entry(self.today, command, record_id, amount))

    # Commands that change something

    def set_today(self, day: date) -> str:
        if day < self.today:
            raise CommandError("past date")
        self.today = day
        return f"today {day}"

    def add_customer(self, new_id: str, name: str) -> str:
        self.records[new_id] = Customer(new_id, name)
        return f"customer {new_id} {name}"

    def add_policy(
        self, new_id: str, customer: Customer, kind: str, start: date, months: int, limit: int, excess: int
    ) -> str:
        if start < self.today:
            raise CommandError("past date")
        if excess >= limit:
            raise CommandError("excess too high")
        premium = round_half_up(full_premium(kind, limit, months))
        end = add_months(start, months)
        self.records[new_id] = Policy(new_id, customer, kind, start, end, months, limit, excess, premium)
        self.post(customer, "policy", new_id, premium)
        return f"policy {new_id} premium {format_money(premium)} ends {end}"

    def endorse(self, policy: Policy, limit: int) -> str:
        if policy.state(self.today) == "expired":
            raise CommandError("not in force")
        if policy.excess >= limit:
            raise CommandError("excess too high")
        if limit < policy.approved:
            raise CommandError("limit below payouts")

        total_days = (policy.end - policy.start).days
        days_left = (policy.end - max(self.today, policy.start)).days
        change = full_premium(policy.kind, abs(limit - policy.limit), policy.months)
        amount = round_half_up(change * days_left / total_days)
        if limit < policy.limit:
            direction = "credit"
            amount = min(amount, policy.premium)
            charge = -amount
        else:
            direction = "charge"
            charge = amount

        policy.limit = limit
        policy.premium += charge
        self.post(policy.customer, "endorse", policy.id, charge)
        return f"endorse {policy.id} {direction} {format_money(amount)}"

    def add_claim(self, new_id: str, policy: Policy, day: date, amount: int) -> str:
        if day > self.today:
            raise CommandError("future loss")
        if not policy.start <= day < policy.end:
            raise CommandError("not covered")
        if (self.today - day).days > MAX_CLAIM_AGE_DAYS:
            raise CommandError("late")
        if amount == 0:
            raise CommandError("zero amount")
        claim = Claim(new_id, policy, day, amount)
        self.records[new_id] = claim
        policy.claims.append(claim)
        return f"claim {new_id} open"

    def assess(self, claim: Claim, amount: int) -> str:
        if claim.status != "open":
            raise CommandError("wrong status")
        if amount > claim.claimed:
            raise CommandError("above claim")
        policy = claim.policy
        approved = min(amount - policy.excess, policy.limit - policy.approved)
        if approved <= 0:
            claim.status = "rejected"
            return f"assess {claim.id} rejected"
        claim.status = "approved"
        claim.approved = approved
        return f"assess {claim.id} approved {format_money(approved)}"

    def pay(self, claim: Claim, amount: int) -> str:
        if claim.status != "approved":
            raise CommandError("wrong status")
        if amount == 0:
            raise CommandError("zero amount")
        if amount > claim.approved - claim.paid:
            raise CommandError("overpaid")
        claim.paid += amount
        left = claim.approved - claim.paid
        if left == 0:
            claim.status = "settled"
            return f"pay {claim.id} settled"
        return f"pay {claim.id} left {format_money(left)}"

    def receive(self, customer: Customer, amount: int) -> str:
        if amount == 0:
            raise CommandError("zero amount")
        self.post(customer, "receive", customer.id, -amount)
        return f"receive {customer.id} balance {format_money(customer.balance)}"

    # Commands that only print

    def show(self, record: Customer | Policy | Claim) -> str:
        match record:
            case Customer():
                count = sum(policy.customer is record for policy in self.records_of(Policy))
                return f"customer {record.id} {record.name} balance {format_money(record.balance)} policies {count}"
            case Policy():
                return (
                    f"policy {record.id} {record.customer.id} {record.kind}"
                    f" {record.start} {record.end} {record.state(self.today)}"
                    f" limit {format_money(record.limit)} excess {format_money(record.excess)}"
                    f" premium {format_money(record.premium)} approved {format_money(record.approved)}"
                )
            case Claim():
                return (
                    f"claim {record.id} {record.policy.id} {record.day} {record.status}"
                    f" claimed {format_money(record.claimed)} approved {format_money(record.approved)}"
                    f" paid {format_money(record.paid)}"
                )

    def statement(self, customer: Customer, first: date, last: date) -> str:
        if first > last:
            raise CommandError("bad range")
        balance = sum(entry.amount for entry in customer.entries if entry.day < first)
        lines = [f"opening {format_money(balance)}"]
        for entry in customer.entries:
            if first <= entry.day <= last:
                balance += entry.amount
                lines.append(
                    f"{entry.day} {entry.command} {entry.record_id}"
                    f" {format_money(entry.amount)} {format_money(balance)}"
                )
        lines.append(f"closing {format_money(balance)}")
        return "\n".join(lines)

    def list_claims(self, status: str) -> str:
        claims = [claim for claim in self.records_of(Claim) if claim.status == status]
        claims.sort(key=lambda claim: (claim.day, claim.id))
        lines = [f"{claim.id} {claim.policy.id} {claim.day} {format_money(claim.claimed)}" for claim in claims]
        return "\n".join(lines) or "none"

    def report(self) -> str:
        lines = []
        for kind in RATES:
            policies = [policy for policy in self.records_of(Policy) if policy.kind == kind]
            premium = sum(policy.premium for policy in policies)
            approved = sum(policy.approved for policy in policies)
            lines.append(
                f"{kind} policies {len(policies)} premium {format_money(premium)}"
                f" approved {format_money(approved)} ratio {format_ratio(approved, premium)}"
            )
        owed = sum(max(customer.balance, 0) for customer in self.records_of(Customer))
        lines.append(f"owed {format_money(owed)}")
        return "\n".join(lines)


def main() -> None:
    office = Office()
    for line in sys.stdin.read().splitlines():
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            print(office.execute(words))
        except CommandError as error:
            print(f"error: {error}")


if __name__ == "__main__":
    main()
