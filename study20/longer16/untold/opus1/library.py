"""Keep the books, members and loans of a library that lends books.

Commands are read from standard input, one per line; the answers are printed.
Money is kept as a whole number of hundredths everywhere.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

HOLD_OPEN_DAYS = 3
ADVICE_COUNT = 3


class CommandError(Exception):
    """A command failed; the text is the message to print."""


# ---------------------------------------------------------------- fields

NAME_PATTERN = re.compile(r"[a-z][a-z0-9-]{0,11}")
AMOUNT_PATTERN = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?")


def name(text):
    if not NAME_PATTERN.fullmatch(text):
        raise ValueError(text)
    return text


def any_word(text):
    return text


def number(low, high):
    def parse(text):
        if not re.fullmatch(r"[0-9]+", text) or not low <= int(text) <= high:
            raise ValueError(text)
        return int(text)
    return parse


def amount(low=0, high=999999):
    def parse(text):
        match = AMOUNT_PATTERN.fullmatch(text)
        if not match:
            raise ValueError(text)
        value = int(match[1]) * 100 + int(match[2] or 0)
        if not low <= value <= high:
            raise ValueError(text)
        return value
    return parse


def choice(*words):
    def parse(text):
        if text not in words:
            raise ValueError(text)
        return text
    return parse


@dataclass
class Form:
    """The fields of a command; `rest` is for one or more further fields."""
    handler: object
    fields: tuple = ()
    rest: object = None

    def parse(self, words):
        fixed = len(self.fields)
        if len(words) < fixed or (len(words) > fixed) != bool(self.rest):
            raise CommandError("wrong number of fields")
        parsers = self.fields + (self.rest,) * (len(words) - fixed)
        values = []
        for parser, word in zip(parsers, words):
            try:
                values.append(parser(word))
            except ValueError:
                raise CommandError(f"bad field {word}") from None
        if self.rest:
            return values[:fixed] + [values[fixed:]]
        return values


# ---------------------------------------------------------------- output

def money_text(value):
    return f"{value // 100}.{value % 100:02}"


def tenths_text(total, count):
    """The mean with one digit after the point, rounded down."""
    if count == 0:
        return "-"
    tenths = total * 10 // count
    return f"{tenths // 10}.{tenths % 10}"


def table_lines(titles, rows, left_columns):
    """Lay out a table; the first `left_columns` columns are left-aligned."""
    entries = [titles] + [[str(entry) for entry in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*entries)]
    lines = []
    for row in entries:
        cells = [
            cell.ljust(width) if i < left_columns else cell.rjust(width)
            for i, (cell, width) in enumerate(zip(row, widths))
        ]
        lines.append(" ".join(cells).rstrip())
    return lines


# ---------------------------------------------------------------- records

@dataclass
class Kind:
    days: int
    times: int
    fee: int


@dataclass
class Group:
    most: int
    percent: int
    limit: int


@dataclass(eq=False)
class Loan:
    member: "Member"
    book: "Book"
    copy: int
    start: int
    due: int
    extended: int = 0


@dataclass
class Hold:
    member: "Member"
    until: int


@dataclass(eq=False)
class Book:
    name: str
    kind: str
    author: str
    price: int
    title: str
    # copy number -> None (on the shelf), a Loan or a Hold; in order of numbers
    copies: dict = field(default_factory=dict)
    copies_ever: int = 0
    waiting: list = field(default_factory=list)
    times_lent: int = 0
    loans_ended: int = 0
    days_ended: int = 0

    def on_shelf(self):
        return [n for n, use in self.copies.items() if use is None]

    def count(self, use_type):
        return sum(isinstance(use, use_type) for use in self.copies.values())

    def held_for(self, member):
        """The number of the copy held for this member, or None."""
        for n, use in self.copies.items():
            if isinstance(use, Hold) and use.member is member:
                return n
        return None

    def search_words(self):
        return [word.lower() for word in self.title.split()] + [self.author]


@dataclass(eq=False)
class Member:
    name: str
    group: str
    loans: dict = field(default_factory=dict)      # book name -> Loan
    borrowed: set = field(default_factory=set)     # names of books, ever
    history: list = field(default_factory=list)
    fees: int = 0
    paid: int = 0

    @property
    def debts(self):
        return self.fees - self.paid


class Calendar:
    """The present day and the days on which the library is open."""

    def __init__(self):
        self.today = 1
        self.open_weekdays = set(range(1, 8))
        self.holidays = set()

    def is_open(self, day):
        weekday = (day - 1) % 7 + 1
        return weekday in self.open_weekdays and day not in self.holidays

    def next_open(self, day):
        """The first open day from this one on, which can be the day itself."""
        while not self.is_open(day):
            day += 1
        return day

    def open_days(self, first, count):
        """The next `count` open days from the day `first` on."""
        days = []
        for _ in range(count):
            first = self.next_open(first)
            days.append(first)
            first += 1
        return days

    def open_days_since(self, day):
        """How many open days there are after `day`, up to and with today."""
        return sum(self.is_open(d) for d in range(day + 1, self.today + 1))


def day_ranges(days):
    """Write ascending days as "1-5, 8"."""
    ranges = []
    for day in days:
        if ranges and ranges[-1][1] == day - 1:
            ranges[-1][1] = day
        else:
            ranges.append([day, day])
    return ", ".join(str(a) if a == b else f"{a}-{b}" for a, b in ranges)


# ---------------------------------------------------------------- library

class Library:
    def __init__(self, out):
        self.out = out
        self.calendar = Calendar()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}

    # ---- finding things

    @staticmethod
    def _find(table, sort, key):
        if key not in table:
            raise CommandError(f"no {sort} {key}")
        return table[key]

    def _book(self, key):
        return self._find(self.books, "book", key)

    def _member(self, key):
        return self._find(self.members, "member", key)

    def _books_by_name(self):
        return [book for _, book in sorted(self.books.items())]

    def _at_the_desk(self, member_name, book_name=None):
        """Check what all dealings with members need: open doors and names."""
        if not self.calendar.is_open(self.today):
            raise CommandError(f"closed on day {self.today}")
        member = self._member(member_name)
        if book_name is None:
            return member
        return member, self._book(book_name)

    @staticmethod
    def _loan(member, book):
        if book.name not in member.loans:
            raise CommandError(f"{member.name} does not have {book.name}")
        return member.loans[book.name]

    # ---- rules

    @property
    def today(self):
        return self.calendar.today

    def _is_late(self, loan):
        return loan.due < self.today

    def _new_due_day(self, book):
        days = self.kinds[book.kind].days
        return self.calendar.next_open(self.today + days)

    def _late_days_and_fee(self, loan):
        days = self.calendar.open_days_since(loan.due)
        rate = self.kinds[loan.book.kind].fee
        percent = self.groups[loan.member.group].percent
        return days, min(days * rate * percent // 100, loan.book.price)

    def _note(self, member, text):
        member.history.append(f"day {self.today}: {text}")

    def _charge(self, member, book, fee):
        if fee:
            member.fees += fee
            self._note(member, f"fee {money_text(fee)} for {book.name}")

    def _free_copy(self, book, copy, prefix=""):
        """Hold a free copy for the first one waiting, or put it on the shelf."""
        if not book.waiting:
            book.copies[copy] = None
            return
        member = book.waiting.pop(0)
        until = self.calendar.open_days(self.today + 1, HOLD_OPEN_DAYS)[-1]
        book.copies[copy] = Hold(member, until)
        self.out(f"{prefix}copy {copy} of {book.name} held for {member.name} "
                 f"until day {until}")

    def _end_loan(self, loan):
        book = loan.book
        del loan.member.loans[book.name]
        book.loans_ended += 1
        book.days_ended += self.today - loan.start

    # ---- setting up

    def kind(self, key, days, times, fee):
        self.kinds[key] = Kind(days, times, fee)

    def group(self, key, most, percent, limit):
        self.groups[key] = Group(most, percent, limit)

    def book(self, key, kind, author, price, count, words):
        if key in self.books:
            raise CommandError(f"book {key} is there already")
        self._find(self.kinds, "kind", kind)
        self.books[key] = Book(key, kind, author, price, " ".join(words))
        self.copies(key, count)

    def copies(self, key, count):
        book = self._book(key)
        for _ in range(count):
            book.copies_ever += 1
            self._free_copy(book, book.copies_ever)

    def remove(self, key, copy):
        book = self._book(key)
        if copy not in book.copies:
            raise CommandError(f"no copy {copy} of {key}")
        if book.copies[copy] is not None:
            raise CommandError(f"copy {copy} is not on the shelf")
        del book.copies[copy]

    def member(self, key, group):
        self._find(self.groups, "group", group)
        if key in self.members:
            self.members[key].group = group
        else:
            self.members[key] = Member(key, group)

    # ---- days

    def weekday(self, weekday, word):
        open_weekdays = self.calendar.open_weekdays
        if word == "open":
            open_weekdays.add(weekday)
        elif open_weekdays == {weekday}:
            raise CommandError("no weekday would be open")
        else:
            open_weekdays.discard(weekday)

    def holiday(self, day):
        if day < self.today:
            raise CommandError(f"day {day} is over")
        self.calendar.holidays.add(day)

    def show_calendar(self, count):
        days = self.calendar.open_days(self.today, count)
        self.out(f"open: {day_ranges(days)}")

    def day(self, day):
        if day <= self.today:
            raise CommandError(f"day {day} is over")
        while self.today < day:
            self.calendar.today += 1
            self._begin_day()

    def _begin_day(self):
        prefix = f"day {self.today}: "
        for book in self._books_by_name():
            for copy, use in list(book.copies.items()):
                if isinstance(use, Hold) and use.until < self.today:
                    self.out(f"{prefix}{use.member.name} did not come "
                             f"for {book.name}")
                    self._free_copy(book, copy, prefix)
        for _, member in sorted(self.members.items()):
            for key, loan in sorted(member.loans.items()):
                if loan.due == self.today - 1:
                    self.out(f"{prefix}{key} of {member.name} is late")

    # ---- dealings with members

    def lend(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts > group.limit:
            raise CommandError(
                f"{member.name} owes {money_text(member.debts)}")
        if any(self._is_late(loan) for loan in member.loans.values()):
            raise CommandError(f"{member.name} has late books")
        if len(member.loans) >= group.most:
            raise CommandError(f"{member.name} has {len(member.loans)} books")
        copy = book.held_for(member)
        if copy is None:
            shelf = book.on_shelf()
            if not shelf:
                raise CommandError(f"no copy of {book.name} is free")
            copy = shelf[0]

        loan = Loan(member, book, copy, self.today, self._new_due_day(book))
        book.copies[copy] = loan
        book.times_lent += 1
        member.loans[book.name] = loan
        member.borrowed.add(book.name)
        self._note(member, f"lent {book.name} until day {loan.due}")
        self.out(f"copy {copy} until day {loan.due}")

    def return_book(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        loan = self._loan(member, book)
        days, fee = self._late_days_and_fee(loan)
        self._end_loan(loan)
        self._note(member, f"returned {book.name}")
        self._charge(member, book, fee)
        if days:
            self.out(f"late by {days} days, fee {money_text(fee)}")
        else:
            self.out("in time")
        self._free_copy(book, loan.copy)

    def extend(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        loan = self._loan(member, book)
        if self._is_late(loan):
            raise CommandError(f"{book.name} is late")
        if book.waiting:
            raise CommandError(
                f"{len(book.waiting)} members wait for {book.name}")
        if loan.extended >= self.kinds[book.kind].times:
            raise CommandError(f"extended {loan.extended} times already")
        due = self._new_due_day(book)
        if due <= loan.due:
            raise CommandError(f"day {due} is not later")
        loan.due = due
        loan.extended += 1
        self._note(member, f"extended {book.name} until day {due}")
        self.out(f"until day {due}")

    def lost(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        loan = self._loan(member, book)
        self._end_loan(loan)
        del book.copies[loan.copy]
        self._note(member, f"lost {book.name}")
        self._charge(member, book, book.price)
        self.out(f"fee {money_text(book.price)}")

    def reserve(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member in book.waiting or book.held_for(member) is not None:
            raise CommandError(
                f"{member.name} has reserved {book.name} already")
        if book.on_shelf():
            raise CommandError(f"a copy of {book.name} is free")
        book.waiting.append(member)
        self.out(f"place {len(book.waiting)}")

    def cancel(self, member_name, book_name):
        member, book = self._at_the_desk(member_name, book_name)
        copy = book.held_for(member)
        if member in book.waiting:
            book.waiting.remove(member)
        elif copy is not None:
            self._free_copy(book, copy)
        else:
            raise CommandError(f"{member.name} has not reserved {book.name}")

    def pay(self, member_name, value):
        member = self._at_the_desk(member_name)
        if value > member.debts:
            raise CommandError(
                f"{member.name} owes only {money_text(member.debts)}")
        member.paid += value
        self._note(member, f"paid {money_text(value)}")
        self.out(f"{member.name} owes {money_text(member.debts)}")

    # ---- questions

    def look(self, key):
        book = self._book(key)
        self.out(f"{key}: {book.title}, by {book.author}, {book.kind}, "
                 f"{money_text(book.price)}")
        for copy, use in book.copies.items():
            if use is None:
                text = "on the shelf"
            elif isinstance(use, Hold):
                text = f"held for {use.member.name} until day {use.until}"
            else:
                late = ", late" if self._is_late(use) else ""
                text = f"lent to {use.member.name} until day {use.due}{late}"
            self.out(f"copy {copy}: {text}")
        if book.waiting:
            names = ", ".join(member.name for member in book.waiting)
            self.out(f"waiting: {names}")
        self.out(f"lent {book.times_lent} times")

    def account(self, key):
        member = self._member(key)
        self.out(f"{key}, {member.group}, owes {money_text(member.debts)}")
        loans = member.loans.values()
        for loan in sorted(loans, key=lambda x: (x.due, x.book.name)):
            text = f"{loan.book.name} copy {loan.copy} until day {loan.due}"
            if loan.extended:
                text += f", extended {loan.extended} times"
            if self._is_late(loan):
                days, fee = self._late_days_and_fee(loan)
                text += f", late by {days} days, fee {money_text(fee)}"
            self.out(text)
        for book in self._books_by_name():
            copy = book.held_for(member)
            if copy is not None:
                until = book.copies[copy].until
                self.out(f"{book.name} is held until day {until}")
            elif member in book.waiting:
                place = book.waiting.index(member) + 1
                self.out(f"{book.name} is reserved, place {place}")

    def history(self, key):
        for line in self._member(key).history or ["no history"]:
            self.out(line)

    def find(self, words):
        def fits(pattern, candidates):
            if pattern.endswith("*"):
                return any(c.startswith(pattern[:-1]) for c in candidates)
            return pattern in candidates

        patterns = [word.lower() for word in words]
        found = False
        for book in self._books_by_name():
            candidates = book.search_words()
            if all(fits(pattern, candidates) for pattern in patterns):
                found = True
                self.out(f"{book.name}: {book.title}, by {book.author}, "
                         f"{len(book.on_shelf())} of {len(book.copies)} "
                         "on the shelf")
        if not found:
            self.out("nothing found")

    def advise(self, key):
        member = self._member(key)
        points = Counter()
        for other in self.members.values():
            common = len(member.borrowed & other.borrowed)
            if other is not member and common:
                for book_name in other.borrowed - member.borrowed:
                    points[book_name] += common
        best = sorted(points.items(), key=lambda item: (-item[1], item[0]))
        for book_name, score in best[:ADVICE_COUNT]:
            self.out(f"{book_name}: {score}")
        if not best:
            self.out("no advice")

    def trail(self, first, last):
        self._member(first)
        self._member(last)
        readers = {}
        for key, member in sorted(self.members.items()):
            for book_name in member.borrowed:
                readers.setdefault(book_name, []).append(key)

        chains = {first: first}
        queue = [first]
        for key in queue:
            if last in chains:
                break
            for book_name in sorted(self.members[key].borrowed):
                for reader in readers[book_name]:
                    if reader not in chains:
                        chains[reader] = (
                            f"{chains[key]} > {book_name} > {reader}")
                        queue.append(reader)
        self.out(chains.get(last, "no trail"))

    # ---- tables

    def _table(self, titles, rows, left_columns=1):
        for line in table_lines(titles.split(), rows, left_columns):
            self.out(line)

    def late(self):
        loans = [loan for member in self.members.values()
                 for loan in member.loans.values() if self._is_late(loan)]
        if not loans:
            self.out("nothing late")
            return
        loans.sort(key=lambda x: (x.due, x.member.name, x.book.name))
        rows = []
        total_days = total_fee = 0
        for loan in loans:
            days, fee = self._late_days_and_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member.name, loan.book.name, loan.due, days,
                         money_text(fee)])
        rows.append(["total", "", "", total_days, money_text(total_fee)])
        self._table("member book due days fee", rows, left_columns=2)

    def shelf(self):
        if not self.books:
            self.out("no books")
            return
        rows = [
            [book.name, len(book.copies), len(book.on_shelf()),
             book.count(Loan), book.count(Hold), len(book.waiting)]
            for book in self._books_by_name()
        ]
        rows.append(["total"] + [sum(c) for c in list(zip(*rows))[1:]])
        self._table("book copies shelf lent held waiting", rows)

    def popular(self, places):
        lent = [book for book in self._books_by_name() if book.times_lent]
        if not lent:
            self.out("no loans")
            return
        lent.sort(key=lambda book: -book.times_lent)
        counts = [book.times_lent for book in lent]
        for book in lent:
            place = counts.index(book.times_lent) + 1
            if place <= places:
                self.out(f"{place}. {book.name}, {book.times_lent} loans")

    def authors(self):
        self._book_statistics("author")

    def show_kinds(self):
        self._book_statistics("kind")

    def _book_statistics(self, attribute):
        """A table of the books that share an author or a kind."""
        if not self.books:
            self.out("no books")
            return
        shares = {}
        for book in self.books.values():
            shares.setdefault(getattr(book, attribute), []).append(book)
        rows = [
            [key, len(books), sum(len(b.copies) for b in books),
             sum(b.times_lent for b in books),
             tenths_text(sum(b.days_ended for b in books),
                         sum(b.loans_ended for b in books))]
            for key, books in sorted(shares.items())
        ]
        self._table(f"{attribute} books copies loans mean", rows)

    def money(self):
        if not self.members:
            self.out("no members")
            return

        def row(title, members):
            sums = (sum(m.fees for m in members), sum(m.paid for m in members),
                    sum(m.debts for m in members))
            return [title, len(members), *map(money_text, sums)]

        everyone = list(self.members.values())
        rows = [row(key, [m for m in everyone if m.group == key])
                for key in sorted(self.groups)]
        rows.append(row("total", everyone))
        self._table("group members fees paid owed", rows)


# ---------------------------------------------------------------- commands

def command_forms(library):
    day = number(1, 9999)
    count = number(1, 99)
    member_and_book = (name, name)
    return {
        "kind": Form(library.kind,
                     (name, number(1, 365), number(0, 9), amount())),
        "group": Form(library.group,
                      (name, count, number(0, 100), amount())),
        "book": Form(library.book,
                     (name, name, name, amount(low=1), count), rest=any_word),
        "copies": Form(library.copies, (name, count)),
        "remove": Form(library.remove, (name, number(1, 9999))),
        "member": Form(library.member, (name, name)),
        "weekday": Form(library.weekday,
                        (number(1, 7), choice("open", "closed"))),
        "holiday": Form(library.holiday, (day,)),
        "calendar": Form(library.show_calendar, (count,)),
        "day": Form(library.day, (day,)),
        "lend": Form(library.lend, member_and_book),
        "return": Form(library.return_book, member_and_book),
        "extend": Form(library.extend, member_and_book),
        "lost": Form(library.lost, member_and_book),
        "reserve": Form(library.reserve, member_and_book),
        "cancel": Form(library.cancel, member_and_book),
        "pay": Form(library.pay, (name, amount(low=1))),
        "look": Form(library.look, (name,)),
        "account": Form(library.account, (name,)),
        "history": Form(library.history, (name,)),
        "find": Form(library.find, rest=any_word),
        "advise": Form(library.advise, (name,)),
        "trail": Form(library.trail, (name, name)),
        "late": Form(library.late),
        "shelf": Form(library.shelf),
        "popular": Form(library.popular, (count,)),
        "authors": Form(library.authors),
        "kinds": Form(library.show_kinds),
        "money": Form(library.money),
    }


def run(text):
    """Do all commands in the text and return the lines of the output."""
    output = []
    forms = command_forms(Library(output.append))
    for line_number, line in enumerate(text.split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            if words[0] not in forms:
                raise CommandError(f"unknown command {words[0]}")
            form = forms[words[0]]
            form.handler(*form.parse(words[1:]))
        except CommandError as error:
            output.append(f"line {line_number}: {error}")
    return output


def main():
    for line in run(sys.stdin.read()):
        print(line)


if __name__ == "__main__":
    main()
