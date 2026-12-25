"""Keep the books, members and loans of a library that lends books."""
import sys
from fractions import Fraction

SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_CHARS = SMALL + DIGITS + "-"
# The commands with MEMBER BOOK that are only possible on open days.
LOAN_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "waive"]
FIELD_COUNTS = {
    "kind": 4, "group": 4, "copies": 2, "remove": 2, "member": 2, "weekday": 2,
    "holiday": 1, "calendar": 1, "day": 1, "lend": 2, "return": 2, "extend": 2,
    "lost": 2, "reserve": 2, "cancel": 2, "pay": 2, "look": 1, "account": 1,
    "history": 1, "advise": 1, "trail": 2, "late": 0, "shelf": 0, "popular": 1,
    "authors": 0, "kinds": 0, "money": 0, "block": 2, "unblock": 1, "blocked": 0,
    "credit": 2, "author": 1, "waive": 2, "bill": 1,
    "rates": 0, "report": 3, "dates": 1,
}
# How many more fields a command can have.
OPTIONAL_FIELDS = {"pay": 1, "block": 1, "unblock": 1}
# The commands that can be taken back, and how many of them.
CHANGING_COMMANDS = [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday", "day",
    "lend", "return", "extend", "lost", "reserve", "cancel", "pay", "block", "unblock",
    "credit", "waive", "dates",
]
DESK_COMMANDS = ["undo", "redo", "log"]
MOST_UNDO = 20
LAST_DAY = 9999
MOST_AUTHORS = 5
MOST_DAYS_OPEN = 30
MOST_DAYS_LATE = 10  # a loan that is later leads to a block
BLOCK_DAYS = 14
ALL_KINDS = ""  # stands for the kind in a block for all kinds
NOTHING = Fraction(0)  # an amount of money


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields

def is_name(field):
    if field == "" or len(field) > 12 or field[0] not in SMALL:
        return False
    for ch in field:
        if ch not in NAME_CHARS:
            return False
    return True


def read_name(field):
    if not is_name(field):
        raise Failure(f"bad field {field}")
    return field


def read_authors(field):
    names = field.split("+")
    if len(names) > MOST_AUTHORS or not all([is_name(name) for name in names]):
        raise Failure(f"bad field {field}")
    return names


def is_digits(field):
    if field == "":
        return False
    for ch in field:
        if ch not in DIGITS:
            return False
    return True


def read_number(field, low, high):
    if not is_digits(field):
        raise Failure(f"bad field {field}")
    value = int(field)
    if value < low or value > high:
        raise Failure(f"bad field {field}")
    return value


def read_day(field):
    """A DAY as a number or as wWEEK.WEEKDAY."""
    if not field.startswith("w"):
        return read_number(field, 1, LAST_DAY)
    point = field.find(".")
    if point < 0 or not is_digits(field[1:point]) or not is_digits(field[point + 1:]):
        raise Failure(f"bad field {field}")
    week = int(field[1:point])
    weekday = int(field[point + 1:])
    day = (week - 1) * 7 + weekday
    if week < 1 or weekday < 1 or weekday > 7 or day > LAST_DAY:
        raise Failure(f"bad field {field}")
    return day


def weekday_of(day):
    return (day - 1) % 7 + 1


def amount_value(field):
    """The hundredths of an AMOUNT, or -1 if the field is none."""
    whole = field
    part = "00"
    point = field.find(".")
    if point >= 0:
        whole = field[:point]
        part = field[point + 1:]
    if not is_digits(whole) or not is_digits(part) or len(part) != 2:
        return -1
    value = int(whole) * 100 + int(part)
    if value > 999999:
        return -1
    return value


def read_amount(field, low):
    """An AMOUNT of money, in hundredths. All money is kept as a Fraction."""
    value = amount_value(field)
    if value < low:
        raise Failure(f"bad field {field}")
    return Fraction(value)


def read_day_fee(field):
    """AMOUNT or AMOUNT/N, as the fee for one day."""
    amount = field
    days = "1"
    slash = field.find("/")
    if slash >= 0:
        amount = field[:slash]
        days = field[slash + 1:]
    value = amount_value(amount)
    if value < 0 or not is_digits(days) or int(days) < 1 or int(days) > 99:
        raise Failure(f"bad field {field}")
    return Fraction(value, int(days))


