"""Keep the books, members and loans of a library that lends books."""

import sys

NAME_LENGTH = 12
WEEK = 7
HOLD_DAYS = 3
ADVICE_LENGTH = 3
MOST_AUTHORS = 5
# Items older than this many days stop a member from borrowing.
CREDIT_DAYS = 30
UNDO_DEPTH = 20
# Who returns a book later than this, or loses one, is blocked for its kind.
TOLERATED_DAYS = 10
PENALTY_DAYS = 14
# The columns of the report about members; some of them hold amounts.
MEMBER_COLUMNS = ["lent", "returned", "lost", "fees", "paid", "waived", "blocks"]
AMOUNT_COLUMNS = ["fees", "paid", "waived"]

# The fields of every command. "..." after the last one means one or more.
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
    "pay": "MEMBER PAYMENT",
    "block": "MEMBER DAYS",
    "unblock": "MEMBER",
    "blocked": "",
    "credit": "BOOK AUTHOR",
    "author": "AUTHOR",
    "waive": "MEMBER BOOK",
    "bill": "MEMBER",
    "undo": "",
    "redo": "",
    "log": "",
    "rates": "",
    "dates": "DATES",
    "report": "REPORT DAY DAY",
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
}

# A field that may follow the others.
OPTIONAL_FIELDS = {"pay": "BOOK", "block": "KIND", "unblock": "KIND"}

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
LARGEST_DAY = 9999
# A fee can be an amount divided by a number up to this one.
LARGEST_DIVISOR = 99

# These are only possible while the library is open.
DESK_COMMANDS = ["lend", "return", "extend", "lost", "reserve", "cancel", "pay", "waive"]

# A blocked member cannot use these.
BARRED_COMMANDS = ["lend", "reserve"]

# The commands that can be taken back.
CHANGING_COMMANDS = [
    "kind", "group", "book", "copies", "remove", "member", "weekday", "holiday", "day",
    "lend", "return", "extend", "lost", "reserve", "cancel", "pay", "block", "unblock",
    "credit", "waive", "dates",
]

ON_SHELF = "shelf"
LENT = "lent"
HELD = "held"


def greatest_divisor(a: int, b: int) -> int:
    while b > 0:
        a, b = b, a % b
    return a


def smallest_multiple(last: int) -> int:
    """Return the smallest number that all of 1 to last divide."""
    multiple = 1
    for n in range(2, last + 1):
        multiple = multiple // greatest_divisor(multiple, n) * n
    return multiple


# Amounts are whole numbers of a unit so small that every fee is exact: this
# many make one hundredth. It can be divided by every N of a fee, then still
# by 100 for the percent of a group and by every number of authors.
HUNDREDTH = smallest_multiple(LARGEST_DIVISOR) * 100 * smallest_multiple(MOST_AUTHORS)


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


def is_author_list(field: str) -> bool:
    """Tell if the field is up to five names with a + between them."""
    names = field.split("+")
    return len(names) <= MOST_AUTHORS and all(name != "" and is_name(name) for name in names)


def check_no_repeated_author(authors: list[str]) -> None:
    for i in range(len(authors)):
        if authors[i] in authors[:i]:
            raise CommandError(f"author {authors[i]} is there twice")


def join_names(names: list[str]) -> str:
    """Write names as "a", "a and b" or "a, b and c"."""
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


def read_amount(field: str) -> int:
    """Return the value of a field that is known to be an amount."""
    return parse_amount(field) * HUNDREDTH


def is_fee(field: str) -> bool:
    parts = field.split("/")
    if len(parts) > 2 or not 0 <= parse_amount(parts[0]) <= LARGEST_AMOUNT:
        return False
    return len(parts) == 1 or in_range(parts[1], 1, LARGEST_DIVISOR)


def read_fee(field: str) -> int:
    """Return the fee for one day of a field AMOUNT or AMOUNT/N."""
    parts = field.split("/")
    divisor = int(parts[1]) if len(parts) == 2 else 1
    return read_amount(parts[0]) // divisor


