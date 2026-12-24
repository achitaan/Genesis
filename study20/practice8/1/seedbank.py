"""Command interpreter for a community seed bank.

Commands look like ``verb key=value key="value with spaces"``. The verb picks
the ``do_VERB`` method of SeedBank, and the fields are checked against the
schema attached to that method before it is called.
"""

import shlex
import sys
from datetime import date, timedelta


class CommandError(Exception):
    """Something the user can fix by changing the command."""


class FieldError(CommandError):
    def __init__(self, field, problem):
        super().__init__(f"{field}: {problem}")
        self.field = field


# Validators take the raw text and return the converted value, or raise
# ValueError with a short explanation. Factories return configured validators.


def text(max_length):
    def check(raw):
        value = " ".join(raw.split())
        if not value:
            raise ValueError("must not be empty")
        if len(value) > max_length:
            raise ValueError(f"longer than {max_length} characters")
        return value

    return check


def integer(low, high):
    def check(raw):
        try:
            value = int(raw)
        except ValueError:
            raise ValueError(f"{raw!r} is not a whole number") from None
        if not low <= value <= high:
            raise ValueError(f"must be between {low} and {high}")
        return value

    return check


def choice(*options):
    def check(raw):
        value = raw.lower()
        if value not in options:
            raise ValueError(f"must be one of {', '.join(options)}")
        return value

    return check


def code(prefix):
    def check(raw):
        value = raw.upper()
        digits = value.removeprefix(prefix)
        if digits == value or not (digits.isdigit() and len(digits) == 3):
            raise ValueError(f"must look like {prefix}001")
        return value

    return check


def iso_date(raw):
    try:
        return date.fromisoformat(raw)
    except ValueError:
        raise ValueError(f"{raw!r} is not a date like 2024-03-01") from None


def optional(validator, default=None):
    """Mark a field as one that may be left out."""

    def check(raw):
        return validator(raw)

    check.default = default
    return check


def fields(**schema):
    """Attach a field schema to a command method."""

    def decorate(method):
        method.schema = schema
        return method

    return decorate


def validate(schema, raw_fields):
    unknown = sorted(set(raw_fields) - set(schema))
    if unknown:
        raise CommandError(f"unknown field {unknown[0]}")
    values = {}
    for name, validator in schema.items():
        if name not in raw_fields:
            if not hasattr(validator, "default"):
                raise FieldError(name, "is required")
            values[name] = validator.default
            continue
        try:
            values[name] = validator(raw_fields[name])
        except ValueError as error:
            raise FieldError(name, error) from None
    return values


KINDS = ("vegetable", "herb", "flower", "grain")
# Years for which each kind normally stays viable.
SHELF_LIFE = {"vegetable": 4, "herb": 3, "flower": 2, "grain": 6}
MAX_LOAN_DAYS = 365


