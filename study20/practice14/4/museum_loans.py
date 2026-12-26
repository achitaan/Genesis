"""Museum loan registrar: objects, galleries, loans and conservation rules.

Input is pipe-separated records; dates are ISO 8601.
"""

import sys
from dataclasses import dataclass, field
from datetime import date, timedelta


class RegistrarError(Exception):
    pass


# Maximum lux and days on display per rolling year, by material.
LIGHT_RULES = {
    "paper": (50, 90),
    "textile": (50, 120),
    "painting": (200, 365),
    "stone": (1000, 365),
    "metal": (300, 365),
}
REST_WINDOW = timedelta(days=365)


@dataclass(frozen=True)
class Period:
    """A closed interval of days."""

    start: date
    end: date

    def __post_init__(self):
        if self.end < self.start:
            raise RegistrarError(f"period ends before it starts: {self}")

    def overlaps(self, other):
        return self.start <= other.end and other.start <= self.end

    def overlap_days(self, other):
        if not self.overlaps(other):
            return 0
        return (min(self.end, other.end) - max(self.start, other.start)).days + 1

    @property
    def days(self):
        return (self.end - self.start).days + 1

    def __str__(self):
        return f"{self.start}..{self.end}"


@dataclass
class Item:
    code: str
    title: str
    material: str
    value: int


@dataclass
class Venue:
    name: str
    lux: int
    insurance_limit: int
    climate_controlled: bool


@dataclass
class Loan:
    number: int
    item: Item
    venue: Venue
    period: Period
    returned: date | None = None

    @property
    def label(self):
        return f"L{self.number}"


@dataclass
class Ledger:
    items: dict = field(default_factory=dict)
    venues: dict = field(default_factory=dict)
    loans: list = field(default_factory=list)
    next_number: int = 1

    def loans_of(self, item):
        return [loan for loan in self.loans if loan.item is item]

    def value_at(self, venue, period):
        """Peak insured value at a venue during a period."""
        relevant = [l for l in self.loans
                    if l.venue is venue and l.period.overlaps(period)]
        # The total can only rise on a day when some loan starts.
        days = {period.start} | {l.period.start for l in relevant
                                 if l.period.start > period.start}
        return max(
            sum(l.item.value for l in relevant
                if l.period.start <= day <= l.period.end)
            for day in days)

    def exposure(self, item, period):
        """Worst-case display days in any 365-day window touching a period."""
        periods = [l.period for l in self.loans_of(item)] + [period]
        worst = 0
        for anchor in periods:
            window = Period(anchor.start, anchor.start + REST_WINDOW - timedelta(1))
            worst = max(worst, sum(p.overlap_days(window) for p in periods))
        return worst


class Policy:
    """Each rule returns a reason for refusal, or None."""

    def __init__(self, ledger):
        self.ledger = ledger
        self.rules = [self.availability, self.light, self.rest,
                      self.insurance, self.climate]

    def objections(self, item, venue, period):
        return [reason for rule in self.rules
                if (reason := rule(item, venue, period))]

    def availability(self, item, venue, period):
        for loan in self.ledger.loans_of(item):
            if loan.period.overlaps(period):
                return f"{item.code} already lent ({loan.label}, {loan.period})"
        return None

    def light(self, item, venue, period):
        limit, _ = LIGHT_RULES[item.material]
        if venue.lux > limit:
            return f"{venue.name} lights at {venue.lux} lux, limit {limit}"
        return None

    def rest(self, item, venue, period):
        _, allowed = LIGHT_RULES[item.material]
        exposed = self.ledger.exposure(item, period)
        if exposed > allowed:
            return f"{exposed} display days in a year, limit {allowed}"
        return None

    def insurance(self, item, venue, period):
        total = self.ledger.value_at(venue, period) + item.value
        if total > venue.insurance_limit:
            return (f"insured total {total:,} exceeds "
                    f"{venue.name}'s {venue.insurance_limit:,}")
        return None

    def climate(self, item, venue, period):
        if item.material in ("paper", "textile", "painting"):
            if not venue.climate_controlled:
                return f"{item.material} needs climate control"
        return None


