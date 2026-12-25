"""Keep the books, members and loans of a library that lends books."""
import sys
from fractions import Fraction
from typing import NamedTuple

SMALL = "abcdefghijklmnopqrstuvwxyz"
DIGITS = "0123456789"
NAME_CHARS = SMALL + DIGITS + "-"
LOAN_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel"]
FIELD_COUNTS = {
    "kind": 4, "group": 4, "copies": 2, "remove": 2, "member": 2, "weekday": 2,
    "holiday": 1, "calendar": 1, "day": 1, "lend": 2, "return": 2, "extend": 2,
    "lost": 2, "reserve": 2, "cancel": 2, "pay": 2, "look": 1, "account": 1,
    "history": 1, "advise": 1, "trail": 2, "late": 0, "shelf": 0, "popular": 1,
    "authors": 0, "kinds": 0, "money": 0, "block": 2, "unblock": 1, "blocked": 0,
    "credit": 2, "author": 1, "waive": 2, "bill": 1,
    "undo": 0, "redo": 0, "log": 0, "rates": 0,
    "report": 3, "dates": 1,
}
# How many more fields some of these commands can have.
OPTIONAL_FIELDS = {"pay": 1, "block": 1, "unblock": 1}
# The commands with a text have at least this number of fields.
LEAST_FIELDS = {"book": 6, "find": 1}
# The commands that undo can take back.
CHANGING_COMMANDS = [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday", "day",
    "lend", "return", "extend", "lost", "reserve", "cancel", "pay", "block", "unblock",
    "credit", "waive", "dates",
]
MOST_UNDO = 20
# The loan commands that are not possible for a blocked member.
BLOCKED_COMMANDS = ["lend", "reserve"]
# The key of a block for all kinds; it comes before all names of kinds.
ALL_KINDS = ""
# A loan that is late by more open days, or a lost book, blocks the member.
MOST_LATE_DAYS = 10
LATE_BLOCK_DAYS = 14
MOST_AUTHORS = 5
LAST_DAY = 9999
# A member with an older open item cannot borrow.
MOST_ITEM_DAYS = 30


class Failure(Exception):
    """An error message for the user."""

    def __init__(self, message):
        super().__init__(message)
        self.message = message


def check_fields(word, args):
    """The errors in the command word and the number of its fields."""
    if word in LEAST_FIELDS:
        if len(args) < LEAST_FIELDS[word]:
            raise Failure("wrong number of fields")
        return
    if word not in FIELD_COUNTS:
        raise Failure(f"unknown command {word}")
    most = FIELD_COUNTS[word] + OPTIONAL_FIELDS.get(word, 0)
    if len(args) < FIELD_COUNTS[word] or len(args) > most:
        raise Failure("wrong number of fields")


# ---------------------------------------------------------------- fields

def is_name(field):
    if field == "" or len(field) > 12 or field[0] not in SMALL:
        return False
    return all([ch in NAME_CHARS for ch in field])


def read_name(field):
    if not is_name(field):
        raise Failure(f"bad field {field}")
    return field


def read_authors(field):
    """One or more NAMEs with a + between them."""
    names = field.split("+")
    if len(names) > MOST_AUTHORS or not all([is_name(name) for name in names]):
        raise Failure(f"bad field {field}")
    return names


def read_day(field):
    """A day as a number or as wWEEK.WEEKDAY."""
    if not field.startswith("w"):
        return read_number(field, 1, LAST_DAY)
    week, _, weekday = field[1:].partition(".")
    if not is_digits(week) or not is_digits(weekday):
        raise Failure(f"bad field {field}")
    day = (int(week) - 1) * 7 + int(weekday)
    if int(week) < 1 or not 1 <= int(weekday) <= 7 or day > LAST_DAY:
        raise Failure(f"bad field {field}")
    return day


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


def read_rate(field):
    """The fee for one day from AMOUNT or AMOUNT/N, in hundredths."""
    amount, slash, days = field.partition("/")
    try:
        return Fraction(read_amount(amount, 0), read_number(days, 1, 99) if slash else 1)
    except Failure:
        raise Failure(f"bad field {field}") from None


def money(cents):
    """The amount as text, rounded down to whole hundredths."""
    whole = cents // 1
    return f"{whole // 100}.{whole % 100:02d}"


