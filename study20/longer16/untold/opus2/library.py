"""Keep the books, members and loans of a library that lends books.

Commands are read from standard input, results and error messages are printed
to standard output.

The program has these parts, from the bottom up:
  fields       checking the fields of commands; amounts of money
  tables       printing tables with aligned columns
  Calendar     the present day and the open days
  records      kinds, groups, books with their copies, members and loans
  Library      lending, returning, reserving and the course of days
  Interpreter  the commands and everything that they print

All money is counted in hundredths.
"""

import re
import sys
from collections import Counter
from dataclasses import dataclass, field

HELD_OPEN_DAYS = 3


class CommandError(Exception):
    """An error message for the user."""


# ---------------------------------------------------------------- fields

def bad_field(word):
    return CommandError(f"bad field {word}")


def name_field(word):
    if not re.fullmatch("[a-z][a-z0-9-]{0,11}", word):
        raise bad_field(word)
    return word


def number_field(low, high):
    def check(word):
        if not re.fullmatch("[0-9]+", word) or not low <= int(word) <= high:
            raise bad_field(word)
        return int(word)
    return check


def amount_field(low):
    def check(word):
        match = re.fullmatch(r"([0-9]+)(?:\.([0-9]{2}))?", word)
        if match:
            amount = int(match.group(1)) * 100 + int(match.group(2) or 0)
            if low <= amount <= 999999:
                return amount
        raise bad_field(word)
    return check


def switch_field(word):
    if word not in ("open", "closed"):
        raise bad_field(word)
    return word


def any_field(word):
    return word


day_field = number_field(1, 9999)
any_amount_field = amount_field(0)
positive_amount_field = amount_field(1)


def check_fields(words, checks, repeat_last=False):
    """Check the words one by one and return their values.

    With repeat_last the last check is for one or more words.
    """
    if repeat_last:
        checks = checks + checks[-1:] * (len(words) - len(checks))
    if len(words) != len(checks):
        raise CommandError("wrong number of fields")
    return [check(word) for word, check in zip(words, checks)]


def show_amount(amount):
    return f"{amount // 100}.{amount % 100:02d}"


# ---------------------------------------------------------------- tables

def table_lines(titles, rows, name_columns=1):
    """Align the columns: the first ones, with names, left, others right."""
    cells = [titles] + [[str(cell) for cell in row] for row in rows]
    widths = [max(map(len, column)) for column in zip(*cells)]
    lines = []
    for row in cells:
        aligned = [
            cell.ljust(width) if index < name_columns else cell.rjust(width)
            for index, (cell, width) in enumerate(zip(row, widths))]
        lines.append(" ".join(aligned).rstrip())
    return lines


def sums(rows):
    """Add up all columns but the first one."""
    return [sum(column) for column in list(zip(*rows))[1:]]


# -------------------------------------------------------------- calendar

class Calendar:
    def __init__(self):
        self.today = 1
        self.closed_weekdays = set()
        self.holidays = set()

    def is_open(self, day):
        return ((day - 1) % 7 + 1 not in self.closed_weekdays
                and day not in self.holidays)

    def next_open_days(self, day, count):
        """Return the first open days from this day on."""
        days = []
        while len(days) < count:
            if self.is_open(day):
                days.append(day)
            day += 1
        return days

    def first_open_day(self, day):
        return self.next_open_days(day, 1)[0]

    def open_days_after(self, day):
        """Count the open days after this day up to today."""
        return sum(self.is_open(other)
                   for other in range(day + 1, self.today + 1))

    def set_weekday(self, weekday, is_open):
        if is_open:
            self.closed_weekdays.discard(weekday)
        elif len(self.closed_weekdays | {weekday}) == 7:
            raise CommandError("no weekday would be open")
        else:
            self.closed_weekdays.add(weekday)


def show_days(days):
    """Print days in order, with days that follow each other as a range."""
    ranges = []
    for day in days:
        if ranges and ranges[-1][1] == day - 1:
            ranges[-1][1] = day
        else:
            ranges.append([day, day])
    return ", ".join(str(first) if first == last else f"{first}-{last}"
                     for first, last in ranges)


# --------------------------------------------------------------- records

@dataclass
class Kind:
    name: str
    days: int
    times: int      # how often a loan can be extended
    fee: int        # for each day


@dataclass
class Group:
    name: str
    most: int       # books at the same time
    percent: int    # of the fees
    limit: int      # of the debts


