"""Categorise bank transactions and print monthly reports.

The whole input is read first, then the requested reports are printed in order.

    rule CATEGORY: word, word ...      a description containing a word gets the category
    budget CATEGORY AMOUNT             monthly spending limit
    2026-03-14; DESCRIPTION; -12.50    a transaction (negative means money out)
    report months | categories [YYYY-MM] | budget | recurring | largest N | grid
"""

import re
import sys
from collections import defaultdict
from collections.abc import Iterable, Iterator
from datetime import date
from decimal import Decimal
from itertools import groupby
from operator import attrgetter
from typing import NamedTuple

ZERO = Decimal("0.00")
UNSORTED = "unsorted"
INCOME = "income"
AMOUNT = re.compile(r"[+-]?\d{1,9}(\.\d{1,2})?")
MONTH = re.compile(r"\d{4}-(0[1-9]|1[0-2])")


class Transaction(NamedTuple):
    day: date
    description: str
    amount: Decimal
    category: str = UNSORTED

    @property
    def month(self) -> str:
        return f"{self.day:%Y-%m}"


class Rule(NamedTuple):
    category: str
    words: list[str]


class ReportRequest(NamedTuple):
    name: str
    argument: str | None


class Journal(NamedTuple):
    transactions: list[Transaction]
    rules: list[Rule]
    budgets: dict[str, Decimal]
    requests: list[ReportRequest]


# Reading

def parse_amount(text: str) -> Decimal:
    if not AMOUNT.fullmatch(text):
        raise ValueError(f"'{text}' is not an amount")
    return Decimal(text).quantize(ZERO)


def parse_transaction(line: str) -> Transaction:
    fields = [part.strip() for part in line.split(";")]
    if len(fields) != 3:
        raise ValueError(f"a transaction has 3 fields, found {len(fields)}")
    day_text, description, amount_text = fields
    try:
        day = date.fromisoformat(day_text)
    except ValueError:
        raise ValueError(f"'{day_text}' is not a date") from None
    if not description:
        raise ValueError("the description is empty")
    amount = parse_amount(amount_text)
    if amount == 0:
        raise ValueError("the amount is zero")
    return Transaction(day, " ".join(description.split()), amount)


def parse_rule(text: str) -> Rule:
    category, colon, words = text.partition(":")
    patterns = [word.strip().lower() for word in words.split(",") if word.strip()]
    if not colon or not category.strip() or not patterns:
        raise ValueError("expected 'rule CATEGORY: word, word'")
    return Rule(category.strip().lower(), patterns)


def parse_budget(text: str) -> tuple[str, Decimal]:
    category, _, amount_text = text.rpartition(" ")
    if not category:
        raise ValueError("expected 'budget CATEGORY AMOUNT'")
    amount = parse_amount(amount_text)
    if amount <= 0:
        raise ValueError("a budget must be positive")
    return category.strip().lower(), amount


def parse_request(text: str) -> ReportRequest:
    name, _, argument = text.partition(" ")
    argument = argument.strip() or None
    if name not in REPORTS:
        raise ValueError(f"unknown report '{name}'")
    if name == "largest":
        if argument is None or not argument.isdecimal() or int(argument) == 0:
            raise ValueError("report largest needs a positive number")
    elif name == "categories":
        if argument is not None and not MONTH.fullmatch(argument):
            raise ValueError(f"'{argument}' is not a month")
    elif argument is not None:
        raise ValueError(f"report {name} takes no argument")
    return ReportRequest(name, argument)


def read_journal(lines: Iterable[str]) -> Journal:
    journal = Journal([], [], {}, [])
    seen: dict[Transaction, int] = {}
    for number, line in enumerate(lines, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        keyword, _, rest = line.partition(" ")
        rest = rest.strip()
        try:
            if keyword == "rule":
                journal.rules.append(parse_rule(rest))
            elif keyword == "budget":
                category, amount = parse_budget(rest)
                if category in journal.budgets:
                    raise ValueError(f"'{category}' already has a budget")
                journal.budgets[category] = amount
            elif keyword == "report":
                journal.requests.append(parse_request(rest))
            elif line[0].isdigit():
                transaction = parse_transaction(line)
                if transaction in seen:
                    print(f"line {number}: warning: same as line {seen[transaction]}, kept")
                seen.setdefault(transaction, number)
                journal.transactions.append(transaction)
            else:
                raise ValueError(f"cannot understand '{line}'")
        except ValueError as error:
            print(f"line {number}: skipped: {error}")
    return journal


# Working with transactions

def categorise(transactions: Iterable[Transaction], rules: list[Rule]) -> Iterator[Transaction]:
    """Apply the first matching rule; other money coming in counts as income."""
    for transaction in transactions:
        text = transaction.description.lower()
        fallback = INCOME if transaction.amount > 0 else UNSORTED
        category = next(
            (rule.category for rule in rules if any(word in text for word in rule.words)),
            fallback,
        )
        yield transaction._replace(category=category)


def total(transactions: Iterable[Transaction]) -> Decimal:
    return sum((t.amount for t in transactions), ZERO)


def by_month(transactions: list[Transaction]) -> Iterator[tuple[str, list[Transaction]]]:
    """Group transactions, which must already be in date order."""
    for month, group in groupby(transactions, key=attrgetter("month")):
        yield month, list(group)


def spending(transactions: Iterable[Transaction]) -> dict[str, Decimal]:
    """Net money out per category, without income; refunds reduce it."""
    sums: defaultdict[str, Decimal] = defaultdict(lambda: ZERO)
    for transaction in transactions:
        if transaction.category != INCOME:
            sums[transaction.category] -= transaction.amount
    return dict(sums)


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}"