def exact_money(cents):
    """The amount as text, with a fraction if it is no whole number of hundredths."""
    rest = cents % 1
    return money(cents) if rest == 0 else f"{money(cents)}+{rest}"


def blocked_text(kind_name):
    """The word for a block for this kind, or for ALL_KINDS."""
    if kind_name == ALL_KINDS:
        return "blocked"
    return f"blocked for {kind_name}"


def and_list(names):
    """The names as in "adams, bryce and carr"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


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


# ---------------------------------------------------------------- states

class Thing:
    """Everything that belongs to the state of the library is a Thing.

    The attributes of a Thing are numbers, texts, None, Events, Entries, other Things,
    or lists, sets and dictionaries of these. Amounts of money are exact numbers of hundredths.
    """


def copy_value(value, found):
    """The value with its own containers; the Things in it are added to found."""
    if value is None or isinstance(value, (str, int, Fraction, Event, Entry)):
        return value
    if isinstance(value, Thing):
        found.append(value)
    elif len(value) == 0:
        return value.copy()
    elif isinstance(value, dict):
        return {key: copy_value(part, found) for key, part in value.items()}
    elif isinstance(value, (list, set)):
        return type(value)([copy_value(part, found) for part in value])
    return value


def save_state(root):
    """The attributes of all Things that can be reached from the root."""
    state = {}
    todo = [root]
    while todo:
        thing = todo.pop()
        if thing not in state:
            state[thing] = {
                name: copy_value(value, todo) for name, value in vars(thing).items()
            }
    return state


def restore_state(state):
    """Bring a saved state back; it can be used only once."""
    for thing, attributes in state.items():
        vars(thing).clear()
        vars(thing).update(attributes)


# ---------------------------------------------------------------- things

class Event(NamedTuple):
    """Something that counts in the reports; it never changes."""
    day: int
    what: str  # "lent", "returned", "lost", "fee", "paid", "waived" or "blocked"
    member: str
    book: str = ""
    amount: Fraction = Fraction(0)


class Entry(NamedTuple):
    """A line in the history of a member; it never changes."""
    day: int
    text: str
    until: int | None = None  # a last day that is printed after the text


def count_events(events, what):
    return len([event for event in events if event.what == what])


def sum_events(events, what):
    return sum([event.amount for event in events if event.what == what])


class Kind(Thing):
    def __init__(self, name, days, times, fee):
        self.name = name
        self.days = days
        self.times = times
        self.fee = fee

    def fee_for(self, group):
        """The fee of a member of the group for one open day."""
        return self.fee * group.percent / 100


class Group(Thing):
    def __init__(self, name, most, percent, limit):
        self.name = name
        self.most = most
        self.percent = percent
        self.limit = limit


class Item(Thing):
    """A fee that a member has not paid completely."""

    def __init__(self, day, book, amount):
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Member(Thing):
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
        # The last days of the blocks by name of the kind, or for ALL_KINDS.
        # A block is over if its last day is.
        self.blocks = {}

    def items_for(self, book):
        """The open items of this book, or all if it is None."""
        return [item for item in self.items if book is None or item.book == book]

    def debt(self, book=None):
        return sum([item.left for item in self.items_for(book)])

    def pay_off(self, amount, book=None):
        """Use the amount for the open items, the oldest first."""
        for item in self.items_for(book):
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]


class Copy(Thing):
    def __init__(self, book, number):
        self.book = book
        self.number = number
        self.state = "shelf"
        self.member = None
        self.until = 0
        self.began = 0
        self.extended = 0


class Book(Thing):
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


class Library(Thing):
    def __init__(self):
        self.today = 1
        self.show_weeks = False
        self.closed_weekdays = set()
        self.holidays = set()
        self.kinds = {}
        self.groups = {}
        self.books = {}
        self.members = {}
        self.events = []

    # ------------------------------------------------------------ days

    def date(self, day):
        """The day as it is printed now."""
        if self.show_weeks:
            return f"w{(day - 1) // 7 + 1}.{(day - 1) % 7 + 1}"
        return str(day)

    def set_dates(self, args):
        word = args[0]
        if word not in ("weeks", "numbers"):
            raise Failure(f"bad field {word}")
        self.show_weeks = word == "weeks"

    def is_open(self, day):
        weekday = (day - 1) % 7 + 1
        return weekday not in self.closed_weekdays and day not in self.holidays

    def check_open(self):
        if not self.is_open(self.today):
            raise Failure(f"closed on day {self.date(self.today)}")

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

    def late_fee(self, copy):
        """The open days and the fee if the loan were ended today."""
        days = self.open_days_after(copy.until)
        member = copy.member
        fee = days * copy.book.kind.fee_for(member.group)
        return days, min(fee, copy.book.price)

    def blocks_of(self, member):
        """The kind names and last days of the present blocks, in order."""
        return [(name, day) for name, day in sorted(member.blocks.items()) if day >= self.today]

    def check_not_blocked(self, member, kind):
        for name, day in self.blocks_of(member):
            if name in (ALL_KINDS, kind.name):
                raise Failure(f"{member.name} is {blocked_text(name)} until day {self.date(day)}")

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

    def add_event(self, what, member, book_name="", amount=0):
        self.events.append(Event(self.today, what, member.name, book_name, amount))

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
            f"held for {member.name} until day {self.date(until)}"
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
        fee = read_rate(args[3])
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
        print(f"{book_name} is by {and_list(book.authors)}")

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
            raise Failure(f"day {self.date(day)} is over")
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
                parts.append(self.date(first))
            else:
                parts.append(f"{self.date(first)}-{self.date(last)}")
        print("open: " + ", ".join(parts))

    def go_to_day(self, args):
        target = read_day(args[0])
        if target <= self.today:
            raise Failure(f"day {self.date(target)} is over")
        names = sorted(self.books)
        while self.today < target:
            self.today += 1
            prefix = f"day {self.date(self.today)}: "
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
                for kind_name, last_day in sorted(self.members[name].blocks.items()):
                    if last_day == self.today - 1:
                        print(f"{prefix}{name} is not {blocked_text(kind_name)} any more")

    # ------------------------------------------------------------ loans

    def loan_command(self, word, args):
        member_name = read_name(args[0])
        book_name = read_name(args[1])
        self.check_open()
        member = self.find_member(member_name)
        book = self.find_book(book_name)
        if word in BLOCKED_COMMANDS:
            self.check_not_blocked(member, book.kind)
        if word == "lend":
            self.lend(member, book)
        elif word == "reserve":
            self.reserve(member, book)
        elif word == "cancel":
            self.cancel(member, book)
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
        if len(member.items) > 0 and member.items[0].day + MOST_ITEM_DAYS < self.today:
            oldest = member.items[0]
            raise Failure(
                f"{member.name} owes {money(oldest.left)} since day {self.date(oldest.day)}"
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
        self.add_event("lent", member, book.name)
        self.record(member, f"lent {book.name}", copy.until)
        print(f"copy {copy.number} until day {self.date(copy.until)}")

    def end_loan(self, member, copy):
        del member.loans[copy.book.name]
        copy.book.ended += 1
        copy.book.ended_days += self.today - copy.began

    def charge(self, member, book, fee):
        member.fees += fee
        if fee > 0:
            member.items.append(Item(self.today, book, fee))
            self.add_event("fee", member, book.name, fee)
            self.record(member, f"fee {money(fee)} for {book.name}")

    def give_back(self, member, copy):
        days = 0
        fee = 0
        if self.is_late(copy):
            days, fee = self.late_fee(copy)
        self.end_loan(member, copy)
        self.add_event("returned", member, copy.book.name)
        self.record(member, f"returned {copy.book.name}")
        self.charge(member, copy.book, fee)
        if days == 0:
            print("in time")
        else:
            print(f"late by {days} days, fee {money(fee)}")
        if days > MOST_LATE_DAYS:
            self.add_block(member, copy.book.kind.name, LATE_BLOCK_DAYS)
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
            raise Failure(f"day {self.date(until)} is not later")
        copy.until = until
        copy.extended += 1
        self.record(member, f"extended {book.name}", until)
        print(f"until day {self.date(until)}")

    def lose(self, member, copy):
        book = copy.book
        self.end_loan(member, copy)
        del book.copies[copy.number]
        self.add_event("lost", member, book.name)
        self.record(member, f"lost {book.name}")
        self.charge(member, book, book.price)
        print(f"fee {money(book.price)}")
        self.add_block(member, book.kind.name, LATE_BLOCK_DAYS)

    def reserve(self, member, book):
        if book.name in member.loans:
            raise Failure(f"{member.name} has {book.name} already")
        if book.is_reserved_by(member):
            raise Failure(f"{member.name} has reserved {book.name} already")
        if book.shelf_copy() is not None:
            raise Failure(f"a copy of {book.name} is free")
        book.queue.append(member)
        print(f"place {len(book.queue)}")

    def cancel(self, member, book):
        if not book.is_reserved_by(member):
            raise Failure(f"{member.name} has not reserved {book.name}")
        if member in book.queue:
            book.queue.remove(member)
        else:
            self.free(book.held_for(member), "")

    # ------------------------------------------------------------ bills

    def pay(self, args):
        member_name = read_name(args[0])
        amount = read_amount(args[1], 1)
        book_name = read_name(args[2]) if len(args) > 2 else None
        self.check_open()
        member = self.find_member(member_name)
        book = None
        purpose = ""
        if book_name is not None:
            book = self.find_book(book_name)
            purpose = f" for {book_name}"
        if amount > member.debt(book):
            raise Failure(f"{member.name} owes only {money(member.debt(book))}{purpose}")
        member.pay_off(amount, book)
        member.paid += amount
        self.add_event("paid", member, amount=amount)
        if member.debt() < 1:
            # Less than one hundredth cannot be paid.
            self.forgive(member)
        self.record(member, f"paid {money(amount)}{purpose}")
        print(f"{member.name} owes {money(member.debt())}")

    def forgive(self, member, book=None):
        """Take away the open items of the book, or all; the amount is the result."""
        amount = member.debt(book)
        member.pay_off(amount, book)
        member.waived += amount
        self.add_event("waived", member, amount=amount)
        return amount

    def waive(self, args):
        member_name = read_name(args[0])
        book_name = read_name(args[1])
        self.check_open()
        member = self.find_member(member_name)
        book = self.find_book(book_name)
        if member.debt(book) == 0:
            raise Failure(f"{member.name} owes nothing for {book.name}")
        amount = self.forgive(member, book)
        self.record(member, f"waived {money(amount)} for {book.name}")
        print(f"{money(amount)} waived")

    def bill(self, member):
        if len(member.items) == 0:
            print("nothing to pay")
            return
        for item in member.items:
            text = f"day {self.date(item.day)}: {exact_money(item.amount)} for {item.book.name}"
            if item.left < item.amount:
                text += f", {exact_money(item.left)} left"
            print(text)
        print(f"owes {exact_money(member.debt())}")

    # ------------------------------------------------------------ blocks

    def block(self, args):
        member_name = read_name(args[0])
        days = read_number(args[1], 1, 365)
        kind_name = read_name(args[2]) if len(args) > 2 else ALL_KINDS
        member = self.find_member(member_name)
        if kind_name != ALL_KINDS:
            self.find_kind(kind_name)
        self.add_block(member, kind_name, days)

    def add_block(self, member, kind_name, days):
        """Block the member, unless there is a longer block for the same."""
        until = max(member.blocks.get(kind_name, 0), self.today + days)
        member.blocks[kind_name] = until
        self.add_event("blocked", member)
        self.record(member, blocked_text(kind_name), until)
        print(f"{blocked_text(kind_name)} until day {self.date(until)}")

    def unblock(self, args):
        member_name = read_name(args[0])
        kind_name = read_name(args[1]) if len(args) > 1 else ALL_KINDS
        member = self.find_member(member_name)
        if kind_name != ALL_KINDS:
            self.find_kind(kind_name)
        # Without a kind all blocks end.
        ending = [
            name for name, _ in self.blocks_of(member) if kind_name in (ALL_KINDS, name)
        ]
        if len(ending) == 0:
            raise Failure(f"{member.name} is not {blocked_text(kind_name)}")
        for name in ending:
            del member.blocks[name]
        self.record(member, f"un{blocked_text(kind_name)}")

    # ------------------------------------------------------------ questions

    def look(self, book):
        print(
            f"{book.name}: {book.title()}, by {and_list(book.authors)}, "
            f"{book.kind.name}, {money(book.price)}"
        )
        for copy in book.copies.values():
            start = f"copy {copy.number}: "
            if copy.state == "shelf":
                print(start + "on the shelf")
            elif copy.state == "held":
                print(f"{start}held for {copy.member.name} until day {self.date(copy.until)}")
            else:
                late = ""
                if self.is_late(copy):
                    late = ", late"
                print(f"{start}lent to {copy.member.name} until day {self.date(copy.until)}{late}")
        if len(book.queue) > 0:
            print("waiting: " + ", ".join([member.name for member in book.queue]))
        print(f"lent {book.loans} times")

    def account(self, member):
        text = f"{member.name}, {member.group.name}, owes {money(member.debt())}"
        for kind_name, day in self.blocks_of(member):
            text += f", {blocked_text(kind_name)} until day {self.date(day)}"
        print(text)
        loans = sorted(member.loans.values(), key=lambda c: (c.until, c.book.name))
        for copy in loans:
            text = f"{copy.book.name} copy {copy.number} until day {self.date(copy.until)}"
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
                print(f"{name} is held until day {self.date(held.until)}")
            elif member in book.queue:
                print(f"{name} is reserved, place {book.queue.index(member) + 1}")

    def history(self, member):
        for entry in member.history:
            text = f"day {self.date(entry.day)}: {entry.text}"
            if entry.until is not None:
                text += f" until day {self.date(entry.until)}"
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
                    f"{name}: {book.title()}, by {and_list(book.authors)}, "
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

    def books_by(self, author):
        """All books by name that have this author."""
        found = []
        for name in sorted(self.books):
            if author in self.books[name].authors:
                found.append(self.books[name])
        return found

    def author(self, author):
        books = self.books_by(author)
        if len(books) == 0:
            raise Failure(f"no author {author}")
        for book in books:
            others = [name for name in book.authors if name != author]
            text = f"{book.name}: {book.title()}"
            if len(others) > 0:
                text += f", with {and_list(others)}"
            print(text)
        print(f"{len(books)} books, lent {sum([book.loans for book in books])} times")

    def advice_points(self, member):
        """The points of all books that the member never borrowed and that have any."""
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
            if name not in member.borrowed:
                known = len(known_authors.intersection(book.authors))
                if known > 0:
                    points[name] = points.get(name, 0) + known
        return points

    def advise(self, member):
        points = self.advice_points(member)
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
            rows.append([member_name, book_name, self.date(due), str(days), money(fee)])
        rows.append(["total", "", "", str(total_days), money(total_fee)])
        print_table(rows, 2)

    def blocked_table(self):
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind_name, day in self.blocks_of(member):
                shown_kind = "-" if kind_name == ALL_KINDS else kind_name
                rows.append([name, shown_kind, self.date(day), money(member.debt())])
        if len(rows) == 1:
            print("nobody is blocked")
            return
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
            rows.append(
                [name, str(kind.days), str(kind.times), exact_money(kind.fee)]
                + [exact_money(kind.fee_for(group)) for group in groups]
            )
        print_table(rows, 1)

    def money_table(self):
        if len(self.members) == 0:
            print("no members")
            return
        rows = [["group", "members", "fees", "paid", "owed", "waived"]]
        for name in sorted(self.groups):
            members = [m for m in self.members.values() if m.group.name == name]
            rows.append(self.money_row(name, members))
        rows.append(self.money_row("total", self.members.values()))
        if all([member.waived == 0 for member in self.members.values()]):
            rows = [row[:-1] for row in rows]
        print_table(rows, 1)

    def money_row(self, title, members):
        return [
            title, str(len(members)),
            money(sum([member.fees for member in members])),
            money(sum([member.paid for member in members])),
            money(sum([member.debt() for member in members])),
            money(sum([member.waived for member in members])),
        ]

    def report(self, args):
        subject = args[0]
        if subject not in ("members", "authors"):
            raise Failure(f"bad field {subject}")
        first = read_day(args[1])
        last = read_day(args[2])
        if last < first:
            raise Failure(f"day {self.date(last)} is before day {self.date(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            rows = self.member_rows(events)
        else:
            rows = self.author_rows(events)
        if len(rows) == 0:
            print("nothing happened")
        else:
            print_table(rows, 1)

    def member_rows(self, events):
        """The table of report members, or no rows if it would be empty."""
        if len(events) == 0:
            return []
        rows = [["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]]
        for name in sorted({event.member for event in events}):
            rows.append(self.member_row(name, [e for e in events if e.member == name]))
        rows.append(self.member_row("total", events))
        return rows

    def member_row(self, title, events):
        return [
            title,
            str(count_events(events, "lent")),
            str(count_events(events, "returned")),
            str(count_events(events, "lost")),
            money(sum_events(events, "fee")),
            money(sum_events(events, "paid")),
            money(sum_events(events, "waived")),
            str(count_events(events, "blocked")),
        ]

    def author_rows(self, events):
        """The table of report authors, or no rows if it would be empty."""
        loans = {}
        fees = {}
        for event in events:
            if event.what not in ("lent", "fee"):
                continue
            authors = self.books[event.book].authors
            for author in authors:
                loans.setdefault(author, 0)
                fees.setdefault(author, 0)
                if event.what == "lent":
                    loans[author] += 1
                else:
                    fees[author] += Fraction(event.amount) / len(authors)
        if len(loans) == 0:
            return []
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans):
            rows.append([author, str(loans[author]), money(fees[author])])
        rows.append([
            "total", str(count_events(events, "lent")), money(sum_events(events, "fee")),
        ])
        return rows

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

    # ------------------------------------------------------------ commands

    def command(self, word, args):
        if word in LOAN_COMMANDS:
            self.loan_command(word, args)
        elif word == "book":
            self.add_book(args)
        elif word == "find":
            self.find(args)
        elif word == "kind":
            self.set_kind(args)
        elif word == "group":
            self.set_group(args)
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
        elif word == "waive":
            self.waive(args)
        elif word == "bill":
            self.bill(self.find_member(read_name(args[0])))
        elif word == "credit":
            self.credit(args)
        elif word == "author":
            self.author(read_name(args[0]))
        elif word == "block":
            self.block(args)
        elif word == "unblock":
            self.unblock(args)
        elif word == "blocked":
            self.blocked_table()
        elif word == "look":
            self.look(self.find_book(read_name(args[0])))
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
        elif word == "rates":
            self.rates_table()
        elif word == "late":
            self.late_table()
        elif word == "shelf":
            self.shelf_table()
        elif word == "report":
            self.report(args)
        elif word == "popular":
            self.popular(args)
        elif word == "authors":
            self.summary_table("author")
        elif word == "kinds":
            self.summary_table("kind")
        else:
            self.money_table()


class Desk:
    """Passes the commands on to the library and takes them back."""

    def __init__(self):
        self.library = Library()
        # Pairs of a command and the state before it, or after it in undone.
        self.done = []
        self.undone = []
        # Whether the last changing command before those in done is a day.
        self.day_before_done = False

    def command(self, words):
        word = words[0]
        args = words[1:]
        check_fields(word, args)
        if word == "undo":
            self.undo()
        elif word == "redo":
            self.redo()
        elif word == "log":
            self.log()
        elif word in CHANGING_COMMANDS:
            before = save_state(self.library)
            self.library.command(word, args)
            self.undone.clear()
            if word == "day":
                self.done.clear()
                self.day_before_done = True
            else:
                self.add_done(" ".join(words), before)
        else:
            self.library.command(word, args)

    def add_done(self, text, before):
        self.done.append((text, before))
        if len(self.done) > MOST_UNDO:
            del self.done[0]
            self.day_before_done = False

    def undo(self):
        if len(self.done) == 0:
            if self.day_before_done:
                raise Failure("the day cannot go back")
            raise Failure("nothing to undo")
        text, before = self.done.pop()
        self.undone.append((text, save_state(self.library)))
        restore_state(before)
        print(f"undone: {text}")

    def redo(self):
        if len(self.undone) == 0:
            raise Failure("nothing to redo")
        text, after = self.undone.pop()
        self.add_done(text, save_state(self.library))
        restore_state(after)
        print(f"done again: {text}")

    def log(self):
        for i, (text, _) in enumerate(reversed(self.done), 1):
            print(f"{i}. {text}")
        if len(self.done) == 0:
            print("nothing to undo")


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
