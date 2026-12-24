"""Library lending desk: loans, renewals, reservations and fines.

Input is a command script, one command per line.  Blank lines and lines
starting with '#' are ignored.  Every command carries its own dates, so
the program never looks at the system clock.

    book ISBN "Title" COPIES
    member ID "Name" adult|child|staff
    day YYYY-MM-DD
    lend MEMBER ISBN
    return MEMBER ISBN
    renew MEMBER ISBN
    reserve MEMBER ISBN
    cancel MEMBER ISBN
    pay MEMBER AMOUNT
    report members|books|overdue
"""

from __future__ import annotations

import shlex
import sys
from collections import deque
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from enum import Enum

PENNY = Decimal("0.01")
BLOCK_THRESHOLD = Decimal("5.00")
HOLD_DAYS = 3
MAX_RENEWALS = 2


class DeskError(Exception):
    """A command that cannot be carried out; the message is shown to staff."""


@dataclass(frozen=True)
class Terms:
    loan_days: int
    max_loans: int
    daily_fine: Decimal
    fine_cap: Decimal


class Category(Enum):
    ADULT = Terms(21, 4, Decimal("0.20"), Decimal("8.00"))
    CHILD = Terms(28, 3, Decimal("0.05"), Decimal("2.00"))
    STAFF = Terms(42, 6, Decimal("0.00"), Decimal("0.00"))

    @property
    def terms(self) -> Terms:
        return self.value


@dataclass
class Loan:
    member: Member
    book: Book
    due: date
    renewals: int = 0

    def days_late(self, today: date) -> int:
        return max(0, (today - self.due).days)

    def fine(self, today: date) -> Decimal:
        terms = self.member.category.terms
        return min(terms.daily_fine * self.days_late(today), terms.fine_cap)


@dataclass
class Member:
    ident: str
    name: str
    category: Category
    owed: Decimal = Decimal("0.00")
    loans: dict[str, Loan] = field(default_factory=dict)


@dataclass
class Hold:
    member: Member
    expires: date | None = None  # set once a copy is waiting on the shelf


@dataclass
class Book:
    isbn: str
    title: str
    copies: int
    out: int = 0
    queue: deque[Hold] = field(default_factory=deque)
    times_lent: int = 0

    @property
    def set_aside(self) -> int:
        return sum(1 for hold in self.queue if hold.expires is not None)

    @property
    def available(self) -> int:
        return self.copies - self.out - self.set_aside

    def hold_for(self, member: Member) -> Hold | None:
        return next((h for h in self.queue if h.member is member), None)


