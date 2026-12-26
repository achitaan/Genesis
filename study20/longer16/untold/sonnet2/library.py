#!/usr/bin/env python3
"""Keep the books, members and loans of a library that lends books.

Money is kept in whole hundredths. Sections: field checks, records, the
library (rules), reports and the command interpreter.
"""
import re
import sys
from collections import deque

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,11}\Z")
AMOUNT_RE = re.compile(r"([0-9]+)(?:\.([0-9]{2}))?\Z")


class Error(Exception):
    """An error message without its line number."""


# ------------------------------------------------------------- field checks

def number(low, high):
    def check(field):
        if not re.match(r"[0-9]+\Z", field) or not low <= int(field) <= high:
            raise Error("bad field " + field)
        return int(field)
    return check


def amount(low):
    def check(field):
        match = AMOUNT_RE.match(field)
        if match:
            value = int(match.group(1)) * 100 + int(match.group(2) or 0)
            if low <= value <= 999999:
                return value
        raise Error("bad field " + field)
    return check


def name(field):
    if not NAME_RE.match(field):
        raise Error("bad field " + field)
    return field


def open_or_closed(field):
    if field not in ("open", "closed"):
        raise Error("bad field " + field)
    return field


def anything(field):
    return field


def money(cents):
    return "%d.%02d" % divmod(cents, 100)


# command -> (checks of the fields, check of one or more further fields)
COMMANDS = {
    "kind": ([name, number(1, 365), number(0, 9), amount(0)], None),
    "group": ([name, number(1, 99), number(0, 100), amount(0)], None),
    "book": ([name, name, name, amount(1), number(1, 99)], anything),
    "copies": ([name, number(1, 99)], None),
    "remove": ([name, number(1, 9999)], None),
    "member": ([name, name], None),
    "weekday": ([number(1, 7), open_or_closed], None),
    "holiday": ([number(1, 9999)], None),
    "calendar": ([number(1, 99)], None),
    "day": ([number(1, 9999)], None),
    "lend": ([name, name], None),
    "return": ([name, name], None),
    "extend": ([name, name], None),
    "lost": ([name, name], None),
    "reserve": ([name, name], None),
    "cancel": ([name, name], None),
    "pay": ([name, amount(1)], None),
    "look": ([name], None),
    "account": ([name], None),
    "history": ([name], None),
    "find": ([], anything),
    "advise": ([name], None),
    "trail": ([name, name], None),
    "late": ([], None),
    "shelf": ([], None),
    "popular": ([number(1, 99)], None),
    "authors": ([], None),
    "kinds": ([], None),
    "money": ([], None),
}

# Commands that need an open library.
COUNTER_COMMANDS = {"lend", "return", "extend", "lost", "reserve", "cancel",
                    "pay"}


def parse_fields(fields, checks, rest):
    enough = len(fields) > len(checks) if rest else len(fields) == len(checks)
    if not enough:
        raise Error("wrong number of fields")
    all_checks = checks + [rest] * (len(fields) - len(checks))
    return [check(field) for check, field in zip(all_checks, fields)]


# ------------------------------------------------------------------ records

class Kind:
    def __init__(self, days, times, fee):
        self.days = days
        self.times = times
        self.fee = fee


class Group:
    def __init__(self, most, percent, limit):
        self.most = most
        self.percent = percent
        self.limit = limit


class Copy:
    """On the shelf if it has no borrower and is not held."""

    def __init__(self, copy_number):
        self.number = copy_number
        self.borrower = None
        self.holder = None  # member for whom it is held
        self.held_until = 0

    @property
    def on_shelf(self):
        return self.borrower is None and self.holder is None


