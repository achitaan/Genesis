"""Parking penalty office: issue notices, take payments and decide appeals.

Commands are read from standard input, one per line.  Words may be quoted.

    offence CODE AMOUNT DESCRIPTION [nodiscount]
    issue NOTICE PLATE CODE DATE
    pay NOTICE AMOUNT DATE
    appeal NOTICE DATE REASON
    decide NOTICE DATE accept|reject|reduce [AMOUNT]
    show NOTICE DATE
    plate PLATE DATE
    tow DATE
    report DATE

The price of a notice depends on its age, not counting days under appeal:
half price for 14 days, full price until day 28, then half as much again,
and from day 56 a registration fee is added as well.
"""

from __future__ import annotations

import re
import shlex
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from enum import Enum

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
PLATE_PATTERN = re.compile(r"[A-Z0-9]{2,8}")


class OfficeError(Exception):
    """A command that the office has to turn down."""


class Stage(Enum):
    DISCOUNT = "discount period"
    FULL = "full charge"
    SURCHARGE = "surcharged"
    DEBT = "registered debt"


class Verdict(Enum):
    ACCEPT = "accept"
    REJECT = "reject"
    REDUCE = "reduce"


@dataclass(frozen=True)
class Schedule:
    discount_days: int = 14
    full_days: int = 28
    debt_days: int = 56
    discount: Decimal = Decimal("0.50")
    surcharge: Decimal = Decimal("1.50")
    registration_fee: Decimal = Decimal("9.00")

    def stage(self, age: int) -> Stage:
        if age <= self.discount_days:
            return Stage.DISCOUNT
        if age <= self.full_days:
            return Stage.FULL
        if age < self.debt_days:
            return Stage.SURCHARGE
        return Stage.DEBT

    def price(self, base: Decimal, stage: Stage, discountable: bool) -> Decimal:
        match stage:
            case Stage.DISCOUNT if discountable:
                amount = base * self.discount
            case Stage.SURCHARGE:
                amount = base * self.surcharge
            case Stage.DEBT:
                amount = base * self.surcharge + self.registration_fee
            case _:
                amount = base
        return amount.quantize(CENT, ROUND_HALF_UP)


@dataclass(frozen=True)
class Offence:
    code: str
    amount: Decimal
    description: str
    discountable: bool = True


@dataclass(frozen=True)
class Payment:
    amount: Decimal
    paid_on: date


@dataclass
class Appeal:
    lodged: date
    reason: str
    decided: date | None = None
    verdict: Verdict | None = None

    @property
    def is_open(self) -> bool:
        return self.decided is None

    def frozen_days(self, on: date) -> int:
        """Days for which this appeal had stopped the clock by the given day."""
        end = on if self.decided is None else min(on, self.decided)
        return max(0, (end - self.lodged).days)


@dataclass
class Notice:
    number: str
    plate: str
    offence: Offence
    issued: date
    base: Decimal
    payments: list[Payment] = field(default_factory=list)
    appeal: Appeal | None = None
    cancelled: bool = False
    settled_on: date | None = None

    def age(self, on: date) -> int:
        days = (on - self.issued).days
        return days - self.appeal.frozen_days(on) if self.appeal else days

    @property
    def paid(self) -> Decimal:
        return sum((p.amount for p in self.payments), ZERO)

    @property
    def closed(self) -> bool:
        return self.cancelled or self.settled_on is not None

    @property
    def last_event(self) -> date:
        days = [self.issued, *(p.paid_on for p in self.payments)]
        if self.appeal:
            days.append(self.appeal.decided or self.appeal.lodged)
        return max(days)

    def require_open(self) -> None:
        if self.cancelled:
            raise OfficeError(f"notice {self.number} was cancelled")
        if self.settled_on:
            raise OfficeError(f"notice {self.number} was settled on {self.settled_on}")

    def require_not_before(self, day: date) -> None:
        if day < self.last_event:
            raise OfficeError(f"{day} is before the last event on {self.last_event}")