@dataclass(eq=False)
class Member:
    name: str
    group: Group
    fees: int = 0
    paid: int = 0
    loans: dict = field(default_factory=dict)       # present, by book name
    borrowed: set = field(default_factory=set)      # names of books, ever
    history: list = field(default_factory=list)     # pairs (day, text)

    @property
    def debts(self):
        return self.fees - self.paid


@dataclass(eq=False)
class Loan:
    member: Member
    book: "Book"
    copy: "Copy"
    first_day: int
    last_day: int
    extended: int = 0


@dataclass(eq=False)
class Copy:
    """A copy is lent, or held for a member, or else on the shelf."""
    number: int
    loan: Loan = None
    held_for: Member = None
    held_until: int = None

    @property
    def on_shelf(self):
        return self.loan is None and self.held_for is None


@dataclass(eq=False)
class Book:
    name: str
    kind: Kind
    author: str
    price: int
    title: str
    copies: dict = field(default_factory=dict)      # by number, in order
    last_number: int = 0
    line: list = field(default_factory=list)        # the waiting members
    borrowers: set = field(default_factory=set)     # names of members, ever
    times_lent: int = 0
    loans_ended: int = 0
    days_lent: int = 0                              # by the ended loans

    def shelf_copies(self):
        return [copy for copy in self.copies.values() if copy.on_shelf]

    def copy_held_for(self, member):
        for copy in self.copies.values():
            if copy.held_for is member:
                return copy
        return None

    def counts(self):
        """The numbers of copies, on the shelf, lent, held, and the line."""
        copies = self.copies.values()
        return (len(copies), len(self.shelf_copies()),
                sum(copy.loan is not None for copy in copies),
                sum(copy.held_for is not None for copy in copies),
                len(self.line))


def by_name(records):
    """Return the values of a dictionary in the order of their names."""
    return [records[name] for name in sorted(records)]


# --------------------------------------------------------------- library

