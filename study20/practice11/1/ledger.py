"""Reconcile a bank statement against a company cash book.

The input is an INI-like document:

    [settings]            key = value: opening, closing, window, tolerance
    [bank]                CSV: date,amount,description
    [book]                CSV: ref,date,amount,payee

Matching runs in passes, from the most to the least certain:

    1. reference   the book ref appears in the bank description
    2. exact       same amount, dates within the window; closest date first
    3. fuzzy       amounts within tolerance and similar names
    4. split       one bank line equals the sum of several book entries

A pass only sees what earlier passes left unmatched.
"""

import csv
import re
import sys
import textwrap
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from difflib import SequenceMatcher
from itertools import combinations

CENT = Decimal("0.01")
MAX_SPLIT = 4
MAX_SPLIT_CANDIDATES = 14
SIMILARITY = 0.6


@dataclass(frozen=True, order=True)
class BankLine:
    date: date
    number: int
    amount: Decimal
    description: str


@dataclass(frozen=True, order=True)
class BookEntry:
    date: date
    ref: str
    amount: Decimal
    payee: str


@dataclass(frozen=True)
class Match:
    method: str
    bank: BankLine
    entries: tuple[BookEntry, ...]

    @property
    def difference(self) -> Decimal:
        return self.bank.amount - sum(entry.amount for entry in self.entries)


@dataclass
class Settings:
    opening: Decimal = Decimal("0.00")
    closing: Decimal | None = None
    window: int = 3
    tolerance: Decimal = Decimal("0.00")

    def assign(self, key: str, value: str) -> None:
        if key == "window":
            if not value.isdecimal() or int(value) > 366:
                raise ValueError(f"window must be a number of days, not {value!r}")
            self.window = int(value)
        elif key in ("opening", "closing", "tolerance"):
            setattr(self, key, parse_amount(value))
        else:
            raise ValueError(f"unknown setting {key!r}")


def parse_amount(text: str) -> Decimal:
    """Accept 1,234.50, -12.00, (12.00) and 12.00 DR; reject sub-cent values."""
    cleaned = text.strip().replace(",", "")
    negative = False
    if cleaned.startswith("(") and cleaned.endswith(")"):
        cleaned, negative = cleaned[1:-1], True
    elif cleaned.upper().endswith(("DR", "CR")):
        cleaned, negative = cleaned[:-2].strip(), cleaned.upper().endswith("DR")
    if not re.fullmatch(r"-?\d{1,12}(\.\d+)?", cleaned):
        raise ValueError(f"bad amount {text.strip()!r}")
    amount = Decimal(cleaned)
    if amount != amount.quantize(CENT):
        raise ValueError(f"amount {text.strip()!r} has fractions of a cent")
    return (-amount if negative else amount).quantize(CENT)


def parse_date(text: str) -> date:
    text = text.strip()
    if match := re.fullmatch(r"(\d\d)/(\d\d)/(\d{4})", text):
        day, month, year = match.groups()
        text = f"{year}-{month}-{day}"
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise ValueError(f"bad date {text!r}") from None


class Document:
    """The parsed input, with a list of complaints about lines left out."""

    def __init__(self, lines):
        self.settings = Settings()
        self.bank: list[BankLine] = []
        self.book: list[BookEntry] = []
        self.problems: list[str] = []
        self.refs: set[str] = set()
        readers = {"settings": self.read_setting, "bank": self.read_bank, "book": self.read_book}
        reader = None
        for number, raw in enumerate(lines, start=1):
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                if header := re.fullmatch(r"\[(\w+)\]", line):
                    reader = readers.get(header[1])
                    if reader is None:
                        raise ValueError(f"unknown section {header[1]!r}, skipping it")
                elif reader is not None:
                    reader(number, line)
            except ValueError as error:
                self.problems.append(f"line {number}: {error}")
        self.bank.sort()
        self.book.sort()

    @staticmethod
    def cells(line: str, count: int) -> list[str]:
        [row] = csv.reader([line], skipinitialspace=True)
        if len(row) != count:
            raise ValueError(f"expected {count} cells, found {len(row)}")
        return row

    def read_setting(self, number: int, line: str) -> None:
        key, separator, value = line.partition("=")
        if not separator:
            raise ValueError("expected key = value")
        self.settings.assign(key.strip(), value.strip())

    def read_bank(self, number: int, line: str) -> None:
        when, amount, description = self.cells(line, 3)
        self.bank.append(BankLine(parse_date(when), number, parse_amount(amount), description))

    def read_book(self, number: int, line: str) -> None:
        ref, when, amount, payee = self.cells(line, 4)
        if ref in self.refs:
            raise ValueError(f"duplicate reference {ref}")
        self.book.append(BookEntry(parse_date(when), ref, parse_amount(amount), payee))
        self.refs.add(ref)


def normalise(name: str) -> str:
    """Drop digits, punctuation and banking noise before comparing names."""
    words = re.findall(r"[a-z]+", name.lower())
    return " ".join(w for w in words if w not in {"card", "ltd", "inc", "payment", "ref", "co"})


def similarity(left: str, right: str) -> float:
    return SequenceMatcher(None, normalise(left), normalise(right), autojunk=False).ratio()