def parse_day(field: str) -> int:
    """Return the day of a field N or wWEEK.WEEKDAY, or -1 if it is neither."""
    if not field.startswith("w"):
        return int(field) if in_range(field, 1, LARGEST_DAY) else -1
    parts = field[1:].split(".")
    if len(parts) != 2 or not in_range(parts[0], 1, LARGEST_DAY) or not in_range(parts[1], 1, WEEK):
        return -1
    day = (int(parts[0]) - 1) * WEEK + int(parts[1])
    return day if day <= LARGEST_DAY else -1


def format_amount(amount: int) -> str:
    """Write an amount rounded down to whole hundredths."""
    cents = amount // HUNDREDTH
    return f"{cents // 100}.{cents % 100:02d}"


def format_exact(amount: int) -> str:
    """Write an amount with what is left over of a hundredth as a fraction."""
    text = format_amount(amount)
    rest = amount % HUNDREDTH
    if rest > 0:
        common = greatest_divisor(rest, HUNDREDTH)
        text += f"+{rest // common}/{HUNDREDTH // common}"
    return text


def field_is_right(sort: str, field: str) -> bool:
    if sort in NAME_FIELDS:
        return is_name(field)
    if sort == "AUTHORS":
        return is_author_list(field)
    if sort in NUMBER_FIELDS:
        low, high = NUMBER_FIELDS[sort]
        return in_range(field, low, high)
    if sort in AMOUNT_FIELDS:
        return AMOUNT_FIELDS[sort] <= parse_amount(field) <= LARGEST_AMOUNT
    if sort == "FEE":
        return is_fee(field)
    if sort == "DAY":
        return parse_day(field) >= 0
    if sort == "DATES":
        return field == "weeks" or field == "numbers"
    if sort == "REPORT":
        return field == "members" or field == "authors"
    if sort == "STATE":
        return field == "open" or field == "closed"
    return True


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
        # How days are printed.
        self.weeks = False

    def name(self, day: int) -> str:
        """Write a day as N or as wWEEK.WEEKDAY, as the setting says."""
        if not self.weeks:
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


def block_label(kind: str) -> str:
    """Describe a block; "" as the kind means a block for all kinds."""
    scope = f" for {kind}" if kind != "" else ""
    return f"blocked{scope}"


# ---------------------------------------------------------------- records


class Kind:
    def __init__(self, days: int, times: int, fee: int) -> None:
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
        return f"{self.name}: {self.title}, by {join_names(self.authors)}"

    def fits(self, word: str) -> bool:
        """Tell if a word of a search fits the title or the author."""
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
    """A fee that is not paid in full."""

    def __init__(self, day: int, book: str, amount: int) -> None:
        self.day = day
        self.book = book
        self.amount = amount
        self.left = amount


class Entry:
    """A line of a history; until is a day that ends the line, or 0."""

    def __init__(self, day: int, text: str, until: int) -> None:
        self.day = day
        self.text = text
        self.until = until


class Member:
    def __init__(self, name: str, group: str) -> None:
        self.name = name
        self.group = group
        # The open items, the oldest first.
        self.items: list[Item] = []
        self.fees = 0
        self.paid = 0
        self.waived = 0
        self.loans: dict[str, Loan] = {}
        self.borrowed: set[str] = set()
        self.history: list[Entry] = []
        # The last day of every block that is not over, by its kind; a
        # block for all kinds has the kind "", which sorts before the others.
        self.blocks: dict[str, int] = {}

    def debts(self) -> int:
        return sum(item.left for item in self.items)

    def items_for(self, book: str) -> list[Item]:
        """Return the open items of a book, or all of them for ""."""
        return [item for item in self.items if book == "" or item.book == book]

    def drop_settled_items(self) -> None:
        self.items = [item for item in self.items if item.left > 0]