class Library:
    """All records and what can be done with them.

    Messages for events that other actions cause go to announce(text).
    """

    def __init__(self, announce):
        self.announce = announce
        self.calendar = Calendar()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}

    # ---- finding things

    @staticmethod
    def find(records, what, name):
        if name not in records:
            raise CommandError(f"no {what} {name}")
        return records[name]

    def find_kind(self, name):
        return self.find(self.kinds, "kind", name)

    def find_group(self, name):
        return self.find(self.groups, "group", name)

    def find_book(self, name):
        return self.find(self.books, "book", name)

    def find_member(self, name):
        return self.find(self.members, "member", name)

    @staticmethod
    def find_loan(member, book):
        if book.name not in member.loans:
            raise CommandError(f"{member.name} does not have {book.name}")
        return member.loans[book.name]

    def all_loans(self):
        return [loan for member in self.members.values()
                for loan in member.loans.values()]

    # ---- kinds, groups, books and members

    def set_kind(self, name, days, times, fee):
        kind = self.kinds.setdefault(name, Kind(name, days, times, fee))
        kind.days, kind.times, kind.fee = days, times, fee

    def set_group(self, name, most, percent, limit):
        group = self.groups.setdefault(
            name, Group(name, most, percent, limit))
        group.most, group.percent, group.limit = most, percent, limit

    def add_book(self, name, kind_name, author, price, count, title):
        if name in self.books:
            raise CommandError(f"book {name} is there already")
        book = Book(name, self.find_kind(kind_name), author, price, title)
        self.books[name] = book
        self.add_copies(book, count)

    def add_copies(self, book, count):
        for _ in range(count):
            book.last_number += 1
            copy = Copy(book.last_number)
            book.copies[copy.number] = copy
            self.free_copy(book, copy)

    def remove_copy(self, book, number):
        if number not in book.copies:
            raise CommandError(f"no copy {number} of {book.name}")
        if not book.copies[number].on_shelf:
            raise CommandError(f"copy {number} is not on the shelf")
        del book.copies[number]

    def set_member(self, name, group_name):
        group = self.find_group(group_name)
        self.members.setdefault(name, Member(name, group)).group = group

    # ---- loans

    def is_late(self, loan):
        return loan.last_day < self.calendar.today

    def new_last_day(self, book):
        return self.calendar.first_open_day(
            self.calendar.today + book.kind.days)

    def late_days_and_fee(self, loan):
        """Return the open days that a loan is late and the fee for them."""
        days = self.calendar.open_days_after(loan.last_day)
        fee = days * loan.book.kind.fee * loan.member.group.percent // 100
        return days, min(fee, loan.book.price)

    def note(self, member, text):
        member.history.append((self.calendar.today, text))

    def lend(self, member, book):
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts > member.group.limit:
            raise CommandError(
                f"{member.name} owes {show_amount(member.debts)}")
        if any(self.is_late(loan) for loan in member.loans.values()):
            raise CommandError(f"{member.name} has late books")
        if len(member.loans) >= member.group.most:
            raise CommandError(
                f"{member.name} has {len(member.loans)} books")
        copy = book.copy_held_for(member)
        if copy is None:
            shelf = book.shelf_copies()
            if not shelf:
                raise CommandError(f"no copy of {book.name} is free")
            copy = shelf[0]
        copy.held_for = copy.held_until = None
        loan = Loan(member, book, copy, self.calendar.today,
                    self.new_last_day(book))
        copy.loan = loan
        member.loans[book.name] = loan
        member.borrowed.add(book.name)
        book.borrowers.add(member.name)
        book.times_lent += 1
        self.note(member, f"lent {book.name} until day {loan.last_day}")
        return loan

    def end_loan(self, loan, action, fee):
        member, book = loan.member, loan.book
        del member.loans[book.name]
        loan.copy.loan = None
        book.loans_ended += 1
        book.days_lent += self.calendar.today - loan.first_day
        member.fees += fee
        self.note(member, f"{action} {book.name}")
        if fee:
            self.note(member, f"fee {show_amount(fee)} for {book.name}")

    def extend(self, member, book):
        loan = self.find_loan(member, book)
        if self.is_late(loan):
            raise CommandError(f"{book.name} is late")
        if book.line:
            raise CommandError(
                f"{len(book.line)} members wait for {book.name}")
        if loan.extended >= book.kind.times:
            raise CommandError(f"extended {loan.extended} times already")
        last_day = self.new_last_day(book)
        if last_day <= loan.last_day:
            raise CommandError(f"day {last_day} is not later")
        loan.last_day = last_day
        loan.extended += 1
        self.note(member, f"extended {book.name} until day {last_day}")
        return loan

    def pay(self, member, amount):
        if amount > member.debts:
            raise CommandError(
                f"{member.name} owes only {show_amount(member.debts)}")
        member.paid += amount
        self.note(member, f"paid {show_amount(amount)}")

    # ---- reserving

    def reserve(self, member, book):
        """Put the member into the line and return the place there."""
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member in book.line or book.copy_held_for(member):
            raise CommandError(
                f"{member.name} has reserved {book.name} already")
        if book.shelf_copies():
            raise CommandError(f"a copy of {book.name} is free")
        book.line.append(member)
        return len(book.line)

    def cancel(self, member, book):
        copy = book.copy_held_for(member)
        if member in book.line:
            book.line.remove(member)
        elif copy is not None:
            self.free_copy(book, copy)
        else:
            raise CommandError(f"{member.name} has not reserved {book.name}")

    def free_copy(self, book, copy):
        """Hold a free copy for the first one in the line, if any."""
        copy.held_for = copy.held_until = None
        if book.line:
            copy.held_for = book.line.pop(0)
            copy.held_until = self.calendar.next_open_days(
                self.calendar.today + 1, HELD_OPEN_DAYS)[-1]
            self.announce(f"copy {copy.number} of {book.name} held for "
                          f"{copy.held_for.name} until day {copy.held_until}")

    # ---- the course of days

    def go_to_day(self, last):
        """Go on day by day, leaving out days on which nothing happens."""
        while self.calendar.today < last:
            self.calendar.today = min(last, self.next_day_with_events())
            self.end_holding()
            self.announce_late_loans()

    def next_day_with_events(self):
        ends = [copy.held_until for book in self.books.values()
                for copy in book.copies.values() if copy.held_for]
        ends += [loan.last_day for loan in self.all_loans()]
        # Things happen on the day after the last day of something.
        return min((end + 1 for end in ends if end >= self.calendar.today),
                   default=float("inf"))

    def end_holding(self):
        for book in by_name(self.books):
            for copy in book.copies.values():
                if copy.held_for and copy.held_until < self.calendar.today:
                    self.announce(
                        f"{copy.held_for.name} did not come for {book.name}")
                    self.free_copy(book, copy)

    def announce_late_loans(self):
        late = [(loan.member.name, loan.book.name)
                for loan in self.all_loans()
                if loan.last_day == self.calendar.today - 1]
        for member_name, book_name in sorted(late):
            self.announce(f"{book_name} of {member_name} is late")