class SeedBank:
    def __init__(self):
        self.varieties = {}
        self.members = {}
        self.loans = []
        self.today = date(2024, 1, 1)

    def dispatch(self, verb, raw_fields):
        """Run one command and return its output lines."""
        handler = getattr(self, f"do_{verb}", None)
        if handler is None:
            raise CommandError(f"unknown command {verb!r}")
        return handler(**validate(handler.schema, raw_fields))

    def variety(self, key):
        try:
            return self.varieties[key]
        except KeyError:
            raise CommandError(f"no variety {key}") from None

    def member(self, key):
        try:
            return self.members[key]
        except KeyError:
            raise CommandError(f"no member {key}") from None

    def open_loan(self, member, seed):
        for loan in self.loans:
            if (loan["member"], loan["seed"]) == (member, seed):
                return loan
        return None

    @fields(
        id=code("S"),
        name=text(30),
        kind=choice(*KINDS),
        packets=integer(1, 500),
        harvested=iso_date,
    )
    def do_add(self, id, name, kind, packets, harvested):
        """Register a new variety."""
        if id in self.varieties:
            raise CommandError(f"{id} already exists")
        if harvested > self.today:
            raise FieldError("harvested", "is in the future")
        self.varieties[id] = {
            "name": name,
            "kind": kind,
            "packets": packets,
            "harvested": harvested,
        }
        yield f"added {id} {name}, {packets} packets"

    @fields(id=code("M"), name=text(20), limit=optional(integer(1, 50), 10))
    def do_join(self, id, name, limit):
        """Register a member with a borrowing limit."""
        if id in self.members:
            raise CommandError(f"{id} already exists")
        self.members[id] = {"name": name, "limit": limit, "late": 0}
        yield f"welcome {name} (limit {limit})"

    @fields(
        member=code("M"),
        seed=code("S"),
        packets=integer(1, 50),
        days=optional(integer(1, MAX_LOAN_DAYS), 180),
    )
    def do_lend(self, member, seed, packets, days):
        """Lend packets to a member, to be returned from the harvest."""
        borrower, variety = self.member(member), self.variety(seed)
        if self.open_loan(member, seed):
            raise CommandError(f"{member} already has {seed} on loan")
        borrowed = sum(l["packets"] for l in self.loans if l["member"] == member)
        if borrowed + packets > borrower["limit"]:
            left = borrower["limit"] - borrowed
            raise CommandError(f"{borrower['name']} may borrow only {left} more")
        if packets > variety["packets"]:
            raise CommandError(f"only {variety['packets']} packets of {seed} left")
        variety["packets"] -= packets
        due = self.today + timedelta(days=days)
        self.loans.append(
            {"member": member, "seed": seed, "packets": packets, "due": due}
        )
        yield f"lent {packets} x {variety['name']} to {borrower['name']}, due {due}"

    @fields(member=code("M"), seed=code("S"), packets=integer(0, 200))
    def do_return(self, member, seed, packets):
        """Close a loan; bringing back extra packets is welcome."""
        borrower, variety = self.member(member), self.variety(seed)
        loan = self.open_loan(member, seed)
        if loan is None:
            raise CommandError(f"{member} has no loan of {seed}")
        self.loans.remove(loan)
        variety["packets"] += packets
        if packets:
            variety["harvested"] = self.today
        yield f"{borrower['name']} returned {packets} of {loan['packets']}"
        if self.today > loan["due"]:
            borrower["late"] += 1
            yield f"late by {(self.today - loan['due']).days} days"

    @fields(days=integer(1, 3650))
    def do_wait(self, days):
        """Move the calendar forward."""
        self.today += timedelta(days=days)
        yield f"today is {self.today}"
        for loan in self.loans:
            if loan["due"] < self.today:
                yield f"overdue: {loan['seed']} with {loan['member']}"

    @fields(kind=optional(choice(*KINDS)), sort=optional(choice("id", "stock"), "id"))
    def do_list(self, kind, sort):
        """List varieties, flagging seed that may be too old."""
        rows = [
            (key, variety)
            for key, variety in self.varieties.items()
            if kind in (None, variety["kind"])
        ]
        if sort == "stock":
            rows.sort(key=lambda row: (-row[1]["packets"], row[0]))
        else:
            rows.sort(key=lambda row: row[0])
        if not rows:
            yield "nothing to list"
        for key, variety in rows:
            years = (self.today - variety["harvested"]).days // 365
            stale = " STALE" if years >= SHELF_LIFE[variety["kind"]] else ""
            yield (
                f"{key} {variety['name']:<20} {variety['kind']:<10}"
                f"{variety['packets']:>4}{stale}"
            )

    @fields()
    def do_members(self):
        """List members."""
        for key, member in sorted(self.members.items()):
            loans = sum(loan["member"] == key for loan in self.loans)
            yield f"{key} {member['name']:<12} loans {loans} late {member['late']}"

    @fields()
    def do_help(self):
        """Show the available commands."""
        for name in sorted(vars(type(self))):
            if name.startswith("do_"):
                handler = getattr(self, name)
                yield f"{name.removeprefix('do_'):<8} {handler.__doc__.splitlines()[0]}"


def parse_command(line):
    try:
        verb, *words = shlex.split(line)
    except ValueError as error:
        raise CommandError(f"cannot parse line: {error}") from None
    raw_fields = {}
    for word in words:
        name, separator, value = word.partition("=")
        if not separator:
            raise CommandError(f"expected key=value, got {word!r}")
        if name in raw_fields:
            raise FieldError(name, "given twice")
        raw_fields[name] = value
    return verb, raw_fields


def main():
    bank = SeedBank()
    for number, line in enumerate(sys.stdin.read().splitlines(), start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            for output in bank.dispatch(*parse_command(line)):
                print(output)
        except CommandError as error:
            print(f"line {number}: {error}")


if __name__ == "__main__":
    main()
