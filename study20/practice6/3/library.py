"""Circulation desk for a small lending library.

Input is a sequence of commands, one per line; '#' starts a comment.

    BOOK <isbn> <copies> <title...>
    MEMBER <id> <adult|child|staff> <name...>
    DATE <yyyy-mm-dd>
    CHECKOUT <member> <isbn>
    RETURN <member> <isbn>
    RENEW <member> <isbn>
    HOLD <member> <isbn>
    CANCEL <member> <isbn>
    PAY <member> <amount>
    REPORT
"""

from __future__ import annotations

import sys
from collections import Counter, deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum
from typing import Callable, Iterable


class LibraryError(Exception):
    """A request the desk has to refuse."""


class Category(Enum):
    ADULT = ("adult", 5, 21, Decimal("0.25"))
    CHILD = ("child", 3, 14, Decimal("0.10"))
    STAFF = ("staff", 10, 42, Decimal("0.00"))

    def __init__(self, label: str, limit: int, days: int, daily_fine: Decimal) -> None:
        self.label = label
        self.limit = limit
        self.days = days
        self.daily_fine = daily_fine

    @classmethod
    def parse(cls, text: str) -> Category:
        for member in cls:
            if member.label == text.lower():
                return member
        raise LibraryError(f"unknown category {text!r}")


FINE_CAP = Decimal("8.00")
BLOCK_THRESHOLD = Decimal("5.00")
MAX_RENEWALS = 2
PICKUP_DAYS = 7


@dataclass
class Loan:
    member_id: str
    isbn: str
    out_on: date
    due_on: date
    renewals: int = 0

    def days_late(self, today: date) -> int:
        return max(0, (today - self.due_on).days)


@dataclass
class Book:
    isbn: str
    title: str
    copies: int
    holds: deque[str] = field(default_factory=deque)
    reserved: dict[str, date] = field(default_factory=dict)
    times_borrowed: int = 0


@dataclass
class Member:
    member_id: str
    name: str
    category: Category
    balance: Decimal = Decimal("0.00")
    loans: dict[str, Loan] = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return self.balance >= BLOCK_THRESHOLD