class Library:
    def __init__(self) -> None:
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.today: date | None = None
        self.collected = Decimal("0.00")

    # -- lookups ---------------------------------------------------------

    def book(self, isbn: str) -> Book:
        try:
            return self.books[isbn]
        except KeyError:
            raise DeskError(f"no book with ISBN {isbn}") from None

    def member(self, ident: str) -> Member:
        try:
            return self.members[ident]
        except KeyError:
            raise DeskError(f"no member {ident}") from None

    def require_date(self) -> date:
        if self.today is None:
            raise DeskError("set the date with 'day' first")
        return self.today

    # -- catalogue -------------------------------------------------------

    def add_book(self, isbn: str, title: str, copies: str) -> str:
        if isbn in self.books:
            raise DeskError(f"ISBN {isbn} is already catalogued")
        if not copies.isdecimal() or int(copies) == 0:
            raise DeskError(f"copies must be a positive whole number, not {copies!r}")
        self.books[isbn] = Book(isbn, title, int(copies))
        return f"catalogued '{title}' x{copies}"

    def add_member(self, ident: str, name: str, category: str) -> str:
        if ident in self.members:
            raise DeskError(f"member {ident} already exists")
        try:
            kind = Category[category.upper()]
        except KeyError:
            choices = ", ".join(c.name.lower() for c in Category)
            raise DeskError(f"category must be one of {choices}") from None
        self.members[ident] = Member(ident, name, kind)
        return f"registered {name} ({kind.name.lower()})"

    # -- circulation -----------------------------------------------------

    def set_day(self, text: str) -> str:
        try:
            new_day = date.fromisoformat(text)
        except ValueError:
            raise DeskError(f"bad date {text!r}") from None
        if self.today is not None and new_day < self.today:
            raise DeskError("the calendar cannot run backwards")
        self.today = new_day
        notes = [f"date is now {new_day:%a %d %b %Y}"]
        notes.extend(self._expire_holds())
        return "\n  ".join(notes)

    def _expire_holds(self) -> list[str]:
        notes = []
        for book in self.books.values():
            lapsed = [h for h in book.queue if h.expires and h.expires < self.today]
            for hold in lapsed:
                book.queue.remove(hold)
                notes.append(f"hold lapsed: {hold.member.name} for '{book.title}'")
            notes.extend(self._offer_copies(book))
        return notes

    def _offer_copies(self, book: Book) -> list[str]:
        notes = []
        for hold in book.queue:
            if book.available <= 0:
                break
            if hold.expires is None:
                hold.expires = self.today + timedelta(days=HOLD_DAYS)
                notes.append(
                    f"ready: '{book.title}' held for {hold.member.name} "
                    f"until {hold.expires}"
                )
        return notes

    def lend(self, ident: str, isbn: str) -> str:
        today = self.require_date()
        member, book = self.member(ident), self.book(isbn)
        terms = member.category.terms
        if member.owed > BLOCK_THRESHOLD:
            raise DeskError(f"{member.name} owes {member.owed}; pay before borrowing")
        if isbn in member.loans:
            raise DeskError(f"{member.name} already has '{book.title}'")
        if len(member.loans) >= terms.max_loans:
            raise DeskError(f"{member.name} is at the limit of {terms.max_loans} loans")
        hold = book.hold_for(member)
        if hold and hold.expires:
            book.queue.remove(hold)
        elif book.available <= 0:
            raise DeskError(f"no free copy of '{book.title}'")
        elif hold:
            book.queue.remove(hold)
        due = today + timedelta(days=terms.loan_days)
        member.loans[isbn] = Loan(member, book, due)
        book.out += 1
        book.times_lent += 1
        return f"lent '{book.title}' to {member.name}, due {due}"

    def give_back(self, ident: str, isbn: str) -> str:
        today = self.require_date()
        member, book = self.member(ident), self.book(isbn)
        loan = member.loans.pop(isbn, None)
        if loan is None:
            raise DeskError(f"{member.name} does not have '{book.title}'")
        book.out -= 1
        fine = loan.fine(today)
        member.owed += fine
        lines = [f"returned '{book.title}' from {member.name}"]
        if days := loan.days_late(today):
            lines.append(f"{days} day(s) late, fine {fine.quantize(PENNY)}")
        lines.extend(self._offer_copies(book))
        return "\n  ".join(lines)

    def renew(self, ident: str, isbn: str) -> str:
        today = self.require_date()
        member, book = self.member(ident), self.book(isbn)
        if (loan := member.loans.get(isbn)) is None:
            raise DeskError(f"{member.name} does not have '{book.title}'")
        if loan.renewals >= MAX_RENEWALS:
            raise DeskError("no renewals left on this loan")
        if book.queue:
            raise DeskError(f"'{book.title}' is reserved by someone else")
        if loan.days_late(today):
            raise DeskError("overdue items cannot be renewed")
        loan.due += timedelta(days=member.category.terms.loan_days)
        loan.renewals += 1
        return f"renewed '{book.title}', now due {loan.due}"

    def reserve(self, ident: str, isbn: str) -> str:
        self.require_date()
        member, book = self.member(ident), self.book(isbn)
        if isbn in member.loans:
            raise DeskError(f"{member.name} already has '{book.title}'")
        if book.hold_for(member):
            raise DeskError(f"{member.name} is already in the queue")
        if book.available > 0:
            raise DeskError(f"'{book.title}' is on the shelf; just lend it")
        book.queue.append(Hold(member))
        return f"reserved '{book.title}' for {member.name}, position {len(book.queue)}"

    def cancel(self, ident: str, isbn: str) -> str:
        self.require_date()
        member, book = self.member(ident), self.book(isbn)
        if (hold := book.hold_for(member)) is None:
            raise DeskError(f"{member.name} has no reservation on '{book.title}'")
        book.queue.remove(hold)
        return "\n  ".join([f"cancelled for {member.name}", *self._offer_copies(book)])

    def pay(self, ident: str, amount: str) -> str:
        member = self.member(ident)
        try:
            value = Decimal(amount).quantize(PENNY)
        except InvalidOperation:
            raise DeskError(f"{amount!r} is not an amount of money") from None
        if not value.is_finite() or value <= 0:
            raise DeskError("payment must be positive")
        if value > member.owed:
            raise DeskError(f"{member.name} only owes {member.owed:.2f}")
        member.owed -= value
        self.collected += value
        return f"received {value} from {member.name}, balance {member.owed:.2f}"

    # -- reports ---------------------------------------------------------

    def report(self, what: str) -> str:
        match what:
            case "members":
                rows = [
                    f"{m.ident:<5}{m.name:<18}{len(m.loans):>2} loans  owes {m.owed:>6.2f}"
                    for m in self.members.values()
                ]
            case "books":
                rows = [
                    f"{b.title:<28.28} {b.available}/{b.copies} free  "
                    f"queue {len(b.queue)}  lent {b.times_lent}x"
                    for b in sorted(self.books.values(), key=lambda b: b.title.casefold())
                ]
            case "overdue":
                today = self.require_date()
                late = [
                    loan
                    for m in self.members.values()
                    for loan in m.loans.values()
                    if loan.days_late(today)
                ]
                late.sort(key=lambda loan: (loan.due, loan.member.ident, loan.book.isbn))
                rows = [
                    f"{loan.member.name:<18}{loan.book.title:<28.28} "
                    f"{loan.days_late(today):>3}d  accruing {loan.fine(today):.2f}"
                    for loan in late
                ]
            case _:
                raise DeskError(f"unknown report {what!r}")
        return "\n  ".join([f"-- {what} --", *(rows or ["(nothing to show)"])])


def dispatch(library: Library, words: list[str]) -> str:
    match words:
        case ["book", isbn, title, copies]:
            return library.add_book(isbn, title, copies)
        case ["member", ident, name, category]:
            return library.add_member(ident, name, category)
        case ["day", when]:
            return library.set_day(when)
        case ["lend" | "return" | "renew" | "reserve" | "cancel" as verb, who, isbn]:
            action = {
                "lend": library.lend,
                "return": library.give_back,
                "renew": library.renew,
                "reserve": library.reserve,
                "cancel": library.cancel,
            }[verb]
            return action(who, isbn)
        case ["pay", who, amount]:
            return library.pay(who, amount)
        case ["report", what]:
            return library.report(what)
        case [verb, *_]:
            raise DeskError(f"cannot understand {verb!r} command")
        case _:
            raise DeskError("empty command")


def main() -> None:
    library = Library()
    errors = 0
    for number, line in enumerate(sys.stdin, start=1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            print(f"{number:>3}: {dispatch(library, shlex.split(line))}")
        except (DeskError, ValueError) as exc:
            errors += 1
            print(f"{number:>3}: ERROR {exc}")
    print(f"\nfines collected {library.collected:.2f}; {errors} command(s) rejected")


if __name__ == "__main__":
    main()