class Event:
    """Something that happened and that a report may count.

    what is a column of MEMBER_COLUMNS; value is an amount for the columns
    with amounts and otherwise 1. book is "" if no single book is concerned.
    """

    def __init__(self, day: int, what: str, member: str, book: str, value: int) -> None:
        self.day = day
        self.what = what
        self.member = member
        self.book = book
        self.value = value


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
        self.prefix = ""
        self.events: list[Event] = []

    def say(self, text: str) -> None:
        self.output.append(self.prefix + text)

    def block_text(self, kind: str, until: int) -> str:
        return f"{block_label(kind)} until day {self.calendar.name(until)}"

    def record(self, what: str, member: str, book: str, value: int) -> None:
        self.events.append(Event(self.calendar.today, what, member, book, value))

    # ------------------------------------------------------------ commands

    def execute(self, words: list[str]) -> None:
        command = words[0]
        args = words[1:]
        if command not in FORMS:
            raise CommandError(f"unknown command {command}")
        sorts = FORMS[command].split()
        if command in OPTIONAL_FIELDS and len(args) == len(sorts) + 1:
            sorts.append(OPTIONAL_FIELDS[command])
        check_form(sorts, args)
        if command in DESK_COMMANDS and not self.calendar.is_open(self.calendar.today):
            raise CommandError(f"closed on day {self.calendar.name(self.calendar.today)}")
        if command == "book" and args[0] in self.books:
            raise CommandError(f"book {args[0]} is there already")
        if command == "book":
            check_no_repeated_author(args[2].split("+"))
        self.check_references(sorts, args)
        if command in BARRED_COMMANDS:
            self.check_not_blocked(self.members[args[0]], self.books[args[1]].kind)

        if command == "kind":
            self.kinds[args[0]] = Kind(int(args[1]), int(args[2]), read_fee(args[3]))
        elif command == "group":
            self.groups[args[0]] = Group(int(args[1]), int(args[2]), read_amount(args[3]))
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
            book = args[2] if len(args) > 2 else ""
            self.pay(self.members[args[0]], read_amount(args[1]), book)
        elif command == "waive":
            self.waive(self.members[args[0]], args[1])
        elif command == "bill":
            self.bill(self.members[args[0]])
        elif command == "block":
            kind = args[2] if len(args) > 2 else ""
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
        elif command == "report":
            self.report(args[0], parse_day(args[1]), parse_day(args[2]))
        elif command == "dates":
            self.calendar.weeks = args[0] == "weeks"
        elif command == "rates":
            self.rates_table()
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

    # ------------------------------------------------------------ the stock

    def add_book(self, args: list[str]) -> None:
        title = " ".join(args[5:])
        book = Book(args[0], args[1], args[2].split("+"), read_amount(args[3]), title)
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
        self.say(f"copy {copy.number} of {book.name} held for {copy.member} until day {self.calendar.name(copy.until)}")

    def credit(self, book: Book, author: str) -> None:
        if author in book.authors:
            raise CommandError(f"{author} is an author of {book.name} already")
        if len(book.authors) >= MOST_AUTHORS:
            raise CommandError(f"{book.name} has {len(book.authors)} authors")
        book.authors.append(author)
        self.say(f"{book.name} is by {join_names(book.authors)}")

    # ------------------------------------------------------------ members

    def set_member(self, name: str, group: str) -> None:
        if name in self.members:
            self.members[name].group = group
        else:
            self.members[name] = Member(name, group)

    def note(self, member: Member, text: str, until: int = 0) -> None:
        member.history.append(Entry(self.calendar.today, text, until))

    # ------------------------------------------------------------ bills

    def charge(self, member: Member, book: Book, fee: int) -> None:
        if fee > 0:
            member.items.append(Item(self.calendar.today, book.name, fee))
            member.fees += fee
            self.record("fees", member.name, book.name, fee)
            self.note(member, f"fee {format_amount(fee)} for {book.name}")

    def pay(self, member: Member, amount: int, book: str) -> None:
        """Pay the oldest items first; "" as the book means all items."""
        items = member.items_for(book)
        owed = sum(item.left for item in items)
        ending = f" for {book}" if book != "" else ""
        if amount > owed:
            raise CommandError(f"{member.name} owes only {format_amount(owed)}{ending}")
        rest = amount
        for item in items:
            part = min(rest, item.left)
            item.left -= part
            rest -= part
        member.drop_settled_items()
        member.paid += amount
        self.record("paid", member.name, book, amount)
        self.note(member, f"paid {format_amount(amount)}{ending}")
        self.forgive_rest(member)
        self.say(f"{member.name} owes {format_amount(member.debts())}")

    def forgive_rest(self, member: Member) -> None:
        """Waive debts too small to be paid, less than a hundredth in all."""
        rest = member.debts()
        if 0 < rest < HUNDREDTH:
            member.items = []
            member.waived += rest
            self.record("waived", member.name, "", rest)

    def waive(self, member: Member, book: str) -> None:
        items = member.items_for(book)
        if not items:
            raise CommandError(f"{member.name} owes nothing for {book}")
        amount = sum(item.left for item in items)
        for item in items:
            item.left = 0
        member.drop_settled_items()
        member.waived += amount
        self.record("waived", member.name, book, amount)
        self.note(member, f"waived {format_amount(amount)} for {book}")
        self.say(f"{format_amount(amount)} waived")

    def bill(self, member: Member) -> None:
        if not member.items:
            self.say("nothing to pay")
            return
        for item in member.items:
            line = f"day {self.calendar.name(item.day)}: {format_exact(item.amount)} for {item.book}"
            if item.left < item.amount:
                line += f", {format_exact(item.left)} left"
            self.say(line)
        self.say(f"owes {format_exact(member.debts())}")

    def check_debts(self, member: Member, limit: int) -> None:
        """Refuse a loan to a member who owes too much or for too long."""
        if member.debts() > limit:
            raise CommandError(f"{member.name} owes {format_amount(member.debts())}")
        if member.items and member.items[0].day + CREDIT_DAYS < self.calendar.today:
            oldest = member.items[0]
            raise CommandError(f"{member.name} owes {format_amount(oldest.left)}"
                               f" since day {self.calendar.name(oldest.day)}")

    # ------------------------------------------------------------ blocks

    def check_not_blocked(self, member: Member, kind: str) -> None:
        for scope in ["", kind]:
            if scope in member.blocks:
                text = self.block_text(scope, member.blocks[scope])
                raise CommandError(f"{member.name} is {text}")

    def block(self, member: Member, days: int, kind: str) -> None:
        until = max(member.blocks.get(kind, 0), self.calendar.today + days)
        member.blocks[kind] = until
        self.record("blocks", member.name, "", 1)
        self.note(member, block_label(kind) + " until day", until)
        self.say(self.block_text(kind, until))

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
        """Remove the blocks that had this last day."""
        for kind in sorted(member.blocks):
            if member.blocks[kind] == last_day:
                del member.blocks[kind]
                scope = f" for {kind}" if kind != "" else ""
                self.say(f"{member.name} is not blocked{scope} any more")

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
            self.end_blocks(self.members[name], yesterday)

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

    def late_fee(self, loan: Loan) -> int:
        fee = self.group_fee(self.kinds[loan.book.kind], self.groups[self.members[loan.member].group])
        return min(self.late_days(loan) * fee, loan.book.price)

    def group_fee(self, kind: Kind, group: Group) -> int:
        """Return the fee for one day for the members of a group."""
        return kind.fee * group.percent // 100

    def last_day(self, book: Book) -> int:
        """Return the last day of a loan that begins today."""
        return self.calendar.first_open(self.calendar.today + self.kinds[book.kind].days)

    def lend(self, member: Member, book: Book) -> None:
        group = self.groups[member.group]
        if book.name in member.loans:
            raise CommandError(f"{member.name} has {book.name} already")
        self.check_debts(member, group.limit)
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
        self.record("lent", member.name, book.name, 1)
        self.note(member, f"lent {book.name} until day", copy.until)
        self.say(f"copy {copy.number} until day {self.calendar.name(copy.until)}")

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
        self.record("returned", member.name, loan.book.name, 1)
        self.charge(member, loan.book, fee)
        if days == 0:
            self.say("in time")
        else:
            self.say(f"late by {days} days, fee {format_amount(fee)}")
        if days > TOLERATED_DAYS:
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
        self.note(self.members[loan.member], f"extended {book.name} until day", day)
        self.say(f"until day {self.calendar.name(day)}")

    def lose(self, loan: Loan) -> None:
        member = self.members[loan.member]
        self.end_loan(loan)
        loan.book.copies.remove(loan.copy)
        self.note(member, f"lost {loan.book.name}")
        self.record("lost", member.name, loan.book.name, 1)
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
        first = f"{member.name}, {member.group}, owes {format_amount(member.debts())}"
        for kind in sorted(member.blocks):
            first += ", " + self.block_text(kind, member.blocks[kind])
        self.say(first)
        for loan in sorted(member.loans.values(), key=lambda loan: (loan.due(), loan.book.name)):
            line = f"{loan.book.name} copy {loan.copy.number} until day {self.calendar.name(loan.due())}"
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
        for entry in member.history:
            line = f"day {self.calendar.name(entry.day)}: {entry.text}"
            if entry.until > 0:
                line += " " + self.calendar.name(entry.until)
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
        loans = 0
        for book in books:
            line = f"{book.name}: {book.title}"
            others = [other for other in book.authors if other != author]
            if others:
                line += f", with {join_names(others)}"
            self.say(line)
            loans += book.loans
        self.say(f"{len(books)} books, lent {loans} times")

    def add_author_points(self, member: Member, points: dict[str, int]) -> None:
        """Give a point for every author a book shares with the borrowed ones."""
        known: set[str] = set()
        for name in member.borrowed:
            known.update(self.books[name].authors)
        for book in self.books.values():
            if book.name in member.borrowed:
                continue
            shared = len([author for author in book.authors if author in known])
            if shared > 0:
                points[book.name] = points.get(book.name, 0) + shared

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
            raise CommandError(f"day {self.calendar.name(last)} is before day {self.calendar.name(first)}")
        events = [event for event in self.events if first <= event.day <= last]
        if subject == "members":
            self.member_report(events)
        else:
            self.author_report(events)

    def member_report(self, events: list[Event]) -> None:
        sums: dict[str, list[int]] = {}
        totals = [0] * len(MEMBER_COLUMNS)
        for event in events:
            if event.member not in sums:
                sums[event.member] = [0] * len(MEMBER_COLUMNS)
            column = MEMBER_COLUMNS.index(event.what)
            sums[event.member][column] += event.value
            totals[column] += event.value
        if not sums:
            self.say("nothing happened")
            return
        rows = [["member"] + MEMBER_COLUMNS]
        for name in sorted(sums):
            rows.append(self.report_row(name, sums[name]))
        rows.append(self.report_row("total", totals))
        self.print_table(rows, 1)

    def report_row(self, title: str, values: list[int]) -> list[str]:
        row = [title]
        for what, value in zip(MEMBER_COLUMNS, values):
            row.append(format_amount(value) if what in AMOUNT_COLUMNS else str(value))
        return row

    def author_report(self, events: list[Event]) -> None:
        """Count loans and fees by author; fees are shared by the authors."""
        loans: dict[str, int] = {}
        fees: dict[str, int] = {}
        all_loans = 0
        all_fees = 0
        for event in events:
            if event.what != "lent" and event.what != "fees":
                continue
            authors = self.books[event.book].authors
            for author in authors:
                loans.setdefault(author, 0)
                fees.setdefault(author, 0)
                if event.what == "lent":
                    loans[author] += 1
                else:
                    fees[author] += event.value // len(authors)
            if event.what == "lent":
                all_loans += 1
            else:
                all_fees += event.value
        if not loans:
            self.say("nothing happened")
            return
        rows = [["author", "loans", "fees"]]
        for author in sorted(loans):
            rows.append([author, str(loans[author]), format_amount(fees[author])])
        rows.append(["total", str(all_loans), format_amount(all_fees)])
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
            rows.append([loan.member, loan.book.name, self.calendar.name(loan.due()), str(days), format_amount(fee)])
        rows.append(["total", "", "", str(total_days), format_amount(total_fee)])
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
            for group in groups:
                row.append(format_exact(self.group_fee(kind, self.groups[group])))
            rows.append(row)
        self.print_table(rows, 1)

    def blocked_table(self) -> None:
        rows = [["member", "kind", "until", "owes"]]
        for name in sorted(self.members):
            member = self.members[name]
            for kind in sorted(member.blocks):
                scope = kind if kind != "" else "-"
                until = self.calendar.name(member.blocks[kind])
                rows.append([name, scope, until, format_amount(member.debts())])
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

    def money_table(self) -> None:
        if not self.members:
            self.say("no members")
            return
        everyone = list(self.members.values())
        with_waived = any(member.waived > 0 for member in everyone)
        header = ["group", "members", "fees", "paid", "owed"]
        if with_waived:
            header.append("waived")
        rows = [header]
        for name in sorted(self.groups):
            members = [m for m in everyone if m.group == name]
            rows.append(self.money_row(name, members, with_waived))
        rows.append(self.money_row("total", everyone, with_waived))
        self.print_table(rows, 1)

    def money_row(self, title: str, members: list[Member], with_waived: bool) -> list[str]:
        fees = sum(member.fees for member in members)
        paid = sum(member.paid for member in members)
        debts = sum(member.debts() for member in members)
        row = [title, str(len(members)), format_amount(fees), format_amount(paid),
               format_amount(debts)]
        if with_waived:
            row.append(format_amount(sum(member.waived for member in members)))
        return row


