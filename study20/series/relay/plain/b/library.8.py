"""Keep the books, members and loans of a lending library."""

import math
import re
import sys
from collections import deque, namedtuple
from fractions import Fraction

NAME_RE = re.compile(r"[a-z][a-z0-9-]{0,11}\Z")
NUMBER_RE = re.compile(r"[0-9]+\Z")
WEEK_DAY_RE = re.compile(r"w([0-9]+)\.([0-9]+)\Z")
AMOUNT_RE = re.compile(r"[0-9]+(\.[0-9][0-9])?\Z")
MOST_AMOUNT = 999999
MOST_DAY = 9999
MOST_AUTHORS = 5
MOST_ITEM_AGE = 30  # days that an item can be open before nothing is lent any more
MOST_UNDO = 20
MOST_LATE_DAYS = 10  # open days that a loan can be late before the member is blocked
PENALTY_DAYS = 14  # how long he is blocked then, or when he loses a book
ALL_KINDS = ""  # stands for the kind in a block for all kinds; sorted before every name

# The forms of the fields. "kind", "group", "book" and "member" are names of
# things that must be there, "name" is any name, "authors" are names with a +
# between them, "fee" is an amount with or without /N behind it, and
# "day" is a day as a number or as wWEEK.WEEKDAY. A form with + at its end takes
# the rest, one with ? at its end can be left out.
#
# Amounts are in hundredths: whole numbers, or exact Fractions where a fee for
# one day or a share of it does not make whole ones.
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
    "rates": (),
    "report": ("members|authors", "day", "day"),
    "blocked": (),
    "dates": ("weeks|numbers",),
    "undo": (),
    "redo": (),
    "log": (),
}

# The commands that can be taken back. A day cannot: nothing before it can be
# taken back any more.
CHANGING = ("kind", "group", "book", "copies", "remove", "member", "weekday", "holiday",
            "lend", "return", "extend", "lost", "reserve", "cancel", "pay", "block",
            "unblock", "credit", "waive", "dates")

ONLY_WHEN_OPEN = ("lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive")
NOT_WHEN_BLOCKED = ("lend", "reserve")


# Something that happened, for the reports. "what" is the column of the report of
# members that it counts in, and "amount" what it adds there: 1 for a thing that
# is counted, else an amount of money. "book" is None if it is about no book.
Event = namedtuple("Event", "day what member book amount")

# A line in the history of a member. "until" is the day that it ends with, or None.
Note = namedtuple("Note", "day text until")


class CommandError(Exception):
    def __init__(self, message):
        super().__init__(message)
        self.message = message


def cents_of(field):
    whole, _, rest = field.partition(".")
    return int(whole) * 100 + int(rest or "0")


def fee_of(field):
    """The fee for one day of an AMOUNT or AMOUNT/N."""
    amount, _, days = field.partition("/")
    return Fraction(cents_of(amount), int(days or "1"))


def day_of(field):
    """The day that a field in one of the two forms of a day means, or None."""
    if NUMBER_RE.match(field):
        day = int(field)
    else:
        match = WEEK_DAY_RE.match(field)
        if match is None:
            return None
        week, weekday = int(match.group(1)), int(match.group(2))
        if week < 1 or not 1 <= weekday <= 7:
            return None
        day = (week - 1) * 7 + weekday
    return day if 1 <= day <= MOST_DAY else None