class Library:
    def __init__(self) -> None:
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.today: date | None = None
        self.log: list[str] = []
        self.refusals: Counter[str] = Counter()

    # ----- lookups -----

    def book(self, isbn: str) -> Book:
        try:
            return self.books[isbn]
        except KeyError:
            raise LibraryError(f"no book with ISBN {isbn}") from None

    def member(self, member_id: str) -> Member:
        try:
            return self.members[member_id]
        except KeyError:
            raise LibraryError(f"no member {member_id}") from None

    def now(self) -> date:
        if self.today is None:
            raise LibraryError("no DATE has been set yet")
        return self.today

    def on_shelf(self, book: Book) -> int:
        out = sum(1 for m in self.members.values() if book.isbn in m.loans)
        return book.copies - out - len(book.reserved)

    def say(self, message: str) -> None:
        stamp = self.today.isoformat() if self.today else "----------"
        self.log.append(f"{stamp}  {message}")

    # ----- catalogue -----

    def add_book(self, isbn: str, copies_text: str, *title: str) -> None:
        if not valid_isbn13(isbn):
            raise LibraryError(f"bad ISBN check digit: {isbn}")
        if not copies_text.isdigit() or int(copies_text) == 0:
            raise LibraryError(f"copy count must be a positive integer, got {copies_text!r}")
        if not title:
            raise LibraryError("a book needs a title")
        copies = int(copies_text)
        if isbn in self.books:
            self.books[isbn].copies += copies
            self.say(f"added {copies} more of '{self.books[isbn].title}'")
            self.fill_holds(self.books[isbn])
        else:
            self.books[isbn] = Book(isbn, " ".join(title), copies)

    def add_member(self, member_id: str, category: str, *name: str) -> None:
        if member_id in self.members:
            raise LibraryError(f"member {member_id} already exists")
        if not name:
            raise LibraryError("a member needs a name")
        self.members[member_id] = Member(member_id, " ".join(name), Category.parse(category))

    # ----- the calendar -----

    def set_date(self, text: str) -> None:
        try:
            new = date.fromisoformat(text)
        except ValueError:
            raise LibraryError(f"bad date {text!r}") from None
        if self.today and new < self.today:
            raise LibraryError(f"date cannot go backwards to {new}")
        self.today = new
        self.expire_reservations()

    def expire_reservations(self) -> None:
        today = self.now()
        for book in self.books.values():
            lapsed = [who for who, until in book.reserved.items() if until < today]
            for who in lapsed:
                del book.reserved[who]
                self.say(f"reservation of '{book.title}' for {who} lapsed")
            if lapsed:
                self.fill_holds(book)

    def fill_holds(self, book: Book) -> None:
        while book.holds and self.on_shelf(book) > 0:
            who = book.holds.popleft()
            until = self.now() + timedelta(days=PICKUP_DAYS)
            book.reserved[who] = until
            self.say(f"'{book.title}' held for {who} until {until}")

    # ----- circulation -----

    def checkout(self, member_id: str, isbn: str) -> None:
        member, book, today = self.member(member_id), self.book(isbn), self.now()
        if member.blocked:
            raise LibraryError(f"{member.name} owes {member.balance}; borrowing is blocked")
        if isbn in member.loans:
            raise LibraryError(f"{member.name} already has '{book.title}'")
        if len(member.loans) >= member.category.limit:
            raise LibraryError(f"{member.name} is at the limit of {member.category.limit} loans")
        if member_id in book.reserved:
            del book.reserved[member_id]
        elif self.on_shelf(book) <= 0:
            raise LibraryError(f"no copy of '{book.title}' is free")
        due = next_open_day(today + timedelta(days=member.category.days))
        member.loans[isbn] = Loan(member_id, isbn, today, due)
        book.times_borrowed += 1
        self.say(f"{member.name} borrowed '{book.title}', due {due}")

    def give_back(self, member_id: str, isbn: str) -> None:
        member, book, today = self.member(member_id), self.book(isbn), self.now()
        loan = member.loans.pop(isbn, None)
        if loan is None:
            raise LibraryError(f"{member.name} does not have '{book.title}'")
        fine = min(FINE_CAP, member.category.daily_fine * loan.days_late(today))
        member.balance += fine
        note = f" ({loan.days_late(today)} days late, fine {fine})" if fine else ""
        self.say(f"{member.name} returned '{book.title}'{note}")
        self.fill_holds(book)

    def renew(self, member_id: str, isbn: str) -> None:
        member, book, today = self.member(member_id), self.book(isbn), self.now()
        loan = member.loans.get(isbn)
        if loan is None:
            raise LibraryError(f"nothing to renew: {member.name} does not have '{book.title}'")
        if book.holds:
            raise LibraryError(f"'{book.title}' has a waiting list")
        if loan.renewals >= MAX_RENEWALS:
            raise LibraryError(f"'{book.title}' was already renewed {MAX_RENEWALS} times")
        if loan.days_late(today):
            raise LibraryError(f"'{book.title}' is overdue and cannot be renewed")
        loan.renewals += 1
        loan.due_on = next_open_day(loan.due_on + timedelta(days=member.category.days))
        self.say(f"{member.name} renewed '{book.title}', now due {loan.due_on}")

    def hold(self, member_id: str, isbn: str) -> None:
        member, book = self.member(member_id), self.book(isbn)
        self.now()
        if isbn in member.loans:
            raise LibraryError(f"{member.name} already has '{book.title}'")
        if member_id in book.holds or member_id in book.reserved:
            raise LibraryError(f"{member.name} is already waiting for '{book.title}'")
        book.holds.append(member_id)
        self.say(f"{member.name} placed a hold on '{book.title}' (position {len(book.holds)})")
        self.fill_holds(book)

    def cancel(self, member_id: str, isbn: str) -> None:
        member, book = self.member(member_id), self.book(isbn)
        if member_id in book.holds:
            book.holds.remove(member_id)
        elif member_id in book.reserved:
            del book.reserved[member_id]
            self.fill_holds(book)
        else:
            raise LibraryError(f"{member.name} has no hold on '{book.title}'")
        self.say(f"{member.name} cancelled the hold on '{book.title}'")

    def pay(self, member_id: str, amount_text: str) -> None:
        member = self.member(member_id)
        try:
            amount = Decimal(amount_text).quantize(Decimal("0.01"))
        except InvalidOperation:
            raise LibraryError(f"bad amount {amount_text!r}") from None
        if amount <= 0:
            raise LibraryError("payment must be positive")
        if amount > member.balance:
            raise LibraryError(f"{member.name} only owes {member.balance}")
        member.balance -= amount
        self.say(f"{member.name} paid {amount}, balance {member.balance}")

    # ----- reporting -----

    def overdue(self) -> Iterable[tuple[int, Member, Loan]]:
        if self.today is None:
            return
        for member in self.members.values():
            for loan in member.loans.values():
                if late := loan.days_late(self.today):
                    yield late, member, loan

    def report(self) -> None:
        self.log.append("")
        self.log.append(f"=== Report as of {self.today or 'no date'} ===")
        for book in sorted(self.books.values(), key=lambda b: (-b.times_borrowed, b.title)):
            waiting = ", ".join(book.holds) or "-"
            self.log.append(
                f"{book.title[:30]:<30} {self.on_shelf(book)}/{book.copies} on shelf  "
                f"borrowed {book.times_borrowed}x  waiting: {waiting}"
            )
        for late, member, loan in sorted(self.overdue(), key=lambda t: (-t[0], t[1].name)):
            self.log.append(f"OVERDUE {late:>3}d  {member.name}: {self.books[loan.isbn].title}")
        owing = [m for m in self.members.values() if m.balance]
        for member in sorted(owing, key=lambda m: m.balance, reverse=True):
            flag = " BLOCKED" if member.blocked else ""
            self.log.append(f"OWES {member.balance:>6}  {member.name}{flag}")
        self.log.append("")


