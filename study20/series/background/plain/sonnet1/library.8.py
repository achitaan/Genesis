"""Keep the books, members and loans of a library that lends books."""

import sys
from collections import deque
from copy import deepcopy
from fractions import Fraction
from typing import NamedTuple

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
ADVICE_LENGTH = 3
PAYMENT_DAYS = 30  # after so many days an open item stops all lending
UNDO_DEPTH = 20
# A return that is late by more open days than this blocks the member, as a
# lost book does, for so many days.
LATE_DAYS_ALLOWED = 10
AUTOMATIC_BLOCK_DAYS = 14
ALL_KINDS = ""  # what a block is for if it is not for one kind

# What the table "report members" counts, in the order of its columns; for the
# ones with money it adds up the amounts.
MEMBER_COLUMNS = ["lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
MONEY_COLUMNS = ["fees", "paid", "waived"]
REPORT_SUBJECTS = ["members", "authors"]
DAY_STYLES = ["weeks", "numbers"]  # the words for "dates"
LARGEST_DAY = 9999  # of a day in the input
MOST_AUTHORS = 5

# The fields of every command. "..." after the last one means one or more,
# and a field in brackets may be left out.
FORMS = {
    "kind": "NAME DAYS TIMES FEE",
    "group": "NAME MOST PERCENT LIMIT",
    "book": "NAME KIND AUTHORS PRICE COUNT WORD ...",
    "copies": "BOOK COUNT",
    "remove": "BOOK COPY",
    "member": "NAME GROUP",
    "weekday": "WEEKDAY STATE",
    "holiday": "DAY",
    "dates": "STYLE",
    "calendar": "N",
    "day": "DAY",
    "lend": "MEMBER BOOK",
    "return": "MEMBER BOOK",
    "extend": "MEMBER BOOK",
    "lost": "MEMBER BOOK",
    "reserve": "MEMBER BOOK",
    "cancel": "MEMBER BOOK",
    "pay": "MEMBER PAYMENT [BOOK]",
    "waive": "MEMBER BOOK",
    "bill": "MEMBER",
    "block": "MEMBER DAYS [KIND]",
    "unblock": "MEMBER [KIND]",
    "blocked": "",
    "credit": "BOOK AUTHOR",
    "author": "AUTHOR",
    "look": "BOOK",
    "account": "MEMBER",
    "history": "MEMBER",
    "find": "WORD ...",
    "advise": "MEMBER",
    "trail": "MEMBER MEMBER",
    "late": "",
    "shelf": "",
    "popular": "N",
    "authors": "",
    "kinds": "",
    "money": "",
    "rates": "",
    "report": "SUBJECT DAY DAY",
    "undo": "",
    "redo": "",
    "log": "",
}

# These can be taken back and done again.
CHANGING_COMMANDS = [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday", "day", "lend",
    "return", "extend", "lost", "reserve", "cancel", "pay", "block", "unblock", "credit", "waive",
    "dates",
]

NAME_FIELDS = ["NAME", "KIND", "GROUP", "BOOK", "MEMBER", "AUTHOR"]

NUMBER_FIELDS = {
    "DAYS": (1, 365),
    "TIMES": (0, 9),
    "MOST": (1, 99),
    "PERCENT": (0, 100),
    "COUNT": (1, 99),
    "COPY": (1, 9999),
    "WEEKDAY": (1, 7),
    "N": (1, 99),
}

# The smallest amount for every field with money, in hundredths.
AMOUNT_FIELDS = {"LIMIT": 0, "PRICE": 1, "PAYMENT": 1}
LARGEST_AMOUNT = 999999
LARGEST_DIVISOR = 99  # of a fee written AMOUNT/N

# Money is counted in hundredths. Fees, and so all sums with them, can have
# fractions of a hundredth, which are kept exactly.
Amount = int | Fraction

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive"]

# A member who is blocked for the book cannot do these.
BORROWER_COMMANDS = ["lend", "reserve"]

ON_SHELF = "shelf"
LENT = "lent"
HELD = "held"


class CommandError(Exception):
    """A command cannot be done; the message says why."""


# ---------------------------------------------------------------- fields


def is_number(field: str) -> bool:
    return field.isdigit()


def in_range(field: str, low: int, high: int) -> bool:
    if not is_number(field):
        return False
    digits = field.lstrip("0")
    return len(digits) <= 9 and low <= int(field) <= high


def is_name(field: str) -> bool:
    if not field or len(field) > NAME_LENGTH or not "a" <= field[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" or c == "-" for c in field)


def parse_amount(field: str) -> int:
    """Return the amount in hundredths, or -1 if the field is not one."""
    whole = field
    cents = "00"
    if "." in field:
        point = field.index(".")
        whole = field[:point]
        cents = field[point + 1:]
    if not in_range(whole, 0, 9999) or len(cents) != 2 or not is_number(cents):
        return -1
    return int(whole) * 100 + int(cents)


def parse_fee(field: str) -> Fraction | None:
    """Return the fee for a day, AMOUNT or AMOUNT/N, or None if it is not one."""
    amount, slash, divisor = field.partition("/")
    cents = parse_amount(amount)
    if not 0 <= cents <= LARGEST_AMOUNT:
        return None
    if not slash:
        return Fraction(cents)
    if not in_range(divisor, 1, LARGEST_DIVISOR):
        return None
    return Fraction(cents, int(divisor))


def parse_day(field: str) -> int | None:
    """Return the day, a number or wWEEK.WEEKDAY, or None if it is not one."""
    if not field.startswith("w"):
        return int(field) if in_range(field, 1, LARGEST_DAY) else None
    week, _, weekday = field[1:].partition(".")
    if not in_range(week, 1, LARGEST_DAY) or not in_range(weekday, 1, WEEK):
        return None
    day = (int(week) - 1) * WEEK + int(weekday)
    return day if day <= LARGEST_DAY else None


def format_exact_amount(amount: Amount) -> str:
    """Write an amount; a part of a hundredth follows as a fraction after "+"."""
    rest = amount % 1
    if not rest:
        return format_amount(amount)
    return f"{format_amount(amount)}+{rest.numerator}/{rest.denominator}"


def format_amount(amount: Amount) -> str:
    """Write an amount rounded down to whole hundredths."""
    cents = amount // 1
    return f"{cents // 100}.{cents % 100:02d}"


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "AUTHORS":
        names = field.split("+")
        return len(names) <= MOST_AUTHORS and all(is_name(name) for name in names)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort in AMOUNT_FIELDS:
        return AMOUNT_FIELDS[sort] <= parse_amount(field) <= LARGEST_AMOUNT
    if sort == "FEE":
        return parse_fee(field) is not None
    if sort == "DAY":
        return parse_day(field) is not None
    if sort == "STYLE":
        return field in DAY_STYLES
    if sort == "SUBJECT":
        return field in REPORT_SUBJECTS
    if sort == "STATE":
        return field == "open" or field == "closed"
    return True


def format_authors(authors: list[str]) -> str:
    """Write authors as "a", "a and b" or "a, b and c"."""
    if len(authors) == 1:
        return authors[0]
    return ", ".join(authors[:-1]) + " and " + authors[-1]


def check_form(form: list[str], args: list[str]) -> list[str]:
    """Check the number of the fields and then every single one.

    Return what the fields are, without brackets and "...".
    """
    repeated = bool(form) and form[-1] == "..."
    sorts = [sort.strip("[]") for sort in form if sort != "..."]
    needed = len([sort for sort in form if sort != "..." and not sort.startswith("[")])
    if len(args) < needed or (len(args) > len(sorts) and not repeated):
        raise CommandError("wrong number of fields")
    for sort, arg in zip(sorts, args):
        if not field_is_right(sort, arg):
            raise CommandError(f"bad field {arg}")
    return sorts


# ---------------------------------------------------------------- calendar


class Calendar:
    """Knows the present day and on which days the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.in_weeks = False  # how days are printed
        self.open_weekdays = [True] * WEEK
        self.holidays: set[int] = set()

    def format_day(self, day: int) -> str:
        if not self.in_weeks:
            return str(day)
        week, rest = divmod(day - 1, WEEK)
        return f"w{week + 1}.{rest + 1}"

    def format_days(self, days: list[int]) -> str:
        """Write days in order, with those that follow each other as FIRST-LAST."""
        parts: list[str] = []
        start = 0
        for i in range(len(days)):
            if i + 1 < len(days) and days[i + 1] == days[i] + 1:
                continue
            if start == i:
                parts.append(self.format_day(days[i]))
            else:
                parts.append(f"{self.format_day(days[start])}-{self.format_day(days[i])}")
            start = i + 1
        return ", ".join(parts)

    def weekday_is_open(self, day: int) -> bool:
        return self.open_weekdays[(day - 1) % WEEK]

    def is_open(self, day: int) -> bool:
        return self.weekday_is_open(day) and day not in self.holidays

    def set_weekday(self, number: int, is_open: bool) -> None:
        if not is_open:
            others = [i for i in range(WEEK) if self.open_weekdays[i] and i != number - 1]
            if not others:
                raise CommandError("no weekday would be open")
        self.open_weekdays[number - 1] = is_open

    def first_open(self, day: int) -> int:
        """Return this day, or the first open one after it."""
        while not self.is_open(day):
            day += 1
        return day

    def next_open_days(self, day: int, count: int) -> list[int]:
        """Return so many open days, beginning with this day."""
        days: list[int] = []
        while len(days) < count:
            day = self.first_open(day)
            days.append(day)
            day += 1
        return days

    def count_open(self, first: int, last: int) -> int:
        """Count the open days from the first to the last one."""
        if last < first:
            return 0
        weeks = (last - first + 1) // WEEK
        count = weeks * self.open_weekdays.count(True)
        for day in range(first + weeks * WEEK, last + 1):
            if self.weekday_is_open(day):
                count += 1
        for day in self.holidays:
            if first <= day <= last and self.weekday_is_open(day):
                count -= 1
        return count


# ---------------------------------------------------------------- records


class Kind:
    def __init__(self, days: int, times: int, fee: Fraction) -> None:
        self.days = days
        self.times = times
        self.fee = fee


class Group:
    def __init__(self, most: int, percent: int, limit: int) -> None:
        self.most = most
        self.percent = percent
        self.limit = limit


class Copy:
    """One copy of a book; member and until are for lent and held ones."""

    def __init__(self, number: int) -> None:
        self.number = number
        self.state = ON_SHELF
        self.member = ""
        self.until = 0


class Book:
    def __init__(self, name: str, kind: str, authors: list[str], price: int, title: str) -> None:
        self.name = name
        self.kind = kind
        self.authors = authors
        self.price = price
        self.title = title
        self.copies: list[Copy] = []
        self.next_number = 1
        self.waiting: list[str] = []
        self.loans = 0
        self.ended_loans = 0
        self.ended_days = 0

    def add_copy(self) -> Copy:
        copy = Copy(self.next_number)
        self.next_number += 1
        self.copies.append(copy)
        return copy

    def count(self, state: str) -> int:
        return len([copy for copy in self.copies if copy.state == state])

    def first_on_shelf(self) -> Copy | None:
        for copy in self.copies:
            if copy.state == ON_SHELF:
                return copy
        return None

    def held_for(self, member: str) -> Copy | None:
        for copy in self.copies:
            if copy.state == HELD and copy.member == member:
                return copy
        return None

    def description(self) -> str:
        return f"{self.name}: {self.title}, by {format_authors(self.authors)}"

    def fits(self, word: str) -> bool:
        """Tell if a word of a search fits the title or an author."""
        wanted = word.lower()
        for own in self.title.lower().split() + self.authors:
            if own == wanted:
                return True
            if wanted.endswith("*") and own.startswith(wanted[:-1]):
                return True
        return False


class Loan:
    def __init__(self, member: str, book: Book, copy: Copy, start: int) -> None:
        self.member = member
        self.book = book
        self.copy = copy
        self.start = start
        self.extended = 0

    def due(self) -> int:
        return self.copy.until


class Item:
    """A fee of which something is left to pay."""

    def __init__(self, day: int, book: str, amount: Amount) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Entry(NamedTuple):
    """A line of a history; its days are written when it is printed."""

    day: int
    text: str
    until: int | None  # the day that ends the line with "until day", if any


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.items: list[Item] = []  # open ones, in the order they began
        self.fees = 0
        self.paid = 0
        self.waived = 0
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Entry] = []
        # The blocks that are not over: the last day for each kind or ALL_KINDS.
        self.blocks: dict[str, int] = {}

    def debts(self) -> Amount:
        return sum(item.left for item in self.items)

    def items_for(self, book: str) -> list[Item]:
        return [item for item in self.items if item.book == book]

    def owed_for(self, book: str) -> Amount:
        return sum(item.left for item in self.items_for(book))

    def blocks_in_order(self) -> list[tuple[str, int]]:
        """Return the blocks, the one for all kinds first, then by kind."""
        return sorted(self.blocks.items())


class Event(NamedTuple):
    """Something that happened, as far as the reports tell about it."""

    day: int
    what: str  # one of MEMBER_COLUMNS
    member: str
    book: str  # empty if it was not about one book
    amount: Amount  # 0 if there is no money in it


class Totals:
    """The sums for one line of the tables authors and kinds."""

    def __init__(self) -> None:
        self.books = 0
        self.copies = 0
        self.loans = 0
        self.ended_loans = 0
        self.ended_days = 0

    def add(self, book: Book) -> None:
        self.books += 1
        self.copies += len(book.copies)
        self.loans += book.loans
        self.ended_loans += book.ended_loans
        self.ended_days += book.ended_days

    def mean(self) -> str:
        if self.ended_loans == 0:
            return "-"
        tenths = self.ended_days * 10 // self.ended_loans
        return f"{tenths // 10}.{tenths % 10}"


def for_kind(kind: str) -> str:
    """Return the words that say what a block is for."""
    return "" if kind == ALL_KINDS else f" for {kind}"


def format_table(rows: list[list[str]], names: int) -> list[str]:
    """Lay out rows; the first columns, as many as names, are left-aligned."""
    widths = [max(len(row[i]) for row in rows) for i in range(len(rows[0]))]
    lines: list[str] = []
    for row in rows:
        cells: list[str] = []
        for i in range(len(row)):
            if i < names:
                cells.append(row[i].ljust(widths[i]))
            else:
                cells.append(row[i].rjust(widths[i]))
        lines.append(" ".join(cells))
    return lines


# ---------------------------------------------------------------- journal


class Journal:
    """Remembers the changing commands to take them back and do them again.

    A command is kept as its words. For those that can be taken back there
    are also the records as they were directly before. A day that has begun
    cannot be taken back, so nothing up to the last command day is kept.
    """

    def __init__(self) -> None:
        self.done: deque[tuple[list[str], tuple]] = deque(maxlen=UNDO_DEPTH)
        self.undone: list[list[str]] = []  # the last one taken back is at the end
        # The changing commands after the last day that are not taken back,
        # also the ones too old to be kept; None if there was no day.
        self.since_day: int | None = None

    def record(self, words: list[str], before: tuple) -> None:
        """Keep a new command; what was taken back before is forgotten."""
        self.undone.clear()
        if words[0] == "day":
            self.done.clear()
            self.since_day = 0
        else:
            self.keep(words, before)

    def keep(self, words: list[str], before: tuple) -> None:
        self.done.append((words, before))
        if self.since_day is not None:
            self.since_day += 1

    def take_back(self) -> tuple[list[str], tuple]:
        if self.since_day == 0:
            raise CommandError("the day cannot go back")
        if not self.done:
            raise CommandError("nothing to undo")
        words, before = self.done.pop()
        self.undone.append(words)
        if self.since_day is not None:
            self.since_day -= 1
        return words, before

    def next_again(self) -> list[str]:
        if not self.undone:
            raise CommandError("nothing to redo")
        return self.undone[-1]

    def done_again(self, before: tuple) -> None:
        self.keep(self.undone.pop(), before)

    def commands(self) -> list[str]:
        """Return what can be taken back, the last command first."""
        return [" ".join(words) for words, _ in reversed(self.done)]


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.events: list[Event] = []
        self.output: list[str] = []
        self.prefix = ""
        self.journal = Journal()

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    def day_words(self, day: int) -> str:
        """Return "day" and the day, as it is printed now."""
        return f"day {self.calendar.format_day(day)}"

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        if words[0] not in CHANGING_COMMANDS:
            self.perform(words)
            return
        before = self.save()
        self.perform(words)
        self.journal.record(words, before)

    def perform(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = check_form(FORMS[command].split(), args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            raise CommandError(f"closed on {self.day_words(self.calendar.today)}")
        if command == "book" and args[0] in self.books:
            raise CommandError(f"book {args[0]} is there already")
        if command == "book":
            self.check_authors(args[2].split("+"))
        self.check_references(sorts, args)
        if command in BORROWER_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]])

        if command == "kind":
            self.kinds[args[0]] = Kind(int(args[1]), int(args[2]), parse_fee(args[3]))
        elif command == "group":
            self.groups[args[0]] = Group(int(args[1]), int(args[2]), parse_amount(args[3]))
        elif command == "book":
            self.add_book(args)
        elif command == "copies":
            self.add_copies(self.books[args[0]], int(args[1]))
        elif command == "remove":
            self.remove_copy(self.books[args[0]], int(args[1]))
        elif command == "member":
            self.set_member(args[0], args[1])
        elif command == "weekday":
            self.calendar.set_weekday(int(args[0]), args[1] == "open")
        elif command == "dates":
            self.calendar.in_weeks = args[0] == "weeks"
        elif command == "holiday":
            self.add_holiday(parse_day(args[0]))
        elif command == "calendar":
            days = self.calendar.next_open_days(self.calendar.today, int(args[0]))
            self.say("open: " + self.calendar.format_days(days))
        elif command == "day":
            self.go_to_day(parse_day(args[0]))
        elif command == "lend":
            self.lend(self.members[args[0]], self.books[args[1]])
        elif command == "return":
            self.take_back(self.find_loan(args[0], args[1]))
        elif command == "extend":
            self.extend(self.find_loan(args[0], args[1]))
        elif command == "lost":
            self.lose(self.find_loan(args[0], args[1]))
        elif command == "reserve":
            self.reserve(self.members[args[0]], self.books[args[1]])
        elif command == "cancel":
            self.cancel(args[0], self.books[args[1]])
        elif command == "pay":
            book = self.books[args[2]] if len(args) > 2 else None
            self.pay(self.members[args[0]], parse_amount(args[1]), book)
        elif command == "waive":
            self.waive(self.members[args[0]], self.books[args[1]])
        elif command == "bill":
            self.bill(self.members[args[0]])
        elif command == "block":
            kind = args[2] if len(args) > 2 else ALL_KINDS
            self.block(self.members[args[0]], int(args[1]), kind)
        elif command == "unblock":
            if len(args) > 1:
                self.unblock_kind(self.members[args[0]], args[1])
            else:
                self.unblock(self.members[args[0]])
        elif command == "blocked":
            self.blocked_table()
        elif command == "credit":
            self.credit(self.books[args[0]], args[1])
        elif command == "author":
            self.show_author(args[0])
        elif command == "look":
            self.look(self.books[args[0]])
        elif command == "account":
            self.account(self.members[args[0]])
        elif command == "history":
            self.show_history(self.members[args[0]])
        elif command == "find":
            self.find(args)
        elif command == "advise":
            self.advise(self.members[args[0]])
        elif command == "trail":
            self.trail(args[0], args[1])
        elif command == "late":
            self.late_table()
        elif command == "shelf":
            self.shelf_table()
        elif command == "popular":
            self.popular(int(args[0]))
        elif command == "authors":
            self.totals_table("author")
        elif command == "kinds":
            self.totals_table("kind")
        elif command == "money":
            self.money_table()
        elif command == "rates":
            self.rates_table()
        elif command == "report":
            self.report(args[0], parse_day(args[1]), parse_day(args[2]))
        elif command == "undo":
            self.undo()
        elif command == "redo":
            self.redo()
        elif command == "log":
            self.show_log()

    def check_references(self, sorts: list[str], args: list[str]) -> None:
        """Check that all things named in the fields are there."""
        for sort, name in zip(sorts, args):
            if sort == "KIND" and name not in self.kinds:
                raise CommandError(f"no kind {name}")
            if sort == "GROUP" and name not in self.groups:
                raise CommandError(f"no group {name}")
            if sort == "MEMBER" and name not in self.members:
                raise CommandError(f"no member {name}")
            if sort == "BOOK" and name not in self.books:
                raise CommandError(f"no book {name}")

    def books_by_name(self) -> list[Book]:
        return [self.books[name] for name in sorted(self.books)]

    def check_authors(self, authors: list[str]) -> None:
        for i, author in enumerate(authors):
            if author in authors[:i]:
                raise CommandError(f"author {author} is there twice")

    # ------------------------------------------------------------ mistakes

    def save(self) -> tuple:
        """Return a copy of all records; the output is not one of them."""
        return deepcopy((self.calendar, self.kinds, self.groups, self.books, self.members,
                         self.events))

    def restore(self, records: tuple) -> None:
        (self.calendar, self.kinds, self.groups, self.books, self.members,
         self.events) = records

    def undo(self) -> None:
        words, before = self.journal.take_back()
        self.restore(before)
        self.say(f"undone: {' '.join(words)}")

    def redo(self) -> None:
        words = self.journal.next_again()
        before = self.save()
        printed = len(self.output)
        self.perform(words)
        del self.output[printed:]  # only the line below is printed
        self.journal.done_again(before)
        self.say(f"done again: {' '.join(words)}")

    def show_log(self) -> None:
        commands = self.journal.commands()
        if not commands:
            self.say("nothing to undo")
        for number, command in enumerate(commands, 1):
            self.say(f"{number}. {command}")

    # ------------------------------------------------------------ the stock

    def add_book(self, args: list[str]) -> None:
        title = " ".join(args[5:])
        book = Book(args[0], args[1], args[2].split("+"), parse_amount(args[3]), title)
        self.books[book.name] = book
        self.add_copies(book, int(args[4]))

    def add_copies(self, book: Book, count: int) -> None:
        for _ in range(count):
            self.free_copy(book, book.add_copy())

    def remove_copy(self, book: Book, number: int) -> None:
        for copy in book.copies:
            if copy.number == number:
                if copy.state != ON_SHELF:
                    raise CommandError(f"copy {number} is not on the shelf")
                book.copies.remove(copy)
                return
        raise CommandError(f"no copy {number} of {book.name}")

    def credit(self, book: Book, author: str) -> None:
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {MOST_AUTHORS} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {format_authors(book.authors)}")

    def free_copy(self, book: Book, copy: Copy) -> None:
        """Hold a copy for the first one who waits, or put it on the shelf."""
        if not book.waiting:
            copy.state = ON_SHELF
            copy.member = ""
            copy.until = 0
            return
        copy.state = HELD
        copy.member = book.waiting.pop(0)
        copy.until = self.calendar.next_open_days(self.calendar.today + 1, HOLD_DAYS)[-1]
        self.say(f"copy {copy.number} of {book.name} held for {copy.member} until {self.day_words(copy.until)}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int | None = None) -> None:
        member.history.append(Entry(self.calendar.today, text, until))

    def record(self, what: str, member: Member, book: str = "", amount: Amount = 0) -> None:
        self.events.append(Event(self.calendar.today, what, member.name, book, amount))

    def charge(self, member: Member, book: Book, fee: Amount) -> None:
        if fee > 0:
            member.items.append(Item(self.calendar.today, book.name, fee))
            member.fees += fee
            self.record("fees", member, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def pay(self, member: Member, amount: int, book: Book | None) -> None:
        """Pay the oldest items first, of all of them or of those for a book."""
        items = member.items if book is None else member.items_for(book.name)
        ending = "" if book is None else f" for {book.name}"
        owed = sum(item.left for item in items)
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{ending}")
        rest = amount
        for item in items:
            part = min(rest, item.left)
            item.left -= part
            rest -= part
        member.items = [item for item in member.items if item.left > 0]
        member.paid += amount
        self.record("paid", member, amount=amount)
        self.note(member, f"paid {format_amount(amount)}{ending}")
        self.forgive_rest(member)
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def forgive_rest(self, member: Member) -> None:
        """Waive debts that are too small to be paid, less than a hundredth."""
        rest = member.debts()
        if 0 < rest < 1:
            self.add_waived(member, rest)
            member.items = []

    def add_waived(self, member: Member, amount: Amount) -> None:
        member.waived += amount
        self.record("waived", member, amount=amount)

    def waive(self, member: Member, book: Book) -> None:
        amount = member.owed_for(book.name)
        if amount == 0:
            raise CommandError(f"{member.name} owes nothing for {book.name}")
        member.items = [item for item in member.items if item.book != book.name]
        self.add_waived(member, amount)
        self.note(member, f"waived {format_amount(amount)} for {book.name}")
        self.say(f"{format_amount(amount)} waived")

    def bill(self, member: Member) -> None:
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            line = f"{self.day_words(item.day)}: {format_exact_amount(item.amount)} for {item.book}"
            if item.left < item.amount:
                line += f", {format_exact_amount(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact_amount(member.debts())}")

    # ------------------------------------------------------------ days

    def add_holiday(self, day: int) -> None:
        if day < self.calendar.today:
            raise CommandError(f"{self.day_words(day)} is over")
        self.calendar.holidays.add(day)

    def go_to_day(self, day: int) -> None:
        if day <= self.calendar.today:
            raise CommandError(f"{self.day_words(day)} is over")
        while self.calendar.today < day:
            self.calendar.today += 1
            self.prefix = f"{self.day_words(self.calendar.today)}: "
            self.begin_day()
        self.prefix = ""

    def begin_day(self) -> None:
        yesterday = self.calendar.today - 1
        for book in self.books_by_name():
            for copy in book.copies:
                if copy.state == HELD and copy.until == yesterday:
                    self.say(f"{copy.member} did not come for {book.name}")
                    self.free_copy(book, copy)
        for name in sorted(self.members):
            loans = self.members[name].loans
            for title in sorted(loans):
                if loans[title].due() == yesterday:
                    self.say(f"{title} of {name} is late")
        for name in sorted(self.members):
            self.end_blocks(self.members[name], yesterday)

    # ------------------------------------------------------------ blocks

    def check_not_blocked(self, member: Member, book: Book) -> None:
        for kind in (ALL_KINDS, book.kind):
            if kind in member.blocks:
                raise CommandError(f"{member.name} is blocked{for_kind(kind)}"
                                   f" until {self.day_words(member.blocks[kind])}")

    def block(self, member: Member, days: int, kind: str) -> None:
        until = max(member.blocks.get(kind, 0), self.calendar.today + days)
        member.blocks[kind] = until
        self.record("blocks", member)
        text = f"blocked{for_kind(kind)}"
        self.note(member, text, until)
        self.say(f"{text} until {self.day_words(until)}")

    def unblock(self, member: Member) -> None:
        if not member.blocks:
            raise CommandError(f"{member.name} is not blocked")
        member.blocks.clear()
        self.note(member, "unblocked")

    def unblock_kind(self, member: Member, kind: str) -> None:
        if kind not in member.blocks:
            raise CommandError(f"{member.name} is not blocked for {kind}")
        del member.blocks[kind]
        self.note(member, f"unblocked for {kind}")

    def end_blocks(self, member: Member, last_day: int) -> None:
        """End the blocks that had this as their last day."""
        for kind, until in member.blocks_in_order():
            if until == last_day:
                del member.blocks[kind]
                self.say(f"{member.name} is not blocked{for_kind(kind)} any more")

    # ------------------------------------------------------------ loans

    def find_loan(self, member: str, book: str) -> Loan:
        loans = self.members[member].loans
        if book not in loans:
            raise CommandError(f"{member} does not have {book}")
        return loans[book]

    def is_late(self, loan: Loan) -> bool:
        return loan.due() < self.calendar.today

    def late_days(self, loan: Loan) -> int:
        """Count the open days after the last day of the loan up to today."""
        return self.calendar.count_open(loan.due() + 1, self.calendar.today)

    def late_fee(self, loan: Loan) -> Amount:
        fee = self.kinds[loan.book.kind].fee
        percent = self.groups[self.members[loan.member].group].percent
        return min(self.late_days(loan) * fee * percent / 100, loan.book.price)

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts() > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        self.check_no_old_item(member)
        if any(self.is_late(loan) for loan in member.loans.values()):
            raise CommandError(f"{member.name} has late books")
        if len(member.loans) >= group.most:
            raise CommandError(f"{member.name} has {len(member.loans)} books")
        copy = book.held_for(member.name)
        if copy is None:
            copy = book.first_on_shelf()
        if copy is None:
            raise CommandError(f"no copy of {book.name} is free")
        copy.state = LENT
        copy.member = member.name
        copy.until = self.last_day(book)
        member.loans[book.name] = Loan(member.name, book, copy, self.calendar.today)
        member.borrowed.add(book.name)
        book.loans += 1
        self.record("lent", member, book.name)
        self.note(member, f"lent {book.name}", copy.until)
        self.say(f"copy {copy.number} until {self.day_words(copy.until)}")

    def check_no_old_item(self, member: Member) -> None:
        if member.items and member.items[0].day + PAYMENT_DAYS < self.calendar.today:
            oldest = member.items[0]
            raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                               f" since {self.day_words(oldest.day)}")

    def end_loan(self, loan: Loan) -> None:
        del self.members[loan.member].loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.calendar.today - loan.start

    def take_back(self, loan: Loan) -> None:
        member = self.members[loan.member]
        days = self.late_days(loan)
        fee = self.late_fee(loan)
        self.end_loan(loan)
        self.record("returned", member, loan.book.name)
        self.note(member, f"returned {loan.book.name}")
        self.charge(member, loan.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_DAYS_ALLOWED:
            self.block(member, AUTOMATIC_BLOCK_DAYS, loan.book.kind)
        self.free_copy(loan.book, loan.copy)

    def extend(self, loan: Loan) -> None:
        book = loan.book
        if self.is_late(loan):
            raise CommandError(f"{book.name} is late")
        if book.waiting:
            raise CommandError(f"{len(book.waiting)} members wait for {book.name}")
        if loan.extended >= self.kinds[book.kind].times:
            raise CommandError(f"extended {loan.extended} times already")
        day = self.last_day(book)
        if day <= loan.due():
            raise CommandError(f"{self.day_words(day)} is not later")
        loan.copy.until = day
        loan.extended += 1
        self.note(self.members[loan.member], f"extended {book.name}", day)
        self.say(f"until {self.day_words(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.record("lost", member, loan.book.name)
        self.note(member, f"lost {loan.book.name}")
        self.charge(member, loan.book, loan.book.price)
        self.say(f"fee {format_amount(loan.book.price)}")
        self.block(member, AUTOMATIC_BLOCK_DAYS, loan.book.kind)

    # ------------------------------------------------------------ reservations

    def reserve(self, member: Member, book: Book) -> None:
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.name in book.waiting or book.held_for(member.name) is not None:
            raise CommandError(f"{member.name} has reserved {book.name} already")
        if book.first_on_shelf() is not None:
            raise CommandError(f"a copy of {book.name} is free")
        book.waiting.append(member.name)
        self.say(f"place {len(book.waiting)}")

    def cancel(self, member: str, book: Book) -> None:
        if member in book.waiting:
            book.waiting.remove(member)
            return
        copy = book.held_for(member)
        if copy is None:
            raise CommandError(f"{member} has not reserved {book.name}")
        self.free_copy(book, copy)

    # ------------------------------------------------------------ questions

    def look(self, book: Book) -> None:
        self.say(f"{book.description()}, {book.kind}, {format_amount(book.price)}")
        for copy in book.copies:
            if copy.state == ON_SHELF:
                self.say(f"copy {copy.number}: on the shelf")
            else:
                state = "lent to" if copy.state == LENT else "held for"
                late = copy.state == LENT and copy.until < self.calendar.today
                ending = ", late" if late else ""
                self.say(f"copy {copy.number}: {state} {copy.member}"
                         f" until {self.day_words(copy.until)}{ending}")
        if book.waiting:
            self.say("waiting: " + ", ".join(book.waiting))
        self.say(f"lent {book.loans} times")

    def account(self, member: Member) -> None:
        line = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind, until in member.blocks_in_order():
            line += f", blocked{for_kind(kind)} until {self.day_words(until)}"
        self.say(line)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            line = f"{loan.book.name} copy {loan.copy.number} until {self.day_words(loan.due())}"
            if loan.extended > 0:
                line += f", extended {loan.extended} times"
            if self.is_late(loan):
                fee = format_amount(self.late_fee(loan))
                line += f", late by {self.late_days(loan)} days, fee {fee}"
            self.say(line)
        for book in self.books_by_name():
            copy = book.held_for(member.name)
            if copy is not None:
                self.say(f"{book.name} is held until {self.day_words(copy.until)}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_history(self, member: Member) -> None:
        if not member.history:
            self.say("no history")
        for entry in member.history:
            ending = "" if entry.until is None else f" until {self.day_words(entry.until)}"
            self.say(f"{self.day_words(entry.day)}: {entry.text}{ending}")

    def find(self, words: list[str]) -> None:
        found = False
        for book in self.books_by_name():
            if all(book.fits(word) for word in words):
                found = True
                self.say(f"{book.description()}, {book.count(ON_SHELF)}"
                         f" of {len(book.copies)} on the shelf")
        if not found:
            self.say("nothing found")

    def show_author(self, author: str) -> None:
        books = [book for book in self.books_by_name() if author in book.authors]
        if not books:
            raise CommandError(f"no author {author}")
        for book in books:
            line = f"{book.name}: {book.title}"
            others = [other for other in book.authors if other != author]
            if others:
                line += f", with {format_authors(others)}"
            self.say(line)
        self.say(f"{len(books)} books, lent {sum(book.loans for book in books)} times")

    def advise(self, member: Member) -> None:
        points: dict[str, int] = {}
        for other in self.members.values():
            if other.name == member.name:
                continue
            common = len(member.borrowed & other.borrowed)
            if common == 0:
                continue
            for book in other.borrowed:
                if book not in member.borrowed:
                    points[book] = points.get(book, 0) + common
        self.add_author_points(member, points)
        ranking = sorted(points, key=lambda book: (-points[book], book))
        for book in ranking[:ADVICE_LENGTH]:
            self.say(f"{book}: {points[book]}")
        if not ranking:
            self.say("no advice")

    def add_author_points(self, member: Member, points: dict[str, int]) -> None:
        """Give a point for every author of a new book whom the member knows."""
        known = {author for name in member.borrowed for author in self.books[name].authors}
        for book in self.books.values():
            common = len(known.intersection(book.authors))
            if common > 0 and book.name not in member.borrowed:
                points[book.name] = points.get(book.name, 0) + common

    def trail(self, first: str, last: str) -> None:
        borrowers: dict[str, list[str]] = {}
        for name in sorted(self.members):
            for book in self.members[name].borrowed:
                borrowers.setdefault(book, []).append(name)
        chains = {first: first}
        queue = [first]
        for name in queue:
            if last in chains:
                break
            for book in sorted(self.members[name].borrowed):
                for other in borrowers[book]:
                    if other not in chains:
                        chains[other] = f"{chains[name]} > {book} > {other}"
                        queue.append(other)
        self.say(chains.get(last, "no trail"))

    def popular(self, places: int) -> None:
        lent = [book for book in self.books_by_name() if book.loans > 0]
        lent.sort(key=lambda book: -book.loans)
        if not lent:
            self.say("no loans")
        place = 1
        for i in range(len(lent)):
            if i > 0 and lent[i].loans < lent[i - 1].loans:
                place = i + 1
            if place > places:
                break
            self.say(f"{place}. {lent[i].name}, {lent[i].loans} loans")

    # ------------------------------------------------------------ reports

    def report(self, subject: str, first: int, last: int) -> None:
        if last < first:
            raise CommandError(f"{self.day_words(last)} is before {self.day_words(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.member_report(events)
        else:
            self.author_report(events)

    def member_report(self, events: list[Event]) -> None:
        sums: dict[str, dict[str, Amount]] = {}
        total: dict[str, Amount] = dict.fromkeys(MEMBER_COLUMNS, 0)
        for event in events:
            line = sums.setdefault(event.member, dict.fromkeys(MEMBER_COLUMNS, 0))
            value = event.amount if event.what in MONEY_COLUMNS else 1
            line[event.what] += value
            total[event.what] += value
        if not sums:
            self.say("nothing happened")
            return
        rows = [["member"] + MEMBER_COLUMNS]
        for name, line in sorted(sums.items()) + [("total", total)]:
            rows.append([name] + [format_amount(line[column]) if column in MONEY_COLUMNS
                                  else str(line[column]) for column in MEMBER_COLUMNS])
        self.print_table(rows, 1)

    def author_report(self, events: list[Event]) -> None:
        """Report the loans that began and the fees, by the present authors."""
        loans: dict[str, int] = {}
        fees: dict[str, Amount] = {}
        total_loans = 0
        total_fees: Amount = 0
        for event in events:
            if event.what not in ("lent", "fees"):
                continue
            authors = self.books[event.book].authors
            for author in authors:
                loans.setdefault(author, 0)
                fees.setdefault(author, 0)
                if event.what == "lent":
                    loans[author] += 1
                else:
                    fees[author] += Fraction(event.amount) / len(authors)
            if event.what == "lent":
                total_loans += 1
            else:
                total_fees += event.amount
        if not loans:
            self.say("nothing happened")
            return
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans):
            rows.append([author, str(loans[author]), format_amount(fees[author])])
        rows.append(["total", str(total_loans), format_amount(total_fees)])
        self.print_table(rows, 1)

    # ------------------------------------------------------------ tables

    def print_table(self, rows: list[list[str]], names: int) -> None:
        for line in format_table(rows, names):
            self.say(line)

    def late_table(self) -> None:
        loans: list[Loan] = []
        for member in self.members.values():
            loans.extend(loan for loan in member.loans.values() if self.is_late(loan))
        if not loans:
            self.say("nothing late")
            return
        loans.sort(key=lambda loan: (loan.due(), loan.member, loan.book.name))
        rows = [["member", "book", "due", "days", "fee"]]
        total_days = 0
        total_fee = 0
        for loan in loans:
            days = self.late_days(loan)
            fee = self.late_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member, loan.book.name, self.calendar.format_day(loan.due()), str(days), format_amount(fee)])
        rows.append(["total", "", "", str(total_days), format_amount(total_fee)])
        self.print_table(rows, 2)

    def blocked_table(self) -> None:
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind, until in member.blocks_in_order():
                rows.append([name, "-" if kind == ALL_KINDS else kind, self.calendar.format_day(until),
                             format_amount(member.debts())])
        if len(rows) == 1:
            self.say("nobody is blocked")
            return
        self.print_table(rows, 2)

    def shelf_table(self) -> None:
        if not self.books:
            self.say("no books")
            return
        rows = [["book", "copies", "shelf", "lent", "held", "waiting"]]
        totals = [0] * 5
        for book in self.books_by_name():
            counts = [len(book.copies), book.count(ON_SHELF), book.count(LENT),
                      book.count(HELD), len(book.waiting)]
            for i in range(len(counts)):
                totals[i] += counts[i]
            rows.append([book.name] + [str(count) for count in counts])
        rows.append(["total"] + [str(total) for total in totals])
        self.print_table(rows, 1)

    def totals_table(self, title: str) -> None:
        """Print the table authors or kinds; the title is author or kind."""
        if not self.books:
            self.say("no books")
            return
        lines: dict[str, Totals] = {}
        for book in self.books.values():
            names = book.authors if title == "author" else [book.kind]
            for name in names:
                if name not in lines:
                    lines[name] = Totals()
                lines[name].add(book)
        rows = [[title, "books", "copies", "loans", "mean"]]
        for name in sorted(lines):
            line = lines[name]
            rows.append([name, str(line.books), str(line.copies), str(line.loans), line.mean()])
        self.print_table(rows, 1)

    def rates_table(self) -> None:
        """Print what a day late costs, by kind and for every group."""
        if not self.kinds:
            self.say("no kinds")
            return
        groups = sorted(self.groups)
        rows = [["kind", "days", "times", "fee"] + groups]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [kind.fee * self.groups[g].percent / 100 for g in groups]
            rows.append([name, str(kind.days), str(kind.times)]
                        + [format_exact_amount(fee) for fee in fees])
        self.print_table(rows, 1)

    def money_table(self) -> None:
        if not self.members:
            self.say("no members")
            return
        everyone = list(self.members.values())
        # The column "waived" is only there if anything was waived.
        with_waived = any(member.waived for member in everyone)
        rows = [["group", "members", "fees", "paid", "owed"]]
        if with_waived:
            rows[0].append("waived")
        for name in sorted(self.groups):
            members = [m for m in everyone if m.group == name]
            rows.append(self.money_row(name, members, with_waived))
        rows.append(self.money_row("total", everyone, with_waived))
        self.print_table(rows, 1)

    def money_row(self, title: str, members: list[Member], with_waived: bool) -> list[str]:
        sums = [sum(member.fees for member in members),
                sum(member.paid for member in members),
                sum(member.debts() for member in members)]
        if with_waived:
            sums.append(sum(member.waived for member in members))
        return [title, str(len(members))] + [format_amount(amount) for amount in sums]


def main() -> None:
    library = Library()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            library.execute(words)
        except CommandError as error:
            library.say(f"line {number}: {error}")
    for line in library.output:
        print(line)


main()
