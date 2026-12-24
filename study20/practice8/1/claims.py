"""Process a journal of household insurance claims.

Every journal line is parsed into an event dataclass; applying the events
moves claims through their life cycle. Amounts are kept in whole cents.
"""

import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum, Flag, auto


class ClaimError(Exception):
    """An event that cannot be parsed or applied."""


class Peril(Enum):
    FIRE = "fire"
    WATER = "water"
    THEFT = "theft"
    STORM = "storm"

    @property
    def needs_police_report(self):
        return self is Peril.THEFT


class Status(Enum):
    OPEN = auto()
    ASSESSED = auto()
    APPROVED = auto()
    REJECTED = auto()
    PAID = auto()

    @property
    def is_final(self):
        return self in (Status.REJECTED, Status.PAID)


class Evidence(Flag):
    NONE = 0
    PHOTOS = auto()
    RECEIPTS = auto()
    POLICE = auto()


@dataclass(frozen=True, order=True)
class Money:
    cents: int = 0

    @classmethod
    def parse(cls, text):
        whole, _, fraction = text.partition(".")
        if not whole.isdigit() or (fraction and not fraction.isdigit()):
            raise ClaimError(f"bad amount {text!r}")
        if len(fraction) > 2:
            raise ClaimError(f"too many decimals in {text!r}")
        return cls(int(whole) * 100 + int(fraction.ljust(2, "0")))

    def __add__(self, other):
        return Money(self.cents + other.cents)

    def __sub__(self, other):
        return Money(self.cents - other.cents)

    def percent(self, rate):
        """Return rate percent of this amount, rounding half cents up."""
        return Money((self.cents * rate + 50) // 100)

    def __str__(self):
        return f"{self.cents // 100:,}.{self.cents % 100:02d}"


@dataclass(frozen=True)
class Policy:
    number: str
    holder: str
    cover: Money
    excess: Money
    perils: frozenset

    def covers(self, peril):
        return peril in self.perils


@dataclass(frozen=True)
class ClaimOpened:
    claim: str
    policy: str
    peril: Peril
    amount: Money


@dataclass(frozen=True)
class EvidenceAdded:
    claim: str
    evidence: Evidence


@dataclass(frozen=True)
class ClaimAssessed:
    claim: str
    amount: Money
    depreciation: int = 0


@dataclass(frozen=True)
class ClaimDecided:
    claim: str


@dataclass(frozen=True)
class ClaimPaid:
    claim: str


@dataclass
class Claim:
    number: str
    policy: Policy
    peril: Peril
    claimed: Money
    status: Status = Status.OPEN
    evidence: Evidence = Evidence.NONE
    assessed: Money = Money()
    payout: Money = Money()
    notes: list = field(default_factory=list)

    @property
    def missing_evidence(self):
        required = Evidence.PHOTOS
        if self.peril.needs_police_report:
            required |= Evidence.POLICE
        if self.claimed > Money(100_000):
            required |= Evidence.RECEIPTS
        return required & ~self.evidence

    def move_to(self, status, *expected_from):
        if self.status not in expected_from:
            raise ClaimError(
                f"{self.number} is {self.status.name.lower()}, "
                f"cannot become {status.name.lower()}"
            )
        self.status = status


def parse_enum(kind, text):
    try:
        return kind(text)
    except ValueError:
        raise ClaimError(f"unknown {kind.__name__.lower()} {text!r}") from None


def parse_evidence(words):
    evidence = Evidence.NONE
    for word in words:
        try:
            evidence |= Evidence[word.upper()]
        except KeyError:
            raise ClaimError(f"unknown evidence {word!r}") from None
    return evidence


def parse_percentage(text):
    if not text.endswith("%") or not text[:-1].isdigit() or int(text[:-1]) > 100:
        raise ClaimError(f"bad percentage {text!r}")
    return int(text[:-1])


def parse_line(line):
    """Turn a journal line into a Policy or an event."""
    match line.split():
        case ["policy", number, holder, cover, excess, *perils] if perils:
            return Policy(
                number,
                holder,
                Money.parse(cover),
                Money.parse(excess),
                frozenset(parse_enum(Peril, word) for word in perils),
            )
        case ["open", claim, policy, peril, amount]:
            return ClaimOpened(
                claim, policy, parse_enum(Peril, peril), Money.parse(amount)
            )
        case ["evidence", claim, *words] if words:
            return EvidenceAdded(claim, parse_evidence(words))
        case ["assess", claim, amount]:
            return ClaimAssessed(claim, Money.parse(amount))
        case ["assess", claim, amount, "less", rate]:
            return ClaimAssessed(claim, Money.parse(amount), parse_percentage(rate))
        case ["decide", claim]:
            return ClaimDecided(claim)
        case ["pay", claim]:
            return ClaimPaid(claim)
        case [verb, *_]:
            raise ClaimError(f"cannot understand {verb!r} line")


class Office:
    """Holds policies and claims and applies events to them."""

    def __init__(self):
        self.policies = {}
        self.claims = {}

    def find_claim(self, number):
        if number not in self.claims:
            raise ClaimError(f"no claim {number}")
        return self.claims[number]

    def apply(self, event):
        """Apply one event and return a description of what happened."""
        match event:
            case Policy(number=number, holder=holder):
                known = number in self.policies
                self.policies[number] = event
                return f"policy {number} for {holder} {'updated' if known else 'added'}"
            case ClaimOpened():
                return self.open_claim(event)
            case EvidenceAdded(claim=number, evidence=evidence):
                claim = self.find_claim(number)
                if claim.status.is_final:
                    raise ClaimError(f"{number} is closed")
                claim.evidence |= evidence
                missing = claim.missing_evidence
                return f"{number} still needs: {describe_evidence(missing)}"
            case ClaimAssessed(claim=number, amount=amount, depreciation=rate):
                claim = self.find_claim(number)
                claim.move_to(Status.ASSESSED, Status.OPEN, Status.ASSESSED)
                claim.assessed = amount - amount.percent(rate)
                if claim.assessed > claim.claimed:
                    claim.assessed = claim.claimed
                    claim.notes.append("assessment capped at claimed amount")
                return f"{number} assessed at {claim.assessed}"
            case ClaimDecided(claim=number):
                return self.decide(self.find_claim(number))
            case ClaimPaid(claim=number):
                return self.pay(self.find_claim(number))

    def open_claim(self, event):
        if event.claim in self.claims:
            raise ClaimError(f"claim {event.claim} already exists")
        policy = self.policies.get(event.policy)
        if policy is None:
            raise ClaimError(f"no policy {event.policy}")
        claim = Claim(event.claim, policy, event.peril, event.amount)
        self.claims[event.claim] = claim
        return f"{claim.number} opened for {policy.holder}: {claim.peril.value}"

    def decide(self, claim):
        if claim.status is Status.ASSESSED and claim.missing_evidence:
            missing = describe_evidence(claim.missing_evidence)
            raise ClaimError(f"{claim.number} lacks {missing}")
        reason = self.rejection_reason(claim)
        if reason:
            claim.move_to(Status.REJECTED, Status.ASSESSED)
            claim.notes.append(reason)
            return f"{claim.number} rejected: {reason}"
        claim.move_to(Status.APPROVED, Status.ASSESSED)
        claim.payout = min(claim.assessed - claim.policy.excess, claim.policy.cover)
        return f"{claim.number} approved for {claim.payout}"

    @staticmethod
    def rejection_reason(claim):
        if not claim.policy.covers(claim.peril):
            return f"{claim.peril.value} is not covered"
        if claim.assessed <= claim.policy.excess:
            return "loss is within the excess"
        return None

    def pay(self, claim):
        """Pay a claim and take the payout off the remaining cover."""
        policy = self.policies[claim.policy.number]
        if claim.status is Status.APPROVED and claim.payout > policy.cover:
            claim.payout = policy.cover
            claim.notes.append("payout limited by remaining cover")
        claim.move_to(Status.PAID, Status.APPROVED)
        remaining = policy.cover - claim.payout
        self.policies[policy.number] = replace(policy, cover=remaining)
        return f"{claim.number} paid {claim.payout}, cover left {remaining}"


def describe_evidence(evidence):
    names = [member.name.lower() for member in Evidence if member in evidence and member]
    return ", ".join(names) or "nothing"


def print_report(office):
    print("== claims ==")
    for number, claim in sorted(office.claims.items()):
        print(
            f"{number:<5} {claim.policy.holder:<8} {claim.status.name:<9}"
            f"{claim.claimed!s:>12}{claim.payout!s:>12}"
        )
        for note in claim.notes:
            print(f"      note: {note}")
    counts = Counter(claim.status for claim in office.claims.values())
    print(", ".join(f"{status.name.lower()} {counts[status]}" for status in Status))
    paid = (c.payout for c in office.claims.values() if c.status is Status.PAID)
    print(f"total paid {sum(paid, Money())}")


def main():
    office = Office()
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        if not line.strip() or line.startswith("#"):
            continue
        try:
            print(office.apply(parse_line(line)))
        except ClaimError as error:
            print(f"line {number}: {error}")
    print_report(office)


if __name__ == "__main__":
    main()