class Book:
    def __init__(self, book_name, kind, author, price, title):
        self.name = book_name
        self.kind = kind  # name of the kind
        self.author = author
        self.price = price
        self.title = title
        self.copies = {}  # number -> Copy, in order of numbers
        self.last_number = 0
        self.queue = []  # names of the waiting members
        self.lent = 0
        self.ended = 0
        self.days_lent = 0  # of the ended loans

    def held_for(self, member_name):
        return next((c for c in self.copies.values()
                     if c.holder == member_name), None)


class Loan:
    def __init__(self, copy, day, due):
        self.copy = copy
        self.day = day
        self.due = due
        self.extended = 0


class Member:
    def __init__(self, member_name, group):
        self.name = member_name
        self.group = group  # name of the group
        self.debt = 0
        self.fees = 0
        self.paid = 0
        self.loans = {}  # book name -> Loan
        self.borrowed = set()
        self.history = []


# ------------------------------------------------------------------ library

class Library:
    def __init__(self, output):
        self.output = output
        self.today = 1
        self.prefix = ""  # put before lines while days go by
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}

    def say(self, line):
        self.output.append(self.prefix + line)

    def note(self, member, text):
        member.history.append("day %d: %s" % (self.today, text))

    # --- calendar

    def is_open(self, day):
        return ((day - 1) % 7 + 1 not in self.closed_weekdays
                and day not in self.holidays)

    def open_from(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def open_days_after(self, day, count):
        """The count-th open day after day."""
        for _ in range(count):
            day = self.open_from(day + 1)
        return day

    def due_day(self, book):
        return self.open_from(self.today + self.kinds[book.kind].days)

    def late_fee(self, member, book, loan):
        """Return (open days late, fee) as if returned today."""
        days = sum(self.is_open(d)
                   for d in range(loan.due + 1, self.today + 1))
        percent = self.groups[member.group].percent
        fee = days * self.kinds[book.kind].fee * percent // 100
        return days, min(fee, book.price)

    # --- copies and loans

    def add_copies(self, book, count):
        for _ in range(count):
            book.last_number += 1
            book.copies[book.last_number] = Copy(book.last_number)
        for copy_number in range(book.last_number - count + 1,
                                 book.last_number + 1):
            self.free(book, book.copies[copy_number])

    def free(self, book, copy):
        """A copy is free: hold it for the next in line, if there is one."""
        copy.borrower = copy.holder = None
        if book.queue:
            copy.holder = book.queue.pop(0)
            copy.held_until = self.open_days_after(self.today, 3)
            self.say("copy %d of %s held for %s until day %d"
                     % (copy.number, book.name, copy.holder, copy.held_until))

    def loan_of(self, member, book):
        if book.name not in member.loans:
            raise Error("%s does not have %s" % (member.name, book.name))
        return member.loans[book.name]

    def end_loan(self, member, book):
        loan = member.loans.pop(book.name)
        book.ended += 1
        book.days_lent += self.today - loan.day
        return loan

    def charge(self, member, book, fee):
        member.debt += fee
        member.fees += fee
        if fee:
            self.note(member, "fee %s for %s" % (money(fee), book.name))

    def has_late(self, member):
        return any(loan.due < self.today for loan in member.loans.values())

    # --- commands at the counter

    def lend(self, member, book):
        group = self.groups[member.group]
        if book.name in member.loans:
            raise Error("%s has %s already" % (member.name, book.name))
        if member.debt > group.limit:
            raise Error("%s owes %s" % (member.name, money(member.debt)))
        if self.has_late(member):
            raise Error("%s has late books" % member.name)
        if len(member.loans) >= group.most:
            raise Error("%s has %d books" % (member.name, len(member.loans)))
        copy = book.held_for(member.name) or next(
            (c for c in book.copies.values() if c.on_shelf), None)
        if copy is None:
            raise Error("no copy of %s is free" % book.name)
        copy.holder = None
        copy.borrower = member.name
        due = self.due_day(book)
        member.loans[book.name] = Loan(copy, self.today, due)
        member.borrowed.add(book.name)
        book.lent += 1
        self.note(member, "lent %s until day %d" % (book.name, due))
        self.say("copy %d until day %d" % (copy.number, due))

    def take_back(self, member, book):
        loan = self.loan_of(member, book)
        days, fee = self.late_fee(member, book, loan)
        self.end_loan(member, book)
        self.note(member, "returned " + book.name)
        self.charge(member, book, fee)
        if days:
            self.say("late by %d days, fee %s" % (days, money(fee)))
        else:
            self.say("in time")
        self.free(book, loan.copy)

    def extend(self, member, book):
        loan = self.loan_of(member, book)
        if loan.due < self.today:
            raise Error(book.name + " is late")
        if book.queue:
            raise Error("%d members wait for %s"
                        % (len(book.queue), book.name))
        if loan.extended >= self.kinds[book.kind].times:
            raise Error("extended %d times already" % loan.extended)
        due = self.due_day(book)
        if due <= loan.due:
            raise Error("day %d is not later" % due)
        loan.due = due
        loan.extended += 1
        self.note(member, "extended %s until day %d" % (book.name, due))
        self.say("until day %d" % due)

    def lose(self, member, book):
        self.loan_of(member, book)
        loan = self.end_loan(member, book)
        del book.copies[loan.copy.number]
        self.note(member, "lost " + book.name)
        self.charge(member, book, book.price)
        self.say("fee " + money(book.price))

    def reserve(self, member, book):
        if book.name in member.loans:
            raise Error("%s has %s already" % (member.name, book.name))
        if member.name in book.queue or book.held_for(member.name):
            raise Error("%s has reserved %s already"
                        % (member.name, book.name))
        if any(c.on_shelf for c in book.copies.values()):
            raise Error("a copy of %s is free" % book.name)
        book.queue.append(member.name)
        self.say("place %d" % len(book.queue))

    def cancel(self, member, book):
        held = book.held_for(member.name)
        if member.name in book.queue:
            book.queue.remove(member.name)
        elif held:
            self.free(book, held)
        else:
            raise Error("%s has not reserved %s" % (member.name, book.name))

    def pay(self, member, value):
        if value > member.debt:
            raise Error("%s owes only %s" % (member.name, money(member.debt)))
        member.debt -= value
        member.paid += value
        self.note(member, "paid " + money(value))
        self.say("%s owes %s" % (member.name, money(member.debt)))

    # --- days go by

    def go_to(self, target):
        for day in range(self.today + 1, target + 1):
            self.today = day
            self.prefix = "day %d: " % day
            self.expire_holds()
            self.announce_late()
        self.prefix = ""

    def expire_holds(self):
        for book_name in sorted(self.books):
            book = self.books[book_name]
            for copy in list(book.copies.values()):
                if copy.holder and copy.held_until < self.today:
                    self.say("%s did not come for %s"
                             % (copy.holder, book.name))
                    self.free(book, copy)

    def announce_late(self):
        late = sorted(
            (member.name, book_name)
            for member in self.members.values()
            for book_name, loan in member.loans.items()
            if loan.due == self.today - 1)
        for member_name, book_name in late:
            self.say("%s of %s is late" % (book_name, member_name))


# ------------------------------------------------------------------ reports

def table(titles, rows, left):
    """Lines of a table; the columns named in left are left-aligned."""
    rows = [titles] + [[str(cell) for cell in row] for row in rows]
    widths = [max(len(row[i]) for row in rows) for i in range(len(titles))]
    for row in rows:
        cells = [cell.ljust(width) if title in left else cell.rjust(width)
                 for cell, width, title in zip(row, widths, titles)]
        yield " ".join(cells).rstrip()


def look(library, book):
    library.say("%s: %s, by %s, %s, %s" % (book.name, book.title, book.author,
                                           book.kind, money(book.price)))
    for copy in book.copies.values():
        if copy.borrower:
            loan = library.members[copy.borrower].loans[book.name]
            state = "lent to %s until day %d" % (copy.borrower, loan.due)
            if loan.due < library.today:
                state += ", late"
        elif copy.holder:
            state = "held for %s until day %d" % (copy.holder, copy.held_until)
        else:
            state = "on the shelf"
        library.say("copy %d: %s" % (copy.number, state))
    if book.queue:
        library.say("waiting: " + ", ".join(book.queue))
    library.say("lent %d times" % book.lent)


def account(library, member):
    library.say("%s, %s, owes %s"
                % (member.name, member.group, money(member.debt)))
    for book_name, loan in sorted(member.loans.items(),
                                  key=lambda item: (item[1].due, item[0])):
        line = "%s copy %d until day %d" % (book_name, loan.copy.number,
                                            loan.due)
        if loan.extended:
            line += ", extended %d times" % loan.extended
        if loan.due < library.today:
            days, fee = library.late_fee(member, library.books[book_name],
                                         loan)
            line += ", late by %d days, fee %s" % (days, money(fee))
        library.say(line)
    for book_name in sorted(library.books):
        book = library.books[book_name]
        held = book.held_for(member.name)
        if held:
            library.say("%s is held until day %d"
                        % (book_name, held.held_until))
        elif member.name in book.queue:
            library.say("%s is reserved, place %d"
                        % (book_name, book.queue.index(member.name) + 1))


def word_fits(word, book):
    candidates = [w.lower() for w in book.title.split(" ")] + [book.author]
    word = word.lower()
    if word.endswith("*"):
        return any(c.startswith(word[:-1]) for c in candidates)
    return word in candidates


def find(library, words):
    found = False
    for book_name in sorted(library.books):
        book = library.books[book_name]
        if all(word_fits(word, book) for word in words):
            found = True
            library.say("%s: %s, by %s, %d of %d on the shelf" % (
                book_name, book.title, book.author,
                sum(c.on_shelf for c in book.copies.values()),
                len(book.copies)))
    if not found:
        library.say("nothing found")


def advise(library, member):
    points = {}
    for other in library.members.values():
        if other is member:
            continue
        common = len(other.borrowed & member.borrowed)
        for book_name in other.borrowed - member.borrowed:
            points[book_name] = points.get(book_name, 0) + common
    best = sorted((-p, book_name) for book_name, p in points.items() if p)[:3]
    for negated, book_name in best:
        library.say("%s: %d" % (book_name, -negated))
    if not best:
        library.say("no advice")


def trail(library, first, second):
    if first is second:
        library.say(first.name)
        return
    readers = {}
    for member_name in sorted(library.members):
        for book_name in library.members[member_name].borrowed:
            readers.setdefault(book_name, []).append(member_name)
    chains = {first.name: [first.name]}
    todo = deque([first.name])
    done_books = set()  # their readers are all in the list already
    while todo:
        current = todo.popleft()
        for book_name in sorted(library.members[current].borrowed):
            if book_name in done_books:
                continue
            done_books.add(book_name)
            for member_name in readers[book_name]:
                if member_name not in chains:
                    chains[member_name] = chains[current] + [book_name,
                                                             member_name]
                    todo.append(member_name)
        if second.name in chains:
            library.say(" > ".join(chains[second.name]))
            return
    library.say("no trail")


def late_table(library):
    found = sorted(
        (loan.due, member.name, book_name)
        for member in library.members.values()
        for book_name, loan in member.loans.items()
        if loan.due < library.today)
    if not found:
        library.say("nothing late")
        return
    rows = []
    total_days = total_fee = 0
    for due, member_name, book_name in found:
        member = library.members[member_name]
        days, fee = library.late_fee(member, library.books[book_name],
                                     member.loans[book_name])
        total_days += days
        total_fee += fee
        rows.append([member_name, book_name, due, days, money(fee)])
    rows.append(["total", "", "", total_days, money(total_fee)])
    for line in table(["member", "book", "due", "days", "fee"], rows,
                      ("member", "book")):
        library.say(line)


def shelf(library):
    if not library.books:
        library.say("no books")
        return
    rows = []
    for book_name in sorted(library.books):
        book = library.books[book_name]
        copies = book.copies.values()
        rows.append([book_name, len(copies),
                     sum(c.on_shelf for c in copies),
                     sum(c.borrower is not None for c in copies),
                     sum(c.holder is not None for c in copies),
                     len(book.queue)])
    rows.append(["total"] + [sum(row[i] for row in rows) for i in range(1, 6)])
    for line in table(["book", "copies", "shelf", "lent", "held", "waiting"],
                      rows, ("book",)):
        library.say(line)


def loan_statistics(library, title, attribute):
    """The tables of authors and of kinds."""
    if not library.books:
        library.say("no books")
        return
    grouped = {}
    for book in library.books.values():
        grouped.setdefault(getattr(book, attribute), []).append(book)
    rows = []
    for key in sorted(grouped):
        books = grouped[key]
        ended = sum(b.ended for b in books)
        mean = "-"
        if ended:
            tenths = sum(b.days_lent for b in books) * 10 // ended
            mean = "%d.%d" % divmod(tenths, 10)
        rows.append([key, len(books), sum(len(b.copies) for b in books),
                     sum(b.lent for b in books), mean])
    for line in table([title, "books", "copies", "loans", "mean"], rows,
                      (title,)):
        library.say(line)


def money_table(library):
    if not library.members:
        library.say("no members")
        return
    rows = []
    totals = [0, 0, 0, 0]
    for group_name in sorted(library.groups):
        members = [m for m in library.members.values()
                   if m.group == group_name]
        values = [len(members), sum(m.fees for m in members),
                  sum(m.paid for m in members), sum(m.debt for m in members)]
        totals = [a + b for a, b in zip(totals, values)]
        rows.append([group_name, values[0], *map(money, values[1:])])
    rows.append(["total", totals[0], *map(money, totals[1:])])
    for line in table(["group", "members", "fees", "paid", "owed"], rows,
                      ("group",)):
        library.say(line)


def popular(library, last_place):
    ranked = sorted((-book.lent, book.name)
                    for book in library.books.values() if book.lent)
    if not ranked:
        library.say("no loans")
        return
    place = 0
    previous = None
    for position, (negated, book_name) in enumerate(ranked, 1):
        if negated != previous:
            place, previous = position, negated
        if place > last_place:
            break
        library.say("%d. %s, %d loans" % (place, book_name, -negated))


# -------------------------------------------------------------- interpreter

def lookup(items, what, item_name):
    if item_name not in items:
        raise Error("no %s %s" % (what, item_name))
    return items[item_name]


class Interpreter:
    def __init__(self):
        self.output = []
        self.library = Library(self.output)

    def run(self, source):
        for line_number, text in enumerate(source.split("\n"), 1):
            words = text.split()
            if not words or words[0].startswith("#"):
                continue
            try:
                self.execute(words[0], words[1:])
            except Error as error:
                self.output.append("line %d: %s" % (line_number, error))

    def execute(self, command, fields):
        if command not in COMMANDS:
            raise Error("unknown command " + command)
        args = parse_fields(fields, *COMMANDS[command])
        library = self.library
        if command in COUNTER_COMMANDS and not library.is_open(library.today):
            raise Error("closed on day %d" % library.today)
        getattr(self, "do_" + command)(*args)

    def member(self, member_name):
        return lookup(self.library.members, "member", member_name)

    def book(self, book_name):
        return lookup(self.library.books, "book", book_name)

    def member_and_book(self, member_name, book_name):
        return self.member(member_name), self.book(book_name)

    # --- definitions

    def do_kind(self, kind_name, days, times, fee):
        self.library.kinds[kind_name] = Kind(days, times, fee)

    def do_group(self, group_name, most, percent, limit):
        self.library.groups[group_name] = Group(most, percent, limit)

    def do_book(self, book_name, kind, author, price, count, *words):
        library = self.library
        if book_name in library.books:
            raise Error("book %s is there already" % book_name)
        lookup(library.kinds, "kind", kind)
        book = Book(book_name, kind, author, price, " ".join(words))
        library.books[book_name] = book
        library.add_copies(book, count)

    def do_copies(self, book_name, count):
        self.library.add_copies(self.book(book_name), count)

    def do_remove(self, book_name, copy_number):
        book = self.book(book_name)
        if copy_number not in book.copies:
            raise Error("no copy %d of %s" % (copy_number, book_name))
        if not book.copies[copy_number].on_shelf:
            raise Error("copy %d is not on the shelf" % copy_number)
        del book.copies[copy_number]

    def do_member(self, member_name, group):
        library = self.library
        lookup(library.groups, "group", group)
        if member_name in library.members:
            library.members[member_name].group = group
        else:
            library.members[member_name] = Member(member_name, group)

    # --- calendar

    def do_weekday(self, weekday, word):
        closed = self.library.closed_weekdays
        if word == "open":
            closed.discard(weekday)
        elif len(closed | {weekday}) == 7:
            raise Error("no weekday would be open")
        else:
            closed.add(weekday)

    def do_holiday(self, day):
        if day < self.library.today:
            raise Error("day %d is over" % day)
        self.library.holidays.add(day)

    def do_calendar(self, count):
        library = self.library
        ranges = []  # [first, last]
        day = library.today - 1
        for _ in range(count):
            day = library.open_from(day + 1)
            if ranges and ranges[-1][1] == day - 1:
                ranges[-1][1] = day
            else:
                ranges.append([day, day])
        library.say("open: " + ", ".join(
            str(a) if a == b else "%d-%d" % (a, b) for a, b in ranges))

    def do_day(self, day):
        if day <= self.library.today:
            raise Error("day %d is over" % day)
        self.library.go_to(day)

    # --- the counter

    def do_lend(self, member_name, book_name):
        self.library.lend(*self.member_and_book(member_name, book_name))

    def do_return(self, member_name, book_name):
        self.library.take_back(*self.member_and_book(member_name, book_name))

    def do_extend(self, member_name, book_name):
        self.library.extend(*self.member_and_book(member_name, book_name))

    def do_lost(self, member_name, book_name):
        self.library.lose(*self.member_and_book(member_name, book_name))

    def do_reserve(self, member_name, book_name):
        self.library.reserve(*self.member_and_book(member_name, book_name))

    def do_cancel(self, member_name, book_name):
        self.library.cancel(*self.member_and_book(member_name, book_name))

    def do_pay(self, member_name, value):
        self.library.pay(self.member(member_name), value)

    # --- reports

    def do_look(self, book_name):
        look(self.library, self.book(book_name))

    def do_account(self, member_name):
        account(self.library, self.member(member_name))

    def do_history(self, member_name):
        for line in self.member(member_name).history or ["no history"]:
            self.library.say(line)

    def do_find(self, *words):
        find(self.library, words)

    def do_advise(self, member_name):
        advise(self.library, self.member(member_name))

    def do_trail(self, first, second):
        trail(self.library, self.member(first), self.member(second))

    def do_late(self):
        late_table(self.library)

    def do_shelf(self):
        shelf(self.library)

    def do_popular(self, last_place):
        popular(self.library, last_place)

    def do_authors(self):
        loan_statistics(self.library, "author", "author")

    def do_kinds(self):
        loan_statistics(self.library, "kind", "kind")

    def do_money(self):
        money_table(self.library)


def main():
    interpreter = Interpreter()
    interpreter.run(sys.stdin.read())
    for line in interpreter.output:
        print(line.rstrip(" "))


if __name__ == "__main__":
    main()
