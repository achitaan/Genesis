"""Keep the books, members and loans of a library that lends books."""

import sys
from collections import deque
from collections.abc import Callable
from copy import deepcopy
from fractions import Fraction

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
# A loan that comes back later than this many open days blocks the member.
LATE_DAYS_ALLOWED = 10
# For how long a late or lost book blocks the member for its kind.
PENALTY_DAYS = 14
# Stands for the block for all kinds; it comes before every name in order.
ALL_KINDS = ""
ADVICE_LENGTH = 3
PATIENCE_DAYS = 30
MOST_AUTHORS = 5
UNDO_DEPTH = 20

# The fields of every command. "..." after the last one means one or more,
# and a last one in brackets can be left out.
FORMS = {
    "kind": "NAME DAYS TIMES FEE",
    "group": "NAME MOST PERCENT LIMIT",
    "book": "NAME KIND AUTHORS PRICE COUNT WORD ...",
    "credit": "BOOK AUTHOR",
    "copies": "BOOK COUNT",
    "remove": "BOOK COPY",
    "member": "NAME GROUP",
    "weekday": "WEEKDAY STATE",
    "holiday": "DAY",
    "calendar": "N",
    "day": "DAY",
    "dates": "STYLE",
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
    "look": "BOOK",
    "account": "MEMBER",
    "history": "MEMBER",
    "find": "WORD ...",
    "author": "AUTHOR",
    "advise": "MEMBER",
    "trail": "MEMBER MEMBER",
    "late": "",
    "shelf": "",
    "popular": "N",
    "authors": "",
    "kinds": "",
    "money": "",
    "blocked": "",
    "rates": "",
    "report": "SUBJECT DAY DAY",
    "undo": "",
    "redo": "",
    "log": "",
}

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

# The first and the last day that a field DAY can name.
DAY_RANGE = (1, 9999)

# The ways in which days can be printed; the first one holds in the beginning.
NUMBERS = "numbers"
WEEKS = "weeks"

# Money is counted in hundredths. Fees, and all that comes from them, are exact and
# can have a part of a hundredth.
Amount = int | Fraction

# The smallest amount for every field with money, but FEE has a form of its own.
AMOUNT_FIELDS = {"LIMIT": 0, "PRICE": 1, "PAYMENT": 1}
LARGEST_AMOUNT = 999999
# For how many days the amount in the field FEE can be.
FEE_DAYS = (1, 99)

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive"]

# These are not possible for a member who is blocked for the kind of the book;
# the member is their first field and the book their second.
BORROWER_COMMANDS = ["lend", "reserve"]

# These can be taken back and done again. The command day changes the records, too,
# but a day that has begun cannot be taken back.
CHANGING_COMMANDS = ["kind", "group", "book", "copies", "remove", "member", "weekday",
                     "holiday", "dates", "lend", "return", "extend", "lost", "reserve",
                     "cancel", "pay", "block", "unblock", "credit", "waive"]

# What a library knows; this is what taking back a command puts back.
RECORDS = ["calendar", "kinds", "groups", "books", "members", "events"]

ON_SHELF = "shelf"
LENT = "lent"
HELD = "held"

# The sorts of events; they are also the titles of the columns of the report on members.
LENDING = "lent"
RETURNING = "returned"
LOSING = "lost"
CHARGING = "fees"
PAYING = "paid"
WAIVING = "waived"
BLOCKING = "blocks"
EVENT_SORTS = [LENDING, RETURNING, LOSING, CHARGING, PAYING, WAIVING, BLOCKING]
# In these the events have an amount of money, the others are only counted.
MONEY_SORTS = [CHARGING, PAYING, WAIVING]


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
    if len(field) > NAME_LENGTH or not "a" <= field[0] <= "z":
        return False
    return all("a" <= c <= "z" or "0" <= c <= "9" or c == "-" for c in field)


def parse_day(field: str) -> int:
    """Return the day written as a number or as wWEEK.WEEKDAY, or -1 if it is not one."""
    day = -1
    if field.startswith("w"):
        week, _, weekday = field[1:].partition(".")
        if in_range(week, 1, DAY_RANGE[1]) and in_range(weekday, 1, WEEK):
            day = (int(week) - 1) * WEEK + int(weekday)
    elif in_range(field, *DAY_RANGE):
        day = int(field)
    return day if day <= DAY_RANGE[1] else -1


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


