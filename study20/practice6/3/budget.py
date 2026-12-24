"""Household budget: envelopes, a CSV ledger, and a month-by-month review.

The input has three sections, each introduced by a line in square brackets.

    [envelopes]     name,monthly_limit,rollover(yes/no)
    [rules]         regex,envelope
    [ledger]        date,description,amount[,envelope]

Negative amounts are spending, positive amounts are income.
"""

from __future__ import annotations

import csv
import re
import sys
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from functools import cached_property
from statistics import median
from typing import Iterator, NamedTuple, TextIO

CENT = Decimal("0.01")
ZERO = Decimal("0.00")
BAR_WIDTH = 20


class Month(NamedTuple):
    year: int
    month: int

    def __str__(self) -> str:
        return f"{self.year:04d}-{self.month:02d}"

    def following(self) -> Month:
        return Month(self.year + self.month // 12, self.month % 12 + 1)


@dataclass(frozen=True)
class Envelope:
    name: str
    limit: Decimal
    rollover: bool


@dataclass(frozen=True, order=True)
class Entry:
    when: datetime
    description: str
    amount: Decimal
    envelope: str | None = None

    @property
    def month(self) -> Month:
        return Month(self.when.year, self.when.month)

    @property
    def is_income(self) -> bool:
        return self.amount > 0


@dataclass
class Problem:
    line: int
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: {self.message}"


def money(text: str) -> Decimal:
    cleaned = text.strip().replace("$", "").replace(" ", "")
    negative = cleaned.startswith("(") and cleaned.endswith(")")
    if negative:
        cleaned = cleaned[1:-1]
    try:
        value = Decimal(cleaned.replace(",", ""))
        if value.is_finite():
            value = value.quantize(CENT, rounding=ROUND_HALF_UP)
    except InvalidOperation:
        raise ValueError(f"not an amount: {text!r}") from None
    if not value.is_finite():
        raise ValueError(f"not an amount: {text!r}")
    return -value if negative else value


def parse_date(text: str) -> datetime:
    for pattern in ("%Y-%m-%d", "%d/%m/%Y", "%d %b %Y"):
        try:
            return datetime.strptime(text.strip(), pattern)
        except ValueError:
            continue
    raise ValueError(f"unrecognised date {text!r}")


@dataclass
class Budget:
    envelopes: dict[str, Envelope] = field(default_factory=dict)
    rules: list[tuple[re.Pattern[str], str]] = field(default_factory=list)
    entries: list[Entry] = field(default_factory=list)
    problems: list[Problem] = field(default_factory=list)

    def add_envelope(self, row: list[str]) -> None:
        if len(row) != 3:
            raise ValueError("envelope needs name,limit,rollover")
        name, limit_text, flag = (cell.strip() for cell in row)
        limit = money(limit_text)
        if limit < 0:
            raise ValueError(f"limit for {name} is negative")
        if flag.lower() not in ("yes", "no"):
            raise ValueError(f"rollover must be yes or no, not {flag!r}")
        if name.lower() in self.envelopes:
            raise ValueError(f"envelope {name} defined twice")
        self.envelopes[name.lower()] = Envelope(name, limit, flag.lower() == "yes")

    def add_rule(self, row: list[str]) -> None:
        if len(row) != 2:
            raise ValueError("rule needs pattern,envelope")
        pattern, target = row[0].strip(), row[1].strip().lower()
        if target not in self.envelopes:
            raise ValueError(f"rule points at unknown envelope {row[1].strip()!r}")
        try:
            compiled = re.compile(pattern, re.IGNORECASE)
        except re.error as exc:
            raise ValueError(f"bad pattern {pattern!r}: {exc.msg}") from None
        self.rules.append((compiled, target))

    def add_entry(self, row: list[str]) -> None:
        if len(row) not in (3, 4):
            raise ValueError(f"ledger row has {len(row)} fields")
        when = parse_date(row[0])
        description = " ".join(row[1].split())
        amount = money(row[2])
        if amount == 0:
            raise ValueError("zero amount")
        envelope = None
        if len(row) == 4 and row[3].strip():
            envelope = row[3].strip().lower()
            if envelope not in self.envelopes:
                raise ValueError(f"unknown envelope {row[3].strip()!r}")
        elif amount < 0:
            envelope = self.classify(description)
        self.entries.append(Entry(when, description, amount, envelope))

    def classify(self, description: str) -> str | None:
        return next((env for rx, env in self.rules if rx.search(description)), None)

    def load(self, stream: TextIO) -> None:
        handlers = {
            "envelopes": self.add_envelope,
            "rules": self.add_rule,
            "ledger": self.add_entry,
        }
        handler = None
        reader = csv.reader(stream, skipinitialspace=True)
        for row in reader:
            if not row or row[0].startswith("#"):
                continue
            head = row[0].strip()
            if len(row) == 1 and head.startswith("[") and head.endswith("]"):
                handler = handlers.get(head[1:-1].lower())
                if handler is None:
                    self.problems.append(Problem(reader.line_num, f"unknown section {head}"))
                continue
            if handler is None:
                self.problems.append(Problem(reader.line_num, "data outside a known section"))
                continue
            try:
                handler(row)
            except ValueError as exc:
                self.problems.append(Problem(reader.line_num, str(exc)))

    @cached_property
    def by_month(self) -> dict[Month, list[Entry]]:
        grouped: defaultdict[Month, list[Entry]] = defaultdict(list)
        for entry in sorted(self.entries):
            grouped[entry.month].append(entry)
        return dict(grouped)

    def months(self) -> Iterator[Month]:
        """Every month from first to last entry, including empty ones."""
        if not self.entries:
            return
        current, last = min(self.by_month), max(self.by_month)
        while current <= last:
            yield current
            current = current.following()


class MonthSummary(NamedTuple):
    month: Month
    income: Decimal
    spent: Decimal
    lines: list[tuple[Envelope, Decimal, Decimal]]  # envelope, available, used
    unfiled: list[Entry]


def review(budget: Budget) -> Iterator[MonthSummary]:
    carried: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    for month in budget.months():
        entries = budget.by_month.get(month, [])
        used: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
        unfiled = []
        income = spent = ZERO
        for entry in entries:
            if entry.is_income and entry.envelope is None:
                income += entry.amount
                continue
            # a positive amount filed to an envelope is a refund
            spent -= entry.amount
            if entry.envelope is None:
                unfiled.append(entry)
            else:
                used[entry.envelope] -= entry.amount
        lines = []
        for key, envelope in budget.envelopes.items():
            available = envelope.limit + carried[key]
            lines.append((envelope, available, used[key]))
            left = available - used[key]
            # overspending always follows you; savings only if the envelope rolls over
            carried[key] = left if envelope.rollover or left < 0 else ZERO
        yield MonthSummary(month, income, spent, lines, unfiled)


def bar(used: Decimal, available: Decimal) -> str:
    if available <= 0:
        return "!" * BAR_WIDTH if used > 0 else "." * BAR_WIDTH
    filled = int(max(ZERO, used) * BAR_WIDTH / available)
    if filled > BAR_WIDTH:
        return "#" * BAR_WIDTH + "+"
    return ("#" * filled).ljust(BAR_WIDTH, ".")


def print_month(summary: MonthSummary) -> None:
    print(f"== {summary.month} ==")
    print(f"income {summary.income:>10,}   spent {summary.spent:>10,}   "
          f"net {summary.income - summary.spent:>+10,}")
    for envelope, available, used in summary.lines:
        left = available - used
        status = "OVER" if left < 0 else "left"
        marker = "*" if envelope.rollover else " "
        print(f"  {envelope.name:<12}{marker}|{bar(used, available):<21}| "
              f"{used:>9} of {available:>9}  {status} {abs(left)}")
    for entry in summary.unfiled:
        print(f"  ? unfiled {entry.when:%d %b}  {entry.description}  {-entry.amount}")
    print()


def print_overview(budget: Budget, summaries: list[MonthSummary]) -> None:
    spending = [e for e in budget.entries if not e.is_income]
    if spending:
        typical = median(-e.amount for e in spending).quantize(CENT)
        biggest = min(spending, key=lambda e: e.amount)
        print(f"Typical purchase: {typical}")
        print(f"Largest purchase: {biggest.description} on "
              f"{biggest.when:%Y-%m-%d} ({-biggest.amount})")
    saved = sum((s.income - s.spent for s in summaries), ZERO)
    earned = sum((s.income for s in summaries), ZERO)
    rate = f"{saved / earned:.1%}" if earned else "n/a"
    print(f"Saved over {len(summaries)} month(s): {saved:,} ({rate} of income)")
    payees: defaultdict[str, set[Month]] = defaultdict(set)
    for entry in spending:
        payees[re.sub(r"\s*#?\d+$", "", entry.description).title()].add(entry.month)
    recurring = sorted(name for name, seen in payees.items() if len(seen) >= 3)
    if recurring:
        print("Recurring payees: " + ", ".join(recurring))


def main() -> int:
    budget = Budget()
    budget.load(sys.stdin)
    for problem in budget.problems:
        print(f"warning: {problem}")
    if not budget.entries:
        print("No ledger entries to review.")
        return 0
    summaries = list(review(budget))
    for summary in summaries:
        print_month(summary)
    print_overview(budget, summaries)
    return 0


if __name__ == "__main__":
    sys.exit(main())