def money(cents):
    """An amount, rounded down to whole hundredths."""
    whole = math.floor(cents)
    return "%d.%02d" % (whole // 100, whole % 100)


def exact_money(cents):
    """An amount, followed by +P/Q for a part of a hundredth that is left over."""
    text = money(cents)
    part = cents - math.floor(cents)
    if part:
        text += "+%d/%d" % (part.numerator, part.denominator)
    return text


def daily_fee(kind, group):
    """The fee for one open day of this kind for the members of this group."""
    return Fraction(kind.fee * group.percent, 100)


def has_form(form, field):
    if form in ("name", "kind", "group", "book", "member"):
        return NAME_RE.match(field) is not None
    if form == "authors":
        names = field.split("+")
        return len(names) <= MOST_AUTHORS and all(has_form("name", name) for name in names)
    if form == "word":
        return True
    if form == "day":
        return day_of(field) is not None
    if form == "fee":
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
    required = sum(1 for form in forms if not form.endswith("?"))
    if len(fields) < required or (not repeated and len(fields) > len(forms)):
        raise CommandError("wrong number of fields")
    for position, field in enumerate(fields):
        form = forms[min(position, len(forms) - 1)].rstrip("+?")
        if not has_form(form, field):
            raise CommandError("bad field " + field)


def blocked_words(kind):
    return "blocked" if kind == ALL_KINDS else "blocked for " + kind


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
    """A fee that has not been settled in full."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


def left_of(items):
    return sum(item.left for item in items)


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.loans = {}
        self.items = []  # the open items, in the order in which they began
        self.fees = 0
        self.paid = 0
        self.waived = 0
        self.history = []
        self.borrowed = set()
        self.blocks = {}  # the last day of each block by kind or ALL_KINDS, also of old ones

    @property
    def debt(self):
        return left_of(self.items)

    def items_for(self, book):
        return [item for item in self.items if item.book is book]

    def settle(self, items, amount):
        """Take an amount off these open items, the oldest one first."""
        for item in items:
            part = min(item.left, amount)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left]


def copy_attributes(thing):
    """The attributes of an object, with copies of its lists, sets and dicts."""
    return {name: value.copy() if isinstance(value, (list, set, dict)) else value
            for name, value in vars(thing).items()}


class Snapshot:
    """The state of some objects at one moment, to go back to it once.

    The objects themselves stay the same, so that they can go on referring to
    each other; only their attributes are kept and put back. A list, set or
    dict in an attribute must not have others inside that change.
    """

    def __init__(self, things):
        self.saved = [(thing, copy_attributes(thing)) for thing in things]

    def restore(self):
        for thing, attributes in self.saved:
            vars(thing).update(attributes)


class Journal:
    """The commands that can be taken back or done again."""

    def __init__(self):
        # Entries are (text, snapshot): the state before a command that was
        # done, and the state after one that was taken back.
        self.done = deque(maxlen=MOST_UNDO)
        self.undone = []
        # Whether the command before the oldest one in done is day.
        self.begins_with_day = False

    def start_day(self):
        """Forget all commands, because a day that has begun cannot be taken back."""
        self.done.clear()
        self.undone.clear()
        self.begins_with_day = True

    def add(self, text, before):
        if len(self.done) == self.done.maxlen:
            self.begins_with_day = False  # because the oldest one is dropped now
        self.done.append((text, before))
        self.undone.clear()

    def undo(self, now):
        """Take back the last command, now being the present state; return its text."""
        if not self.done and self.begins_with_day:
            raise CommandError("the day cannot go back")
        if not self.done:
            raise CommandError("nothing to undo")
        text, before = self.done.pop()
        self.undone.append((text, now))
        before.restore()
        return text

    def redo(self, now):
        """Do the command again that was taken back last; return its text."""
        if not self.undone:
            raise CommandError("nothing to redo")
        text, after = self.undone.pop()
        self.done.append((text, now))
        after.restore()
        return text

    def texts(self):
        """The commands that can be taken back, the last one first."""
        return [text for text, _ in reversed(self.done)]


class Library:
    def __init__(self):
        self.journal = Journal()
        self.prefix = ""
        self.today = 1
        self.shows_weeks = False  # whether days are printed as wWEEK.WEEKDAY
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.events = []  # all Events, in the order in which they happened

    def snapshot(self):
        """The present state of everything that the commands can change."""
        things = [self, *self.kinds.values(), *self.groups.values()]
        for book in self.books.values():
            things.append(book)
            things.extend(book.copies.values())
        for member in self.members.values():
            things.append(member)
            things.extend(member.loans.values())
            things.extend(member.items)
        return Snapshot(things)

    def say(self, text):
        print(self.prefix + text)

    # ------------------------------------------------------------ days

    def day_text(self, day):
        """A day as it is printed now."""
        if self.shows_weeks:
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
        fee = days * daily_fee(self.kinds[loan.book.kind], self.groups[member.group])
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
                 % (copy.number, book.name, copy.holder.name, self.day_text(day)))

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

    def add_book(self, fields):
        name, kind, authors, price, count = fields[:5]
        book = Book(name, kind, authors.split("+"), cents_of(price), " ".join(fields[5:]))
        self.books[name] = book
        self.add_copies(book, int(count))

    def check_new_book(self, name, authors):
        if name in self.books:
            raise CommandError("book %s is there already" % name)
        for position, author in enumerate(authors):
            if author in authors[:position]:
                raise CommandError("author %s is there twice" % author)

    def credit(self, book, author):
        if author in book.authors:
            raise CommandError("%s is an author of %s already" % (author, book.name))
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError("%s has %d authors" % (book.name, len(book.authors)))
        book.authors.append(author)
        self.say("%s is by %s" % (book.name, name_list(book.authors)))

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
            raise CommandError("day %s is over" % self.day_text(day))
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
        texts = [self.day_text(first) if first == last
                 else "%s-%s" % (self.day_text(first), self.day_text(last))
                 for first, last in ranges]
        self.say("open: " + ", ".join(texts))

    def go_to_day(self, target):
        if target <= self.today:
            raise CommandError("day %s is over" % self.day_text(target))
        for day in range(self.today + 1, target + 1):
            self.today = day
            self.prefix = "day %s: " % self.day_text(day)
            self.drop_holds()
            self.report_late()
            self.report_unblocked()
        self.prefix = ""
        self.journal.start_day()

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
            for kind, last_day in sorted(self.members[name].blocks.items()):
                if last_day == self.today - 1:
                    self.say("%s is not %s any more" % (name, blocked_words(kind)))

    # ------------------------------------------------------------ blocks

    def block_text(self, kind, last_day):
        return "%s until day %s" % (blocked_words(kind), self.day_text(last_day))

    def present_blocks(self, member):
        """The (kind, last day) of his blocks, the one for all kinds first."""
        return [(kind, last_day) for kind, last_day in sorted(member.blocks.items())
                if last_day >= self.today]

    def check_not_blocked(self, member, book):
        for kind, last_day in self.present_blocks(member):
            if kind in (ALL_KINDS, book.kind):
                raise CommandError("%s is %s" % (member.name, self.block_text(kind, last_day)))

    def record(self, what, member, book=None, amount=1):
        """Keep for the reports what has happened today."""
        self.events.append(Event(self.today, what, member.name, book, amount))

    def block(self, member, days, kind):
        last_day = max(member.blocks.get(kind, 0), self.today + days)
        member.blocks[kind] = last_day
        self.note(member, blocked_words(kind), last_day)
        self.record("blocks", member)
        self.say(self.block_text(kind, last_day))

    def unblock(self, member):
        """End all blocks of the member."""
        if not self.present_blocks(member):
            raise CommandError("%s is not blocked" % member.name)
        member.blocks.clear()
        self.note(member, "unblocked")

    def unblock_kind(self, member, kind):
        """End only the block for just this kind."""
        if kind not in dict(self.present_blocks(member)):
            raise CommandError("%s is not %s" % (member.name, blocked_words(kind)))
        del member.blocks[kind]
        self.note(member, "un" + blocked_words(kind))

    # ------------------------------------------------------------ loans

    def note(self, member, text, until=None):
        """Write into the history of the member what he did today."""
        member.history.append(Note(self.today, text, until))

    def loan_of(self, member, book):
        loan = member.loans.get(book.name)
        if loan is None:
            raise CommandError("%s does not have %s" % (member.name, book.name))
        return loan

    def lend(self, member, book):
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if member.debt > group.limit:
            raise CommandError("%s owes %s" % (member.name, money(member.debt)))
        self.check_old_items(member)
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
        self.record("lent", member, book)
        self.note(member, "lent " + book.name, due)
        self.say("copy %d until day %s" % (copy.number, self.day_text(due)))

    def check_old_items(self, member):
        """Complain if the oldest open item began more than 30 days ago."""
        if member.items and member.items[0].day + MOST_ITEM_AGE < self.today:
            oldest = member.items[0]
            raise CommandError("%s owes %s since day %s"
                               % (member.name, money(oldest.left), self.day_text(oldest.day)))

    def end_loan(self, member, loan):
        del member.loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.today - loan.start

    def charge(self, member, book, fee):
        if fee:
            member.items.append(Item(self.today, book, fee))
            member.fees += fee
            self.record("fees", member, book, fee)
            self.note(member, "fee %s for %s" % (money(fee), book.name))

    def take_back(self, member, book):
        loan = self.loan_of(member, book)
        days, fee = self.late_fee(member, loan)
        self.end_loan(member, loan)
        self.note(member, "returned " + book.name)
        self.record("returned", member, book)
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
            raise CommandError("day %s is not later" % self.day_text(due))
        loan.due = due
        loan.extensions += 1
        self.note(member, "extended " + book.name, due)
        self.say("until day " + self.day_text(due))

    def lose(self, member, book):
        loan = self.loan_of(member, book)
        self.end_loan(member, loan)
        del book.copies[loan.copy.number]
        self.note(member, "lost " + book.name)
        self.record("lost", member, book)
        self.charge(member, book, book.price)
        self.say("fee " + money(book.price))
        self.block(member, PENALTY_DAYS, book.kind)

    def reserve(self, member, book):
        if book.name in member.loans:
            raise CommandError("%s has %s already" % (member.name, book.name))
        if self.has_reserved(member, book):
            raise CommandError("%s has reserved %s already" % (member.name, book.name))
        if book.shelf_copies():
            raise CommandError("a copy of %s is free" % book.name)
        book.waiting.append(member)
        self.say("place %d" % len(book.waiting))

    def has_reserved(self, member, book):
        """Whether the member waits in the line or a copy is held for him."""
        return member in book.waiting or book.held_copy(member) is not None

    def withdraw(self, member, book):
        """Give up what the member has reserved."""
        if member in book.waiting:
            book.waiting.remove(member)
        else:
            self.free_copy(book, book.held_copy(member))

    def cancel(self, member, book):
        if not self.has_reserved(member, book):
            raise CommandError("%s has not reserved %s" % (member.name, book.name))
        self.withdraw(member, book)

    # ------------------------------------------------------------ money

    def pay(self, member, amount, book=None):
        """Pay the open items, only those for this book if there is one."""
        items = member.items if book is None else member.items_for(book)
        purpose = "" if book is None else " for " + book.name
        owed = left_of(items)
        if amount > owed:
            raise CommandError("%s owes only %s%s" % (member.name, money(owed), purpose))
        member.settle(items, amount)
        member.paid += amount
        self.record("paid", member, book, amount)
        self.note(member, "paid " + money(amount) + purpose)
        self.forgive_rest(member)
        self.say("%s owes %s" % (member.name, money(member.debt)))

    def forgive_rest(self, member):
        """Waive all that the member owes if it is less than one hundredth."""
        rest = member.debt
        if rest < 1:
            member.settle(member.items, rest)
            member.waived += rest
            if rest:
                self.record("waived", member, amount=rest)

    def waive(self, member, book):
        items = member.items_for(book)
        if not items:
            raise CommandError("%s owes nothing for %s" % (member.name, book.name))
        amount = left_of(items)
        member.settle(items, amount)
        member.waived += amount
        self.record("waived", member, book, amount)
        self.note(member, "waived %s for %s" % (money(amount), book.name))
        self.say(money(amount) + " waived")

    def bill(self, member):
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            text = "day %s: %s for %s" % (self.day_text(item.day), exact_money(item.amount),
                                            item.book.name)
            if item.left < item.amount:
                text += ", %s left" % exact_money(item.left)
            self.say(text)
        self.say("owes " + exact_money(member.debt))

    # ------------------------------------------------------------ questions

    def look(self, book):
        self.say("%s: %s, by %s, %s, %s"
                 % (book.name, book.title, name_list(book.authors), book.kind, money(book.price)))
        holders = {}
        for member in self.members.values():
            for loan in member.loans.values():
                if loan.book is book:
                    holders[loan.copy.number] = member.name
        for number in sorted(book.copies):
            copy = book.copies[number]
            if copy.loan is not None:
                state = "lent to %s until day %s" % (holders[number],
                                                    self.day_text(copy.loan.due))
                if copy.loan.due < self.today:
                    state += ", late"
            elif copy.holder is not None:
                state = "held for %s until day %s" % (copy.holder.name,
                                                     self.day_text(copy.held_until))
            else:
                state = "on the shelf"
            self.say("copy %d: %s" % (number, state))
        if book.waiting:
            self.say("waiting: " + ", ".join(member.name for member in book.waiting))
        self.say("lent %d times" % book.lent)

    def account(self, member):
        first = "%s, %s, owes %s" % (member.name, member.group, money(member.debt))
        for kind, last_day in self.present_blocks(member):
            first += ", " + self.block_text(kind, last_day)
        self.say(first)
        loans = sorted(member.loans.values(), key=lambda loan: (loan.due, loan.book.name))
        for loan in loans:
            text = "%s copy %d until day %s" % (loan.book.name, loan.copy.number,
                                                self.day_text(loan.due))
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
                self.say("%s is held until day %s" % (name, self.day_text(copy.held_until)))
            elif member in book.waiting:
                self.say("%s is reserved, place %d" % (name, book.waiting.index(member) + 1))

    def history(self, member):
        if not member.history:
            self.say("no history")
        for note in member.history:
            line = "day %s: %s" % (self.day_text(note.day), note.text)
            if note.until is not None:
                line += " until day " + self.day_text(note.until)
            self.say(line)

    def find(self, words):
        found = False
        for name in sorted(self.books):
            book = self.books[name]
            targets = [word.lower() for word in book.title.split(" ")]
            targets.extend(book.authors)
            if all(fits(word.lower(), targets) for word in words):
                found = True
                self.say("%s: %s, by %s, %d of %d on the shelf"
                         % (name, book.title, name_list(book.authors),
                            len(book.shelf_copies()), len(book.copies)))
        if not found:
            self.say("nothing found")

    def author(self, author):
        books = [book for _, book in sorted(self.books.items()) if author in book.authors]
        if not books:
            raise CommandError("no author " + author)
        for book in books:
            text = "%s: %s" % (book.name, book.title)
            others = [name for name in book.authors if name != author]
            if others:
                text += ", with " + name_list(others)
            self.say(text)
        self.say("%d books, lent %d times" % (len(books), sum(book.lent for book in books)))

    def advise(self, member):
        points = self.points_for_authors(member)
        for other in self.members.values():
            if other is member:
                continue
            common = len(member.borrowed & other.borrowed)
            if not common:
                continue
            for name in other.borrowed - member.borrowed:
                points[name] = points.get(name, 0) + common
        best = sorted(points.items(), key=lambda entry: (-entry[1], entry[0]))
        for name, score in best[:3]:
            self.say("%s: %d" % (name, score))
        if not best:
            self.say("no advice")

    def points_for_authors(self, member):
        """For books new to the member, the number of authors he has borrowed before."""
        known = {author for name in member.borrowed for author in self.books[name].authors}
        points = {}
        for name, book in self.books.items():
            common = len(known.intersection(book.authors))
            if common and name not in member.borrowed:
                points[name] = common
        return points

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
        total_fee = 0
        for due, member_name, book_name in sorted(entries):
            member = self.members[member_name]
            days, fee = self.late_fee(member, member.loans[book_name])
            total_days += days
            total_fee += fee
            rows.append([member_name, book_name, self.day_text(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        self.table(["member", "book", "due", "days", "fee"], rows, 2)

    def blocked(self):
        rows = [[name, "-" if kind == ALL_KINDS else kind, self.day_text(last_day),
                 money(member.debt)]
                for name, member in sorted(self.members.items())
                for kind, last_day in self.present_blocks(member)]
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
        # The column "waived" is only there if something was waived.
        show_waived = any(member.waived for member in self.members.values())
        rows = []
        totals = [0, 0, 0, 0, 0]
        for name in sorted(self.groups):
            members = [member for member in self.members.values() if member.group == name]
            numbers = [
                len(members),
                sum(member.fees for member in members),
                sum(member.paid for member in members),
                sum(member.debt for member in members),
                sum(member.waived for member in members),
            ]
            totals = [total + number for total, number in zip(totals, numbers)]
            rows.append(money_row(name, numbers))
        rows.append(money_row("total", totals))
        titles = ["group", "members", "fees", "paid", "owed", "waived"]
        if not show_waived:
            titles = titles[:-1]
            rows = [row[:-1] for row in rows]
        self.table(titles, rows, 1)

    def rates(self):
        """The table of the fees for one open day."""
        if not self.kinds:
            self.say("no kinds")
            return
        groups = [group for _, group in sorted(self.groups.items())]
        rows = []
        for name, kind in sorted(self.kinds.items()):
            fees = [kind.fee] + [daily_fee(kind, group) for group in groups]
            rows.append([name, str(kind.days), str(kind.times)]
                        + [exact_money(fee) for fee in fees])
        titles = ["kind", "days", "times", "fee"] + [group.name for group in groups]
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

    def report(self, subject, first, last):
        """The table of what happened from the first day to the last one."""
        if last < first:
            raise CommandError("day %s is before day %s"
                               % (self.day_text(last), self.day_text(first)))
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events):
        columns = ("lent", "returned", "lost", "fees", "paid", "waived", "blocks")
        amounts = ("fees", "paid", "waived")
        found = {}
        totals = dict.fromkeys(columns, 0)
        for event in events:
            sums = found.setdefault(event.member, dict.fromkeys(columns, 0))
            sums[event.what] += event.amount
            totals[event.what] += event.amount
        if not found:
            self.say("nothing happened")
            return
        rows = [[name] + [money(sums[column]) if column in amounts else str(sums[column])
                          for column in columns]
                for name, sums in sorted(found.items()) + [("total", totals)]]
        self.table(["member", *columns], rows, 1)

    def report_authors(self, events):
        """Loans that began and fees that were got, by the present authors."""
        found = {}  # for each author the number of loans and his part of the fees
        loans = 0
        fees = 0
        for event in events:
            if event.what not in ("lent", "fees"):
                continue
            for author in event.book.authors:
                sums = found.setdefault(author, [0, 0])
                if event.what == "lent":
                    sums[0] += 1
                else:
                    sums[1] += Fraction(event.amount, len(event.book.authors))
            if event.what == "lent":
                loans += 1
            else:
                fees += event.amount
        if not found:
            self.say("nothing happened")
            return
        rows = [[name, str(count), money(part)]
                for name, (count, part) in sorted(found.items()) + [("total", (loans, fees))]]
        self.table(["author", "loans", "fees"], rows, 1)

    # ------------------------------------------------------------ taking back

    def undo(self):
        self.say("undone: " + self.journal.undo(self.snapshot()))

    def redo(self):
        self.say("done again: " + self.journal.redo(self.snapshot()))

    def log(self):
        texts = self.journal.texts()
        if not texts:
            self.say("nothing to undo")
        for number, text in enumerate(texts, 1):
            self.say("%d. %s" % (number, text))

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
        """Do a command, and write it into the journal if it can be taken back."""
        if command not in CHANGING:
            self.perform(command, fields)
            return
        before = self.snapshot()
        self.perform(command, fields)
        self.journal.add(" ".join([command] + fields), before)

    def perform(self, command, fields):
        if command not in FORMS:
            raise CommandError("unknown command " + command)
        forms = FORMS[command]
        check_fields(forms, fields)
        if command in ONLY_WHEN_OPEN and not self.is_open(self.today):
            raise CommandError("closed on day " + self.day_text(self.today))
        if command == "book":
            self.check_new_book(fields[0], fields[2].split("+"))
        self.find_named(forms, fields)
        if command in NOT_WHEN_BLOCKED:
            self.check_not_blocked(self.members[fields[0]], self.books[fields[1]])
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
            self.shows_weeks = fields[0] == "weeks"
        elif command == "pay":
            book = self.books[fields[2]] if len(fields) > 2 else None
            self.pay(self.members[fields[0]], cents_of(fields[1]), book)
        elif command == "block":
            kind = fields[2] if len(fields) > 2 else ALL_KINDS
            self.block(self.members[fields[0]], int(fields[1]), kind)
        elif command == "unblock" and len(fields) > 1:
            self.unblock_kind(self.members[fields[0]], fields[1])
        elif command == "unblock":
            self.unblock(self.members[fields[0]])
        elif command == "blocked":
            self.blocked()
        elif command == "report":
            self.report(fields[0], day_of(fields[1]), day_of(fields[2]))
        elif command in ONLY_WHEN_OPEN:
            self.loan_command(command, self.members[fields[0]], self.books[fields[1]])
        elif command == "bill":
            self.bill(self.members[fields[0]])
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
        elif command == "author":
            self.author(fields[0])
        elif command == "authors":
            self.summary("author", True)
        elif command == "kinds":
            self.summary("kind", False)
        elif command == "undo":
            self.undo()
        elif command == "redo":
            self.redo()
        elif command == "log":
            self.log()
        elif command == "rates":
            self.rates()
        else:
            self.money_table()

    def loan_command(self, command, member, book):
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


def fits(word, targets):
    if word.endswith("*"):
        return any(target.startswith(word[:-1]) for target in targets)
    return word in targets


def name_list(names):
    """The names as in "adams, bryce and carr"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def money_row(name, numbers):
    members, *amounts = numbers
    return [name, str(members)] + [money(amount) for amount in amounts]


def main():
    library = Library()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            library.execute(words[0], words[1:])
        except CommandError as error:
            library.say("line %d: %s" % (number, error.message))


if __name__ == "__main__":
    main()
