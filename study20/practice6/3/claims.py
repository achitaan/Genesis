"""Adjudicate health insurance claims against simple policy rules.

Input is one JSON object per line. Each has a "type" of "plan", "member"
or "claim". Claims are processed in the order given, and every claim moves
the member's deductible and out-of-pocket accumulators.
"""

from __future__ import annotations

import json
import sys
from abc import ABC, abstractmethod
from collections import defaultdict
from dataclasses import asdict, dataclass, field, replace
from datetime import date
from decimal import ROUND_HALF_EVEN, Decimal
from typing import Any, ClassVar

ZERO = Decimal("0")
CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("10000000")


class InputError(Exception):
    """The record itself cannot be used (as opposed to a denied claim)."""


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_EVEN)


def require(record: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    if key not in record:
        raise InputError(f"missing field '{key}'")
    value = record[key]
    if isinstance(value, bool) or not isinstance(value, kind):
        raise InputError(f"field '{key}' has the wrong type")
    return value


def amount_field(record: dict[str, Any], key: str) -> Decimal:
    value = Decimal(require(record, key, (int, Decimal)))
    if not ZERO <= value <= MAX_AMOUNT:
        raise InputError(f"field '{key}' must be between 0 and {MAX_AMOUNT}")
    return cents(value)


def date_field(record: dict[str, Any], key: str) -> date:
    text = require(record, key, str)
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise InputError(f"field '{key}' is not a date: {text!r}") from None


@dataclass(frozen=True)
class Plan:
    code: str
    deductible: Decimal
    coinsurance: Decimal          # share the member pays after the deductible
    out_of_pocket_max: Decimal
    copays: dict[str, Decimal]    # service -> flat fee, deductible not applied
    visit_limits: dict[str, int]
    excluded: frozenset[str]
    needs_approval: frozenset[str]


@dataclass(frozen=True)
class Member:
    ident: str
    name: str
    plan: Plan
    start: date
    end: date | None = None


@dataclass(frozen=True)
class Claim:
    ident: str
    member: str
    service: str
    day: date
    billed: Decimal
    allowed: Decimal
    approval: str | None = None


@dataclass
class Accumulator:
    deductible: Decimal = ZERO
    out_of_pocket: Decimal = ZERO
    visits: defaultdict[str, int] = field(default_factory=lambda: defaultdict(int))


@dataclass
class Decision:
    claim: Claim
    insurer: Decimal = ZERO
    patient: Decimal = ZERO
    reason: str = ""
    notes: list[str] = field(default_factory=list)

    @property
    def denied(self) -> bool:
        return bool(self.reason)


class Rule(ABC):
    """A reason to refuse a claim. Rules register themselves in order."""

    registry: ClassVar[list[Rule]] = []

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        Rule.registry.append(cls())

    @abstractmethod
    def check(self, claim: Claim, member: Member, acc: Accumulator,
              seen: set[tuple[str, str, date, Decimal]]) -> str | None: ...


class Coverage(Rule):
    def check(self, claim, member, acc, seen):
        if claim.day < member.start:
            return "service before coverage began"
        if member.end is not None and claim.day > member.end:
            return "coverage had ended"
        return None


class Duplicate(Rule):
    def check(self, claim, member, acc, seen):
        key = (claim.member, claim.service, claim.day, claim.billed)
        return "duplicate of an earlier claim" if key in seen else None


class Exclusion(Rule):
    def check(self, claim, member, acc, seen):
        if claim.service in member.plan.excluded:
            return f"{claim.service} is not covered by plan {member.plan.code}"
        return None


class Authorisation(Rule):
    def check(self, claim, member, acc, seen):
        if claim.service in member.plan.needs_approval and not claim.approval:
            return "prior approval required"
        return None


class VisitLimit(Rule):
    def check(self, claim, member, acc, seen):
        limit = member.plan.visit_limits.get(claim.service)
        if limit is not None and acc.visits[f"{claim.day.year}:{claim.service}"] >= limit:
            return f"annual limit of {limit} {claim.service} visits reached"
        return None


class Adjudicator:
    def __init__(self) -> None:
        self.plans: dict[str, Plan] = {}
        self.members: dict[str, Member] = {}
        self.claim_ids: set[str] = set()
        self.accumulators: defaultdict[tuple[str, int], Accumulator] = defaultdict(Accumulator)
        self.seen: set[tuple[str, str, date, Decimal]] = set()
        self.decisions: list[Decision] = []

    def add_plan(self, rec: dict[str, Any]) -> None:
        code = require(rec, "code", str)
        share = Decimal(require(rec, "coinsurance", (int, Decimal)))
        if not ZERO <= share <= 1:
            raise InputError("coinsurance must lie between 0 and 1")
        for key in ("excluded", "needs_approval"):
            names = rec.get(key, [])
            if not isinstance(names, list) or not all(isinstance(n, str) for n in names):
                raise InputError(f"{key} must be a list of service names")
        copays = rec.get("copays", {})
        limits = rec.get("visit_limits", {})
        if not isinstance(copays, dict) or not isinstance(limits, dict):
            raise InputError("copays and visit_limits must be objects")
        if any(type(n) is not int or n < 0 for n in limits.values()):
            raise InputError("visit limits must be whole numbers")
        self.plans[code] = Plan(
            code=code,
            deductible=amount_field(rec, "deductible"),
            coinsurance=share,
            out_of_pocket_max=amount_field(rec, "oop_max"),
            copays={k: amount_field(copays, k) for k in copays},
            visit_limits=dict(limits),
            excluded=frozenset(rec.get("excluded", ())),
            needs_approval=frozenset(rec.get("needs_approval", ())),
        )

    def add_member(self, rec: dict[str, Any]) -> None:
        ident = require(rec, "id", str)
        plan_code = require(rec, "plan", str)
        if plan_code not in self.plans:
            raise InputError(f"member {ident} names unknown plan {plan_code}")
        member = Member(ident, require(rec, "name", str), self.plans[plan_code],
                        date_field(rec, "start"))
        if "end" in rec:
            member = replace(member, end=date_field(rec, "end"))
            if member.end < member.start:
                raise InputError(f"member {ident}: coverage ends before it starts")
        self.members[ident] = member

    def add_claim(self, rec: dict[str, Any]) -> None:
        claim = Claim(
            ident=require(rec, "id", str),
            member=require(rec, "member", str),
            service=require(rec, "service", str),
            day=date_field(rec, "date"),
            billed=amount_field(rec, "billed"),
            allowed=amount_field(rec, "allowed") if "allowed" in rec
            else amount_field(rec, "billed"),
            approval=rec.get("approval"),
        )
        if claim.ident in self.claim_ids:
            raise InputError(f"claim id {claim.ident} already used")
        if claim.member not in self.members:
            raise InputError(f"claim {claim.ident}: unknown member {claim.member}")
        self.claim_ids.add(claim.ident)
        self.decisions.append(self.decide(claim))

    def decide(self, claim: Claim) -> Decision:
        member = self.members[claim.member]
        acc = self.accumulators[claim.member, claim.day.year]
        decision = Decision(claim)
        for rule in Rule.registry:
            if reason := rule.check(claim, member, acc, self.seen):
                decision.reason = reason
                decision.patient = claim.billed
                return decision
        self.seen.add((claim.member, claim.service, claim.day, claim.billed))
        acc.visits[f"{claim.day.year}:{claim.service}"] += 1
        self.price(decision, member.plan, acc)
        return decision

    def price(self, decision: Decision, plan: Plan, acc: Accumulator) -> None:
        claim = decision.claim
        allowed = min(claim.allowed, claim.billed)
        if allowed < claim.billed:
            decision.notes.append(f"network discount {claim.billed - allowed}")
        if claim.service in plan.copays:
            owed = min(plan.copays[claim.service], allowed)
            decision.notes.append("copay")
        else:
            to_deductible = min(allowed, max(ZERO, plan.deductible - acc.deductible))
            acc.deductible += to_deductible
            owed = to_deductible + cents((allowed - to_deductible) * plan.coinsurance)
            if to_deductible:
                decision.notes.append(f"deductible {to_deductible}")
        room = cents(max(ZERO, plan.out_of_pocket_max - acc.out_of_pocket))
        if owed > room:
            owed = room
            decision.notes.append("out-of-pocket maximum reached")
        acc.out_of_pocket += owed
        decision.patient = owed
        decision.insurer = allowed - owed

    def feed(self, line: str) -> None:
        try:
            record = json.loads(line, parse_float=Decimal)
        except json.JSONDecodeError as err:
            raise InputError(f"not valid JSON ({err.msg})") from None
        if not isinstance(record, dict):
            raise InputError("record must be an object")
        match record.get("type"):
            case "plan":
                self.add_plan(record)
            case "member":
                self.add_member(record)
            case "claim":
                self.add_claim(record)
            case other:
                raise InputError(f"unknown record type {other!r}")


def statement(adj: Adjudicator) -> str:
    out = []
    for d in adj.decisions:
        c = d.claim
        head = f"{c.ident:<5} {c.day} {adj.members[c.member].name:<12} {c.service:<10} {c.billed:>9}"
        if d.denied:
            out.append(f"{head}  DENIED: {d.reason}")
        else:
            extra = f"  ({'; '.join(d.notes)})" if d.notes else ""
            out.append(f"{head}  plan {d.insurer:>8}  you {d.patient:>8}{extra}")
    out.append("")
    for (ident, year), acc in sorted(adj.accumulators.items()):
        plan = adj.members[ident].plan
        out.append(f"{adj.members[ident].name} {year}: deductible {cents(acc.deductible)}/"
                   f"{plan.deductible}, out of pocket {cents(acc.out_of_pocket)}/"
                   f"{plan.out_of_pocket_max}")
    paid = sum((d.insurer for d in adj.decisions), ZERO)
    denied = [d for d in adj.decisions if d.denied]
    out.append(f"Insurer pays {cents(paid)}; {len(denied)} of {len(adj.decisions)} claims denied")
    if denied:
        largest = max(denied, key=lambda d: d.claim.billed)
        fields = asdict(largest.claim)
        out.append(f"Largest denial: {fields['ident']} for {fields['billed']}")
    return "\n".join(out)


def main() -> None:
    adj = Adjudicator()
    for number, line in enumerate(sys.stdin, 1):
        if not line.strip() or line.lstrip().startswith("//"):
            continue
        try:
            adj.feed(line)
        except InputError as err:
            print(f"rejected line {number}: {err}")
    print(statement(adj))


if __name__ == "__main__":
    main()
