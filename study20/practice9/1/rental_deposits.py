"""Deposit register for a letting agency, kept as a dated log.

Every line is a date followed by an event:

    2024-01-05 open T1 rent 900 deposit 1000 tenants Mia:60 Jon:40
    2024-01-20 protect T1
    2024-01-20 inventory T1 carpet cost 600 life 8 age 2
    2024-12-31 end T1
    2025-01-04 claim T1 carpet 50%         damage, less wear and tear
    2025-01-04 claim T1 arrears 120.50     a plain sum
    2025-01-06 dispute T1 1 the stain was there before
    2025-01-10 rule T1 1 80                adjudicator allows this much
    2025-01-12 close T1                    settle and divide the balance
    2025-01-12 show T1

Money is kept in whole cents.  A deposit may be at most five weeks' rent, has
to be protected within 30 days, and earns simple interest while protected.
The landlord has 14 days after the end of the tenancy to claim.
"""

from __future__ import annotations

import re
import sys
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import StrEnum, auto
from fractions import Fraction
from itertools import pairwise
from typing import ClassVar, NewType, Self, TextIO

Cents = NewType("Cents", int)

PROTECT_WITHIN = timedelta(days=30)
CLAIM_WITHIN = timedelta(days=14)
INTEREST_PER_YEAR = Fraction(3, 200)
WEEKS_OF_RENT = 5


class Rejected(Exception):
    """The event breaks a rule or makes no sense."""


def money(text: str) -> Cents:
    match = re.fullmatch(r"(\d{1,9})(?:\.(\d\d))?", text)
    if match is None:
        raise Rejected(f"bad amount '{text}'")
    return Cents(int(match[1]) * 100 + int(match[2] or 0))


def show_money(amount: int) -> str:
    return f"{amount // 100:,}.{amount % 100:02}"


def rounded(amount: Fraction) -> Cents:
    """Round half up to a whole number of cents."""
    return Cents(int(amount + Fraction(1, 2)))


def count(text: str, what: str) -> int:
    if not text.isdecimal():
        raise Rejected(f"{what} must be a whole number, not '{text}'")
    return int(text)