def valid_isbn13(isbn: str) -> bool:
    if len(isbn) != 13 or not isbn.isdigit():
        return False
    return sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(isbn)) % 10 == 0


def next_open_day(day: date) -> date:
    """The library is shut on Sundays, so nothing falls due then."""
    return day + timedelta(days=1) if day.weekday() == 6 else day


def dispatch_table(lib: Library) -> dict[str, tuple[Callable[..., None], int]]:
    # command -> (handler, minimum number of arguments)
    return {
        "BOOK": (lib.add_book, 3),
        "MEMBER": (lib.add_member, 3),
        "DATE": (lib.set_date, 1),
        "CHECKOUT": (lib.checkout, 2),
        "RETURN": (lib.give_back, 2),
        "RENEW": (lib.renew, 2),
        "HOLD": (lib.hold, 2),
        "CANCEL": (lib.cancel, 2),
        "PAY": (lib.pay, 2),
        "REPORT": (lib.report, 0),
    }


def run(lines: Iterable[str]) -> Library:
    lib = Library()
    table = dispatch_table(lib)
    variadic = {"BOOK", "MEMBER"}
    for number, raw in enumerate(lines, 1):
        parts = raw.split("#", 1)[0].split()
        if not parts:
            continue
        command, args = parts[0].upper(), parts[1:]
        try:
            if command not in table:
                raise LibraryError(f"unknown command {command}")
            handler, needed = table[command]
            if len(args) < needed or (command not in variadic and len(args) > needed):
                raise LibraryError(f"{command} takes {needed} argument(s), got {len(args)}")
            handler(*args)
        except LibraryError as problem:
            lib.refusals[command] += 1
            lib.say(f"line {number}: refused: {problem}")
    return lib


def main() -> None:
    lib = run(sys.stdin)
    print("\n".join(lib.log).rstrip())
    if lib.refusals:
        summary = ", ".join(f"{name}={count}" for name, count in sorted(lib.refusals.items()))
        print(f"\nRefused: {sum(lib.refusals.values())} ({summary})")


if __name__ == "__main__":
    main()