def names_text(names):
    """The names as "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def money(cents):
    """The amount, rounded down to whole hundredths."""
    whole = int(cents // 1)
    return f"{whole // 100}.{whole % 100:02d}"


def exact_money(cents):
    """The amount, with the part of a hundredth that is left over: 0.01+1/3."""
    text = money(cents)
    rest = cents - int(cents // 1)
    if rest > 0:
        text += f"+{rest.numerator}/{rest.denominator}"
    return text


def block_scope(kind_name):
    if kind_name == ALL_KINDS:
        return ""
    return f" for {kind_name}"


def total_left(items):
    """What is left of all these items."""
    return sum([item.left for item in items], NOTHING)


def table_lines(rows, names):
    """The rows as lines; the first `names` columns are aligned to the left."""
    widths = [0] * len(rows[0])
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = []
    for row in rows:
        cells = []
        for i, cell in enumerate(row):
            spaces = " " * (widths[i] - len(cell))
            if i < names:
                cells.append(cell + spaces)
            else:
                cells.append(spaces + cell)
        lines.append(" ".join(cells).rstrip(" "))
    return lines


def mean_text(days, loans):
    if loans == 0:
        return "-"
    tenths = days * 10 // loans
    return f"{tenths // 10}.{tenths % 10}"


# ---------------------------------------------------------------- things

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

    def day_fee(self, kind):
        """What a member of the group pays for one late day."""
        return kind.fee * self.percent / 100


class Item:
    """A fee that is not paid yet, or not completely."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Event:
    """Something that the reports count."""

    def __init__(self, day, what, member, book, amount):
        self.day = day
        self.what = what  # "lent", "returned", "lost", "fee", "paid", "waived" or "blocked"
        self.member = member
        self.book = book  # None if it is not about one book
        self.amount = amount


def count_events(events, what):
    return len([event for event in events if event.what == what])


def sum_events(events, what):
    return sum([event.amount for event in events if event.what == what], NOTHING)


class Entry:
    """A line of a history."""

    def __init__(self, day, text, until):
        self.day = day
        self.text = text
        self.until = until  # the day that is printed at the end, or 0


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        self.items = []
        self.fees = NOTHING
        self.paid = NOTHING
        self.waived = NOTHING
        self.history = []
        # The last day of each block, also of those that are over, by the name
        # of the kind or ALL_KINDS.
        self.blocks = {}
        self.borrowed = set()
        # The copy that the member has of each book.
        self.loans = {}

    def debt(self):
        return total_left(self.items)

    def items_for(self, book):
        return [item for item in self.items if item.book == book]

    def settle(self, items, amount):
        """Take the amount off these items, the oldest first."""
        for item in items:
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]


class Copy:
    def __init__(self, book, number):
        self.book = book
        self.number = number
        self.state = "shelf"
        self.member = None
        self.until = 0
        self.began = 0
        self.extended = 0


class Book:
    def __init__(self, name, kind, authors, price, words):
        self.name = name
        self.kind = kind
        self.authors = authors
        self.price = price
        self.words = words
        self.copies = {}
        self.next_number = 1
        self.queue = []
        self.loans = 0
        self.ended = 0
        self.ended_days = 0

    def title(self):
        return " ".join(self.words)

    def count(self, state):
        total = 0
        for copy in self.copies.values():
            if copy.state == state:
                total += 1
        return total

    def shelf_copy(self):
        """The copy on the shelf with the lowest number."""
        for copy in self.copies.values():
            if copy.state == "shelf":
                return copy
        return None

    def held_for(self, member):
        for copy in self.copies.values():
            if copy.state == "held" and copy.member == member:
                return copy
        return None

    def is_reserved_by(self, member):
        return member in self.queue or self.held_for(member) is not None


