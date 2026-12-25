#!/usr/bin/env python3
"""Keep the books, members and loans of a lending library.

Commands are read from stdin, results and errors are written to stdout.

Layout of this file:
    records     kinds, groups, books, copies, members, loans
    calendar    open days
    library     rules for lending, reserving, paying and passing days
    reports     look, account, find, advise, trail and the tables
    commands    checking fields and dispatching
"""
import re
import sys
from collections import namedtuple

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,11}")
NUMBER_RE = re.compile(r"[0-9]+")
AMOUNT_RE = re.compile(r"([0-9]+)(?:\.([0-9][0-9]))?")


class CommandError(Exception):
    pass


def money(cents):
    return "%d.%02d" % divmod(cents, 100)


# ---------------------------------------------------------------- records

Kind = namedtuple("Kind", "days times fee")
Group = namedtuple("Group", "most percent limit")


class Loan:
    def __init__(self, book, member, copy, day, due):
        self.book = book
        self.member = member
        self.copy = copy
        self.day = day
        self.due = due
        self.extended = 0


class Copy:
    """A copy is on the shelf, lent (loan is set) or held (holder is set)."""

    def __init__(self, number):
        self.number = number
        self.loan = None
        self.holder = None
        self.held_until = None

    @property
    def on_shelf(self):
        return self.loan is None and self.holder is None


class Book:
    def __init__(self, name, kind, author, price, title_words):
        self.name = name
        self.kind = kind
        self.author = author
        self.price = price
        self.title = " ".join(title_words)
        self.copies = {}  # by number, in the order of the numbers
        self.added = 0
        self.queue = []  # members who wait
        self.times_lent = 0
        self.ended_loans = 0
        self.ended_days = 0

    def new_copy(self):
        self.added += 1
        copy = Copy(self.added)
        self.copies[copy.number] = copy
        return copy

    def shelf_copies(self):
        return [c for c in self.copies.values() if c.on_shelf]

    def held_copy(self, member):
        return next((c for c in self.copies.values() if c.holder is member), None)


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.debt = 0
        self.fees = 0
        self.paid = 0
        self.loans = {}  # by book name
        self.borrowed = set()  # names of all books ever borrowed
        self.history = []


# ---------------------------------------------------------------- calendar

