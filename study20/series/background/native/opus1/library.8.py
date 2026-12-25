"""Keep the books, members and loans of a lending library."""

import re
import sys
from fractions import Fraction

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,11}\Z")
NUMBER_RE = re.compile(r"[0-9]+\Z")
AMOUNT_RE = re.compile(r"[0-9]+(\.[0-9][0-9])?\Z")
WEEK_DAY_RE = re.compile(r"w([0-9]+)\.([0-9]+)\Z")
MOST_AMOUNT = 999999
MOST_DAY = 9999
MOST_AUTHORS = 5
MOST_ITEM_AGE = 30
MOST_UNDONE = 20
MOST_LATE_DAYS = 10
BLOCK_DAYS = 14
ALL_KINDS = ""

# What can happen to a member, as in the columns of the report.
EVENTS = ("lent", "returned", "lost", "fees", "paid", "waived", "blocks")
EVENTS_WITH_AMOUNT = ("fees", "paid", "waived")

# The forms of the fields. "kind", "group", "book" and "member" are names of
# things that must be there, "name" is any name, "authors" are names with a +
# between them, "rate" is an amount for a number of days, "day" is a day in one of
# its two forms. A form with + takes the rest, a last form with ? may be missing.
FORMS = {
    "kind": ("name", "n:1:365", "n:0:9", "rate"),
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
    "authors": (),
    "author": ("name",),
    "kinds": (),
    "rates": (),
    "money": (),
    "report": ("members|authors", "day", "day"),
    "dates": ("weeks|numbers",),
    "undo": (),
    "redo": (),
    "log": (),
}

ONLY_WHEN_OPEN = ("lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive")
NOT_WHEN_BLOCKED = ("lend", "reserve")
CHANGING = ("kind", "group", "book", "copies", "remove", "member", "weekday", "holiday",
            "day", "lend", "return", "extend", "lost", "reserve", "cancel", "pay",
            "block", "unblock", "credit", "waive", "dates")


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def cents_of(field):
    whole, _, rest = field.partition(".")
    return int(whole) * 100 + int(rest or "0")


def amount_of(field):
    """The exact number of hundredths; all amounts are kept like this."""
    return Fraction(cents_of(field))


def rate_of(field):
    """The amount for one day, from a field such as 0.50/3."""
    amount, _, days = field.partition("/")
    return amount_of(amount) / int(days or "1")


def day_of(field):
    """The number of a day, from a field such as 8 or w2.1, or 0 if it is wrong."""
    if NUMBER_RE.match(field):
        return int(field)
    match = WEEK_DAY_RE.match(field)
    if match is None:
        return 0
    week = int(match.group(1))
    weekday = int(match.group(2))
    if week < 1 or not 1 <= weekday <= 7:
        return 0
    return (week - 1) * 7 + weekday