class Office:
    """Holds every notice and applies the fine schedule to it."""

    TOW_THRESHOLD = 3

    def __init__(self, schedule: Schedule) -> None:
        self.schedule = schedule
        self.offences: dict[str, Offence] = {}
        self.notices: dict[str, Notice] = {}

    def add_offence(self, offence: Offence) -> None:
        if offence.code in self.offences:
            raise OfficeError(f"offence {offence.code} already exists")
        self.offences[offence.code] = offence

    def issue(self, number: str, plate: str, code: str, day: date) -> Notice:
        if number in self.notices:
            raise OfficeError(f"notice {number} already exists")
        if not PLATE_PATTERN.fullmatch(plate):
            raise OfficeError(f"bad number plate {plate!r}")
        offence = self.offences.get(code)
        if offence is None:
            raise OfficeError(f"unknown offence {code}")
        for other in self.notices.values():
            if (other.plate, other.offence.code, other.issued) == (plate, code, day):
                raise OfficeError(f"same offence already on notice {other.number}")
        notice = Notice(number, plate, offence, day, offence.amount)
        self.notices[number] = notice
        return notice

    def find(self, number: str) -> Notice:
        try:
            return self.notices[number]
        except KeyError:
            raise OfficeError(f"unknown notice {number}") from None

    def stage(self, notice: Notice, on: date) -> Stage:
        return self.schedule.stage(notice.age(on))

    def owing(self, notice: Notice, on: date) -> Decimal:
        if notice.closed:
            return ZERO
        price = self.schedule.price(
            notice.base, self.stage(notice, on), notice.offence.discountable
        )
        return max(ZERO, price - notice.paid)

    def pay(self, number: str, amount: Decimal, day: date) -> tuple[Decimal, Decimal]:
        """Record a payment; return what is left to pay and any refund due."""
        notice = self.find(number)
        notice.require_open()
        notice.require_not_before(day)
        if notice.appeal and notice.appeal.is_open:
            raise OfficeError(f"notice {number} is under appeal")
        owing = self.owing(notice, day)
        accepted = min(amount, owing)
        notice.payments.append(Payment(accepted, day))
        if accepted == owing:
            notice.settled_on = day
        return owing - accepted, amount - accepted

    def lodge_appeal(self, number: str, day: date, reason: str) -> None:
        notice = self.find(number)
        notice.require_open()
        notice.require_not_before(day)
        if notice.appeal:
            raise OfficeError(f"notice {number} has already been appealed")
        if self.stage(notice, day) in (Stage.SURCHARGE, Stage.DEBT):
            raise OfficeError(f"too late to appeal, day {notice.age(day)}")
        notice.appeal = Appeal(day, reason)

    def decide(
        self, number: str, day: date, verdict: Verdict, amount: Decimal | None
    ) -> Notice:
        notice = self.find(number)
        appeal = notice.appeal
        if appeal is None or not appeal.is_open:
            raise OfficeError(f"notice {number} has no open appeal")
        notice.require_not_before(day)
        if verdict is Verdict.REDUCE:
            if amount is None:
                raise OfficeError("reduce needs an amount")
            if amount >= notice.base:
                raise OfficeError(f"{amount} is no reduction of {notice.base}")
            notice.base = amount
        elif amount is not None:
            raise OfficeError(f"{verdict.value} takes no amount")
        appeal.decided, appeal.verdict = day, verdict
        notice.cancelled = verdict is Verdict.ACCEPT
        if not notice.cancelled and self.owing(notice, day) == 0:
            notice.settled_on = day
        return notice

    def tow_list(self, on: date) -> dict[str, list[Notice]]:
        """Vehicles with several notices beyond the full charge period."""
        overdue: defaultdict[str, list[Notice]] = defaultdict(list)
        for notice in self.notices.values():
            late = self.stage(notice, on) in (Stage.SURCHARGE, Stage.DEBT)
            contested = notice.appeal is not None and notice.appeal.is_open
            if late and not contested and not notice.closed:
                overdue[notice.plate].append(notice)
        return {p: n for p, n in sorted(overdue.items()) if len(n) >= self.TOW_THRESHOLD}


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise OfficeError(f"bad date {text!r}") from None


def parse_money(text: str) -> Decimal:
    try:
        value = Decimal(text)
        amount = value.quantize(CENT)
    except InvalidOperation:
        raise OfficeError(f"bad amount {text!r}") from None
    if not value.is_finite() or value <= 0 or value != amount:
        raise OfficeError(f"bad amount {text!r}")
    return amount


