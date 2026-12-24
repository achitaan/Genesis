"""Bill a subscription business: trials, plan changes, proration and dunning.

Events, one per line, in date order:

    plan NAME MONTHLY_PRICE [annual=PRICE] [trial=DAYS] [seats=N]
    DATE signup CUSTOMER PLAN [annual] [seats=N] [coupon=PERCENTxMONTHS]
    DATE change CUSTOMER PLAN
    DATE seats CUSTOMER N
    DATE cancel CUSTOMER [now]
    DATE fail CUSTOMER          (the next charge is declined)
    DATE pay CUSTOMER           (retry whatever is outstanding)
    end DATE
"""

from __future__ import annotations

import calendar
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import date, timedelta
from enum import Enum, auto
from fractions import Fraction
from itertools import chain

GRACE_DAYS = 14


class BillingError(Exception):
    pass


class State(Enum):
    TRIAL = auto()
    ACTIVE = auto()
    PAST_DUE = auto()
    CANCELLED = auto()


def add_months(anchor: date, months: int) -> date:
    """Same day of month where possible: 31 Jan + 1 month is the end of February."""
    year, month = divmod(anchor.year * 12 + anchor.month - 1 + months, 12)
    month += 1
    return date(year, month, min(anchor.day, calendar.monthrange(year, month)[1]))


def to_cents(text: str) -> int:
    if not (m := re.fullmatch(r"(\d{1,7})(?:\.(\d\d))?", text)):
        raise BillingError(f"bad price {text!r}")
    return int(m[1]) * 100 + int(m[2] or 0)