def money(amount):
    """The amount, rounded down to whole hundredths."""
    cents = amount.numerator // amount.denominator
    return "%d.%02d" % (cents // 100, cents % 100)


def exact_money(amount):
    text = money(amount)
    rest = amount - amount.numerator // amount.denominator
    if rest:
        text += "+%d/%d" % (rest.numerator, rest.denominator)
    return text


def has_form(form, field):
    if form in ("name", "kind", "group", "book", "member"):
        return NAME_RE.match(field) is not None
    if form == "authors":
        names = field.split("+")
        return len(names) <= MOST_AUTHORS and all(has_form("name", name) for name in names)
    if form == "word":
        return True
    if form == "day":
        return 1 <= day_of(field) <= MOST_DAY
    if form == "rate":
        amount, slash, days = field.partition("/")
        return has_form("amount:0", amount) and (not slash or has_form("n:1:99", days))
    if form.startswith("amount:"):
        if not AMOUNT_RE.match(field):
            return False
        return int(form[7:]) <= cents_of(field) <= MOST_AMOUNT
    if form.startswith("n:"):
        _, low, high = form.split(":")
        return NUMBER_RE.match(field) is not None and int(low) <= int(field) <= int(high)
    return field in form.split("|")


def check_fields(forms, fields):
    repeated = len(forms) > 0 and forms[-1].endswith("+")
    optional = len(forms) > 0 and forms[-1].endswith("?")
    least = len(forms) - 1 if optional else len(forms)
    if len(fields) < least or (not repeated and len(fields) > len(forms)):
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


def day_fee(kind, group):
    """What a member of the group pays for one day with a late book of the kind."""
    return kind.fee * group.percent / 100


def total_amount(amounts):
    return sum(amounts, Fraction(0))


def blocked_for(kind):
    return "blocked" if kind == ALL_KINDS else "blocked for " + kind


class Copy:
    def __init__(self, number):
        self.number = number
        self.loan = None
        self.holder = None
        self.held_until = 0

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


class Item:
    """A fee that is not paid yet, or only a part of it."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Note:
    """An entry in a history; until is the day at its end, or 0."""

    def __init__(self, day, text, until):
        self.day = day
        self.text = text
        self.until = until


class Event:
    """One of the EVENTS; the name of the book and the amount may be missing."""

    def __init__(self, day, what, member, book, amount):
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.amount = amount


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.loans = {}
        self.items = []
        self.fees = Fraction(0)
        self.paid = Fraction(0)
        self.waived = Fraction(0)
        self.history = []
        self.borrowed = set()
        # The last day of each block by its kind, or by ALL_KINDS.
        self.blocks = {}

    def debt(self):
        return total_amount([item.left for item in self.items])

    def debt_for(self, book):
        return total_amount([item.left for item in self.items if item.book is book])


class Library:
    def __init__(self):
        self.output = []
        self.prefix = ""
        self.today = 1
        self.weeks = False
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.events = []

    def say(self, text):
        self.output.append(self.prefix + text)

    # ------------------------------------------------------------ days

    def date(self, day):
        """A day as it is printed at present."""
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

    def late_fee(self, member, loan):
        """The open days that a loan is late, and the fee for them."""
        days = self.open_days_between(loan.due, self.today)
        fee = days * day_fee(self.kinds[loan.book.kind], self.groups[member.group])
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
                 % (copy.number, book.name, copy.holder.name, self.date(day)))

    def add_copies(self, book, count):
        for _ in range(count):
            book.last_number += 1
            copy = Copy(book.last_number)
            book.copies[copy.number] = copy
            self.free_copy(book, copy)

    # ------------------------------------------------------------ setting up

    def set_kind(self, name, days, times, fee):
        self.kinds[name] = Kind(name, int(days), int(times), rate_of(fee))

    def set_group(self, name, most, percent, limit):
        self.groups[name] = Group(name, int(most), int(percent), amount_of(limit))

    def add_book(self, fields):
        name, kind, authors, price, count = fields[:5]
        book = Book(name, kind, authors.split("+"), amount_of(price), " ".join(fields[5:]))
        self.books[name] = book
        self.add_copies(book, int(count))

    def credit(self, book, author):
        if author in book.authors:
            raise CommandError("%s is an author of %s already" % (author, book.name))
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError("%s has %d authors" % (book.name, len(book.authors)))
        book.authors.append(author)
        self.say("%s is by %s" % (book.name, listed(book.authors)))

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
            raise CommandError("day %s is over" % self.date(day))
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
        texts = [self.date(first) if first == last
                 else "%s-%s" % (self.date(first), self.date(last))
                 for first, last in ranges]
        self.say("open: " + ", ".join(texts))

    def go_to_day(self, target):
        if target <= self.today:
            raise CommandError("day %s is over" % self.date(target))
        for day in range(self.today + 1, target + 1):
            self.today = day
            self.prefix = "day %s: " % self.date(day)
            self.drop_holds()
            self.report_late()
            self.end_blocks()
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

    def end_blocks(self):
        for name in sorted(self.members):
            blocks = self.members[name].blocks
            for kind in sorted(blocks):
                if blocks[kind] < self.today:
                    del blocks[kind]
                    self.say("%s is not %s any more" % (name, blocked_for(kind)))

    # ------------------------------------------------------------ blocking

    def block_text(self, member, kind):
        return "%s until day %s" % (blocked_for(kind), self.date(member.blocks[kind]))

    def block(self, member, days, kind):
        last = max(member.blocks.get(kind, 0), self.today + days)
        member.blocks[kind] = last
        self.record("blocks", member)
        self.note(member, blocked_for(kind), last)
        self.say(self.block_text(member, kind))

    def unblock(self, member):
        if not member.blocks:
            raise CommandError("%s is not blocked" % member.name)
        member.blocks.clear()
        self.note(member, "unblocked")

    def unblock_kind(self, member, kind):
        if kind not in member.blocks:
            raise CommandError("%s is not %s" % (member.name, blocked_for(kind)))
        del member.blocks[kind]
        self.note(member, "un" + blocked_for(kind))

    def check_blocks(self, member, book):
        for kind in (ALL_KINDS, book.kind):
            if kind in member.blocks:
                raise CommandError("%s is %s" % (member.name, self.block_text(member, kind)))

    # ------------------------------------------------------------ loans

    def note(self, member, text, until=0):
        member.history.append(Note(self.today, text, until))

    def record(self, what, member, book_name="", amount=Fraction(0)):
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
        if member.items and member.items[0].day + MOST_ITEM_AGE < self.today:
            oldest = member.items[0]
            raise CommandError("%s owes %s since day %s"
                               % (member.name, money(oldest.left), self.date(oldest.day)))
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
        self.record("lent", member, book.name)
        self.note(member, "lent " + book.name, due)
        self.say("copy %d until day %s" % (copy.number, self.date(due)))

    def end_loan(self, member, loan):
        del member.loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.today - loan.start

    def charge(self, member, book, fee):
        if fee:
            member.items.append(Item(self.today, book, fee))
            member.fees += fee
            self.record("fees", member, book.name, fee)
            self.note(member, "fee %s for %s" % (money(fee), book.name))

    def take_back(self, member, book):
        loan = self.loan_of(member, book)
        days, fee = self.late_fee(member, loan)
        self.end_loan(member, loan)
        self.record("returned", member, book.name)
        self.note(member, "returned " + book.name)
        self.charge(member, book, fee)
        if days:
            self.say("late by %d days, fee %s" % (days, money(fee)))
        else:
            self.say("in time")
        if days > MOST_LATE_DAYS:
            self.block(member, BLOCK_DAYS, book.kind)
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
            raise CommandError("day %s is not later" % self.date(due))
        loan.due = due
        loan.extensions += 1
        self.note(member, "extended " + book.name, due)
        self.say("until day %s" % self.date(due))

    def lose(self, member, book):
        loan = self.loan_of(member, book)
        self.end_loan(member, loan)
        del book.copies[loan.copy.number]
        self.record("lost", member, book.name)
        self.note(member, "lost " + book.name)
        self.charge(member, book, book.price)
        self.say("fee " + money(book.price))
        self.block(member, BLOCK_DAYS, book.kind)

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

    def pay(self, member, amount):
        if amount > member.debt():
            raise CommandError("%s owes only %s" % (member.name, money(member.debt())))
        self.pay_items(member, member.items, amount)
        self.note(member, "paid " + money(amount))
        self.say("%s owes %s" % (member.name, money(member.debt())))

    def pay_for(self, member, amount, book):
        owed = member.debt_for(book)
        if amount > owed:
            raise CommandError("%s owes only %s for %s" % (member.name, money(owed), book.name))
        self.pay_items(member, [item for item in member.items if item.book is book], amount)
        self.note(member, "paid %s for %s" % (money(amount), book.name))
        self.say("%s owes %s" % (member.name, money(member.debt())))

    def pay_items(self, member, items, amount):
        """Pay these items of a member, the oldest one first."""
        member.paid += amount
        self.record("paid", member, amount=amount)
        for item in items:
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        member.items = [item for item in member.items if item.left > 0]
        rest = member.debt()
        if 0 < rest < 1:
            self.forgive(member, rest)
            member.items = []

    def forgive(self, member, amount):
        member.waived += amount
        self.record("waived", member, amount=amount)

    def waive(self, member, book):
        owed = member.debt_for(book)
        if not owed:
            raise CommandError("%s owes nothing for %s" % (member.name, book.name))
        member.items = [item for item in member.items if item.book is not book]
        self.forgive(member, owed)
        self.note(member, "waived %s for %s" % (money(owed), book.name))
        self.say(money(owed) + " waived")

    # ------------------------------------------------------------ questions

    def look(self, book):
        self.say("%s: %s, by %s, %s, %s"
                 % (book.name, book.title, listed(book.authors), book.kind,
                    money(book.price)))
        holders = {}
        for member in self.members.values():
            for loan in member.loans.values():
                if loan.book is book:
                    holders[loan.copy.number] = member.name
        for number in sorted(book.copies):
            copy = book.copies[number]
            if copy.loan is not None:
                state = "lent to %s until day %s" % (holders[number], self.date(copy.loan.due))
                if copy.loan.due < self.today:
                    state += ", late"
            elif copy.holder is not None:
                state = "held for %s until day %s" % (copy.holder.name,
                                                      self.date(copy.held_until))
            else:
                state = "on the shelf"
            self.say("copy %d: %s" % (number, state))
        if book.waiting:
            self.say("waiting: " + ", ".join(member.name for member in book.waiting))
        self.say("lent %d times" % book.lent)

    def account(self, member):
        text = "%s, %s, owes %s" % (member.name, member.group, money(member.debt()))
        for kind in sorted(member.blocks):
            text += ", " + self.block_text(member, kind)
        self.say(text)
        loans = sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name))
        for loan in loans:
            text = "%s copy %d until day %s" % (loan.book.name, loan.copy.number,
                                                self.date(loan.due))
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
                self.say("%s is held until day %s" % (name, self.date(copy.held_until)))
            elif member in book.waiting:
                self.say("%s is reserved, place %d" % (name, book.waiting.index(member) + 1))

    def bill(self, member):
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            text = "day %s: %s for %s" % (self.date(item.day), exact_money(item.amount),
                                          item.book.name)
            if item.left < item.amount:
                text += ", %s left" % exact_money(item.left)
            self.say(text)
        self.say("owes " + exact_money(member.debt()))

    def history(self, member):
        if not member.history:
            self.say("no history")
        for note in member.history:
            text = "day %s: %s" % (self.date(note.day), note.text)
            if note.until:
                text += " until day " + self.date(note.until)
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
                         % (name, book.title, listed(book.authors),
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
                text += ", with " + listed(others)
            self.say(text)
        self.say("%d books, lent %d times" % (len(books), sum(book.lent for book in books)))

    def add_reader_points(self, member, points):
        """Points for books that were borrowed by members with the same books."""
        for other in self.members.values():
            if other is member:
                continue
            common = len(member.borrowed & other.borrowed)
            if not common:
                continue
            for name in other.borrowed - member.borrowed:
                points[name] = points.get(name, 0) + common

    def add_author_points(self, member, points):
        """Points for books by the authors of the books of this member."""
        known = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for name, book in self.books.items():
            common = sum(1 for author in book.authors if author in known)
            if common and name not in member.borrowed:
                points[name] = points.get(name, 0) + common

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
        total_fee = Fraction(0)
        for due, member_name, book_name in sorted(entries):
            member = self.members[member_name]
            days, fee = self.late_fee(member, member.loans[book_name])
            total_days += days
            total_fee += fee
            rows.append([member_name, book_name, self.date(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        self.table(["member", "book", "due", "days", "fee"], rows, 2)

    def blocked(self):
        rows = []
        for name in sorted(self.members):
            member = self.members[name]
            for kind in sorted(member.blocks):
                rows.append([name, kind or "-", self.date(member.blocks[kind]),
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
            keys = book.authors if by_author else [book.kind]
            for key in keys:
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

    def rates(self):
        if not self.kinds:
            self.say("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows = []
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            row = [name, str(kind.days), str(kind.times), exact_money(kind.fee)]
            for group in groups:
                row.append(exact_money(day_fee(kind, group)))
            rows.append(row)
        titles = ["kind", "days", "times", "fee"] + [group.name for group in groups]
        self.table(titles, rows, 1)

    def money_table(self):
        if not self.members:
            self.say("no members")
            return
        rows = []
        for name in sorted(self.groups):
            members = [member for member in self.members.values() if member.group == name]
            rows.append(money_row(name, members))
        everybody = list(self.members.values())
        rows.append(money_row("total", everybody))
        titles = ["group", "members", "fees", "paid", "owed", "waived"]
        if not any(member.waived for member in everybody):
            titles.pop()
            rows = [row[:-1] for row in rows]
        self.table(titles, rows, 1)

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

    def events_between(self, first, last):
        if last < first:
            raise CommandError("day %s is before day %s" % (self.date(last), self.date(first)))
        return [event for event in self.events if first <= event.day <= last]

    def report_members(self, first, last):
        events = self.events_between(first, last)
        if not events:
            self.say("nothing happened")
            return
        events_of = {}
        for event in events:
            events_of.setdefault(event.member, []).append(event)
        rows = [member_row(name, events_of[name]) for name in sorted(events_of)]
        rows.append(member_row("total", events))
        self.table(["member"] + list(EVENTS), rows, 1)

    def report_authors(self, first, last):
        events = self.events_between(first, last)
        lent = [event for event in events if event.what == "lent"]
        charged = [event for event in events if event.what == "fees"]
        if not lent and not charged:
            self.say("nothing happened")
            return
        loans = {}
        for event in lent:
            for author in self.books[event.book].authors:
                loans[author] = loans.get(author, 0) + 1
        fees = {}
        for event in charged:
            authors = self.books[event.book].authors
            for author in authors:
                fees[author] = fees.get(author, Fraction(0)) + event.amount / len(authors)
        rows = []
        for author in sorted(set(loans) | set(fees)):
            rows.append([author, str(loans.get(author, 0)),
                         money(fees.get(author, Fraction(0)))])
        total = total_amount([event.amount for event in charged])
        rows.append(["total", str(len(lent)), money(total)])
        self.table(["author", "loans", "fees"], rows, 1)

    # ------------------------------------------------------------ commands

    def find_named(self, forms, fields):
        """Complain about the first kind, group, member or book that is not there."""
        for full_form, field in zip(forms, fields):
            form = full_form.rstrip("?")
            if form == "kind" and field not in self.kinds:
                raise CommandError("no kind " + field)
            if form == "group" and field not in self.groups:
                raise CommandError("no group " + field)
            if form == "member" and field not in self.members:
                raise CommandError("no member " + field)
            if form == "book" and field not in self.books:
                raise CommandError("no book " + field)

    def check_new_book(self, name, authors):
        if name in self.books:
            raise CommandError("book %s is there already" % name)
        for position, author in enumerate(authors):
            if author in authors[:position]:
                raise CommandError("author %s is there twice" % author)

    def execute(self, command, fields):
        if command not in FORMS:
            raise CommandError("unknown command " + command)
        forms = FORMS[command]
        check_fields(forms, fields)
        if command in ONLY_WHEN_OPEN and not self.is_open(self.today):
            raise CommandError("closed on day %s" % self.date(self.today))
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
        elif command == "dates":
            self.weeks = fields[0] == "weeks"
        elif command == "holiday":
            self.set_holiday(day_of(fields[0]))
        elif command == "calendar":
            self.calendar(int(fields[0]))
        elif command == "day":
            self.go_to_day(day_of(fields[0]))
        elif command == "pay" and len(fields) == 2:
            self.pay(self.members[fields[0]], amount_of(fields[1]))
        elif command == "pay":
            self.pay_for(self.members[fields[0]], amount_of(fields[1]), self.books[fields[2]])
        elif command == "bill":
            self.bill(self.members[fields[0]])
        elif command == "block":
            kind = fields[2] if len(fields) > 2 else ALL_KINDS
            self.block(self.members[fields[0]], int(fields[1]), kind)
        elif command == "unblock" and len(fields) == 1:
            self.unblock(self.members[fields[0]])
        elif command == "unblock":
            self.unblock_kind(self.members[fields[0]], fields[1])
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
        elif command == "popular":
            self.popular(int(fields[0]))
        elif command == "authors":
            self.summary("author", True)
        elif command == "author":
            self.author(fields[0])
        elif command == "kinds":
            self.summary("kind", False)
        elif command == "rates":
            self.rates()
        elif command == "report" and fields[0] == "members":
            self.report_members(day_of(fields[1]), day_of(fields[2]))
        elif command == "report":
            self.report_authors(day_of(fields[1]), day_of(fields[2]))
        else:
            self.money_table()

    def loan_command(self, command, member, book):
        if command in NOT_WHEN_BLOCKED:
            self.check_blocks(member, book)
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


class Desk:
    """Takes the commands for the library, and can take them back.

    Every changing command is kept. To take one back, all those before it are
    done again in a new library. A day that has begun cannot be taken back.
    """

    def __init__(self):
        self.library = Library()
        self.done = []
        self.undone = []
        self.can_undo = 0

    def execute(self, words):
        command = words[0]
        if command == "undo":
            check_fields(FORMS[command], words[1:])
            self.undo()
        elif command == "redo":
            check_fields(FORMS[command], words[1:])
            self.redo()
        elif command == "log":
            check_fields(FORMS[command], words[1:])
            self.log()
        else:
            self.library.execute(command, words[1:])
            if command in CHANGING:
                self.keep(words)
                self.undone = []

    def keep(self, words):
        self.done.append(words)
        if words[0] == "day":
            self.can_undo = 0
        else:
            self.can_undo = min(self.can_undo + 1, MOST_UNDONE)

    def undo(self):
        if self.done and self.done[-1][0] == "day":
            raise CommandError("the day cannot go back")
        if not self.can_undo:
            raise CommandError("nothing to undo")
        words = self.done.pop()
        self.undone.append(words)
        self.can_undo -= 1
        output = self.library.output
        self.library = Library()
        for earlier in self.done:
            self.library.execute(earlier[0], earlier[1:])
        self.library.output = output
        self.library.say("undone: " + " ".join(words))

    def redo(self):
        if not self.undone:
            raise CommandError("nothing to redo")
        words = self.undone.pop()
        output = self.library.output
        self.library.output = []
        self.library.execute(words[0], words[1:])
        self.library.output = output
        self.keep(words)
        self.library.say("done again: " + " ".join(words))

    def log(self):
        if not self.can_undo:
            self.library.say("nothing to undo")
        for number in range(1, self.can_undo + 1):
            self.library.say("%d. %s" % (number, " ".join(self.done[-number])))


def listed(names):
    """The names as in "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def fits(word, targets):
    if word.endswith("*"):
        return any(target.startswith(word[:-1]) for target in targets)
    return word in targets


def member_row(name, events):
    row = [name]
    for what in EVENTS:
        amounts = [event.amount for event in events if event.what == what]
        if what in EVENTS_WITH_AMOUNT:
            row.append(money(total_amount(amounts)))
        else:
            row.append(str(len(amounts)))
    return row


def money_row(name, members):
    return [
        name,
        str(len(members)),
        money(total_amount([member.fees for member in members])),
        money(total_amount([member.paid for member in members])),
        money(total_amount([member.debt() for member in members])),
        money(total_amount([member.waived for member in members])),
    ]


def main():
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            desk.execute(words)
        except CommandError as error:
            desk.library.say("line %d: %s" % (number, error.message))
    for text in desk.library.output:
        print(text)


if __name__ == "__main__":
    main()
