"""Keep the books, members and loans of a library that lends books."""

import sys
from fractions import Fraction

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
ADVICE_LENGTH = 3
MOST_AUTHORS = 5
# Who has an open item for more days than this cannot borrow.
PATIENCE_DAYS = 30
# Who returns a loan later than by so many open days, or loses a book, is
# blocked for its kind for so many days.
LATE_DAYS_ALLOWED = 10
PENALTY_DAYS = 14
# Stands for the kind in a block that is for all kinds; it sorts before every kind.
ALL_KINDS = ""

# The fields of every command. "..." after the last one means one or more,
# and a last one in [ ] can be missing.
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
    "dates": "DATES",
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
    "advise": "MEMBER",
    "trail": "MEMBER MEMBER",
    "late": "",
    "shelf": "",
    "popular": "N",
    "author": "AUTHOR",
    "authors": "",
    "kinds": "",
    "money": "",
    "rates": "",
    "blocked": "",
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

# The first and the last day that can be named in a field.
DAYS_RANGE = (1, 9999)

# All money is counted in hundredths, exactly, so amounts are fractions.
NO_MONEY = Fraction(0)
# The smallest amount for every field with an AMOUNT.
AMOUNT_FIELDS = {"LIMIT": 0, "PRICE": 1, "PAYMENT": 1}
LARGEST_AMOUNT = 999999
# A FEE can be for so many days.
FEE_DAYS = (1, 99)

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay",
                 "waive"]

# These are not possible for a blocked member, who is their first field.
# Their second field is the book.
BORROWER_COMMANDS = ["lend", "reserve"]

# These change the library and can be taken back.
CHANGING_COMMANDS = ["kind", "group", "book", "copies", "remove", "member", "weekday",
                     "holiday", "day", "lend", "return", "extend", "lost", "reserve",
                     "cancel", "pay", "block", "unblock", "credit", "waive", "dates"]
# These work on the changing commands that were done before.
JOURNAL_COMMANDS = ["undo", "redo", "log"]
# So many of the last changing commands can be taken back.
MOST_UNDOS = 20

ON_SHELF = "shelf"
LENT = "lent"
HELD = "held"

# What an event can be; these are also the columns of the report about members.
LENDING = "lent"
RETURN = "returned"
LOSS = "lost"
FEE = "fees"
PAYMENT = "paid"
WAIVER = "waived"
BLOCK = "blocks"
ACTIONS = [LENDING, RETURN, LOSS, FEE, PAYMENT, WAIVER, BLOCK]
# These are about money, the others are only counted.
MONEY_ACTIONS = [FEE, PAYMENT, WAIVER]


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
    """Return the day from a number or wWEEK.WEEKDAY, or -1 if it is neither."""
    low, high = DAYS_RANGE
    if not field.startswith("w"):
        return int(field) if in_range(field, low, high) else -1
    if "." not in field:
        return -1
    point = field.index(".")
    week = field[1:point]
    weekday = field[point + 1:]
    if not in_range(week, 1, high) or not in_range(weekday, 1, WEEK):
        return -1
    day = (int(week) - 1) * WEEK + int(weekday)
    return day if day <= high else -1


def parse_amount(field: str) -> Fraction:
    """Return the amount, or -1 if the field is not one."""
    whole = field
    cents = "00"
    if "." in field:
        point = field.index(".")
        whole = field[:point]
        cents = field[point + 1:]
    if not in_range(whole, 0, 9999) or len(cents) != 2 or not is_number(cents):
        return Fraction(-1)
    return Fraction(int(whole) * 100 + int(cents))


def parse_fee(field: str) -> Fraction:
    """Return the fee for one day from AMOUNT or AMOUNT/N, or -1 if it is neither."""
    amount = field
    days = "1"
    if "/" in field:
        slash = field.index("/")
        amount = field[:slash]
        days = field[slash + 1:]
    low, high = FEE_DAYS
    if parse_amount(amount) < 0 or not in_range(days, low, high):
        return Fraction(-1)
    return parse_amount(amount) / int(days)


def format_amount(amount: Fraction) -> str:
    """Write an amount as "0.50", rounded down to whole hundredths."""
    cents = amount.numerator // amount.denominator
    return f"{cents // 100}.{cents % 100:02d}"