class Calendar:
    def __init__(self):
        self.closed_weekdays = set()
        self.holidays = set()

    @staticmethod
    def weekday(day):
        return (day - 1) % 7 + 1

    def is_open(self, day):
        return self.weekday(day) not in self.closed_weekdays and day not in self.holidays

    def open_day_from(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def open_day_after(self, day, count):
        """The count-th open day after the given one."""
        for _ in range(count):
            day = self.open_day_from(day + 1)
        return day

    def open_days_between(self, after, last):
        """How many open days d there are with after < d <= last."""
        if last <= after:
            return 0
        weeks, rest = divmod(last - after, 7)
        count = weeks * (7 - len(self.closed_weekdays))
        count += sum(1 for d in range(after + 1, after + 1 + rest)
                     if self.weekday(d) not in self.closed_weekdays)
        count -= sum(1 for d in self.holidays
                     if after < d <= last and self.weekday(d) not in self.closed_weekdays)
        return count


# ---------------------------------------------------------------- library

class Library:
    def __init__(self):
        self.today = 1
        self.calendar = Calendar()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.prefix = ""  # "day N: " while days are passing

    def say(self, message):
        print(self.prefix + message)

    def record(self, member, event):
        member.history.append("day %d: %s" % (self.today, event))

    # -- loans

    def is_late(self, loan):
        return loan.due < self.today

    def last_day(self, book):
        """The last day of a loan of the book that begins today."""
        return self.calendar.open_day_from(self.today + self.kinds[book.kind].days)

    def late_days_and_fee(self, loan):
        days = self.calendar.open_days_between(loan.due, self.today)
        percent = self.groups[loan.member.group].percent
        fee = days * self.kinds[loan.book.kind].fee * percent // 100
        return days, min(fee, loan.book.price)

    def lend(self, member, book):
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if member.debt > group.limit:
            raise CommandError("%s owes %s" % (member.name, money(member.debt)))
        if any(self.is_late(loan) for loan in member.loans.values()):
            raise CommandError("%s has late books" % member.name)
        if len(member.loans) >= group.most:
            raise CommandError("%s has %d books" % (member.name, len(member.loans)))
        copy = book.held_copy(member) or next(iter(book.shelf_copies()), None)
        if copy is None:
            raise CommandError("no copy of %s is free" % book.name)
        copy.holder = copy.held_until = None
        copy.loan = Loan(book, member, copy, self.today, self.last_day(book))
        member.loans[book.name] = copy.loan
        member.borrowed.add(book.name)
        book.times_lent += 1
        self.record(member, "lent %s until day %d" % (book.name, copy.loan.due))
        self.say("copy %d until day %d" % (copy.number, copy.loan.due))

    def loan_of(self, member, book):
        if book.name not in member.loans:
            raise CommandError("%s does not have %s" % (member.name, book.name))
        return member.loans[book.name]

    def end_loan(self, loan):
        del loan.member.loans[loan.book.name]
        loan.copy.loan = None
        loan.book.ended_loans += 1
        loan.book.ended_days += self.today - loan.day

    def charge(self, member, book, fee):
        if fee:
            member.debt += fee
            member.fees += fee
            self.record(member, "fee %s for %s" % (money(fee), book.name))

    def give_back(self, member, book):
        loan = self.loan_of(member, book)
        days, fee = self.late_days_and_fee(loan)
        self.end_loan(loan)
        self.record(member, "returned " + book.name)
        self.charge(member, book, fee)
        self.say("late by %d days, fee %s" % (days, money(fee)) if days else "in time")
        self.free(book, loan.copy)

    def extend(self, member, book):
        loan = self.loan_of(member, book)
        if self.is_late(loan):
            raise CommandError("%s is late" % book.name)
        if book.queue:
            raise CommandError("%d members wait for %s" % (len(book.queue), book.name))
        if loan.extended >= self.kinds[book.kind].times:
            raise CommandError("extended %d times already" % loan.extended)
        due = self.last_day(book)
        if due <= loan.due:
            raise CommandError("day %d is not later" % due)
        loan.due = due
        loan.extended += 1
        self.record(member, "extended %s until day %d" % (book.name, due))
        self.say("until day %d" % due)

    def lose(self, member, book):
        loan = self.loan_of(member, book)
        self.end_loan(loan)
        del book.copies[loan.copy.number]
        self.record(member, "lost " + book.name)
        self.charge(member, book, book.price)
        self.say("fee " + money(book.price))

    # -- reservations

    def free(self, book, copy):
        """Hold a free copy for the first who waits, or leave it on the shelf."""
        copy.holder = copy.held_until = None
        if book.queue:
            copy.holder = book.queue.pop(0)
            copy.held_until = self.calendar.open_day_after(self.today, 3)
            self.say("copy %d of %s held for %s until day %d"
                     % (copy.number, book.name, copy.holder.name, copy.held_until))

    def reserve(self, member, book):
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if member in book.queue or book.held_copy(member):
            raise CommandError("%s has reserved %s already" % (member.name, book.name))
        if book.shelf_copies():
            raise CommandError("a copy of %s is free" % book.name)
        book.queue.append(member)
        self.say("place %d" % len(book.queue))

    def cancel(self, member, book):
        copy = book.held_copy(member)
        if member in book.queue:
            book.queue.remove(member)
        elif copy:
            self.free(book, copy)
        else:
            raise CommandError("%s has not reserved %s" % (member.name, book.name))

    def pay(self, member, amount):
        if amount > member.debt:
            raise CommandError("%s owes only %s" % (member.name, money(member.debt)))
        member.debt -= amount
        member.paid += amount
        self.record(member, "paid " + money(amount))
        self.say("%s owes %s" % (member.name, money(member.debt)))

    # -- time

    def go_to(self, day):
        if day <= self.today:
            raise CommandError("day %d is over" % day)
        # Nothing is lent or reserved while days pass, so the books stay sorted.
        books = [self.books[name] for name in sorted(self.books)]
        for current in range(self.today + 1, day + 1):
            self.today = current
            self.prefix = "day %d: " % current
            self.release_old_holds(books)
            self.announce_late_loans()
        self.prefix = ""

    def release_old_holds(self, books):
        expired = [(book, copy) for book in books for copy in book.copies.values()
                   if copy.holder and copy.held_until < self.today]
        for book, copy in expired:
            self.say("%s did not come for %s" % (copy.holder.name, book.name))
            self.free(book, copy)

    def announce_late_loans(self):
        late = sorted((member.name, book)
                      for member in self.members.values()
                      for book, loan in member.loans.items()
                      if loan.due == self.today - 1)
        for member, book in late:
            self.say("%s of %s is late" % (book, member))


# ---------------------------------------------------------------- reports

def look(library, book):
    print("%s: %s, by %s, %s, %s"
          % (book.name, book.title, book.author, book.kind, money(book.price)))
    for copy in book.copies.values():
        if copy.loan:
            state = "lent to %s until day %d" % (copy.loan.member.name, copy.loan.due)
            if library.is_late(copy.loan):
                state += ", late"
        elif copy.holder:
            state = "held for %s until day %d" % (copy.holder.name, copy.held_until)
        else:
            state = "on the shelf"
        print("copy %d: %s" % (copy.number, state))
    if book.queue:
        print("waiting: " + ", ".join(m.name for m in book.queue))
    print("lent %d times" % book.times_lent)


def account(library, member):
    print("%s, %s, owes %s" % (member.name, member.group, money(member.debt)))
    for loan in sorted(member.loans.values(), key=lambda l: (l.due, l.book.name)):
        text = "%s copy %d until day %d" % (loan.book.name, loan.copy.number, loan.due)
        if loan.extended:
            text += ", extended %d times" % loan.extended
        if library.is_late(loan):
            days, fee = library.late_days_and_fee(loan)
            text += ", late by %d days, fee %s" % (days, money(fee))
        print(text)
    for name in sorted(library.books):
        book = library.books[name]
        copy = book.held_copy(member)
        if copy:
            print("%s is held until day %d" % (name, copy.held_until))
        elif member in book.queue:
            print("%s is reserved, place %d" % (name, book.queue.index(member) + 1))


def find(library, words):
    def fits(word, book_words):
        if word.endswith("*"):
            return any(w.startswith(word[:-1]) for w in book_words)
        return word in book_words

    wanted = [w.lower() for w in words]
    found = False
    for name in sorted(library.books):
        book = library.books[name]
        book_words = book.title.lower().split(" ") + [book.author]
        if all(fits(w, book_words) for w in wanted):
            found = True
            print("%s: %s, by %s, %d of %d on the shelf"
                  % (name, book.title, book.author, len(book.shelf_copies()), len(book.copies)))
    if not found:
        print("nothing found")


def advise(library, member):
    points = {}
    for other in library.members.values():
        if other is member:
            continue
        common = len(member.borrowed & other.borrowed)
        if common:
            for book in other.borrowed - member.borrowed:
                points[book] = points.get(book, 0) + common
    if not points:
        print("no advice")
    for book, score in sorted(points.items(), key=lambda item: (-item[1], item[0]))[:3]:
        print("%s: %d" % (book, score))


def trail(library, first, last):
    borrowers = {}
    for name in sorted(library.members):
        for book in library.members[name].borrowed:
            borrowers.setdefault(book, []).append(name)
    chains = {first.name: first.name}
    waiting = [first.name]
    for name in waiting:  # the list grows while it is gone through
        if last.name in chains:
            break
        for book in sorted(library.members[name].borrowed):
            for other in borrowers[book]:
                if other not in chains:
                    chains[other] = "%s > %s > %s" % (chains[name], book, other)
                    waiting.append(other)
    print(chains.get(last.name, "no trail"))


def print_table(titles, rows, names=1):
    """The first `names` columns are left-aligned, the others right-aligned."""
    table = [titles] + [[str(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in table) for i in range(len(titles))]
    for row in table:
        cells = [cell.ljust(width) if i < names else cell.rjust(width)
                 for i, (cell, width) in enumerate(zip(row, widths))]
        print(" ".join(cells).rstrip(" "))


def late_table(library):
    loans = [loan for member in library.members.values() for loan in member.loans.values()
             if library.is_late(loan)]
    if not loans:
        print("nothing late")
        return
    loans.sort(key=lambda l: (l.due, l.member.name, l.book.name))
    rows, total_days, total_fee = [], 0, 0
    for loan in loans:
        days, fee = library.late_days_and_fee(loan)
        total_days += days
        total_fee += fee
        rows.append([loan.member.name, loan.book.name, loan.due, days, money(fee)])
    rows.append(["total", "", "", total_days, money(total_fee)])
    print_table(["member", "book", "due", "days", "fee"], rows, names=2)


def shelf_table(library):
    if not library.books:
        print("no books")
        return
    rows = []
    for name in sorted(library.books):
        book = library.books[name]
        copies = book.copies.values()
        rows.append([name, len(copies), len(book.shelf_copies()),
                     sum(1 for c in copies if c.loan), sum(1 for c in copies if c.holder),
                     len(book.queue)])
    totals = [sum(row[i] for row in rows) for i in range(1, 6)]
    rows.append(["total"] + totals)
    print_table(["book", "copies", "shelf", "lent", "held", "waiting"], rows)


def loans_table(library, column):
    """The tables authors and kinds; column is "author" or "kind"."""
    if not library.books:
        print("no books")
        return
    grouped = {}
    for book in library.books.values():
        grouped.setdefault(getattr(book, column), []).append(book)
    rows = []
    for key in sorted(grouped):
        books = grouped[key]
        ended = sum(b.ended_loans for b in books)
        days = sum(b.ended_days for b in books)
        mean = "%d.%d" % divmod(days * 10 // ended, 10) if ended else "-"
        rows.append([key, len(books), sum(len(b.copies) for b in books),
                     sum(b.times_lent for b in books), mean])
    print_table([column, "books", "copies", "loans", "mean"], rows)


def money_table(library):
    if not library.members:
        print("no members")
        return
    sums = {name: [0, 0, 0, 0] for name in library.groups}
    for member in library.members.values():
        row = sums[member.group]
        for i, value in enumerate((1, member.fees, member.paid, member.debt)):
            row[i] += value
    rows = [[name] + sums[name] for name in sorted(sums)]
    rows.append(["total"] + [sum(row[i] for row in rows) for i in range(1, 5)])
    for row in rows:
        row[2:] = [money(v) for v in row[2:]]
    print_table(["group", "members", "fees", "paid", "owed"], rows)


def popular(library, most):
    lent = sorted((-b.times_lent, b.name) for b in library.books.values() if b.times_lent)
    if not lent:
        print("no loans")
        return
    place = 0
    previous = None
    for position, (times, name) in enumerate(lent, 1):
        if times != previous:
            place, previous = position, times
        if place > most:
            break
        print("%d. %s, %d loans" % (place, name, -times))


# ---------------------------------------------------------------- commands

def name_field(field):
    return field if NAME_RE.fullmatch(field) else None


def number_field(low, high):
    def convert(field):
        if not NUMBER_RE.fullmatch(field):
            return None
        digits = field.lstrip("0") or "0"
        if len(digits) > 4 or not low <= int(digits) <= high:
            return None
        return int(digits)
    return convert


def amount_field(low):
    """An amount of money from low cents to 9999.99, converted to cents."""
    def convert(field):
        match = AMOUNT_RE.fullmatch(field)
        if not match:
            return None
        whole = match.group(1).lstrip("0") or "0"
        if len(whole) > 4:
            return None
        cents = int(whole) * 100 + int(match.group(2) or 0)
        return cents if cents >= low else None
    return convert


def open_or_closed(field):
    return field if field in ("open", "closed") else None


def any_field(field):
    return field


DAY = number_field(1, 9999)
COUNT = number_field(1, 99)

# Each form is a list of (what it is, converter).  "kind", "group", "member" and
# "book" must name something that is there; "new" and "other" need not.
MEMBER = ("member", name_field)
BOOK = ("book", name_field)
NEW = ("new", name_field)


def other(convert):
    return ("other", convert)


COMMAND_FORMS = {
    "kind": [NEW, other(number_field(1, 365)), other(number_field(0, 9)), other(amount_field(0))],
    "group": [NEW, other(COUNT), other(number_field(0, 100)), other(amount_field(0))],
    "book": [NEW, ("kind", name_field), other(name_field), other(amount_field(1)), other(COUNT)],
    "copies": [BOOK, other(COUNT)],
    "remove": [BOOK, other(number_field(1, 9999))],
    "member": [NEW, ("group", name_field)],
    "weekday": [other(number_field(1, 7)), other(open_or_closed)],
    "holiday": [other(DAY)],
    "calendar": [other(COUNT)],
    "day": [other(DAY)],
    "lend": [MEMBER, BOOK],
    "return": [MEMBER, BOOK],
    "extend": [MEMBER, BOOK],
    "lost": [MEMBER, BOOK],
    "reserve": [MEMBER, BOOK],
    "cancel": [MEMBER, BOOK],
    "pay": [MEMBER, other(amount_field(1))],
    "look": [BOOK],
    "account": [MEMBER],
    "history": [MEMBER],
    "find": [],
    "advise": [MEMBER],
    "trail": [MEMBER, MEMBER],
    "late": [],
    "shelf": [],
    "popular": [other(COUNT)],
    "authors": [],
    "kinds": [],
    "money": [],
}
# Commands that take one or more further words.
WITH_WORDS = ("book", "find")
NEED_OPEN = ("lend", "return", "extend", "lost", "reserve", "cancel", "pay")


class Interpreter:
    def __init__(self):
        self.library = Library()

    def execute(self, command, fields):
        if command not in COMMAND_FORMS:
            raise CommandError("unknown command " + command)
        form = COMMAND_FORMS[command]
        if command in WITH_WORDS:
            if len(fields) <= len(form):
                raise CommandError("wrong number of fields")
        elif len(fields) != len(form):
            raise CommandError("wrong number of fields")

        values = []
        for (_, convert), field in zip(form, fields):
            value = convert(field)
            if value is None:
                raise CommandError("bad field " + field)
            values.append(value)

        library = self.library
        if command in NEED_OPEN and not library.calendar.is_open(library.today):
            raise CommandError("closed on day %d" % library.today)
        if command == "book" and values[0] in library.books:
            raise CommandError("book %s is there already" % values[0])

        # Replace the names of things that must be there by the things.
        tables = {"kind": library.kinds, "group": library.groups,
                  "member": library.members, "book": library.books}
        for i, (what, _) in enumerate(form):
            if what in tables:
                if values[i] not in tables[what]:
                    raise CommandError("no %s %s" % (what, values[i]))
                if what in ("member", "book"):  # kinds and groups stay names
                    values[i] = tables[what][values[i]]

        if command in WITH_WORDS:
            values.append(fields[len(form):])
        getattr(self, "command_" + command)(*values)

    def command_kind(self, name, days, times, fee):
        self.library.kinds[name] = Kind(days, times, fee)

    def command_group(self, name, most, percent, limit):
        self.library.groups[name] = Group(most, percent, limit)

    def command_book(self, name, kind, author, price, count, title_words):
        book = Book(name, kind, author, price, title_words)
        for _ in range(count):
            book.new_copy()
        self.library.books[name] = book

    def command_copies(self, book, count):
        for copy in [book.new_copy() for _ in range(count)]:
            self.library.free(book, copy)

    def command_remove(self, book, number):
        copy = book.copies.get(number)
        if copy is None:
            raise CommandError("no copy %d of %s" % (number, book.name))
        if not copy.on_shelf:
            raise CommandError("copy %d is not on the shelf" % number)
        del book.copies[number]

    def command_member(self, name, group):
        if name in self.library.members:
            self.library.members[name].group = group
        else:
            self.library.members[name] = Member(name, group)

    def command_weekday(self, number, word):
        closed = self.library.calendar.closed_weekdays
        if word == "open":
            closed.discard(number)
        elif len(closed | {number}) == 7:
            raise CommandError("no weekday would be open")
        else:
            closed.add(number)

    def command_holiday(self, day):
        if day < self.library.today:
            raise CommandError("day %d is over" % day)
        self.library.calendar.holidays.add(day)

    def command_calendar(self, count):
        calendar = self.library.calendar
        day = calendar.open_day_from(self.library.today)
        runs = [[day, day]]
        for _ in range(count - 1):
            day = calendar.open_day_from(day + 1)
            if day == runs[-1][1] + 1:
                runs[-1][1] = day
            else:
                runs.append([day, day])
        print("open: " + ", ".join(
            str(a) if a == b else "%d-%d" % (a, b) for a, b in runs))

    def command_day(self, day):
        self.library.go_to(day)

    def command_lend(self, member, book):
        self.library.lend(member, book)

    def command_return(self, member, book):
        self.library.give_back(member, book)

    def command_extend(self, member, book):
        self.library.extend(member, book)

    def command_lost(self, member, book):
        self.library.lose(member, book)

    def command_reserve(self, member, book):
        self.library.reserve(member, book)

    def command_cancel(self, member, book):
        self.library.cancel(member, book)

    def command_pay(self, member, amount):
        self.library.pay(member, amount)

    def command_look(self, book):
        look(self.library, book)

    def command_account(self, member):
        account(self.library, member)

    def command_history(self, member):
        print("\n".join(member.history) if member.history else "no history")

    def command_find(self, words):
        find(self.library, words)

    def command_advise(self, member):
        advise(self.library, member)

    def command_trail(self, first, last):
        trail(self.library, first, last)

    def command_late(self):
        late_table(self.library)

    def command_shelf(self):
        shelf_table(self.library)

    def command_popular(self, most):
        popular(self.library, most)

    def command_authors(self):
        loans_table(self.library, "author")

    def command_kinds(self):
        loans_table(self.library, "kind")

    def command_money(self):
        money_table(self.library)

    def run(self, source):
        for number, text in enumerate(source.split("\n"), 1):
            words = text.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.execute(words[0], words[1:])
            except CommandError as error:
                print("line %d: %s" % (number, error))


def main():
    Interpreter().run(sys.stdin.read())


if __name__ == "__main__":
    main()