class Library:
    def __init__(self):
        self.today = 1
        self.weeks = False  # whether days are printed as weeks
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.events = []
        self.lines = []  # what was printed and not taken by take_lines

    # ------------------------------------------------------------ output

    def say(self, line):
        self.lines.append(line)

    def say_table(self, rows, names):
        for line in table_lines(rows, names):
            self.say(line)

    def take_lines(self):
        lines = self.lines
        self.lines = []
        return lines

    # ------------------------------------------------------------ days

    def is_open(self, day):
        return weekday_of(day) not in self.closed_weekdays and day not in self.holidays

    def day_text(self, day):
        """How the day is printed."""
        if self.weeks:
            return f"w{(day - 1) // 7 + 1}.{weekday_of(day)}"
        return str(day)

    def next_open(self, day):
        while not self.is_open(day):
            day += 1
        return day

    def open_days_after(self, day):
        total = 0
        for other in range(day + 1, self.today + 1):
            if self.is_open(other):
                total += 1
        return total

    def check_open(self):
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.day_text(self.today)}")

    def is_late(self, copy):
        return copy.state == "lent" and copy.until < self.today

    def late_fee(self, copy):
        """The open days and the fee if the loan were ended today."""
        days = self.open_days_after(copy.until)
        fee = copy.member.group.day_fee(copy.book.kind) * days
        return days, min(fee, copy.book.price)

    def is_blocked(self, member, kind_name):
        """Whether the member has a block for just this kind, or for ALL_KINDS."""
        return member.blocks.get(kind_name, 0) >= self.today

    def active_blocks(self, member):
        """The names of the kinds that the member is blocked for, ALL_KINDS first."""
        return [name for name in sorted(member.blocks) if self.is_blocked(member, name)]

    def check_not_blocked(self, member, kind):
        for name in (ALL_KINDS, kind.name):
            if self.is_blocked(member, name):
                raise Failure(f"{member.name} is {self.block_text(member, name)}")

    def block_text(self, member, kind_name):
        return f"blocked{block_scope(kind_name)} until day {self.day_text(member.blocks[kind_name])}"

    # ------------------------------------------------------------ helpers

    def find_kind(self, name):
        if name not in self.kinds:
            raise Failure(f"no kind {name}")
        return self.kinds[name]

    def find_group(self, name):
        if name not in self.groups:
            raise Failure(f"no group {name}")
        return self.groups[name]

    def find_member(self, name):
        if name not in self.members:
            raise Failure(f"no member {name}")
        return self.members[name]

    def find_book(self, name):
        if name not in self.books:
            raise Failure(f"no book {name}")
        return self.books[name]

    def record(self, member, text, until=0):
        member.history.append(Entry(self.today, text, until))

    def add_event(self, what, member, book, amount):
        self.events.append(Event(self.today, what, member, book, amount))

    def free(self, copy, prefix):
        """Hold a free copy for the next one who waits, or put it on the shelf."""
        book = copy.book
        if len(book.queue) == 0:
            copy.state = "shelf"
            copy.member = None
            return
        member = book.queue.pop(0)
        until = self.today
        for _ in range(3):
            until = self.next_open(until + 1)
        copy.state = "held"
        copy.member = member
        copy.until = until
        self.say(
            f"{prefix}copy {copy.number} of {book.name} "
            f"held for {member.name} until day {self.day_text(until)}"
        )

    def add_copies(self, book, count):
        for _ in range(count):
            copy = Copy(book, book.next_number)
            book.copies[copy.number] = copy
            book.next_number += 1
            self.free(copy, "")

    # ------------------------------------------------------------ settings

    def set_kind(self, args):
        name = read_name(args[0])
        days = read_number(args[1], 1, 365)
        times = read_number(args[2], 0, 9)
        fee = read_day_fee(args[3])
        if name in self.kinds:
            kind = self.kinds[name]
            kind.days = days
            kind.times = times
            kind.fee = fee
        else:
            self.kinds[name] = Kind(name, days, times, fee)

    def set_group(self, args):
        name = read_name(args[0])
        most = read_number(args[1], 1, 99)
        percent = read_number(args[2], 0, 100)
        limit = read_amount(args[3], 0)
        if name in self.groups:
            group = self.groups[name]
            group.most = most
            group.percent = percent
            group.limit = limit
        else:
            self.groups[name] = Group(name, most, percent, limit)

    def add_book(self, args):
        name = read_name(args[0])
        kind_name = read_name(args[1])
        authors = read_authors(args[2])
        price = read_amount(args[3], 1)
        count = read_number(args[4], 1, 99)
        if name in self.books:
            raise Failure(f"book {name} is there already")
        for i, author in enumerate(authors):
            if author in authors[:i]:
                raise Failure(f"author {author} is there twice")
        kind = self.find_kind(kind_name)
        book = Book(name, kind, authors, price, args[5:])
        self.books[name] = book
        self.add_copies(book, count)

    def credit(self, args):
        name = read_name(args[0])
        author = read_name(args[1])
        book = self.find_book(name)
        if author in book.authors:
            raise Failure(f"{author} is an author of {name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise Failure(f"{name} has {len(book.authors)} authors")
        book.authors.append(author)
        self.say(f"{name} is by {names_text(book.authors)}")

    def more_copies(self, args):
        name = read_name(args[0])
        count = read_number(args[1], 1, 99)
        self.add_copies(self.find_book(name), count)

    def remove_copy(self, args):
        name = read_name(args[0])
        number = read_number(args[1], 1, 9999)
        book = self.find_book(name)
        if number not in book.copies:
            raise Failure(f"no copy {number} of {name}")
        if book.copies[number].state != "shelf":
            raise Failure(f"copy {number} is not on the shelf")
        del book.copies[number]

    def set_member(self, args):
        name = read_name(args[0])
        group_name = read_name(args[1])
        group = self.find_group(group_name)
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def block(self, args):
        name = read_name(args[0])
        days = read_number(args[1], 1, 365)
        kind_name = self.read_block_kind(args, 2)
        member = self.find_member(name)
        self.check_block_kind(kind_name)
        self.add_block(member, days, kind_name)

    def read_block_kind(self, args, place):
        """The name of the kind in this field, ALL_KINDS if it is left out."""
        if len(args) > place:
            return read_name(args[place])
        return ALL_KINDS

    def check_block_kind(self, kind_name):
        if kind_name != ALL_KINDS:
            self.find_kind(kind_name)

    def add_block(self, member, days, kind_name):
        member.blocks[kind_name] = max(member.blocks.get(kind_name, 0), self.today + days)
        self.add_event("blocked", member, None, NOTHING)
        self.record(member, f"blocked{block_scope(kind_name)}", member.blocks[kind_name])
        self.say(self.block_text(member, kind_name))

    def unblock(self, args):
        name = read_name(args[0])
        kind_name = self.read_block_kind(args, 1)
        member = self.find_member(name)
        self.check_block_kind(kind_name)
        if kind_name == ALL_KINDS:
            ending = self.active_blocks(member)
        else:
            ending = [n for n in self.active_blocks(member) if n == kind_name]
        if len(ending) == 0:
            raise Failure(f"{name} is not blocked{block_scope(kind_name)}")
        for ended_name in ending:
            del member.blocks[ended_name]
        self.record(member, f"unblocked{block_scope(kind_name)}")

    def set_weekday(self, args):
        weekday = read_number(args[0], 1, 7)
        word = args[1]
        if word != "open" and word != "closed":
            raise Failure(f"bad field {word}")
        if word == "open":
            self.closed_weekdays.discard(weekday)
            return
        if weekday not in self.closed_weekdays and len(self.closed_weekdays) == 6:
            raise Failure("no weekday would be open")
        self.closed_weekdays.add(weekday)

    def set_holiday(self, args):
        day = read_day(args[0])
        if day < self.today:
            raise Failure(f"day {self.day_text(day)} is over")
        self.holidays.add(day)

    def set_dates(self, args):
        word = args[0]
        if word not in ("weeks", "numbers"):
            raise Failure(f"bad field {word}")
        self.weeks = word == "weeks"

    def calendar(self, args):
        count = read_number(args[0], 1, 99)
        runs = []
        day = self.today
        for _ in range(count):
            day = self.next_open(day)
            if len(runs) > 0 and runs[-1][1] == day - 1:
                runs[-1] = (runs[-1][0], day)
            else:
                runs.append((day, day))
            day += 1
        parts = []
        for first, last in runs:
            if first == last:
                parts.append(self.day_text(first))
            else:
                parts.append(f"{self.day_text(first)}-{self.day_text(last)}")
        self.say("open: " + ", ".join(parts))

    def go_to_day(self, args):
        target = read_day(args[0])
        if target <= self.today:
            raise Failure(f"day {self.day_text(target)} is over")
        names = sorted(self.books)
        while self.today < target:
            self.today += 1
            prefix = f"day {self.day_text(self.today)}: "
            late = []
            for name in names:
                book = self.books[name]
                for copy in book.copies.values():
                    if copy.state == "held" and copy.until < self.today:
                        self.say(f"{prefix}{copy.member.name} did not come for {name}")
                        self.free(copy, prefix)
                    elif copy.state == "lent" and copy.until == self.today - 1:
                        late.append((copy.member.name, name))
            for member_name, book_name in sorted(late):
                self.say(f"{prefix}{book_name} of {member_name} is late")
            for name in sorted(self.members):
                blocks = self.members[name].blocks
                for kind_name in sorted(blocks):
                    if blocks[kind_name] == self.today - 1:
                        self.say(f"{prefix}{name} is not blocked{block_scope(kind_name)} any more")

    # ------------------------------------------------------------ loans

    def loan_command(self, word, args):
        member_name = read_name(args[0])
        book_name = read_name(args[1])
        self.check_open()
        member = self.find_member(member_name)
        book = self.find_book(book_name)
        if word in ("lend", "reserve"):
            self.check_not_blocked(member, book.kind)
        if word == "lend":
            self.lend(member, book)
        elif word == "reserve":
            self.reserve(member, book)
        elif word == "cancel":
            self.cancel(member, book)
        elif word == "waive":
            self.waive(member, book)
        else:
            if book.name not in member.loans:
                raise Failure(f"{member.name} does not have {book.name}")
            copy = member.loans[book.name]
            if word == "return":
                self.give_back(member, copy)
            elif word == "extend":
                self.extend(member, copy)
            else:
                self.lose(member, copy)

    def lend(self, member, book):
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if member.debt() > member.group.limit:
            raise Failure(f"{member.name} owes {money(member.debt())}")
        if len(member.items) > 0:
            oldest = member.items[0]
            if oldest.day + MOST_DAYS_OPEN < self.today:
                raise Failure(
                    f"{member.name} owes {money(oldest.left)} "
                    f"since day {self.day_text(oldest.day)}"
                )
        for other in member.loans.values():
            if self.is_late(other):
                raise Failure(f"{member.name} has late books")
        if len(member.loans) >= member.group.most:
            raise Failure(f"{member.name} has {len(member.loans)} books")
        copy = book.held_for(member)
        if copy is None:
            copy = book.shelf_copy()
        if copy is None:
            raise Failure(f"no copy of {book.name} is free")
        copy.state = "lent"
        copy.member = member
        copy.until = self.next_open(self.today + book.kind.days)
        copy.began = self.today
        copy.extended = 0
        member.loans[book.name] = copy
        member.borrowed.add(book.name)
        book.loans += 1
        self.add_event("lent", member, book, NOTHING)
        self.record(member, f"lent {book.name}", copy.until)
        self.say(f"copy {copy.number} until day {self.day_text(copy.until)}")

    def end_loan(self, member, copy):
        del member.loans[copy.book.name]
        copy.book.ended += 1
        copy.book.ended_days += self.today - copy.began

    def charge(self, member, book, fee):
        member.fees += fee
        if fee > 0:
            member.items.append(Item(self.today, book, fee))
            self.add_event("fee", member, book, fee)
            self.record(member, f"fee {money(fee)} for {book.name}")

    def give_back(self, member, copy):
        days = 0
        fee = NOTHING
        if self.is_late(copy):
            days, fee = self.late_fee(copy)
        self.end_loan(member, copy)
        self.add_event("returned", member, copy.book, NOTHING)
        self.record(member, f"returned {copy.book.name}")
        self.charge(member, copy.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {money(fee)}")
        if days > MOST_DAYS_LATE:
            self.add_block(member, BLOCK_DAYS, copy.book.kind.name)
        self.free(copy, "")

    def extend(self, member, copy):
        book = copy.book
        if self.is_late(copy):
            raise Failure(f"{book.name} is late")
        if len(book.queue) > 0:
            raise Failure(f"{len(book.queue)} members wait for {book.name}")
        if copy.extended >= book.kind.times:
            raise Failure(f"extended {copy.extended} times already")
        until = self.next_open(self.today + book.kind.days)
        if until <= copy.until:
            raise Failure(f"day {self.day_text(until)} is not later")
        copy.until = until
        copy.extended += 1
        self.record(member, f"extended {book.name}", until)
        self.say(f"until day {self.day_text(until)}")

    def lose(self, member, copy):
        book = copy.book
        self.end_loan(member, copy)
        del book.copies[copy.number]
        self.add_event("lost", member, book, NOTHING)
        self.record(member, f"lost {book.name}")
        self.charge(member, book, book.price)
        self.say(f"fee {money(book.price)}")
        self.add_block(member, BLOCK_DAYS, book.kind.name)

    def reserve(self, member, book):
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if book.is_reserved_by(member):
            raise Failure(f"{member.name} has reserved {book.name} already")
        if book.shelf_copy() is not None:
            raise Failure(f"a copy of {book.name} is free")
        book.queue.append(member)
        self.say(f"place {len(book.queue)}")

    def cancel(self, member, book):
        if not book.is_reserved_by(member):
            raise Failure(f"{member.name} has not reserved {book.name}")
        if member in book.queue:
            book.queue.remove(member)
        else:
            self.free(book.held_for(member), "")

    def pay(self, args):
        member_name = read_name(args[0])
        amount = read_amount(args[1], 1)
        book_name = ""
        if len(args) > 2:
            book_name = read_name(args[2])
        self.check_open()
        member = self.find_member(member_name)
        items = member.items
        purpose = ""
        if book_name != "":
            items = member.items_for(self.find_book(book_name))
            purpose = f" for {book_name}"
        owed = total_left(items)
        if amount > owed:
            raise Failure(f"{member.name} owes only {money(owed)}{purpose}")
        member.settle(items, amount)
        member.paid += amount
        self.add_event("paid", member, None, amount)
        if member.debt() < 1:
            self.forgive(member, member.items)
        self.record(member, f"paid {money(amount)}{purpose}")
        self.say(f"{member.name} owes {money(member.debt())}")

    def waive(self, member, book):
        items = member.items_for(book)
        if len(items) == 0:
            raise Failure(f"{member.name} owes nothing for {book.name}")
        amount = self.forgive(member, items)
        self.record(member, f"waived {money(amount)} for {book.name}")
        self.say(f"{money(amount)} waived")

    def forgive(self, member, items):
        """Take the items away; return what was left of them."""
        amount = total_left(items)
        member.settle(items, amount)
        member.waived += amount
        self.add_event("waived", member, None, amount)
        return amount

    def bill(self, member):
        if len(member.items) == 0:
            self.say("nothing to pay")
            return
        for item in member.items:
            left = ""
            if item.left < item.amount:
                left = f", {exact_money(item.left)} left"
            self.say(
                f"day {self.day_text(item.day)}: {exact_money(item.amount)} "
                f"for {item.book.name}{left}"
            )
        self.say(f"owes {exact_money(member.debt())}")

    # ------------------------------------------------------------ questions

    def look(self, book):
        self.say(
            f"{book.name}: {book.title()}, by {names_text(book.authors)}, "
            f"{book.kind.name}, {money(book.price)}"
        )
        for copy in book.copies.values():
            start = f"copy {copy.number}: "
            if copy.state == "shelf":
                self.say(start + "on the shelf")
            elif copy.state == "held":
                self.say(f"{start}held for {copy.member.name} until day {self.day_text(copy.until)}")
            else:
                late = ""
                if self.is_late(copy):
                    late = ", late"
                self.say(f"{start}lent to {copy.member.name} until day {self.day_text(copy.until)}{late}")
        if len(book.queue) > 0:
            self.say("waiting: " + ", ".join([member.name for member in book.queue]))
        self.say(f"lent {book.loans} times")

    def account(self, member):
        blocked = "".join([
            ", " + self.block_text(member, name) for name in self.active_blocks(member)
        ])
        self.say(f"{member.name}, {member.group.name}, owes {money(member.debt())}{blocked}")
        loans = sorted(member.loans.values(), key=lambda c: (c.until, c.book.name))
        for copy in loans:
            text = f"{copy.book.name} copy {copy.number} until day {self.day_text(copy.until)}"
            if copy.extended > 0:
                text += f", extended {copy.extended} times"
            if self.is_late(copy):
                days, fee = self.late_fee(copy)
                text += f", late by {days} days, fee {money(fee)}"
            self.say(text)
        for name in sorted(self.books):
            book = self.books[name]
            held = book.held_for(member)
            if held is not None:
                self.say(f"{name} is held until day {self.day_text(held.until)}")
            elif member in book.queue:
                self.say(f"{name} is reserved, place {book.queue.index(member) + 1}")

    def history(self, member):
        for entry in member.history:
            until = ""
            if entry.until > 0:
                until = f" until day {self.day_text(entry.until)}"
            self.say(f"day {self.day_text(entry.day)}: {entry.text}{until}")
        if len(member.history) == 0:
            self.say("no history")

    def find(self, patterns):
        found = False
        for name in sorted(self.books):
            book = self.books[name]
            words = [word.lower() for word in book.words]
            words.extend(book.authors)
            if all([self.fits(pattern.lower(), words) for pattern in patterns]):
                self.say(
                    f"{name}: {book.title()}, by {names_text(book.authors)}, "
                    f"{book.count('shelf')} of {len(book.copies)} on the shelf"
                )
                found = True
        if not found:
            self.say("nothing found")

    def fits(self, pattern, words):
        if pattern.endswith("*"):
            start = pattern[:-1]
            return any([word.startswith(start) for word in words])
        return pattern in words

    def books_by(self, author):
        count = 0
        loans = 0
        for name in sorted(self.books):
            book = self.books[name]
            if author not in book.authors:
                continue
            others = [other for other in book.authors if other != author]
            text = f"{name}: {book.title()}"
            if len(others) > 0:
                text += f", with {names_text(others)}"
            self.say(text)
            count += 1
            loans += book.loans
        if count == 0:
            raise Failure(f"no author {author}")
        self.say(f"{count} books, lent {loans} times")

    def advise(self, member):
        points = {}
        for other in self.members.values():
            if other == member:
                continue
            common = len(other.borrowed & member.borrowed)
            if common == 0:
                continue
            for name in other.borrowed:
                if name not in member.borrowed:
                    points[name] = points.get(name, 0) + common
        known_authors = set()
        for name in member.borrowed:
            known_authors.update(self.books[name].authors)
        for name, book in self.books.items():
            common = len([author for author in book.authors if author in known_authors])
            if common > 0 and name not in member.borrowed:
                points[name] = points.get(name, 0) + common
        if len(points) == 0:
            self.say("no advice")
            return
        best = sorted(points, key=lambda n: (-points[n], n))
        for name in best[:3]:
            self.say(f"{name}: {points[name]}")

    def trail(self, first, last):
        if first == last:
            self.say(first.name)
            return
        borrowers = {}
        for name in sorted(self.members):
            for book_name in self.members[name].borrowed:
                if book_name not in borrowers:
                    borrowers[book_name] = []
                borrowers[book_name].append(name)
        chains = {first.name: first.name}
        todo = [first.name]
        position = 0
        while position < len(todo):
            current = todo[position]
            position += 1
            for book_name in sorted(self.members[current].borrowed):
                for name in borrowers[book_name]:
                    if name not in chains:
                        chains[name] = f"{chains[current]} > {book_name} > {name}"
                        todo.append(name)
            if last.name in chains:
                self.say(chains[last.name])
                return
        self.say("no trail")

    # ------------------------------------------------------------ tables

    def late_table(self):
        entries = []
        for book in self.books.values():
            for copy in book.copies.values():
                if self.is_late(copy):
                    entries.append((copy.until, copy.member.name, book.name, copy))
        if len(entries) == 0:
            self.say("nothing late")
            return
        entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        rows = [["member", "book", "due", "days", "fee"]]
        total_days = 0
        total_fee = NOTHING
        for due, member_name, book_name, copy in entries:
            days, fee = self.late_fee(copy)
            total_days += days
            total_fee += fee
            rows.append([member_name, book_name, self.day_text(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        self.say_table(rows, 2)

    def shelf_table(self):
        if len(self.books) == 0:
            self.say("no books")
            return
        rows = [["book", "copies", "shelf", "lent", "held", "waiting"]]
        totals = [0, 0, 0, 0, 0]
        for name in sorted(self.books):
            book = self.books[name]
            numbers = [
                len(book.copies), book.count("shelf"), book.count("lent"),
                book.count("held"), len(book.queue),
            ]
            for i in range(5):
                totals[i] += numbers[i]
            rows.append([name] + [str(n) for n in numbers])
        rows.append(["total"] + [str(n) for n in totals])
        self.say_table(rows, 1)

    def summary_table(self, title):
        """The tables of authors and of kinds."""
        if len(self.books) == 0:
            self.say("no books")
            return
        grouped = {}
        for book in self.books.values():
            if title == "author":
                keys = book.authors
            else:
                keys = [book.kind.name]
            for key in keys:
                if key not in grouped:
                    grouped[key] = []
                grouped[key].append(book)
        rows = [[title, "books", "copies", "loans", "mean"]]
        for key in sorted(grouped):
            copies = 0
            loans = 0
            ended = 0
            days = 0
            for book in grouped[key]:
                copies += len(book.copies)
                loans += book.loans
                ended += book.ended
                days += book.ended_days
            rows.append([
                key, str(len(grouped[key])), str(copies), str(loans),
                mean_text(days, ended),
            ])
        self.say_table(rows, 1)

    def money_table(self):
        if len(self.members) == 0:
            self.say("no members")
            return
        rows = [["group", "members", "fees", "paid", "owed"]]
        everybody = list(self.members.values())
        with_waived = any([member.waived > 0 for member in everybody])
        if with_waived:
            rows[0].append("waived")
        for name in sorted(self.groups):
            members = [member for member in everybody if member.group.name == name]
            rows.append(self.money_row(name, members, with_waived))
        rows.append(self.money_row("total", everybody, with_waived))
        self.say_table(rows, 1)

    def money_row(self, title, members, with_waived):
        row = [
            title, str(len(members)),
            money(sum([member.fees for member in members], NOTHING)),
            money(sum([member.paid for member in members], NOTHING)),
            money(sum([member.debt() for member in members], NOTHING)),
        ]
        if with_waived:
            row.append(money(sum([member.waived for member in members], NOTHING)))
        return row

    def rates_table(self):
        if len(self.kinds) == 0:
            self.say("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows = [["kind", "days", "times", "fee"] + [group.name for group in groups]]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            row = [name, str(kind.days), str(kind.times), exact_money(kind.fee)]
            row.extend([exact_money(group.day_fee(kind)) for group in groups])
            rows.append(row)
        self.say_table(rows, 1)

    def blocked_table(self):
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind_name in self.active_blocks(member):
                shown = "-" if kind_name == ALL_KINDS else kind_name
                rows.append([
                    name, shown, self.day_text(member.blocks[kind_name]),
                    money(member.debt()),
                ])
        if len(rows) == 1:
            self.say("nobody is blocked")
            return
        self.say_table(rows, 2)

    def report(self, args):
        title = args[0]
        if title not in ("members", "authors"):
            raise Failure(f"bad field {title}")
        first = read_day(args[1])
        last = read_day(args[2])
        if last < first:
            raise Failure(f"day {self.day_text(last)} is before day {self.day_text(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if title == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events):
        if len(events) == 0:
            self.say("nothing happened")
            return
        grouped = {}
        for event in events:
            grouped.setdefault(event.member.name, []).append(event)
        rows = [["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]]
        for name in sorted(grouped):
            rows.append(self.report_row(name, grouped[name]))
        rows.append(self.report_row("total", events))
        self.say_table(rows, 1)

    def report_row(self, title, events):
        row = [title]
        for what in ("lent", "returned", "lost"):
            row.append(str(count_events(events, what)))
        for what in ("fee", "paid", "waived"):
            row.append(money(sum_events(events, what)))
        row.append(str(count_events(events, "blocked")))
        return row

    def report_authors(self, events):
        loans = {}
        fees = {}
        for event in events:
            if event.what not in ("lent", "fee"):
                continue
            authors = event.book.authors
            for author in authors:
                loan = 1 if event.what == "lent" else 0
                loans[author] = loans.get(author, 0) + loan
                fees[author] = fees.get(author, NOTHING) + event.amount / len(authors)
        if len(loans) == 0:
            self.say("nothing happened")
            return
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans):
            rows.append([author, str(loans[author]), money(fees[author])])
        rows.append([
            "total", str(count_events(events, "lent")), money(sum_events(events, "fee")),
        ])
        self.say_table(rows, 1)

    def popular(self, args):
        last_place = read_number(args[0], 1, 99)
        lent = [book for book in self.books.values() if book.loans > 0]
        if len(lent) == 0:
            self.say("no loans")
            return
        lent.sort(key=lambda book: (-book.loans, book.name))
        place = 1
        for i, book in enumerate(lent):
            if book.loans < lent[place - 1].loans:
                place = i + 1
            if place > last_place:
                break
            self.say(f"{place}. {book.name}, {book.loans} loans")

    # ------------------------------------------------------------ commands

    def command(self, word, args):
        if word == "book":
            if len(args) < 6:
                raise Failure("wrong number of fields")
            self.add_book(args)
            return
        if word == "find":
            if len(args) == 0:
                raise Failure("wrong number of fields")
            self.find(args)
            return
        if word not in FIELD_COUNTS:
            raise Failure(f"unknown command {word}")
        most = FIELD_COUNTS[word] + OPTIONAL_FIELDS.get(word, 0)
        if len(args) < FIELD_COUNTS[word] or len(args) > most:
            raise Failure("wrong number of fields")
        if word in LOAN_COMMANDS:
            self.loan_command(word, args)
        elif word == "kind":
            self.set_kind(args)
        elif word == "group":
            self.set_group(args)
        elif word == "copies":
            self.more_copies(args)
        elif word == "credit":
            self.credit(args)
        elif word == "remove":
            self.remove_copy(args)
        elif word == "member":
            self.set_member(args)
        elif word == "block":
            self.block(args)
        elif word == "unblock":
            self.unblock(args)
        elif word == "weekday":
            self.set_weekday(args)
        elif word == "holiday":
            self.set_holiday(args)
        elif word == "dates":
            self.set_dates(args)
        elif word == "calendar":
            self.calendar(args)
        elif word == "day":
            self.go_to_day(args)
        elif word == "pay":
            self.pay(args)
        elif word == "look":
            self.look(self.find_book(read_name(args[0])))
        elif word == "bill":
            self.bill(self.find_member(read_name(args[0])))
        elif word == "account":
            self.account(self.find_member(read_name(args[0])))
        elif word == "history":
            self.history(self.find_member(read_name(args[0])))
        elif word == "advise":
            self.advise(self.find_member(read_name(args[0])))
        elif word == "trail":
            first_name = read_name(args[0])
            last_name = read_name(args[1])
            first = self.find_member(first_name)
            last = self.find_member(last_name)
            self.trail(first, last)
        elif word == "late":
            self.late_table()
        elif word == "shelf":
            self.shelf_table()
        elif word == "blocked":
            self.blocked_table()
        elif word == "rates":
            self.rates_table()
        elif word == "report":
            self.report(args)
        elif word == "popular":
            self.popular(args)
        elif word == "author":
            self.books_by(read_name(args[0]))
        elif word == "authors":
            self.summary_table("author")
        elif word == "kinds":
            self.summary_table("kind")
        else:
            self.money_table()


class Desk:
    """Runs the commands on a library, and takes them back."""

    def __init__(self):
        self.library = Library()
        self.done = []  # all changing commands, each one as its words
        self.undone = []  # those taken back, the last one at the end
        self.undo_count = 0  # how many can be taken back now

    def command(self, words):
        """Run a command and return the lines that it prints."""
        if words[0] in DESK_COMMANDS:
            if len(words) != 1:
                raise Failure("wrong number of fields")
            if words[0] == "undo":
                return [self.undo()]
            if words[0] == "redo":
                return [self.redo()]
            return self.log()
        self.library.command(words[0], words[1:])
        if words[0] in CHANGING_COMMANDS:
            self.add_done(words)
            self.undone = []
        return self.library.take_lines()

    def add_done(self, words):
        self.done.append(words)
        if words[0] == "day":
            self.undo_count = 0
        else:
            self.undo_count = min(self.undo_count + 1, MOST_UNDO)

    def undo(self):
        """Do all commands but the last one again on a new library."""
        if len(self.done) > 0 and self.done[-1][0] == "day":
            raise Failure("the day cannot go back")
        if self.undo_count == 0:
            raise Failure("nothing to undo")
        words = self.done.pop()
        self.undone.append(words)
        self.undo_count -= 1
        self.library = Library()
        for earlier in self.done:
            self.library.command(earlier[0], earlier[1:])
        self.library.take_lines()
        return "undone: " + " ".join(words)

    def redo(self):
        if len(self.undone) == 0:
            raise Failure("nothing to redo")
        words = self.undone.pop()
        self.library.command(words[0], words[1:])
        self.library.take_lines()
        self.add_done(words)
        return "done again: " + " ".join(words)

    def log(self):
        if self.undo_count == 0:
            return ["nothing to undo"]
        last = self.done[-self.undo_count:]
        last.reverse()
        return [f"{i}. " + " ".join(words) for i, words in enumerate(last, 1)]


def main():
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if len(words) == 0 or words[0].startswith("#"):
            continue
        try:
            for text in desk.command(words):
                print(text)
        except Failure as failure:
            print(f"line {number}: {failure.message}")


main()