def format_exact_amount(amount: Fraction) -> str:
    """Write an amount as "0.50", or "0.50+1/2" with a part of a hundredth."""
    text = format_amount(amount)
    rest = amount - amount.numerator // amount.denominator
    if rest > 0:
        text += f"+{rest.numerator}/{rest.denominator}"
    return text


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "AUTHORS":
        names = field.split("+")
        return len(names) <= MOST_AUTHORS and all(name != "" and is_name(name) for name in names)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort == "DAY":
        return parse_day(field) >= 0
    if sort == "DATES":
        return field == "weeks" or field == "numbers"
    if sort in AMOUNT_FIELDS:
        return AMOUNT_FIELDS[sort] <= parse_amount(field) <= LARGEST_AMOUNT
    if sort == "FEE":
        return parse_fee(field) >= 0
    if sort == "STATE":
        return field == "open" or field == "closed"
    if sort == "SUBJECT":
        return field == "members" or field == "authors"
    return True


def expected_fields(command: str, count: int) -> list[str]:
    """Return the sorts of the fields of a command that has so many fields."""
    sorts = FORMS[command].split()
    if sorts and sorts[-1].startswith("["):
        optional = sorts.pop()[1:-1]
        if count > len(sorts):
            sorts.append(optional)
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


def format_authors(authors: list[str]) -> str:
    """Write authors as "a", "a and b" or "a, b and c"."""
    if len(authors) == 1:
        return authors[0]
    return ", ".join(authors[:-1]) + " and " + authors[-1]


def check_twice(authors: list[str]) -> None:
    """Check that no author is there twice."""
    seen: set[str] = set()
    for author in authors:
        if author in seen:
            raise CommandError(f"author {author} is there twice")
        seen.add(author)


def for_kind(kind: str) -> str:
    """Write what a block is for, to follow the word "blocked"."""
    return "" if kind == ALL_KINDS else f" for {kind}"


# ---------------------------------------------------------------- calendar


