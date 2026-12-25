"""Keep the books, members and loans of a lending library."""

import re
import sys
from fractions import Fraction

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,11}\Z")
NUMBER_RE = re.compile(r"[0-9]+\Z")
AMOUNT_RE = re.compile(r"[0-9]+(\.[0-9][0-9])?\Z")
MOST_AMOUNT = 999999
MOST_DAY = 9999
# Amounts of money are exact numbers of hundredths, as Fractions.
NO_MONEY = Fraction(0)
ONE_HUNDREDTH = Fraction(1)
MOST_AUTHORS = 5
# How many days an item can be open before its member cannot borrow.
MOST_ITEM_DAYS = 30

# The forms of the fields. "kind", "group", "book" and "member" are names of
# things that must be there, "name" is any name, "authors" are names with a +
# between them, "day" is a day as a number or as wWEEK.WEEKDAY. A last form with + takes the rest, one with ? may be left out.
FORMS = {
    "kind": ("name", "n:1:365", "n:0:9", "fee"),
    "group": ("name", "n:1:99", "n:0:100", "amount:0"),
    "book": ("name", "kind", "authors", "amount:1", "n:1:99", "word+"),
    "credit": ("book", "name"),
    "copies": ("book", "n:1:99"),
    "remove": ("book", "n:1:9999"),
    "member": ("name", "group"),
    "weekday": ("n:1:7", "open|closed"),
    "holiday": ("day",),
    "calendar": ("n:1:99",),
    "day": ("day",),
    "dates": ("weeks|numbers",),
    "lend": ("member", "book"),
    "return": ("member", "book"),
    "extend": ("member", "book"),
    "lost": ("member", "book"),
    "reserve": ("member", "book"),
    "cancel": ("member", "book"),
    "pay": ("member", "amount:1", "book?"),
    "waive": ("member", "book"),
    "bill": ("member",),
    "block": ("member", "n:1:365", "kind?"),
    "unblock": ("member", "kind?"),
    "blocked": (),
    "look": ("book",),
    "account": ("member",),
    "history": ("member",),
    "find": ("word+",),
    "advise": ("member",),
    "trail": ("member", "member"),
    "late": (),
    "shelf": (),
    "popular": ("n:1:99",),
    "author": ("name",),
    "authors": (),
    "kinds": (),
    "money": (),
    "report": ("members|authors", "day", "day"),
    "rates": (),
    "undo": (),
    "redo": (),
    "log": (),
}

# The changing commands, and how many of them can be taken back. After a "day",
# neither it nor the commands before it can be taken back.
CHANGING = ("kind", "group", "book", "copies", "remove", "member", "weekday", "holiday",
            "day", "lend", "return", "extend", "lost", "reserve", "cancel", "pay",
            "block", "unblock", "credit", "waive", "dates")
MOST_UNDONE = 20

ONLY_WHEN_OPEN = ("lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive")
NOT_WHEN_BLOCKED = ("lend", "reserve")

# Stands for the name of a kind in a block for all kinds; sorts before all names.
ALL_KINDS = ""
# A loan that is late by more open days than this, or a lost book, blocks the
# member for the kind of the book, for so many days.
MOST_LATE_DAYS = 10
PENALTY_DAYS = 14


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def cents_of(field):
    whole, _, rest = field.partition(".")
    return Fraction(int(whole) * 100 + int(rest or "0"))


def fee_of(field):
    """The fee for one day of a FEE field, AMOUNT or AMOUNT/N."""
    amount, _, days = field.partition("/")
    return cents_of(amount) / int(days or "1")


def day_of(field):
    """The number of the day in a field, or 0 if it is none.

    The field is a number or wWEEK.WEEKDAY, both parts being numbers from 1.
    """
    if field.startswith("w"):
        week, _, weekday = field[1:].partition(".")
        if not has_form("n:1:%d" % MOST_DAY, week) or not has_form("n:1:7", weekday):
            return 0
        day = (int(week) - 1) * 7 + int(weekday)
    elif NUMBER_RE.match(field):
        day = int(field)
    else:
        return 0
    return day if day <= MOST_DAY else 0