class Reconciler:
    def __init__(self, document: Document):
        self.settings = document.settings
        self.bank = list(document.bank)
        self.book = list(document.book)
        self.matches: list[Match] = []

    def run(self) -> None:
        passes = [
            ("reference", self.by_reference),
            ("exact", self.by_amount),
            ("fuzzy", self.by_similarity),
            ("split", self.by_split),
        ]
        for method, find in passes:
            for line in list(self.bank):
                if entries := find(line):
                    self.matches.append(Match(method, line, tuple(entries)))
                    self.bank.remove(line)
                    for entry in entries:
                        self.book.remove(entry)
        self.matches.sort(key=lambda match: match.bank)

    def nearby(self, line: BankLine) -> list[BookEntry]:
        """Open entries inside the date window, the closest dates first."""
        window = timedelta(days=self.settings.window)
        close = [entry for entry in self.book if abs(entry.date - line.date) <= window]
        return sorted(close, key=lambda entry: (abs(entry.date - line.date), entry))

    def by_reference(self, line: BankLine) -> list[BookEntry]:
        words = set(re.findall(r"[\w-]+", line.description))
        # A reference is strong evidence, so the amount may differ, but a
        # payment never settles a receipt.
        return [
            entry for entry in self.book
            if entry.ref in words and (entry.amount < 0) == (line.amount < 0)
        ][:1]

    def by_amount(self, line: BankLine) -> list[BookEntry]:
        candidates = [entry for entry in self.nearby(line) if entry.amount == line.amount]
        if len(candidates) > 1:
            candidates.sort(key=lambda entry: -similarity(entry.payee, line.description))
        return candidates[:1]

    def by_similarity(self, line: BankLine) -> list[BookEntry]:
        scored = [
            (similarity(entry.payee, line.description), entry)
            for entry in self.nearby(line)
            if abs(entry.amount - line.amount) <= self.settings.tolerance
        ]
        score, best = max(scored, key=lambda pair: pair[0], default=(0, None))
        return [best] if score >= SIMILARITY else []

    def by_split(self, line: BankLine) -> list[BookEntry]:
        same_sign = [e for e in self.nearby(line) if (e.amount < 0) == (line.amount < 0)]
        candidates = same_sign[:MAX_SPLIT_CANDIDATES]
        for size in range(2, MAX_SPLIT + 1):
            for group in combinations(candidates, size):
                if sum(entry.amount for entry in group) == line.amount:
                    return sorted(group)
        return []


def suspected_duplicates(lines: list[BankLine]) -> list[tuple[BankLine, BankLine]]:
    """Statement lines that repeat an earlier one within a day."""
    return [
        (first, second)
        for first, second in combinations(lines, 2)
        if first.amount == second.amount
        and second.date - first.date <= timedelta(days=1)
        and normalise(first.description) == normalise(second.description)
    ]


def money(amount: Decimal) -> str:
    return f"{amount:,.2f}" if amount >= 0 else f"({-amount:,.2f})"


class Report:
    def __init__(self, document: Document, result: Reconciler):
        self.document = document
        self.result = result

    def heading(self, title: str) -> None:
        print(f"\n{title}\n{'-' * len(title)}")

    def show(self) -> None:
        print("BANK RECONCILIATION")
        if self.document.problems:
            self.heading("Ignored input")
            for problem in self.document.problems:
                print(problem)
        self.show_matches()
        self.show_open("On the statement but not in the book", self.result.bank,
                       lambda line: line.description)
        self.show_open("In the book but not on the statement", self.result.book,
                       lambda entry: f"{entry.ref} {entry.payee}")
        if duplicates := suspected_duplicates(self.document.bank):
            self.heading("Possible duplicate charges")
            for first, second in duplicates:
                print(f"lines {first.number} and {second.number}: "
                      f"{money(first.amount)} {first.description}")
        self.show_summary()

    def show_matches(self) -> None:
        self.heading("Matched")
        for match in self.result.matches:
            refs = "+".join(entry.ref for entry in match.entries)
            note = f"  off by {money(match.difference)}" if match.difference else ""
            label = textwrap.shorten(match.bank.description, 26, placeholder="...")
            print(f"{match.bank.date}  {money(match.bank.amount):>12}  {label:<26}"
                  f"  {match.method:<9}  {refs}{note}")

    def show_open(self, title: str, items: list, describe) -> None:
        self.heading(title)
        for item in items:
            print(f"{item.date}  {money(item.amount):>12}  {describe(item)}")
        print(f"{'total':<10}  {money(sum((i.amount for i in items), Decimal(0))):>12}")

    def show_summary(self) -> None:
        settings, result = self.document.settings, self.result
        self.heading("Summary")
        bank_total = settings.opening + sum(line.amount for line in self.document.bank)
        book_total = settings.opening + sum(entry.amount for entry in self.document.book)
        rows = [
            ("balance per statement lines", bank_total),
            ("less items missing from the book", -sum(line.amount for line in result.bank)),
            ("plus outstanding book entries", sum(entry.amount for entry in result.book)),
            ("less differences in matched items", -sum(m.difference for m in result.matches)),
        ]
        for label, amount in rows:
            print(f"{label:<36}{money(amount):>12}")
        print(f"{'balance per book':<36}{money(book_total):>12}")
        # Each matched, open or differing amount is counted once, so the
        # adjusted statement balance must agree with the book by construction.
        assert sum(amount for _, amount in rows) == book_total
        if settings.closing is None:
            print("no closing balance given, statement not verified")
        elif settings.closing == bank_total:
            print("statement adds up to its closing balance")
        else:
            gap = money(settings.closing - bank_total)
            print(f"WARNING: closing balance {money(settings.closing)} is off by {gap}")


def main() -> None:
    document = Document(sys.stdin)
    result = Reconciler(document)
    result.run()
    Report(document, result).show()


if __name__ == "__main__":
    main()
