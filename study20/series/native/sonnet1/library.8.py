"""Keep the books, members and loans of a library that lends books."""

import sys
from fractions import Fraction

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
ADVICE_LENGTH = 3
MOST_AUTHORS = 5
# A member who owes something for longer cannot borrow.
OLDEST_DEBT_DAYS = 30
# So many changing commands can be taken back.
UNDO_LIMIT = 20
# A member who returns a book late by more open days than this, or who loses
# one, is blocked for its kind for so many days.
LATE_DAYS_FORGIVEN = 10
PENALTY_DAYS = 14
# No day that is written in the input is later than this one.
LAST_DAY = 9999
# The key of a block for all kinds of books.
ALL_KINDS = ""

# The fields of every command. "..." after the last one means one or more,
# and a last field in brackets may be left out.
FORMS = {
    "kind": "NAME DAYS TIMES FEE",
    "group": "NAME MOST PERCENT LIMIT",
    "book": "NAME KIND AUTHORS PRICE COUNT WORD ...",
    "copies": "BOOK COUNT",
    "remove": "BOOK COPY",
    "member": "NAME GROUP",
    "weekday": "WEEKDAY STATE",
    "holiday": "DAY",
    "calendar": "N",
    "day": "DAY",
    "lend": "MEMBER BOOK",
    "return": "MEMBER BOOK",
    "extend": "MEMBER BOOK",
    "lost": "MEMBER BOOK",
    "reserve": "MEMBER BOOK",
    "cancel": "MEMBER BOOK",
    "pay": "MEMBER PAYMENT [BOOK]",
    "look": "BOOK",
    "account": "MEMBER",
    "block": "MEMBER DAYS [KIND]",
    "unblock": "MEMBER [KIND]",
    "blocked": "",
    "credit": "BOOK AUTHOR",
    "author": "AUTHOR",
    "waive": "MEMBER BOOK",
    "bill": "MEMBER",
    "undo": "",
    "redo": "",
    "log": "",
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
    "report": "REPORT DAY DAY",
    "dates": "DATES",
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

# The smallest amount for every field with money, in hundredths.
AMOUNT_FIELDS = {"LIMIT": 0, "PRICE": 1, "PAYMENT": 1}
LARGEST_AMOUNT = 999999
# A fee may be an amount for so many days at the most.
MOST_FEE_DAYS = 99

# A blocked member cannot use these.
BORROWING_COMMANDS = ["lend", "reserve"]

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive"]

# These change the records and can be taken back.
CHANGING_COMMANDS = ["kind", "group", "book", "copies", "remove", "member", "weekday",
                     "holiday", "day", "lend", "return", "extend", "lost", "reserve",
                     "cancel", "pay", "block", "unblock", "credit", "waive", "dates"]

# These work on the list of the commands that were done.
JOURNAL_COMMANDS = ["undo", "redo", "log"]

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


def is_author_list(field: str) -> bool:
    names = field.split("+")
    return len(names) <= MOST_AUTHORS and all(is_name(name) for name in names)


def join_names(names: list[str]) -> str:
    """Write one or more names as "a", "a and b" or "a, b and c"."""
    if len(names) == 1:
        return names[0]
    return ", ".join(names[:-1]) + " and " + names[-1]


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


def parse_fee(field: str) -> Fraction:
    """Return the fee for one day of AMOUNT or AMOUNT/N, or -1 if it is neither."""
    amount = field
    days = "1"
    if "/" in field:
        slash = field.index("/")
        amount = field[:slash]
        days = field[slash + 1:]
    cents = parse_amount(amount)
    if not 0 <= cents <= LARGEST_AMOUNT or not in_range(days, 1, MOST_FEE_DAYS):
        return Fraction(-1)
    return Fraction(cents, int(days))


def format_amount(amount: Fraction) -> str:
    """Write an amount rounded down to whole hundredths."""
    cents = amount.numerator // amount.denominator
    return f"{cents // 100}.{cents % 100:02d}"


def format_exact(amount: Fraction) -> str:
    """Write hundredths, and after a + the part of one that is left over."""
    text = format_amount(amount)
    part = amount - amount.numerator // amount.denominator
    if part > 0:
        text += f"+{part.numerator}/{part.denominator}"
    return text


def parse_day(field: str) -> int:
    """Return the day written as a number or as wWEEK.WEEKDAY, or -1."""
    if not field.startswith("w"):
        return int(field) if in_range(field, 1, LAST_DAY) else -1
    if "." not in field:
        return -1
    point = field.index(".")
    week = field[1:point]
    weekday = field[point + 1:]
    if not in_range(week, 1, LAST_DAY) or not in_range(weekday, 1, WEEK):
        return -1
    day = (int(week) - 1) * WEEK + int(weekday)
    return day if day <= LAST_DAY else -1


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "AUTHORS":
        return is_author_list(field)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort == "FEE":
        return parse_fee(field) >= 0
    if sort in AMOUNT_FIELDS:
        return AMOUNT_FIELDS[sort] <= parse_amount(field) <= LARGEST_AMOUNT
    if sort == "DAY":
        return parse_day(field) >= 0
    if sort == "DATES":
        return field == "weeks" or field == "numbers"
    if sort == "REPORT":
        return field == "members" or field == "authors"
    if sort == "STATE":
        return field == "open" or field == "closed"
    return True


def sorts_of(command: str, args: list[str]) -> list[str]:
    """Return the fields of a command as they are used with these arguments."""
    sorts = FORMS[command].split()
    if sorts and sorts[-1].startswith("["):
        optional = sorts.pop()
        if len(args) > len(sorts):
            sorts.append(optional[1:-1])
    return sorts


def check_form(sorts: list[str], args: list[str]) -> None:
    """Check the number of the fields and then every single one."""
    if sorts and sorts[-1] == "...":
        fixed = len(sorts) - 1
        if len(args) < fixed:
            raise CommandError("wrong number of fields")
    else:
        fixed = len(sorts)
        if len(args) != fixed:
            raise CommandError("wrong number of fields")
    for i in range(fixed):
        if not field_is_right(sorts[i], args[i]):
            raise CommandError(f"bad field {args[i]}")


# ---------------------------------------------------------------- calendar


class Calendar:
    """Knows the present day and on which days the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.open_weekdays = [True] * WEEK
        self.holidays: set[int] = set()
        # Whether days are printed as weeks and weekdays.
        self.weeks = False

    def show(self, day: int) -> str:
        """Write a day in the form that is set."""
        if not self.weeks:
            return str(day)
        return f"w{(day - 1) // WEEK + 1}.{(day - 1) % WEEK + 1}"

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


def for_kind(kind: str) -> str:
    """Return the words that say for what a block is."""
    return "" if kind == ALL_KINDS else f" for {kind}"


def format_days(calendar: Calendar, days: list[int]) -> str:
    """Write days in order, with those that follow each other as FIRST-LAST."""
    parts: list[str] = []
    start = 0
    for i in range(len(days)):
        if i + 1 < len(days) and days[i + 1] == days[i] + 1:
            continue
        if start == i:
            parts.append(calendar.show(days[i]))
        else:
            parts.append(f"{calendar.show(days[start])}-{calendar.show(days[i])}")
        start = i + 1
    return ", ".join(parts)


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

    def share(self, fee: Fraction) -> Fraction:
        """Return what a member of this group pays of a fee."""
        return fee * self.percent / 100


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


class Item:
    """A fee of which something is still left to pay."""

    def __init__(self, day: int, book: str, amount: Fraction) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Entry:
    """A line of a history; until is the day at its end, or 0."""

    def __init__(self, day: int, text: str, until: int) -> None:
        self.day = day
        self.text = text
        self.until = until


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        self.items: list[Item] = []
        self.waived = Fraction(0)
        self.fees = Fraction(0)
        self.paid = Fraction(0)
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Entry] = []
        # The last day of every block that is not over, by kind.
        self.blocks: dict[str, int] = {}

    def items_for(self, book: str) -> list[Item]:
        """Return the open items of one book, or of all if the name is empty."""
        return [item for item in self.items if book == "" or item.book == book]

    def debts(self, book: str = "") -> Fraction:
        return sum((item.left for item in self.items_for(book)), Fraction(0))

    def add_fee(self, day: int, book: str, fee: Fraction) -> None:
        self.fees += fee
        self.items.append(Item(day, book, fee))

    def pay_off(self, amount: Fraction, book: str) -> None:
        """Pay the items, the oldest first; the amount is not more than them."""
        self.paid += amount
        for item in self.items_for(book):
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]

    def forgive_rest(self) -> Fraction:
        """Waive all debts if together they are less than one hundredth.

        Return what was waived in this way.
        """
        rest = self.debts()
        if 0 < rest < 1:
            self.waived += rest
            self.items = []
            return rest
        return Fraction(0)

    def waive(self, book: str) -> Fraction:
        """Take away the items of one book and return what was left of them."""
        amount = self.debts(book)
        self.waived += amount
        self.items = [item for item in self.items if item.book != book]
        return amount


class Event:
    """Something that happened to a member on one day, for the reports.

    What is lent, returned, lost, fee, paid, waived or block; the book and
    the amount are only there where they mean something.
    """

    def __init__(self, day: int, what: str, member: str, book: str, amount: Fraction) -> None:
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.amount = amount


class Activity:
    """The sums for one line of the report about members."""

    def __init__(self) -> None:
        self.lent = 0
        self.returned = 0
        self.lost = 0
        self.fees = Fraction(0)
        self.paid = Fraction(0)
        self.waived = Fraction(0)
        self.blocks = 0

    def add(self, event: Event) -> None:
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
        elif event.what == "block":
            self.blocks += 1

    def row(self, title: str) -> list[str]:
        return [title, str(self.lent), str(self.returned), str(self.lost),
                format_amount(self.fees), format_amount(self.paid),
                format_amount(self.waived), str(self.blocks)]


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


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.output: list[str] = []
        self.events: list[Event] = []
        self.prefix = ""

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    def record(self, what: str, member: str, book: str = "",
               amount: Fraction = Fraction(0)) -> None:
        self.events.append(Event(self.calendar.today, what, member, book, amount))

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = sorts_of(command, args)
        check_form(sorts, args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            raise CommandError(f"closed on day {self.calendar.show(self.calendar.today)}")
        if command == "book" and args[0] in self.books:
            raise CommandError(f"book {args[0]} is there already")
        if command == "book":
            self.check_authors(args[2].split("+"))
        self.check_references(sorts, args)
        if command in BORROWING_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]].kind)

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
        elif command == "holiday":
            self.add_holiday(parse_day(args[0]))
        elif command == "calendar":
            days = self.calendar.next_open_days(self.calendar.today, int(args[0]))
            self.say("open: " + format_days(self.calendar, days))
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
            book = args[2] if len(args) > 2 else ""
            self.pay(self.members[args[0]], Fraction(parse_amount(args[1])), book)
        elif command == "waive":
            self.waive(self.members[args[0]], args[1])
        elif command == "bill":
            self.bill(self.members[args[0]])
        elif command == "look":
            self.look(self.books[args[0]])
        elif command == "account":
            self.account(self.members[args[0]])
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
        elif command == "dates":
            self.calendar.weeks = args[0] == "weeks"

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

    # ------------------------------------------------------------ authors

    def check_authors(self, authors: list[str]) -> None:
        for i in range(len(authors)):
            if authors[i] in authors[:i]:
                raise CommandError(f"author {authors[i]} is there twice")

    def credit(self, book: Book, author: str) -> None:
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {MOST_AUTHORS} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {join_names(book.authors)}")

    def show_author(self, author: str) -> None:
        books = [book for book in self.books_by_name() if author in book.authors]
        if not books:
            raise CommandError(f"no author {author}")
        loans = 0
        for book in books:
            line = f"{book.name}: {book.title}"
            others = [name for name in book.authors if name != author]
            if others:
                line += f", with {join_names(others)}"
            self.say(line)
            loans += book.loans
        self.say(f"{len(books)} books, lent {loans} times")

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
                 f" until day {self.calendar.show(copy.until)}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int = 0) -> None:
        """Add to the history; a day until is written behind the text."""
        member.history.append(Entry(self.calendar.today, text, until))

    def charge(self, member: Member, book: Book, fee: Fraction) -> None:
        if fee > 0:
            member.add_fee(self.calendar.today, book.name, fee)
            self.record("fee", member.name, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def pay(self, member: Member, amount: Fraction, book: str) -> None:
        """Pay the items of one book, or of all if the name is empty."""
        ending = f" for {book}" if book else ""
        owed = member.debts(book)
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{ending}")
        member.pay_off(amount, book)
        self.record("paid", member.name, amount=amount)
        rest = member.forgive_rest()
        if rest > 0:
            self.record("waived", member.name, amount=rest)
        self.note(member, f"paid {format_amount(amount)}{ending}")
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def waive(self, member: Member, book: str) -> None:
        if not member.items_for(book):
            raise CommandError(f"{member.name} owes nothing for {book}")
        waived = member.waive(book)
        self.record("waived", member.name, book, waived)
        amount = format_amount(waived)
        self.note(member, f"waived {amount} for {book}")
        self.say(f"{amount} waived")

    def bill(self, member: Member) -> None:
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            day = self.calendar.show(item.day)
            line = f"day {day}: {format_exact(item.amount)} for {item.book}"
            if item.left < item.amount:
                line += f", {format_exact(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact(member.debts())}")

    # ------------------------------------------------------------ blocks

    def check_not_blocked(self, member: Member, kind: str) -> None:
        """Check that no block keeps the member from books of this kind."""
        for key in [ALL_KINDS, kind]:
            if key in member.blocks:
                raise CommandError(f"{member.name} is blocked{for_kind(key)}"
                                   f" until day {self.calendar.show(member.blocks[key])}")

    def block(self, member: Member, days: int, kind: str) -> None:
        last = self.calendar.today + days
        if kind in member.blocks:
            last = max(last, member.blocks[kind])
        member.blocks[kind] = last
        self.record("block", member.name)
        text = f"blocked{for_kind(kind)}"
        self.note(member, text, last)
        self.say(f"{text} until day {self.calendar.show(last)}")

    def unblock(self, member: Member) -> None:
        if not member.blocks:
            raise CommandError(f"{member.name} is not blocked")
        member.blocks = {}
        self.note(member, "unblocked")

    def unblock_kind(self, member: Member, kind: str) -> None:
        if kind not in member.blocks:
            raise CommandError(f"{member.name} is not blocked for {kind}")
        del member.blocks[kind]
        self.note(member, f"unblocked for {kind}")

    # ------------------------------------------------------------ days

    def add_holiday(self, day: int) -> None:
        if day < self.calendar.today:
            raise CommandError(f"day {self.calendar.show(day)} is over")
        self.calendar.holidays.add(day)

    def go_to_day(self, day: int) -> None:
        if day <= self.calendar.today:
            raise CommandError(f"day {self.calendar.show(day)} is over")
        while self.calendar.today < day:
            self.calendar.today += 1
            self.prefix = f"day {self.calendar.show(self.calendar.today)}: "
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
            blocks = self.members[name].blocks
            for kind in sorted(blocks):
                if blocks[kind] == yesterday:
                    del blocks[kind]
                    self.say(f"{name} is not blocked{for_kind(kind)} any more")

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

    def late_fee(self, loan: Loan) -> Fraction:
        fee = self.kinds[loan.book.kind].fee
        group = self.groups[self.members[loan.member].group]
        price = Fraction(loan.book.price)
        return min(group.share(self.late_days(loan) * fee), price)

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        debts = member.debts()
        if debts > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(debts)}")
        if member.items:
            oldest = member.items[0]
            if oldest.day + OLDEST_DEBT_DAYS < self.calendar.today:
                raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                                   f" since day {self.calendar.show(oldest.day)}")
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
        self.record("lent", member.name, book.name)
        self.note(member, f"lent {book.name}", copy.until)
        self.say(f"copy {copy.number} until day {self.calendar.show(copy.until)}")

    def end_loan(self, loan: Loan) -> None:
        del self.members[loan.member].loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.calendar.today - loan.start

    def take_back(self, loan: Loan) -> None:
        member = self.members[loan.member]
        days = self.late_days(loan)
        fee = self.late_fee(loan)
        self.end_loan(loan)
        self.record("returned", member.name, loan.book.name)
        self.note(member, f"returned {loan.book.name}")
        self.charge(member, loan.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_DAYS_FORGIVEN:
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
            raise CommandError(f"day {self.calendar.show(day)} is not later")
        loan.copy.until = day
        loan.extended += 1
        self.note(self.members[loan.member], f"extended {book.name}", day)
        self.say(f"until day {self.calendar.show(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.record("lost", member.name, loan.book.name)
        self.note(member, f"lost {loan.book.name}")
        price = Fraction(loan.book.price)
        self.charge(member, loan.book, price)
        self.say(f"fee {format_amount(price)}")
        self.block(member, PENALTY_DAYS, loan.book.kind)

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
        self.say(f"{book.description()}, {book.kind}, {format_amount(Fraction(book.price))}")
        for copy in book.copies:
            if copy.state == ON_SHELF:
                self.say(f"copy {copy.number}: on the shelf")
            else:
                state = "lent to" if copy.state == LENT else "held for"
                late = copy.state == LENT and copy.until < self.calendar.today
                ending = ", late" if late else ""
                self.say(f"copy {copy.number}: {state} {copy.member}"
                         f" until day {self.calendar.show(copy.until)}{ending}")
        if book.waiting:
            self.say("waiting: " + ", ".join(book.waiting))
        self.say(f"lent {book.loans} times")

    def account(self, member: Member) -> None:
        first = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind in sorted(member.blocks):
            first += (f", blocked{for_kind(kind)}"
                      f" until day {self.calendar.show(member.blocks[kind])}")
        self.say(first)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            line = (f"{loan.book.name} copy {loan.copy.number}"
                    f" until day {self.calendar.show(loan.due())}")
            if loan.extended > 0:
                line += f", extended {loan.extended} times"
            if self.is_late(loan):
                fee = format_amount(self.late_fee(loan))
                line += f", late by {self.late_days(loan)} days, fee {fee}"
            self.say(line)
        for book in self.books_by_name():
            copy = book.held_for(member.name)
            if copy is not None:
                self.say(f"{book.name} is held until day {self.calendar.show(copy.until)}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_history(self, member: Member) -> None:
        if not member.history:
            self.say("no history")
        for entry in member.history:
            line = f"day {self.calendar.show(entry.day)}: {entry.text}"
            if entry.until > 0:
                line += f" until day {self.calendar.show(entry.until)}"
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
        """Add a point for every author of a new book whom the member knows."""
        known: set[str] = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for book in self.books.values():
            if book.name not in member.borrowed:
                count = len([author for author in book.authors if author in known])
                if count > 0:
                    points[book.name] = points.get(book.name, 0) + count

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

    def report(self, about: str, first: int, last: int) -> None:
        if last < first:
            raise CommandError(f"day {self.calendar.show(last)} is before"
                               f" day {self.calendar.show(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if about == "members":
            self.members_report(events)
        else:
            self.authors_report(events)

    def members_report(self, events: list[Event]) -> None:
        if not events:
            self.say("nothing happened")
            return
        lines: dict[str, Activity] = {}
        total = Activity()
        for event in events:
            if event.member not in lines:
                lines[event.member] = Activity()
            lines[event.member].add(event)
            total.add(event)
        rows = [["member", "lent", "returned", "lost", "fees", "paid", "waived", "blocks"]]
        rows.extend(lines[name].row(name) for name in sorted(lines))
        rows.append(total.row("total"))
        self.print_table(rows, 1)

    def authors_report(self, events: list[Event]) -> None:
        loans: dict[str, int] = {}
        fees: dict[str, Fraction] = {}
        total_loans = 0
        total_fees = Fraction(0)
        for event in events:
            if event.what != "lent" and event.what != "fee":
                continue
            authors = self.books[event.book].authors
            for author in authors:
                if author not in loans:
                    loans[author] = 0
                    fees[author] = Fraction(0)
                if event.what == "lent":
                    loans[author] += 1
                else:
                    fees[author] += event.amount / len(authors)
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
        total_fee = Fraction(0)
        for loan in loans:
            days = self.late_days(loan)
            fee = self.late_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member, loan.book.name, self.calendar.show(loan.due()), str(days), format_amount(fee)])
        rows.append(["total", "", "", str(total_days), format_amount(total_fee)])
        self.print_table(rows, 2)

    def blocked_table(self) -> None:
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            owes = format_amount(member.debts())
            for kind in sorted(member.blocks):
                title = "-" if kind == ALL_KINDS else kind
                rows.append([name, title, self.calendar.show(member.blocks[kind]), owes])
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
            row = [name, str(kind.days), str(kind.times), format_exact(kind.fee)]
            row.extend(format_exact(self.groups[group].share(kind.fee)) for group in groups)
            rows.append(row)
        self.print_table(rows, 1)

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

    def money_table(self) -> None:
        if not self.members:
            self.say("no members")
            return
        everyone = list(self.members.values())
        with_waived = any(member.waived > 0 for member in everyone)
        rows = [["group", "members", "fees", "paid", "owed"]]
        if with_waived:
            rows[0].append("waived")
        for name in sorted(self.groups):
            members = [m for m in everyone if m.group == name]
            rows.append(self.money_row(name, members, with_waived))
        rows.append(self.money_row("total", everyone, with_waived))
        self.print_table(rows, 1)

    def money_row(self, title: str, members: list[Member], with_waived: bool) -> list[str]:
        fees = sum((member.fees for member in members), Fraction(0))
        paid = sum((member.paid for member in members), Fraction(0))
        debts = sum((member.debts() for member in members), Fraction(0))
        row = [title, str(len(members)), format_amount(fees), format_amount(paid),
               format_amount(debts)]
        if with_waived:
            waived = sum((member.waived for member in members), Fraction(0))
            row.append(format_amount(waived))
        return row


# ---------------------------------------------------------------- journal


class Journal:
    """Runs commands on a library and can take the changing ones back.

    A command is taken back by building the library anew from all the
    changing commands before it.
    """

    def __init__(self) -> None:
        self.library = Library()
        self.done: list[list[str]] = []
        self.undoable = 0
        self.undone: list[list[str]] = []

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command in JOURNAL_COMMANDS:
            check_form(sorts_of(command, words[1:]), words[1:])
            if command == "undo":
                self.undo()
            elif command == "redo":
                self.redo()
            else:
                self.show_log()
            return
        self.library.execute(words)
        if command in CHANGING_COMMANDS:
            self.record(words)
            self.undone = []

    def record(self, words: list[str]) -> None:
        self.done.append(words)
        self.undoable = min(self.undoable + 1, UNDO_LIMIT)

    def repeat(self, words: list[str]) -> None:
        """Do a command again without printing what it prints."""
        mark = len(self.library.output)
        self.library.execute(words)
        self.library.output = self.library.output[:mark]

    def undo(self) -> None:
        if self.done and self.done[-1][0] == "day":
            raise CommandError("the day cannot go back")
        if self.undoable == 0:
            raise CommandError("nothing to undo")
        words = self.done.pop()
        self.undoable -= 1
        self.undone.append(words)
        printed = self.library.output
        self.library = Library()
        for earlier in self.done:
            self.repeat(earlier)
        self.library.output = printed
        self.library.say("undone: " + " ".join(words))

    def redo(self) -> None:
        if not self.undone:
            raise CommandError("nothing to redo")
        words = self.undone.pop()
        self.repeat(words)
        self.record(words)
        self.library.say("done again: " + " ".join(words))

    def show_log(self) -> None:
        count = 0
        while count < self.undoable and self.done[-1 - count][0] != "day":
            count += 1
        if count == 0:
            self.library.say("nothing to undo")
        for i in range(count):
            self.library.say(f"{i + 1}. {' '.join(self.done[-1 - i])}")


def main() -> None:
    journal = Journal()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            journal.execute(words)
        except CommandError as error:
            journal.library.say(f"line {number}: {error}")
    for line in journal.library.output:
        print(line)


main()
