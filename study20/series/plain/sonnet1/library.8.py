"""Keep the books, members and loans of a library that lends books."""

import sys
from copy import deepcopy
from fractions import Fraction

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
LAST_DAY = 9999  # the highest day that can be given
ADVICE_LENGTH = 3
MOST_AUTHORS = 5
# An open item older than this many days stops further loans.
CREDIT_DAYS = 30
UNDO_LIMIT = 20
# A return later than this many open days, or a loss, blocks the member.
LATE_LIMIT = 10
PENALTY_DAYS = 14
# Stands for the kind in a block for all kinds; it sorts before every name.
ALL_KINDS = ""
# The columns of the report about members, each with the events it is about.
# Events with money are added up, the others are counted.
REPORT_COLUMNS = [
    ("lent", "lent"), ("returned", "returned"), ("lost", "lost"), ("fees", "fee"),
    ("paid", "paid"), ("waived", "waived"), ("blocks", "block"),
]
MONEY_EVENTS = ["fee", "paid", "waived"]

# The fields of every command. "..." after the last one means one or more.
FORMS = {
    "kind": "NAME DAYS TIMES DAYFEE",
    "group": "NAME MOST PERCENT LIMIT",
    "book": "NAME KIND AUTHORS PRICE COUNT WORD ...",
    "copies": "BOOK COUNT",
    "credit": "BOOK AUTHOR",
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
    "waive": "MEMBER BOOK",
    "bill": "MEMBER",
    "block": "MEMBER DAYS [KIND]",
    "unblock": "MEMBER [KIND]",
    "blocked": "",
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
    "report": "SUBJECT DAY DAY",
    "rates": "",
    "dates": "STYLE",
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

# The smallest amount for every field with money, in hundredths.
AMOUNT_FIELDS = {"LIMIT": 0, "PRICE": 1, "PAYMENT": 1}
LARGEST_AMOUNT = 999999
# A fee can be an amount for so many days, at most this many.
MOST_FEE_DAYS = 99

# An amount of money in hundredths; fees can have fractions of one.
Amount = int | Fraction

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive"]

# Only these can be taken back.
CHANGING_COMMANDS = [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday",
    "day", "lend", "return", "extend", "lost", "reserve", "cancel", "pay",
    "block", "unblock", "credit", "waive", "dates",
]

# A blocked member cannot do these.
BORROW_COMMANDS = ["lend", "reserve"]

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


def first_repeated(names: list[str]) -> str | None:
    """Return the first name from the left that has been there before."""
    for i, name in enumerate(names):
        if name in names[:i]:
            return name
    return None


def format_authors(authors: list[str]) -> str:
    """Write names as "a", "a and b" or "a, b and c"."""
    if len(authors) == 1:
        return authors[0]
    return ", ".join(authors[:-1]) + " and " + authors[-1]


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


def parse_day_fee(field: str) -> Fraction | None:
    """Return the fee for one day from AMOUNT or AMOUNT/N, or None."""
    amount, slash, days = field.partition("/")
    cents = parse_amount(amount)
    if not 0 <= cents <= LARGEST_AMOUNT:
        return None
    if not slash:
        return Fraction(cents)
    if not in_range(days, 1, MOST_FEE_DAYS):
        return None
    return Fraction(cents, int(days))


def format_amount(cents: Amount) -> str:
    """Write the whole hundredths of an amount; the rest is left out."""
    whole = int(cents // 1)
    return f"{whole // 100}.{whole % 100:02d}"


def format_exact(cents: Amount) -> str:
    """Write an amount exactly; what is less than a hundredth follows a +."""
    text = format_amount(cents)
    rest = cents % 1
    if rest:
        text += f"+{rest.numerator}/{rest.denominator}"
    return text


def parse_day(field: str) -> int | None:
    """Return the day from a number or from wWEEK.WEEKDAY, or None."""
    if field.startswith("w"):
        week, _, weekday = field[1:].partition(".")
        if not (in_range(week, 1, LAST_DAY) and in_range(weekday, 1, WEEK)):
            return None
        day = (int(week) - 1) * WEEK + int(weekday)
        return day if day <= LAST_DAY else None
    return int(field) if in_range(field, 1, LAST_DAY) else None


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "AUTHORS":
        return is_author_list(field)
    if sort == "DAYFEE":
        return parse_day_fee(field) is not None
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort in AMOUNT_FIELDS:
        return AMOUNT_FIELDS[sort] <= parse_amount(field) <= LARGEST_AMOUNT
    if sort == "DAY":
        return parse_day(field) is not None
    if sort == "STYLE":
        return field == "weeks" or field == "numbers"
    if sort == "SUBJECT":
        return field == "members" or field == "authors"
    if sort == "STATE":
        return field == "open" or field == "closed"
    return True


def fields_of(form: str, count: int) -> list[str]:
    """Split a form; a last field in [] is left out if it is not given."""
    sorts = form.split()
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


# ---------------------------------------------------------------- calendar


class Calendar:
    """Knows the present day and on which days the library is open."""

    def __init__(self) -> None:
        self.today = 1
        self.open_weekdays = [True] * WEEK
        self.holidays: set[int] = set()
        self.in_weeks = False  # how days are printed

    def name(self, day: int) -> str:
        """Write a day in the way that is set."""
        if not self.in_weeks:
            return str(day)
        week, weekday = divmod(day - 1, WEEK)
        return f"w{week + 1}.{weekday + 1}"

    def format_days(self, days: list[int]) -> str:
        """Write days in order, with those that follow each other as FIRST-LAST."""
        parts: list[str] = []
        start = 0
        for i in range(len(days)):
            if i + 1 < len(days) and days[i + 1] == days[i] + 1:
                continue
            if start == i:
                parts.append(self.name(days[i]))
            else:
                parts.append(f"{self.name(days[start])}-{self.name(days[i])}")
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


def for_kind(kind: str) -> str:
    """Name the kind of a block in a line; nothing for all kinds."""
    return "" if kind == ALL_KINDS else f" for {kind}"


# ---------------------------------------------------------------- records


class Kind:
    def __init__(self, days: int, times: int, fee: Fraction) -> None:
        self.days = days
        self.times = times
        self.fee = fee  # for one open day


class Group:
    def __init__(self, most: int, percent: int, limit: int) -> None:
        self.most = most
        self.percent = percent
        self.limit = limit

    def share(self, fee: Amount) -> Fraction:
        """Return the part of a fee that members of this group pay."""
        return Fraction(fee) * self.percent / 100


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
    """A fee that is not paid completely; left is what is still owed."""

    def __init__(self, day: int, book: str, amount: Amount) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        # The open items, the oldest first.
        self.items: list[Item] = []
        self.fees: Amount = 0
        self.paid = 0
        self.waived: Amount = 0
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        # Day, text and, if the text ends with "day ", the day that follows it.
        self.history: list[tuple[int, str, int | None]] = []
        # The last day of every block that still holds, by kind.
        self.blocks: dict[str, int] = {}

    @property
    def debts(self) -> Amount:
        return sum(item.left for item in self.items)

    def items_for(self, book: str) -> list[Item]:
        return [item for item in self.items if item.book == book]

    def settle(self, items: list[Item], amount: Amount) -> None:
        """Take the amount off these items, one after the other."""
        for item in items:
            part = min(amount, item.left)
            item.left -= part
            amount -= part
        self.items = [item for item in self.items if item.left > 0]

    def forgive_crumbs(self) -> Amount:
        """Waive debts that are too small to be paid: less than a hundredth.

        Return what was waived, which is 0 if there was nothing of that sort.
        """
        rest = self.debts
        if rest >= 1:
            return 0
        self.waived += rest
        self.items = []
        return rest


class Event:
    """Something that happened on a day, kept for the reports."""

    def __init__(self, day: int, what: str, member: str, book: str, amount: Amount) -> None:
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.amount = amount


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


# ---------------------------------------------------------------- journal


# Everything that the changing commands can change.
State = tuple[Calendar, dict[str, Kind], dict[str, Group], dict[str, Book], dict[str, Member],
              list[Event]]


def begins_day(command: str) -> bool:
    """Tell if a command cannot be taken back because a day began with it."""
    return command.split()[0] == "day"


class Journal:
    """Remembers changing commands so they can be taken back and done again."""

    def __init__(self) -> None:
        # The command and the state before it, the last one at the end. The
        # state is dropped when the command can no longer be taken back.
        self.done: list[tuple[str, State | None]] = []
        # The command and the state after it, the last one taken back at the end.
        self.undone: list[tuple[str, State]] = []

    def record(self, command: str, before: State) -> None:
        self.done.append((command, before))
        if len(self.done) > UNDO_LIMIT:
            self.done[-UNDO_LIMIT - 1] = (self.done[-UNDO_LIMIT - 1][0], None)
        self.undone.clear()

    def undo(self, present: State) -> tuple[str, State]:
        """Return the command taken back and the state to go back to."""
        if self.done and begins_day(self.done[-1][0]):
            raise CommandError("the day cannot go back")
        if not self.done or self.done[-1][1] is None:
            raise CommandError("nothing to undo")
        command, before = self.done.pop()
        self.undone.append((command, present))
        return command, before

    def redo(self, present: State) -> tuple[str, State]:
        """Return the command done again and the state after it."""
        if not self.undone:
            raise CommandError("nothing to redo")
        command, after = self.undone.pop()
        self.done.append((command, present))
        return command, after

    def commands(self) -> list[str]:
        """Return what can be taken back, the last one first."""
        commands: list[str] = []
        for command, before in reversed(self.done):
            if before is None or begins_day(command):
                break
            commands.append(command)
        return commands


# ---------------------------------------------------------------- library


class Library:
    def __init__(self) -> None:
        self.calendar = Calendar()
        self.kinds: dict[str, Kind] = {}
        self.groups: dict[str, Group] = {}
        self.books: dict[str, Book] = {}
        self.members: dict[str, Member] = {}
        self.events: list[Event] = []
        self.journal = Journal()
        self.output: list[str] = []
        self.prefix = ""

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    # ------------------------------------------------------------ commands

    def state(self) -> State:
        return (self.calendar, self.kinds, self.groups, self.books, self.members,
                self.events)

    def restore(self, state: State) -> None:
        (self.calendar, self.kinds, self.groups, self.books, self.members,
         self.events) = state

    def execute(self, words: list[str]) -> None:
        """Do one command and remember it if it can be taken back."""
        if words[0] not in CHANGING_COMMANDS:
            self.perform(words)
            return
        before = deepcopy(self.state())
        self.perform(words)
        self.journal.record(" ".join(words), before)

    def perform(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = fields_of(FORMS[command], len(args))
        check_form(sorts, args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            raise CommandError(f"closed on day {self.calendar.name(self.calendar.today)}")
        if command == "book" and args[0] in self.books:
            raise CommandError(f"book {args[0]} is there already")
        if command == "book":
            repeated = first_repeated(args[2].split("+"))
            if repeated is not None:
                raise CommandError(f"author {repeated} is there twice")
        self.check_references(sorts, args)
        if command in BORROW_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]].kind)

        if command == "kind":
            self.kinds[args[0]] = Kind(int(args[1]), int(args[2]), parse_day_fee(args[3]))
        elif command == "group":
            self.groups[args[0]] = Group(int(args[1]), int(args[2]), parse_amount(args[3]))
        elif command == "book":
            self.add_book(args)
        elif command == "copies":
            self.add_copies(self.books[args[0]], int(args[1]))
        elif command == "credit":
            self.credit(self.books[args[0]], args[1])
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
            book = args[2] if len(args) > 2 else None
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
        elif command == "blocked":
            self.blocked_table()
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
            self.show_author(args[0])
        elif command == "authors":
            self.totals_table("author")
        elif command == "kinds":
            self.totals_table("kind")
        elif command == "money":
            self.money_table()
        elif command == "report":
            self.report(args[0], parse_day(args[1]), parse_day(args[2]))
        elif command == "dates":
            self.calendar.in_weeks = args[0] == "weeks"
        elif command == "rates":
            self.rates_table()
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

    # ------------------------------------------------------------ mistakes

    def undo(self) -> None:
        command, state = self.journal.undo(self.state())
        self.restore(state)
        self.say(f"undone: {command}")

    def redo(self) -> None:
        command, state = self.journal.redo(self.state())
        self.restore(state)
        self.say(f"done again: {command}")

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

    def credit(self, book: Book, author: str) -> None:
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {len(book.authors)} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {format_authors(book.authors)}")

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
                 f" until day {self.calendar.name(copy.until)}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int | None = None) -> None:
        member.history.append((self.calendar.today, text, until))

    def record(self, what: str, member: Member, book: str = "",
               amount: Amount = 0) -> None:
        self.events.append(Event(self.calendar.today, what, member.name, book, amount))

    def charge(self, member: Member, book: Book, fee: Amount) -> None:
        if fee > 0:
            member.items.append(Item(self.calendar.today, book.name, fee))
            member.fees += fee
            self.record("fee", member, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    # ------------------------------------------------------------ bills

    def pay(self, member: Member, amount: int, book: str | None) -> None:
        """Pay the items of one book, or of all books if book is None."""
        items = member.items if book is None else member.items_for(book)
        ending = "" if book is None else f" for {book}"
        owed = sum(item.left for item in items)
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{ending}")
        member.settle(items, amount)
        member.paid += amount
        self.record("paid", member, amount=amount)
        rest = member.forgive_crumbs()
        if rest:
            self.record("waived", member, amount=rest)
        self.note(member, f"paid {format_amount(amount)}{ending}")
        self.say(f"{member.name} owes {format_amount(member.debts)}")

    def waive(self, member: Member, book: str) -> None:
        items = member.items_for(book)
        if not items:
            raise CommandError(f"{member.name} owes nothing for {book}")
        owed = sum(item.left for item in items)
        member.settle(items, owed)
        member.waived += owed
        self.record("waived", member, book, owed)
        self.note(member, f"waived {format_amount(owed)} for {book}")
        self.say(f"{format_amount(owed)} waived")

    def bill(self, member: Member) -> None:
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            line = f"day {self.calendar.name(item.day)}: {format_exact(item.amount)} for {item.book}"
            if item.left < item.amount:
                line += f", {format_exact(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact(member.debts)}")

    # ------------------------------------------------------------ blocks

    def check_not_blocked(self, member: Member, kind: str) -> None:
        """Check that no block stops the member from borrowing this kind."""
        for key in (ALL_KINDS, kind):
            if key in member.blocks:
                raise CommandError(f"{member.name} is blocked{for_kind(key)}"
                                   f" until day {self.calendar.name(member.blocks[key])}")

    def block(self, member: Member, days: int, kind: str) -> None:
        until = max(member.blocks.get(kind, 0), self.calendar.today + days)
        member.blocks[kind] = until
        self.record("block", member)
        text = f"blocked{for_kind(kind)} until day "
        self.note(member, text, until)
        self.say(text + self.calendar.name(until))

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

    # ------------------------------------------------------------ days

    def add_holiday(self, day: int) -> None:
        if day < self.calendar.today:
            raise CommandError(f"day {self.calendar.name(day)} is over")
        self.calendar.holidays.add(day)

    def go_to_day(self, day: int) -> None:
        if day <= self.calendar.today:
            raise CommandError(f"day {self.calendar.name(day)} is over")
        while self.calendar.today < day:
            self.calendar.today += 1
            self.prefix = f"day {self.calendar.name(self.calendar.today)}: "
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

    def late_fee(self, loan: Loan) -> Amount:
        fee = self.kinds[loan.book.kind].fee
        group = self.groups[self.members[loan.member].group]
        return min(group.share(self.late_days(loan) * fee), loan.book.price)

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        if member.debts > group.limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts)}")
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
        self.note(member, f"lent {book.name} until day ", copy.until)
        self.say(f"copy {copy.number} until day {self.calendar.name(copy.until)}")

    def check_no_old_item(self, member: Member) -> None:
        if not member.items:
            return
        oldest = member.items[0]
        if oldest.day + CREDIT_DAYS < self.calendar.today:
            raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                               f" since day {self.calendar.name(oldest.day)}")

    def end_loan(self, loan: Loan) -> None:
        del self.members[loan.member].loans[loan.book.name]
        loan.book.ended_loans += 1
        loan.book.ended_days += self.calendar.today - loan.start

    def take_back(self, loan: Loan) -> None:
        member = self.members[loan.member]
        days = self.late_days(loan)
        fee = self.late_fee(loan)
        self.end_loan(loan)
        self.note(member, f"returned {loan.book.name}")
        self.record("returned", member, loan.book.name)
        self.charge(member, loan.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > LATE_LIMIT:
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
            raise CommandError(f"day {self.calendar.name(day)} is not later")
        loan.copy.until = day
        loan.extended += 1
        self.note(self.members[loan.member], f"extended {book.name} until day ", day)
        self.say(f"until day {self.calendar.name(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.note(member, f"lost {loan.book.name}")
        self.record("lost", member, loan.book.name)
        self.charge(member, loan.book, loan.book.price)
        self.say(f"fee {format_amount(loan.book.price)}")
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
        self.say(f"{book.description()}, {book.kind}, {format_amount(book.price)}")
        for copy in book.copies:
            if copy.state == ON_SHELF:
                self.say(f"copy {copy.number}: on the shelf")
            else:
                state = "lent to" if copy.state == LENT else "held for"
                late = copy.state == LENT and copy.until < self.calendar.today
                ending = ", late" if late else ""
                self.say(f"copy {copy.number}: {state} {copy.member}"
                         f" until day {self.calendar.name(copy.until)}{ending}")
        if book.waiting:
            self.say("waiting: " + ", ".join(book.waiting))
        self.say(f"lent {book.loans} times")

    def account(self, member: Member) -> None:
        first = f"{member.name}, {member.group}, owes {format_amount(member.debts)}"
        for kind, until in sorted(member.blocks.items()):
            first += f", blocked{for_kind(kind)} until day {self.calendar.name(until)}"
        self.say(first)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            line = (f"{loan.book.name} copy {loan.copy.number}"
                    f" until day {self.calendar.name(loan.due())}")
            if loan.extended > 0:
                line += f", extended {loan.extended} times"
            if self.is_late(loan):
                fee = format_amount(self.late_fee(loan))
                line += f", late by {self.late_days(loan)} days, fee {fee}"
            self.say(line)
        for book in self.books_by_name():
            copy = book.held_for(member.name)
            if copy is not None:
                self.say(f"{book.name} is held until day {self.calendar.name(copy.until)}")
            elif member.name in book.waiting:
                self.say(f"{book.name} is reserved, place {book.waiting.index(member.name) + 1}")

    def show_history(self, member: Member) -> None:
        if not member.history:
            self.say("no history")
        for day, text, until in member.history:
            ending = "" if until is None else self.calendar.name(until)
            self.say(f"day {self.calendar.name(day)}: {text}{ending}")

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
        loans = sum(book.loans for book in books)
        self.say(f"{len(books)} books, lent {loans} times")

    def advice_points(self, member: Member) -> dict[str, int]:
        """Give points to books that the member never borrowed."""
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
        known = {author for name in member.borrowed for author in self.books[name].authors}
        for book in self.books.values():
            shared = len(known.intersection(book.authors))
            if shared and book.name not in member.borrowed:
                points[book.name] = points.get(book.name, 0) + shared
        return points

    def advise(self, member: Member) -> None:
        points = self.advice_points(member)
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
        total_fee = 0
        for loan in loans:
            days = self.late_days(loan)
            fee = self.late_fee(loan)
            total_days += days
            total_fee += fee
            rows.append([loan.member, loan.book.name, self.calendar.name(loan.due()),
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

    def totals_table(self, title: str) -> None:
        """Print the table authors or kinds; the title is author or kind."""
        if not self.books:
            self.say("no books")
            return
        lines: dict[str, Totals] = {}
        for book in self.books.values():
            for name in book.authors if title == "author" else [book.kind]:
                if name not in lines:
                    lines[name] = Totals()
                lines[name].add(book)
        rows = [[title, "books", "copies", "loans", "mean"]]
        for name in sorted(lines):
            line = lines[name]
            rows.append([name, str(line.books), str(line.copies), str(line.loans), line.mean()])
        self.print_table(rows, 1)

    def blocked_table(self) -> None:
        blocked = [self.members[name] for name in sorted(self.members)
                   if self.members[name].blocks]
        if not blocked:
            self.say("nobody is blocked")
            return
        rows = [["member", "kind", "until", "owes"]]
        for member in blocked:
            for kind, until in sorted(member.blocks.items()):
                rows.append([member.name, kind or "-", self.calendar.name(until),
                             format_amount(member.debts)])
        self.print_table(rows, 2)

    def rates_table(self) -> None:
        if not self.kinds:
            self.say("no kinds")
            return
        groups = sorted(self.groups)
        rows = [["kind", "days", "times", "fee"] + groups]
        for name in sorted(self.kinds):
            kind = self.kinds[name]
            shares = [self.groups[group].share(kind.fee) for group in groups]
            rows.append([name, str(kind.days), str(kind.times)]
                        + [format_exact(fee) for fee in [kind.fee] + shares])
        self.print_table(rows, 1)

    # ------------------------------------------------------------ reports

    def report(self, subject: str, first: int, last: int) -> None:
        if last < first:
            raise CommandError(f"day {self.calendar.name(last)} is before"
                               f" day {self.calendar.name(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.member_report(events)
        else:
            self.author_report(events)

    def member_report(self, events: list[Event]) -> None:
        if not events:
            self.say("nothing happened")
            return
        by_member: dict[str, list[Event]] = {}
        for event in events:
            by_member.setdefault(event.member, []).append(event)
        rows = [["member"] + [title for title, _ in REPORT_COLUMNS]]
        for name in sorted(by_member):
            rows.append(self.report_row(name, by_member[name]))
        rows.append(self.report_row("total", events))
        self.print_table(rows, 1)

    def report_row(self, title: str, events: list[Event]) -> list[str]:
        row = [title]
        for _, what in REPORT_COLUMNS:
            amounts = [event.amount for event in events if event.what == what]
            if what in MONEY_EVENTS:
                row.append(format_amount(sum(amounts)))
            else:
                row.append(str(len(amounts)))
        return row

    def author_report(self, events: list[Event]) -> None:
        loans: dict[str, int] = {}
        fees: dict[str, Amount] = {}
        all_loans = 0
        all_fees: Amount = 0
        for event in events:
            if event.what == "lent":
                all_loans += 1
                for author in self.books[event.book].authors:
                    loans[author] = loans.get(author, 0) + 1
            elif event.what == "fee":
                all_fees += event.amount
                authors = self.books[event.book].authors
                for author in authors:
                    fees[author] = fees.get(author, 0) + Fraction(event.amount) / len(authors)
        if not loans and not fees:
            self.say("nothing happened")
            return
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans.keys() | fees.keys()):
            rows.append([author, str(loans.get(author, 0)), format_amount(fees.get(author, 0))])
        rows.append(["total", str(all_loans), format_amount(all_fees)])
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
        if not any(member.waived for member in everyone):
            rows = [row[:-1] for row in rows]
        self.print_table(rows, 1)

    def money_row(self, title: str, members: list[Member]) -> list[str]:
        fees = sum(member.fees for member in members)
        paid = sum(member.paid for member in members)
        debts = sum(member.debts for member in members)
        waived = sum(member.waived for member in members)
        return [title, str(len(members)), format_amount(fees), format_amount(paid),
                format_amount(debts), format_amount(waived)]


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