def divide(total: Cents, shares: Sequence[int]) -> list[Cents]:
    """Split an amount in proportion, giving spare cents to the largest remainders."""
    whole = sum(shares)
    parts = [total * share // whole for share in shares]
    by_remainder = sorted(range(len(shares)), key=lambda i: -(total * shares[i] % whole))
    for i in by_remainder[:total - sum(parts)]:
        parts[i] += 1
    return [Cents(part) for part in parts]


class State(StrEnum):
    HELD = auto()
    PROTECTED = auto()
    ENDED = auto()
    CLOSED = auto()


@dataclass(frozen=True, slots=True)
class Item:
    """Something in the home that loses value evenly over its life."""

    name: str
    cost: Cents
    life: int
    age: int
    listed: date

    def value_on(self, day: date) -> Cents:
        used = self.age + Fraction((day - self.listed).days, 365)
        left = max(Fraction(0), 1 - used / self.life)
        return rounded(self.cost * left)


@dataclass(slots=True)
class Claim:
    label: str
    amount: Cents
    note: str = ""
    dispute: str | None = None
    allowed: Cents | None = None

    @property
    def pending(self) -> bool:
        return self.dispute is not None and self.allowed is None

    @property
    def due(self) -> Cents:
        return self.amount if self.allowed is None else self.allowed

    def __str__(self) -> str:
        text = f"{self.label:<12}{show_money(self.amount):>10}"
        if self.note:
            text += f"  {self.note}"
        if self.allowed is not None:
            text += f"  [adjudicated {show_money(self.allowed)}]"
        elif self.dispute is not None:
            text += f"  [disputed: {self.dispute}]"
        return text


@dataclass(frozen=True, slots=True)
class Tenant:
    name: str
    share: int

    @classmethod
    def parse(cls, text: str) -> Self:
        name, colon, share = text.partition(":")
        if not name or (colon and count(share, "share") == 0):
            raise Rejected(f"bad tenant '{text}'")
        return cls(name, int(share) if colon else 1)


@dataclass(slots=True)
class Tenancy:
    key: str
    opened: date
    rent: Cents
    deposit: Cents
    tenants: list[Tenant]
    state: State = State.HELD
    protected: date | None = None
    ended: date | None = None
    items: dict[str, Item] = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)

    SUMS: ClassVar[frozenset[str]] = frozenset({"arrears", "cleaning", "keys", "rubbish"})

    @staticmethod
    def largest_deposit(rent: Cents) -> Cents:
        return Cents(rent * 12 * WEEKS_OF_RENT // 52)

    def require(self, *states: State) -> None:
        if self.state not in states:
            raise Rejected(f"{self.key} is {self.state}, must be {' or '.join(states)}")

    def protect(self, day: date) -> bool:
        """Register the deposit with a scheme; tell whether it was in time."""
        self.require(State.HELD)
        self.state, self.protected = State.PROTECTED, day
        return day - self.opened <= PROTECT_WITHIN

    def add_item(self, item: Item) -> None:
        self.require(State.HELD, State.PROTECTED)
        if item.name in self.items or item.name in self.SUMS:
            raise Rejected(f"'{item.name}' cannot be listed again")
        if item.life == 0:
            raise Rejected("an item needs a life of at least a year")
        self.items[item.name] = item

    def end(self, day: date) -> None:
        self.require(State.HELD, State.PROTECTED)
        self.state, self.ended = State.ENDED, day

    @property
    def claim_deadline(self) -> date:
        assert self.ended is not None
        return self.ended + CLAIM_WITHIN

    def claim(self, day: date, subject: str, extent: str) -> Claim:
        self.require(State.ENDED)
        if day > self.claim_deadline:
            raise Rejected(f"claims closed on {self.claim_deadline}")
        if subject in self.SUMS:
            claim = Claim(subject, money(extent))
        elif item := self.items.get(subject):
            claim = self.damage(item, extent)
        else:
            raise Rejected(f"'{subject}' is neither a charge nor on the inventory")
        self.claims.append(claim)
        return claim

    def damage(self, item: Item, extent: str) -> Claim:
        percent = count(extent.removesuffix("%"), "damage")
        if not extent.endswith("%") or not 1 <= percent <= 100:
            raise Rejected("damage must be from 1% to 100%")
        earlier = sum(1 for claim in self.claims if claim.label == item.name)
        if earlier:
            raise Rejected(f"'{item.name}' has already been claimed for")
        assert self.ended is not None
        value = item.value_on(self.ended)
        amount = rounded(Fraction(value * percent, 100))
        return Claim(item.name, amount, f"{percent}% of {show_money(value)}")

    def numbered_claim(self, text: str) -> Claim:
        self.require(State.ENDED)
        number = count(text, "claim")
        if not 1 <= number <= len(self.claims):
            raise Rejected(f"{self.key} has no claim {number}")
        return self.claims[number - 1]

    def interest(self, day: date) -> Cents:
        if self.protected is None:
            return Cents(0)
        days = (day - self.protected).days
        return rounded(self.deposit * INTEREST_PER_YEAR * days / 365)

    def penalty(self) -> Cents:
        """A deposit never protected, or protected late, costs the landlord."""
        if self.protected is None:
            return self.deposit
        late = self.protected - self.opened > PROTECT_WITHIN
        return Cents(self.deposit // 2 if late else 0)

    def close(self, day: date) -> Settlement:
        self.require(State.ENDED)
        pending = [str(n) for n, c in enumerate(self.claims, start=1) if c.pending]
        if pending:
            raise Rejected(f"claim {', '.join(pending)} still in dispute")
        if not self.claims and day <= self.claim_deadline:
            raise Rejected(f"the landlord may claim until {self.claim_deadline}")
        self.state = State.CLOSED
        return Settlement.of(self, day)


@dataclass(frozen=True, slots=True)
class Settlement:
    interest: Cents
    penalty: Cents
    claimed: Cents
    to_landlord: Cents
    to_tenants: list[tuple[str, Cents]]

    @classmethod
    def of(cls, tenancy: Tenancy, day: date) -> Self:
        interest, penalty = tenancy.interest(day), tenancy.penalty()
        fund = tenancy.deposit + interest
        claimed = sum(claim.due for claim in tenancy.claims)
        landlord = min(claimed, fund)
        balance = Cents(fund - landlord + penalty)
        parts = divide(balance, [t.share for t in tenancy.tenants])
        names = [t.name for t in tenancy.tenants]
        return cls(interest, penalty, Cents(claimed), Cents(landlord),
                   list(zip(names, parts, strict=True)))

    @property
    def shortfall(self) -> Cents:
        return Cents(self.claimed - self.to_landlord)

    def lines(self) -> Iterable[str]:
        yield f"interest {show_money(self.interest)}"
        if self.penalty:
            yield f"penalty on the landlord {show_money(self.penalty)}"
        yield f"landlord receives {show_money(self.to_landlord)}"
        if self.shortfall:
            yield f"landlord may still pursue {show_money(self.shortfall)}"
        for name, amount in self.to_tenants:
            yield f"{name} receives {show_money(amount)}"


class Register:
    def __init__(self, out: TextIO) -> None:
        self.out = out
        self.tenancies: dict[str, Tenancy] = {}
        self.today = date.min

    def say(self, text: str) -> None:
        print(text, file=self.out)

    def read(self, log: Iterable[str]) -> None:
        for number, line in enumerate(log, start=1):
            words = line.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.advance(words[0])
                self.event(words[1:])
            except Rejected as reason:
                self.say(f"line {number} rejected: {reason}")

    def advance(self, text: str) -> None:
        try:
            day = date.fromisoformat(text)
        except ValueError:
            raise Rejected(f"bad date '{text}'") from None
        if day < self.today:
            raise Rejected(f"{day} comes before {self.today}")
        self.today = day

    def __getitem__(self, key: str) -> Tenancy:
        try:
            return self.tenancies[key]
        except KeyError:
            raise Rejected(f"no tenancy {key}") from None

    def event(self, words: list[str]) -> None:
        day = self.today
        match words:
            case ["open", key, "rent", rent, "deposit", deposit, "tenants", *names] if names:
                self.open(key, money(rent), money(deposit), names)
            case ["protect", key]:
                in_time = self[key].protect(day)
                self.say(f"{key}: protected {'in time' if in_time else 'LATE'}")
            case ["inventory", key, name, "cost", cost, "life", life, "age", age]:
                item = Item(name, money(cost), count(life, "life"), count(age, "age"), day)
                self[key].add_item(item)
            case ["end", key]:
                self[key].end(day)
                self.say(f"{key}: ended, claims until {self[key].claim_deadline}")
            case ["claim", key, subject, extent]:
                claim = self[key].claim(day, subject, extent)
                self.say(f"{key}: claim {len(self[key].claims)}: {claim}")
            case ["dispute", key, number, *reason] if reason:
                claim = self[key].numbered_claim(number)
                if claim.dispute is not None:
                    raise Rejected(f"claim {number} was disputed before")
                claim.dispute = " ".join(reason)
            case ["rule", key, number, amount]:
                self.adjudicate(self[key].numbered_claim(number), money(amount))
            case ["close", key]:
                settlement = self[key].close(day)
                self.say(f"{key}: closed on {day}")
                for line in settlement.lines():
                    self.say(f"    {line}")
            case ["show", key]:
                self.show(self[key])
            case ["list"]:
                self.overview()
            case []:
                raise Rejected("a date without an event")
            case [verb, *_]:
                raise Rejected(f"cannot make sense of '{verb}' event")

    def open(self, key: str, rent: Cents, deposit: Cents, names: list[str]) -> None:
        if key in self.tenancies:
            raise Rejected(f"{key} already exists")
        limit = Tenancy.largest_deposit(rent)
        if deposit > limit:
            raise Rejected(f"deposit exceeds {WEEKS_OF_RENT} weeks' rent of {show_money(limit)}")
        tenants = sorted(map(Tenant.parse, names), key=lambda t: t.name)
        if any(a.name == b.name for a, b in pairwise(tenants)):
            raise Rejected("a tenant is named twice")
        self.tenancies[key] = Tenancy(key, self.today, rent, deposit, tenants)
        self.say(f"{key}: deposit {show_money(deposit)} held, "
                 f"protect by {self.today + PROTECT_WITHIN}")

    def adjudicate(self, claim: Claim, amount: Cents) -> None:
        if not claim.pending:
            raise Rejected("that claim is not in dispute")
        if amount > claim.amount:
            raise Rejected(f"cannot allow more than {show_money(claim.amount)}")
        claim.allowed = amount

    def show(self, tenancy: Tenancy) -> None:
        names = ", ".join(t.name for t in tenancy.tenants)
        self.say(f"{tenancy.key}: {names}; {tenancy.state}; "
                 f"deposit {show_money(tenancy.deposit)}")
        for item in tenancy.items.values():
            now = show_money(item.value_on(tenancy.ended or self.today))
            self.say(f"    {item.name} worth {now} of {show_money(item.cost)}")
        for number, claim in enumerate(tenancy.claims, start=1):
            self.say(f"    {number}. {claim}")

    def overview(self) -> None:
        for state in State:
            group = [t for t in self.tenancies.values() if t.state is state]
            if group:
                held = "" if state is State.CLOSED else show_money(sum(t.deposit for t in group))
                keys = " ".join(t.key for t in group)
                self.say(f"{state:<10}{held:>10}  {keys}")
        for tenancy in self.tenancies.values():
            overdue = self.today - tenancy.opened > PROTECT_WITHIN
            if tenancy.state is State.HELD and overdue:
                self.say(f"warning: {tenancy.key} is overdue for protection")


if __name__ == "__main__":
    Register(sys.stdout).read(sys.stdin)