# ----------------------------------------------------- searching members

def advice_points(library, member):
    """Count the points of all books that the member never borrowed."""
    points = Counter()
    for other in library.members.values():
        if other is not member:
            in_common = len(member.borrowed & other.borrowed)
            for book_name in other.borrowed - member.borrowed:
                points[book_name] += in_common
    return {name: number for name, number in points.items() if number}


def find_trail(library, first, last):
    """Return the names of members and books in turn, or None."""
    came_from = {first.name: None}      # member: (member before, book)
    to_visit = [first.name]
    for name in to_visit:               # it grows while going through it
        if name == last.name:
            break
        for book_name in sorted(library.members[name].borrowed):
            for other in sorted(library.books[book_name].borrowers):
                if other not in came_from:
                    came_from[other] = (name, book_name)
                    to_visit.append(other)
    if last.name not in came_from:
        return None
    trail = [last.name]
    while came_from[trail[-1]]:
        name, book_name = came_from[trail[-1]]
        trail += [book_name, name]
    return trail[::-1]


def word_fits(word, book):
    """Does a word of the command find fit the book?"""
    word = word.lower()
    own_words = book.title.lower().split() + [book.author]
    if word.endswith("*"):
        return any(own.startswith(word[:-1]) for own in own_words)
    return word in own_words


# -------------------------------------------------------------- commands

@dataclass
class Line:
    number: int
    words: list


def read_lines(source):
    """Return all lines that are not to be ignored."""
    lines = []
    for number, raw in enumerate(source.split("\n"), 1):
        words = raw.split()
        if words and not words[0].startswith("#"):
            lines.append(Line(number, words))
    return lines