def fmt(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    return f"{sign}{abs(cents) // 100}.{abs(cents) % 100:02d}"


@dataclass(frozen=True)
class Plan:
    name: str
    monthly: int
    annual: int | None = None
    trial_days: int = 0
    max_seats: int = 1

    def price(self, annual: bool) -> int:
        if not annual:
            return self.monthly
        if self.annual is None:
            raise BillingError(f"plan {self.name} has no annual option")
        return self.annual


@dataclass
class Subscription:
    customer: str
    plan: Plan
    annual: bool
    seats: int
    anchor: date                  # billing periods are counted from here
    state: State
    periods: int = 0              # full periods already started
    credit: int = 0
    owed: int = 0
    overdue_since: date | None = None
    decline_next: bool = False
    cancel_at_end: bool = False
    discount_percent: int = 0
    discount_left: int = 0
    applied_percent: int = 0      # discount given on the current period
    collected: int = 0

    @property
    def step(self) -> int:
        return 12 if self.annual else 1

    @property
    def period_start(self) -> date:
        return add_months(self.anchor, (self.periods - 1) * self.step)

    @property
    def next_date(self) -> date:
        return add_months(self.anchor, self.periods * self.step)

    def rate(self) -> int:
        return self.plan.price(self.annual) * self.seats

    def unused_fraction(self, today: date) -> Fraction:
        length = (self.next_date - self.period_start).days
        return Fraction((self.next_date - today).days, length)


@dataclass(order=True)
class LedgerLine:
    day: date
    order: int
    customer: str = field(compare=False)
    text: str = field(compare=False)


class Biller:
    def __init__(self) -> None:
        self.plans: dict[str, Plan] = {}
        self.subs: dict[str, Subscription] = {}
        self.ledger: list[LedgerLine] = []
        self.clock = date.min

    def note(self, day: date, customer: str, text: str) -> None:
        self.ledger.append(LedgerLine(day, len(self.ledger), customer, text))

    # ----- money movement -----

    def charge(self, sub: Subscription, amount: int, day: date, what: str) -> None:
        used = min(sub.credit, amount)
        sub.credit -= used
        due = amount - used
        suffix = f" (credit {fmt(used)})" if used else ""
        if due == 0:
            self.note(day, sub.customer, f"{what}: nothing to pay{suffix}")
        elif sub.decline_next or sub.state is State.PAST_DUE:
            sub.decline_next = False
            sub.owed += due
            sub.overdue_since = sub.overdue_since or day
            sub.state = State.PAST_DUE
            self.note(day, sub.customer, f"{what}: {fmt(due)} DECLINED{suffix}")
        else:
            sub.collected += due
            self.note(day, sub.customer, f"{what}: charged {fmt(due)}{suffix}")

    def renew(self, sub: Subscription) -> None:
        day = sub.next_date
        if sub.cancel_at_end:
            self.close(sub, day, "subscription ended")
            return
        if sub.state is State.TRIAL:
            sub.state = State.ACTIVE
        sub.periods += 1
        amount = sub.rate()
        label = f"{sub.plan.name} to {sub.next_date - timedelta(days=1)}"
        sub.applied_percent = 0
        if sub.discount_left > 0:
            sub.applied_percent = sub.discount_percent
            off = amount * sub.discount_percent // 100
            amount -= off
            # an annual period uses up twelve months of the coupon at once
            sub.discount_left -= sub.step
            label += f" less {sub.discount_percent}%"
        self.charge(sub, amount, day, label)

    def close(self, sub: Subscription, day: date, why: str) -> None:
        sub.state = State.CANCELLED
        tail = f", {fmt(sub.owed)} written off" if sub.owed else ""
        self.note(day, sub.customer, why + tail)

    def due_events(self, until: date) -> Iterator[tuple[date, int, str]]:
        for sub in self.subs.values():
            if sub.state is State.CANCELLED:
                continue
            if sub.overdue_since is not None:
                lapse = sub.overdue_since + timedelta(days=GRACE_DAYS)
                if lapse <= until:
                    yield lapse, 0, sub.customer
            if sub.next_date <= until:
                yield sub.next_date, 1, sub.customer

    def advance(self, until: date) -> None:
        while event := min(self.due_events(until), default=None):
            day, kind, customer = event
            sub = self.subs[customer]
            if kind == 0:
                self.close(sub, day, f"unpaid for {GRACE_DAYS} days, suspended")
            else:
                self.renew(sub)
        self.clock = until

    # ----- commands -----

    def define_plan(self, args: list[str]) -> None:
        if len(args) < 2:
            raise BillingError("plan needs a name and a price")
        name, monthly, *options = args
        extra: dict[str, int] = {}
        for option in options:
            match option.split("="):
                case ["annual", value]:
                    extra["annual"] = to_cents(value)
                case ["trial", value] if value.isdigit():
                    extra["trial_days"] = int(value)
                case ["seats", value] if value.isdigit() and int(value) > 0:
                    extra["max_seats"] = int(value)
                case _:
                    raise BillingError(f"bad plan option {option!r}")
        self.plans[name] = Plan(name, to_cents(monthly), **extra)

    def plan(self, name: str) -> Plan:
        if name not in self.plans:
            raise BillingError(f"unknown plan {name}")
        return self.plans[name]

    def live(self, customer: str) -> Subscription:
        sub = self.subs.get(customer)
        if sub is None or sub.state is State.CANCELLED:
            raise BillingError(f"{customer} has no live subscription")
        return sub

    def check_seats(self, plan: Plan, text: str) -> int:
        if not text.isdigit() or not 1 <= int(text) <= plan.max_seats:
            raise BillingError(f"plan {plan.name} allows 1-{plan.max_seats} seats, not {text}")
        return int(text)

    def signup(self, day: date, customer: str, plan_name: str, *options: str) -> None:
        old = self.subs.get(customer)
        if old and old.state is not State.CANCELLED:
            raise BillingError(f"{customer} is already subscribed")
        plan = self.plan(plan_name)
        annual, seats, percent, months = False, 1, 0, 0
        for option in options:
            if option == "annual":
                annual = True
            elif option.startswith("seats="):
                seats = self.check_seats(plan, option[6:])
            elif m := re.fullmatch(r"coupon=(\d{1,3})x(\d+)", option):
                percent, months = int(m[1]), int(m[2])
                if percent > 100:
                    raise BillingError("a coupon cannot exceed 100%")
            else:
                raise BillingError(f"unknown signup option {option!r}")
        plan.price(annual)
        # returning customers do not get a second trial
        trial = 0 if old else plan.trial_days
        sub = Subscription(
            customer, plan, annual, seats, day + timedelta(days=trial),
            State.TRIAL if trial else State.ACTIVE,
            discount_percent=percent, discount_left=months,
        )
        self.subs[customer] = sub
        if trial:
            self.note(day, customer, f"trial of {plan.name} until {sub.anchor}")
        else:
            self.renew(sub)

    def adjust(self, sub: Subscription, day: date, plan: Plan, seats: int, what: str) -> None:
        """Switch plan or seats, settling the unused part of the current period."""
        before = sub.rate()
        sub.plan, sub.seats = plan, seats
        difference = sub.rate() - before
        if sub.state is State.TRIAL:
            self.note(day, sub.customer, f"{what} during trial")
            return
        # the rest of the period is priced with the same discount it was sold at
        kept = Fraction(100 - sub.applied_percent, 100)
        prorated = round(difference * kept * sub.unused_fraction(day))
        if prorated > 0:
            self.charge(sub, prorated, day, what)
        else:
            sub.credit -= prorated
            self.note(day, sub.customer, f"{what}: credit {fmt(-prorated)}")

    def change(self, day: date, customer: str, plan_name: str) -> None:
        sub, plan = self.live(customer), self.plan(plan_name)
        if plan == sub.plan:
            raise BillingError(f"{customer} is already on {plan_name}")
        plan.price(sub.annual)
        if sub.seats > plan.max_seats:
            raise BillingError(f"{plan_name} cannot hold {sub.seats} seats")
        self.adjust(sub, day, plan, sub.seats, f"change to {plan_name}")

    def seats(self, day: date, customer: str, count: str) -> None:
        sub = self.live(customer)
        number = self.check_seats(sub.plan, count)
        self.adjust(sub, day, sub.plan, number, f"seats {sub.seats} -> {number}")

    def cancel(self, day: date, customer: str, when: str = "later") -> None:
        sub = self.live(customer)
        if when == "now":
            self.close(sub, day, "cancelled immediately")
        elif when == "later":
            sub.cancel_at_end = True
            self.note(day, customer, f"will cancel on {sub.next_date}")
        else:
            raise BillingError("cancel takes only 'now'")

    def fail(self, day: date, customer: str) -> None:
        self.live(customer).decline_next = True

    def pay(self, day: date, customer: str) -> None:
        sub = self.live(customer)
        if not sub.owed:
            raise BillingError(f"{customer} owes nothing")
        self.note(day, customer, f"retry collected {fmt(sub.owed)}")
        sub.collected += sub.owed
        sub.owed, sub.overdue_since, sub.state = 0, None, State.ACTIVE

    def execute(self, words: list[str]) -> None:
        if words[0] == "plan":
            self.define_plan(words[1:])
            return
        closing = words[0] == "end"
        try:
            day = date.fromisoformat(words[1] if closing else words[0])
        except (ValueError, IndexError):
            raise BillingError("expected a date (yyyy-mm-dd)") from None
        if day < self.clock:
            raise BillingError(f"{day} is earlier than {self.clock}")
        self.advance(day)
        if closing:
            return
        commands = {name: getattr(self, name)
                    for name in ("signup", "change", "seats", "cancel", "fail", "pay")}
        if len(words) < 3 or words[1] not in commands:
            raise BillingError("expected: DATE command CUSTOMER ...")
        try:
            commands[words[1]](day, *words[2:])
        except TypeError:
            raise BillingError(f"wrong number of values for {words[1]}") from None


def report(biller: Biller) -> Iterator[str]:
    for customer in sorted(biller.subs):
        sub = biller.subs[customer]
        yield f"{customer} [{sub.state.name.lower().replace('_', ' ')}] {sub.plan.name}"
        for line in sorted(x for x in biller.ledger if x.customer == customer):
            yield f"    {line.day}  {line.text}"
        yield (f"    collected {fmt(sub.collected)}, credit {fmt(sub.credit)}, "
               f"owed {fmt(sub.owed if sub.state is not State.CANCELLED else 0)}")
    live = [s for s in biller.subs.values() if s.state in (State.ACTIVE, State.PAST_DUE)]
    recurring = sum(s.rate() // s.step for s in live)
    total = sum(s.collected for s in biller.subs.values())
    yield f"Monthly recurring revenue: {fmt(recurring)} from {len(live)} subscriber(s)"
    yield f"Cash collected: {fmt(total)}"


def main() -> None:
    biller = Biller()
    errors = []
    for number, line in enumerate(sys.stdin, 1):
        if words := line.partition("#")[0].split():
            try:
                biller.execute(words)
            except BillingError as exc:
                errors.append(f"line {number}: {exc}")
    for row in chain(errors, report(biller)):
        print(row)


if __name__ == "__main__":
    main()