class Desk:
    """Translates command lines into calls on the office and prints replies."""

    def __init__(self, office: Office) -> None:
        self.office = office
        self.commands: dict[str, tuple[Callable[..., None], range]] = {
            "offence": (self.offence, range(3, 5)),
            "issue": (self.issue, range(4, 5)),
            "pay": (self.pay, range(3, 4)),
            "appeal": (self.appeal, range(3, 4)),
            "decide": (self.decide, range(3, 5)),
            "show": (self.show, range(2, 3)),
            "plate": (self.plate, range(2, 3)),
            "tow": (self.tow, range(1, 2)),
            "report": (self.report, range(1, 2)),
        }

    def run(self, lines: Iterable[str]) -> None:
        for number, line in enumerate(lines, start=1):
            try:
                words = shlex.split(line, comments=True)
                if words:
                    self.dispatch(*words)
            except (OfficeError, ValueError) as problem:
                print(f"line {number}: {problem}")

    def dispatch(self, name: str, *args: str) -> None:
        if name not in self.commands:
            raise OfficeError(f"unknown command {name}")
        handler, arity = self.commands[name]
        if len(args) not in arity:
            raise OfficeError(f"wrong number of arguments for {name}")
        handler(*args)

    def offence(self, code: str, amount: str, text: str, flag: str = "") -> None:
        if flag not in ("", "nodiscount"):
            raise OfficeError(f"unknown option {flag}")
        self.office.add_offence(Offence(code, parse_money(amount), text, not flag))

    def issue(self, number: str, plate: str, code: str, day: str) -> None:
        notice = self.office.issue(number, plate.upper(), code, parse_date(day))
        last = notice.issued + timedelta(days=self.office.schedule.discount_days)
        owing = self.office.owing(notice, notice.issued)
        print(f"{number}: {notice.plate} {notice.offence.description}, "
              f"pay {owing} by {last}")

    def pay(self, number: str, amount: str, day: str) -> None:
        left, refund = self.office.pay(number, parse_money(amount), parse_date(day))
        outcome = f"{left} left to pay" if left else "settled"
        if refund:
            outcome += f", refund {refund}"
        print(f"{number}: {outcome}")

    def appeal(self, number: str, day: str, reason: str) -> None:
        self.office.lodge_appeal(number, parse_date(day), reason)
        print(f"{number}: appeal lodged, clock stopped")

    def decide(self, number: str, day: str, word: str, amount: str = "") -> None:
        try:
            verdict = Verdict(word)
        except ValueError:
            raise OfficeError(f"unknown verdict {word}") from None
        when = parse_date(day)
        notice = self.office.decide(
            number, when, verdict, parse_money(amount) if amount else None
        )
        if notice.cancelled:
            refund = f", refund {notice.paid}" if notice.paid else ""
            print(f"{number}: appeal accepted, notice cancelled{refund}")
        else:
            outcome = {
                Verdict.REJECT: "appeal rejected",
                Verdict.REDUCE: f"charge reduced to {notice.base}",
            }[verdict]
            print(f"{number}: {outcome}, {self.office.owing(notice, when)} to pay")

    def show(self, number: str, day: str) -> None:
        notice, when = self.office.find(number), parse_date(day)
        if when < notice.last_event:
            raise OfficeError(f"notice {number} has events after {when}")
        print(f"notice {number} on {when}")
        print(f"  vehicle  {notice.plate}")
        print(f"  offence  {notice.offence.code} {notice.offence.description}")
        for payment in notice.payments:
            print(f"  payment  {payment.amount} on {payment.paid_on}")
        if notice.appeal:
            verdict = notice.appeal.verdict
            outcome = verdict.value if verdict else "open"
            print(f"  appeal   {notice.appeal.reason} ({outcome})")
        print(f"  state    {self.describe(notice, when)}")

    def describe(self, notice: Notice, when: date) -> str:
        if notice.cancelled:
            return "cancelled"
        if notice.settled_on:
            return f"settled {notice.settled_on}"
        stage = self.office.stage(notice, when).value
        return f"{stage}, day {notice.age(when)}, owing {self.office.owing(notice, when)}"

    def plate(self, plate: str, day: str) -> None:
        when = parse_date(day)
        mine = [n for n in self.office.notices.values()
                if n.plate == plate.upper() and n.issued <= when]
        if not mine:
            print(f"{plate.upper()}: no notices")
            return
        for notice in sorted(mine, key=lambda n: (n.issued, n.number)):
            print(f"  {notice.number:<6} {notice.issued} {self.describe(notice, when)}")
        total = sum((self.office.owing(n, when) for n in mine), ZERO)
        print(f"{plate.upper()}: {len(mine)} notices, owing {total}")

    def tow(self, day: str) -> None:
        when = parse_date(day)
        vehicles = self.office.tow_list(when)
        print(f"tow list {when}: {len(vehicles) or 'empty'}")
        for plate, notices in vehicles.items():
            total = sum(self.office.owing(n, when) for n in notices)
            print(f"  {plate} {total} on {', '.join(n.number for n in notices)}")

    def report(self, day: str) -> None:
        when = parse_date(day)
        notices = [n for n in self.office.notices.values() if n.issued <= when]
        counts = Counter(
            "cancelled" if n.cancelled
            else "settled" if n.settled_on
            else self.office.stage(n, when).value
            for n in notices
        )
        print(f"report {when}")
        for state, count in counts.most_common():
            print(f"  {state:<16}{count:>4}")
        received = sum((n.paid for n in notices if not n.cancelled), ZERO)
        owing = sum((self.office.owing(n, when) for n in notices), ZERO)
        print(f"  {'received':<16}{received:>10}")
        print(f"  {'outstanding':<16}{owing:>10}")


if __name__ == "__main__":
    Desk(Office(Schedule())).run(sys.stdin)