class Interpreter:
    def __init__(self, lines):
        self.lines = lines
        self.output = []
        self.days_go_on = False
        self.library = Library(self.announce)
        self.calendar = self.library.calendar

        library = self.library
        count_field = number_field(1, 99)
        # word: (checks for the fields, function)
        self.commands = {
            "kind": ([name_field, number_field(1, 365), number_field(0, 9),
                      any_amount_field], library.set_kind),
            "group": ([name_field, count_field, number_field(0, 100),
                       any_amount_field], library.set_group),
            "copies": ([name_field, count_field], self.do_copies),
            "remove": ([name_field, number_field(1, 9999)], self.do_remove),
            "member": ([name_field, name_field], library.set_member),
            "weekday": ([number_field(1, 7), switch_field], self.do_weekday),
            "holiday": ([day_field], self.do_holiday),
            "calendar": ([count_field], self.do_calendar),
            "day": ([day_field], self.do_day),
            "look": ([name_field], self.do_look),
            "account": ([name_field], self.do_account),
            "history": ([name_field], self.do_history),
            "advise": ([name_field], self.do_advise),
            "trail": ([name_field, name_field], self.do_trail),
            "late": ([], self.do_late),
            "shelf": ([], self.do_shelf),
            "popular": ([count_field], self.do_popular),
            "authors": ([], self.do_authors),
            "kinds": ([], self.do_kinds),
            "money": ([], self.do_money),
        }
        # The same for commands whose last field can be repeated.
        self.open_commands = {
            "book": ([name_field, name_field, name_field,
                      positive_amount_field, count_field, any_field],
                     self.do_book),
            "find": ([any_field], self.do_find),
        }
        # Commands for the counter, which is closed on some days. Their
        # fields are a member and a book; the functions get the records.
        self.counter_commands = {
            "lend": self.do_lend,
            "return": self.do_return,
            "extend": self.do_extend,
            "lost": self.do_lost,
            "reserve": self.do_reserve,
            "cancel": library.cancel,
        }

    def run(self):
        for line in self.lines:
            try:
                self.execute(line)
            except CommandError as error:
                self.output.append(f"line {line.number}: {error}")
        return self.output

    def execute(self, line):
        word, *fields = line.words
        if word in self.commands:
            checks, function = self.commands[word]
            function(*check_fields(fields, checks))
        elif word in self.open_commands:
            checks, function = self.open_commands[word]
            function(*check_fields(fields, checks, repeat_last=True))
        elif word in self.counter_commands:
            member_name, book_name = check_fields(
                fields, [name_field, name_field])
            self.check_open()
            member = self.library.find_member(member_name)
            book = self.library.find_book(book_name)
            self.counter_commands[word](member, book)
        elif word == "pay":
            member_name, amount = check_fields(
                fields, [name_field, positive_amount_field])
            self.check_open()
            self.do_pay(self.library.find_member(member_name), amount)
        else:
            raise CommandError(f"unknown command {word}")

    def announce(self, text):
        """Print what the library says by itself."""
        if self.days_go_on:
            text = f"day {self.calendar.today}: {text}"
        self.output.append(text)

    def check_open(self):
        today = self.calendar.today
        if not self.calendar.is_open(today):
            raise CommandError(f"closed on day {today}")

    # ---- books and days

    def do_book(self, name, kind_name, author, price, count, *words):
        self.library.add_book(name, kind_name, author, price, count,
                              " ".join(words))

    def do_copies(self, book_name, count):
        self.library.add_copies(self.library.find_book(book_name), count)

    def do_remove(self, book_name, number):
        self.library.remove_copy(self.library.find_book(book_name), number)

    def do_weekday(self, weekday, switch):
        self.calendar.set_weekday(weekday, switch == "open")

    def do_holiday(self, day):
        if day < self.calendar.today:
            raise CommandError(f"day {day} is over")
        self.calendar.holidays.add(day)

    def do_calendar(self, count):
        days = self.calendar.next_open_days(self.calendar.today, count)
        self.output.append(f"open: {show_days(days)}")

    def do_day(self, day):
        if day <= self.calendar.today:
            raise CommandError(f"day {day} is over")
        self.days_go_on = True
        self.library.go_to_day(day)
        self.days_go_on = False

    # ---- at the counter

    def do_lend(self, member, book):
        loan = self.library.lend(member, book)
        self.output.append(
            f"copy {loan.copy.number} until day {loan.last_day}")

    def do_return(self, member, book):
        loan = self.library.find_loan(member, book)
        days, fee = self.library.late_days_and_fee(loan)
        self.library.end_loan(loan, "returned", fee)
        self.output.append(f"late by {days} days, fee {show_amount(fee)}"
                           if days else "in time")
        self.library.free_copy(book, loan.copy)

    def do_extend(self, member, book):
        loan = self.library.extend(member, book)
        self.output.append(f"until day {loan.last_day}")

    def do_lost(self, member, book):
        loan = self.library.find_loan(member, book)
        self.library.end_loan(loan, "lost", book.price)
        del book.copies[loan.copy.number]
        self.output.append(f"fee {show_amount(book.price)}")

    def do_reserve(self, member, book):
        self.output.append(f"place {self.library.reserve(member, book)}")

    def do_pay(self, member, amount):
        self.library.pay(member, amount)
        self.output.append(f"{member.name} owes {show_amount(member.debts)}")

    # ---- one book or member

    def do_look(self, book_name):
        book = self.library.find_book(book_name)
        self.output.append(f"{book.name}: {book.title}, by {book.author}, "
                           f"{book.kind.name}, {show_amount(book.price)}")
        for copy in book.copies.values():
            if copy.loan:
                place = (f"lent to {copy.loan.member.name} "
                         f"until day {copy.loan.last_day}")
                if self.library.is_late(copy.loan):
                    place += ", late"
            elif copy.held_for:
                place = (f"held for {copy.held_for.name} "
                         f"until day {copy.held_until}")
            else:
                place = "on the shelf"
            self.output.append(f"copy {copy.number}: {place}")
        if book.line:
            names = ", ".join(member.name for member in book.line)
            self.output.append(f"waiting: {names}")
        self.output.append(f"lent {book.times_lent} times")

    def do_account(self, member_name):
        member = self.library.find_member(member_name)
        self.output.append(f"{member.name}, {member.group.name}, "
                           f"owes {show_amount(member.debts)}")
        for loan in sorted(member.loans.values(),
                           key=lambda loan: (loan.last_day, loan.book.name)):
            text = (f"{loan.book.name} copy {loan.copy.number} "
                    f"until day {loan.last_day}")
            if loan.extended:
                text += f", extended {loan.extended} times"
            if self.library.is_late(loan):
                days, fee = self.library.late_days_and_fee(loan)
                text += f", late by {days} days, fee {show_amount(fee)}"
            self.output.append(text)
        for book in by_name(self.library.books):
            copy = book.copy_held_for(member)
            if copy:
                self.output.append(
                    f"{book.name} is held until day {copy.held_until}")
            elif member in book.line:
                self.output.append(f"{book.name} is reserved, "
                                   f"place {book.line.index(member) + 1}")

    def do_history(self, member_name):
        member = self.library.find_member(member_name)
        for day, text in member.history:
            self.output.append(f"day {day}: {text}")
        if not member.history:
            self.output.append("no history")

    # ---- searching

    def do_find(self, *words):
        found = [book for book in by_name(self.library.books)
                 if all(word_fits(word, book) for word in words)]
        for book in found:
            self.output.append(
                f"{book.name}: {book.title}, by {book.author}, "
                f"{len(book.shelf_copies())} of {len(book.copies)} "
                "on the shelf")
        if not found:
            self.output.append("nothing found")

    def do_advise(self, member_name):
        member = self.library.find_member(member_name)
        points = advice_points(self.library, member)
        best = sorted(points, key=lambda name: (-points[name], name))
        for name in best[:3]:
            self.output.append(f"{name}: {points[name]}")
        if not points:
            self.output.append("no advice")

    def do_trail(self, first_name, last_name):
        first = self.library.find_member(first_name)
        last = self.library.find_member(last_name)
        trail = find_trail(self.library, first, last)
        self.output.append(" > ".join(trail) if trail else "no trail")

    # ---- tables

    def do_late(self):
        loans = [loan for loan in self.library.all_loans()
                 if self.library.is_late(loan)]
        if not loans:
            self.output.append("nothing late")
            return
        loans.sort(key=lambda loan: (loan.last_day, loan.member.name,
                                     loan.book.name))
        rows = []
        total_days = total_fee = 0
        for loan in loans:
            days, fee = self.library.late_days_and_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member.name, loan.book.name, loan.last_day,
                         days, show_amount(fee)])
        rows.append(["total", "", "", total_days, show_amount(total_fee)])
        self.output += table_lines(
            ["member", "book", "due", "days", "fee"], rows, name_columns=2)

    def do_shelf(self):
        rows = [[book.name, *book.counts()]
                for book in by_name(self.library.books)]
        if not rows:
            self.output.append("no books")
            return
        rows.append(["total"] + sums(rows))
        self.output += table_lines(
            ["book", "copies", "shelf", "lent", "held", "waiting"], rows)

    def do_authors(self):
        self.print_statistics("author", lambda book: book.author)

    def do_kinds(self):
        self.print_statistics("kind", lambda book: book.kind.name)

    def print_statistics(self, title, name_of):
        """Print a table with a line for all books with the same name."""
        shelves = {}
        for book in self.library.books.values():
            shelves.setdefault(name_of(book), []).append(book)
        if not shelves:
            self.output.append("no books")
            return
        rows = []
        for name, books in sorted(shelves.items()):
            ended = sum(book.loans_ended for book in books)
            mean = "-"
            if ended:
                tenths = 10 * sum(book.days_lent for book in books) // ended
                mean = f"{tenths // 10}.{tenths % 10}"
            rows.append([name, len(books),
                         sum(len(book.copies) for book in books),
                         sum(book.times_lent for book in books), mean])
        self.output += table_lines(
            [title, "books", "copies", "loans", "mean"], rows)

    def do_money(self):
        if not self.library.members:
            self.output.append("no members")
            return
        rows = []
        for group in by_name(self.library.groups):
            members = [member for member in self.library.members.values()
                       if member.group is group]
            rows.append([group.name, len(members),
                         sum(member.fees for member in members),
                         sum(member.paid for member in members),
                         sum(member.debts for member in members)])
        rows.append(["total"] + sums(rows))
        self.output += table_lines(
            ["group", "members", "fees", "paid", "owed"],
            [row[:2] + [show_amount(amount) for amount in row[2:]]
             for row in rows])

    def do_popular(self, last_place):
        books = [book for book in self.library.books.values()
                 if book.times_lent]
        books.sort(key=lambda book: (-book.times_lent, book.name))
        place = 0
        for index, book in enumerate(books):
            if index == 0 or book.times_lent < books[index - 1].times_lent:
                place = index + 1
            if place > last_place:
                break
            self.output.append(
                f"{place}. {book.name}, {book.times_lent} loans")
        if not books:
            self.output.append("no loans")


def main():
    for text in Interpreter(read_lines(sys.stdin.read())).run():
        print(text)


if __name__ == "__main__":
    main()
