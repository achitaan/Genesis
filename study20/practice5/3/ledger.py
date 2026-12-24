"""Double-entry ledger: accounts, balanced journal entries and reports.

Commands (one per line; lines starting with '#' are comments):
  account CODE TYPE NAME...        TYPE is asset|liability|equity|income|expense
  entry DATE DESCRIPTION...        start a journal entry
    debit CODE AMOUNT
    credit CODE AMOUNT
  post                             post the open entry (must balance)
  cancel                           discard the open entry
  reverse NUMBER DATE              post the mirror image of an earlier entry
  close DATE                       forbid entries dated on or before DATE
  balance CODE
  statement CODE
  trial
  income
  sheet
"""

from __future__ import annotations

import sys
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from enum import Enum

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


class LedgerError(Exception):
    """A command that cannot be carried out."""


class Kind(Enum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"

    @property
    def debit_normal(self) -> bool:
        return self in (Kind.ASSET, Kind.EXPENSE)


@dataclass(frozen=True)
class Line:
    code: str
    amount: Decimal  # positive is a debit, negative a credit


@dataclass
class Entry:
    when: date
    memo: str
    lines: list[Line] = field(default_factory=list)
    number: int = 0

    @property
    def difference(self) -> Decimal:
        return sum((line.amount for line in self.lines), ZERO)


@dataclass
class Account:
    code: str
    kind: Kind
    name: str

    def signed(self, raw: Decimal) -> Decimal:
        """Express a debit-positive figure on the account's normal side."""
        return raw if self.kind.debit_normal else -raw


class Ledger:
    def __init__(self) -> None:
        self.accounts: dict[str, Account] = {}
        self.journal: list[Entry] = []
        self.closed_to: date | None = None
        self.reversed: set[int] = set()

    def add_account(self, code: str, kind: str, name: str) -> Account:
        if code in self.accounts:
            raise LedgerError(f"account {code} already exists")
        try:
            account_kind = Kind(kind.lower())
        except ValueError:
            raise LedgerError(f"unknown account type '{kind}'") from None
        account = Account(code, account_kind, name)
        self.accounts[code] = account
        return account

    def account(self, code: str) -> Account:
        if code not in self.accounts:
            raise LedgerError(f"no account {code}")
        return self.accounts[code]

    def check_date(self, when: date) -> None:
        if self.closed_to and when <= self.closed_to:
            raise LedgerError(f"period is closed up to {self.closed_to}")

    def post(self, entry: Entry) -> int:
        if len(entry.lines) < 2:
            raise LedgerError("an entry needs at least two lines")
        if entry.difference != ZERO:
            raise LedgerError(f"entry is out of balance by {money(entry.difference)}")
        self.check_date(entry.when)
        entry.number = len(self.journal) + 1
        self.journal.append(entry)
        return entry.number

    def reverse(self, number: int, when: date) -> int:
        if not 1 <= number <= len(self.journal):
            raise LedgerError(f"no entry number {number}")
        if number in self.reversed:
            raise LedgerError(f"entry {number} was already reversed")
        original = self.journal[number - 1]
        mirror = Entry(
            when,
            f"Reversal of #{number}: {original.memo}",
            [Line(line.code, -line.amount) for line in original.lines],
        )
        new_number = self.post(mirror)
        self.reversed.add(number)
        return new_number

    def raw_balance(self, code: str) -> Decimal:
        return sum(
            (line.amount for e in self.journal for line in e.lines if line.code == code),
            ZERO,
        )

    def totals_by_kind(self, kind: Kind) -> list[tuple[Account, Decimal]]:
        rows = []
        for code in sorted(self.accounts):
            account = self.accounts[code]
            if account.kind is kind:
                value = account.signed(self.raw_balance(code))
                if value:
                    rows.append((account, value))
        return rows


def money(value: Decimal) -> str:
    return f"{value:,.2f}"


def parse_amount(text: str) -> Decimal:
    try:
        value = Decimal(text)
    except InvalidOperation:
        raise LedgerError(f"'{text}' is not an amount") from None
    if not value.is_finite() or value <= 0:
        raise LedgerError("amount must be greater than zero")
    if value > Decimal("1000000000"):
        raise LedgerError("amount is too large")
    if value != value.quantize(CENT):
        raise LedgerError(f"'{text}' has more than two decimals")
    return value.quantize(CENT)


def parse_date(text: str) -> date:
    try:
        return date.fromisoformat(text)
    except ValueError:
        raise LedgerError(f"'{text}' is not a date (YYYY-MM-DD)") from None


class Shell:
    def __init__(self, ledger: Ledger) -> None:
        self.ledger = ledger
        self.pending: Entry | None = None

    def run(self, words: list[str]) -> None:
        name, *args = words
        handler = getattr(self, f"do_{name.lower()}", None)
        if handler is None:
            raise LedgerError(f"unknown command '{name}'")
        handler(args)

    def want(self, args: list[str], count: int, usage: str) -> list[str]:
        if len(args) != count:
            raise LedgerError(f"usage: {usage}")
        return args

    def do_account(self, args: list[str]) -> None:
        if len(args) < 3:
            raise LedgerError("usage: account CODE TYPE NAME")
        self.ledger.add_account(args[0], args[1], " ".join(args[2:]))

    def do_entry(self, args: list[str]) -> None:
        if len(args) < 2:
            raise LedgerError("usage: entry DATE DESCRIPTION")
        if self.pending:
            raise LedgerError("post or cancel the open entry first")
        self.pending = Entry(parse_date(args[0]), " ".join(args[1:]))

    def add_line(self, args: list[str], sign: int, word: str) -> None:
        code, amount = self.want(args, 2, f"{word} CODE AMOUNT")
        if not self.pending:
            raise LedgerError(f"{word} outside an entry")
        self.ledger.account(code)
        self.pending.lines.append(Line(code, sign * parse_amount(amount)))

    def do_debit(self, args: list[str]) -> None:
        self.add_line(args, 1, "debit")

    def do_credit(self, args: list[str]) -> None:
        self.add_line(args, -1, "credit")

    def do_post(self, args: list[str]) -> None:
        self.want(args, 0, "post")
        if not self.pending:
            raise LedgerError("nothing to post")
        number = self.ledger.post(self.pending)
        print(f"posted #{number} {self.pending.when} {self.pending.memo}")
        self.pending = None

    def do_cancel(self, args: list[str]) -> None:
        if not self.pending:
            raise LedgerError("nothing to cancel")
        print(f"cancelled: {self.pending.memo}")
        self.pending = None

    def do_reverse(self, args: list[str]) -> None:
        number, when = self.want(args, 2, "reverse NUMBER DATE")
        if not number.isdecimal():
            raise LedgerError(f"'{number}' is not an entry number")
        new = self.ledger.reverse(int(number), parse_date(when))
        print(f"posted #{new} reversing #{int(number)}")

    def do_close(self, args: list[str]) -> None:
        (when,) = self.want(args, 1, "close DATE")
        day = parse_date(when)
        if self.ledger.closed_to and day < self.ledger.closed_to:
            raise LedgerError("cannot move the closing date backwards")
        self.ledger.closed_to = day
        print(f"books closed through {day}")

    def do_balance(self, args: list[str]) -> None:
        (code,) = self.want(args, 1, "balance CODE")
        account = self.ledger.account(code)
        value = account.signed(self.ledger.raw_balance(code))
        print(f"{code} {account.name}: {money(value)}")

    def do_statement(self, args: list[str]) -> None:
        (code,) = self.want(args, 1, "statement CODE")
        account = self.ledger.account(code)
        print(f"Statement for {code} {account.name}")
        running = ZERO
        for entry in sorted(self.ledger.journal, key=lambda e: (e.when, e.number)):
            for line in entry.lines:
                if line.code != code:
                    continue
                running += account.signed(line.amount)
                side = "Dr" if line.amount > 0 else "Cr"
                print(
                    f"  {entry.when} #{entry.number:<3} {side} "
                    f"{money(abs(line.amount)):>12} {money(running):>12}  {entry.memo}"
                )
        print(f"  closing balance {money(running)}")

    def do_trial(self, args: list[str]) -> None:
        print("Trial balance")
        debits = credits = ZERO
        for code in sorted(self.ledger.accounts):
            raw = self.ledger.raw_balance(code)
            if not raw:
                continue
            left = money(raw) if raw > 0 else ""
            right = money(-raw) if raw < 0 else ""
            debits += max(raw, ZERO)
            credits += max(-raw, ZERO)
            name = self.ledger.accounts[code].name
            print(f"  {code:<6}{name:<24}{left:>14}{right:>14}")
        print(f"  {'':<6}{'TOTAL':<24}{money(debits):>14}{money(credits):>14}")

    def section(self, title: str, kind: Kind) -> Decimal:
        rows = self.ledger.totals_by_kind(kind)
        print(f"  {title}")
        for account, value in rows:
            print(f"    {account.name:<28}{money(value):>14}")
        total = sum((value for _, value in rows), ZERO)
        print(f"    {'Total ' + title.lower():<28}{money(total):>14}")
        return total

    def do_income(self, args: list[str]) -> None:
        print("Income statement")
        earned = self.section("Income", Kind.INCOME)
        spent = self.section("Expenses", Kind.EXPENSE)
        label = "Net profit" if earned >= spent else "Net loss"
        print(f"  {label:<30}{money(abs(earned - spent)):>14}")

    def do_sheet(self, args: list[str]) -> None:
        print("Balance sheet")
        assets = self.section("Assets", Kind.ASSET)
        owed = self.section("Liabilities", Kind.LIABILITY)
        equity = self.section("Equity", Kind.EQUITY)
        profit = sum((v for _, v in self.ledger.totals_by_kind(Kind.INCOME)), ZERO)
        profit -= sum((v for _, v in self.ledger.totals_by_kind(Kind.EXPENSE)), ZERO)
        print(f"  Retained earnings {money(profit):>28}")
        gap = assets - owed - equity - profit
        print("  balanced" if gap == ZERO else f"  OUT OF BALANCE by {money(gap)}")


def main() -> None:
    shell = Shell(Ledger())
    for number, text in enumerate(sys.stdin, 1):
        words = [] if text.lstrip().startswith("#") else text.split()
        if not words:
            continue
        try:
            shell.run(words)
        except LedgerError as problem:
            print(f"line {number}: error: {problem}")
    if shell.pending:
        print(f"warning: entry '{shell.pending.memo}' was never posted")


if __name__ == "__main__":
    main()