def is_amount(field: str, smallest: int) -> bool:
    return smallest <= parse_amount(field) <= LARGEST_AMOUNT


def split_fee(field: str) -> tuple[str, str]:
    """Return the two parts of AMOUNT/N; AMOUNT alone is for one day."""
    amount, slash, days = field.partition("/")
    return amount, days if slash else "1"


def is_fee(field: str) -> bool:
    amount, days = split_fee(field)
    return is_amount(amount, 0) and in_range(days, *FEE_DAYS)


def parse_fee(field: str) -> Fraction:
    """Return the exact fee for one day; the field must be right."""
    amount, days = split_fee(field)
    return Fraction(parse_amount(amount), int(days))


def format_amount(amount: Amount) -> str:
    """Write the whole hundredths of an amount; a part of a hundredth is left out."""
    return format_exact_amount(amount // 1)


def format_exact_amount(amount: Amount) -> str:
    """Write an amount, with a + and a fraction if it has a part of a hundredth."""
    cents = amount // 1
    rest = amount - cents
    text = f"{cents // 100}.{cents % 100:02d}"
    return f"{text}+{rest}" if rest else text


def is_author_list(field: str) -> bool:
    """Tell if the field is one or more names with a + between them."""
    names = field.split("+")
    return len(names) <= MOST_AUTHORS and all(name and is_name(name) for name in names)


def first_repeated(names: list[str]) -> str:
    """Return the first name that has been there before, or "" if none has."""
    for i, name in enumerate(names):
        if name in names[:i]:
            return name
    return ""


def join_names(names: list[str]) -> str:
    """Write names as "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "DAY":
        return parse_day(field) >= 0
    if sort == "STYLE":
        return field in (NUMBERS, WEEKS)
    if sort == "AUTHORS":
        return is_author_list(field)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort in AMOUNT_FIELDS:
        return is_amount(field, AMOUNT_FIELDS[sort])
    if sort == "FEE":
        return is_fee(field)
    if sort == "STATE":
        return field == "open" or field == "closed"
    if sort == "SUBJECT":
        return field == "members" or field == "authors"
    return True


def sorts_for(form: str, count: int) -> list[str]:
    """Return the sorts of so many fields of a command that has this form."""
    sorts = form.split()
    if sorts and sorts[-1] == "...":
        repeated = sorts[-2]
        sorts.pop()
        sorts += [repeated] * (count - len(sorts))
    elif sorts and sorts[-1].startswith("["):
        optional = sorts.pop()
        if count > len(sorts):
            sorts.append(optional.strip("[]"))
    if len(sorts) != count:
        raise CommandError("wrong number of fields")
    return sorts


def check_fields(sorts: list[str], args: list[str]) -> None:
    for sort, field in zip(sorts, args):
        if not field_is_right(sort, field):
            raise CommandError(f"bad field {field}")


# ---------------------------------------------------------------- calendar


class Calendar:
    """Knows the present day, on which days the library is open and how days are printed."""

    def __init__(self) -> None:
        self.today = 1
        self.open_weekdays = [True] * WEEK
        self.holidays: set[int] = set()
        self.style = NUMBERS

    def format_day(self, day: int) -> str:
        """Write a day as 8, or as w2.1 with weeks."""
        if self.style == NUMBERS:
            return str(day)
        week, weekday = divmod(day - 1, WEEK)
        return f"w{week + 1}.{weekday + 1}"

    def day_text(self, day: int) -> str:
        """Write a day with the word day before it."""
        return f"day {self.format_day(day)}"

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
    """A kind of books; the fee is for one open day."""

    def __init__(self, days: int, times: int, fee: Fraction) -> None:
        self.days = days
        self.times = times
        self.fee = fee


class Group:
    def __init__(self, most: int, percent: int, limit: int) -> None:
        self.most = most
        self.percent = percent
        self.limit = limit

    def daily_fee(self, kind: Kind) -> Fraction:
        """Return what a member of this group pays for one open day."""
        return kind.fee * self.percent / 100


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

    def is_reserved_for(self, member: str) -> bool:
        """Tell if the member waits for the book or a copy is held for him."""
        return member in self.waiting or self.held_for(member) is not None

    def description(self) -> str:
        return f"{self.name}: {self.title}, by {join_names(self.authors)}"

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


class OpenItem:
    """A fee of a member that is not paid completely yet."""

    def __init__(self, day: int, book: Book, amount: Amount) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Note:
    """A line of the history of a member; until is the day with which it ends, if any.

    The days are kept as numbers, to be printed as is usual when the history is shown.
    """

    def __init__(self, day: int, text: str, until: int | None) -> None:
        self.day = day
        self.text = text
        self.until = until


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.open_items: list[OpenItem] = []
        self.fees: Amount = 0
        self.paid = 0
        self.waived: Amount = 0
        # The last day of every block that holds, by kind or ALL_KINDS.
        self.blocks: dict[str, int] = {}
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Note] = []

    def items_for(self, book: Book | None) -> list[OpenItem]:
        """Return the open items for this book, or all without one, the oldest first."""
        return [item for item in self.open_items if book is None or item.book is book]

    def debts(self, book: Book | None = None) -> Amount:
        """Return what is left to pay for this book, or for everything without one."""
        return sum(item.left for item in self.items_for(book))

    def reduce_debts(self, amount: Amount, book: Book | None) -> None:
        """Take the amount off the items for this book, or off all, the oldest first."""
        for item in self.items_for(book):
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.open_items = [item for item in self.open_items if item.left > 0]

    def waive_debts(self, book: Book | None = None) -> Amount:
        """Drop the items for this book, or all without one; return what was left of them."""
        amount = self.debts(book)
        self.reduce_debts(amount, book)
        self.waived += amount
        return amount


class Event:
    """Something that happened to a member; the book is "" if it is about none.

    The amount is money for the MONEY_SORTS and 1 for all others.
    """

    def __init__(self, day: int, sort: str, member: str, book: str, amount: Amount) -> None:
        self.day = day
        self.sort = sort
        self.member = member
        self.book = book
        self.amount = amount

    def __deepcopy__(self, memo: dict[int, object]) -> "Event":
        """Return the event itself: it never changes, so all snapshots can share it."""
        return self


def purpose_text(kind: str) -> str:
    """Write what a block is for: " for film", or nothing for all kinds."""
    return f" for {kind}" if kind != ALL_KINDS else ""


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


class MemberReport:
    """The sums for one line of the report on members."""

    def __init__(self) -> None:
        self.sums: dict[str, Amount] = {sort: 0 for sort in EVENT_SORTS}

    def add(self, event: Event) -> None:
        self.sums[event.sort] += event.amount

    def cells(self) -> list[str]:
        return [format_amount(amount) if sort in MONEY_SORTS else str(amount)
                for sort, amount in self.sums.items()]


class AuthorReport:
    """The sums for one line of the report on authors."""

    def __init__(self) -> None:
        self.loans = 0
        self.fees: Amount = 0

    def add(self, event: Event, sharers: int) -> None:
        """Add a loan, or the part of a fee that is divided among so many."""
        if event.sort == LENDING:
            self.loans += 1
        else:
            self.fees += Fraction(event.amount) / sharers

    def cells(self) -> list[str]:
        return [str(self.loans), format_amount(self.fees)]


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


# ---------------------------------------------------------------- history


class Change:
    """A changing command and the records as they were directly before it."""

    def __init__(self, words: list[str], before: dict[str, object]) -> None:
        self.words = words
        self.before = before

    def text(self) -> str:
        return " ".join(self.words)


class History:
    """Knows which commands can be taken back and which can be done again."""

    def __init__(self) -> None:
        self.done: deque[Change] = deque(maxlen=UNDO_DEPTH)
        self.undone: list[Change] = []
        # Tells if the command directly before those in done is day.
        self.after_day = False

    def add(self, change: Change) -> None:
        """Remember a new command; what was taken back before is forgotten."""
        if len(self.done) == UNDO_DEPTH:
            # The oldest one is dropped, so it is now the one before the others.
            self.after_day = False
        self.done.append(change)
        self.undone.clear()

    def begin_day(self) -> None:
        """Forget all commands: nothing before a new day can be taken back."""
        self.done.clear()
        self.undone.clear()
        self.after_day = True

    def take_back(self) -> Change:
        if not self.done and self.after_day:
            raise CommandError("the day cannot go back")
        if not self.done:
            raise CommandError("nothing to undo")
        change = self.done.pop()
        self.undone.append(change)
        return change

    def next_again(self) -> Change:
        if not self.undone:
            raise CommandError("nothing to redo")
        return self.undone.pop()


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        # All that the reports are about, in the order in which it happened.
        self.events: list[Event] = []
        self.output: list[str] = []
        self.prefix = ""
        self.history = History()

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = sorts_for(FORMS[command], len(args))
        check_fields(sorts, args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            raise CommandError(f"closed on {self.calendar.day_text(self.calendar.today)}")
        if command == "book":
            self.check_new_book(args[0], args[2].split("+"))
        self.check_references(sorts, args)
        if command in BORROWER_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]].kind)

        if command in CHANGING_COMMANDS:
            before = self.snapshot()
            self.perform(command, args)
            self.history.add(Change(words, before))
        elif command == "day":
            self.perform(command, args)
            self.history.begin_day()
        else:
            self.perform(command, args)

    def perform(self, command: str, args: list[str]) -> None:
        """Do a command whose fields have been checked."""
        if command == "kind":
            self.kinds[args[0]] = Kind(int(args[1]), int(args[2]), parse_fee(args[3]))
        elif command == "group":
            self.groups[args[0]] = Group(int(args[1]), int(args[2]), parse_amount(args[3]))
        elif command == "book":
            self.add_book(args)
        elif command == "credit":
            self.credit(self.books[args[0]], args[1])
        elif command == "copies":
            self.add_copies(self.books[args[0]], int(args[1]))
        elif command == "remove":
            self.remove_copy(self.books[args[0]], int(args[1]))
        elif command == "member":
            self.set_member(args[0], args[1])
        elif command == "weekday":
            self.calendar.set_weekday(int(args[0]), args[1] == "open")
        elif command == "holiday":
            self.add_holiday(parse_day(args[0]))
        elif command == "calendar":
            days = self.calendar.next_open_days(self.calendar.today, int(args[0]))
            self.say("open: " + self.calendar.format_days(days))
        elif command == "day":
            self.go_to_day(parse_day(args[0]))
        elif command == "dates":
            self.calendar.style = args[0]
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
            self.show_bill(self.members[args[0]])
        elif command == "block":
            kind = args[2] if len(args) > 2 else ALL_KINDS
            self.block(self.members[args[0]], int(args[1]), kind)
        elif command == "unblock":
            if len(args) > 1:
                self.unblock_kind(self.members[args[0]], args[1])
            else:
                self.unblock(self.members[args[0]])
        elif command == "look":
            self.look(self.books[args[0]])
        elif command == "account":
            self.account(self.members[args[0]])
        elif command == "history":
            self.show_history(self.members[args[0]])
        elif command == "find":
            self.find(args)
        elif command == "author":
            self.show_author(args[0])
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
            self.totals_table("author", lambda book: book.authors)
        elif command == "kinds":
            self.totals_table("kind", lambda book: [book.kind])
        elif command == "money":
            self.money_table()
        elif command == "blocked":
            self.blocked_table()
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

    # ------------------------------------------------------------ taking back

    def snapshot(self) -> dict[str, object]:
        """Return a copy of all records that later commands do not change."""
        return deepcopy({name: getattr(self, name) for name in RECORDS})

    def restore(self, records: dict[str, object]) -> None:
        for name in RECORDS:
            setattr(self, name, records[name])

    def undo(self) -> None:
        change = self.history.take_back()
        self.restore(change.before)
        self.say(f"undone: {change.text()}")

    def redo(self) -> None:
        change = self.history.next_again()
        # The records are as before the command, so it does the same again.
        before = self.snapshot()
        printed = len(self.output)
        self.perform(change.words[0], change.words[1:])
        del self.output[printed:]
        self.history.done.append(Change(change.words, before))
        self.say(f"done again: {change.text()}")

    def show_log(self) -> None:
        if not self.history.done:
            self.say("nothing to undo")
        for number, change in enumerate(reversed(self.history.done), 1):
            self.say(f"{number}. {change.text()}")

    # ------------------------------------------------------------ the stock

    def check_new_book(self, name: str, authors: list[str]) -> None:
        if name in self.books:
            raise CommandError(f"book {name} is there already")
        repeated = first_repeated(authors)
        if repeated:
            raise CommandError(f"author {repeated} is there twice")

    def add_book(self, args: list[str]) -> None:
        title = " ".join(args[5:])
        authors = args[2].split("+")
        book = Book(args[0], args[1], authors, parse_amount(args[3]), title)
        self.books[book.name] = book
        self.add_copies(book, int(args[4]))

    def credit(self, book: Book, author: str) -> None:
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {MOST_AUTHORS} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {join_names(book.authors)}")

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
        self.say(f"copy {copy.number} of {book.name} held for {copy.member}"
                 f" until {self.calendar.day_text(copy.until)}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int | None = None) -> None:
        """Add a line of today to the history of a member."""
        member.history.append(Note(self.calendar.today, text, until))

    def record(self, sort: str, member: Member, book: Book | None = None,
               amount: Amount = 1) -> None:
        """Remember an event of today for the reports."""
        title = book.name if book else ""
        self.events.append(Event(self.calendar.today, sort, member.name, title, amount))

    def charge(self, member: Member, book: Book, fee: Amount) -> None:
        if fee > 0:
            member.open_items.append(OpenItem(self.calendar.today, book, fee))
            member.fees += fee
            self.record(CHARGING, member, book, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def pay(self, member: Member, amount: int, book: Book | None) -> None:
        """Take money for the open items of a book, or for all without a book."""
        purpose = f" for {book.name}" if book else ""
        debts = member.debts(book)
        if amount > debts:
            raise CommandError(f"{member.name} owes only {format_amount(debts)}{purpose}")
        member.reduce_debts(amount, book)
        member.paid += amount
        self.record(PAYING, member, book, amount)
        if 0 < member.debts() < 1:
            # Nobody can pay a part of a hundredth, so it is forgiven.
            self.record(WAIVING, member, None, member.waive_debts())
        self.note(member, f"paid {format_amount(amount)}{purpose}")
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def waive(self, member: Member, book: Book) -> None:
        if not member.items_for(book):
            raise CommandError(f"{member.name} owes nothing for {book.name}")
        amount = member.waive_debts(book)
        self.record(WAIVING, member, book, amount)
        self.note(member, f"waived {format_amount(amount)} for {book.name}")
        self.say(f"{format_amount(amount)} waived")

    def check_debts(self, member: Member) -> None:
        """Check that the debts of a member do not keep him from borrowing."""
        debts = member.debts()
        if debts > self.groups[member.group].limit:
            raise CommandError(f"{member.name} owes {format_amount(debts)}")
        if member.open_items:
            oldest = member.open_items[0]
            if oldest.day + PATIENCE_DAYS < self.calendar.today:
                raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                                   f" since {self.calendar.day_text(oldest.day)}")

    # ------------------------------------------------------------ blocks

    def block_text(self, kind: str, until: int) -> str:
        """Write a block as "blocked until day 7" or "blocked for film until day 7"."""
        return f"blocked{purpose_text(kind)} until {self.calendar.day_text(until)}"

    def check_not_blocked(self, member: Member, kind: str) -> None:
        """Check that no block keeps a member from borrowing books of this kind."""
        for blocked in (ALL_KINDS, kind):
            if blocked in member.blocks:
                text = self.block_text(blocked, member.blocks[blocked])
                raise CommandError(f"{member.name} is {text}")

    def block(self, member: Member, days: int, kind: str) -> None:
        until = max(member.blocks.get(kind, 0), self.calendar.today + days)
        member.blocks[kind] = until
        self.record(BLOCKING, member)
        self.note(member, f"blocked{purpose_text(kind)}", until)
        self.say(self.block_text(kind, until))

    def unblock(self, member: Member) -> None:
        """End all blocks of a member."""
        if not member.blocks:
            raise CommandError(f"{member.name} is not blocked")
        member.blocks.clear()
        self.note(member, "unblocked")

    def unblock_kind(self, member: Member, kind: str) -> None:
        """End only the block of a member for this kind."""
        if kind not in member.blocks:
            raise CommandError(f"{member.name} is not blocked for {kind}")
        del member.blocks[kind]
        self.note(member, f"unblocked for {kind}")

    # ------------------------------------------------------------ days

    def add_holiday(self, day: int) -> None:
        if day < self.calendar.today:
            raise CommandError(f"{self.calendar.day_text(day)} is over")
        self.calendar.holidays.add(day)

    def go_to_day(self, day: int) -> None:
        if day <= self.calendar.today:
            raise CommandError(f"{self.calendar.day_text(day)} is over")
        while self.calendar.today < day:
            self.calendar.today += 1
            self.prefix = f"{self.calendar.day_text(self.calendar.today)}: "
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

    def end_blocks(self, member: Member, last_day: int) -> None:
        """Drop the blocks of a member that had this last day."""
        for kind, until in sorted(member.blocks.items()):
            if until == last_day:
                del member.blocks[kind]
                self.say(f"{member.name} is not blocked{purpose_text(kind)} any more")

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
        group = self.groups[self.members[loan.member].group]
        fee = group.daily_fee(self.kinds[loan.book.kind])
        return min(self.late_days(loan) * fee, loan.book.price)

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        self.check_debts(member)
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
        self.record(LENDING, member, book)
        self.note(member, f"lent {book.name}", copy.until)
        self.say(f"copy {copy.number} until {self.calendar.day_text(copy.until)}")

    def end_loan(self, loan: Loan) -> None:
        del self.members[loan.member].loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.calendar.today - loan.start

    def take_back(self, loan: Loan) -> None:
        member = self.members[loan.member]
        days = self.late_days(loan)
        fee = self.late_fee(loan)
        self.end_loan(loan)
        self.record(RETURNING, member, loan.book)
        self.note(member, f"returned {loan.book.name}")
        self.charge(member, loan.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_DAYS_ALLOWED:
            self.block(member, PENALTY_DAYS, loan.book.kind)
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
            raise CommandError(f"{self.calendar.day_text(day)} is not later")
        loan.copy.until = day
        loan.extended += 1
        self.note(self.members[loan.member], f"extended {book.name}", day)
        self.say(f"until {self.calendar.day_text(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.record(LOSING, member, loan.book)
        self.note(member, f"lost {loan.book.name}")
        self.charge(member, loan.book, loan.book.price)
        self.say(f"fee {format_amount(loan.book.price)}")
        self.block(member, PENALTY_DAYS, loan.book.kind)

    # ------------------------------------------------------------ reservations

    def reserve(self, member: Member, book: Book) -> None:
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if book.is_reserved_for(member.name):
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
                         f" until {self.calendar.day_text(copy.until)}{ending}")
        if book.waiting:
            self.say("waiting: " + ", ".join(book.waiting))
        self.say(f"lent {book.loans} times")

    def account(self, member: Member) -> None:
        line = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind, until in sorted(member.blocks.items()):
            line += f", {self.block_text(kind, until)}"
        self.say(line)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            line = (f"{loan.book.name} copy {loan.copy.number}"
                    f" until {self.calendar.day_text(loan.due())}")
            if loan.extended > 0:
                line += f", extended {loan.extended} times"
            if self.is_late(loan):
                fee = format_amount(self.late_fee(loan))
                line += f", late by {self.late_days(loan)} days, fee {fee}"
            self.say(line)
        for book in self.books_by_name():
            copy = book.held_for(member.name)
            if copy is not None:
                self.say(f"{book.name} is held until {self.calendar.day_text(copy.until)}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_bill(self, member: Member) -> None:
        if not member.open_items:
            self.say("nothing to pay")
            return
        for item in member.open_items:
            line = (f"{self.calendar.day_text(item.day)}: {format_exact_amount(item.amount)}"
                    f" for {item.book.name}")
            if item.left < item.amount:
                line += f", {format_exact_amount(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact_amount(member.debts())}")

    def show_history(self, member: Member) -> None:
        if not member.history:
            self.say("no history")
        for note in member.history:
            line = f"{self.calendar.day_text(note.day)}: {note.text}"
            if note.until is not None:
                line += f" until {self.calendar.day_text(note.until)}"
            self.say(line)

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
            others = [name for name in book.authors if name != author]
            if others:
                line += f", with {join_names(others)}"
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
        known = {author for book in member.borrowed for author in self.books[book].authors}
        for book in self.books.values():
            shared = len(known.intersection(book.authors))
            if shared and book.name not in member.borrowed:
                points[book.name] = points.get(book.name, 0) + shared
        ranking = sorted(points, key=lambda book: (-points[book], book))
        for book in ranking[:ADVICE_LENGTH]:
            self.say(f"{book}: {points[book]}")
        if not ranking:
            self.say("no advice")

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
        total_fee: Amount = 0
        for loan in loans:
            days = self.late_days(loan)
            fee = self.late_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member, loan.book.name, self.calendar.format_day(loan.due()),
                         str(days), format_amount(fee)])
        rows.append(["total", "", "", str(total_days), format_amount(total_fee)])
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

    def totals_table(self, title: str, names_of: Callable[[Book], list[str]]) -> None:
        """Print the table authors or kinds; the title is author or kind.

        A book counts fully in the line of every name that names_of gives for it.
        """
        if not self.books:
            self.say("no books")
            return
        lines: dict[str, Totals] = {}
        for book in self.books.values():
            for name in names_of(book):
                if name not in lines:
                    lines[name] = Totals()
                lines[name].add(book)
        rows = [[title, "books", "copies", "loans", "mean"]]
        for name in sorted(lines):
            line = lines[name]
            rows.append([name, str(line.books), str(line.copies), str(line.loans), line.mean()])
        self.print_table(rows, 1)

    def money_table(self) -> None:
        if not self.members:
            self.say("no members")
            return
        titles = ["group", "members", "fees", "paid", "owed"]
        everyone = list(self.members.values())
        with_waived = any(member.waived for member in everyone)
        if with_waived:
            titles.append("waived")
        rows = [titles]
        for name in sorted(self.groups):
            members = [member for member in everyone if member.group == name]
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

    def blocked_table(self) -> None:
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind, until in sorted(member.blocks.items()):
                shown = kind if kind != ALL_KINDS else "-"
                rows.append([name, shown, self.calendar.format_day(until),
                             format_amount(member.debts())])
        if len(rows) == 1:
            self.say("nobody is blocked")
            return
        self.print_table(rows, 2)

    def rates_table(self) -> None:
        if not self.kinds:
            self.say("no kinds")
            return
        groups = sorted(self.groups)
        rows = [["kind", "days", "times", "fee"] + groups]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [self.groups[group].daily_fee(kind) for group in groups]
            rows.append([name, str(kind.days), str(kind.times)]
                        + [format_exact_amount(fee) for fee in fees])
        self.print_table(rows, 1)

    # ------------------------------------------------------------ reports

    def report(self, subject: str, first: int, last: int) -> None:
        """Print what happened from the first to the last day, for members or authors."""
        if last < first:
            raise CommandError(f"{self.calendar.day_text(last)} is before"
                               f" {self.calendar.day_text(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            rows = self.member_report(events)
        else:
            rows = self.author_report(events)
        if not rows:
            self.say("nothing happened")
            return
        self.print_table(rows, 1)

    def member_report(self, events: list[Event]) -> list[list[str]]:
        """Return the rows of the report on members, or none if nothing happened."""
        lines: dict[str, MemberReport] = {}
        total = MemberReport()
        for event in events:
            lines.setdefault(event.member, MemberReport()).add(event)
            total.add(event)
        if not lines:
            return []
        rows = [["member"] + EVENT_SORTS]
        rows += [[name] + lines[name].cells() for name in sorted(lines)]
        rows.append(["total"] + total.cells())
        return rows

    def author_report(self, events: list[Event]) -> list[list[str]]:
        """Return the rows of the report on authors, or none if nothing happened."""
        lines: dict[str, AuthorReport] = {}
        total = AuthorReport()
        for event in events:
            if event.sort not in (LENDING, CHARGING):
                continue
            authors = self.books[event.book].authors
            for author in authors:
                lines.setdefault(author, AuthorReport()).add(event, len(authors))
            total.add(event, 1)
        if not lines:
            return []
        rows = [["author", "loans", "fees"]]
        rows += [[name] + lines[name].cells() for name in sorted(lines)]
        rows.append(["total"] + total.cells())
        return rows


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