def bar(amount: Decimal, largest: Decimal, width: int = 20) -> str:
    if amount <= 0:
        return ""
    return "#" * max(1, round(amount / largest * width))


# Reports. Each yields the lines of its body.

def months_report(journal: Journal, _) -> Iterator[str]:
    yield f"{'month':<8}{'in':>12}{'out':>12}{'net':>12}{'balance':>12}"
    balance = ZERO
    for month, group in by_month(journal.transactions):
        money_in = total(t for t in group if t.amount > 0)
        money_out = total(t for t in group if t.amount < 0)
        net = money_in + money_out
        balance += net
        figures = (money_in, -money_out, net, balance)
        yield f"{month:<8}" + "".join(f"{money(figure):>12}" for figure in figures)


def categories_report(journal: Journal, month: str | None) -> Iterator[str]:
    chosen = [t for t in journal.transactions if month in (None, t.month)]
    sums = spending(chosen)
    if not sums:
        yield f"no spending in {month}" if month else "no spending"
        return
    largest = max(sums.values())
    for category, amount in sorted(sums.items(), key=lambda pair: (-pair[1], pair[0])):
        yield f"{category:<14}{money(amount):>10}  {bar(amount, largest)}".rstrip()
    yield f"{'total':<14}{money(sum(sums.values())):>10}"


def budget_report(journal: Journal, _) -> Iterator[str]:
    if not journal.budgets:
        yield "no budgets are set"
        return
    for month, group in by_month(journal.transactions):
        yield month
        sums = spending(group)
        for category, limit in journal.budgets.items():
            spent = sums.get(category, ZERO)
            left = limit - spent
            state = f"{money(left)} left" if left >= 0 else f"OVER by {money(-left)}"
            yield f"  {category:<14}{money(spent):>10} of {money(limit):>9}  {state}"


def recurring_report(journal: Journal, _) -> Iterator[str]:
    """Payments with one description and amount in at least three months in a row."""
    months: defaultdict[tuple[str, Decimal], set[int]] = defaultdict(set)
    for t in journal.transactions:
        months[t.description, t.amount].add(t.day.year * 12 + t.day.month)
    found = False
    for (description, amount), numbers in months.items():
        streak = longest_streak(numbers)
        if streak >= 3:
            found = True
            yield f"{description:<24}{money(amount):>10}  {streak} months in a row"
    if not found:
        yield "nothing recurs"


def longest_streak(numbers: set[int]) -> int:
    best = 0
    for start in numbers:
        if start - 1 not in numbers:
            end = start
            while end in numbers:
                end += 1
            best = max(best, end - start)
    return best


def largest_report(journal: Journal, count: str) -> Iterator[str]:
    payments = [t for t in journal.transactions if t.amount < 0]
    for t in sorted(payments, key=attrgetter("amount"))[:int(count)]:
        yield f"{t.day}  {money(-t.amount):>10}  {t.description} [{t.category}]"


def grid_report(journal: Journal, _) -> Iterator[str]:
    """Spending with a row per category and a column per month."""
    columns = {month: spending(group) for month, group in by_month(journal.transactions)}
    categories = sorted({category for sums in columns.values() for category in sums})
    yield f"{'':<14}" + "".join(f"{month:>11}" for month in columns)
    for category in categories:
        cells = (sums.get(category) for sums in columns.values())
        yield f"{category:<14}" + "".join(
            f"{'-' if cell is None else money(cell):>11}" for cell in cells
        )
    totals = (sum(sums.values(), ZERO) for sums in columns.values())
    yield f"{'total':<14}" + "".join(f"{money(amount):>11}" for amount in totals)


REPORTS = {
    "months": months_report,
    "categories": categories_report,
    "budget": budget_report,
    "recurring": recurring_report,
    "largest": largest_report,
    "grid": grid_report,
}


def main() -> None:
    journal = read_journal(sys.stdin)
    categorised = categorise(journal.transactions, journal.rules)
    journal = journal._replace(transactions=sorted(categorised, key=attrgetter("day")))
    print(f"{len(journal.transactions)} transactions, {len(journal.rules)} rules")
    for name, argument in journal.requests:
        print()
        print(f"== {name}{' ' + argument if argument else ''} ==")
        if not journal.transactions:
            print("no transactions")
            continue
        for line in REPORTS[name](journal, argument):
            print(line)


if __name__ == "__main__":
    main()
