"""Keep the books, members and loans of a library that lends books."""
import contextlib
import copy as copying
import io
import sys
from fractions import Fraction

SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_CHARS = SMALL + DIGITS + "-"
LOAN_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "waive"]
# The loan commands that are not possible for a blocked member.
BLOCKED_COMMANDS = ["lend", "reserve"]
# In the blocks of a member this stands for a block for all kinds of books. It is
# sorted before all names of kinds.
ALL_KINDS = ""
# Who returns a book late by more than these open days, or loses it, is blocked
# for its kind.
MOST_LATE_DAYS = 10
PENALTY_DAYS = 14
MOST_AUTHORS = 5
# A member with an open item that is older than these days cannot borrow.
MOST_ITEM_DAYS = 30
FIELD_COUNTS = {
    "kind": (4,), "group": (4,), "copies": (2,), "remove": (2,), "member": (2,),
    "weekday": (2,), "holiday": (1,), "calendar": (1,), "day": (1,), "lend": (2,),
    "return": (2,), "extend": (2,), "lost": (2,), "reserve": (2,), "cancel": (2,),
    "pay": (2, 3), "look": (1,), "account": (1,), "history": (1,), "advise": (1,),
    "trail": (2,), "late": (0,), "shelf": (0,), "popular": (1,), "authors": (0,),
    "kinds": (0,), "money": (0,), "block": (2, 3), "unblock": (1, 2), "blocked": (0,),
    "credit": (2,), "author": (1,), "waive": (2,), "bill": (1,),
    "undo": (0,), "redo": (0,), "log": (0,), "rates": (0,),
    "report": (3,), "dates": (1,),
}
# The commands with any number of fields, but at least so many.
LEAST_FIELDS = {"book": 6, "find": 1}
# The commands that can be taken back, and how many of them at most.
CHANGING_COMMANDS = LOAN_COMMANDS + [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday", "day",
    "pay", "block", "unblock", "credit", "dates",
]
MOST_UNDO = 20
LAST_DAY = 9999
# The events that are reported, and those of them that have an amount of money.
EVENTS = ["lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
MONEY_EVENTS = ["fees", "paid", "waived"]


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


# ---------------------------------------------------------------- fields

def read_name(field):
    if len(field) > 12 or field[0] not in SMALL:
        raise Failure(f"bad field {field}")
    for ch in field:
        if ch not in NAME_CHARS:
            raise Failure(f"bad field {field}")
    return field


def read_authors(field):
    """One or more NAMEs with a + between them."""
    authors = field.split("+")
    if len(authors) > MOST_AUTHORS or "" in authors:
        raise Failure(f"bad field {field}")
    try:
        return [read_name(author) for author in authors]
    except Failure:
        raise Failure(f"bad field {field}") from None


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


def read_amount(field, low):
    """An AMOUNT of money, in hundredths."""
    whole = field
    part = "00"
    point = field.find(".")
    if point >= 0:
        whole = field[:point]
        part = field[point + 1:]
    if not is_digits(whole) or not is_digits(part) or len(part) != 2:
        raise Failure(f"bad field {field}")
    value = int(whole) * 100 + int(part)
    if value < low or value > 999999:
        raise Failure(f"bad field {field}")
    return value


def read_fee(field):
    """An AMOUNT, or AMOUNT/N for N days: the exact hundredths for one day."""
    amount, slash, days = field.partition("/")
    if slash == "":
        return read_amount(field, 0)
    try:
        return Fraction(read_amount(amount, 0), read_number(days, 1, 99))
    except Failure:
        raise Failure(f"bad field {field}") from None


def read_day(field):
    """A DAY: its number, or wWEEK.WEEKDAY."""
    if not field.startswith("w"):
        return read_number(field, 1, LAST_DAY)
    week, _, weekday = field[1:].partition(".")
    try:
        day = (read_number(week, 1, LAST_DAY) - 1) * 7 + read_number(weekday, 1, 7)
    except Failure:
        raise Failure(f"bad field {field}") from None
    if day > LAST_DAY:
        raise Failure(f"bad field {field}")
    return day


def money(cents):
    """An amount in hundredths, rounded down to whole ones, such as 0.50."""
    whole = cents // 1
    return f"{whole // 100}.{whole % 100:02d}"


def exact_money(cents):
    """The same with the rest that money leaves out, such as 0.50+1/2."""
    rest = Fraction(cents) % 1
    if rest == 0:
        return money(cents)
    return f"{money(cents)}+{rest}"


def join_names(names):
    """The names as a text: "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def for_kind(kind_name):
    """What is printed for the kind of a block."""
    if kind_name == ALL_KINDS:
        return ""
    return f" for {kind_name}"


def print_table(rows, names):
    """Print the rows; the first `names` columns are aligned to the left."""
    widths = [0] * len(rows[0])
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    for row in rows:
        cells = []
        for i, cell in enumerate(row):
            spaces = " " * (widths[i] - len(cell))
            if i < names:
                cells.append(cell + spaces)
            else:
                cells.append(spaces + cell)
        print(" ".join(cells).rstrip(" "))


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
        # The exact fee for one day, in hundredths.
        self.fee = fee


class Group:
    def __init__(self, name, most, percent, limit):
        self.name = name
        self.most = most
        self.percent = percent
        self.limit = limit

    def daily_fee(self, kind):
        """What the members of this group pay for one open day."""
        return Fraction(kind.fee * self.percent) / 100


class Entry:
    """Something in the history of a member."""

    def __init__(self, day, text, until):
        self.day = day
        self.text = text
        self.until = until  # the last day of what the text says, or None


class Item:
    """A fee that a member has to pay."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Member:
    def __init__(self, name, group):
        self.name = name
        self.group = group
        # The open items, the oldest first.
        self.items = []
        self.fees = 0
        self.paid = 0
        self.waived = 0
        self.history = []
        self.borrowed = set()
        # The copy that the member has of each book.
        self.loans = {}
        # The last day of each block, maybe a past one, by kind or ALL_KINDS.
        self.blocks = {}

    def items_for(self, book):
        """The open items for the book, or all of them if it is None."""
        return [item for item in self.items if book is None or item.book == book]

    def debt(self, book=None):
        return sum([item.left for item in self.items_for(book)])

    def pay_off(self, amount, book):
        """Pay the oldest items first and forget those of which nothing is left."""
        for item in self.items_for(book):
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]