class Calendar:
    """Knows the present day and on which days the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.open_weekdays = [True] * WEEK
        self.holidays: set[int] = set()
        # Whether days are printed as wWEEK.WEEKDAY, not as numbers.
        self.in_weeks = False

    def format_day(self, day: int) -> str:
        """Write a day in the form that days are printed in now."""
        if not self.in_weeks:
            return str(day)
        return f"w{(day - 1) // WEEK + 1}.{(day - 1) % WEEK + 1}"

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
        # The fee for one open day.
        self.fee = fee


class Group:
    def __init__(self, most: int, percent: int, limit: Fraction) -> None:
        self.most = most
        self.percent = percent
        self.limit = limit

    def share(self, fee: Fraction) -> Fraction:
        """Return the part of a fee that the members of this group pay."""
        return fee * self.percent / 100


class Copy:
    """One copy of a book; member and until are for lent and held ones."""

    def __init__(self, number: int) -> None:
        self.number = number
        self.state = ON_SHELF
        self.member = ""
        self.until = 0


class Book:
    def __init__(self, name: str, kind: str, authors: list[str], price: Fraction, title: str) -> None:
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

    def is_reserved_for(self, member: str) -> bool:
        """Tell if a member is in the line or a copy is held for him."""
        return member in self.waiting or self.held_for(member) is not None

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
    """A fee that a member has not paid completely."""

    def __init__(self, day: int, book: str, amount: Fraction) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Note:
    """A line of the history of a member; it is written out when it is shown."""

    def __init__(self, day: int, text: str, until: int | None) -> None:
        self.day = day
        self.text = text
        # The day up to which something holds, or None if there is none.
        self.until = until


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        # The open items, the oldest one first.
        self.items: list[Item] = []
        self.fees = NO_MONEY
        self.paid = NO_MONEY
        self.waived = NO_MONEY
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Note] = []
        # The last day of every block that is not over, by the kind it is for.
        self.blocks: dict[str, int] = {}

    def debts(self) -> Fraction:
        return sum((item.left for item in self.items), NO_MONEY)

    def debts_for(self, book: str) -> Fraction:
        return sum((item.left for item in self.items if item.book == book), NO_MONEY)

    def settle(self, amount: Fraction, book: str) -> None:
        """Take an amount off the items of a book, or of all books if it is ""."""
        for item in self.items:
            if book == "" or item.book == book:
                part = min(amount, item.left)
                item.left -= part
                amount -= part
        self.items = [item for item in self.items if item.left > 0]


class Event:
    """Something that was done for a member, for the reports."""

    def __init__(self, day: int, action: str, member: str, book: str, amount: Fraction) -> None:
        self.day = day
        self.action = action
        self.member = member
        # "" if it is not about a single book.
        self.book = book
        # The money, or 1 for an action that is only counted.
        self.amount = amount


class Activity:
    """The sums of the events for one line of a report."""

    def __init__(self) -> None:
        self.sums = {action: Fraction(0) for action in ACTIONS}

    def add(self, action: str, amount: Fraction) -> None:
        self.sums[action] += amount

    def cells(self, actions: list[str]) -> list[str]:
        """Write the sums of these actions."""
        return [format_amount(self.sums[action]) if action in MONEY_ACTIONS
                else str(self.sums[action].numerator) for action in actions]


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
        # Everything that the reports are about, the oldest event first.
        self.events: list[Event] = []
        self.output: list[str] = []
        self.prefix = ""

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = expected_fields(command, len(args))
        check_form(sorts, args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            today = self.calendar.format_day(self.calendar.today)
            raise CommandError(f"closed on day {today}")
        if command == "book" and args[0] in self.books:
            raise CommandError(f"book {args[0]} is there already")
        if command == "book":
            check_twice(args[2].split("+"))
        self.check_references(sorts, args)
        if command in BORROWER_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]])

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
            self.calendar.in_weeks = args[0] == "weeks"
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
            self.pay(self.members[args[0]], parse_amount(args[1]), book)
        elif command == "waive":
            self.waive(self.members[args[0]], args[1])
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
        elif command == "author":
            self.works_of(args[0])
        elif command == "authors":
            self.totals_table("author")
        elif command == "kinds":
            self.totals_table("kind")
        elif command == "money":
            self.money_table()
        elif command == "rates":
            self.rates_table()
        elif command == "blocked":
            self.blocked_table()
        elif command == "report":
            self.report(args[0], parse_day(args[1]), parse_day(args[2]))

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

    def check_not_blocked(self, member: Member, book: Book) -> None:
        """Check that no block stops a member from borrowing this book."""
        for kind in [ALL_KINDS, book.kind]:
            if kind in member.blocks:
                until = self.calendar.format_day(member.blocks[kind])
                raise CommandError(f"{member.name} is blocked{for_kind(kind)}"
                                   f" until day {until}")

    def books_by_name(self) -> list[Book]:
        return [self.books[name] for name in sorted(self.books)]

    def members_by_name(self) -> list[Member]:
        return [self.members[name] for name in sorted(self.members)]

    # ------------------------------------------------------------ the stock

    def add_book(self, args: list[str]) -> None:
        title = " ".join(args[5:])
        book = Book(args[0], args[1], args[2].split("+"), parse_amount(args[3]), title)
        self.books[book.name] = book
        self.add_copies(book, int(args[4]))

    def credit(self, book: Book, author: str) -> None:
        """Add an author at the end of the authors of a book."""
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {len(book.authors)} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {format_authors(book.authors)}")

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
        until = self.calendar.format_day(copy.until)
        self.say(f"copy {copy.number} of {book.name} held for {copy.member} until day {until}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int | None = None) -> None:
        member.history.append(Note(self.calendar.today, text, until))

    def record(self, action: str, member: Member, book: str, amount: Fraction) -> None:
        """Keep an event with an amount of money for the reports."""
        self.events.append(Event(self.calendar.today, action, member.name, book, amount))

    def record_one(self, action: str, member: Member, book: str) -> None:
        """Keep an event that is only counted for the reports."""
        self.record(action, member, book, Fraction(1))

    def charge(self, member: Member, book: Book, fee: Fraction) -> None:
        if fee > 0:
            member.items.append(Item(self.calendar.today, book.name, fee))
            member.fees += fee
            self.record(FEE, member, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def pay(self, member: Member, amount: Fraction, book: str) -> None:
        """Take money for the items of a book, or of all books if it is ""."""
        debts = member.debts() if book == "" else member.debts_for(book)
        purpose = "" if book == "" else f" for {book}"
        if amount > debts:
            raise CommandError(f"{member.name} owes only {format_amount(debts)}{purpose}")
        member.settle(amount, book)
        member.paid += amount
        self.record(PAYMENT, member, book, amount)
        self.forgive_rest(member)
        self.note(member, f"paid {format_amount(amount)}{purpose}")
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def forgive(self, member: Member, amount: Fraction, book: str) -> None:
        """Waive an amount for the items of a book, or of all books if it is ""."""
        member.settle(amount, book)
        member.waived += amount
        self.record(WAIVER, member, book, amount)

    def forgive_rest(self, member: Member) -> None:
        """Waive all debts if they are less than what can be paid."""
        rest = member.debts()
        if 0 < rest < 1:
            self.forgive(member, rest, "")

    def waive(self, member: Member, book: str) -> None:
        amount = member.debts_for(book)
        if amount == 0:
            raise CommandError(f"{member.name} owes nothing for {book}")
        self.forgive(member, amount, book)
        self.note(member, f"waived {format_amount(amount)} for {book}")
        self.say(f"{format_amount(amount)} waived")

    def block(self, member: Member, days: int, kind: str) -> None:
        """Block a member for a kind of books, or for all kinds."""
        until = max(member.blocks.get(kind, 0), self.calendar.today + days)
        member.blocks[kind] = until
        self.record_one(BLOCK, member, "")
        text = f"blocked{for_kind(kind)}"
        self.note(member, text, until)
        self.say(f"{text} until day {self.calendar.format_day(until)}")

    def unblock(self, member: Member) -> None:
        """End all blocks of a member."""
        if not member.blocks:
            raise CommandError(f"{member.name} is not blocked")
        member.blocks.clear()
        self.note(member, "unblocked")

    def unblock_kind(self, member: Member, kind: str) -> None:
        if kind not in member.blocks:
            raise CommandError(f"{member.name} is not blocked for {kind}")
        del member.blocks[kind]
        self.note(member, f"unblocked for {kind}")

    # ------------------------------------------------------------ days

    def add_holiday(self, day: int) -> None:
        if day < self.calendar.today:
            raise CommandError(f"day {self.calendar.format_day(day)} is over")
        self.calendar.holidays.add(day)

    def go_to_day(self, day: int) -> None:
        if day <= self.calendar.today:
            raise CommandError(f"day {self.calendar.format_day(day)} is over")
        while self.calendar.today < day:
            self.calendar.today += 1
            self.prefix = f"day {self.calendar.format_day(self.calendar.today)}: "
            self.begin_day()
        self.prefix = ""

    def begin_day(self) -> None:
        yesterday = self.calendar.today - 1
        for book in self.books_by_name():
            for copy in book.copies:
                if copy.state == HELD and copy.until == yesterday:
                    self.say(f"{copy.member} did not come for {book.name}")
                    self.free_copy(book, copy)
        for member in self.members_by_name():
            for title in sorted(member.loans):
                if member.loans[title].due() == yesterday:
                    self.say(f"{title} of {member.name} is late")
        for member in self.members_by_name():
            for kind in sorted(member.blocks):
                if member.blocks[kind] == yesterday:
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

    def late_fee(self, loan: Loan) -> Fraction:
        group = self.groups[self.members[loan.member].group]
        fee = group.share(self.kinds[loan.book.kind].fee)
        return min(fee * self.late_days(loan), loan.book.price)

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts() > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        if member.items:
            oldest = member.items[0]
            if oldest.day + PATIENCE_DAYS < self.calendar.today:
                since = self.calendar.format_day(oldest.day)
                raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                                   f" since day {since}")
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
        self.record_one(LENDING, member, book.name)
        self.note(member, f"lent {book.name}", copy.until)
        self.say(f"copy {copy.number} until day {self.calendar.format_day(copy.until)}")

    def end_loan(self, loan: Loan) -> None:
        del self.members[loan.member].loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.calendar.today - loan.start

    def take_back(self, loan: Loan) -> None:
        member = self.members[loan.member]
        days = self.late_days(loan)
        fee = self.late_fee(loan)
        self.end_loan(loan)
        self.record_one(RETURN, member, loan.book.name)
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
            raise CommandError(f"day {self.calendar.format_day(day)} is not later")
        loan.copy.until = day
        loan.extended += 1
        self.note(self.members[loan.member], f"extended {book.name}", day)
        self.say(f"until day {self.calendar.format_day(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.record_one(LOSS, member, loan.book.name)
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
                until = self.calendar.format_day(copy.until)
                self.say(f"copy {copy.number}: {state} {copy.member}"
                         f" until day {until}{ending}")
        if book.waiting:
            self.say("waiting: " + ", ".join(book.waiting))
        self.say(f"lent {book.loans} times")

    def account(self, member: Member) -> None:
        line = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind in sorted(member.blocks):
            until = self.calendar.format_day(member.blocks[kind])
            line += f", blocked{for_kind(kind)} until day {until}"
        self.say(line)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            due = self.calendar.format_day(loan.due())
            line = f"{loan.book.name} copy {loan.copy.number} until day {due}"
            if loan.extended > 0:
                line += f", extended {loan.extended} times"
            if self.is_late(loan):
                fee = format_amount(self.late_fee(loan))
                line += f", late by {self.late_days(loan)} days, fee {fee}"
            self.say(line)
        for book in self.books_by_name():
            copy = book.held_for(member.name)
            if copy is not None:
                until = self.calendar.format_day(copy.until)
                self.say(f"{book.name} is held until day {until}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def bill(self, member: Member) -> None:
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            day = self.calendar.format_day(item.day)
            line = f"day {day}: {format_exact_amount(item.amount)} for {item.book}"
            if item.left < item.amount:
                line += f", {format_exact_amount(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact_amount(member.debts())}")

    def show_history(self, member: Member) -> None:
        if not member.history:
            self.say("no history")
        for note in member.history:
            line = f"day {self.calendar.format_day(note.day)}: {note.text}"
            if note.until is not None:
                line += f" until day {self.calendar.format_day(note.until)}"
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

    def works_of(self, author: str) -> None:
        books = [book for book in self.books_by_name() if author in book.authors]
        if not books:
            raise CommandError(f"no author {author}")
        for book in books:
            line = f"{book.name}: {book.title}"
            others = [other for other in book.authors if other != author]
            if others:
                line += f", with {format_authors(others)}"
            self.say(line)
        loans = sum(book.loans for book in books)
        self.say(f"{len(books)} books, lent {loans} times")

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
        """Give points to new books by authors whom the member has borrowed."""
        known: set[str] = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for book in self.books.values():
            if book.name in member.borrowed:
                continue
            shared = len([author for author in book.authors if author in known])
            if shared > 0:
                points[book.name] = points.get(book.name, 0) + shared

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
        total_fee = NO_MONEY
        for loan in loans:
            days = self.late_days(loan)
            fee = self.late_fee(loan)
            total_days += days
            total_fee += fee
            due = self.calendar.format_day(loan.due())
            rows.append([loan.member, loan.book.name, due, str(days), format_amount(fee)])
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
        rows = [["group", "members", "fees", "paid", "owed", "waived"]]
        everyone = list(self.members.values())
        for name in sorted(self.groups):
            rows.append(self.money_row(name, [m for m in everyone if m.group == name]))
        rows.append(self.money_row("total", everyone))
        if all(member.waived == 0 for member in everyone):
            rows = [row[:-1] for row in rows]
        self.print_table(rows, 1)

    def money_row(self, title: str, members: list[Member]) -> list[str]:
        fees = sum((member.fees for member in members), NO_MONEY)
        paid = sum((member.paid for member in members), NO_MONEY)
        debts = sum((member.debts() for member in members), NO_MONEY)
        waived = sum((member.waived for member in members), NO_MONEY)
        return [title, str(len(members)), format_amount(fees), format_amount(paid),
                format_amount(debts), format_amount(waived)]

    def rates_table(self) -> None:
        if not self.kinds:
            self.say("no kinds")
            return
        groups = sorted(self.groups)
        rows = [["kind", "days", "times", "fee"] + groups]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            fees = [kind.fee] + [self.groups[group].share(kind.fee) for group in groups]
            rows.append([name, str(kind.days), str(kind.times)] + [format_exact_amount(fee) for fee in fees])
        self.print_table(rows, 1)

    def blocked_table(self) -> None:
        rows = [["member", "kind", "until", "owes"]]
        for member in self.members_by_name():
            for kind in sorted(member.blocks):
                title = "-" if kind == ALL_KINDS else kind
                until = self.calendar.format_day(member.blocks[kind])
                rows.append([member.name, title, until,
                             format_amount(member.debts())])
        if len(rows) == 1:
            self.say("nobody is blocked")
            return
        self.print_table(rows, 2)

    # ------------------------------------------------------------ reports

    def report(self, subject: str, first: int, last: int) -> None:
        """Report about members or authors, from the first to the last day."""
        if last < first:
            raise CommandError(f"day {self.calendar.format_day(last)} is before"
                               f" day {self.calendar.format_day(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.report_members(events)
        else:
            self.report_authors(events)

    def report_members(self, events: list[Event]) -> None:
        lines: dict[str, Activity] = {}
        total = Activity()
        for event in events:
            lines.setdefault(event.member, Activity()).add(event.action, event.amount)
            total.add(event.action, event.amount)
        self.print_report(["member"] + ACTIONS, lines, total, ACTIONS)

    def report_authors(self, events: list[Event]) -> None:
        actions = [LENDING, FEE]
        lines: dict[str, Activity] = {}
        total = Activity()
        for event in events:
            if event.action not in actions:
                continue
            total.add(event.action, event.amount)
            authors = self.books[event.book].authors
            # A loan counts fully for each author, a fee is divided among them.
            share = event.amount / len(authors) if event.action == FEE else event.amount
            for author in authors:
                lines.setdefault(author, Activity()).add(event.action, share)
        self.print_report(["author", "loans", "fees"], lines, total, actions)

    def print_report(self, titles: list[str], lines: dict[str, Activity], total: Activity,
                     actions: list[str]) -> None:
        """Print the sums of these actions for every name, and the total."""
        if not lines:
            self.say("nothing happened")
            return
        rows = [titles]
        for name in sorted(lines):
            rows.append([name] + lines[name].cells(actions))
        rows.append(["total"] + total.cells(actions))
        self.print_table(rows, 1)


# ---------------------------------------------------------------- journal


class Journal:
    """Keeps the changing commands, so that they can be taken back.

    The library is only changed by these commands, so it is as it was before
    one of them when all those before it are done again on a new library.
    """

    def __init__(self) -> None:
        self.library = Library()
        # All changing commands that are in effect, the oldest one first.
        self.done: list[list[str]] = []
        # Those taken back, the one taken back last at the end.
        self.undone: list[list[str]] = []
        # So many at the end of done can be taken back; none before a day command.
        self.takeable = 0

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command in JOURNAL_COMMANDS:
            check_form(FORMS[command].split(), words[1:])
            if command == "undo":
                self.undo()
            elif command == "redo":
                self.redo()
            else:
                self.log()
            return
        self.library.execute(words)
        if command in CHANGING_COMMANDS:
            self.keep(words)
            self.undone = []

    def keep(self, words: list[str]) -> None:
        """Note a changing command that has just been done."""
        self.done.append(words)
        if words[0] == "day":
            self.takeable = 0
        else:
            self.takeable = min(self.takeable + 1, MOST_UNDOS)

    def undo(self) -> None:
        if self.done and self.done[-1][0] == "day":
            raise CommandError("the day cannot go back")
        if self.takeable == 0:
            raise CommandError("nothing to undo")
        words = self.done.pop()
        self.takeable -= 1
        self.undone.append(words)
        self.rebuild()
        self.library.say("undone: " + " ".join(words))

    def redo(self) -> None:
        if not self.undone:
            raise CommandError("nothing to redo")
        words = self.undone.pop()
        output = self.library.output
        # What the command prints is not printed again.
        self.library.output = []
        self.library.execute(words)
        self.library.output = output
        self.keep(words)
        self.library.say("done again: " + " ".join(words))

    def rebuild(self) -> None:
        """Make the library again from the commands that are in effect."""
        library = Library()
        for words in self.done:
            library.execute(words)
        # What was printed before stays; what was printed just now does not count.
        library.output = self.library.output
        self.library = library

    def log(self) -> None:
        if self.takeable == 0:
            self.library.say("nothing to undo")
        for number in range(1, self.takeable + 1):
            self.library.say(f"{number}. " + " ".join(self.done[len(self.done) - number]))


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