def money(amount):
    """The amount, rounded down to whole hundredths."""
    cents = amount.numerator // amount.denominator
    return "%d.%02d" % (cents // 100, cents % 100)


def exact_money(amount):
    """The amount, with what is left of a hundredth as a fraction behind a +."""
    text = money(amount)
    part = amount - amount.numerator // amount.denominator
    if part:
        text += "+%d/%d" % (part.numerator, part.denominator)
    return text


def for_kind(kind):
    """What is printed behind "blocked" for the kind of a block."""
    if kind == ALL_KINDS:
        return ""
    return " for " + kind


def has_form(form, field):
    if form in ("name", "kind", "group", "book", "member"):
        return NAME_RE.match(field) is not None
    if form == "authors":
        names = field.split("+")
        return len(names) <= MOST_AUTHORS and all(has_form("name", name) for name in names)
    if form == "word":
        return True
    if form.startswith("amount:"):
        if not AMOUNT_RE.match(field):
            return False
        return int(form[7:]) <= cents_of(field) <= MOST_AMOUNT
    if form == "fee":
        amount, slash, days = field.partition("/")
        return has_form("amount:0", amount) and (not slash or has_form("n:1:99", days))
    if form == "day":
        return day_of(field) > 0
    if form.startswith("n:"):
        _, low, high = form.split(":")
        return NUMBER_RE.match(field) is not None and int(low) <= int(field) <= int(high)
    return field in form.split("|")


def check_fields(forms, fields):
    repeated = len(forms) > 0 and forms[-1].endswith("+")
    optional = len(forms) > 0 and forms[-1].endswith("?")
    fewest = len(forms) - 1 if optional else len(forms)
    if len(fields) < fewest or (not repeated and len(fields) > len(forms)):
        raise CommandError("wrong number of fields")
    for position, field in enumerate(fields):
        form = forms[min(position, len(forms) - 1)].rstrip("+?")
        if not has_form(form, field):
            raise CommandError("bad field " + field)


class Kind:
    def __init__(self, name, days, times, fee):
        self.name = name
        self.days = days
        self.times = times
        self.fee = fee


class Group:
    def __init__(self, name, most, percent, limit):
        self.name = name
        self.most = most
        self.percent = percent
        self.limit = limit


class Copy:
    def __init__(self, number):
        self.number = number
        self.loan = None
        self.holder = None
        self.held_until = 0

    def twin(self, members):
        """A copy with the new members, but without the loan."""
        twin = Copy(self.number)
        if self.holder is not None:
            twin.holder = members[self.holder.name]
        twin.held_until = self.held_until
        return twin

    def on_shelf(self):
        return self.loan is None and self.holder is None


class Book:
    def __init__(self, name, kind, authors, price, title):
        self.name = name
        self.kind = kind
        self.authors = authors
        self.price = price
        self.title = title
        self.copies = {}
        self.last_number = 0
        self.waiting = []
        self.lent = 0
        self.borrowers = set()
        self.ended_loans = 0
        self.ended_days = 0

    def twin(self, members):
        """A copy with the new members, but without the loans."""
        twin = Book(self.name, self.kind, list(self.authors), self.price, self.title)
        for number, copy in self.copies.items():
            twin.copies[number] = copy.twin(members)
        twin.last_number = self.last_number
        twin.waiting = [members[member.name] for member in self.waiting]
        twin.lent = self.lent
        twin.borrowers = set(self.borrowers)
        twin.ended_loans = self.ended_loans
        twin.ended_days = self.ended_days
        return twin

    def shelf_copies(self):
        return [copy for copy in self.copies.values() if copy.on_shelf()]

    def held_copy(self, member):
        for copy in self.copies.values():
            if copy.holder is member:
                return copy
        return None


class Loan:
    def __init__(self, book, copy, start, due):
        self.book = book
        self.copy = copy
        self.start = start
        self.due = due
        self.extensions = 0

    def twin(self, books):
        """A copy with the new books; the copy of the book gets it as its loan."""
        book = books[self.book.name]
        twin = Loan(book, book.copies[self.copy.number], self.start, self.due)
        twin.extensions = self.extensions
        twin.copy.loan = twin
        return twin


class Item:
    """A fee that is not paid in full."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount

    def twin(self, books):
        twin = Item(self.day, books[self.book.name], self.amount)
        twin.left = self.left
        return twin


class Note:
    """An entry in the history of a member. It is never changed.

    "until" is a day that is printed behind the text, or 0 if there is none.
    """

    def __init__(self, day, text, until):
        self.day = day
        self.text = text
        self.until = until


class Event:
    """Something that happened, for the reports.

    "what" is "lent", "returned", "lost", "fee", "paid", "waived" or "blocked".
    "book" is a name, or "" where the report does not ask for it; "amount" is
    the money of a fee, a pay or what was waived. An event is never changed.
    """

    def __init__(self, day, what, member, book, amount):
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.amount = amount


class Tally:
    """What happened for one member, or for all of them."""

    def __init__(self):
        self.lent = 0
        self.returned = 0
        self.lost = 0
        self.fees = NO_MONEY
        self.paid = NO_MONEY
        self.waived = NO_MONEY
        self.blocks = 0

    def count(self, event):
        if event.what == "lent":
            self.lent += 1
        elif event.what == "returned":
            self.returned += 1
        elif event.what == "lost":
            self.lost += 1
        elif event.what == "fee":
            self.fees += event.amount
        elif event.what == "paid":
            self.paid += event.amount
        elif event.what == "waived":
            self.waived += event.amount
        else:
            self.blocks += 1

    def row(self, name):
        return [name, str(self.lent), str(self.returned), str(self.lost), money(self.fees),
                money(self.paid), money(self.waived), str(self.blocks)]


def left_of(items):
    return sum((item.left for item in items), NO_MONEY)


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.loans = {}
        # The open items, the oldest first.
        self.items = []
        self.fees = NO_MONEY
        self.paid = NO_MONEY
        self.waived = NO_MONEY
        self.history = []
        self.borrowed = set()
        # For every block its last day, by the name of the kind or ALL_KINDS.
        # Blocks whose last day is over can still be here.
        self.blocks = {}

    def twin(self):
        """A copy without the loans and the items."""
        twin = Member(self.name, self.group)
        twin.fees = self.fees
        twin.paid = self.paid
        twin.waived = self.waived
        twin.history = list(self.history)
        twin.borrowed = set(self.borrowed)
        twin.blocks = dict(self.blocks)
        return twin

    def debt(self):
        return left_of(self.items)

    def items_for(self, book):
        return [item for item in self.items if item.book is book]

    def drop_settled_items(self):
        self.items = [item for item in self.items if item.left]

    def is_blocked(self, kind, day):
        """If there is a block for just this kind, or for ALL_KINDS."""
        return self.blocks.get(kind, 0) >= day

    def blocked_kinds(self, day):
        """The kinds of all blocks that hold on this day, ALL_KINDS first."""
        return [kind for kind in sorted(self.blocks) if self.is_blocked(kind, day)]


class Library:
    def __init__(self, output):
        self.output = output
        self.prefix = ""
        self.today = 1
        # If days are printed as wWEEK.WEEKDAY.
        self.weeks = False
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        # Everything that the reports are about, in the order in which it happened.
        self.events = []

    def twin(self):
        """A copy that later commands on this library do not change.

        Both print to the same output. Everything that a command can change has
        to be copied here or in the twin methods of the other classes; kinds and
        groups are only ever replaced, so they are shared.
        """
        twin = Library(self.output)
        twin.today = self.today
        twin.weeks = self.weeks
        twin.closed_weekdays = set(self.closed_weekdays)
        twin.holidays = set(self.holidays)
        twin.kinds = dict(self.kinds)
        twin.groups = dict(self.groups)
        twin.events = list(self.events)
        # Members and books point to each other: first the members, then the
        # books with their lines, then what the members have of the books.
        for name, member in self.members.items():
            twin.members[name] = member.twin()
        for name, book in self.books.items():
            twin.books[name] = book.twin(twin.members)
        for name, member in self.members.items():
            new = twin.members[name]
            new.items = [item.twin(twin.books) for item in member.items]
            for book_name, loan in member.loans.items():
                new.loans[book_name] = loan.twin(twin.books)
        return twin

    def say(self, text):
        self.output.append(self.prefix + text)

    # ------------------------------------------------------------ days

    def show_day(self, day):
        """The day in the form that "dates" has set."""
        if self.weeks:
            return "w%d.%d" % ((day - 1) // 7 + 1, (day - 1) % 7 + 1)
        return str(day)

    def is_open(self, day):
        return (day - 1) % 7 + 1 not in self.closed_weekdays and day not in self.holidays

    def open_from(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def open_days_between(self, after, last):
        """The number of open days after one day up to another one."""
        return sum(1 for day in range(after + 1, last + 1) if self.is_open(day))

    def due_day(self, book):
        return self.open_from(self.today + self.kinds[book.kind].days)

    def day_fee(self, kind, group):
        """The fee for one open day of a member of this group."""
        return kind.fee * group.percent / 100

    def late_fee(self, member, loan):
        """The open days that a loan is late, and the fee for them."""
        days = self.open_days_between(loan.due, self.today)
        kind = self.kinds[loan.book.kind]
        fee = days * self.day_fee(kind, self.groups[member.group])
        return days, min(fee, loan.book.price)

    # ------------------------------------------------------------ copies

    def free_copy(self, book, copy):
        """Hold a free copy for the next one who waits, if there is one."""
        copy.loan = None
        copy.holder = None
        if not book.waiting:
            return
        copy.holder = book.waiting.pop(0)
        day = self.today
        for _ in range(3):
            day = self.open_from(day + 1)
        copy.held_until = day
        self.say("copy %d of %s held for %s until day %s"
                 % (copy.number, book.name, copy.holder.name, self.show_day(day)))

    def add_copies(self, book, count):
        for _ in range(count):
            book.last_number += 1
            copy = Copy(book.last_number)
            book.copies[copy.number] = copy
            self.free_copy(book, copy)

    # ------------------------------------------------------------ setting up

    def set_kind(self, name, days, times, fee):
        self.kinds[name] = Kind(name, int(days), int(times), fee_of(fee))

    def set_group(self, name, most, percent, limit):
        self.groups[name] = Group(name, int(most), int(percent), cents_of(limit))

    def check_new_book(self, name, authors):
        if name in self.books:
            raise CommandError("book %s is there already" % name)
        for position, author in enumerate(authors):
            if author in authors[:position]:
                raise CommandError("author %s is there twice" % author)

    def add_book(self, fields):
        name, kind, authors, price, count = fields[:5]
        book = Book(name, kind, authors.split("+"), cents_of(price), " ".join(fields[5:]))
        self.books[name] = book
        self.add_copies(book, int(count))

    def credit(self, book, author):
        if author in book.authors:
            raise CommandError("%s is an author of %s already" % (author, book.name))
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError("%s has %d authors" % (book.name, len(book.authors)))
        book.authors.append(author)
        self.say("%s is by %s" % (book.name, in_words(book.authors)))

    def remove_copy(self, book, number):
        copy = book.copies.get(number)
        if copy is None:
            raise CommandError("no copy %d of %s" % (number, book.name))
        if not copy.on_shelf():
            raise CommandError("copy %d is not on the shelf" % number)
        del book.copies[number]

    def set_member(self, name, group):
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def set_weekday(self, number, word):
        if word == "open":
            self.closed_weekdays.discard(number)
            return
        if len(self.closed_weekdays | {number}) == 7:
            raise CommandError("no weekday would be open")
        self.closed_weekdays.add(number)

    def set_holiday(self, day):
        if day < self.today:
            raise CommandError("day %s is over" % self.show_day(day))
        self.holidays.add(day)

    def calendar(self, count):
        days = []
        day = self.today
        while len(days) < count:
            if self.is_open(day):
                days.append(day)
            day += 1
        ranges = []
        for day in days:
            if ranges and ranges[-1][1] == day - 1:
                ranges[-1][1] = day
            else:
                ranges.append([day, day])
        texts = []
        for first, last in ranges:
            text = self.show_day(first)
            if last != first:
                text += "-" + self.show_day(last)
            texts.append(text)
        self.say("open: " + ", ".join(texts))

    def go_to_day(self, target):
        if target <= self.today:
            raise CommandError("day %s is over" % self.show_day(target))
        for day in range(self.today + 1, target + 1):
            self.today = day
            self.prefix = "day %s: " % self.show_day(day)
            self.drop_holds()
            self.report_late()
            self.report_unblocked()
        self.prefix = ""

    def drop_holds(self):
        for name in sorted(self.books):
            book = self.books[name]
            for number in sorted(book.copies):
                copy = book.copies[number]
                if copy.holder is not None and copy.held_until == self.today - 1:
                    self.say("%s did not come for %s" % (copy.holder.name, name))
                    self.free_copy(book, copy)

    def report_late(self):
        late = []
        for member in self.members.values():
            for loan in member.loans.values():
                if loan.due == self.today - 1:
                    late.append((member.name, loan.book.name))
        for member_name, book_name in sorted(late):
            self.say("%s of %s is late" % (book_name, member_name))

    def report_unblocked(self):
        for name in sorted(self.members):
            blocks = self.members[name].blocks
            for kind in sorted(blocks):
                if blocks[kind] == self.today - 1:
                    self.say("%s is not blocked%s any more" % (name, for_kind(kind)))

    # ------------------------------------------------------------ blocks

    def block_text(self, member, kind):
        return "blocked%s until day %s" % (for_kind(kind), self.show_day(member.blocks[kind]))

    def block(self, member, days, kind):
        member.blocks[kind] = max(member.blocks.get(kind, 0), self.today + days)
        self.note_until(member, "blocked" + for_kind(kind), member.blocks[kind])
        self.record("blocked", member, "", NO_MONEY)
        self.say(self.block_text(member, kind))

    def unblock(self, member):
        """End all blocks of a member."""
        if not member.blocked_kinds(self.today):
            raise CommandError("%s is not blocked" % member.name)
        member.blocks = {}
        self.note(member, "unblocked")

    def unblock_kind(self, member, kind):
        if not member.is_blocked(kind, self.today):
            raise CommandError("%s is not blocked%s" % (member.name, for_kind(kind)))
        del member.blocks[kind]
        self.note(member, "unblocked" + for_kind(kind))

    def check_not_blocked(self, member, book):
        for kind in (ALL_KINDS, book.kind):
            if member.is_blocked(kind, self.today):
                raise CommandError("%s is %s" % (member.name, self.block_text(member, kind)))

    # ------------------------------------------------------------ loans

    def note(self, member, text):
        self.note_until(member, text, 0)

    def note_until(self, member, text, until):
        """Note something that lasts until a day, which is printed behind it."""
        member.history.append(Note(self.today, text, until))

    def record(self, what, member, book_name, amount):
        self.events.append(Event(self.today, what, member.name, book_name, amount))

    def loan_of(self, member, book):
        loan = member.loans.get(book.name)
        if loan is None:
            raise CommandError("%s does not have %s" % (member.name, book.name))
        return loan

    def lend(self, member, book):
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if member.debt() > group.limit:
            raise CommandError("%s owes %s" % (member.name, money(member.debt())))
        if member.items and member.items[0].day + MOST_ITEM_DAYS < self.today:
            oldest = member.items[0]
            raise CommandError("%s owes %s since day %s"
                               % (member.name, money(oldest.left), self.show_day(oldest.day)))
        if any(loan.due < self.today for loan in member.loans.values()):
            raise CommandError("%s has late books" % member.name)
        if len(member.loans) >= group.most:
            raise CommandError("%s has %d books" % (member.name, len(member.loans)))
        copy = book.held_copy(member)
        if copy is None:
            on_shelf = book.shelf_copies()
            if not on_shelf:
                raise CommandError("no copy of %s is free" % book.name)
            copy = min(on_shelf, key=lambda found: found.number)
        due = self.due_day(book)
        loan = Loan(book, copy, self.today, due)
        copy.holder = None
        copy.loan = loan
        member.loans[book.name] = loan
        member.borrowed.add(book.name)
        book.borrowers.add(member.name)
        book.lent += 1
        self.note_until(member, "lent " + book.name, due)
        self.record("lent", member, book.name, NO_MONEY)
        self.say("copy %d until day %s" % (copy.number, self.show_day(due)))

    def end_loan(self, member, loan):
        del member.loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.today - loan.start

    def charge(self, member, book, fee):
        if fee:
            member.items.append(Item(self.today, book, fee))
            member.fees += fee
            self.note(member, "fee %s for %s" % (money(fee), book.name))
            self.record("fee", member, book.name, fee)

    def take_back(self, member, book):
        loan = self.loan_of(member, book)
        days, fee = self.late_fee(member, loan)
        self.end_loan(member, loan)
        self.note(member, "returned " + book.name)
        self.record("returned", member, book.name, NO_MONEY)
        self.charge(member, book, fee)
        if days:
            self.say("late by %d days, fee %s" % (days, money(fee)))
        else:
            self.say("in time")
        if days > MOST_LATE_DAYS:
            self.block(member, PENALTY_DAYS, book.kind)
        self.free_copy(book, loan.copy)

    def extend(self, member, book):
        loan = self.loan_of(member, book)
        if loan.due < self.today:
            raise CommandError("%s is late" % book.name)
        if book.waiting:
            raise CommandError("%d members wait for %s" % (len(book.waiting), book.name))
        if loan.extensions >= self.kinds[book.kind].times:
            raise CommandError("extended %d times already" % loan.extensions)
        due = self.due_day(book)
        if due <= loan.due:
            raise CommandError("day %s is not later" % self.show_day(due))
        loan.due = due
        loan.extensions += 1
        self.note_until(member, "extended " + book.name, due)
        self.say("until day " + self.show_day(due))

    def lose(self, member, book):
        loan = self.loan_of(member, book)
        self.end_loan(member, loan)
        del book.copies[loan.copy.number]
        self.note(member, "lost " + book.name)
        self.record("lost", member, book.name, NO_MONEY)
        self.charge(member, book, book.price)
        self.say("fee " + money(book.price))
        self.block(member, PENALTY_DAYS, book.kind)

    def reserve(self, member, book):
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if member in book.waiting or book.held_copy(member) is not None:
            raise CommandError("%s has reserved %s already" % (member.name, book.name))
        if book.shelf_copies():
            raise CommandError("a copy of %s is free" % book.name)
        book.waiting.append(member)
        self.say("place %d" % len(book.waiting))

    def cancel(self, member, book):
        copy = book.held_copy(member)
        if member in book.waiting:
            book.waiting.remove(member)
        elif copy is not None:
            self.free_copy(book, copy)
        else:
            raise CommandError("%s has not reserved %s" % (member.name, book.name))

    # ------------------------------------------------------------ bills

    def pay(self, member, amount, items, purpose):
        """Pay items, the oldest first. The purpose is "" or " for BOOK"."""
        owed = left_of(items)
        if amount > owed:
            raise CommandError("%s owes only %s%s" % (member.name, money(owed), purpose))
        rest = amount
        for item in items:
            part = min(item.left, rest)
            item.left -= part
            rest -= part
        member.drop_settled_items()
        member.paid += amount
        self.note(member, "paid " + money(amount) + purpose)
        self.record("paid", member, "", amount)
        self.forgive_remainder(member)
        self.say("%s owes %s" % (member.name, money(member.debt())))

    def forgive_remainder(self, member):
        """Waive debts that are too small to be paid: less than a hundredth."""
        debt = member.debt()
        if debt < ONE_HUNDREDTH:
            member.items = []
            member.waived += debt
            if debt:
                self.record("waived", member, "", debt)

    def waive(self, member, book):
        items = member.items_for(book)
        if not items:
            raise CommandError("%s owes nothing for %s" % (member.name, book.name))
        amount = left_of(items)
        for item in items:
            item.left = NO_MONEY
        member.drop_settled_items()
        member.waived += amount
        self.note(member, "waived %s for %s" % (money(amount), book.name))
        self.record("waived", member, book.name, amount)
        self.say("%s waived" % money(amount))

    def bill(self, member):
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            text = "day %s: %s for %s" % (self.show_day(item.day), exact_money(item.amount),
                                          item.book.name)
            if item.left < item.amount:
                text += ", %s left" % exact_money(item.left)
            self.say(text)
        self.say("owes " + exact_money(member.debt()))

    # ------------------------------------------------------------ questions

    def look(self, book):
        self.say("%s: %s, by %s, %s, %s"
                 % (book.name, book.title, in_words(book.authors), book.kind, money(book.price)))
        holders = {}
        for member in self.members.values():
            for loan in member.loans.values():
                if loan.book is book:
                    holders[loan.copy.number] = member.name
        for number in sorted(book.copies):
            copy = book.copies[number]
            if copy.loan is not None:
                state = "lent to %s until day %s" % (holders[number],
                                                     self.show_day(copy.loan.due))
                if copy.loan.due < self.today:
                    state += ", late"
            elif copy.holder is not None:
                state = "held for %s until day %s" % (copy.holder.name,
                                                      self.show_day(copy.held_until))
            else:
                state = "on the shelf"
            self.say("copy %d: %s" % (number, state))
        if book.waiting:
            self.say("waiting: " + ", ".join(member.name for member in book.waiting))
        self.say("lent %d times" % book.lent)

    def account(self, member):
        first = "%s, %s, owes %s" % (member.name, member.group, money(member.debt()))
        for kind in member.blocked_kinds(self.today):
            first += ", " + self.block_text(member, kind)
        self.say(first)
        loans = sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name))
        for loan in loans:
            text = "%s copy %d until day %s" % (loan.book.name, loan.copy.number,
                                                self.show_day(loan.due))
            if loan.extensions:
                text += ", extended %d times" % loan.extensions
            if loan.due < self.today:
                days, fee = self.late_fee(member, loan)
                text += ", late by %d days, fee %s" % (days, money(fee))
            self.say(text)
        for name in sorted(self.books):
            book = self.books[name]
            copy = book.held_copy(member)
            if copy is not None:
                self.say("%s is held until day %s" % (name, self.show_day(copy.held_until)))
            elif member in book.waiting:
                self.say("%s is reserved, place %d" % (name, book.waiting.index(member) + 1))

    def history(self, member):
        if not member.history:
            self.say("no history")
        for note in member.history:
            text = "day %s: %s" % (self.show_day(note.day), note.text)
            if note.until:
                text += " until day " + self.show_day(note.until)
            self.say(text)

    def find(self, words):
        found = False
        for name in sorted(self.books):
            book = self.books[name]
            targets = [word.lower() for word in book.title.split(" ")]
            targets.extend(book.authors)
            if all(fits(word.lower(), targets) for word in words):
                found = True
                self.say("%s: %s, by %s, %d of %d on the shelf"
                         % (name, book.title, in_words(book.authors),
                            len(book.shelf_copies()), len(book.copies)))
        if not found:
            self.say("nothing found")

    def author(self, author):
        books = [self.books[name] for name in sorted(self.books)
                 if author in self.books[name].authors]
        if not books:
            raise CommandError("no author " + author)
        for book in books:
            text = "%s: %s" % (book.name, book.title)
            others = [other for other in book.authors if other != author]
            if others:
                text += ", with " + in_words(others)
            self.say(text)
        self.say("%d books, lent %d times" % (len(books), sum(book.lent for book in books)))

    def add_reader_points(self, member, points):
        """Give books points for the other members who have borrowed them."""
        for other in self.members.values():
            if other is member:
                continue
            common = len(member.borrowed & other.borrowed)
            if not common:
                continue
            for name in other.borrowed - member.borrowed:
                points[name] = points.get(name, 0) + common

    def add_author_points(self, member, points):
        """Give books points for their authors whom the member has read."""
        known = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for book in self.books.values():
            common = sum(1 for author in book.authors if author in known)
            if common and book.name not in member.borrowed:
                points[book.name] = points.get(book.name, 0) + common

    def advise(self, member):
        points = {}
        self.add_reader_points(member, points)
        self.add_author_points(member, points)
        best = sorted(points.items(), key=lambda entry: (-entry[1], entry[0]))
        for name, score in best[:3]:
            self.say("%s: %d" % (name, score))
        if not best:
            self.say("no advice")

    def trail(self, first, last):
        chains = {first.name: first.name}
        queue = [first.name]
        position = 0
        while position < len(queue) and last.name not in chains:
            current = queue[position]
            position += 1
            for book_name in sorted(self.members[current].borrowed):
                for other in sorted(self.books[book_name].borrowers):
                    if other not in chains:
                        chains[other] = "%s > %s > %s" % (chains[current], book_name, other)
                        queue.append(other)
        self.say(chains.get(last.name, "no trail"))

    # ------------------------------------------------------------ tables

    def table(self, titles, rows, names):
        """Print a table; the first "names" columns are aligned to the left."""
        every = [titles] + rows
        widths = [max(len(row[i]) for row in every) for i in range(len(titles))]
        for row in every:
            cells = []
            for i, cell in enumerate(row):
                if i < names:
                    cells.append(cell.ljust(widths[i]))
                else:
                    cells.append(cell.rjust(widths[i]))
            self.say(" ".join(cells).rstrip(" "))

    def late(self):
        entries = []
        for member in self.members.values():
            for loan in member.loans.values():
                if loan.due < self.today:
                    entries.append((loan.due, member.name, loan.book.name))
        if not entries:
            self.say("nothing late")
            return
        rows = []
        total_days = 0
        total_fee = NO_MONEY
        for due, member_name, book_name in sorted(entries):
            member = self.members[member_name]
            days, fee = self.late_fee(member, member.loans[book_name])
            total_days += days
            total_fee += fee
            rows.append([member_name, book_name, self.show_day(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        self.table(["member", "book", "due", "days", "fee"], rows, 2)

    def blocked(self):
        rows = []
        for name in sorted(self.members):
            member = self.members[name]
            for kind in member.blocked_kinds(self.today):
                rows.append([name, kind or "-", self.show_day(member.blocks[kind]),
                             money(member.debt())])
        if not rows:
            self.say("nobody is blocked")
            return
        self.table(["member", "kind", "until", "owes"], rows, 2)

    def shelf(self):
        if not self.books:
            self.say("no books")
            return
        rows = []
        totals = [0] * 5
        for name in sorted(self.books):
            book = self.books[name]
            copies = book.copies.values()
            numbers = [
                len(book.copies),
                len(book.shelf_copies()),
                sum(1 for copy in copies if copy.loan is not None),
                sum(1 for copy in copies if copy.holder is not None),
                len(book.waiting),
            ]
            totals = [total + number for total, number in zip(totals, numbers)]
            rows.append([name] + [str(number) for number in numbers])
        rows.append(["total"] + [str(number) for number in totals])
        self.table(["book", "copies", "shelf", "lent", "held", "waiting"], rows, 1)

    def summary(self, title, by_author):
        """The table of authors or of kinds."""
        if not self.books:
            self.say("no books")
            return
        found = {}
        for book in self.books.values():
            for key in book.authors if by_author else [book.kind]:
                totals = found.setdefault(key, [0, 0, 0, 0, 0])
                totals[0] += 1
                totals[1] += len(book.copies)
                totals[2] += book.lent
                totals[3] += book.ended_loans
                totals[4] += book.ended_days
        rows = []
        for key in sorted(found):
            books, copies, loans, ended, days = found[key]
            mean = "-"
            if ended:
                tenths = days * 10 // ended
                mean = "%d.%d" % (tenths // 10, tenths % 10)
            rows.append([key, str(books), str(copies), str(loans), mean])
        self.table([title, "books", "copies", "loans", "mean"], rows, 1)

    def money_table(self):
        if not self.members:
            self.say("no members")
            return
        rows = []
        count = 0
        totals = [NO_MONEY] * 4
        for name in sorted(self.groups):
            members = [member for member in self.members.values() if member.group == name]
            amounts = [
                sum((member.fees for member in members), NO_MONEY),
                sum((member.paid for member in members), NO_MONEY),
                sum((member.debt() for member in members), NO_MONEY),
                sum((member.waived for member in members), NO_MONEY),
            ]
            count += len(members)
            totals = [total + amount for total, amount in zip(totals, amounts)]
            rows.append(money_row(name, len(members), amounts))
        rows.append(money_row("total", count, totals))
        titles = ["group", "members", "fees", "paid", "owed", "waived"]
        # The last column is only there if something was waived.
        if not totals[-1]:
            titles = titles[:-1]
            rows = [row[:-1] for row in rows]
        self.table(titles, rows, 1)

    def rates(self):
        if not self.kinds:
            self.say("no kinds")
            return
        groups = sorted(self.groups)
        rows = []
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            row = [name, str(kind.days), str(kind.times), exact_money(kind.fee)]
            row.extend([exact_money(self.day_fee(kind, self.groups[group])) for group in groups])
            rows.append(row)
        self.table(["kind", "days", "times", "fee"] + groups, rows, 1)

    def popular(self, most):
        books = [book for book in self.books.values() if book.lent]
        if not books:
            self.say("no loans")
            return
        books.sort(key=lambda book: (-book.lent, book.name))
        place = 1
        for position, book in enumerate(books):
            if position and book.lent < books[position - 1].lent:
                place = position + 1
            if place > most:
                break
            self.say("%d. %s, %d loans" % (place, book.name, book.lent))

    # ------------------------------------------------------------ reports

    def report(self, subject, first, last):
        """The table about the members or the authors, for a span of days."""
        if last < first:
            raise CommandError("day %s is before day %s"
                               % (self.show_day(last), self.show_day(first)))
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events):
        if not events:
            self.say("nothing happened")
            return
        tallies = {}
        total = Tally()
        for event in events:
            if event.member not in tallies:
                tallies[event.member] = Tally()
            tallies[event.member].count(event)
            total.count(event)
        rows = [tallies[name].row(name) for name in sorted(tallies)]
        rows.append(total.row("total"))
        titles = ["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
        self.table(titles, rows, 1)

    def report_authors(self, events):
        # By the name of the author; both have the same names.
        loans = {}
        fees = {}
        total_loans = 0
        total_fees = NO_MONEY
        for event in events:
            if event.what not in ("lent", "fee"):
                continue
            authors = self.books[event.book].authors
            for author in authors:
                if author not in loans:
                    loans[author] = 0
                    fees[author] = NO_MONEY
            if event.what == "lent":
                total_loans += 1
                for author in authors:
                    loans[author] += 1
            else:
                total_fees += event.amount
                for author in authors:
                    fees[author] += event.amount / len(authors)
        if not loans:
            self.say("nothing happened")
            return
        rows = [[name, str(loans[name]), money(fees[name])] for name in sorted(loans)]
        rows.append(["total", str(total_loans), money(total_fees)])
        self.table(["author", "loans", "fees"], rows, 1)

    # ------------------------------------------------------------ commands

    def find_named(self, forms, fields):
        """Complain about the first kind, group, member or book that is not there."""
        for form, field in zip(forms, fields):
            form = form.rstrip("?")
            if form == "kind" and field not in self.kinds:
                raise CommandError("no kind " + field)
            if form == "group" and field not in self.groups:
                raise CommandError("no group " + field)
            if form == "member" and field not in self.members:
                raise CommandError("no member " + field)
            if form == "book" and field not in self.books:
                raise CommandError("no book " + field)

    def execute(self, command, fields):
        """Do a command whose fields have the right forms."""
        forms = FORMS[command]
        if command in ONLY_WHEN_OPEN and not self.is_open(self.today):
            raise CommandError("closed on day " + self.show_day(self.today))
        if command == "book":
            self.check_new_book(fields[0], fields[2].split("+"))
        self.find_named(forms, fields)
        if command == "kind":
            self.set_kind(fields[0], fields[1], fields[2], fields[3])
        elif command == "group":
            self.set_group(fields[0], fields[1], fields[2], fields[3])
        elif command == "book":
            self.add_book(fields)
        elif command == "credit":
            self.credit(self.books[fields[0]], fields[1])
        elif command == "copies":
            self.add_copies(self.books[fields[0]], int(fields[1]))
        elif command == "remove":
            self.remove_copy(self.books[fields[0]], int(fields[1]))
        elif command == "member":
            self.set_member(fields[0], fields[1])
        elif command == "weekday":
            self.set_weekday(int(fields[0]), fields[1])
        elif command == "holiday":
            self.set_holiday(day_of(fields[0]))
        elif command == "calendar":
            self.calendar(int(fields[0]))
        elif command == "day":
            self.go_to_day(day_of(fields[0]))
        elif command == "dates":
            self.weeks = fields[0] == "weeks"
        elif command == "pay":
            self.pay_command(fields)
        elif command == "bill":
            self.bill(self.members[fields[0]])
        elif command == "block":
            kind = fields[2] if len(fields) == 3 else ALL_KINDS
            self.block(self.members[fields[0]], int(fields[1]), kind)
        elif command == "unblock":
            self.unblock_command(fields)
        elif command == "blocked":
            self.blocked()
        elif command in ONLY_WHEN_OPEN:
            self.loan_command(command, self.members[fields[0]], self.books[fields[1]])
        elif command == "look":
            self.look(self.books[fields[0]])
        elif command == "account":
            self.account(self.members[fields[0]])
        elif command == "history":
            self.history(self.members[fields[0]])
        elif command == "find":
            self.find(fields)
        elif command == "advise":
            self.advise(self.members[fields[0]])
        elif command == "trail":
            self.trail(self.members[fields[0]], self.members[fields[1]])
        elif command == "late":
            self.late()
        elif command == "shelf":
            self.shelf()
        elif command == "rates":
            self.rates()
        elif command == "report":
            self.report(fields[0], day_of(fields[1]), day_of(fields[2]))
        elif command == "popular":
            self.popular(int(fields[0]))
        elif command == "author":
            self.author(fields[0])
        elif command == "authors":
            self.summary("author", True)
        elif command == "kinds":
            self.summary("kind", False)
        else:
            self.money_table()

    def pay_command(self, fields):
        member = self.members[fields[0]]
        amount = cents_of(fields[1])
        if len(fields) == 2:
            self.pay(member, amount, member.items, "")
        else:
            book = self.books[fields[2]]
            self.pay(member, amount, member.items_for(book), " for " + book.name)

    def unblock_command(self, fields):
        member = self.members[fields[0]]
        if len(fields) == 1:
            self.unblock(member)
        else:
            self.unblock_kind(member, fields[1])

    def loan_command(self, command, member, book):
        if command in NOT_WHEN_BLOCKED:
            self.check_not_blocked(member, book)
        if command == "lend":
            self.lend(member, book)
        elif command == "return":
            self.take_back(member, book)
        elif command == "extend":
            self.extend(member, book)
        elif command == "lost":
            self.lose(member, book)
        elif command == "reserve":
            self.reserve(member, book)
        elif command == "waive":
            self.waive(member, book)
        else:
            self.cancel(member, book)


class Step:
    """A changing command and the library on its other side.

    That is the library before the command if the command can be taken back,
    and the library after it if the command can be done again.
    """

    def __init__(self, text, library):
        self.text = text
        self.library = library


class Desk:
    """Takes the commands, and remembers them to take them back."""

    def __init__(self):
        self.output = []
        self.library = Library(self.output)
        # The steps to take back and to do again, the next one last.
        self.done = []
        self.undone = []
        # The error of undo when there are no steps to take back.
        self.undo_error = "nothing to undo"

    def execute(self, words):
        command = words[0]
        fields = words[1:]
        if command not in FORMS:
            raise CommandError("unknown command " + command)
        check_fields(FORMS[command], fields)
        if command == "undo":
            self.undo()
        elif command == "redo":
            self.redo()
        elif command == "log":
            self.log()
        elif command in CHANGING:
            self.change(words)
        else:
            self.library.execute(command, fields)

    def change(self, words):
        if words[0] == "day":
            self.library.execute(words[0], words[1:])
            self.done = []
            self.undo_error = "the day cannot go back"
        else:
            before = self.library.twin()
            self.library.execute(words[0], words[1:])
            self.done.append(Step(" ".join(words), before))
            if len(self.done) > MOST_UNDONE:
                self.done.pop(0)
                # The command before the remaining steps is not a day any more.
                self.undo_error = "nothing to undo"
        self.undone = []

    def undo(self):
        if not self.done:
            raise CommandError(self.undo_error)
        step = self.done.pop()
        self.undone.append(Step(step.text, self.library))
        self.library = step.library
        self.output.append("undone: " + step.text)

    def redo(self):
        if not self.undone:
            raise CommandError("nothing to redo")
        step = self.undone.pop()
        self.done.append(Step(step.text, self.library))
        self.library = step.library
        self.output.append("done again: " + step.text)

    def log(self):
        if not self.done:
            self.output.append("nothing to undo")
        for number, step in enumerate(reversed(self.done), 1):
            self.output.append("%d. %s" % (number, step.text))


def fits(word, targets):
    if word.endswith("*"):
        return any(target.startswith(word[:-1]) for target in targets)
    return word in targets


def in_words(names):
    """The names as a list in a sentence: "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def money_row(name, members, amounts):
    return [name, str(members)] + [money(amount) for amount in amounts]


def main():
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            desk.execute(words)
        except CommandError as error:
            desk.output.append("line %d: %s" % (number, error.message))
    for text in desk.output:
        print(text)


if __name__ == "__main__":
    main()