# ---------------------------------------------------------------- history


class Desk:
    """Runs the commands and can take back those that changed the library.

    To take one back, a new library does all the others again.
    """

    def __init__(self) -> None:
        self.output: list[str] = []
        # The changing commands: those that stay for good, those that can be
        # taken back, and those that were taken back, the last one at the end.
        self.settled: list[list[str]] = []
        self.recent: list[list[str]] = []
        self.undone: list[list[str]] = []
        self.library = Library()
        self.library.output = self.output

    def say(self, text: str) -> None:
        self.output.append(text)

    def execute(self, words: list[str]) -> None:
        command = words[0]
        if command == "undo":
            check_form([], words[1:])
            self.undo()
        elif command == "redo":
            check_form([], words[1:])
            self.redo()
        elif command == "log":
            check_form([], words[1:])
            self.show_log()
        else:
            self.library.execute(words)
            if command in CHANGING_COMMANDS:
                self.remember(words)
                self.undone.clear()

    def remember(self, words: list[str]) -> None:
        self.recent.append(words)
        if words[0] == "day":
            # A day that has begun cannot be taken back, nor what was before.
            self.settled.extend(self.recent)
            self.recent.clear()
        if len(self.recent) > UNDO_DEPTH:
            self.settled.append(self.recent.pop(0))

    def repeat(self, words: list[str]) -> None:
        """Do a command that was done before, without printing anything."""
        self.library.output = []
        self.library.execute(words)
        self.library.output = self.output

    def undo(self) -> None:
        if not self.recent:
            if self.settled and self.settled[-1][0] == "day":
                raise CommandError("the day cannot go back")
            raise CommandError("nothing to undo")
        words = self.recent.pop()
        self.undone.append(words)
        self.library = Library()
        for earlier in self.settled:
            self.repeat(earlier)
        for earlier in self.recent:
            self.repeat(earlier)
        self.library.output = self.output
        self.say("undone: " + " ".join(words))

    def redo(self) -> None:
        if not self.undone:
            raise CommandError("nothing to redo")
        words = self.undone.pop()
        self.repeat(words)
        self.remember(words)
        self.say("done again: " + " ".join(words))

    def show_log(self) -> None:
        if not self.recent:
            self.say("nothing to undo")
        for i in range(len(self.recent)):
            self.say(f"{i + 1}. " + " ".join(self.recent[-1 - i]))


def main() -> None:
    desk = Desk()
    for number, line in enumerate(sys.stdin.read().split("\n"), 1):
        words = line.split()
        if not words or words[0].startswith("#"):
            continue
        try:
            desk.execute(words)
        except CommandError as error:
            desk.say(f"line {number}: {error}")
    for line in desk.output:
        print(line)


main()