class Event:
    """Something that happened to a member and is reported."""

    def __init__(self, day, word, member, book, amount):
        self.day = day
        self.word = word  # one of EVENTS
        self.member = member
        self.book = book  # or None, if it is not about one book
        self.amount = amount  # hundredths for the MONEY_EVENTS, else 1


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

    def authors_text(self):
        return join_names(self.authors)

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


class Library:
    def __init__(self):
        self.today = 1
        self.shows_weeks = False
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.events = []

    def clone(self):
        """An independent library in the same state."""
        things = [*self.kinds.values(), *self.groups.values(), *self.members.values()]
        for book in self.books.values():
            things.append(book)
            things.extend(book.copies.values())
        # These things refer to each other in long chains. With all the new ones
        # known in advance, deepcopy does not have to follow them.
        memo = {id(thing): type(thing).__new__(type(thing)) for thing in things}
        for thing in things:
            vars(memo[id(thing)]).update(copying.deepcopy(vars(thing), memo))
        return copying.deepcopy(self, memo)

    # ------------------------------------------------------------ days

    def set_dates(self, args):
        word = args[0]
        if word not in ("weeks", "numbers"):
            raise Failure(f"bad field {word}")
        self.shows_weeks = word == "weeks"

    def day_text(self, day):
        """The day as it is printed now, such as "8" or "w2.1"."""
        if self.shows_weeks:
            return f"w{(day - 1) // 7 + 1}.{(day - 1) % 7 + 1}"
        return str(day)

    def is_open(self, day):
        weekday = (day - 1) % 7 + 1
        return weekday not in self.closed_weekdays and day not in self.holidays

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

    def is_late(self, copy):
        return copy.state == "lent" and copy.until < self.today

    def blocks_of(self, member):
        """The kind and the last day of all blocks that hold today, in order."""
        return [(kind, until) for kind, until in sorted(member.blocks.items())
                if until >= self.today]

    def late_fee(self, copy):
        """The open days and the fee if the loan were ended today."""
        days = self.open_days_after(copy.until)
        member = copy.member
        fee = days * member.group.daily_fee(copy.book.kind)
        return days, min(fee, copy.book.price)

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

    def record(self, member, text, until=None):
        member.history.append(Entry(self.today, text, until))

    def note(self, word, member, book, amount=1):
        """Remember an event of today for the reports."""
        self.events.append(Event(self.today, word, member, book, amount))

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
        print(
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
        fee = read_fee(args[3])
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
        book_name = read_name(args[0])
        author = read_name(args[1])
        book = self.find_book(book_name)
        if author in book.authors:
            raise Failure(f"{author} is an author of {book_name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise Failure(f"{book_name} has {len(book.authors)} authors")
        book.authors.append(author)
        print(f"{book_name} is by {book.authors_text()}")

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
        print("open: " + ", ".join(parts))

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
                        print(f"{prefix}{copy.member.name} did not come for {name}")
                        self.free(copy, prefix)
                    elif copy.state == "lent" and copy.until == self.today - 1:
                        late.append((copy.member.name, name))
            for member_name, book_name in sorted(late):
                print(f"{prefix}{book_name} of {member_name} is late")
            for name in sorted(self.members):
                for kind_name, until in sorted(self.members[name].blocks.items()):
                    if until == self.today - 1:
                        print(f"{prefix}{name} is not blocked{for_kind(kind_name)} any more")

    # ------------------------------------------------------------ blocks

    def read_block_kind(self, args):
        """The kind of a block in an optional last field."""
        if len(args) == 0:
            return ALL_KINDS
        return read_name(args[0])

    def check_block_kind(self, kind_name):
        if kind_name != ALL_KINDS:
            self.find_kind(kind_name)

    def block_command(self, args):
        name = read_name(args[0])
        days = read_number(args[1], 1, 365)
        kind_name = self.read_block_kind(args[2:])
        member = self.find_member(name)
        self.check_block_kind(kind_name)
        self.block(member, days, kind_name)

    def block_text(self, kind_name, until):
        return f"blocked{for_kind(kind_name)} until day {self.day_text(until)}"

    def block(self, member, days, kind_name):
        until = max(member.blocks.get(kind_name, 0), self.today + days)
        member.blocks[kind_name] = until
        self.record(member, f"blocked{for_kind(kind_name)}", until)
        self.note("blocks", member, None)
        print(self.block_text(kind_name, until))

    def unblock_command(self, args):
        name = read_name(args[0])
        kind_name = self.read_block_kind(args[1:])
        member = self.find_member(name)
        self.check_block_kind(kind_name)
        blocked_kinds = [kind for kind, _ in self.blocks_of(member)]
        if kind_name == ALL_KINDS:
            is_blocked = len(blocked_kinds) > 0
        else:
            is_blocked = kind_name in blocked_kinds
        if not is_blocked:
            raise Failure(f"{name} is not blocked{for_kind(kind_name)}")
        if kind_name == ALL_KINDS:
            member.blocks = {}
        else:
            del member.blocks[kind_name]
        self.record(member, f"unblocked{for_kind(kind_name)}")

    def check_not_blocked(self, member, book):
        for kind_name, until in self.blocks_of(member):
            if kind_name in (ALL_KINDS, book.kind.name):
                raise Failure(f"{member.name} is {self.block_text(kind_name, until)}")

    def blocked_table(self):
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind_name, until in self.blocks_of(member):
                rows.append([name, kind_name or "-", self.day_text(until), money(member.debt())])
        if len(rows) == 1:
            print("nobody is blocked")
            return
        print_table(rows, 2)

    # ------------------------------------------------------------ loans

    def loan_command(self, word, args):
        member_name = read_name(args[0])
        book_name = read_name(args[1])
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.day_text(self.today)}")
        member = self.find_member(member_name)
        book = self.find_book(book_name)
        if word in BLOCKED_COMMANDS:
            self.check_not_blocked(member, book)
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
        debt = member.debt()
        if debt > member.group.limit:
            raise Failure(f"{member.name} owes {money(debt)}")
        if len(member.items) > 0:
            oldest = member.items[0]
            if oldest.day + MOST_ITEM_DAYS < self.today:
                raise Failure(
                    f"{member.name} owes {money(oldest.left)} since day {self.day_text(oldest.day)}"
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
        self.note("lent", member, book)
        self.record(member, f"lent {book.name}", copy.until)
        print(f"copy {copy.number} until day {self.day_text(copy.until)}")

    def end_loan(self, member, copy):
        del member.loans[copy.book.name]
        copy.book.ended += 1
        copy.book.ended_days += self.today - copy.began

    def charge(self, member, book, fee):
        member.fees += fee
        if fee > 0:
            member.items.append(Item(self.today, book, fee))
            self.note("fees", member, book, fee)
            self.record(member, f"fee {money(fee)} for {book.name}")

    def give_back(self, member, copy):
        days = 0
        fee = 0
        if self.is_late(copy):
            days, fee = self.late_fee(copy)
        self.end_loan(member, copy)
        self.note("returned", member, copy.book)
        self.record(member, f"returned {copy.book.name}")
        self.charge(member, copy.book, fee)
        if days == 0:
            print("in time")
        else:
            print(f"late by {days} days, fee {money(fee)}")
        if days > MOST_LATE_DAYS:
            self.block(member, PENALTY_DAYS, copy.book.kind.name)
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
        print(f"until day {self.day_text(until)}")

    def lose(self, member, copy):
        book = copy.book
        self.end_loan(member, copy)
        del book.copies[copy.number]
        self.note("lost", member, book)
        self.record(member, f"lost {book.name}")
        self.charge(member, book, book.price)
        print(f"fee {money(book.price)}")
        self.block(member, PENALTY_DAYS, book.kind.name)

    def reserve(self, member, book):
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if member in book.queue or book.held_for(member) is not None:
            raise Failure(f"{member.name} has reserved {book.name} already")
        if book.shelf_copy() is not None:
            raise Failure(f"a copy of {book.name} is free")
        book.queue.append(member)
        print(f"place {len(book.queue)}")

    def cancel(self, member, book):
        if member in book.queue:
            book.queue.remove(member)
            return
        copy = book.held_for(member)
        if copy is None:
            raise Failure(f"{member.name} has not reserved {book.name}")
        self.free(copy, "")

    def pay(self, args):
        member_name = read_name(args[0])
        amount = read_amount(args[1], 1)
        book_name = None
        if len(args) == 3:
            book_name = read_name(args[2])
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.day_text(self.today)}")
        member = self.find_member(member_name)
        book = None
        purpose = ""
        if book_name is not None:
            book = self.find_book(book_name)
            purpose = f" for {book_name}"
        debt = member.debt(book)
        if amount > debt:
            raise Failure(f"{member.name} owes only {money(debt)}{purpose}")
        member.pay_off(amount, book)
        member.paid += amount
        self.note("paid", member, book, amount)
        rest = member.debt()
        if 0 < rest < 1:
            # Nobody can pay less than one hundredth.
            self.forgive(member, None, rest)
        self.record(member, f"paid {money(amount)}{purpose}")
        print(f"{member.name} owes {money(member.debt())}")

    def forgive(self, member, book, amount):
        """Waive the amount of the items for the book, or of all if it is None."""
        member.pay_off(amount, book)
        member.waived += amount
        self.note("waived", member, book, amount)

    def waive(self, member, book):
        amount = member.debt(book)
        if amount == 0:
            raise Failure(f"{member.name} owes nothing for {book.name}")
        self.forgive(member, book, amount)
        self.record(member, f"waived {money(amount)} for {book.name}")
        print(f"{money(amount)} waived")

    # ------------------------------------------------------------ questions

    def look(self, book):
        print(
            f"{book.name}: {book.title()}, by {book.authors_text()}, "
            f"{book.kind.name}, {money(book.price)}"
        )
        for copy in book.copies.values():
            start = f"copy {copy.number}: "
            if copy.state == "shelf":
                print(start + "on the shelf")
            elif copy.state == "held":
                print(f"{start}held for {copy.member.name} until day {self.day_text(copy.until)}")
            else:
                late = ""
                if self.is_late(copy):
                    late = ", late"
                print(f"{start}lent to {copy.member.name} until day {self.day_text(copy.until)}{late}")
        if len(book.queue) > 0:
            print("waiting: " + ", ".join([member.name for member in book.queue]))
        print(f"lent {book.loans} times")

    def account(self, member):
        text = f"{member.name}, {member.group.name}, owes {money(member.debt())}"
        for kind_name, until in self.blocks_of(member):
            text += f", {self.block_text(kind_name, until)}"
        print(text)
        loans = sorted(member.loans.values(), key=lambda c: (c.until, c.book.name))
        for copy in loans:
            text = f"{copy.book.name} copy {copy.number} until day {self.day_text(copy.until)}"
            if copy.extended > 0:
                text += f", extended {copy.extended} times"
            if self.is_late(copy):
                days, fee = self.late_fee(copy)
                text += f", late by {days} days, fee {money(fee)}"
            print(text)
        for name in sorted(self.books):
            book = self.books[name]
            held = book.held_for(member)
            if held is not None:
                print(f"{name} is held until day {self.day_text(held.until)}")
            elif member in book.queue:
                print(f"{name} is reserved, place {book.queue.index(member) + 1}")

    def bill(self, member):
        if len(member.items) == 0:
            print("nothing to pay")
            return
        for item in member.items:
            text = f"day {self.day_text(item.day)}: {exact_money(item.amount)} for {item.book.name}"
            if item.left < item.amount:
                text += f", {exact_money(item.left)} left"
            print(text)
        print(f"owes {exact_money(member.debt())}")

    def history(self, member):
        for entry in member.history:
            text = f"day {self.day_text(entry.day)}: {entry.text}"
            if entry.until is not None:
                text += f" until day {self.day_text(entry.until)}"
            print(text)
        if len(member.history) == 0:
            print("no history")

    def find(self, patterns):
        found = False
        for name in sorted(self.books):
            book = self.books[name]
            words = [word.lower() for word in book.words]
            words.extend(book.authors)
            if all([self.fits(pattern.lower(), words) for pattern in patterns]):
                print(
                    f"{name}: {book.title()}, by {book.authors_text()}, "
                    f"{book.count('shelf')} of {len(book.copies)} on the shelf"
                )
                found = True
        if not found:
            print("nothing found")

    def fits(self, pattern, words):
        if pattern.endswith("*"):
            start = pattern[:-1]
            return any([word.startswith(start) for word in words])
        return pattern in words

    def author(self, author):
        count = 0
        loans = 0
        for name in sorted(self.books):
            book = self.books[name]
            if author not in book.authors:
                continue
            count += 1
            loans += book.loans
            text = f"{name}: {book.title()}"
            others = [other for other in book.authors if other != author]
            if len(others) > 0:
                text += f", with {join_names(others)}"
            print(text)
        if count == 0:
            raise Failure(f"no author {author}")
        print(f"{count} books, lent {loans} times")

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
            shared = len(known_authors.intersection(book.authors))
            if shared > 0 and name not in member.borrowed:
                points[name] = points.get(name, 0) + shared
        if len(points) == 0:
            print("no advice")
            return
        best = sorted(points, key=lambda n: (-points[n], n))
        for name in best[:3]:
            print(f"{name}: {points[name]}")

    def trail(self, first, last):
        if first == last:
            print(first.name)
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
                print(chains[last.name])
                return
        print("no trail")

    # ------------------------------------------------------------ tables

    def late_table(self):
        entries = []
        for book in self.books.values():
            for copy in book.copies.values():
                if self.is_late(copy):
                    entries.append((copy.until, copy.member.name, book.name, copy))
        if len(entries) == 0:
            print("nothing late")
            return
        entries.sort(key=lambda entry: (entry[0], entry[1], entry[2]))
        rows = [["member", "book", "due", "days", "fee"]]
        total_days = 0
        total_fee = 0
        for due, member_name, book_name, copy in entries:
            days, fee = self.late_fee(copy)
            total_days += days
            total_fee += fee
            rows.append([
                member_name, book_name, self.day_text(due), str(days), money(fee),
            ])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        print_table(rows, 2)

    def shelf_table(self):
        if len(self.books) == 0:
            print("no books")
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
        print_table(rows, 1)

    def summary_table(self, title):
        """The tables of authors and of kinds."""
        if len(self.books) == 0:
            print("no books")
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
        print_table(rows, 1)

    def rates_table(self):
        if len(self.kinds) == 0:
            print("no kinds")
            return
        groups = [self.groups[name] for name in sorted(self.groups)]
        rows = [["kind", "days", "times", "fee"] + [group.name for group in groups]]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [group.daily_fee(kind) for group in groups]
            rows.append([name, str(kind.days), str(kind.times)] + [exact_money(fee) for fee in fees])
        print_table(rows, 1)

    def money_table(self):
        if len(self.members) == 0:
            print("no members")
            return
        titles = ["group", "members", "fees", "paid", "owed"]
        if any([member.waived > 0 for member in self.members.values()]):
            titles.append("waived")
        rows = [titles]
        for name in sorted(self.groups):
            members = [m for m in self.members.values() if m.group.name == name]
            rows.append(self.money_row(name, members, len(titles)))
        rows.append(self.money_row("total", list(self.members.values()), len(titles)))
        print_table(rows, 1)

    def money_row(self, title, members, columns):
        """The first `columns` cells of the line for these members."""
        sums = [
            sum([member.fees for member in members]),
            sum([member.paid for member in members]),
            sum([member.debt() for member in members]),
            sum([member.waived for member in members]),
        ]
        cells = [title, str(len(members))] + [money(cents) for cents in sums]
        return cells[:columns]

    def popular(self, args):
        last_place = read_number(args[0], 1, 99)
        lent = [book for book in self.books.values() if book.loans > 0]
        if len(lent) == 0:
            print("no loans")
            return
        lent.sort(key=lambda book: (-book.loans, book.name))
        place = 1
        for i, book in enumerate(lent):
            if book.loans < lent[place - 1].loans:
                place = i + 1
            if place > last_place:
                break
            print(f"{place}. {book.name}, {book.loans} loans")

    # ------------------------------------------------------------ reports

    def report(self, args):
        word = args[0]
        if word not in ("members", "authors"):
            raise Failure(f"bad field {word}")
        first = read_day(args[1])
        last = read_day(args[2])
        if last < first:
            raise Failure(f"day {self.day_text(last)} is before day {self.day_text(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if word == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events):
        if len(events) == 0:
            print("nothing happened")
            return
        by_member = {}
        for event in events:
            by_member.setdefault(event.member.name, []).append(event)
        rows = [["member"] + EVENTS]
        for name in sorted(by_member):
            rows.append(self.events_row(name, by_member[name]))
        rows.append(self.events_row("total", events))
        print_table(rows, 1)

    def events_row(self, title, events):
        cells = [title]
        for word in EVENTS:
            total = sum([event.amount for event in events if event.word == word])
            cells.append(money(total) if word in MONEY_EVENTS else str(total))
        return cells

    def report_authors(self, events):
        loans = {}
        fees = {}
        all_loans = 0
        all_fees = 0
        for event in events:
            if event.word == "lent":
                all_loans += 1
                for author in event.book.authors:
                    loans[author] = loans.get(author, 0) + 1
            elif event.word == "fees":
                all_fees += event.amount
                part = Fraction(event.amount) / len(event.book.authors)
                for author in event.book.authors:
                    fees[author] = fees.get(author, 0) + part
        if all_loans == 0 and all_fees == 0:
            print("nothing happened")
            return
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans.keys() | fees.keys()):
            rows.append([author, str(loans.get(author, 0)), money(fees.get(author, 0))])
        rows.append(["total", str(all_loans), money(all_fees)])
        print_table(rows, 1)

    # ------------------------------------------------------------ commands

    def command(self, word, args):
        """Do a command that has the right number of fields."""
        if word == "book":
            self.add_book(args)
        elif word == "find":
            self.find(args)
        elif word in LOAN_COMMANDS:
            self.loan_command(word, args)
        elif word == "kind":
            self.set_kind(args)
        elif word == "group":
            self.set_group(args)
        elif word == "credit":
            self.credit(args)
        elif word == "copies":
            self.more_copies(args)
        elif word == "remove":
            self.remove_copy(args)
        elif word == "member":
            self.set_member(args)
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
        elif word == "block":
            self.block_command(args)
        elif word == "unblock":
            self.unblock_command(args)
        elif word == "blocked":
            self.blocked_table()
        elif word == "look":
            self.look(self.find_book(read_name(args[0])))
        elif word == "account":
            self.account(self.find_member(read_name(args[0])))
        elif word == "bill":
            self.bill(self.find_member(read_name(args[0])))
        elif word == "history":
            self.history(self.find_member(read_name(args[0])))
        elif word == "author":
            self.author(read_name(args[0]))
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
        elif word == "popular":
            self.popular(args)
        elif word == "report":
            self.report(args)
        elif word == "rates":
            self.rates_table()
        elif word == "authors":
            self.summary_table("author")
        elif word == "kinds":
            self.summary_table("kind")
        else:
            self.money_table()


def check_fields(word, args):
    if word in LEAST_FIELDS:
        is_right = len(args) >= LEAST_FIELDS[word]
    elif word in FIELD_COUNTS:
        is_right = len(args) in FIELD_COUNTS[word]
    else:
        raise Failure(f"unknown command {word}")
    if not is_right:
        raise Failure("wrong number of fields")


class Desk:
    """Does the commands for a library, and takes them back.

    Commands are lists of words. There is no copy of the library for each of
    them: a state from before is found again by repeating the commands in
    `done` on a clone of `base`.
    """

    def __init__(self):
        self.library = Library()
        # The changing commands that can be taken back, the last one at the end,
        # and the library as it was before the first of them.
        self.done = []
        self.base = Library()
        # Whether the last changing command before those in `done` is day.
        self.follows_day = False
        # The commands that were taken back, the last one at the end.
        self.undone = []

    def command(self, words):
        word = words[0]
        check_fields(word, words[1:])
        if word == "undo":
            self.undo()
        elif word == "redo":
            self.redo()
        elif word == "log":
            self.log()
        else:
            self.library.command(word, words[1:])
            if word in CHANGING_COMMANDS:
                self.undone = []
                self.done.append(words)
                if word == "day":
                    self.settle(0)
                else:
                    self.settle(MOST_UNDO)

    def settle(self, most):
        """Keep only the last `most` commands as those that can be taken back."""
        while len(self.done) > most:
            words = self.done.pop(0)
            self.repeat(self.base, words)
            self.follows_day = words[0] == "day"

    def repeat(self, library, words):
        """Do a command again without its output."""
        with contextlib.redirect_stdout(io.StringIO()):
            library.command(words[0], words[1:])

    def undo(self):
        if len(self.done) == 0:
            if self.follows_day:
                raise Failure("the day cannot go back")
            raise Failure("nothing to undo")
        last = self.done.pop()
        self.undone.append(last)
        self.library = self.base.clone()
        for words in self.done:
            self.repeat(self.library, words)
        print("undone: " + " ".join(last))

    def redo(self):
        if len(self.undone) == 0:
            raise Failure("nothing to redo")
        words = self.undone.pop()
        self.repeat(self.library, words)
        self.done.append(words)
        print("done again: " + " ".join(words))

    def log(self):
        if len(self.done) == 0:
            print("nothing to undo")
        for i, words in enumerate(reversed(self.done), 1):
            print(f"{i}. " + " ".join(words))


def main():
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if len(words) == 0 or words[0].startswith("#"):
            continue
        try:
            desk.command(words)
        except Failure as failure:
            print(f"line {number}: {failure.message}")


main()