class Registrar:
    def __init__(self):
        self.ledger = Ledger()
        self.policy = Policy(self.ledger)

    def lookup(self, table, key, noun):
        if key not in table:
            raise RegistrarError(f"unknown {noun} '{key}'")
        return table[key]

    def loan(self, label):
        for loan in self.ledger.loans:
            if loan.label == label:
                return loan
        raise RegistrarError(f"no loan {label}")

    def do_item(self, code, title, material, value):
        if code in self.ledger.items:
            raise RegistrarError(f"duplicate item code {code}")
        if material not in LIGHT_RULES:
            raise RegistrarError(f"unknown material '{material}'")
        self.ledger.items[code] = Item(code, title, material, parse_int(value))

    def do_venue(self, name, lux, limit, climate):
        if climate not in ("yes", "no"):
            raise RegistrarError("climate control must be yes or no")
        self.ledger.venues[name] = Venue(
            name, parse_int(lux), parse_int(limit), climate == "yes")

    def do_lend(self, code, venue_name, start, end):
        item = self.lookup(self.ledger.items, code, "item")
        venue = self.lookup(self.ledger.venues, venue_name, "venue")
        period = Period(parse_date(start), parse_date(end))
        problems = self.policy.objections(item, venue, period)
        if problems:
            print(f"refused: {code} to {venue_name} {period}")
            for problem in problems:
                print(f"  - {problem}")
            return
        loan = Loan(self.ledger.next_number, item, venue, period)
        self.ledger.next_number += 1
        self.ledger.loans.append(loan)
        print(f"{loan.label}: {item.title} to {venue.name}, {period.days} days")

    def do_extend(self, label, new_end):
        loan = self.loan(label)
        if loan.returned:
            raise RegistrarError(f"{label} has already been returned")
        period = Period(loan.period.start, parse_date(new_end))
        # Judge the longer loan as though the original did not exist.
        position = self.ledger.loans.index(loan)
        self.ledger.loans.remove(loan)
        problems = self.policy.objections(loan.item, loan.venue, period)
        self.ledger.loans.insert(position, loan)
        if problems:
            print(f"cannot extend {label}: " + "; ".join(problems))
        else:
            loan.period = period
            print(f"{label} now {period}")

    def do_cancel(self, label):
        loan = self.loan(label)
        if loan.returned:
            raise RegistrarError(f"{label} has already been returned")
        self.ledger.loans.remove(loan)
        print(f"{label} cancelled")

    def do_return(self, label, day_text):
        loan = self.loan(label)
        day = parse_date(day_text)
        if loan.returned:
            raise RegistrarError(f"{label} was returned on {loan.returned}")
        if day < loan.period.start:
            raise RegistrarError(f"{label} cannot return before it left")
        late = max(0, (day - loan.period.end).days)
        loan.returned = day
        loan.period = Period(loan.period.start, day)
        print(f"{label} returned {day}" + (f", {late} day(s) late" if late else ""))

    def do_where(self, code, day_text):
        item = self.lookup(self.ledger.items, code, "item")
        day = parse_date(day_text)
        for loan in self.ledger.loans_of(item):
            if loan.period.start <= day <= loan.period.end:
                print(f"{code} on {day}: {loan.venue.name}")
                return
        print(f"{code} on {day}: in store")

    def do_history(self, code):
        item = self.lookup(self.ledger.items, code, "item")
        print(f"{item.title} ({item.material}, {item.value:,})")
        loans = sorted(self.ledger.loans_of(item), key=lambda l: l.period.start)
        for loan in loans:
            state = "returned" if loan.returned else "scheduled"
            print(f"  {loan.label} {loan.period} {loan.venue.name} [{state}]")
        if not loans:
            print("  never lent")

    def report(self):
        print("== venues ==")
        for name, venue in sorted(self.ledger.venues.items()):
            loans = [l for l in self.ledger.loans if l.venue is venue]
            days = sum(l.period.days for l in loans)
            print(f"{name:<12} loans={len(loans)} object-days={days}")


def parse_int(text):
    if not text.isdigit():
        raise RegistrarError(f"not a whole number: '{text}'")
    return int(text)


def parse_date(text):
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise RegistrarError(f"bad date '{text}'") from None


def main():
    registrar = Registrar()
    for number, line in enumerate(sys.stdin.read().splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            continue
        verb, *args = [part.strip() for part in line.split("|")]
        action = getattr(registrar, f"do_{verb}", None)
        try:
            if action is None:
                raise RegistrarError(f"unknown record '{verb}'")
            expected = action.__code__.co_argcount - 1
            if len(args) != expected:
                raise RegistrarError(f"{verb} needs {expected} fields")
            action(*args)
        except (RegistrarError, OverflowError) as error:
            print(f"line {number}: {error}")
    registrar.report()


if __name__ == "__main__":
    main()
